#!/usr/bin/env bash
set -uo pipefail

export PATH="/home/ubuntu/.local/bin:$PATH"
export COGTRACE_EXTRACTOR_TIMEOUT="${COGTRACE_EXTRACTOR_TIMEOUT:-120}"
export COGTRACE_FINALIZE_TIMEOUT="${COGTRACE_FINALIZE_TIMEOUT:-180}"
# The selected Verified revision is already cached and frozen on this host.
# Avoid a remote Hugging Face probe (and its network timeout) at the beginning
# of every small batch.
export HF_HUB_OFFLINE="${HF_HUB_OFFLINE:-1}"
export HF_DATASETS_OFFLINE="${HF_DATASETS_OFFLINE:-1}"
# The OpenHands agent-server Docker builder forwards these variables as
# Docker build arguments. Without them, uv inside BuildKit downloads several
# hundred megabytes from pypi.org for the first worker, which is prohibitively
# slow from the benchmark host. Callers may override the mirror explicitly.
export UV_DEFAULT_INDEX="${UV_DEFAULT_INDEX:-https://mirrors.aliyun.com/pypi/simple/}"
export UV_INDEX_URL="${UV_INDEX_URL:-$UV_DEFAULT_INDEX}"
# OpenHands otherwise exports every concurrent BuildKit build to the same
# local cache directory.  Two workers can race while renaming cache blobs and
# fail an otherwise successful image build.  BuildKit's own builder cache is
# still available; only the unsafe shared external export is disabled.
export OPENHANDS_BUILDKIT_CACHE_MODE="${OPENHANDS_BUILDKIT_CACHE_MODE:-off}"

repo_root="${CURE_REPO_ROOT:-/srv/cure/repo}"
selection="${CURE_SELECTION:-$repo_root/configs/experiments/verified_remaining_460.txt}"
run_root="${CURE_RUN_ROOT:-/srv/cure/runs/verified_remaining_shadow}"
log_root="${CURE_LOG_ROOT:-/srv/cure/logs/verified_remaining_shadow}"
queue_root="$run_root/queue"
batch_size="${CURE_BATCH_SIZE:-4}"
batch_timeout="${CURE_BATCH_TIMEOUT:-18h}"
num_workers="${CURE_NUM_WORKERS:-16}"

mkdir -p "$run_root" "$log_root" "$queue_root"
cd "$repo_root" || exit 1

if [ ! -s "$selection" ]; then
  echo "Missing or empty selection file: $selection" >&2
  exit 2
fi

expected=$(grep -cve '^[[:space:]]*$' "$selection")
if [ "$expected" -ne 460 ]; then
  echo "Expected 460 remaining instances, found $expected in $selection" >&2
  exit 2
fi

if ! compgen -G "$queue_root/batch_[0-9][0-9][0-9]" >/dev/null; then
  split -d -a 3 -l "$batch_size" "$selection" "$queue_root/batch_"
fi

status_file="$log_root/batches.tsv"
touch "$status_file"

pending_instances_for_batch() {
  local batch_file=$1 batch_output=$2
  python3 - "$batch_file" "$batch_output" <<'PY'
import glob
import json
import os
import sys

batch_file, output_root = sys.argv[1:]
with open(batch_file, encoding="utf-8") as stream:
    requested = [line.strip() for line in stream if line.strip()]
completed = set()
for path in glob.glob(os.path.join(output_root, "**", "output.jsonl"), recursive=True):
    try:
        with open(path, encoding="utf-8") as stream:
            for line in stream:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                instance_id = row.get("instance_id") if isinstance(row, dict) else None
                if instance_id:
                    completed.add(instance_id)
    except OSError:
        continue
for instance_id in requested:
    if instance_id not in completed:
        print(instance_id)
PY
}

