#!/usr/bin/env bash
# MedGemma-2 26B-A4B UD-Q4_K_XL: end-to-end llama-server A/B of speed options on the 8 GB RTX 4070 Laptop. Runs unattended.
# Arms: base (-ncmoe N) | moecache (+ --moe-cache-mib auto) | mtp (+ base Gemma-4 MTP drafter Q8_0, draft-mtp n-max 4) | both.
# Per arm: start at NCMOE and step up until the server loads (OOM -> +1), then 3 medical prompts x 512 tokens (temp 0,
# thinking off) while a 1 s sampler logs GPU util / power / SM clock and whole-CPU busy %. Prints one summary at the end.
# House rules: KV q8_0, FA on, same context (CTX, default 65536) and -np 1 in every arm.
# Usage: [NCMOE=22] [CTX=65536] [ARMS="base moecache mtp both"] ./medgemma2-llamacpp-serve-ab.sh
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
B=/home/sum/.unsloth/llama.cpp/build/bin
M=$(ls /home/sum/.cache/lm-studio/models/hub/models--unsloth--medgemma-2-26B-A4B-it-GGUF/snapshots/*/medgemma-2-26B-A4B-it-UD-Q4_K_XL.gguf | head -1)
D=$(ls /home/sum/.cache/huggingface/hub/models--unsloth--gemma-4-26B-A4B-it-GGUF/snapshots/*/MTP/mtp-gemma-4-26B-A4B-it-Q8_0.gguf 2>/dev/null | head -1)
NCMOE=${NCMOE:-22}; CTX=${CTX:-65536}; PORT=8097
TS=$(date +%Y%m%d-%H%M); OUT=medgemma2-serve-ab-$TS.txt; LD=medgemma2-serve-ab-$TS.d; mkdir -p "$LD"
echo "# $(date) engine $(head -1 ~/.unsloth/llama.cpp/BUILD_INFO.txt) ctx=$CTX start-ncmoe=$NCMOE" > "$OUT"

sampler() {  # $1 = out file; 1 s samples until killed: gpu_util% power_W sm_MHz cpu_busy%
  local a b; read -r _ a1 a2 a3 a4 a5 a6 a7 _ < /proc/stat
  while :; do sleep 1
    read -r _ b1 b2 b3 b4 b5 b6 b7 _ < /proc/stat
    local tot=$(( (b1+b2+b3+b4+b5+b6+b7) - (a1+a2+a3+a4+a5+a6+a7) )) idle=$(( (b4+b5) - (a4+a5) ))
    a1=$b1 a2=$b2 a3=$b3 a4=$b4 a5=$b5 a6=$b6 a7=$b7
    echo "$(nvidia-smi --query-gpu=utilization.gpu,power.draw,clocks.sm --format=csv,noheader,nounits | tr -d ' ' | tr ',' ' ') $(( tot ? 100*(tot-idle)/tot : 0 ))"
  done > "$1"
}

run_arm() { local arm=$1; shift; local n=$NCMOE pid ok=0
  for n in $(seq $NCMOE $((NCMOE+8))); do
    $B/llama-server -m "$M" --port $PORT -ngl 99 -fa on -ctk q8_0 -ctv q8_0 -c $CTX -np 1 --jinja -ncmoe $n "$@" < /dev/null > "$LD/$arm.log" 2>&1 &
    pid=$!
    if ./llama-wait-ready.sh $PORT 180 > /dev/null; then ok=1; break; fi
    kill $pid 2>/dev/null; wait $pid 2>/dev/null
    grep -q 'out of memory' "$LD/$arm.log" || break      # not an OOM: give up on this arm
  done
  [[ $ok == 1 ]] || { echo "$arm | failed to load: $(grep -E ' E ' "$LD/$arm.log" | tail -1 | cut -c1-120)" >> "$LD/rows"; return; }
  local vram=$(nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits)
  sampler "$LD/$arm.load" & local sp=$!
  local res=$(/usr/bin/python -I - "$PORT" "$LD/$arm.sample.txt" <<'EOF'
import json, sys, urllib.request
port, sample = sys.argv[1:]
P = ["Explain the pathophysiology, diagnosis and stepwise management of diabetic ketoacidosis in adults, including fluid, insulin and potassium protocols.",
     "A 67-year-old presents with sudden painless vision loss in one eye. Give a structured differential diagnosis with key exam findings and urgent workup for each.",
     "Compare the mechanisms, indications, contraindications and major adverse effects of DOACs versus warfarin for atrial fibrillation."]
tg, pp, dn, da = [], [], 0, 0
for i, p in enumerate(P):
    body = {"messages": [{"role": "user", "content": p}], "max_tokens": 512, "temperature": 0, "chat_template_kwargs": {"enable_thinking": False}}
    r = json.load(urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions",
        json.dumps(body).encode(), {"Content-Type": "application/json"}), timeout=900))
    t = r.get("timings", {}); tg.append(t.get("predicted_per_second", 0)); pp.append(t.get("prompt_per_second", 0))
    dn += t.get("draft_n", 0) or 0; da += t.get("draft_n_accepted", 0) or 0
    if i == 0: open(sample, "w").write(r["choices"][0]["message"]["content"])
acc = f"{da/dn:.2f}" if dn else "-"
print(f"{sum(tg)/3:.2f} | {min(tg):.2f}-{max(tg):.2f} | {sum(pp)/3:.0f} | {acc}")
EOF
)
  kill $sp; wait $sp 2>/dev/null; kill $pid; wait $pid 2>/dev/null; sleep 3
  local load=$(awk '{g+=$1; if($1>gm)gm=$1; w+=$2; c+=$4; k++} END{if(k) printf "%.0f%% (max %d%%) | %.0f W | %.0f%%", g/k, gm, w/k, c/k}' "$LD/$arm.load")
  echo "$arm | $n | ${res:-request failed} | $vram | $load" >> "$LD/rows"
}

for arm in ${ARMS:-base moecache mtp both}; do
  case $arm in
    base)     run_arm base ;;
    moecache) run_arm moecache --moe-cache-mib auto ;;
    mtp)      [[ -f "$D" ]] && run_arm mtp  --model-draft "$D" --spec-type draft-mtp --spec-draft-n-max 4 -ctkd q8_0 -ctvd q8_0 ;;
    both)     [[ -f "$D" ]] && run_arm both --moe-cache-mib auto --model-draft "$D" --spec-type draft-mtp --spec-draft-n-max 4 -ctkd q8_0 -ctvd q8_0 ;;
  esac
done
{ echo "| arm | ncmoe | tg mean t/s | tg range | pp t/s | draft acc | VRAM MiB | GPU util mean | GPU W | CPU busy (20 thr) |"
  echo "|---|---|---|---|---|---|---|---|---|---|"
  sed 's/^/| /; s/$/ |/' "$LD/rows"
  echo; echo "# done $(date); per-arm logs, 1 s load traces and sample answers in $LD/"; } >> "$OUT"
cat "$OUT"
