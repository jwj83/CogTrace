#!/usr/bin/env bash
set -u

export PATH="/home/ubuntu/.local/bin:$PATH"
cd /srv/cure/repo || exit 1

log=/srv/cure/logs/pilot40_image_prefetch.log
status=/srv/cure/logs/pilot40_image_status.tsv
deferred=/srv/cure/logs/pilot40_image_deferred.tsv
done_marker=/srv/cure/logs/pilot40_prefetch.done

touch "$status" "$deferred"
rm -f "$done_marker"

while read -r instance_id; do
  [ -n "$instance_id" ] || continue
  repo=${instance_id%%__*}
  issue=${instance_id#*__}
  image="swebench/sweb.eval.x86_64.${repo}_1776_${issue}:latest"
  target="docker.io/${image}"

  if docker image inspect "$target" >/dev/null 2>&1; then
    if ! awk -F '\t' -v id="$instance_id" '$1 == id && $2 == "ready" {found=1} END {exit !found}' "$status"; then
      printf '%s\t%s\t%s\n' "$instance_id" ready "$target" | tee -a "$status"
    fi
    continue
  fi

  echo "$(date -Is) pull $instance_id source=$target via=clash-tunnel timeout=1800" | tee -a "$log"
  if timeout 1800 docker pull "$target" >> "$log" 2>&1; then
    printf '%s\t%s\t%s\n' "$instance_id" ready "$target" | tee -a "$status"
  else
    printf '%s\t%s\t%s\n' "$instance_id" deferred "$image" | tee -a "$status" "$deferred"
    echo "$(date -Is) pull deferred $instance_id via=clash-tunnel" | tee -a "$log"
  fi
done < configs/experiments/pilot_40_verified.txt

touch "$done_marker"
ready_count=$(awk -F '\t' '$2 == "ready" {print $1}' "$status" | sort -u | wc -l)
deferred_count=$(awk -F '\t' '$2 == "deferred" {print $1}' "$status" | sort -u | wc -l)
echo "$(date -Is) direct-proxy prefetch pass complete ready=$ready_count deferred=$deferred_count" | tee -a "$log"
