#!/usr/bin/env bash
# MedGemma-2 26B-A4B: does the MTP drafter pay off at Unsloth Studio's sampling (thinking on, temp 1.0, top_k 64, top_p 0.95)?
# Arms: nodraft, mtp n-max 4, mtp n-max 2; order ABC CBA so thermal drift hits every arm equally.
# 4 generic medical prompts x 1024 tokens per round. A 1 s GPU sampler marks braked samples (SM clock < 1000 MHz).
# Unattended; prints one summary table at the end. Studio must not have a model loaded.
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
J=profiles/medgemma2-26b-a4b.json
P=$(/usr/bin/python -I -c "import json;print(json.load(open('$J'))['gguf'])")
D=$(/usr/bin/python -I -c "import json;print(json.load(open('$J'))['spec']['model'])")
B=/home/sum/.unsloth/llama.cpp/build/bin/llama-server; PORT=8097
STAMP=$(date +%Y%m%d-%H%M); OUT=medgemma2-mtp-temp1-ab-$STAMP.txt; JS=medgemma2-mtp-temp1-ab-$STAMP.jsonl
base=(-m "$P" --port $PORT --parallel 1 --no-context-shift -c 65536 -ngl 99 --fit off --n-cpu-moe 24 --jinja
      --cache-type-k q8_0 --cache-type-v q8_0 --reasoning on --chat-template-kwargs '{"preserve_thinking": false}'
      -fa on --logit-bias 1-10)
: > "$JS"
nvidia-smi --query-gpu=timestamp,clocks.sm,power.draw,temperature.gpu --format=csv,noheader,nounits -lms 1000 > "$OUT.power" &
SMI=$!
trap 'kill $SMI 2>/dev/null' EXIT
for ARM in nodraft mtp4 mtp2 mtp2 mtp4 nodraft; do
  extra=()
  case $ARM in mtp4) extra=(--model-draft "$D" --spec-type draft-mtp --spec-draft-n-max 4 -ctkd q8_0 -ctvd q8_0) ;;
               mtp2) extra=(--model-draft "$D" --spec-type draft-mtp --spec-draft-n-max 2 -ctkd q8_0 -ctvd q8_0) ;; esac
  $B "${base[@]}" "${extra[@]}" < /dev/null > medgemma2-serve-ab-$ARM.log 2>&1 & pid=$!
  if ! ./llama-wait-ready.sh $PORT 300 > /dev/null; then echo "$ARM: server did not come up" >> "$OUT"; kill $pid; wait $pid; continue; fi
  /usr/bin/python -I - "$PORT" "$ARM" >> "$JS" <<'EOF'
import json, sys, time, urllib.request
port, arm = sys.argv[1:]
P = ["Explain the pathophysiology, diagnosis and stepwise management of diabetic ketoacidosis in adults, including fluid, insulin and potassium protocols.",
     "A 67-year-old presents with sudden painless vision loss in one eye. Give a structured differential diagnosis with key exam findings and urgent workup for each.",
     "Compare the mechanisms, indications, contraindications and major adverse effects of DOACs versus warfarin for atrial fibrillation.",
     "Write a patient-friendly explanation of chronic kidney disease stages, what eGFR and albuminuria mean, and lifestyle and medication measures at each stage."]
for i, p in enumerate(P):
    body = {"messages": [{"role": "user", "content": p}], "max_tokens": 1024, "temperature": 1.0, "top_k": 64, "top_p": 0.95,
            "min_p": 0.0, "seed": 4242 + i, "chat_template_kwargs": {"enable_thinking": True, "preserve_thinking": False}}
    t0 = time.time()
    r = json.load(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions",
        json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=900))
    t = r["timings"]
    print(json.dumps({"arm": arm, "prompt": i, "t0": t0, "t1": time.time(), "tg": t["predicted_per_second"],
                      "n": t["predicted_n"], "draft_n": t.get("draft_n", 0), "draft_acc": t.get("draft_n_accepted", 0)}), flush=True)
EOF
  kill $pid; wait $pid 2>/dev/null; sleep 5
done
kill $SMI 2>/dev/null
/usr/bin/python -I - "$JS" "$OUT.power" > "$OUT" <<'EOF'
import json, sys, statistics as st, datetime as dt
rows = [json.loads(l) for l in open(sys.argv[1]) if l.strip()]
pw = []
for l in open(sys.argv[2]):
    f = [x.strip() for x in l.split(",")]
    try: pw.append((dt.datetime.strptime(f[0], "%Y/%m/%d %H:%M:%S.%f").timestamp(), float(f[1]), float(f[2]), float(f[3])))
    except Exception: pass
def gpu(a, b):
    s = [x for x in pw if a <= x[0] <= b]
    return s
print("MedGemma-2 26B-A4B, Studio sampling (thinking on, temp 1.0, top_k 64, top_p 0.95), 1024 tok x 4 prompts x 2 rounds per arm")
print(f"{'arm':8} {'tg mean':>8} {'median':>7} {'min':>6} {'max':>6} {'tokens':>7} {'draft acc':>10} {'braked':>7} {'GPU max C':>9}")
base = None
for arm in ("nodraft", "mtp4", "mtp2"):
    r = [x for x in rows if x["arm"] == arm]
    if not r: print(f"{arm:8} no data"); continue
    tg = [x["tg"] for x in r]; dn = sum(x["draft_n"] or 0 for x in r); da = sum(x["draft_acc"] or 0 for x in r)
    s = [y for x in r for y in gpu(x["t0"], x["t1"])]
    br = sum(1 for y in s if y[1] < 1000) / len(s) if s else float("nan")
    tw = sum(x["n"] for x in r) / sum(x["n"] / x["tg"] for x in r)   # token-weighted mean
    if arm == "nodraft": base = tw
    rel = f" ({(tw/base-1)*100:+.1f}%)" if base and arm != "nodraft" else ""
    print(f"{arm:8} {tw:8.2f} {st.median(tg):7.2f} {min(tg):6.1f} {max(tg):6.1f} {sum(x['n'] for x in r):7d} "
          f"{(f'{da/dn:.2f}' if dn else '-'):>10} {br:7.0%} {max((y[3] for y in s), default=0):9.0f}{rel}")
print("\nper run (arm, round order):")
for x in rows: print(f"  {x['arm']:8} p{x['prompt']}  {x['tg']:5.1f} t/s  {x['n']:4d} tok" + (f"  acc {x['draft_acc']}/{x['draft_n']}" if x['draft_n'] else ""))
EOF
echo "# done $(date)" >> "$OUT"
cat "$OUT"
