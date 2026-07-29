#!/usr/bin/env bash
set -euo pipefail

log() {
  printf '%s %s\n' "$(date -Is)" "$*"
}

remove_image_family() {
  local reference="$1"
  local label="$2"
  local image_id container_ids

  while IFS= read -r image_id; do
    [[ -n "$image_id" ]] || continue

    if [[ -n "$(docker ps -q --filter "ancestor=$image_id")" ]]; then
      log "skip running $label image $image_id"
      continue
    fi

    container_ids="$(docker ps -aq --filter "ancestor=$image_id")"
    if [[ -n "$container_ids" ]]; then
      log "remove stopped containers for $label image $image_id"
      # shellcheck disable=SC2086
      docker rm $container_ids >/dev/null
    fi

    log "remove completed $label image $image_id"
    docker image rm -f "$image_id" >/dev/null
  done < <(docker image ls --filter "reference=$reference" --format '{{.ID}}' | sort -u)
}

log "disk before cleanup"
df -h /

# SWE-bench task images are instance-specific and are not needed after the
# corresponding run has finished. Removing an image ID also removes mirror
# aliases that point at the same image layers.
remove_image_family 'swebench/sweb.eval*' 'SWE-bench task'

# OpenHands builds these images for individual agent-server environments.
remove_image_family 'ghcr.io/openhands/eval-agent-server*' 'OpenHands agent-server'

log "remove unreferenced build cache older than two hours"
docker builder prune -af --filter until=2h

log "disk after cleanup"
df -h /
docker system df
