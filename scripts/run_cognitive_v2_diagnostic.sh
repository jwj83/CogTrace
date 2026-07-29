#!/usr/bin/env bash
set -euo pipefail

repo_root=${CURE_REPO_ROOT:-/srv/cure/repo}
pilot_root=${PILOT_ROOT:-/srv/cure/runs/contextweaver_pilot}
marker="$pilot_root/queue/batch_004.cognitive.done"

# Keep the preregistered pilot uncontaminated: wait until its frozen Cognitive
# condition has completely finished before consuming API/CPU/Docker resources.
while [ ! -f "$marker" ]; do
  sleep 60
done

cd "$repo_root"
exec bash scripts/start_contextweaver_smoke.sh \
  --run cognitive_v2 django__django-12965
