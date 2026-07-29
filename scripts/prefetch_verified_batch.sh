#!/usr/bin/env bash
set -euo pipefail

if [ "$#" -lt 2 ] || [ "$#" -gt 3 ]; then
  echo "usage: $0 QUEUE_FILE LOG_FILE [PARALLEL]" >&2
  exit 2
fi

queue_file=$1
log=$2
parallel=${3:-2}

[ -f "$queue_file" ] || { echo "missing queue file: $queue_file" >&2; exit 2; }
mkdir -p "$(dirname "$log")"

pull_instance() {
  local instance=$1 repo issue image
  repo=${instance%%__*}
  issue=${instance#*__}
  image="docker.io/swebench/sweb.eval.x86_64.${repo}_1776_${issue}:latest"
  printf '%s START %s\n' "$(date -Is)" "$image" >> "$log"
  if docker pull "$image" >> "$log" 2>&1; then
    printf '%s DONE %s\n' "$(date -Is)" "$image" >> "$log"
  else
    printf '%s FAIL %s\n' "$(date -Is)" "$image" >> "$log"
    return 1
  fi
}
export -f pull_instance
export log

printf '%s PREFETCH_START queue=%s parallel=%s\n' \
  "$(date -Is)" "$queue_file" "$parallel" >> "$log"
xargs -r -P "$parallel" -n 1 bash -c 'pull_instance "$1"' _ < "$queue_file"
printf '%s PREFETCH_COMPLETE queue=%s\n' "$(date -Is)" "$queue_file" >> "$log"
