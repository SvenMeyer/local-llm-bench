#!/usr/bin/env bash
# BenchKit PatchEval (pilot-20-local1, stock pi 0.84.2 in the sandbox, hidden-test grading) against whatever server runs on
# 127.0.0.1:8099 (llama.cpp or Strata, started by the caller). Same limits as the Qwen3.8 runs: 1800 s per task, pi output
# cap 16384 (MAX_TOKENS overrides), 1 task at a time.
# Podman (Docker was removed 2026-11-11): BENCHKIT_DOCKER=podman uses the local BenchKit patch (podman build, no Buildx
# builder; the proxy joins podman's default network). Rootless podman's host-gateway (169.254.1.2) reaches the host's LAN
# address, not its loopback, so socat listens on that address and accepts connections from this host only (range=IP/32).
# Usage: LABEL=qwen4-35b-llamacpp-fit SLICE=patcheval ./patcheval-qwen4-35b.sh
set -uo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
ENGINES=${ENGINES:-$HOME/DEV/AI/engines}
cd "$ROOT"
mkdir -p "$ROOT/runs"
PORT=8099
BK=$ENGINES/BenchKit
LABEL=${LABEL:?set LABEL}
SLICE=${SLICE:-patcheval}
PI_TIMEOUT=${PI_TIMEOUT:-1800}
MAX_TOKENS=${MAX_TOKENS:-}
PI_MODEL=${MAX_TOKENS:+{\"maxTokens\":$MAX_TOKENS\}}
# THINKING=off|low|high|xhigh|max (2026-12-06): pi sends it per request as reasoning_effort (pi >= 1.8 with reasoning=true and
# supportsReasoningEffort; checked against an echo server). Strata's Qwen4 dialect takes xhigh/high/low/off, Inkling's also max.
THINKING=${THINKING:-}
if [[ -n $THINKING ]]; then
  PI_MODEL=$(python3 -I -c 'import json,sys; m={"reasoning":True,"compat":{"supportsReasoningEffort":True},
"thinkingLevelMap":{"off":"off","minimal":None,"low":"low","medium":None,"high":"high","xhigh":"xhigh","max":"max"}}
m["maxTokens"]=int(sys.argv[1]) if sys.argv[1] else 16384; print(json.dumps(m))' "$MAX_TOKENS")
fi
OUT=runs/benchkit-patcheval-$LABEL.log
say() { echo "[$(date +%H:%M:%S)] $*"; }
export BENCHKIT_PATCHEVAL_DATASET=$ENGINES/datasets/patcheval-dataset/pilot-20-local1
export BENCHKIT_DOCKER=podman
# the proxy reaches the host as host-gateway = 169.254.1.2 (pasta); give it as a literal: Strata refuses Host: host.docker.internal (403)
export BENCHKIT_UPSTREAM_HOST=${BENCHKIT_UPSTREAM_HOST:-169.254.1.2}
IP=$(ip -4 route get 1.1.1.1 | awk '{for(i=1;i<NF;i++) if($i=="src") print $(i+1)}')
[[ -n $IP ]] || { say "no host address"; exit 1; }
curl -s -m5 localhost:$PORT/health | grep -q '"ok"' || { say "no server on 127.0.0.1:$PORT"; exit 1; }
socat TCP-LISTEN:$PORT,bind=$IP,range=$IP/32,reuseaddr,fork TCP:127.0.0.1:$PORT </dev/null >/dev/null 2>&1 & SOCAT=$!
trap 'kill $SOCAT 2>/dev/null' EXIT
sleep 1
id=$(curl -s -m5 http://$IP:$PORT/v1/models | python3 -c 'import json,sys; print(json.load(sys.stdin)["data"][0]["id"])') || { say "bridge check failed"; exit 1; }
say "PatchEval start: $LABEL, model $id, $SLICE, timeout ${PI_TIMEOUT}s, maxTokens ${MAX_TOKENS:-16384}, thinking ${THINKING:-server default}, bridge $IP:$PORT"
(cd $BK && BENCHKIT_PI_TIMEOUT=$PI_TIMEOUT BENCHKIT_PI_MODEL="$PI_MODEL" BENCHKIT_PI_THINKING="$THINKING" \
    BENCHKIT_PI_SETTINGS="${BENCHKIT_PI_SETTINGS:-}" BENCHKIT_PI_TOOLS="${BENCHKIT_PI_TOOLS:-}" BENCHKIT_PI_APPEND_PROMPT="${BENCHKIT_PI_APPEND_PROMPT:-}" \
    BENCHKIT_PROVIDER=openai BENCHKIT_HOST=http://localhost:$PORT/v1 \
    BENCHKIT_HARDWARE="RTX 4070 Laptop 8GB ($LABEL, podman, timeout ${PI_TIMEOUT}s, maxTokens ${MAX_TOKENS:-16384}, thinking ${THINKING:-default})" \
    uv run benchkit --headless --models "$id" --benchmarks $SLICE --harness pi) > $OUT 2>&1 < /dev/null & bp=$!
"$ROOT/bench/llama-gpu-power-log.sh" $OUT.power $bp & wait $bp
say "benchkit exit $?"
grep -E '^\[.*(PASS|FAIL|TIMEOUT|ERR)|^Saved:' $OUT | tail -25
awk '{c=$8; gsub(/cpu=|C/,"",c); w+=$3; t+=c; if(c+0>m)m=c+0; n++} END{if(n) printf "    mean GPU W %.1f  mean CPU %.0fC max %dC\n", w/n, t/n, m}' $OUT.power