merge_durable_outputs() {
  local batch_output=$1
  # OpenHands rewrites output.jsonl from the current critic-attempt cache.  A
  # targeted retry can therefore temporarily drop rows completed by a prior
  # invocation.  Keep an append-only, de-duplicated ledger beside each formal
  # output and restore the union after every invocation.
  python3 - "$batch_output" <<'PY'
import glob
import json
import os
import sys
import tempfile

root = sys.argv[1]
for output_path in glob.glob(os.path.join(root, "**", "output.jsonl"), recursive=True):
    result_dir = os.path.dirname(output_path)
    ledger_path = os.path.join(result_dir, "durable_output.jsonl")
    rows = {}
    order = []
    for path in (ledger_path, output_path):
        if not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8") as stream:
            for line in stream:
                try:
                    row = json.loads(line)
                except json.JSONDecodeError:
                    continue
                instance_id = row.get("instance_id") if isinstance(row, dict) else None
                if not instance_id:
                    continue
                if instance_id not in rows:
                    order.append(instance_id)
                # Prefer the newest formal row while retaining every other
                # instance already committed to the durable ledger.
                rows[instance_id] = row
    if not rows:
        continue
    payload = "".join(
        json.dumps(rows[instance_id], ensure_ascii=False) + "\n"
        for instance_id in order
    )
    for destination in (ledger_path, output_path):
        fd, temporary = tempfile.mkstemp(
            prefix=".cure-output-", dir=result_dir, text=True
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, destination)
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)
PY
}

archive_retryable_error_rows() {
  local batch_output=$1 batch_name=$2 restart_count=$3
  local error_file archive_dir archive_file source_name

  # The OpenHands evaluator treats an existing output_errors.jsonl row as an
  # already-attempted instance.  If the outer supervisor then retries a
  # missing EvalOutput, the evaluator exits successfully without running it,
  # creating a tight no-progress loop.  Keep the error rows for audit, but
  # move them out of the active evaluator path before retrying.
  while IFS= read -r error_file; do
    [ -s "$error_file" ] || continue
    archive_dir="$(dirname "$error_file")/retry_error_archive"
    mkdir -p "$archive_dir"
    source_name=$(basename "$error_file")
    archive_file="$archive_dir/${batch_name}.restart_${restart_count}.$(date +%s).${source_name}"
    mv "$error_file" "$archive_file"
    echo "$(date -Is) archive-retry-errors source=$error_file target=$archive_file" \
      >> "$log_root/retry_errors.log"
  done < <(
    find "$batch_output" -type f \
      \( -name output_errors.jsonl -o -name 'output.critic_attempt_*.jsonl' \) \
      2>/dev/null
  )
}

