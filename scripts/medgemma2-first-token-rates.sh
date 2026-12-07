#!/usr/bin/env bash
# How often does MedGemma-2 end its turn at the first token of a follow-up? 30 samples per setup (Studio sampling).
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
P=$(/usr/bin/python -I -c "import json;print(json.load(open('profiles/medgemma2-26b-a4b.json'))['gguf'])")
B=/home/sum/.unsloth/llama.cpp/build/bin/llama-server; PORT=8097; LD=medgemma2-studio-replay; OUT=$LD/first-token-rates-$(date +%Y%m%d-%H%M).txt
$B -m "$P" --port $PORT --parallel 1 --no-context-shift -c 65536 -ngl 99 --fit off --n-cpu-moe 24 --jinja \
   --cache-type-k q8_0 --cache-type-v q8_0 --reasoning on --chat-template-kwargs '{"preserve_thinking": false}' -fa on \
   < /dev/null > $LD/server-rates.log 2>&1 &
pid=$!
./llama-wait-ready.sh $PORT 240 > /dev/null || { echo "server failed"; kill $pid; exit 1; }
/usr/bin/python -I - "$PORT" "$LD" > $OUT 2>&1 <<'EOF'
import json, sys, urllib.request, copy, collections
port, ld = sys.argv[1:]
R = json.load(open(f"{ld}/request.json"))
def post(path, body):
    return json.load(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}{path}",
        json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=900))
print("detokenize 1/106/50:", [post("/detokenize", {"tokens": [i]}).get("content") for i in (1, 106, 50)])
def prompt(tools=True, think=True, keep_reasoning=True, first_turn=False):
    msgs = copy.deepcopy(R["messages"][:1] if first_turn else R["messages"])
    if not keep_reasoning:
        for m in msgs: m.pop("reasoning_content", None)
    b = {"messages": msgs, "chat_template_kwargs": {"enable_thinking": think, "preserve_thinking": False}}
    if tools: b["tools"] = R["tools"]
    return post("/apply-template", b)["prompt"]
setups = [("follow-up tools+think (Studio)", prompt()), ("follow-up no-tools+think", prompt(tools=False)),
          ("follow-up tools+think-off", prompt(think=False)), ("follow-up no-tools+think-off", prompt(tools=False, think=False)),
          ("first-turn tools+think", prompt(first_turn=True))]
for name, p in setups:
    c = post("/completion", {"prompt": p, "n_predict": 1, "n_probs": 6, "temperature": 0, "post_sampling_probs": False})
    top = c["completion_probabilities"][0]
    tops = top.get("top_logprobs") or top.get("top_probs")
    desc = ", ".join(f"id{t.get('id')}{t.get('token')!r}:{t.get('logprob', t.get('prob')):.2f}" for t in tops)
    cnt = collections.Counter()
    for k in range(30):
        r = post("/completion", {"prompt": p, "n_predict": 1, "temperature": 1.0, "top_k": 64, "top_p": 0.95, "seed": 1000 + k, "n_probs": 1})
        t0 = r["completion_probabilities"][0]
        cnt[(t0.get("id"), t0.get("token"))] += 1
    print(f"{name}: first-token top6 [{desc}]")
    print(f"   30 samples @temp1: {dict(cnt)}")
EOF
kill $pid; wait $pid 2>/dev/null
cat $OUT
