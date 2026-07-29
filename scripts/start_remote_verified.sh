#!/usr/bin/env bash
set -euo pipefail

repo_root="${CURE_REPO_ROOT:-/srv/cure/repo}"
run_root="${CURE_RUN_ROOT:-/srv/cure/runs/verified_remaining_shadow}"
log_root="${CURE_LOG_ROOT:-/srv/cure/logs/verified_remaining_shadow}"
selection="${CURE_SELECTION:-$repo_root/configs/experiments/verified_remaining_460.txt}"
main_session="${CURE_TMUX_SESSION:-cure_verified_all}"
guard_session="${CURE_DISK_TMUX_SESSION:-cure_disk_guard}"

mkdir -p "$run_root" "$log_root"

# Selection files may be copied from Windows. A trailing carriage return would
# silently become part of every SWE-bench instance ID.
sed -i 's/\r$//' "$selection"

tmux kill-session -t "$main_session" 2>/dev/null || true
tmux kill-session -t "$guard_session" 2>/dev/null || true

tmux new-session -d -s "$main_session" \
  "cd '$repo_root' && exec ./scripts/remote_verified_remaining.sh >> '$log_root/supervisor.log' 2>&1"

sleep 2
tmux new-session -d -s "$guard_session" \
  "CURE_TMUX_SESSION='$main_session' CURE_LOG_ROOT='$log_root' exec '$repo_root/scripts/remote_verified_disk_guard.sh'"

sleep 2
tmux has-session -t "$main_session"
tmux has-session -t "$guard_session"

printf 'started main_session=%s guard_session=%s\n' "$main_session" "$guard_session"
tmux ls
