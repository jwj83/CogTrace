#!/usr/bin/env bash
repo=swebench/sweb.eval.x86_64.django_1776_django-13807
token=$(curl -fsSL "https://auth.docker.io/token?service=registry.docker.io&scope=repository:${repo}:pull" |
  python3 -c 'import json,sys; print(json.load(sys.stdin)["token"])')
echo "TOKEN_CHARS=${#token}"
curl -sS -D /tmp/manifest.headers -o /tmp/manifest.body \
  -H "Authorization: Bearer $token" \
  -H "Accept: application/vnd.docker.distribution.manifest.v2+json" \
  "https://registry-1.docker.io/v2/${repo}/manifests/latest"
head -20 /tmp/manifest.headers
head -c 500 /tmp/manifest.body
echo
echo DAEMON
sudo cat /etc/docker/daemon.json 2>/dev/null || true
