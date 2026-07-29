#!/usr/bin/env bash
set -euo pipefail

repo_root=${CURE_REPO_ROOT:-/srv/cure/repo}
pilot_root=${PILOT_ROOT:-/srv/cure/runs/contextweaver_pilot}
log_root=${PILOT_LOG_ROOT:-/srv/cure/logs/contextweaver_pilot}

while tmux has-session -t cure_v2_slim_smoke 2>/dev/null; do
  sleep 60
done

if ! python3 "$repo_root/scripts/validate_cognitive_v2_smoke.py" \
  "$pilot_root/smoke/cognitive_v2" --instance django__django-12965 \
  > "$log_root/cognitive_v2_smoke_validation.json" 2>&1; then
  touch "$pilot_root/cognitive_v2_smoke.failed"
  exit 1
fi

rm -f "$pilot_root/queue"/batch_*.cognitive_v2.{done,failed,evaluated}
rm -rf "$pilot_root/cognitive_v2" "$pilot_root/eval_v2"
tmux kill-session -t cure_v2_slim_pilot 2>/dev/null || true
tmux new-session -d -s cure_v2_slim_pilot -n rollout \
  "cd '$repo_root' && exec bash scripts/contextweaver_pilot_worker.sh cognitive_v2"
tmux new-window -t cure_v2_slim_pilot -n evaluator \
  "cd '$repo_root' && exec bash scripts/cognitive_v2_coordinator.sh"
