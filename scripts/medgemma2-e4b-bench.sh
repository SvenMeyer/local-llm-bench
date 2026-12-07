#!/usr/bin/env bash
# MedGemma-2 E4B-it UD-Q6_K_XL (gemma4 dense, per-layer embeddings): fully on the GPU, speed, VRAM and PDF-page-to-Markdown.
#  1. llama-bench pp512/tg128 at depth 0 and 16k (q8_0 KV, -fa 1).
#  2. text server arms (64k): no drafter, E4B MTP drafter n-max 2 and 4; 3 prompts x 512 tok at temp 0 and Studio temp 1.0.
#  3. vision arms (mmproj-F16): 3 public PDF pages rendered at 200 dpi -> Markdown, temp 0, thinking off; output compared
#     with pymupdf4llm's text-layer Markdown (word similarity, number recall). Default and 1120 image tokens, 64k and 128k ctx.
# Unattended; 1 s GPU sampler flags braked runs (SM < 1000 MHz); prints one summary at the end. Nothing else may use the GPU.
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
SNAP=/home/sum/.cache/lm-studio/models/hub/models--unsloth--medgemma-2-E4B-it-GGUF/snapshots/2b6419abdd5464520b48c3e62415c9f18e5dd2c2
M=$SNAP/medgemma-2-E4B-it-UD-Q6_K_XL.gguf; MM=$SNAP/mmproj-F16.gguf
D=/home/sum/.cache/huggingface/hub/models--unsloth--gemma-4-E4B-it-GGUF/snapshots/bfc15c382204943c3a8fff0c750b94ae2364d7a3/MTP/mtp-gemma-4-E4B-it-Q8_0.gguf
BIN=/home/sum/.unsloth/llama.cpp/build/bin; PORT=8096
STAMP=$(date +%Y%m%d-%H%M); OUT=medgemma2-e4b-bench-$STAMP.txt; JS=medgemma2-e4b-bench-$STAMP.jsonl; PG=medgemma2-e4b-pages-$STAMP
mkdir -p "$PG"; : > "$JS"
nvidia-smi --query-gpu=timestamp,clocks.sm,power.draw,temperature.gpu,memory.used --format=csv,noheader,nounits -lms 1000 > "$OUT.power" &
SMI=$!; trap 'kill $SMI 2>/dev/null' EXIT

# test pages (public docs on this box) + pymupdf4llm reference Markdown
$HOME/envs/pymupdf_env/bin/python -I - "$PG" <<'EOF'
import sys, pymupdf, pymupdf4llm
pg = sys.argv[1]
for name, f, i in [("ijs-p1-text", "/usr/share/doc/ijs/ijs_spec.pdf", 0),
                   ("ijs-p12-table", "/usr/share/doc/ijs/ijs_spec.pdf", 11),
                   ("wavpack-p2-dense", "/usr/share/doc/wavpack/WavPack5FileFormat.pdf", 1)]:
    d = pymupdf.open(f)
    d[i].get_pixmap(dpi=200).save(f"{pg}/{name}.png")
    open(f"{pg}/{name}.ref.md", "w").write(pymupdf4llm.to_markdown(d, pages=[i]))
EOF

echo "== llama-bench" > "$OUT.bench"
[ -n "${ARMS:-}" ] || $BIN/llama-bench -m "$M" -ngl 99 -fa 1 -ctk q8_0 -ctv q8_0 -p 512 -n 128 -d 0,16384 -r 2 -o md >> "$OUT.bench" 2>&1

run_arm() {   # name kind(text|pages) args...
  local ARM=$1 KIND=$2; shift 2
  $BIN/llama-server -m "$M" --port $PORT --parallel 1 --no-context-shift -ngl 99 --fit off -fa on --jinja \
      --cache-type-k q8_0 --cache-type-v q8_0 "$@" < /dev/null > medgemma2-serve-e4b-$ARM.log 2>&1 & local pid=$!
  if ! ./llama-wait-ready.sh $PORT 300 > /dev/null; then
    echo "{\"arm\": \"$ARM\", \"error\": \"no start: $(grep -a -m1 -i -E 'out of memory|error' medgemma2-serve-e4b-$ARM.log | tr -d '"\\' | cut -c1-150)\"}" >> "$JS"
    kill $pid 2>/dev/null; wait $pid 2>/dev/null; sleep 3; return
  fi
  sleep 2
  local vram=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits)
  echo "{\"arm\": \"$ARM\", \"vram_mib\": $vram}" >> "$JS"
  /usr/bin/python -I - "$PORT" "$ARM" "$KIND" "$PG" >> "$JS" <<'EOF'
