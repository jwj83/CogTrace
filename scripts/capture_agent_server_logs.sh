#!/usr/bin/env bash
set -euo pipefail

output_dir=${1:-/srv/cure/logs/contextweaver_pilot/agent-server-capture}
mkdir -p "$output_dir"
declare -A seen=()

while true; do
  while IFS= read -r container; do
    [ -n "$container" ] || continue
    [ -z "${seen[$container]:-}" ] || continue
    seen[$container]=1
    docker logs -f --timestamps "$container" \
      > "$output_dir/$container.log" 2>&1 &
  done < <(docker ps --filter name=agent-server --format '{{.Names}}')
  sleep 0.2
done
