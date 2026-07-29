#!/usr/bin/env bash
set -euo pipefail

repo_root=${CURE_REPO_ROOT:-/srv/cure/repo}
pilot_root=${PILOT_ROOT:-/srv/cure/runs/contextweaver_pilot}
log_root=${PILOT_LOG_ROOT:-/srv/cure/logs/contextweaver_pilot}
queue_root="$pilot_root/queue"
min_age=${PILOT_IMAGE_MIN_AGE_SECONDS:-3600}
mkdir -p "$log_root"
log="$log_root/cleanup.log"

for batch_file in "$queue_root"/batch_[0-9][0-9][0-9]; do
  batch=$(basename "$batch_file")
  marker="$queue_root/${batch}.cleanup.done"
  [ -f "$marker" ] && continue
  ready=1
  for condition in baseline contextweaver cognitive; do
    [ -f "$queue_root/${batch}.${condition}.evaluated" ] || ready=0
  done
  [ "$ready" -eq 1 ] || continue

  batch_pending=0
  while IFS= read -r instance_id; do
    [ -n "$instance_id" ] || continue
    repo=${instance_id%%__*}
    issue=${instance_id#*__}
    token="${repo}_1776_${issue}"
    now=$(date +%s)
    while read -r image_id; do
      tags=$(docker image inspect --format '{{join .RepoTags " "}}' "$image_id" 2>/dev/null || true)
      case "$tags" in *"$token"*) ;; *) continue ;; esac
      if [ -n "$(docker ps -aq --filter ancestor="$image_id")" ]; then
        batch_pending=1
        continue
      fi
      created=$(docker image inspect --format '{{.Created}}' "$image_id" 2>/dev/null || true)
      created_epoch=$(date -d "$created" +%s 2>/dev/null || echo "$now")
      age=$((now-created_epoch))
      if [ "$age" -lt "$min_age" ]; then
        batch_pending=1
        continue
      fi
      printf '%s remove instance=%s image=%s age=%s tags=%s\n' \
        "$(date -Is)" "$instance_id" "$image_id" "$age" "$tags" >> "$log"
      docker image rm -f "$image_id" >> "$log" 2>&1 || true
      if docker image inspect "$image_id" >/dev/null 2>&1; then
        batch_pending=1
      fi
    done < <(docker image ls --no-trunc --format '{{.ID}}' | sort -u)
  done < "$batch_file"
  [ "$batch_pending" -eq 0 ] || continue
  docker image prune -f >> "$log" 2>&1 || true
  docker builder prune -f --filter until=2h >> "$log" 2>&1 || true
  touch "$marker"
done

df -h / >> "$log"
docker system df >> "$log"