import base64, json, re, sys, time, urllib.request, difflib
port, arm, kind, pg = sys.argv[1:]
def chat(body):
    t0 = time.time()
    r = json.load(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions",
        json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=900))
    return r, t0, time.time()
if kind == "text":
    P = ["Explain the pathophysiology, diagnosis and stepwise management of diabetic ketoacidosis in adults, including fluid, insulin and potassium protocols.",
         "A 67-year-old presents with sudden painless vision loss in one eye. Give a structured differential diagnosis with key exam findings and urgent workup for each.",
         "Compare the mechanisms, indications, contraindications and major adverse effects of DOACs versus warfarin for atrial fibrillation."]
    for temp in (0.0, 1.0):
        for i, p in enumerate(P):
            r, t0, t1 = chat({"messages": [{"role": "user", "content": p}], "max_tokens": 512, "temperature": temp, "top_k": 64,
                              "top_p": 0.95, "seed": 7 + i, "chat_template_kwargs": {"enable_thinking": False}})
            t = r["timings"]
            print(json.dumps({"arm": arm, "test": f"text t{temp:g} p{i}", "t0": t0, "t1": t1, "tg": t["predicted_per_second"],
                              "n": t["predicted_n"], "draft_n": t.get("draft_n", 0), "draft_acc": t.get("draft_n_accepted", 0)}), flush=True)
else:
    SYS = ("Convert this PDF page image to GitHub-flavored Markdown. Transcribe all text exactly as printed, in reading order. "
           "Keep headings, lists and tables (as Markdown tables). Do not summarize, translate, correct, add or omit anything. "
           "Output only the Markdown.")
    words = lambda s: re.sub(r"[*#|_`>-]+", " ", s.lower()).split()
    nums = lambda s: set(re.findall(r"\d+(?:[.,]\d+)?", s))
    for name in ("ijs-p1-text", "ijs-p12-table", "wavpack-p2-dense"):
        img = base64.b64encode(open(f"{pg}/{name}.png", "rb").read()).decode()
        r, t0, t1 = chat({"messages": [{"role": "user", "content": [{"type": "image_url", "image_url": {"url": f"data:image/png;base64,{img}"}},
                                                                    {"type": "text", "text": SYS}]}],
                          "max_tokens": 3000, "temperature": 0.0, "chat_template_kwargs": {"enable_thinking": False}})
        md = r["choices"][0]["message"]["content"] or ""; t = r["timings"]
        open(f"{pg}/{name}.{arm}.md", "w").write(md)
        ref = open(f"{pg}/{name}.ref.md").read()
        sim = difflib.SequenceMatcher(None, words(ref), words(md), autojunk=False).ratio()
        rn, on = nums(ref), nums(md)
        print(json.dumps({"arm": arm, "test": f"page {name}", "t0": t0, "t1": t1, "tg": t["predicted_per_second"], "n": t["predicted_n"],
                          "prompt_n": t["prompt_n"], "pp_s": t["prompt_ms"] / 1000, "wall_s": t1 - t0,
                          "draft_n": t.get("draft_n", 0), "draft_acc": t.get("draft_n_accepted", 0),
                          "finish": r["choices"][0]["finish_reason"], "sim": round(sim, 3),
                          "num_recall": round(len(rn & on) / len(rn), 3) if rn else None, "num_extra": len(on - rn)}), flush=True)
