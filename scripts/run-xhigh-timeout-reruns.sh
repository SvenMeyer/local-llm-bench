#!/usr/bin/env bash
# 2026-12-06: Qwen4 xhigh ceiling check. The three tasks the 20-task xhigh run lost to the 1800 s limit, again with 3600 s
# (same engine/flags/pi 1.8/32k cap; no E-core pinning). Runs after the local queue and the remote arms have ended.
# Task indices (0-based, pilot-20-local1 order): city2graph-121 = 3, pypdf-3982 = 10, pygments-2816 = 16.
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
say() { echo "[$(date '+%m-%d %H:%M:%S')] $*"; }
say "waiting for run-model-day.sh and run-remote-after-local.sh"
while pgrep -f 'run-model-day.sh|run-remote-after-local.sh|patcheval-hosted.sh' >/dev/null; do sleep 60; done
say "starting Qwen4 (official engine) for the xhigh 3600 s reruns"
./qwen4-35b-strata-official-serve.sh || { sleep 20; ./qwen4-35b-strata-official-serve.sh || { say "Qwen4 start failed"; exit 1; }; }
for spec in 3:city2graph-121 10:pypdf-3982 16:pygments-2816; do
  i=${spec%%:*}; name=${spec#*:}
  PI_TIMEOUT=3600 LABEL=qwen4-official0174-xhigh-pi18-t3600-$name SLICE=patcheval:$i-$((i+1)) THINKING=xhigh MAX_TOKENS=32768 ./patcheval-qwen4-35b.sh
  say "  done $name"
done
./qwen4-35b-strata-official-serve.sh stop
say "xhigh reruns done"
