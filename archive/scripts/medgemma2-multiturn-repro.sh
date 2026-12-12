#!/usr/bin/env bash
# Reproduce Unsloth Studio's "empty message" on MedGemma-2 follow-up turns, unattended.
# Server = Studio's flags (--reasoning on, preserve_thinking false, -np 1, 64k, q8_0 KV, -ncmoe 24), arms: nodraft | mtp.
# Turn 1: one medical question. Turn 2 (follow-up) in 4 variants x 2 tries: thinking on/off x history with/without
# reasoning_content. Sampling = Studio's (temp 1.0, top_k 64, top_p 0.95). Prints one table at the end.
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
P=$(/usr/bin/python -I -c "import json;print(json.load(open('profiles/medgemma2-26b-a4b.json'))['gguf'])")
D=$(/usr/bin/python -I -c "import json;print(json.load(open('profiles/medgemma2-26b-a4b.json'))['spec']['model'])")
B=/home/sum/.unsloth/llama.cpp/build/bin/llama-server; PORT=8097
TS=$(date +%Y%m%d-%H%M); OUT=medgemma2-multiturn-repro-$TS.txt; LD=medgemma2-multiturn-repro-$TS.d; mkdir -p $LD
echo "# $(date) engine $(head -1 ~/.unsloth/llama.cpp/BUILD_INFO.txt)" > $OUT
for arm in nodraft mtp; do
  extra=(); [[ $arm == mtp ]] && extra=(--model-draft "$D" --spec-type draft-mtp --spec-draft-n-max 4 -ctkd q8_0 -ctvd q8_0)
  $B -m "$P" --port $PORT --parallel 1 --no-context-shift -c 65536 -ngl 99 --fit off --n-cpu-moe 24 --jinja \
     --cache-type-k q8_0 --cache-type-v q8_0 --reasoning on --chat-template-kwargs '{"preserve_thinking": false}' -fa on \
     "${extra[@]}" < /dev/null > $LD/server-$arm.log 2>&1 &
  pid=$!
  if ! ./llama-wait-ready.sh $PORT 240 > /dev/null; then echo "$arm: server failed $(grep ' E ' $LD/server-$arm.log | tail -1)" >> $OUT; kill $pid; wait $pid 2>/dev/null; continue; fi
  /usr/bin/python -I - "$PORT" "$arm" "$LD" >> $OUT <<'EOF'
import json, sys, urllib.request
port, arm, ld = sys.argv[1:]
S = {"temperature": 1.0, "top_k": 64, "top_p": 0.95}
def chat(msgs, think, max_tokens):
    body = {"messages": msgs, "max_tokens": max_tokens, **S}
    if think is not None: body["chat_template_kwargs"] = {"enable_thinking": think}
    r = json.load(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions",
        json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=900))
    m, t, u = r["choices"][0]["message"], r.get("timings", {}), r.get("usage", {})
    return m.get("content") or "", m.get("reasoning_content") or "", r["choices"][0].get("finish_reason"), u.get("completion_tokens"), t
q1 = "A 58-year-old man with type 2 diabetes has an HbA1c of 9.1% on metformin. Which second-line agents would you consider and why?"
c1, r1, f1, n1, t1 = chat([{"role": "user", "content": q1}], None, 1500)
print(f"{arm} turn1: tokens={n1} finish={f1} content={len(c1)}ch reasoning={len(r1)}ch tg={t1.get('predicted_per_second',0):.1f} t/s"
      + (f" draft {t1.get('draft_n_accepted')}/{t1.get('draft_n')}" if t1.get('draft_n') else ""))
open(f"{ld}/{arm}-turn1.txt", "w").write(f"REASONING:\n{r1}\n\nCONTENT:\n{c1}")
q2 = "He also has stage 3 chronic kidney disease. Does that change your recommendation?"
for think in (None, False):
    for keep_r in (False, True):
        a = {"role": "assistant", "content": c1}
        if keep_r and r1: a["reasoning_content"] = r1
        for k in range(2):
            c2, r2, f2, n2, t2 = chat([{"role": "user", "content": q1}, a, {"role": "user", "content": q2}], think, 600)
            tag = f"think={'default(on)' if think is None else 'off'} hist_reasoning={keep_r} try{k+1}"
            empty = "EMPTY" if not c2.strip() else "ok"
            print(f"{arm} turn2 {tag}: {empty} tokens={n2} finish={f2} content={len(c2)}ch reasoning={len(r2)}ch "
                  f"tg={t2.get('predicted_per_second',0):.1f}" + (f" draft {t2.get('draft_n_accepted')}/{t2.get('draft_n')}" if t2.get('draft_n') else ""))
            if k == 0: open(f"{ld}/{arm}-turn2-{think}-{keep_r}.txt", "w").write(f"REASONING:\n{r2}\n\nCONTENT:\n{c2}")
EOF
  kill $pid; wait $pid 2>/dev/null; sleep 3
done
echo "# done $(date); answers and server logs in $LD/" >> $OUT
cat $OUT
