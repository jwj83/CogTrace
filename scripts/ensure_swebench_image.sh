#!/usr/bin/env bash
set -euo pipefail

instance_id=${1:?usage: ensure_swebench_image.sh INSTANCE_ID}
repo=${instance_id%%__*}
issue=${instance_id#*__}
image="swebench/sweb.eval.x86_64.${repo}_1776_${issue}:latest"
target="docker.io/$image"
lock_root=${CURE_IMAGE_LOCK_ROOT:-/srv/cure/locks/swebench-images}
log_root=${PILOT_LOG_ROOT:-/srv/cure/logs/contextweaver_pilot}
mkdir -p "$lock_root" "$log_root"

exec 9>"$lock_root/$instance_id.lock"
flock 9
if docker image inspect "$target" >/dev/null 2>&1; then
  exit 0
fi

for registry in docker.1ms.run dockerproxy.net; do
  source="$registry/$image"
  printf '%s prefetch instance=%s source=%s\n' \
    "$(date -Is)" "$instance_id" "$source" >> "$log_root/image-prefetch.log"
  if timeout --signal=TERM --kill-after=2m 3600 docker pull "$source" \
      >> "$log_root/image-prefetch.log" 2>&1; then
    docker tag "$source" "$target"
    docker image inspect "$target" >/dev/null
    exit 0
  fi
done

printf '%s prefetch-failed instance=%s\n' "$(date -Is)" "$instance_id" \
  >> "$log_root/image-prefetch.log"
exit 1
