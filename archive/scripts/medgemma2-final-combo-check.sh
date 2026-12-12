#!/usr/bin/env bash
# Final check of the Studio-equivalent MedGemma-2 setup: Studio flags + tools + thinking + <eos> penalty + MTP drafter, temp 1.0.
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
P=$(/usr/bin/python -I -c "import json;print(json.load(open('profiles/medgemma2-26b-a4b.json'))['gguf'])")
D=$(/usr/bin/python -I -c "import json;print(json.load(open('profiles/medgemma2-26b-a4b.json'))['spec']['model'])")
B=/home/sum/.unsloth/llama.cpp/build/bin/llama-server; PORT=8097; LD=medgemma2-studio-replay; OUT=$LD/final-combo-$(date +%Y%m%d-%H%M).txt
$B -m "$P" --port $PORT --parallel 1 --no-context-shift -c 65536 -ngl 99 --fit off --n-cpu-moe 24 --jinja \
   --cache-type-k q8_0 --cache-type-v q8_0 --reasoning on --chat-template-kwargs '{"preserve_thinking": false}' \
   -fa on --logit-bias 1-10 --model-draft "$D" --spec-type draft-mtp --spec-draft-n-max 4 -ctkd q8_0 -ctvd q8_0 \
   < /dev/null > $LD/server-final.log 2>&1 &
pid=$!
./llama-wait-ready.sh $PORT 240 > /dev/null || { echo "server failed: $(grep ' E ' $LD/server-final.log | tail -2)"; kill $pid; exit 1; }
vram=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader)
./llama-gpu-power-log.sh $OUT.power $pid &
/usr/bin/python -I - "$PORT" "$LD" "$vram" > $OUT 2>&1 <<'EOF'
import json, sys, urllib.request, urllib.error
port, ld, vram = sys.argv[1:]
print("VRAM with model + drafter:", vram)
R = json.load(open(f"{ld}/request.json"))
def post(body):
    try:
        return json.load(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions",
            json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=1800))
    except urllib.error.HTTPError as e:
        return {"error": e.read().decode()[:400]}
for name, msgs, n in [("follow-up (Studio request)", R["messages"], 4), ("first question", R["messages"][:1], 1)]:
    for k in range(n):
        r = post({"messages": msgs, "tools": R["tools"], "temperature": 1.0, "top_k": 64, "top_p": 0.95, "min_p": 0.0, "max_tokens": 6000,
                  "chat_template_kwargs": {"enable_thinking": True, "preserve_thinking": False}})
        if "error" in r: print(f"{name} try{k+1}: ERROR {r['error']}"); continue
        ch = r["choices"][0]; m = ch["message"]; u = r.get("usage", {}); t = r.get("timings", {})
        print(f"{name} try{k+1}: tokens={u.get('completion_tokens')} finish={ch.get('finish_reason')} content={len(m.get('content') or '')}ch "
              f"reasoning={len(m.get('reasoning_content') or '')}ch tools={[x['function']['name'] for x in (m.get('tool_calls') or [])]} "
              f"tg={t.get('predicted_per_second',0):.1f} draft {t.get('draft_n_accepted')}/{t.get('draft_n')}")
EOF
kill $pid; wait $pid 2>/dev/null
cat $OUT; echo "GPU at <=300 MHz while generating (brake) samples: $(awk '$4<=300' $OUT.power | wc -l) of $(wc -l < $OUT.power)"
