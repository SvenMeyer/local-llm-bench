#!/usr/bin/env bash
# PatchEval (20 tasks, pi, podman sandbox) on the OFFICIAL Strata Qwen4 engine (strata-q4-lite 0.1.74, release v0.2.26)
# with the tuned flags of qwen4-35b-strata-official-serve.sh: 1-task smoke test (must produce output tokens), then all 20.
# Compare with 2026-12-05 PR #7790 run: 17/20 in 4 h 41 m (arm q4strata, results 2026-12-05_06-52-40).
# Usage (fresh boot, laptop screen only, no Chromium):  ./qwen4-35b-official-patcheval.sh > qwen4-35b-official-patcheval-$(date +%Y%m%d).txt 2>&1
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
say() { echo "[$(date +%H:%M:%S)] $*"; }
L=qwen4-35b-strata-official0174
say "start: $(nvidia-smi --query-gpu=memory.used,temperature.gpu --format=csv,noheader), $(sensors 2>/dev/null | grep -m1 Package)"
./qwen4-35b-strata-official-serve.sh || { say "Strata start failed"; exit 1; }
LABEL=$L-smoke SLICE=patcheval:1 ./patcheval-qwen4-35b.sh
# clean = saved, no harness error, AND the model produced tokens through the proxy (0-token "FAIL" = proxy/upstream broken)
toks=$(python3 -I - <<'EOF'
import json,glob,os
d=max(glob.glob('/home/sum/Downloads/AI-Runtime/benchkit-src/BenchKit/results/*/results.json'), key=os.path.getmtime)
R=json.load(open(d)); t=R[0]['tasks'][0]
print(sum(c.get('output',0) for c in t.get('call_usage',[])), ' '.join(str(u.get('status')) for u in t.get('upstream_calls',[])[:5]))
EOF
)
say "smoke: output tokens / upstream statuses: $toks"
if grep -qE '^Saved:' benchkit-patcheval-$L-smoke.log && ! grep -qiE 'harness error|SandboxError|Docker .* failed' benchkit-patcheval-$L-smoke.log && [[ ${toks%% *} -gt 0 ]]; then
  say "smoke test clean - full run"
  LABEL=$L SLICE=patcheval ./patcheval-qwen4-35b.sh
else
  say "smoke test NOT clean - stopping before the full run"; tail -30 benchkit-patcheval-$L-smoke.log
fi
./qwen4-35b-strata-official-serve.sh stop
say "# patcheval done"
