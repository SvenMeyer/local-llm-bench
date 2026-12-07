#!/usr/bin/env bash
# MedGemma-2 26B-A4B-it UD-Q4_K_XL (gemma4 MoE, 17.0 GB) llama.cpp baseline on the 8 GB RTX 4070 Laptop.
# Engine: Unsloth bundle (~/.unsloth/llama.cpp, b13029-mix since 2026-12-07; b12966 backup in ~/.unsloth/llama.cpp-b12966-mix). KV q8_0, FA on (house rules), pp512 + tg128 at depth 0 and 8192.
# Sweeps -ncmoe (routed-expert layers kept in system RAM; 30 = all of them) from all-CPU down until it no longer fits.
# Usage: ./medgemma2-llamacpp-bench.sh [ncmoe values...]   Output: medgemma2-llamacpp-bench-<ts>.txt (+ .power)
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
B=/home/sum/.unsloth/llama.cpp/build/bin
M=$(ls /home/sum/.cache/lm-studio/models/hub/models--unsloth--medgemma-2-26B-A4B-it-GGUF/snapshots/*/medgemma-2-26B-A4B-it-UD-Q4_K_XL.gguf | head -1)
[[ -f "$M" ]] || { echo "model not found"; exit 1; }
OUT=medgemma2-llamacpp-bench-$(date +%Y%m%d-%H%M).txt
./llama-gpu-power-log.sh "$OUT.power" $$ &
NS=("${@:-30 24 20 16 12 8}"); NS=(${NS[*]})
common=(-m "$M" -ngl 99 -fa on -ctk q8_0 -ctv q8_0 -p 512 -n 128 -d 0,8192 -r 2 -o md)
{ echo "# $(date)  engine $(head -1 ~/.unsloth/llama.cpp/BUILD_INFO.txt)  power-profile $(powerprofilesctl get 2>/dev/null)"
  for n in "${NS[@]}"; do
    echo "## -ncmoe $n"
    r=$($B/llama-bench "${common[@]}" -ncmoe "$n" < /dev/null 2>&1)
    echo "$r" | grep -E '^\| (model|---|gemma)|error|failed|out of memory|CUDA'
    echo "$r" | grep -q '| *tg128' || { echo "## stop: -ncmoe $n did not run"; break; }
  done
  echo "# done $(date)"
} | tee "$OUT"
