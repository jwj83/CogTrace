#!/usr/bin/env bash
set -euo pipefail

repo_root=${CURE_REPO_ROOT:-/srv/cure/repo}
pilot_root=${PILOT_ROOT:-/srv/cure/runs/contextweaver_pilot}
log_root=${PILOT_LOG_ROOT:-/srv/cure/logs/contextweaver_pilot}
queue_root="$pilot_root/queue"
eval_root="$pilot_root/eval_v2"
mkdir -p "$eval_root" "$log_root"
export PATH="/home/ubuntu/.local/bin:$PATH"
export HF_HUB_OFFLINE=1
export HF_DATASETS_OFFLINE=1
export LITELLM_LOCAL_MODEL_COST_MAP=True
export OPENHANDS_SUPPRESS_BANNER=1
export HTTPS_PROXY=${PILOT_HTTPS_PROXY:-http://127.0.0.1:17891}
export HTTP_PROXY=${PILOT_HTTP_PROXY:-$HTTPS_PROXY}
export NO_PROXY=${PILOT_NO_PROXY:-localhost,127.0.0.1,::1,172.17.0.1}

for batch_file in "$queue_root"/batch_[0-9][0-9][0-9]; do
  batch=$(basename "$batch_file")
  while [ ! -f "$queue_root/${batch}.cognitive_v2.done" ]; do
    [ ! -f "$queue_root/${batch}.cognitive_v2.failed" ] || exit 1
    sleep 60
  done
  output="$eval_root/${batch}.cognitive_v2.output.jsonl"
  python3 "$repo_root/scripts/collect_pilot_rows.py" \
    "$pilot_root/cognitive_v2/$batch" "$batch_file" "$output" \
    --require-weaver-artifacts
  while IFS= read -r instance_id; do
    [ -n "$instance_id" ] || continue
    bash "$repo_root/scripts/ensure_swebench_image.sh" "$instance_id"
  done < "$batch_file"
  marker="$queue_root/${batch}.cognitive_v2.evaluated"
  [ -f "$marker" ] && continue
  report="${output%.jsonl}.report.json"
  cd /srv/cure/benchmarks
  if ! uv run swebench-eval "$output" \
    --dataset princeton-nlp/SWE-bench_Verified --split test \
    --run-id "pilot_${batch}_cognitive_v2" --no-modal --workers 2 --timeout 3600 \
    > "$log_root/${batch}.cognitive_v2.evaluator.log" 2>&1; then
    [ -s "$report" ] || exit 1
  fi
  [ -s "$report" ]
  touch "$marker"
done

touch "$queue_root/cognitive_v2.complete"
printf '%s cognitive-v2-complete\n' "$(date -Is)" >> "$log_root/status.log"
