#!/usr/bin/env bash
set -euo pipefail

repo_root=${CURE_REPO_ROOT:-/srv/cure/repo}
pilot_root=${PILOT_ROOT:-/srv/cure/runs/contextweaver_pilot}
queue_root="$pilot_root/queue"
interval=${PILOT_CLEANUP_INTERVAL_SECONDS:-600}

while true; do
  bash "$repo_root/scripts/contextweaver_pilot_cleanup.sh"
  batch_count=$(find "$queue_root" -maxdepth 1 -type f -name 'batch_[0-9][0-9][0-9]' | wc -l)
  cleaned_count=$(find "$queue_root" -maxdepth 1 -type f -name 'batch_[0-9][0-9][0-9].cleanup.done' | wc -l)
  if [ -f "$queue_root/pilot.complete" ] && [ "$batch_count" -gt 0 ] && \
     [ "$cleaned_count" -eq "$batch_count" ]; then
    break
  fi
  sleep "$interval"
done
