#!/usr/bin/env bash
set -uo pipefail

run_root="${CURE_RUN_ROOT:-/srv/cure/runs/verified_remaining_shadow}"
log_root="${CURE_LOG_ROOT:-/srv/cure/logs/verified_remaining_shadow}"
queue_root="$run_root/queue"
session="${CURE_TMUX_SESSION:-cure_verified_all}"
parallel="${CURE_PREFETCH_WORKERS:-2}"
poll_seconds="${CURE_PREFETCH_POLL_SECONDS:-60}"
log="$log_root/prefetch.log"

mkdir -p "$log_root"

pull_instance() {
  local instance="$1" repo issue image
  repo=${instance%%__*}
  issue=${instance#*__}
  image="docker.io/swebench/sweb.eval.x86_64.${repo}_1776_${issue}:latest"
  printf '%s START %s\n' "$(date -Is)" "$image" >> "$log"
  if docker pull "$image" >> "$log" 2>&1; then
    printf '%s DONE %s\n' "$(date -Is)" "$image" >> "$log"
  else
    printf '%s FAIL %s\n' "$(date -Is)" "$image" >> "$log"
    return 1
  fi
}
export -f pull_instance
export log

while tmux has-session -t "$session" 2>/dev/null; do
  pending=()
  for batch_file in "$queue_root"/batch_[0-9][0-9][0-9]; do
    [ -e "$batch_file" ] || continue
    batch_name=$(basename "$batch_file")
    [ -f "$queue_root/${batch_name}.done" ] && continue
    pending+=("$batch_file")
  done

  # The first pending batch belongs to the main runner. Stay exactly one batch
  # ahead so downloads overlap inference without filling the whole disk.
  if [ "${#pending[@]}" -ge 2 ]; then
    next_batch=${pending[1]}
    next_name=$(basename "$next_batch")
    marker="$queue_root/${next_name}.prefetched"
    if [ ! -f "$marker" ]; then
      printf '%s PREFETCH %s count=%s\n' \
        "$(date -Is)" "$next_name" "$(grep -cve '^[[:space:]]*$' "$next_batch")" \
        >> "$log"
      if xargs -r -P "$parallel" -n 1 bash -c 'pull_instance "$1"' _ < "$next_batch"; then
        touch "$marker"
        printf '%s PREFETCH_DONE %s\n' "$(date -Is)" "$next_name" >> "$log"
      else
        printf '%s PREFETCH_RETRY %s\n' "$(date -Is)" "$next_name" >> "$log"
      fi
    fi
  fi
  sleep "$poll_seconds"
done

printf '%s session-ended\n' "$(date -Is)" >> "$log"
