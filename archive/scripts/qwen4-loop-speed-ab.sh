#!/usr/bin/env bash
# 2026-12-05: speed A/B of Strata's Qwen4-35B-A3B Loop adapter (recurrent depth) vs the stock official engine.
# Arms: base (MTP), base-nomtp, loop2 (+MTP try), loop2-nomtp, loop3-nomtp. 3-prompt trace, TRACE_ROUNDS each, cool-down to <=65 C between arms.
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
LOOPF=/home/sum/.cache/huggingface/packs/qwen4-loop/strata/Qwen4-35B-A3B-Loop.safetensors
TAG=$(date +%Y%m%d-%H%M); export TRACE_MODEL=qwen4-35b-a3b-udq4kxl-strata TRACE_ROUNDS=${TRACE_ROUNDS:-3}
ARMS=${ARMS:-"base base-nomtp loop2 loop2-nomtp loop3-nomtp"}
cool() { for i in $(seq 1 36); do t=$(( $(cat /sys/class/hwmon/hwmon*/temp1_input 2>/dev/null | sort -n | tail -1) / 1000 ))
           c=$(sensors 2>/dev/null | awk '/Package id 0/{gsub(/[+°C]/,"",$4); print int($4)}'); [[ ${c:-0} -le 65 ]] && break; sleep 5; done; echo "  cpu ${c:-?} C"; }
for arm in $ARMS; do
  unset LOOP LOOP_PASSES NOMTP
  case $arm in
    base) ;; base-nomtp) export NOMTP=1 ;;
    loop2) export LOOP=$LOOPF LOOP_PASSES=2 ;; loop2-nomtp) export LOOP=$LOOPF LOOP_PASSES=2 NOMTP=1 ;;
    loop3) export LOOP=$LOOPF LOOP_PASSES=3 ;; loop3-nomtp) export LOOP=$LOOPF LOOP_PASSES=3 NOMTP=1 ;;
  esac
  echo "=== $arm $(date +%T)"; cool
  t0=$(date +%s); ./qwen4-35b-strata-official-serve.sh 2>&1 | tail -3 | sed 's/^/  /'; rc=${PIPESTATUS[0]}
  log=$(ls -t strata-serve-qwen4-35b-official*.log | head -1)
  echo "  start rc=$rc in $(( $(date +%s)-t0 ))s, VRAM $(nvidia-smi --query-gpu=memory.used --format=csv,noheader)"
  grep -h -i -E 'loop|mtp.*(off|disabled)|error|refus' "$log" "$log.engine" 2>/dev/null | grep -v -i 'event loop' | head -6 | cut -c1-240 | sed 's/^/  log: /'
  [[ $rc == 0 ]] || { echo "  $arm FAILED to start/smoke"; continue; }
  python3 -I strata-throttle-trace.py "$arm" $(pgrep -f 'q4lite-0.1.74/strata --serve' | head -1) qwen4-loop-trace-$TAG-$arm.jsonl 2>&1 | sed 's/^/  /'
done
echo "=== restore base $(date +%T)"; unset LOOP LOOP_PASSES NOMTP; ./qwen4-35b-strata-official-serve.sh 2>&1 | tail -1
echo DONE
