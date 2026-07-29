#!/usr/bin/env bash
set -euo pipefail

repo_root="${CURE_REPO_ROOT:-/srv/cure/repo}"
run_root="${CURE_RUN_ROOT:-/srv/cure/runs/verified_remaining_shadow}"
log_root="${CURE_LOG_ROOT:-/srv/cure/logs/verified_remaining_shadow}"
selection="${CURE_SELECTION:-$repo_root/configs/experiments/verified_remaining_460.txt}"
queue_root="$run_root/queue"
log="$log_root/scale_switch.log"

echo "$(date -Is) waiting batch_000" >> "$log"
while [ ! -f "$queue_root/batch_000.done" ]; do
  sleep 10
done

echo "$(date -Is) batch_000 complete; switching to batch_size=8 workers=8" >> "$log"
tmux kill-session -t cure_verified_all 2>/dev/null || true
pkill -TERM -f '[r]un_online_openhands.py' 2>/dev/null || true
pkill -TERM -f '[s]webench-infer' 2>/dev/null || true
pkill -TERM -f '[d]ocker buildx build.*eval-agent-server' 2>/dev/null || true
sleep 5
pkill -KILL -f '[r]un_online_openhands.py' 2>/dev/null || true
pkill -KILL -f '[s]webench-infer' 2>/dev/null || true
pkill -KILL -f '[d]ocker buildx build.*eval-agent-server' 2>/dev/null || true
docker ps -q --filter name=agent-server- | xargs -r docker stop -t 5 >/dev/null 2>&1 || true

# The old supervisor may have opened batch_001 before it was stopped. Preserve
# that directory as a diagnostic artifact; it is not part of the formal run.
if [ -d "$run_root/batch_001" ]; then
  mv "$run_root/batch_001" \
    "$run_root/batch_001_pre_scale_$(date +%Y%m%d_%H%M%S)"
fi

# Preserve the completed first four instances. Rebuild only the pending queue
# as groups of eight to reduce dataset/bootstrap overhead.
for path in "$queue_root"/batch_[0-9][0-9][0-9]*; do
  [ -e "$path" ] || continue
  case "$(basename "$path")" in
    batch_000|batch_000.done) continue ;;
  esac
  rm -f -- "$path"
done
tail -n +5 "$selection" | split -d -a 3 --numeric-suffixes=1 -l 8 - \
  "$queue_root/batch_"

printf '%s\tscale-switch\tdone\tworkers=8,batch=8\n' "$(date -Is)" \
  >> "$log_root/batches.tsv"
echo "$(date -Is) queue rebuilt; restarting" >> "$log"

export CURE_BATCH_SIZE=8
export CURE_NUM_WORKERS=8
exec "$repo_root/scripts/start_remote_verified.sh"
