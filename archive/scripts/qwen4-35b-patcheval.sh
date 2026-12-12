#!/usr/bin/env bash
# PatchEval on the tuned Strata PR #7790 setup for Qwen4-35B-A3B (podman sandbox): 1-task smoke test, then all 20 tasks.
# Settings: reserve 160 MiB, learned expert profile, MTP window 2, 64k int8 KV (+ P-core pool if the t5 arm won).
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
[[ -n "${WAITPID:-}" ]] && while kill -0 $WAITPID 2>/dev/null; do sleep 20; done
say() { echo "[$(date +%H:%M:%S)] $*"; }
P=/home/sum/.cache/huggingface/packs/qwen4-35b-udq4kxl
# tuning result (2026-12-05 01:56): t5 P-core pool won (rounds 1-3 47.9 t/s vs t3 39.9, brake later)
X="--vram-reserve-mib 160 --pool-affinity p-cores --pool-workers 5"
say "Strata settings: $X, profile learned-snap, spec 2"
ARM=pe EXTRA="$X" SPEC=2 PROFILE=$P/expert-profile-learned-snap.bin STAGES="Start" ./qwen4-35b-strata-serve-lib.sh 2>&1 | grep -v temp1_max
curl -s -m5 localhost:8099/health | grep -q '"ok"' || { say "no Strata server"; exit 1; }
LABEL=qwen4-35b-strata-pr7790-smoke SLICE=patcheval:1 ./patcheval-qwen4-35b.sh
# clean = saved, no harness error, AND the model produced tokens through the proxy (0-token "FAIL" = proxy/upstream broken)
toks=$(python3 -I - <<'EOF'
import json,glob,os
d=max(glob.glob('/home/sum/Downloads/AI-Runtime/benchkit-src/BenchKit/results/*/results.json'), key=os.path.getmtime)
R=json.load(open(d)); t=R[0]['tasks'][0]
print(sum(c.get('output',0) for c in t.get('call_usage',[])), ' '.join(str(u.get('status')) for u in t.get('upstream_calls',[])[:5]))
EOF
)
say "smoke: output tokens / upstream statuses: $toks"
if grep -qE '^Saved:' benchkit-patcheval-qwen4-35b-strata-pr7790-smoke.log && ! grep -qiE 'harness error|SandboxError|Docker .* failed' benchkit-patcheval-qwen4-35b-strata-pr7790-smoke.log && [[ ${toks%% *} -gt 0 ]]; then
  say "smoke test clean - full run"
  LABEL=qwen4-35b-strata-pr7790 SLICE=patcheval ./patcheval-qwen4-35b.sh
else
  say "smoke test NOT clean - stopping before the full run"; tail -30 benchkit-patcheval-qwen4-35b-strata-pr7790-smoke.log
fi
pkill -TERM -x strata-host; pkill -f "[s]erve/server.py --engine strata"
say "# patcheval done"
