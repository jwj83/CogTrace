#!/usr/bin/env bash
set -uo pipefail

session="${CURE_TMUX_SESSION:-cure_verified_all}"
log_root="${CURE_LOG_ROOT:-/srv/cure/logs/verified_remaining_shadow}"
run_root="${CURE_RUN_ROOT:-/srv/cure/runs/verified_remaining_shadow}"
min_image_age_seconds="${CURE_IMAGE_CLEANUP_MIN_AGE_SECONDS:-3600}"
mkdir -p "$log_root"
log="$log_root/disk_guard.log"

completed_image_tokens() {
  python3 - "$run_root" <<'PY'
import glob
import json
import os
import sys

root = sys.argv[1]
tokens = set()
for path in glob.glob(os.path.join(root, "batch_*", "**", "output.jsonl"), recursive=True):
    try:
        with open(path, encoding="utf-8") as stream:
            for line in stream:
                try:
                    instance_id = json.loads(line).get("instance_id")
                except (json.JSONDecodeError, AttributeError):
                    continue
                if instance_id and "__" in instance_id:
                    repo, issue = instance_id.split("__", 1)
                    tokens.add(f"{repo}_1776_{issue}")
    except OSError:
        continue
print("\n".join(sorted(tokens)))
PY
}

cleanup_completed_images() {
  local now image_id created created_epoch age refs tags token matched
  local completed_file
  completed_file=$(mktemp)
  completed_image_tokens > "$completed_file"
  now=$(date +%s)

  # Inspect each image ID once. An image is removable only when its instance
  # has a durable output row, it is at least one hour old, and no running or
  # stopped container references it. This avoids deleting a freshly built
  # image in the short gap before its Agent container starts.
  docker image ls --no-trunc --format '{{.ID}}' | sort -u | while read -r image_id; do
    [ -n "$image_id" ] || continue
    tags=$(docker image inspect --format '{{join .RepoTags " "}}' "$image_id" 2>/dev/null || true)
    case "$tags" in
      *ghcr.io/openhands/eval-agent-server*|*swebench/sweb.eval.x86_64.*) ;;
      *) continue ;;
    esac

    matched=0
    while read -r token; do
      [ -n "$token" ] || continue
      case "$tags" in *"$token"*) matched=1; break ;; esac
    done < "$completed_file"
    [ "$matched" -eq 1 ] || continue

    created=$(docker image inspect --format '{{.Created}}' "$image_id" 2>/dev/null || true)
    created_epoch=$(date -d "$created" +%s 2>/dev/null || echo "$now")
    age=$((now - created_epoch))
    [ "$age" -ge "$min_image_age_seconds" ] || continue

    refs=$(docker ps -aq --filter ancestor="$image_id")
    [ -z "$refs" ] || continue
    echo "$(date -Is) remove-completed-image image=$image_id age=$age tags=$tags" >> "$log"
    docker image rm -f "$image_id" >> "$log" 2>&1 || true
  done
  rm -f "$completed_file"
}

while tmux has-session -t "$session" 2>/dev/null; do
  cleanup_completed_images
  available_kb=$(df --output=avail /srv 2>/dev/null | tail -1 | tr -d ' ')
  if [ -z "$available_kb" ]; then
    available_kb=$(df --output=avail / | tail -1 | tr -d ' ')
  fi
  echo "$(date -Is) available_kb=$available_kb" >> "$log"
  if [ "$available_kb" -lt 62914560 ]; then
    echo "$(date -Is) low-space cleanup" >> "$log"
    docker image prune -f >> "$log" 2>&1 || true
    docker builder prune -f --filter until=2h >> "$log" 2>&1 || true
  fi
  sleep 600
done

cleanup_completed_images
echo "$(date -Is) session-ended" >> "$log"
