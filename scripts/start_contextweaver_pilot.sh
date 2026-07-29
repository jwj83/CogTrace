#!/usr/bin/env bash
set -euo pipefail

repo_root=${CURE_REPO_ROOT:-/srv/cure/repo}
pilot_root=${PILOT_ROOT:-/srv/cure/runs/contextweaver_pilot}
log_root=${PILOT_LOG_ROOT:-/srv/cure/logs/contextweaver_pilot}
selection="$repo_root/configs/experiments/contextweaver_pilot20.txt"
queue_root="$pilot_root/queue"
mkdir -p "$queue_root" "$log_root"

[ "$(grep -cve '^[[:space:]]*$' "$selection")" -eq 20 ]
if ! compgen -G "$queue_root/batch_[0-9][0-9][0-9]" >/dev/null; then
  split -d -a 3 -l 4 "$selection" "$queue_root/batch_"
fi

# Keep the original 460-task queue paused during this controlled pilot.
for session in cure_verified_all cure_disk_guard cure_verified_prefetch; do
  tmux kill-session -t "$session" 2>/dev/null || true
done
bash "$repo_root/scripts/select_pilot_builder.sh"

tmux kill-session -t cure_weaver_pilot 2>/dev/null || true
tmux new-session -d -s cure_weaver_pilot -n contextweaver \
  "cd '$repo_root' && bash scripts/contextweaver_pilot_worker.sh contextweaver"
tmux new-window -t cure_weaver_pilot -n cognitive \
  "cd '$repo_root' && bash scripts/contextweaver_pilot_worker.sh cognitive"
tmux new-window -t cure_weaver_pilot -n coordinator \
  "cd '$repo_root' && bash scripts/contextweaver_pilot_coordinator.sh"
tmux new-window -t cure_weaver_pilot -n cleanup \
  "cd '$repo_root' && bash scripts/contextweaver_pilot_cleanup_loop.sh"

printf '%s pilot-started\n' "$(date -Is)" >> "$log_root/status.log"
tmux list-windows -t cure_weaver_pilot
