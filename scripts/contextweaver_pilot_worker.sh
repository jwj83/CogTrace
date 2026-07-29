#!/usr/bin/env bash
set -euo pipefail

policy=${1:?usage: contextweaver_pilot_worker.sh contextweaver|cognitive|cognitive_v2|cognitive_v3}
case "$policy" in contextweaver|cognitive|cognitive_v2|cognitive_v3) ;; *) exit 2 ;; esac

repo_root=${CURE_REPO_ROOT:-/srv/cure/repo}
pilot_root=${PILOT_ROOT:-/srv/cure/runs/contextweaver_pilot}
log_root=${PILOT_LOG_ROOT:-/srv/cure/logs/contextweaver_pilot}
queue_root="$pilot_root/queue"
policy_root="$pilot_root/$policy"
run_mode=shadow
[ "$policy" = cognitive_v3 ] && run_mode=intervene
mkdir -p "$policy_root" "$log_root" "$queue_root"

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
# Cognitive context construction adds support-model calls between agent
# actions.  The OpenHands benchmark defaults to a one-hour wall-clock limit,
# which can truncate otherwise healthy 100+ action trajectories even though
# the shared 500-step cap has not been reached.  Use the same three-hour
# per-instance wall-clock ceiling for both Pilot conditions; this changes no
# model, tool, action, token, or step budget.
export CONVERSATION_TIMEOUT=${CONVERSATION_TIMEOUT:-10800}

completed_ids() {
  local root=$1 selection=$2 destination rows
  rows=$(mktemp)
  python3 "$repo_root/scripts/collect_pilot_rows.py" \
    "$root" "$selection" "$rows" \
    --require-weaver-artifacts --allow-missing >/dev/null
  destination=$(mktemp)
  python3 - "$rows" > "$destination" <<'PY'
import json,sys
for line in open(sys.argv[1],encoding='utf-8'):
    print(json.loads(line)['instance_id'])
PY
  rm -f "$rows"
  cat "$destination"
  rm -f "$destination"
}

next_attempt_index() {
  local root=$1 path name value max=0
  for path in "$root"/attempt_*; do
    [ -d "$path" ] || continue
    name=${path##*/}
    value=${name#attempt_}
    case "$value" in
      ''|*[!0-9]*) continue ;;
    esac
    if [ "$value" -gt "$max" ]; then
      max=$value
    fi
  done
  printf '%s\n' "$((max + 1))"
}

for batch_file in "$queue_root"/batch_[0-9][0-9][0-9]; do
  batch=$(basename "$batch_file")
  output="$policy_root/$batch"
  done_marker="$queue_root/${batch}.${policy}.done"
  [ -f "$done_marker" ] && continue
  attempts=0
  while [ "$attempts" -lt 2 ]; do
    attempts=$((attempts + 1))
    run_index=$(next_attempt_index "$output")
    completed=$(mktemp)
    completed_ids "$output" "$batch_file" > "$completed"
    mapfile -t pending < <(grep -Fvx -f "$completed" "$batch_file" || true)
    rm -f "$completed"
    [ "${#pending[@]}" -gt 0 ] || break
    bash "$repo_root/scripts/select_pilot_builder.sh" \
      >> "$log_root/status.log" 2>&1
    printf '%s policy=%s batch=%s retry=%s run_index=%s pending=%s\n' \
      "$(date -Is)" "$policy" "$batch" "$attempts" "$run_index" "${#pending[@]}" \
      >> "$log_root/status.log"
    timeout --signal=TERM --kill-after=10m 24h \
      uv run python "$repo_root/scripts/run_online_openhands.py" \
        /srv/cure/secrets/deepseek.json \
        --instances "${pending[@]}" \
        --dataset princeton-nlp/SWE-bench_Verified \
        --split test \
        --workspace docker \
        --output-dir "$output/attempt_$run_index" \
        --context-profile deepseek-512k \
        --condenser-max-tokens 524288 \
        --max-iterations 500 \
        --num-workers 2 \
        --mode "$run_mode" \
        --context-policy "$policy" \
        --max-parents 3 \
        --ancestry-size 5 \
        --extractor-config /srv/cure/secrets/deepseek.json \
        >> "$log_root/${batch}.${policy}.stdout.log" \
        2>> "$log_root/${batch}.${policy}.stderr.log" || true
  done
  completed=$(mktemp)
  completed_ids "$output" "$batch_file" > "$completed"
  if grep -Fvx -f "$completed" "$batch_file" | grep -q .; then
    grep -Fvx -f "$completed" "$batch_file" \
      > "$queue_root/${batch}.${policy}.failed"
    rm -f "$completed"
    exit 1
  fi
  rm -f "$completed"
  touch "$done_marker"
  printf '%s policy=%s batch=%s done\n' "$(date -Is)" "$policy" "$batch" \
    >> "$log_root/status.log"
done