EOF
  grep -a -E 'CUDA0 (model|KV|compute) buffer size|CLIP.*buffer|image.*tokens' medgemma2-serve-e4b-$ARM.log | head -8 | sed "s/^/[$ARM] /" >> "$OUT.buffers"
  kill $pid; wait $pid 2>/dev/null; sleep 4
}
: > "$OUT.buffers"
DR2=(--model-draft "$D" --spec-type draft-mtp --spec-draft-n-max 2 -ctkd q8_0 -ctvd q8_0)
DR4=(--model-draft "$D" --spec-type draft-mtp --spec-draft-n-max 4 -ctkd q8_0 -ctvd q8_0)
arm() { case $1 in
  t-nodraft)  run_arm $1 text  -c 65536 --no-mmproj ;;
  t-mtp2)     run_arm $1 text  -c 65536 --no-mmproj "${DR2[@]}" ;;
  t-mtp4)     run_arm $1 text  -c 65536 --no-mmproj "${DR4[@]}" ;;
  v-nodraft)  run_arm $1 pages -c 65536 --mmproj "$MM" ;;
  v-mtp2)     run_arm $1 pages -c 65536 --mmproj "$MM" "${DR2[@]}" ;;
  v-mtp4)     run_arm $1 pages -c 65536 --mmproj "$MM" "${DR4[@]}" ;;
  v-hires)    run_arm $1 pages -c 65536 --mmproj "$MM" "${DR2[@]}" --image-min-tokens 1120 --image-max-tokens 1120 ;;
  v-128k)     run_arm $1 pages -c 131072 --mmproj "$MM" "${DR2[@]}" ;;
  v560-64k-mtp4)   run_arm $1 pages -c 65536 --mmproj "$MM" "${DR4[@]}" --image-min-tokens 560 --image-max-tokens 560 ;;
  v1120-32k-mtp4)  run_arm $1 pages -c 32768 --mmproj "$MM" "${DR4[@]}" --image-min-tokens 1120 --image-max-tokens 1120 ;;
  v1120-32k-nodraft) run_arm $1 pages -c 32768 --mmproj "$MM" --image-min-tokens 1120 --image-max-tokens 1120 ;;
  v1120-16k-mtp4)  run_arm $1 pages -c 16384 --mmproj "$MM" "${DR4[@]}" --image-min-tokens 1120 --image-max-tokens 1120 ;;
  *) echo "unknown arm $1" >&2 ;;
esac; }
# ARMS="a b c" ./medgemma2-e4b-bench.sh runs only those arms (and skips llama-bench)
for a in ${ARMS:-t-nodraft t-mtp2 t-mtp4 v-nodraft v-mtp2 v-mtp4 v-hires v-128k}; do arm $a; done
kill $SMI 2>/dev/null

/usr/bin/python -I - "$JS" "$OUT.power" > "$OUT" <<'EOF'
import json, sys, datetime as dt, statistics as st, collections
rows = [json.loads(l) for l in open(sys.argv[1]) if l.strip()]
pw = []
for l in open(sys.argv[2]):
    f = [x.strip() for x in l.split(",")]
    try: pw.append((dt.datetime.strptime(f[0], "%Y/%m/%d %H:%M:%S.%f").timestamp(), float(f[1])))
    except Exception: pass
def braked(x):
    s = [c for t, c in pw if x["t0"] <= t <= x["t1"]]
    return sum(c < 1000 for c in s) / len(s) if s else 0
print("MedGemma-2 E4B-it UD-Q6_K_XL, all layers on GPU, q8_0 KV, -fa on. Runs with >5% braked GPU samples are marked * and left out of means.")
arms = collections.OrderedDict()
for r in rows: arms.setdefault(r["arm"], []).append(r)
print(f"\n{'arm':10} {'VRAM MiB':>8}  result")
for a, rs in arms.items():
    err = [r for r in rs if "error" in r]; vr = [r["vram_mib"] for r in rs if "vram_mib" in r]
    if err: print(f"{a:10} {'-':>8}  FAILED: {err[0]['error']}"); continue
    print(f"{a:10} {vr[0] if vr else '-':>8}")
    groups = collections.OrderedDict()
    for r in rs:
        if "test" not in r: continue
        k = r["test"].rsplit(" p", 1)[0] if r["test"].startswith("text") else r["test"]
        groups.setdefault(k, []).append(r)
    for k, g in groups.items():
        ok = [r for r in g if braked(r) <= 0.05]
        tg = sum(r["n"] for r in ok) / sum(r["n"] / r["tg"] for r in ok) if ok else float("nan")
        dn = sum(r["draft_n"] or 0 for r in g); da = sum(r["draft_acc"] or 0 for r in g)
        extra = f" acc {da/dn:.2f}" if dn else ""
        if k.startswith("page"):
            r = g[0]
            extra += (f" | img+prompt {r['prompt_n']} tok, pp {r['pp_s']:.1f}s, wall {r['wall_s']:.0f}s, {r['n']} tok out ({r['finish']}),"
                      f" sim {r['sim']:.2f}, numbers {r['num_recall']} recall / {r['num_extra']} extra")
        mark = "" if len(ok) == len(g) else f" *{len(g)-len(ok)} braked"
        print(f"{'':10} {'':8}  {k:28} {tg:6.1f} t/s{extra}{mark}")
EOF
{ echo; cat "$OUT.bench"; echo; echo "== buffers"; cat "$OUT.buffers"; echo "# done $(date)"; } >> "$OUT"
cat "$OUT"
