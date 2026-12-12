#!/usr/bin/env bash
# Strata PR #7790 tuning for Qwen4-35B-A3B on the 8 GB card: each arm = fresh start + the 3-prompt trace (3 rounds).
# KV stays int8 (user rule). Arms: reserve 160 MiB; + --kv-resident 20480; + learned profile; + spec 3.
# Usage: WAITPID=<pid> ./qwen4-35b-strata-tune.sh
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
[[ -n "${WAITPID:-}" ]] && while kill -0 $WAITPID 2>/dev/null; do sleep 20; done
export TRACE_MODEL=qwen4-35b-a3b-udq4kxl-strata-pr7790
P=/home/sum/.cache/huggingface/packs/qwen4-35b-udq4kxl
run() { echo "=== arm $1: EXTRA='$2' SPEC=${3:-2} PROFILE=${4:-neutral}"; ARM=$1 EXTRA="$2" SPEC=${3:-2} PROFILE=${4:-$P/expert-profile-40x256-neutral.bin} STAGES="Str" ./qwen4-35b-strata-tune-lib.sh 2>&1 | grep -v temp1_max; }
run t1-res160 "--vram-reserve-mib 160"
run t2-res160-kvres20k "--vram-reserve-mib 160 --kv-resident 20480"
[[ -f $P/expert-profile-learned.bin ]] && cp -f $P/expert-profile-learned.bin $P/expert-profile-learned-snap.bin
best=$(python3 -I - <<'EOF'
import json,glob
def ov(f):
    R=[json.loads(l) for l in open(f) if '"req"' in l]; t=sum(r['n'] for r in R); s=sum(r['last']-r['first'] for r in R if r['last'])
    return t/s if s else 0
a=sorted(glob.glob('qwen4-35b-trace-*-strata-pr7790-t1-res160.jsonl'))[-1:]; b=sorted(glob.glob('qwen4-35b-trace-*-strata-pr7790-t2-res160-kvres20k.jsonl'))[-1:]
print('t2' if b and a and ov(b[0])>ov(a[0])*1.02 else 't1')
EOF
)
[[ $best == t2 ]] && BX="--vram-reserve-mib 160 --kv-resident 20480" || BX="--vram-reserve-mib 160"
echo "=== best of t1/t2: $best ($BX)"
[[ -f $P/expert-profile-learned-snap.bin ]] && run t3-learned "$BX" 2 $P/expert-profile-learned-snap.bin
run t4-spec3 "$BX" 3
echo "=== tuning done $(date +%T)"
pkill -TERM -x strata-host
