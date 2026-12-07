#!/usr/bin/env bash
# Full-length check of the <eos> penalty (--logit-bias $EOSBIAS, default 1-10; 1-inf is refused with tools: "EOG tokens cannot be banned when a grammar is set"): Studio's follow-up + first question, 3 tries each, tools + thinking.
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
P=$(/usr/bin/python -I -c "import json;print(json.load(open('profiles/medgemma2-26b-a4b.json'))['gguf'])")
B=/home/sum/.unsloth/llama.cpp/build/bin/llama-server; PORT=8097; LD=medgemma2-studio-replay; OUT=$LD/eosban-check-$(date +%Y%m%d-%H%M).txt
$B -m "$P" --port $PORT --parallel 1 --no-context-shift -c 65536 -ngl 99 --fit off --n-cpu-moe 24 --jinja \
   --cache-type-k q8_0 --cache-type-v q8_0 --reasoning on --chat-template-kwargs '{"preserve_thinking": false}' -fa on \
   --logit-bias ${EOSBIAS:-1-10} < /dev/null > $LD/server-eosban-check.log 2>&1 &
pid=$!
./llama-wait-ready.sh $PORT 240 > /dev/null || { echo "server failed"; kill $pid; exit 1; }
./llama-gpu-power-log.sh $OUT.power $pid &
/usr/bin/python -I - "$PORT" "$LD" > $OUT 2>&1 <<'EOF'
import json, sys, urllib.request, urllib.error
port, ld = sys.argv[1:]
R = json.load(open(f"{ld}/request.json"))
def post(path, body):
    try:
        return json.load(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}{path}",
            json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=1800))
    except urllib.error.HTTPError as e:
        return {"error": e.read().decode()[:600]}
import collections
b = {"messages": R["messages"], "tools": R["tools"], "chat_template_kwargs": {"enable_thinking": True, "preserve_thinking": False}}
p = post("/apply-template", b)["prompt"]
cnt = collections.Counter()
for k in range(30):
    t0 = post("/completion", {"prompt": p, "n_predict": 1, "temperature": 1.0, "top_k": 64, "top_p": 0.95, "seed": 1000 + k, "n_probs": 1})["completion_probabilities"][0]
    cnt[(t0.get("id"), t0.get("token"))] += 1
print(f"first token, follow-up tools+think, 30 samples: {dict(cnt)}")
for name, msgs in [("follow-up (Studio request)", R["messages"]), ("first question", R["messages"][:1])]:
    for k in range(3):
        body = {"messages": msgs, "tools": R["tools"], "temperature": 1.0, "top_k": 64, "top_p": 0.95, "min_p": 0.0,
                "max_tokens": 6000, "chat_template_kwargs": {"enable_thinking": True, "preserve_thinking": False}}
        r = post("/v1/chat/completions", body)
        if "error" in r: print(f"{name} try{k+1}: ERROR {r['error']}"); continue
        ch = r["choices"][0]; m = ch["message"]; u = r.get("usage", {}); t = r.get("timings", {})
        print(f"{name} try{k+1}: tokens={u.get('completion_tokens')} finish={ch.get('finish_reason')} "
              f"content={len(m.get('content') or '')}ch reasoning={len(m.get('reasoning_content') or '')}ch "
              f"tool_calls={[x['function']['name'] for x in (m.get('tool_calls') or [])]} tg={t.get('predicted_per_second',0):.1f}")
        if k == 0: open(f"{ld}/eosban-{name.split()[0]}.txt", "w").write(f"REASONING:\n{m.get('reasoning_content')}\n\nCONTENT:\n{m.get('content')}")
EOF
kill $pid; wait $pid 2>/dev/null
cat $OUT
