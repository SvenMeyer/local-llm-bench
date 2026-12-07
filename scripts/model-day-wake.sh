#!/usr/bin/env bash
# 2026-12-06: one watchdog wake-up. Exits on an event (a queue/run ended, new task result, stall) or after MAX_MIN minutes,
# whichever comes first, and prints a short status. Re-run after each wake-up.
cd /home/sum/Downloads/AI-Runtime
MAX_MIN=${MAX_MIN:-50}
snap() { cat benchkit-patcheval-pi18-vercel-qwen4-35b-a3b-xhigh-64k-t5400.log benchkit-patcheval-qwen4-official0174-xhigh-pi18-t3600-*.log xhigh-reruns-20261206.log 2>/dev/null | grep -cE '^\[.*[0-9]+/[0-9]+ |^Saved|done' ; }
procs() { for p in patcheval-hosted.sh run-xhigh-timeout-reruns.sh; do pgrep -f $p >/dev/null && echo -n "$p:up " || echo -n "$p:down "; done; }
s0=$(snap); p0=$(procs); start=$(date +%s); why="timer $MAX_MIN min"
while (( $(date +%s) - start < MAX_MIN*60 )); do
  sleep 60
  [[ "$(procs)" != "$p0" ]] && { why="process state changed: $(procs)"; break; }
  [[ "$(snap)" != "$s0" ]] && { why="new result"; break; }
done
echo "WAKE $(date +%H:%M): $why"
grep -hE '^\[.*[0-9]+/[0-9]+ ' benchkit-patcheval-pi18-vercel-qwen4-35b-a3b-xhigh-64k-t5400.log benchkit-patcheval-qwen4-official0174-xhigh-pi18-t3600-*.log 2>/dev/null | tail -3
tail -1 xhigh-reruns-20261206.log
