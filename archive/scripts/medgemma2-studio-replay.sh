#!/usr/bin/env bash
# Replay Unsloth Studio's failing MedGemma-2 follow-up (empty reply after 1 token) against our own llama-server, unattended.
# request.json = Studio's messages + tool schemas (exported from studio.db / Studio's ALL_TOOLS). Server = Studio's flags.
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
P=$(/usr/bin/python -I -c "import json;print(json.load(open('profiles/medgemma2-26b-a4b.json'))['gguf'])")
B=/home/sum/.unsloth/llama.cpp/build/bin/llama-server; PORT=8097; LD=medgemma2-studio-replay; OUT=$LD/result-$(date +%Y%m%d-%H%M).txt
$B -m "$P" --port $PORT --parallel 1 --no-context-shift -c 65536 -ngl 99 --fit off --n-cpu-moe 24 --jinja \
   --cache-type-k q8_0 --cache-type-v q8_0 --reasoning on --chat-template-kwargs '{"preserve_thinking": false}' -fa on \
   < /dev/null > $LD/server.log 2>&1 &
pid=$!
./llama-wait-ready.sh $PORT 240 > /dev/null || { echo "server failed"; kill $pid; exit 1; }
/usr/bin/python -I - "$PORT" "$LD" > $OUT 2>&1 <<'EOF'
import json, sys, urllib.request, copy
port, ld = sys.argv[1:]
R = json.load(open(f"{ld}/request.json"))
def post(path, body):
    return json.load(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}{path}",
        json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=900))
S = {"temperature": 1.0, "top_k": 64, "top_p": 0.95, "min_p": 0.0, "max_tokens": 800}
def variant(tools=True, keep_reasoning=True, think=True):
    msgs = copy.deepcopy(R["messages"])
    if not keep_reasoning:
        for m in msgs: m.pop("reasoning_content", None)
    b = {"messages": msgs, **S, "chat_template_kwargs": {"enable_thinking": think, "preserve_thinking": False}}
    if tools: b["tools"] = R["tools"]
    return b
# 1) what does the model want to emit first? raw prompt + top-5 first tokens
b = variant()
tmpl = post("/apply-template", b)["prompt"]
open(f"{ld}/prompt-exact.txt", "w").write(tmpl)
print("prompt tail:", repr(tmpl[-300:]))
c = post("/completion", {"prompt": tmpl, "n_predict": 4, "n_probs": 5, "temperature": 1.0, "top_k": 64, "top_p": 0.95})
for i, p in enumerate(c.get("completion_probabilities", [])[:4]):
    print(f"pos{i}: chosen={p.get('token')!r} top5=" + ", ".join(f"{t.get('token')!r}:{t.get('prob', t.get('logprob')):.3f}" for t in p.get("top_probs", p.get("top_logprobs", []))))
print("stop_type:", c.get("stop_type"), "stopping_word:", c.get("stopping_word"), "tokens_predicted:", c.get("tokens_predicted"))
# 2) the chat variants
for name, kw, n in [("exact(tools,think,reasoning-hist)", {}, 3), ("no-tools", {"tools": False}, 2),
                    ("tools,no-reasoning-hist", {"keep_reasoning": False}, 2), ("tools,think-off", {"think": False}, 2)]:
    for k in range(n):
        r = post("/v1/chat/completions", variant(**kw))
        ch = r["choices"][0]; m = ch["message"]; u = r.get("usage", {})
        tc = m.get("tool_calls") or []
        print(f"{name} try{k+1}: completion_tokens={u.get('completion_tokens')} finish={ch.get('finish_reason')} "
              f"content={len(m.get('content') or '')}ch reasoning={len(m.get('reasoning_content') or '')}ch tool_calls={[t['function']['name'] for t in tc]}")
EOF
kill $pid; wait $pid 2>/dev/null
cat $OUT
