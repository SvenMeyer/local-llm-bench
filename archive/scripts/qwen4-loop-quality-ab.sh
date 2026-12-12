#!/usr/bin/env bash
# 2026-12-05: initial quality A/B of Strata's Qwen4 Loop adapter: reasoning probe (10 exact answers) + agent suite (8 tasks, seed 1)
# per arm, base first, then loop2 (+MTP). Server restored to base at the end. Cool-down to <=65 C before each step.
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
LOOPF=/home/sum/.cache/huggingface/packs/qwen4-loop/strata/Qwen4-35B-A3B-Loop.safetensors
ARMS=${ARMS:-"base loop2"}
cool() { for i in $(seq 1 60); do c=$(sensors 2>/dev/null | awk '/Package id 0/{gsub(/[+°C]/,"",$4); print int($4)}'); [[ ${c:-0} -le 65 ]] && break; sleep 5; done; echo "  cpu ${c:-?} C $(date +%T)"; }
for arm in $ARMS; do
  unset LOOP LOOP_PASSES NOMTP
  case $arm in base) ;; loop2) export LOOP=$LOOPF LOOP_PASSES=2 ;; loop3) export LOOP=$LOOPF LOOP_PASSES=3 ;; esac
  echo "=== $arm $(date +%T)"; cool
  ./qwen4-35b-strata-official-serve.sh 2>&1 | tail -1 | sed 's/^/  /' || { echo "  start failed"; continue; }
  LABEL=$arm python3 -I qwen4-reason-probe.py 2>&1 | sed 's/^/  /'
  cool
  LABEL=qwen4-loopab-$arm SEEDS=1 python3 llama-agent-eval.py > llama-agent-eval-qwen4-loopab-$arm.log 2>&1
  tail -12 llama-agent-eval-qwen4-loopab-$arm.log | sed 's/^/  /'
done
echo "=== restore base $(date +%T)"; unset LOOP LOOP_PASSES NOMTP; ./qwen4-35b-strata-official-serve.sh 2>&1 | tail -1
echo DONE
