#!/usr/bin/env bash
# 24-run agent suite on Strata 0.2.20 / engine 0.1.66, GSQ IQ3_S, 64k, DFlash2, tail skip off + route prior 1.5,
# SSD conversation cache off. Same SEEDS and MAX_TOKENS as the 2026-11-07 run on 0.2.11, which it is compared with.
# Also logs CPU frequency, GPU load and PCIe generation every 2 s to count firmware-throttled time.
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
STRATA=~/.local/bin/strata; PORT=8099; COOL=65
LABEL=strata0220-iq3s-noskip-prior15-nospill; OLD=strata0211-iq3s-noskip-prior15
MODEL=/home/sum/.cache/huggingface/models/ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-IQ3_S-GGUF
[[ -e llama-agent-eval-$LABEL.jsonl ]] && { echo "results for $LABEL already exist, not overwriting"; exit 2; }
say() { echo "[$(date +%H:%M:%S)] $*"; }
cpu_t() { sensors 2>/dev/null | awk '/Package id 0/{gsub(/[+°C]/,"",$4); print int($4)}'; }
$STRATA launch --stop </dev/null >/dev/null 2>&1
for i in $(seq 1 80); do [[ $(cpu_t) -lt $COOL ]] && break; sleep 5; done
say "launching $LABEL (CPU $(cpu_t)C), engine $($STRATA --version | awk '{print $4}' | tr -d ';')"
$STRATA launch --model-path $MODEL --model iq3_s --context 64k --vision off --access local --port $PORT --no-api-key --yes --no-tui --restart \
  --drafting dflash2 --set STRATA_ROUTE_TAIL_SKIP=0 --set STRATA_ROUTE_PRIOR=1.5 --set conversation-spill-mib=0 </dev/null >/dev/null 2>&1
ok=0; for i in $(seq 1 90); do curl -s -m3 localhost:$PORT/v1/models | grep -q '"loaded"' && { ok=1; break; }; sleep 2; done
(( ok )) || { say "server not ready"; exit 1; }
nvidia-smi --query-gpu=timestamp,temperature.gpu,clocks.sm,power.draw --format=csv,noheader -l 10 > llama-agent-eval-$LABEL.log.power & pw=$!
( while :; do m=0; for c in 0 2 4 6 8 10; do f=$(cat /sys/devices/system/cpu/cpu$c/cpufreq/scaling_cur_freq); (( f > m )) && m=$f; done
    echo "$(date +%s) $((m/1000)) $(nvidia-smi --query-gpu=utilization.gpu,pcie.link.gen.current --format=csv,noheader,nounits | tr -d ' ' | tr ',' ' ')"; sleep 2; done ) > llama-agent-eval-$LABEL.log.throttle & fp=$!
trap 'kill $pw $fp 2>/dev/null' EXIT
say "suite started"
LABEL=$LABEL PORT=$PORT SEEDS=1,2,3 MAX_TOKENS=21846 python3 -I llama-agent-eval.py < /dev/null >> llama-agent-eval-$LABEL.log 2>&1
say "eval exit $?"
kill $pw $fp 2>/dev/null
command cp -f ~/.local/state/strata/launch/iq3_s-64k.engine.log llama-serve-$LABEL.engine.log
$STRATA launch --stop </dev/null >/dev/null 2>&1
python3 -I llama-agent-eval-summary.py $OLD $LABEL 2>&1
awk '$3>=50{n++; if($2<=600)t++} END{printf "GPU-busy samples %d, throttled (P-cores <=600 MHz) %d = %.0f%%\n",n,t,n?100*t/n:0}' llama-agent-eval-$LABEL.log.throttle
say "# suite done"
