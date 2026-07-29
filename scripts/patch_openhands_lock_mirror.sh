#!/usr/bin/env bash
set -euo pipefail

sdk_root="${OPENHANDS_SDK_ROOT:-/srv/cure/benchmarks/vendor/software-agent-sdk}"
lock_file="$sdk_root/uv.lock"

test -s "$lock_file"

artifact_count=$(grep -o 'https://files.pythonhosted.org/packages' "$lock_file" | wc -l)
index_count=$(grep -o 'https://pypi.org/simple' "$lock_file" | wc -l)

if [[ "$artifact_count" -eq 0 && "$index_count" -eq 0 ]]; then
  echo "OpenHands uv.lock already uses mirror URLs."
  exit 0
fi

if [[ "$artifact_count" -eq 0 || "$index_count" -eq 0 ]]; then
  echo "Refusing partial uv.lock rewrite: artifacts=$artifact_count indexes=$index_count" >&2
  exit 2
fi

sed -i \
  -e 's#https://files.pythonhosted.org/packages#https://mirrors.aliyun.com/pypi/packages#g' \
  -e 's#https://pypi.org/simple#https://mirrors.aliyun.com/pypi/simple#g' \
  "$lock_file"

if grep -qE 'https://(files\.pythonhosted\.org/packages|pypi\.org/simple)' "$lock_file"; then
  echo "Official PyPI URLs remain after uv.lock rewrite." >&2
  exit 3
fi

printf 'Rewrote uv.lock URLs: artifacts=%s indexes=%s\n' \
  "$artifact_count" "$index_count"
