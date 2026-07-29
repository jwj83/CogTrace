#!/usr/bin/env bash
set -u

export PATH="/home/ubuntu/.local/bin:$PATH"
export COGTRACE_EXTRACTOR_TIMEOUT=180

cd /srv/cure/repo || exit 1

status=/srv/cure/logs/pilot40_image_status.tsv
claimed=/srv/cure/logs/pilot40_rollout_claimed.txt
consumer_log=/srv/cure/logs/pilot40_ready_consumer.log
prefetch_done=/srv/cure/logs/pilot40_prefetch.done
output_dir=/srv/cure/runs/pilot40_spanid_shadow_v2
lock=/tmp/cure_pilot40_rollout.lock

touch "$claimed" "$consumer_log"

# Only one benchmark scheduler may write this output directory.  The image
# prefetcher is independent and continues running in its own tmux session.
exec 9>"$lock"
flock -n 9 || {
  echo "$(date -Is) another rollout scheduler owns $lock" | tee -a "$consumer_log"
  exit 0
}

while :; do
  mapfile -t batch < <(
    awk -F '\t' '$2 == "ready" {print $1}' "$status" 2>/dev/null |
      awk 'NF && !seen[$0]++' |
      grep -Fvx -f "$claimed" 2>/dev/null |
      head -n 8
  )

  if [ "${#batch[@]}" -gt 0 ]; then
    printf '%s\n' "${batch[@]}" >> "$claimed"
    echo "$(date -Is) starting batch size=${#batch[@]}: ${batch[*]}" | tee -a "$consumer_log"

    /home/ubuntu/.local/bin/uv run python scripts/run_online_openhands.py \
      /srv/cure/secrets/deepseek.json \
      --instances "${batch[@]}" \
      --dataset princeton-nlp/SWE-bench_Verified \
      --split test \
      --workspace docker \
      --output-dir "$output_dir" \
      --context-profile deepseek-512k \
      --condenser-max-tokens 524288 \
      --max-iterations 500 \
      --num-workers 2 \
      --mode shadow \
      --extractor-config /srv/cure/secrets/deepseek.json \
      >> /srv/cure/logs/pilot40_spanid_shadow_v2.stdout.log \
      2>> /srv/cure/logs/pilot40_spanid_shadow_v2.stderr.log
    rc=$?
    echo "$(date -Is) batch finished rc=$rc: ${batch[*]}" | tee -a "$consumer_log"
    continue
  fi

  ready_count=$(awk -F '\t' '$2 == "ready" {print $1}' "$status" 2>/dev/null | sort -u | wc -l)
  claimed_count=$(sort -u "$claimed" | sed '/^$/d' | wc -l)
  if [ -f "$prefetch_done" ] && [ "$claimed_count" -ge "$ready_count" ]; then
    echo "$(date -Is) all ready tasks claimed ($claimed_count/$ready_count); consumer finished" | tee -a "$consumer_log"
    exit 0
  fi

  sleep 30
done
