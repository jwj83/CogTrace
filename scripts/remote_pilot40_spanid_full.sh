#!/usr/bin/env bash
export PATH="/home/ubuntu/.local/bin:$PATH"
export COGTRACE_EXTRACTOR_TIMEOUT=180
cd /srv/cure/repo || exit 1
mapfile -t instances < configs/experiments/pilot_40_verified.txt
exec /home/ubuntu/.local/bin/uv run python scripts/run_online_openhands.py \
  /srv/cure/secrets/deepseek.json \
  --instances "${instances[@]}" \
  --dataset princeton-nlp/SWE-bench_Verified \
  --split test \
  --workspace docker \
  --output-dir /srv/cure/runs/pilot40_spanid_shadow_v2 \
  --context-profile deepseek-512k \
  --condenser-max-tokens 524288 \
  --max-iterations 500 \
  --num-workers 2 \
  --mode shadow \
  --extractor-config /srv/cure/secrets/deepseek.json \
  > /srv/cure/logs/pilot40_spanid_shadow_v2.stdout.log \
  2> /srv/cure/logs/pilot40_spanid_shadow_v2.stderr.log
