#!/usr/bin/env bash
set -euo pipefail

repo_root="${CURE_REPO_ROOT:-/srv/cure/repo}"
run_root="${CURE_RUN_ROOT:-/srv/cure/runs/verified_remaining_shadow}"
log_root="${CURE_LOG_ROOT:-/srv/cure/logs/verified_remaining_shadow}"
stamp="${CURE_RESTART_STAMP:-slow_pypi_$(date +%Y%m%d_%H%M%S)}"
reset_batches="${CURE_RESET_BATCHES:-000 001}"

if pgrep -f '[r]un_online_openhands.py.*verified_remaining_shadow/batch_' >/dev/null; then
  echo "Refusing to archive batches while a benchmark process is running." >&2
  exit 2
fi

for batch in $reset_batches; do
  batch_name="batch_$batch"
  if [[ -d "$run_root/$batch_name" ]]; then
    mv "$run_root/$batch_name" "$run_root/${batch_name}_$stamp"
  fi

  for path in "$log_root/$batch_name.stdout.log" "$log_root/$batch_name.stderr.log"; do
    if [[ -f "$path" ]]; then
      mv "$path" "$path.$stamp"
    fi
  done

  rm -f "$run_root/queue/$batch_name.done" "$run_root/queue/$batch_name.failed"
  printf '%s\t%s\treset-bootstrap-failure\t0\n' \
    "$(date -Is)" "$batch_name" >> "$log_root/batches.tsv"
done

exec "$repo_root/scripts/start_remote_verified.sh"
