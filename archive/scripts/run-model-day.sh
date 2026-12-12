#!/usr/bin/env bash
# Model-pick day 2026-12-06 (handover 2026-12-06_handover_model-pick-day.md), LOCAL queue, unattended.
# Highest thinking level everywhere (user, 2026-12-06): Qwen4 xhigh (per request via pi 1.8), Inkling max.
# pi 1.8.0 in the BenchKit sandbox (was 0.84.2), output cap 32768 per reply (xhigh/max think longer than the old 16k cap).
# Blocks: B Qwen4 PatchEval 20 (task 1 = smoke) -> C Inkling gates -> D Inkling t1-6 (gate) or Qwen4 loop t1-6
#         -> E Qwen4 t1-6 at high, low, off. One GPU job at a time; a failed block is logged and the queue goes on.
# Usage: ./run-model-day.sh > model-day-$(date +%Y%m%d).log 2>&1 < /dev/null
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
say() { echo "[$(date '+%m-%d %H:%M:%S')] $*"; }
state() { say "state: $(nvidia-smi --query-gpu=memory.used,temperature.gpu --format=csv,noheader), $(sensors 2>/dev/null | grep -m1 Package | awk '{print $1,$2,$3,$4}'), load $(cut -d' ' -f1-3 /proc/loadavg)"; }
MT=32768
Q=qwen4-official0174
INK_MODEL=~/.cache/huggingface/models/strata-engine/Inkling-2-Mini-Strata/Inkling-2-Mini-SQ-10.strata
# output tokens / reasoning tokens of the newest results.json's first task (0 = proxy/upstream broken)
last_tokens() { python3 -I - <<'EOF'
import json,glob,os
d=max(glob.glob('/home/sum/Downloads/AI-Runtime/benchkit-src/BenchKit/results/*/results.json'), key=os.path.getmtime)
R=json.load(open(d)); t=R[0]['tasks'][0]
print(sum(c.get('output',0) for c in t.get('call_usage',[])), sum(u.get('reasoning_tokens',0) for u in t.get('upstream_calls',[])), d)
EOF
}
pe() { # LABEL SLICE THINKING [extra env...]
  local label=$1 slice=$2 think=$3; shift 3
  env "$@" LABEL=$label SLICE=$slice THINKING=$think MAX_TOKENS=$MT ./patcheval-qwen4-35b.sh
  say "  $label: output tokens / reasoning tokens / dir: $(last_tokens)"
}
q4_up() { ./qwen4-35b-strata-official-serve.sh "$@" || { say "Qwen4 start failed, retry once"; sleep 20; ./qwen4-35b-strata-official-serve.sh "$@"; }; }
ink_stop() { ~/.local/bin/strata launch --stop >/dev/null 2>&1; pkill -TERM -f "serve/server.py --engine strata" ; sleep 5; pkill -KILL -x strata-host 2>/dev/null; true; }
ink_up() { # CTX
  ink_stop
  STRATA_INKLING_EFFORT=max ~/.local/bin/strata launch --model-path $INK_MODEL --model sq-10 --family inkling-2-mini \
    --context $1 --kv int8 --vision off --tune skip --access local --port 8099 --no-api-key --yes --no-tui --restart \
    > strata-serve-inkling2-sq10-max-$1-$(date +%Y%m%d-%H%M).log 2>&1 < /dev/null &
  for i in $(seq 1 450); do curl -s -m3 localhost:8099/health 2>/dev/null | grep -q '"ok"' && return 0; sleep 2; done
  return 1
}

say "# model day start (local queue)"; state

# ---- B: Qwen4 official engine, xhigh, PatchEval 20 (task 1 doubles as the smoke test) ----
say "== B: Qwen4 xhigh PatchEval"
q4_up && {
  pe $Q-xhigh-pi18-t1 patcheval:1 xhigh
  toks=$(last_tokens | cut -d' ' -f1)
  if [[ ${toks:-0} -gt 0 ]]; then pe $Q-xhigh-pi18-t2-20 patcheval:1-20 xhigh
  else say "B smoke produced 0 tokens - skipping the full run"; tail -30 benchkit-patcheval-$Q-xhigh-pi18-t1.log; fi
}
./qwen4-35b-strata-official-serve.sh stop; state

