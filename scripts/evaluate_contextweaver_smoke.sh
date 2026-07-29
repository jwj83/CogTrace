#!/usr/bin/env bash
set -euo pipefail

repo_root=${CURE_REPO_ROOT:-/srv/cure/repo}
baseline_root=${BASELINE_ROOT:-/srv/cure/runs/verified_remaining_shadow}
smoke_root=${SMOKE_ROOT:-/srv/cure/runs/contextweaver_pilot/smoke}
eval_root="$smoke_root/eval"
log_root=${PILOT_LOG_ROOT:-/srv/cure/logs/contextweaver_pilot}
instance=${1:-django__django-11490}
selection="$eval_root/selected_instances.txt"

mkdir -p "$eval_root" "$log_root"
printf '%s\n' "$instance" > "$selection"
export PATH="/home/ubuntu/.local/bin:$PATH"
export HF_HUB_OFFLINE=1
export HF_DATASETS_OFFLINE=1
export LITELLM_LOCAL_MODEL_COST_MAP=True
export OPENHANDS_SUPPRESS_BANNER=1
export HTTPS_PROXY=${PILOT_HTTPS_PROXY:-http://127.0.0.1:17891}
export HTTP_PROXY=${PILOT_HTTP_PROXY:-$HTTPS_PROXY}
export NO_PROXY=${PILOT_NO_PROXY:-localhost,127.0.0.1,::1,172.17.0.1}

python3 "$repo_root/scripts/collect_pilot_rows.py" \
  "$baseline_root" "$selection" "$eval_root/baseline.output.jsonl"
for condition in contextweaver cognitive; do
  python3 "$repo_root/scripts/collect_pilot_rows.py" \
    "$smoke_root/$condition" "$selection" "$eval_root/$condition.output.jsonl" \
    --require-weaver-artifacts
done

bash "$repo_root/scripts/ensure_swebench_image.sh" "$instance"
for condition in baseline contextweaver cognitive; do
  input="$eval_root/$condition.output.jsonl"
  report="${input%.jsonl}.report.json"
  [ -s "$report" ] && continue
  cd /srv/cure/benchmarks
  # swebench-eval first runs the official harness and writes the report, then
  # generates an OpenHands cost report.  A reused baseline row does not carry
  # all of the auxiliary files expected by that optional cost step.  Treat the
  # official report as the source of truth instead of discarding a completed
  # evaluation because the post-processing step returned non-zero.
  if ! uv run swebench-eval "$input" \
    --dataset princeton-nlp/SWE-bench_Verified \
    --split test \
    --run-id "pilot_smoke_${condition}" \
    --no-modal --workers 1 --timeout 3600 \
    > "$log_root/smoke.${condition}.evaluator.log" 2>&1; then
    [ -s "$report" ] || exit 1
  fi
  [ -s "$report" ]
done

touch "$eval_root/smoke.evaluated"
