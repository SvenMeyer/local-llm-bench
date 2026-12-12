#!/usr/bin/env bash
# Tuned llama.cpp arm for Qwen4-35B-A3B: no --cpu-moe, --fit puts experts on the GPU (stage-A runs left ~3.4 GB VRAM idle).
# MTP n3, 64k. Occupied probe + the same 3-prompt trace as the other arms. Waits for qwen4-35b-nomtp-probe.sh (PID $WAITPID).
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
[[ -n "${WAITPID:-}" ]] && while kill -0 $WAITPID 2>/dev/null; do sleep 30; done
say() { echo "[$(date +%H:%M:%S)] $*"; }
cpu_t() { sensors 2>/dev/null | awk '/Package id 0/{gsub(/[+°C]/,"",$4); print int($4)}'; }
say "## stage fit-arm"
pkill -TERM -x llama-server; pkill -TERM -x strata; sleep 5
for i in $(seq 1 20); do [[ $(cpu_t) -lt 65 ]] && break; sleep 15; done
TAG=$(date +%Y%m%d-%H%M); LOG=llama-serve-qwen4-35b-udq4kxl-fit-$TAG.log
CPU_MOE=0 MTP=1 CTX=65536 setsid ./llama-serve-qwen4-35b.sh > $LOG 2>&1 < /dev/null &
./llama-wait-ready.sh 8099 600 || { say "server failed"; tail -8 $LOG; exit 1; }
grep -iE "offloaded|fit|CUDA0 (model|KV|compute)" $LOG | tail -8 | sed 's/^/  /'
OUT=llama-bench-qwen4-35b-udq4kxl-fit-mtp3-occupied-$TAG.log
PORT=8099 NPREDICT=128 CHARS=2000,56000,224000 python3 llama-bench-occupied-ctx.py > $OUT 2>&1 & bp=$!
./llama-gpu-power-log.sh $OUT.power $bp & wait $bp
grep -E '^ +[0-9]|FAIL|trim' $OUT | sed 's/^/  /'
BT=$(mktemp -d); mkdir -p $BT/btop
printf 'update_ms = 1000\nshown_boxes = "cpu"\nshow_cpu_watts = True\nshow_gpu_info = "Off"\n' > $BT/btop/btop.conf
tmux -L strata-probe kill-server 2>/dev/null; tmux -L strata-probe new-session -d -x 170 -y 34 "env XDG_CONFIG_HOME=$BT btop"; sleep 2
TRACE_ROUNDS=3 python3 -I strata-throttle-trace.py llamacpp-fit-mtp1 $(pgrep -x llama-server | head -1) qwen4-35b-trace-$TAG-llamacpp-fit-mtp1.jsonl 2>&1 | sed 's/^/  /'
tmux -L strata-probe kill-server 2>/dev/null; rm -rf $BT
pkill -TERM -x llama-server
say "# fit-arm done"