# ---- C: Inkling-2-Mini SQ-10 at effort max: gates ----
say "== C: Inkling gates"
GATE=fail
if ink_up 64k; then CTX=64k; elif ink_up 32k; then CTX=32k; else CTX=none; fi
say "Inkling context: $CTX"
if [[ $CTX != none ]]; then
  ID=$(curl -s -m5 localhost:8099/v1/models | python3 -c 'import json,sys; print(json.load(sys.stdin)["data"][0]["id"])')
  say "Inkling up as $ID, VRAM $(nvidia-smi --query-gpu=memory.used --format=csv,noheader)"
  # effort check: default (server max) vs explicit low on one hard prompt
  for e in default low; do
    body=$(python3 -I -c 'import json,sys; e=sys.argv[1]; b={"model":"x","messages":[{"role":"user","content":"Find the number of ordered pairs (a,b) of integers with 1<=a,b<=50 such that a^2+b^2 is divisible by 7. Answer with the number only."}],"max_tokens":16000}
if e!="default": b["reasoning_effort"]=e
print(json.dumps(b))' $e)
    say "  effort $e: $(curl -s -m 900 localhost:8099/v1/chat/completions -H 'Content-Type: application/json' -d "$body" | python3 -c 'import json,sys; d=json.load(sys.stdin); m=d["choices"][0]["message"]; print("reason_chars", len(m.get("reasoning_content") or ""), "tokens", d["usage"]["completion_tokens"], "ans", (m.get("content") or "")[-30:].strip())' 2>&1)"
  done
  EPID=$(pgrep -x strata-host | head -1)
  TRACE_MODEL=$ID TRACE_ROUNDS=2 timeout 1800 python3 -I strata-throttle-trace.py inkling-sq10-max ${EPID:-0} inkling-trace-max-$(date +%Y%m%d).jsonl > inkling-trace-max-$(date +%Y%m%d).txt 2>&1
  say "  trace: $(tail -3 inkling-trace-max-$(date +%Y%m%d).txt | tr '\n' ' ')"
  LABEL=inkling2-sq10-max SEEDS=1 python3 llama-agent-eval.py > llama-agent-eval-inkling2-sq10-max.log 2>&1 < /dev/null
  AG=$(grep -c ' PASS ' llama-agent-eval-inkling2-sq10-max.log); say "  agent suite: $AG/8 PASS"; tail -3 llama-agent-eval-inkling2-sq10-max.log
  LABEL=inkling2-sq10-max python3 -I qwen4-reason-probe.py > qwen4-reason-probe-inkling2-sq10-max.log 2>&1 < /dev/null
  PR=$(grep -oP 'TOTAL \K[0-9]+' qwen4-reason-probe-inkling2-sq10-max.log); say "  reasoning probe: $(grep TOTAL qwen4-reason-probe-inkling2-sq10-max.log)"
  [[ ${AG:-0} -ge 7 && ${PR:-0} -ge 8 ]] && GATE=pass
fi
say "Inkling gate: $GATE"; state

# ---- D: Inkling PatchEval t1-6 if the gate passed, else Qwen4 + Loop T=2 t1-6 ----
if [[ $GATE == pass ]]; then
  say "== D: Inkling max PatchEval tasks 1-6"
  pe inkling2-sq10-max-pi18-t1-6 patcheval:6 max
  ink_stop
else
  ink_stop
  say "== D: Qwen4 Loop T=2 xhigh PatchEval tasks 1-6"
  LOOP=~/.cache/huggingface/packs/qwen4-loop/strata/Qwen4-35B-A3B-Loop.safetensors LOOP_PASSES=2 ./qwen4-35b-strata-official-serve.sh \
    && pe $Q-loop2-xhigh-pi18-t1-6 patcheval:6 xhigh
  ./qwen4-35b-strata-official-serve.sh stop
fi
state

# ---- E: Qwen4 thinking sweep on tasks 1-6 (xhigh point = B's first 6 tasks) ----
say "== E: Qwen4 sweep high / low / off, tasks 1-6"
q4_up && for T in high low off; do pe $Q-$T-pi18-t1-6 patcheval:6 $T; state; done
./qwen4-35b-strata-official-serve.sh stop
say "# model day done (local queue)"; state
