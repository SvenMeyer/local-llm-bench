#!/usr/bin/env bash
# Real no-MTP occupied probe for Qwen4-35B-A3B on llama.cpp b12966-mix (stage A of qwen4-35b-pipeline.sh ran with the
# in-file MTP auto-enabled). Waits for the strata script (PID $WAITPID) to exit first.
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
[[ -n "${WAITPID:-}" ]] && while kill -0 $WAITPID 2>/dev/null; do sleep 30; done
echo "## stage A-nomtp $(date +%T)"
pkill -TERM -x llama-server; pkill -TERM -x strata; sleep 5
for i in $(seq 1 20); do [[ $(sensors | awk '/Package id 0/{gsub(/[+°C]/,"",$4); print int($4)}') -lt 65 ]] && break; sleep 15; done
TAG=$(date +%Y%m%d-%H%M); LOG=llama-serve-qwen4-35b-udq4kxl-nomtp-$TAG.log
MTP=0 CTX=65536 setsid ./llama-serve-qwen4-35b.sh > $LOG 2>&1 < /dev/null &
./llama-wait-ready.sh 8099 600 || { echo "#   server failed"; tail -5 $LOG; exit 1; }
echo "#   MTP lines in server log: $(grep -ci 'MTP draft context' $LOG) (want 0)"
OUT=llama-bench-qwen4-35b-udq4kxl-nomtp-occupied-$TAG.log
PORT=8099 NPREDICT=128 CHARS=2000,56000,224000 python3 llama-bench-occupied-ctx.py > $OUT 2>&1 & bp=$!
./llama-gpu-power-log.sh $OUT.power $bp & wait $bp
grep -E '^ +[0-9]|FAIL|trim|^# n_ctx' $OUT
pkill -TERM -x llama-server
echo "# A-nomtp done $(date +%T)"
