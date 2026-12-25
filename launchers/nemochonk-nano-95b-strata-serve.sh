#!/usr/bin/env bash
# NemoChonk-Nano-95B-A7B (Mistral 5 Nano, UD-Q4_K_XL native MXFP4) on strata-nemochonk (Track A Round 2 on PR #10138 5f988b2, sm_89 + AVX-VNNI).
# Tuned for Dell XPS 15 9530 (RTX 4070 Laptop 8 GB dedicated inference + i7-13700H 6P+8E + 125 GB RAM, 2026-12-20):
#   Track A Round 2 build (fused AVX-VNNI + pure-FP32 85.6%-sparse CPU MXFP4 w2_col, GPU VRAM 85.6%-sparse MXFP4 w2_col,
#   GPU Q8_0 ReLU2-sparse w2, OPT_BUDGET non-uniform eprof + remainder slots, ~240 MiB scratch VRAM recovery -> 529 trunk slots
#   with DMTP5.strata loaded, GGUF+DMTP5 VRAM partition & stale-bucket crash fix, PCIe Gen1 ASPM probe retry, draft timings telemetry)
#   + DMTP5.strata 1-layer lossless MTP head (MTP_VRAM=0, SHORT_VOCAB=65536, --mtp-depth 3 --mtp-adaptive 1) + --lookup 3
#   + STRATA_NC_CPU_SIGNAL=1 + --ctx 131072 --kv q8_0 --elastic 1 --kv-init 4096 --vram-reserve-gb 0.35 --chunk 1024 --cpu-threads 10:
#     529/14848 VRAM expert slots (~225 MiB min free VRAM), 44.88 t/s CODE_NEW (+51.3% vs vanilla), 34.45 t/s PROSE (+25.0%),
#     70.13 t/s verbatim CODE_EDIT (+135.8%, exact SHA), 38.84 t/s PatchEval-sampled, 23.36 t/s 4.5k sustained thinking,
#     8/8 PASS llama-agent-eval (0 bad calls, 3.09x faster wall time, 42.2% draft acc), 4/4 PASS PatchEval on pi v1.10.0
#     (145/145 clean tool calls, 0 errors, peak 50.3 t/s; cumulative 10/11 on t0..t10), KL 0.0012 vs pure-FP32 (0/291 high-conf flips).
# Starts the OpenAI-compatible HTTP+SSE server on :8099 and leaves it running.
# Usage: ./nemochonk-nano-95b-strata-serve.sh [stop]
# Optional env overrides:
#   PORT=8099  HOST=127.0.0.1  CTX=131072  KV_INIT=4096  VRAM_RESERVE=0.35  CHUNK=1024  THREADS=10 (auto 14 when POWERCAP=1)
#   POWERCAP=0|1  (1 = apply validated zero-brake Dell XPS 15 constant power limit via /usr/local/sbin/xps15-powercap:
#                  --profile performance --vram-clk 7001 --gpu-clk 1050 --cpu-pl1 19 --cpu-pl2 28 --cpu-tw 16 --epp performance;
#                  automatically reset on `stop`)
#   MTP=1  MTP_DIR=<DMTP5.strata>  MTP_DEPTH=3  MTP_ADAPTIVE=1  STRATA_NC_MTP_SHORT_VOCAB=65536  STRATA_NC_MTP_VRAM_MIB=0
#   MMPROJ=<mmproj-q8_0.gguf>  MMPROJ_RAM=1  (optional Pixtral Vision projector; kept in RAM as BF16 to protect 8 GB VRAM slots)
#   LOOKUP=3  LOOKUP_MAX_T=5  CUDA_GRAPH=1  STRATA_NC_CPU_SIGNAL=1  STRATA_NC_GPU_MXFP4_SPARSE_W2=1  MODEL_NAME=nemochonk-nano-95b-udq4kxl
#   EXE=<binary>  MODEL=<shard-1.gguf>  EPROF=<profile.bin>  EXTRA="<extra flags>"  LOG=<log>
set -uo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
ENGINES=${ENGINES:-$HOME/DEV/AI/engines}
cd "$ROOT"
mkdir -p "$ROOT/runs"

