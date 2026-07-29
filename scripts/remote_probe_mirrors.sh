#!/usr/bin/env bash
image=swebench/sweb.eval.x86_64.django_1776_django-13807:latest
for prefix in \
  docker.1ms.run \
  dockerpull.org \
  dockerproxy.com \
  docker.1panel.live \
  hub.rat.dev \
  docker.m.daocloud.io
do
  echo "=== $prefix ==="
  timeout 40 docker manifest inspect "$prefix/$image" >/tmp/probe.out 2>/tmp/probe.err
  code=$?
  echo "exit=$code"
  head -3 /tmp/probe.err
done
