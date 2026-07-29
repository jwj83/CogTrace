#!/usr/bin/env bash
set -euo pipefail

repo_root=${CURE_REPO_ROOT:-/srv/cure/repo}
proxy_url=${CURE_REVERSE_PROXY_URL:-http://127.0.0.1:17891}
proxy_code=$(timeout 10 curl -sS -o /dev/null -w '%{http_code}' \
  --proxy "$proxy_url" https://registry-1.docker.io/v2/ 2>/dev/null || true)

docker update --restart=no cure-registry-cache >/dev/null 2>&1 || true
if [ "$proxy_code" = "401" ] && \
   docker buildx inspect openhands-builder >/dev/null 2>&1; then
  docker start cure-registry-cache >/dev/null 2>&1 || true
  for _ in 1 2 3 4 5; do
    if curl -fsS http://127.0.0.1:5000/v2/ >/dev/null 2>&1; then
      docker buildx use openhands-builder
      printf 'builder=openhands-builder transport=reverse-proxy-cache\n'
      exit 0
    fi
    sleep 1
  done
fi

timeout 10 docker stop -t 1 cure-registry-cache >/dev/null 2>&1 || true
if docker buildx inspect cure-pilot-builder >/dev/null 2>&1; then
  docker buildx use cure-pilot-builder
else
  docker buildx create \
    --name cure-pilot-builder \
    --driver docker-container \
    --driver-opt network=host \
    --config "$repo_root/configs/server/buildkitd-pilot.toml" \
    --use
fi
docker buildx inspect cure-pilot-builder --bootstrap >/dev/null
printf 'builder=cure-pilot-builder transport=domestic-mirrors\n'
