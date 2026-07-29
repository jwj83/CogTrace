#!/usr/bin/env bash
set -u
export PATH="/home/ubuntu/.local/bin:$PATH"
cd /srv/cure/repo || exit 1

log=/srv/cure/logs/pilot40_image_prefetch.log
status=/srv/cure/logs/pilot40_image_status.tsv
: > "$status"

while read -r instance_id; do
  [ -n "$instance_id" ] || continue
  repo=${instance_id%%__*}
  issue=${instance_id#*__}
  image="swebench/sweb.eval.x86_64.${repo}_1776_${issue}:latest"
  target="docker.io/${image}"

  if docker image inspect "$target" >/dev/null 2>&1; then
    printf '%s\t%s\t%s\n' "$instance_id" ready "$target" | tee -a "$status"
    continue
  fi

  success=0
  for registry in docker.1ms.run docker.1panel.live; do
    source="${registry}/${image}"
    attempts=2
    [ "$registry" = "docker.1panel.live" ] && attempts=10
    for attempt in $(seq 1 "$attempts"); do
      echo "$(date -Is) pull $instance_id attempt=$attempt source=$source" | tee -a "$log"
      if timeout 3600 docker pull "$source" >> "$log" 2>&1; then
        docker tag "$source" "$target"
        printf '%s\t%s\t%s\n' "$instance_id" ready "$target" | tee -a "$status"
        success=1
        break 2
      fi
      echo "$(date -Is) pull failed $instance_id attempt=$attempt source=$source" | tee -a "$log"
      sleep 30
    done
  done
  if [ "$success" -ne 1 ]; then
    printf '%s\t%s\t%s\n' "$instance_id" failed "$image" | tee -a "$status"
    echo "Prefetch stopped; no benchmark rollout was started." | tee -a "$log"
    exit 2
  fi
done < configs/experiments/pilot_40_verified.txt

echo "$(date -Is) all 40 task images ready; starting shadow pilot" | tee -a "$log"
exec /srv/cure/repo/scripts/remote_pilot40_spanid.sh
