#!/usr/bin/env bash
# 2026-12-06: keep every podman sandbox process (pi / claude agents, pytest graders) on the E-cores 12-19 so the
# Strata engine keeps the P-cores (0-11) to itself while the remote runs share the box. Rootless podman has no cpuset
# controller here (user cgroup delegates only cpu memory pids), so this re-applies taskset every 10 s; podman exec
# children are spawned by conmon and do not inherit a container's affinity.
CPUS=${CPUS:-12-19}
while true; do
  for f in /proc/[0-9]*/cgroup; do
    grep -q libpod "$f" 2>/dev/null || continue
    pid=${f#/proc/}; pid=${pid%/cgroup}
    taskset -a -p -c $CPUS $pid >/dev/null 2>&1
  done
  sleep 10
done
