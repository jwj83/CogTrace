#!/usr/bin/env bash
set -euo pipefail

orphan_pid="${1:?usage: adopt_orphaned_verified_batch.sh ORPHAN_PID}"
repo_root="${CURE_REPO_ROOT:-/srv/cure/repo}"
run_root="${CURE_RUN_ROOT:-/srv/cure/runs/verified_remaining_shadow}"
log_root="${CURE_LOG_ROOT:-/srv/cure/logs/verified_remaining_shadow}"
batch_name="${CURE_ADOPT_BATCH:-batch_000}"
expected="${CURE_ADOPT_EXPECTED:-4}"

echo "$(date -Is) waiting-for-orphan pid=$orphan_pid batch=$batch_name" \
  >> "$log_root/adoption.log"
while kill -0 "$orphan_pid" 2>/dev/null; do
  sleep 20
done

summary_count=$(find "$run_root/$batch_name" -path '*/cogtrace_online/*/summary.json' \
  -type f 2>/dev/null | wc -l)
if [ "$summary_count" -ge "$expected" ]; then
  touch "$run_root/queue/${batch_name}.done"
  rm -f "$run_root/queue/${batch_name}.failed"
  printf '%s\t%s\tadopted-complete\t0\n' "$(date -Is)" "$batch_name" \
    >> "$log_root/batches.tsv"
else
  rm -f "$run_root/queue/${batch_name}.done"
  printf '%s\n' "adoption_missing_${summary_count}_of_${expected}" \
    > "$run_root/queue/${batch_name}.failed"
  printf '%s\t%s\tadoption-incomplete\t%s\n' "$(date -Is)" "$batch_name" \
    "$summary_count" >> "$log_root/batches.tsv"
fi

echo "$(date -Is) orphan-finished summaries=$summary_count restarting-queue" \
  >> "$log_root/adoption.log"
exec "$repo_root/scripts/start_remote_verified.sh"
