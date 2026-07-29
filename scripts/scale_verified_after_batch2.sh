#!/usr/bin/env bash
set -euo pipefail

repo_root="${CURE_REPO_ROOT:-/srv/cure/repo}"
run_root="${CURE_RUN_ROOT:-/srv/cure/runs/verified_remaining_shadow}"
log_root="${CURE_LOG_ROOT:-/srv/cure/logs/verified_remaining_shadow}"
selection="${CURE_SELECTION:-$repo_root/configs/experiments/verified_remaining_460.txt}"
queue_root="$run_root/queue"
log="$log_root/scale_to_16.log"

echo "$(date -Is) waiting batch_002" >> "$log"
while [ ! -f "$queue_root/batch_002.done" ]; do
  sleep 5
done

# The first 20 instances are now durable: 4 + 8 + 8. Stop the supervisor
# before it can duplicate the next queue entry, then regroup only the pending
# 440 instances into batches of sixteen.
echo "$(date -Is) batch_002 complete; switching workers=16 batch=16" >> "$log"
tmux kill-session -t cure_queue_watchdog 2>/dev/null || true
tmux kill-session -t cure_verified_prefetch 2>/dev/null || true
tmux kill-session -t cure_verified_all 2>/dev/null || true
pkill -TERM -f '[r]un_online_openhands.py' 2>/dev/null || true
pkill -TERM -f '[s]webench-infer' 2>/dev/null || true
pkill -TERM -f '[d]ocker buildx build.*eval-agent-server' 2>/dev/null || true
sleep 5
pkill -KILL -f '[r]un_online_openhands.py' 2>/dev/null || true
pkill -KILL -f '[s]webench-infer' 2>/dev/null || true
pkill -KILL -f '[d]ocker buildx build.*eval-agent-server' 2>/dev/null || true
docker ps -q --filter name=agent-server- | xargs -r docker stop -t 5 \
  >/dev/null 2>&1 || true

if [ -d "$run_root/batch_003" ]; then
  mv "$run_root/batch_003" \
    "$run_root/batch_003_pre_scale_$(date +%Y%m%d_%H%M%S)"
fi

for path in "$queue_root"/batch_[0-9][0-9][0-9]*; do
  [ -e "$path" ] || continue
  case "$(basename "$path")" in
    batch_000|batch_000.done|batch_001|batch_001.done|batch_002|batch_002.done)
      continue
      ;;
  esac
  rm -f -- "$path"
done

tail -n +21 "$selection" | split -d -a 3 --numeric-suffixes=3 -l 16 - \
  "$queue_root/batch_"

actual=$(find "$queue_root" -maxdepth 1 -type f \
  -name 'batch_[0-9][0-9][0-9]' -exec cat {} + | grep -cve '^[[:space:]]*$')
if [ "$actual" -ne 460 ]; then
  echo "$(date -Is) queue validation failed: expected=460 actual=$actual" >> "$log"
  exit 2
fi

printf '%s\tscale-switch\tdone\tworkers=16,batch=16\n' "$(date -Is)" \
  >> "$log_root/batches.tsv"
echo "$(date -Is) queue rebuilt; restarting" >> "$log"

"$repo_root/scripts/start_remote_verified.sh" >> "$log" 2>&1
tmux new-session -d -s cure_verified_prefetch \
  "cd '$repo_root' && exec ./scripts/remote_verified_prefetcher.sh"
tmux new-session -d -s cure_queue_watchdog \
  "cd '$repo_root' && exec ./scripts/remote_verified_watchdog.sh"
echo "$(date -Is) scale complete" >> "$log"
