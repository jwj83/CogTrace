#!/usr/bin/env bash
set -uo pipefail

repo_root="${CURE_REPO_ROOT:-/srv/cure/repo}"
run_root="${CURE_RUN_ROOT:-/srv/cure/runs/verified_remaining_shadow}"
log_root="${CURE_LOG_ROOT:-/srv/cure/logs/verified_remaining_shadow}"
main_session="${CURE_TMUX_SESSION:-cure_verified_all}"
prefetch_session="${CURE_PREFETCH_SESSION:-cure_verified_prefetch}"
interval="${CURE_WATCHDOG_INTERVAL:-300}"
log="$log_root/queue_watchdog.log"

mkdir -p "$log_root"

while true; do
  total=$(find "$run_root/queue" -maxdepth 1 -type f \
    -name 'batch_[0-9][0-9][0-9]' 2>/dev/null | wc -l)
  done_count=$(find "$run_root/queue" -maxdepth 1 -type f \
    -name 'batch_[0-9][0-9][0-9].done' 2>/dev/null | wc -l)
  failed_count=$(find "$run_root/queue" -maxdepth 1 -type f \
    -name 'batch_[0-9][0-9][0-9].failed' 2>/dev/null | wc -l)

  printf '%s total=%s done=%s failed=%s\n' "$(date -Is)" \
    "$total" "$done_count" "$failed_count" >> "$log"

  if [ "$total" -gt 0 ] && [ "$done_count" -ge "$total" ]; then
    echo "$(date -Is) queue-complete" >> "$log"
    exit 0
  fi

  if ! tmux has-session -t "$main_session" 2>/dev/null; then
    # Do not start a duplicate supervisor while a detached benchmark child is
    # still alive.  A later watchdog pass will recover after it exits.
    if ps -C swebench-infer -o args= 2>/dev/null | grep -q '/srv/cure/runs/verified_remaining_shadow/batch_'; then
      echo "$(date -Is) main-missing-but-infer-alive" >> "$log"
    else
      echo "$(date -Is) main-missing restart" >> "$log"
      "$repo_root/scripts/start_remote_verified.sh" >> "$log" 2>&1 || true
    fi
  fi

  if tmux has-session -t "$main_session" 2>/dev/null \
    && ! tmux has-session -t "$prefetch_session" 2>/dev/null \
    && [ -x "$repo_root/scripts/remote_verified_prefetcher.sh" ]; then
    echo "$(date -Is) prefetch-missing restart" >> "$log"
    tmux new-session -d -s "$prefetch_session" \
      "cd '$repo_root' && exec ./scripts/remote_verified_prefetcher.sh"
  fi

  sleep "$interval"
done
