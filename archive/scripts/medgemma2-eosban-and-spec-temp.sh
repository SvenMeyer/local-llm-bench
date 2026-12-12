#!/usr/bin/env bash
# (A) Does --logit-bias 1-inf (ban <eos>, id 1) remove MedGemma-2's empty follow-ups without breaking normal turn ends?
# (B) MTP drafter speed at Studio sampling (temp 1.0) vs greedy (temp 0), thinking off, 3 prompts x 512 tokens.
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
P=$(/usr/bin/python -I -c "import json;print(json.load(open('profiles/medgemma2-26b-a4b.json'))['gguf'])")
D=$(/usr/bin/python -I -c "import json;print(json.load(open('profiles/medgemma2-26b-a4b.json'))['spec']['model'])")
B=/home/sum/.unsloth/llama.cpp/build/bin/llama-server; PORT=8097; LD=medgemma2-studio-replay; OUT=$LD/eosban-spec-$(date +%Y%m%d-%H%M).txt
base=(-m "$P" --port $PORT --parallel 1 --no-context-shift -c 65536 -ngl 99 --fit off --n-cpu-moe 24 --jinja
      --cache-type-k q8_0 --cache-type-v q8_0 --reasoning on --chat-template-kwargs '{"preserve_thinking": false}' -fa on)
start() { $B "${base[@]}" "$@" < /dev/null > $LD/server-$TAG.log 2>&1 & pid=$!; ./llama-wait-ready.sh $PORT 240 > /dev/null; }
stop() { kill $pid; wait $pid 2>/dev/null; sleep 3; }
: > $OUT
TAG=eosban; start --logit-bias 1-inf
/usr/bin/python -I - "$PORT" "$LD" >> $OUT 2>&1 <<'EOF'
import json, sys, urllib.request, copy, collections
port, ld = sys.argv[1:]
R = json.load(open(f"{ld}/request.json"))
def post(path, body):
    return json.load(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}{path}",
        json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=1800))
b = {"messages": R["messages"], "tools": R["tools"], "chat_template_kwargs": {"enable_thinking": True, "preserve_thinking": False}}
p = post("/apply-template", b)["prompt"]
cnt = collections.Counter()
for k in range(30):
    t0 = post("/completion", {"prompt": p, "n_predict": 1, "temperature": 1.0, "top_k": 64, "top_p": 0.95, "seed": 1000 + k, "n_probs": 1})["completion_probabilities"][0]
    cnt[(t0.get("id"), t0.get("token"))] += 1
print(f"[A] eos banned - follow-up tools+think first token, 30 samples: {dict(cnt)}")
S = {"temperature": 1.0, "top_k": 64, "top_p": 0.95, "min_p": 0.0, "max_tokens": 6000}
for name, msgs in [("follow-up (Studio request)", R["messages"]), ("first question", R["messages"][:1])]:
    for k in range(3):
        r = post("/v1/chat/completions", {**b, "messages": msgs, **S})
        ch = r["choices"][0]; m = ch["message"]; u = r.get("usage", {}); t = r.get("timings", {})
        print(f"[A] eos banned - {name} try{k+1}: tokens={u.get('completion_tokens')} finish={ch.get('finish_reason')} "
              f"content={len(m.get('content') or '')}ch reasoning={len(m.get('reasoning_content') or '')}ch "
              f"tool_calls={[x['function']['name'] for x in (m.get('tool_calls') or [])]} tg={t.get('predicted_per_second',0):.1f}")
        if k == 0: open(f"{ld}/eosban-{name.split()[0]}.txt", "w").write(f"REASONING:\n{m.get('reasoning_content')}\n\nCONTENT:\n{m.get('content')}")
EOF
stop
for TAG in nodraft mtp; do
  extra=(); [[ $TAG == mtp ]] && extra=(--model-draft "$D" --spec-type draft-mtp --spec-draft-n-max 4 -ctkd q8_0 -ctvd q8_0)
  start "${extra[@]}"
  /usr/bin/python -I - "$PORT" "$TAG" >> $OUT 2>&1 <<'EOF'
import json, sys, urllib.request
port, tag = sys.argv[1:]
P = ["Explain the pathophysiology, diagnosis and stepwise management of diabetic ketoacidosis in adults, including fluid, insulin and potassium protocols.",
     "A 67-year-old presents with sudden painless vision loss in one eye. Give a structured differential diagnosis with key exam findings and urgent workup for each.",
     "Compare the mechanisms, indications, contraindications and major adverse effects of DOACs versus warfarin for atrial fibrillation."]
for temp in (0.0, 1.0):
    tg, dn, da = [], 0, 0
    for p in P:
        body = {"messages": [{"role": "user", "content": p}], "max_tokens": 512, "temperature": temp, "top_k": 64, "top_p": 0.95,
                "chat_template_kwargs": {"enable_thinking": False}}
        r = json.load(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions",
            json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=900))
        t = r["timings"]; tg.append(t["predicted_per_second"]); dn += t.get("draft_n", 0) or 0; da += t.get("draft_n_accepted", 0) or 0
    print(f"[B] {tag} temp={temp}: tg mean {sum(tg)/3:.2f} t/s (runs {', '.join(f'{x:.1f}' for x in tg)})" + (f" draft acc {da}/{dn}={da/dn:.2f}" if dn else ""))
EOF
  stop
done
echo "# done $(date)" >> $OUT
cat $OUT
