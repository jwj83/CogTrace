#!/usr/bin/env bash
set -euo pipefail

export PATH="/home/ubuntu/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
export COGTRACE_EXTRACTOR_TIMEOUT=180
cd /srv/cure/repo

# These are the 13 trajectories that completed before the BuildKit network
# failure, plus the one post-fix smoke retry.  Everything else is rerun once.
mapfile -t instances < <(
  grep -Fvx -f <(
    printf '%s\n' \
      django__django-11951 django__django-13807 django__django-11099 django__django-14752 \
      sympy__sympy-16886 sympy__sympy-13615 sympy__sympy-18199 sympy__sympy-14531 \
      sphinx-doc__sphinx-7440 sphinx-doc__sphinx-10323 sphinx-doc__sphinx-8459 sphinx-doc__sphinx-7454 \
      matplotlib__matplotlib-24637 astropy__astropy-14508
  ) configs/experiments/pilot_40_verified.txt
)

printf '%s\n' "${instances[@]}" > /srv/cure/runs/pilot40_retry_buildkit_selected.txt
echo "$(date -Is) retrying ${#instances[@]} resource-failed instances"

exec /home/ubuntu/.local/bin/uv run python scripts/run_online_openhands.py \
  /srv/cure/secrets/deepseek.json \
  --instances "${instances[@]}" \
  --dataset princeton-nlp/SWE-bench_Verified \
  --split test \
  --workspace docker \
  --output-dir /srv/cure/runs/pilot40_retry_buildkit \
  --context-profile deepseek-512k \
  --condenser-max-tokens 524288 \
  --max-iterations 500 \
  --num-workers 2 \
  --mode shadow \
  --extractor-config /srv/cure/secrets/deepseek.json \
  > /srv/cure/logs/pilot40_retry_buildkit.stdout.log \
  2> /srv/cure/logs/pilot40_retry_buildkit.stderr.log
