#!/usr/bin/env bash
# Extra tuning arm after qwen4-35b-strata-tune.sh: the best reserve/kv-resident setting + CPU expert pool on 5 P-cores
# (cooler CPU; Qwen3.8 steady A/B 2026-11-23: p5 21.5 vs balanced 19.6 t/s). No root needed.
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
[[ -n "${WAITPID:-}" ]] && while kill -0 $WAITPID 2>/dev/null; do sleep 20; done
export TRACE_MODEL=qwen4-35b-a3b-udq4kxl-strata-pr7790
BX="--vram-reserve-mib 160"; grep -q "best of t1/t2: t2" qwen4-35b-strata-tune-20261205.txt && BX="$BX --kv-resident 20480"
echo "=== arm t5-p5: EXTRA='$BX --pool-affinity p-cores --pool-workers 5'"
ARM=t5-p5 EXTRA="$BX --pool-affinity p-cores --pool-workers 5" STAGES="Str" ./qwen4-35b-strata-tune-lib.sh 2>&1 | grep -v temp1_max
pkill -TERM -x strata-host
echo "=== t5 done $(date +%T)"