PORT=${PORT:-8099}
HOST=${HOST:-127.0.0.1}
WEBUI=${WEBUI:-1}
OPEN=${OPEN:-0}
SRV=${SRV:-/home/sum/.local/share/strata/components/control/0.1.94}
TPY=${TPY:-$SRV/python/bin/python3.12}
TOK_DIR=${TOK_DIR:-$HOME/DEV/AI/models/nemochonk-strata/strata-tokenizer}
TEKKEN_JSON=${TEKKEN_JSON:-$HOME/DEV/AI/models/nemochonk-strata/tekken.json}
EXE=${EXE:-$ENGINES/Strata-track-a/build/strata-nemochonk}
if [[ ! -x "$EXE" ]]; then
  EXE=$ENGINES/Strata-nemochonk/build-nemochonk/strata-nemochonk
fi
MODEL=${MODEL:-$(ls "$HOME"/.cache/huggingface/hub/models--unsloth--NemoChonk-Nano-95B-A7B-Preview-GGUF/snapshots/*/UD-Q4_K_XL/*-00001-of-00002.gguf 2>/dev/null | head -n 1)}
MTP_DIR=${MTP_DIR:-$HOME/DEV/AI/models/nemochonk-strata/NemoChonk-Nano-95B-A7B-DMTP5.strata}
MTP=${MTP:-1}
MTP_DEPTH=${MTP_DEPTH:-3}
MTP_ADAPTIVE=${MTP_ADAPTIVE:-1}
MMPROJ=${MMPROJ:-}
MMPROJ_RAM=${MMPROJ_RAM:-1}
EPROF_SRC=${EPROF:-$ROOT/profiles/nemochonk-nano-95b-eprof.bin}
MODEL_NAME=${MODEL_NAME:-nemochonk-nano-95b-udq4kxl}

POWERCAP=${POWERCAP:-0}
POWERCAP_BIN=${POWERCAP_BIN:-/usr/local/sbin/xps15-powercap}
CTX=${CTX:-131072}
KV_INIT=${KV_INIT:-4096}
VRAM_RESERVE=${VRAM_RESERVE:-0.35}
CHUNK=${CHUNK:-1024}
if [[ "$POWERCAP" == "1" ]]; then
  THREADS=${THREADS:-14}
else
  THREADS=${THREADS:-10}
fi
LOOKUP=${LOOKUP:-3}
LOOKUP_MAX_T=${LOOKUP_MAX_T:-5}
CUDA_GRAPH=${CUDA_GRAPH:-1}
EXTRA=${EXTRA:-}
LOG=${LOG:-runs/strata-serve-nemochonk-95b-$(date +%Y%m%d-%H%M).log}

stop() {
  pkill -TERM -f "serve/server.py --engine strata --config " 2>/dev/null || true
  pkill -TERM -f "strata-nemochonk.*(--port $PORT|--serve)" 2>/dev/null || true
  for _ in $(seq 1 20); do pgrep -f "serve/server.py --engine strata|strata-nemochonk.*(--port $PORT|--serve)" >/dev/null || break; sleep 1; done
  pkill -KILL -f "serve/server.py --engine strata|strata-nemochonk.*(--port $PORT|--serve)" 2>/dev/null || true
  rm -f /tmp/nemochonk-serve-runtime.eprof
  if [[ -f /tmp/strata-powercap-active && -x "$POWERCAP_BIN" ]]; then
    sudo -n "$POWERCAP_BIN" reset >/dev/null 2>&1 || true
    rm -f /tmp/strata-powercap-active
  fi
}
[[ "${1:-}" == stop ]] && { stop; echo stopped; exit 0; }
[[ -x "$EXE" ]] || { echo "ERROR: strata-nemochonk binary not found at $EXE"; exit 1; }
[[ -f "$MODEL" ]] || { echo "ERROR: NemoChonk UD-Q4_K_XL shard 1 not found"; exit 1; }
stop
if [[ "$POWERCAP" == "1" ]]; then
  if [[ -x "$POWERCAP_BIN" ]]; then
    sudo -n "$POWERCAP_BIN" reset >/dev/null 2>&1 || true
    sudo -n "$POWERCAP_BIN" apply --profile performance --vram-clk 7001 --gpu-clk 1050 --cpu-pl1 19 --cpu-pl2 28 --cpu-tw 16 --epp performance >/dev/null \
      && touch /tmp/strata-powercap-active \
      || echo "WARNING: POWERCAP=1 failed to apply $POWERCAP_BIN; continuing at stock power" >&2
  else
    echo "WARNING: POWERCAP=1 requested but $POWERCAP_BIN not installed" >&2
  fi
fi

eprof_arg="off"
if [[ -f "$EPROF_SRC" ]]; then
  cp "$EPROF_SRC" /tmp/nemochonk-serve-runtime.eprof
  eprof_arg="/tmp/nemochonk-serve-runtime.eprof"
fi

engine_args=(
  --model "$MODEL"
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
  --expert-profile "$eprof_arg"
)
if [[ "$MTP" != "0" && -f "$MTP_DIR" ]]; then
  engine_args+=(--mtp 1 --mtp-dir "$MTP_DIR" --mtp-depth "$MTP_DEPTH" --mtp-adaptive "$MTP_ADAPTIVE")
fi
if [[ -n "$MMPROJ" && -f "$MMPROJ" ]]; then
  engine_args+=(--mmproj "$MMPROJ" --mmproj-ram "$MMPROJ_RAM")
fi
[[ -n "$EXTRA" ]] && read -r -a _extra <<< "$EXTRA" && engine_args+=("${_extra[@]}")

if [[ "$WEBUI" != "0" && -x "$TPY" && -f "$SRV/serve/server.py" ]]; then
  if [[ ! -f "$TOK_DIR/vocab.json" && -f "$TEKKEN_JSON" ]]; then
    "$TPY" - "$SRV" "$TEKKEN_JSON" "$TOK_DIR" <<'EOF'
import pathlib, sys
srv, tekken, out = sys.argv[1:]
sys.path.insert(0, srv)
sys.path.insert(0, srv + "/tools")
import nemochonk_tokenizer as nt
pathlib.Path(out).mkdir(parents=True, exist_ok=True)
nt.convert_tekken(pathlib.Path(tekken), pathlib.Path(out))
EOF
  fi
  CFG="/tmp/strata-nemochonk-${PORT}.json"
  MODEL_NAME="$MODEL_NAME" PORT="$PORT" \
  STRATA_NC_CPU_SIGNAL="${STRATA_NC_CPU_SIGNAL:-1}" \
  STRATA_NC_GPU_MXFP4_SPARSE_W2="${STRATA_NC_GPU_MXFP4_SPARSE_W2:-1}" \
  STRATA_NC_MTP_VRAM_MIB="${STRATA_NC_MTP_VRAM_MIB:-0}" \
  STRATA_NC_DMTP5_ADAPTER="${STRATA_NC_DMTP5_ADAPTER:-1}" \
  STRATA_NC_MTP_SHORT_VOCAB="${STRATA_NC_MTP_SHORT_VOCAB:-65536}" \
  STRATA_PCIE_COLD_PREFILL="${STRATA_PCIE_COLD_PREFILL:-1}" \
  "$TPY" - "$CFG" "$EXE" "$TOK_DIR" "$PWD/$LOG" "$SRV" "${engine_args[@]}" <<'EOF'
import json, os, sys
cfg, exe, tok, log, srv, *args = sys.argv[1:]
env = {k: os.environ[k] for k in (
    "STRATA_NC_CPU_SIGNAL", "STRATA_NC_GPU_MXFP4_SPARSE_W2", "STRATA_NC_MTP_VRAM_MIB",
    "STRATA_NC_DMTP5_ADAPTER", "STRATA_NC_MTP_SHORT_VOCAB", "STRATA_PCIE_COLD_PREFILL",
) if k in os.environ}
json.dump({
    "arch": "nemochonk", "exe": exe, "args": args, "args_written": args, "cwd": srv,
    "tokenizer": tok, "model_name": os.environ.get("MODEL_NAME", "nemochonk-nano-95b-udq4kxl"),
    "log": log + ".engine", "lib_dirs": [], "port": int(os.environ.get("PORT", "8099")),
    "env": env, "gpu": 0, "gpus_asked": True, "engine_ready_s": 180,
}, open(cfg, "w"), indent=1)
EOF
  srv_args=(serve/server.py --engine strata --config "$CFG" --host "$HOST" --port "$PORT" --api-monitor --no-api-key)
  [[ "$OPEN" == "1" ]] && srv_args+=(--open)
  ( cd "$SRV" && exec "$TPY" "${srv_args[@]}" ) > "$LOG" 2>&1 < /dev/null &
  SPID=$!
else
  args=(
    "${engine_args[@]}"
    --port "$PORT"
    --host "$HOST"
    --served-model-name "$MODEL_NAME"
    --temp 1.0
    --top-p 1.0
    --min-p 0.005
    --top-k 0
  )
  STRATA_NC_CPU_SIGNAL=${STRATA_NC_CPU_SIGNAL:-1} \
  STRATA_NC_GPU_MXFP4_SPARSE_W2=${STRATA_NC_GPU_MXFP4_SPARSE_W2:-1} \
  STRATA_NC_MTP_VRAM_MIB=${STRATA_NC_MTP_VRAM_MIB:-0} \
  STRATA_NC_DMTP5_ADAPTER=${STRATA_NC_DMTP5_ADAPTER:-1} \
  STRATA_NC_MTP_SHORT_VOCAB=${STRATA_NC_MTP_SHORT_VOCAB:-65536} \
  STRATA_PCIE_COLD_PREFILL=${STRATA_PCIE_COLD_PREFILL:-1} \
    "$EXE" "${args[@]}" > "$LOG" 2>&1 < /dev/null &
  SPID=$!
fi

for _ in $(seq 1 120); do
  curl -s -m2 "http://127.0.0.1:${PORT}/health" 2>/dev/null | grep -q '"ok"' && break
  kill -0 "$SPID" 2>/dev/null || { echo "server died:"; tail -25 "$LOG"; exit 1; }
  sleep 1
done
curl -s -m2 "http://127.0.0.1:${PORT}/health" 2>/dev/null | grep -q '"ok"' || { echo "health timeout"; tail -25 "$LOG"; exit 1; }

out=$(curl -s -m 180 "http://127.0.0.1:${PORT}/v1/chat/completions" -H 'Content-Type: application/json' \
  -d "{\"model\":\"${MODEL_NAME}\",\"messages\":[{\"role\":\"user\",\"content\":\"What is 17*23? Reply with just the number.\"}],\"reasoning_effort\":\"none\",\"temperature\":0,\"max_tokens\":64}" \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); print((d["choices"][0]["message"].get("content") or "")[:40], d.get("usage",{}).get("completion_tokens"), round(d.get("timings",{}).get("predicted_per_second",0),1))' 2>&1)
if [[ "$WEBUI" != "0" ]]; then
  echo "WebUI: http://${HOST}:${PORT}/  | API: http://${HOST}:${PORT}/v1  | Monitor: http://${HOST}:${PORT}/api-monitor (model ${MODEL_NAME}, ctx ${CTX}, thr ${THREADS}, chunk ${CHUNK}, reserve ${VRAM_RESERVE} GiB, mtp ${MTP}, PID ${SPID}, log ${LOG}), VRAM $(nvidia-smi --query-gpu=memory.used,memory.free --format=csv,noheader), smoke: $out"
else
  echo "listening on http://${HOST}:${PORT}/v1 (model ${MODEL_NAME}, ctx ${CTX}, thr ${THREADS}, chunk ${CHUNK}, reserve ${VRAM_RESERVE} GiB, mtp ${MTP}, PID ${SPID}, log ${LOG}), VRAM $(nvidia-smi --query-gpu=memory.used,memory.free --format=csv,noheader), smoke: $out"
fi
[[ "$out" == *391* ]]
