#!/usr/bin/env bash
set -euo pipefail

repo_root=${CURE_REPO_ROOT:-/srv/cure/repo}
pilot_root=${PILOT_ROOT:-/srv/cure/runs/contextweaver_pilot}
log_root=${PILOT_LOG_ROOT:-/srv/cure/logs/contextweaver_pilot}
instance=${1:-django__django-11490}

mkdir -p "$pilot_root/smoke" "$log_root"
export PATH="/home/ubuntu/.local/bin:$PATH"
export HF_HUB_OFFLINE=1
export HF_DATASETS_OFFLINE=1
export UV_DEFAULT_INDEX="${UV_DEFAULT_INDEX:-https://mirrors.aliyun.com/pypi/simple/}"
export UV_INDEX_URL="${UV_INDEX_URL:-$UV_DEFAULT_INDEX}"
export INSTALL_ACP_SERVERS=false
export OPENHANDS_BUILDKIT_CACHE_MODE=off
export COGTRACE_EXTRACTOR_TIMEOUT=600
export COGTRACE_FINALIZE_TIMEOUT=1900
export WEAVER_VIEW_TIMEOUT=1900

run_policy() {
  local policy=$1
  uv run python "$repo_root/scripts/run_online_openhands.py" \
    /srv/cure/secrets/deepseek.json \
    --instances "$instance" \
    --dataset princeton-nlp/SWE-bench_Verified \
    --split test \
    --workspace docker \
    --output-dir "$pilot_root/smoke/$policy" \
    --context-profile deepseek-512k \
    --condenser-max-tokens 524288 \
    --max-iterations 500 \
    --num-workers 1 \
    --mode shadow \
    --context-policy "$policy" \
    --max-parents 3 \
    --ancestry-size 5 \
    --extractor-config /srv/cure/secrets/deepseek.json \
    >"$log_root/smoke.$policy.log" 2>&1
}

if [ "${1:-}" = "--run" ]; then
  policy=${2:?missing policy}
  case "$policy" in contextweaver|cognitive|cognitive_v2|cognitive_v3) ;; *) exit 2 ;; esac
  instance=${3:-django__django-11490}
  run_policy "$policy"
  exit 0
fi

bash "$repo_root/scripts/select_pilot_builder.sh"
tmux kill-session -t weaver_online_smoke 2>/dev/null || true
tmux new-session -d -s weaver_online_smoke -n contextweaver \
  "cd '$repo_root' && bash scripts/start_contextweaver_smoke.sh --run contextweaver '$instance'"
tmux new-window -t weaver_online_smoke -n cognitive \
  "cd '$repo_root' && bash scripts/start_contextweaver_smoke.sh --run cognitive '$instance'"
tmux list-windows -t weaver_online_smoke
