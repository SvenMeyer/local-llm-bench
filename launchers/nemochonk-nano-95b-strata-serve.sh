#!/usr/bin/env bash
# NemoChonk-Nano-95B-A7B (Mistral 5 Nano, UD-Q4_K_XL native MXFP4) on strata-nemochonk (PR #10138, commit 04693a0, native sm_89).
# Tuned for Dell XPS 15 9530 (RTX 4070 Laptop 8 GB dedicated inference + i7-13700H 6P+8E + 125 GB RAM, 2026-12-20):
#   STRATA_PCIE_COLD_PREFILL=1 (+ automatic 44.62 GiB STRATA_NC_PIN_COLD) + --ctx 131072 --kv q8_0 --elastic 1 --kv-init 4096
#   + --vram-reserve-gb 0.35 --chunk 1024 --cpu-threads 14 --cuda-graph 1 --lookup 3 --lookup-max-t 5
#   + GPU Gumbel-Max sampling (--temp 1.0 --top-p 1.0 --min-p 0.005 --top-k 0) + learned coding eprof:
#     532-616 VRAM expert slots (~311 MiB min free VRAM under Podman), 30.3-31.6 t/s cooled decode (56.8-58.1 t/s verbatim code edit
#     via lossless --lookup 3), 355-404 t/s PP through 121.6k (4/4 exact needle recall), 8/8 agent suite (0 bad calls),
#     and 9/10+ cooled PatchEval (5/6 discriminator tasks incl. narwhals-3864).
# Starts the OpenAI-compatible HTTP+SSE server on :8099 and leaves it running.
# Usage: ./nemochonk-nano-95b-strata-serve.sh [stop]
# Optional env overrides:
#   PORT=8099  HOST=127.0.0.1  CTX=131072  KV_INIT=4096  VRAM_RESERVE=0.35  CHUNK=1024  THREADS=14
#   LOOKUP=3  LOOKUP_MAX_T=5  CUDA_GRAPH=1  MODEL_NAME=nemochonk-nano-95b-udq4kxl
#   EXE=<binary>  MODEL=<shard-1.gguf>  EPROF=<profile.bin>  EXTRA="<extra flags>"  LOG=<log>
set -uo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
ENGINES=${ENGINES:-$HOME/DEV/AI/engines}
cd "$ROOT"
mkdir -p "$ROOT/runs"

PORT=${PORT:-8099}
HOST=${HOST:-127.0.0.1}
EXE=${EXE:-$ENGINES/Strata-nemochonk/build-nemochonk/strata-nemochonk}
if [[ ! -x "$EXE" ]]; then
  EXE=$ENGINES/Strata-0.2.35/build-nemochonk/strata-nemochonk
fi
MODEL=${MODEL:-$(ls "$HOME"/.cache/huggingface/hub/models--unsloth--NemoChonk-Nano-95B-A7B-Preview-GGUF/snapshots/*/UD-Q4_K_XL/*-00001-of-00002.gguf 2>/dev/null | head -n 1)}
EPROF_SRC=${EPROF:-$ROOT/profiles/nemochonk-nano-95b-eprof.bin}
MODEL_NAME=${MODEL_NAME:-nemochonk-nano-95b-udq4kxl}

CTX=${CTX:-131072}
KV_INIT=${KV_INIT:-4096}
VRAM_RESERVE=${VRAM_RESERVE:-0.35}
CHUNK=${CHUNK:-1024}
THREADS=${THREADS:-14}
LOOKUP=${LOOKUP:-3}
LOOKUP_MAX_T=${LOOKUP_MAX_T:-5}
CUDA_GRAPH=${CUDA_GRAPH:-1}
EXTRA=${EXTRA:-}
LOG=${LOG:-runs/strata-serve-nemochonk-95b-$(date +%Y%m%d-%H%M).log}

stop() {
  pkill -TERM -f "strata-nemochonk.*--port $PORT" 2>/dev/null || true
  for _ in $(seq 1 20); do pgrep -f "strata-nemochonk.*--port $PORT" >/dev/null || break; sleep 1; done
  pkill -KILL -f "strata-nemochonk.*--port $PORT" 2>/dev/null || true
  rm -f /tmp/nemochonk-serve-runtime.eprof
}
[[ "${1:-}" == stop ]] && { stop; echo stopped; exit 0; }
[[ -x "$EXE" ]] || { echo "ERROR: strata-nemochonk binary not found at $EXE"; exit 1; }
[[ -f "$MODEL" ]] || { echo "ERROR: NemoChonk UD-Q4_K_XL shard 1 not found"; exit 1; }
stop

eprof_arg="off"
if [[ -f "$EPROF_SRC" ]]; then
  cp "$EPROF_SRC" /tmp/nemochonk-serve-runtime.eprof
  eprof_arg="/tmp/nemochonk-serve-runtime.eprof"
fi

args=(
  --model "$MODEL"
  --port "$PORT"
  --host "$HOST"
  --served-model-name "$MODEL_NAME"
  --ctx "$CTX"
  --kv q8_0
  --elastic 1
  --kv-init "$KV_INIT"
  --vram-reserve-gb "$VRAM_RESERVE"
  --chunk "$CHUNK"
  --cpu-threads "$THREADS"
  --cuda-graph "$CUDA_GRAPH"
  --lookup "$LOOKUP"
  --lookup-max-t "$LOOKUP_MAX_T"
  --temp 1.0
  --top-p 1.0
  --min-p 0.005
  --top-k 0
  --expert-profile "$eprof_arg"
)
[[ -n "$EXTRA" ]] && read -r -a _extra <<< "$EXTRA" && args+=("${_extra[@]}")

STRATA_PCIE_COLD_PREFILL=${STRATA_PCIE_COLD_PREFILL:-1} \
  "$EXE" "${args[@]}" > "$LOG" 2>&1 < /dev/null &
SPID=$!

for _ in $(seq 1 90); do
  curl -s -m2 "http://${HOST}:${PORT}/health" 2>/dev/null | grep -q '"ok"' && break
  kill -0 "$SPID" 2>/dev/null || { echo "server died:"; tail -25 "$LOG"; exit 1; }
  sleep 1
done
curl -s -m2 "http://${HOST}:${PORT}/health" 2>/dev/null | grep -q '"ok"' || { echo "health timeout"; tail -25 "$LOG"; exit 1; }

out=$(curl -s -m 180 "http://${HOST}:${PORT}/v1/chat/completions" -H 'Content-Type: application/json' \
  -d "{\"model\":\"${MODEL_NAME}\",\"messages\":[{\"role\":\"user\",\"content\":\"What is 17*23? Reply with just the number.\"}],\"reasoning_effort\":\"none\",\"temperature\":0,\"max_tokens\":64}" \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); print((d["choices"][0]["message"].get("content") or "")[:40], d.get("usage",{}).get("completion_tokens"), round(d.get("timings",{}).get("predicted_per_second",0),1))' 2>&1)
echo "listening on http://${HOST}:${PORT}/v1 (model ${MODEL_NAME}, ctx ${CTX}, thr ${THREADS}, chunk ${CHUNK}, reserve ${VRAM_RESERVE} GiB, PID ${SPID}, log ${LOG}), VRAM $(nvidia-smi --query-gpu=memory.used,memory.free --format=csv,noheader), smoke: $out"
[[ "$out" == *391* ]]
