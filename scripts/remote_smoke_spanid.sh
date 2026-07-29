#!/usr/bin/env bash
export PATH="/home/ubuntu/.local/bin:$PATH"
cd /srv/cure/repo || exit 1
exec /home/ubuntu/.local/bin/uv run python scripts/run_online_openhands.py \
  /srv/cure/secrets/deepseek.json \
  --instances astropy__astropy-14508 \
  --workspace docker \
  --output-dir /srv/cure/runs/smoke_spanid_14508 \
  --context-profile deepseek-512k \
  --condenser-max-tokens 524288 \
  --max-iterations 500 \
  --num-workers 1 \
  --mode shadow \
  --extractor-config /srv/cure/secrets/deepseek.json \
  > /srv/cure/logs/smoke_spanid_14508.stdout.log \
  2> /srv/cure/logs/smoke_spanid_14508.stderr.log
