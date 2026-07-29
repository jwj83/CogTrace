#!/usr/bin/env bash
set -euo pipefail

repo_root=${CURE_REPO_ROOT:-/srv/cure/repo}
baseline_root=${BASELINE_ROOT:-/srv/cure/runs/verified_remaining_shadow}
pilot_root=${PILOT_ROOT:-/srv/cure/runs/contextweaver_pilot}
log_root=${PILOT_LOG_ROOT:-/srv/cure/logs/contextweaver_pilot}
queue_root="$pilot_root/queue"
eval_root="$pilot_root/eval"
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
  while [ ! -f "$queue_root/${batch}.contextweaver.done" ] || \
        [ ! -f "$queue_root/${batch}.cognitive.done" ]; do
    if [ -f "$queue_root/${batch}.contextweaver.failed" ] || \
       [ -f "$queue_root/${batch}.cognitive.failed" ]; then
      printf '%s batch=%s worker-failed\n' "$(date -Is)" "$batch" \
        >> "$log_root/status.log"
      exit 1
    fi
    sleep 60
  done

  batch_eval="$eval_root/$batch"
  mkdir -p "$batch_eval"
  baseline_output="$batch_eval/baseline.output.jsonl"
  python3 "$repo_root/scripts/collect_pilot_rows.py" \
    "$baseline_root" "$batch_file" "$baseline_output"
  context_output="$batch_eval/contextweaver.output.jsonl"
  cognitive_output="$batch_eval/cognitive.output.jsonl"
  python3 "$repo_root/scripts/collect_pilot_rows.py" \
    "$pilot_root/contextweaver/$batch" "$batch_file" "$context_output" \
    --require-weaver-artifacts
  python3 "$repo_root/scripts/collect_pilot_rows.py" \
    "$pilot_root/cognitive/$batch" "$batch_file" "$cognitive_output" \
    --require-weaver-artifacts

  # The official evaluator uses the Docker daemon rather than the Pilot
  # BuildKit cache. Pull and canonically tag each task image only after both
  # rollout conditions finish, so image transfer cannot contend with agents.
  while IFS= read -r instance_id; do
    [ -n "$instance_id" ] || continue
    bash "$repo_root/scripts/ensure_swebench_image.sh" "$instance_id"
  done < "$batch_file"

  for condition in baseline contextweaver cognitive; do
    marker="$queue_root/${batch}.${condition}.evaluated"
    [ -f "$marker" ] && continue
    case "$condition" in
      baseline) input="$baseline_output" ;;
      contextweaver) input="$context_output" ;;
      cognitive) input="$cognitive_output" ;;
    esac
    cd /srv/cure/benchmarks
    # The official SWE-bench report is produced before OpenHands' optional
    # cost-report post-processing.  Reused baseline rows can legitimately lack
    # the latter's sidecar files, so accept a non-zero wrapper exit only when
    # the official report exists and is non-empty.
    report="${input%.jsonl}.report.json"
    if ! uv run swebench-eval "$input" \
      --dataset princeton-nlp/SWE-bench_Verified \
      --split test \
      --run-id "pilot_${batch}_${condition}" \
      --no-modal --workers 2 --timeout 3600 \
      > "$log_root/${batch}.${condition}.evaluator.log" 2>&1; then
      [ -s "$report" ] || exit 1
    fi
    [ -s "$report" ]
    touch "$marker"
  done
  bash "$repo_root/scripts/contextweaver_pilot_cleanup.sh"
done

touch "$queue_root/pilot.complete"
printf '%s pilot-complete\n' "$(date -Is)" >> "$log_root/status.log"
