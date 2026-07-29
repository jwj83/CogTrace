#!/usr/bin/env bash
set -euo pipefail

repo_root=${CURE_REPO_ROOT:-/srv/cure/repo}
pilot_root=${PILOT_ROOT:-/srv/cure/runs/contextweaver_pilot}
queue_root="$pilot_root/queue"
session=${PILOT_TMUX_SESSION:-cure_weaver_pilot}
config=${PILOT_LLM_CONFIG:-/srv/cure/secrets/deepseek.json}

# Do not create another rollout tree when a recovered worker is already live.
# Inspect argv directly: pgrep -f can match this recovery script because the
# search expression itself appears in the parent shell command line.
if python3 - <<'PY'
from pathlib import Path

for proc in Path("/proc").iterdir():
    if not proc.name.isdigit():
        continue
    try:
        argv = [part.decode(errors="replace") for part in (proc / "cmdline").read_bytes().split(b"\0") if part]
    except (FileNotFoundError, PermissionError, ProcessLookupError):
        continue
    if (
        any(arg.endswith("/run_online_openhands.py") for arg in argv)
        and any("contextweaver_pilot" in arg for arg in argv)
    ):
        raise SystemExit(0)
raise SystemExit(1)
PY
then
  echo "pilot rollout workers are already running"
  exit 0
fi

# Perform a one-token authenticated request without printing the API key.  A
# balance or authentication failure leaves every marker and trajectory intact.
python3 - "$config" <<'PY'
import json
import sys
import urllib.error
import urllib.request

config = json.load(open(sys.argv[1], encoding="utf-8"))
key = config.get("api_key") or config.get("apiKey")
base = (config.get("base_url") or config.get("baseURL") or "https://api.deepseek.com").rstrip("/")
model = config.get("model") or "deepseek-v4-flash"
# OpenHands/LiteLLM uses a provider-qualified model name while the DeepSeek
# REST endpoint expects only the native model identifier.
if "/" in model:
    model = model.rsplit("/", 1)[-1]
payload = json.dumps(
    {
        "model": model,
        "messages": [{"role": "user", "content": "Reply OK"}],
        "max_tokens": 1,
        "temperature": 0,
    }
).encode()
request = urllib.request.Request(
    base + "/chat/completions",
    data=payload,
    headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
    method="POST",
)
try:
    with urllib.request.urlopen(request, timeout=30) as response:
        if not 200 <= response.status < 300:
            raise SystemExit(f"LLM probe returned HTTP {response.status}")
except urllib.error.HTTPError as exc:
    raw = exc.read().decode(errors="replace")
    try:
        message = json.loads(raw).get("error", {}).get("message", raw[:200])
    except Exception:
        message = raw[:200]
    raise SystemExit(f"LLM probe failed: HTTP {exc.code}: {message}")
PY

stamp=$(date +%Y%m%dT%H%M%S)
history="$queue_root/failure_history/$stamp"
mkdir -p "$history"
shopt -s nullglob
failed_markers=("$queue_root"/*.failed)
if ((${#failed_markers[@]})); then
  mv "${failed_markers[@]}" "$history/"
fi

if ! tmux has-session -t "$session" 2>/dev/null; then
  tmux new-session -d -s "$session" -n cleanup \
    "cd '$repo_root' && exec bash scripts/contextweaver_pilot_cleanup_loop.sh"
fi

ensure_window() {
  local name=$1 command=$2
  if tmux list-windows -t "$session" -F '#W' | grep -Fxq "$name"; then
    tmux respawn-pane -k -t "$session:$name" "$command"
  else
    tmux new-window -t "$session" -n "$name" "$command"
  fi
}

ensure_window contextweaver \
  "cd '$repo_root' && exec bash scripts/contextweaver_pilot_worker.sh contextweaver"
ensure_window cognitive \
  "cd '$repo_root' && exec bash scripts/contextweaver_pilot_worker.sh cognitive"
ensure_window coordinator \
  "cd '$repo_root' && exec bash scripts/contextweaver_pilot_coordinator.sh"

printf '%s pilot-resumed-after-llm-probe history=%s\n' \
  "$(date -Is)" "$history" >> /srv/cure/logs/contextweaver_pilot/status.log
tmux list-windows -t "$session"
