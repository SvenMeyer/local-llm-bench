#!/usr/bin/env bash
# One-screen status of the 2026-12-06 model day: task results per run, Claude window/freeze state, Vercel credit, temps.
cd /home/sum/Downloads/AI-Runtime
N=${TAILN:-3}
echo "== $(date '+%H:%M:%S')  CPU $(sensors 2>/dev/null | grep -m1 Package | grep -oP '\+\K[0-9.]+')C  GPU $(nvidia-smi --query-gpu=memory.used,temperature.gpu,clocks.sm --format=csv,noheader)"
for f in $(ls -t benchkit-patcheval-*pi18*.log benchkit-patcheval-claude-opus55*.log 2>/dev/null); do
  n=$(grep -cE '^\[.*(PASS|FAIL|TIMEOUT|ERR)' $f); p=$(grep -cE '^\[.*✓.*PASS ' $f)
  echo "-- $f: $p pass / $n done"; grep -E '^\[[0-9:]+\]  [✓✗!].*[0-9]+/[0-9]+ ' $f | tail -$N
done
tail -1 claude-bench/auth-proxy.jsonl | python3 -c 'import json,sys; d=json.loads(sys.stdin.read()); print("-- claude proxy:", d.get("ts"), d.get("event"), "5h", d.get("util5h"), "7d", d.get("util7d"), d.get("unified"))' 2>/dev/null
[[ -s claude-bench/freeze.jsonl ]] && echo "-- claude freezes: $(wc -l < claude-bench/freeze.jsonl)"
grep -h freeze_start claude-bench/auth-proxy.jsonl | tail -1
python3 -c "
import json,urllib.request,os
k=json.load(open(os.path.expanduser('~/.pi/agent/auth.json')))['vercel-ai-gateway']; k=k.get('key') or k.get('apiKey')
print('-- vercel credit:', json.load(urllib.request.urlopen(urllib.request.Request('https://ai-gateway.vercel.sh/v1/credits',headers={'Authorization':'Bearer '+k}),timeout=20))['balance'][:5])" 2>/dev/null
echo "-- local queue: $(grep -E '^\[.*(==|Inkling gate|state)' model-day-20261206.log | tail -2 | tr '\n' ' ')"
