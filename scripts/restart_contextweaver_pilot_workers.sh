#!/usr/bin/env bash
set -euo pipefail

repo_root=${CURE_REPO_ROOT:-/srv/cure/repo}
session=${PILOT_TMUX_SESSION:-cure_weaver_pilot}

# Replace only the two rollout panes. Coordinator and cleanup keep their state.
# The delay gives us a quiet interval to terminate orphaned process trees and
# task containers left by the previous panes.
tmux respawn-pane -k -t "$session:contextweaver" \
  "sleep 20; cd '$repo_root' && exec bash scripts/contextweaver_pilot_worker.sh contextweaver"
tmux respawn-pane -k -t "$session:cognitive" \
  "sleep 20; cd '$repo_root' && exec bash scripts/contextweaver_pilot_worker.sh cognitive"

sleep 2
pkill -TERM -f 'run_online_openhands.py.*contextweaver_pilot' 2>/dev/null || true
pkill -TERM -f 'swebench-infer.*contextweaver_pilot' 2>/dev/null || true

mapfile -t containers < <(docker ps -q --filter 'name=agent-server-')
if ((${#containers[@]})); then
  docker stop "${containers[@]}" >/dev/null
fi

sleep 22
tmux list-windows -t "$session"
pgrep -af 'run_online_openhands.py.*contextweaver_pilot' || true
