#!/usr/bin/env bash
# Emits one line per new task result / queue step of the 2026-12-06 model day; STALL after 45 min without news.
cd /home/sum/Downloads/AI-Runtime
seen=$(mktemp); last=$(date +%s)
snap() { { grep -hE '^\[[0-9:]+\]  [✓✗!].*[0-9]+/[0-9]+ ' benchkit-patcheval-*pi18*.log benchkit-patcheval-claude-opus55-high-t2-20.log 2>/dev/null
           grep -hE '== |Inkling gate|Inkling context|agent suite|reasoning probe|trace:|smoke|done|failed' model-day-20261206.log remote-after-local-20261206.log xhigh-reruns-20261206.log 2>/dev/null
           grep -h freeze claude-bench/auth-proxy.jsonl 2>/dev/null; } | sort -u; }
snap > $seen
while true; do
  sleep 60
  new=$(snap | comm -13 $seen -)
  if [[ -n $new ]]; then echo "$new"; snap > $seen; last=$(date +%s); fi
  (( $(date +%s) - last > 2700 )) && { echo "STALL: no new result for 45 min ($(date +%H:%M))"; last=$(date +%s); }
  pgrep -f 'run-model-day.sh|run-remote-after-local.sh|run-xhigh-timeout-reruns.sh|patcheval-hosted.sh' >/dev/null || { echo "ALL QUEUES ENDED $(date +%H:%M)"; exit 0; }
done
