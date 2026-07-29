#!/usr/bin/env bash
set -u
log=/srv/cure/logs/disk_guard.log

cleanup_completed_agent_images() {
  now=$(date +%s)
  docker image ls \
    --filter reference=ghcr.io/openhands/eval-agent-server \
    --format '{{.ID}}' | sort -u | while read -r image_id; do
      [ -n "$image_id" ] || continue
      created=$(docker image inspect --format '{{.Created}}' "$image_id" 2>/dev/null) || continue
      created_epoch=$(date -d "$created" +%s 2>/dev/null) || continue
      age=$((now - created_epoch))
      [ "$age" -ge 3600 ] || continue
      if [ -z "$(docker ps -aq --filter ancestor="$image_id")" ]; then
        echo "$(date -Is) removing completed agent image $image_id age=${age}s" >> "$log"
        # The same completed agent image can carry multiple generated tags.
        # It is safe to remove all of them after confirming no container uses it.
        docker image rm -f "$image_id" >> "$log" 2>&1 || true
      fi
    done
}

while tmux has-session -t cure_pilot40 2>/dev/null; do
  cleanup_completed_agent_images
  available_kb=$(df --output=avail /srv | tail -1 | tr -d ' ')
  echo "$(date -Is) available_kb=$available_kb" >> "$log"
  if [ "$available_kb" -lt 62914560 ]; then
    echo "$(date -Is) low-space build-cache cleanup" >> "$log"
    docker builder prune -f --filter until=2h >> "$log" 2>&1 || true
  fi
  sleep 600
done

cleanup_completed_agent_images
echo "$(date -Is) pilot ended; disk guard exiting" >> "$log"
