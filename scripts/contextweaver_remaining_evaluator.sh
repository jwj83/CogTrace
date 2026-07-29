#!/usr/bin/env bash
set -euo pipefail

repo_root=${CURE_REPO_ROOT:-/srv/cure/repo}
pilot_root=${PILOT_ROOT:-/srv/cure/runs/contextweaver_pilot}
log_root=${PILOT_LOG_ROOT:-/srv/cure/logs/contextweaver_pilot}
queue_root="$pilot_root/queue"
eval_root="$pilot_root/eval"
mkdir -p "$eval_root" "$log_root"

export PATH="/home/ubuntu/.local/bin:$PATH"
export HF_HUB_OFFLINE=1 HF_DATASETS_OFFLINE=1
export LITELLM_LOCAL_MODEL_COST_MAP=True OPENHANDS_SUPPRESS_BANNER=1
export HTTPS_PROXY=${PILOT_HTTPS_PROXY:-http://127.0.0.1:17891}
export HTTP_PROXY=${PILOT_HTTP_PROXY:-$HTTPS_PROXY}
export NO_PROXY=${PILOT_NO_PROXY:-localhost,127.0.0.1,::1,172.17.0.1}

for batch_file in "$queue_root"/batch_[0-9][0-9][0-9]; do
  batch=$(basename "$batch_file")
  done_marker="$queue_root/${batch}.contextweaver.done"
  failed_marker="$queue_root/${batch}.contextweaver.failed"
  eval_marker="$queue_root/${batch}.contextweaver.evaluated"

  [ -f "$eval_marker" ] && continue
  if [ ! -f "$done_marker" ] || [ -f "$failed_marker" ]; then
    printf '%s batch=%s contextweaver-not-ready\n' "$(date -Is)" "$batch" \
      >> "$log_root/contextweaver_remaining_evaluator.status.log"
    exit 1
  fi

  batch_eval="$eval_root/$batch"
  mkdir -p "$batch_eval"
  output="$batch_eval/contextweaver.output.jsonl"
  python3 "$repo_root/scripts/collect_pilot_rows.py" \
    "$pilot_root/contextweaver/$batch" "$batch_file" "$output" \
    --require-weaver-artifacts

  while IFS= read -r instance_id; do
    [ -n "$instance_id" ] || continue
    bash "$repo_root/scripts/ensure_swebench_image.sh" "$instance_id"
  done < "$batch_file"

  report="${output%.jsonl}.report.json"
  cd /srv/cure/benchmarks
  if ! uv run swebench-eval "$output" \
    --dataset princeton-nlp/SWE-bench_Verified --split test \
    --run-id "pilot_${batch}_contextweaver" \
    --no-modal --workers 2 --timeout 3600 \
    > "$log_root/${batch}.contextweaver.evaluator.log" 2>&1; then
    # OpenHands post-processing can fail after the official report has already
    # been written. In that case the official report remains authoritative.
    [ -s "$report" ] || exit 1
  fi
  [ -s "$report" ]
  touch "$eval_marker"
  printf '%s batch=%s contextweaver-evaluated\n' "$(date -Is)" "$batch" \
    >> "$log_root/contextweaver_remaining_evaluator.status.log"
done

touch "$queue_root/contextweaver.evaluation.complete"
printf '%s contextweaver-evaluation-complete\n' "$(date -Is)" \
  >> "$log_root/contextweaver_remaining_evaluator.status.log"
