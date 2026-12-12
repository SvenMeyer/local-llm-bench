#!/usr/bin/env bash
# 2026-12-06: remote arms run only after the local queue (user: no sandbox tests while local inference runs).
# Waits for run-model-day.sh to exit, then in parallel: Claude Code + Opus 5.5 (high) tasks 2-20 (task 1 = smoke, PASS)
# and Vercel Qwen4-35B-A3B xhigh: 1-task smoke (must produce tokens; the first try on 2026-12-06 00:29 got 0), then 2-20.
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
say() { echo "[$(date '+%m-%d %H:%M:%S')] $*"; }
say "waiting for the local queue (run-model-day.sh)"
while pgrep -f run-model-day.sh >/dev/null; do sleep 60; done
say "local queue done - starting remote arms"
curl -s -m5 localhost:8098/health | grep -q ok || say "WARNING: claude-auth-proxy not running"
LABEL=claude-opus55-high-t2-20 SLICE=patcheval:1-20 ./patcheval-claude.sh > claude-bench/claude-run-t2-20.txt 2>&1 &
CL=$!
ENTRY='{"name":"Qwen4 35B A3B (Vercel)","reasoning":true,"input":["text"],"contextWindow":65536,"compat":{"supportsReasoningEffort":true},"thinkingLevelMap":{"off":"off","minimal":null,"low":"low","medium":null,"high":"high","xhigh":"xhigh","max":null},"cost":{"input":0.06,"output":0.36,"cacheRead":0.003,"cacheWrite":0.075}}'
V() { PROVIDER=vercel-ai-gateway MODEL=alibaba/qwen4-35b-a3b THINKING=xhigh MAX_TOKENS=32768 PI_ENTRY="$ENTRY" LABEL=$1 SLICE=$2 ./patcheval-hosted.sh; }
V pi18-vercel-qwen4-35b-a3b-xhigh-64k-t1 patcheval:1
toks=$(python3 -I - <<'EOF'
import json,glob,os
fs=[f for f in glob.glob('/home/sum/Downloads/AI-Runtime/benchkit-src/BenchKit/results/*/results.json') if 'qwen4-35b-a3b' in open(f).read(2000000) and 'vercel' in open(f).read(2000000)]
d=max(fs, key=os.path.getmtime) if fs else None
print(sum(c.get('output',0) for c in json.load(open(d))[0]['tasks'][0].get('call_usage',[])) if d else 0)
EOF
)
say "Vercel smoke output tokens: $toks"
if [[ $toks -gt 0 ]]; then V pi18-vercel-qwen4-35b-a3b-xhigh-64k-t2-20 patcheval:1-20; else say "Vercel smoke has 0 tokens - not running 2-20"; fi
wait $CL
say "remote arms done"