cleanup_instance_image() {
  local instance_id="$1"
  local repo issue image target image_id
  repo=${instance_id%%__*}
  issue=${instance_id#*__}
  image="swebench/sweb.eval.x86_64.${repo}_1776_${issue}:latest"
  target="docker.io/${image}"

  # Remove stopped containers created from the task image. Never touch a
  # running container, even if a benchmark command has returned unexpectedly.
  local running stopped
  running=$(docker ps -q --filter ancestor="$target")
  if [ -n "$running" ]; then
    echo "$(date -Is) keep-running-image instance=$instance_id image=$target" \
      >> "$log_root/cleanup.log"
    return 0
  fi
  stopped=$(docker ps -aq --filter ancestor="$target")
  if [ -n "$stopped" ]; then
    docker rm $stopped >> "$log_root/cleanup.log" 2>&1 || true
  fi
  image_id=$(docker image inspect "$target" --format '{{.ID}}' 2>/dev/null) || true
  if [ -n "$image_id" ]; then
    echo "$(date -Is) remove-task-image instance=$instance_id image=$target" \
      >> "$log_root/cleanup.log"
    # Remove the image ID so official and domestic-mirror aliases do not keep
    # the same multi-gigabyte task layers alive.
    docker image rm -f "$image_id" >> "$log_root/cleanup.log" 2>&1 || true
  fi
}

cleanup_generated_images() {
  local image_id stopped
  docker image ls \
    --filter reference=ghcr.io/openhands/eval-agent-server \
    --format '{{.ID}}' | sort -u | while read -r image_id; do
      [ -n "$image_id" ] || continue
      if [ -z "$(docker ps -q --filter ancestor="$image_id")" ]; then
        stopped=$(docker ps -aq --filter ancestor="$image_id")
        if [ -n "$stopped" ]; then
          docker rm $stopped >> "$log_root/cleanup.log" 2>&1 || true
        fi
        docker image rm -f "$image_id" >> "$log_root/cleanup.log" 2>&1 || true
      fi
    done
  docker image prune -f >> "$log_root/cleanup.log" 2>&1 || true
  docker builder prune -f --filter until=2h >> "$log_root/cleanup.log" 2>&1 || true
}

for batch_file in "$queue_root"/batch_[0-9][0-9][0-9]; do
  batch_name=$(basename "$batch_file")
  done_marker="$queue_root/${batch_name}.done"
  failed_marker="$queue_root/${batch_name}.failed"
  batch_output="$run_root/$batch_name"
  stdout_log="$log_root/${batch_name}.stdout.log"
  stderr_log="$log_root/${batch_name}.stderr.log"

  [ -f "$done_marker" ] && continue
  mapfile -t instances < <(grep -ve '^[[:space:]]*$' "$batch_file")
  [ "${#instances[@]}" -gt 0 ] || continue

  restart_count=0
  while true; do
    mapfile -t pending < <(pending_instances_for_batch "$batch_file" "$batch_output")
    if [ "${#pending[@]}" -eq 0 ]; then
      touch "$done_marker"
      rm -f "$failed_marker"
      printf '%s\t%s\tdone\t0\n' "$(date -Is)" "$batch_name" >> "$status_file"
      break
    fi

    restart_count=$((restart_count + 1))
    started=$(date -Is)
    printf '%s\t%s\tstarted\tpending=%s,restart=%s\n' \
      "$started" "$batch_name" "${#pending[@]}" "$restart_count" \
      >> "$status_file"
    printf '\n===== %s %s restart=%s pending=%s =====\n' \
      "$started" "$batch_name" "$restart_count" "${#pending[@]}" \
      >> "$stdout_log"
    printf '\n===== %s %s restart=%s pending=%s =====\n' \
      "$started" "$batch_name" "$restart_count" "${#pending[@]}" \
      >> "$stderr_log"

    merge_durable_outputs "$batch_output"
    if [ "$restart_count" -gt 1 ]; then
      archive_retryable_error_rows "$batch_output" "$batch_name" "$restart_count"
    fi

    timeout --signal=TERM --kill-after=10m "$batch_timeout" \
      /home/ubuntu/.local/bin/uv run python scripts/run_online_openhands.py \
        /srv/cure/secrets/deepseek.json \
        --instances "${pending[@]}" \
        --dataset princeton-nlp/SWE-bench_Verified \
        --split test \
        --workspace docker \
        --output-dir "$batch_output" \
        --context-profile deepseek-512k \
        --condenser-max-tokens 524288 \
        --max-iterations 500 \
        --num-workers "$num_workers" \
        --mode shadow \
        --extractor-config /srv/cure/secrets/deepseek.json \
        >> "$stdout_log" 2>> "$stderr_log"
    rc=$?

    merge_durable_outputs "$batch_output"

    mapfile -t still_pending < <(
      pending_instances_for_batch "$batch_file" "$batch_output"
    )
    if [ "${#still_pending[@]}" -eq 0 ]; then
      continue
    fi

    # Infrastructure failure must never silently advance the queue. Preserve
    # durable rows, stop only orphaned Agent containers, and retry exactly the
    # missing instances. Normal per-instance benchmark failures are themselves
    # valid EvalOutput rows and therefore count as completed here.
    printf '%s\tpending=%s\trestart=%s\n' \
      "$rc" "${#still_pending[@]}" "$restart_count" > "$failed_marker"
    printf '%s\t%s\tretry\trc=%s,pending=%s,restart=%s\n' \
      "$(date -Is)" "$batch_name" "$rc" "${#still_pending[@]}" "$restart_count" \
      >> "$status_file"
    docker ps -q --filter name=agent-server- | xargs -r docker stop -t 5 \
      >> "$log_root/cleanup.log" 2>&1 || true
    sleep 10
  done

  for instance_id in "${instances[@]}"; do
    cleanup_instance_image "$instance_id"
  done
  cleanup_generated_images
done

echo "$(date -Is) queue-finished" >> "$status_file"
