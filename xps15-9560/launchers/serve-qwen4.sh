#!/usr/bin/env bash
# Qwen4-35B-A3B Strata server launcher for xps15-9560 (GTX 1050 4 GB sm_61, i7-7700HQ, 32 GB RAM).
# Usage:
#   ~/DEV/AI/serve-qwen4.sh [start|stop|status]
#   QUANT=ud-iq3s-v35 ~/DEV/AI/serve-qwen4.sh       # default (Unsloth v3.5 UD-IQ3_S, 96.1% rec, DFlash2 on, auto pcie_frac~0.55)
#   QUANT=gsq-iq3xxs  ~/DEV/AI/serve-qwen4.sh       # ISTA-DASLab GSQ-RCO-IQ3_XXS (fastest, 665 slots, pcie_frac=0.62)
#   QUANT=ud-q4kxl    ~/DEV/AI/serve-qwen4.sh       # Unsloth UD-Q4_K_XL (legacy Dec 8, no drafter)
# Optional overrides:
#   PORT=8099  CTX=65536  PREFILL=1024  KV_RESIDENT=8192  DFLASH2=1|0  PLE_IO=direct|mmap|ram  EFFORT=off|low|medium|high
#   HOST=127.0.0.1  VRAM_RESERVE=48  PCIE_FRAC=0.35  POOL_WORKERS=3  SPEC=4  DRAFT_CONF=0.60  EXTRA="..."
set -euo pipefail

ENGDIR="${ENGDIR:-$HOME/DEV/AI/engines/strata-q4-lite-0.1.100-cuda12}"
EXE="${EXE:-$ENGDIR/strata}"
SRV="${SRV:-$HOME/.local/share/strata/control/0.1.100}"
TPY="${TPY:-$SRV/python/bin/python3.12}"
S2="${S2:-$HOME/.cache/huggingface/models/unsloth/Qwen4-35B-A3B-GGUF/Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf}"
DF2="${DF2:-$HOME/.cache/huggingface/dflash2}"
LOGDIR="${LOGDIR:-$HOME/DEV/AI/runs}"
mkdir -p "$LOGDIR"

QUANT="${QUANT:-ud-iq3s-v35}"
PORT="${PORT:-8099}"
HOST="${HOST:-127.0.0.1}"
CTX="${CTX:-65536}"
PREFILL="${PREFILL:-1024}"
KV_RESIDENT="${KV_RESIDENT:-8192}"
VRAM_RESERVE="${VRAM_RESERVE:-48}"
POOL_WORKERS="${POOL_WORKERS:-3}"
EFFORT="${EFFORT:-}"
EXTRA="${EXTRA:-}"

if [[ "$QUANT" == "ud-q4kxl" || "$QUANT" == "unsloth" ]]; then
  OP="${OP:-$HOME/.cache/huggingface/packs/qwen4-35b-udq4kxl-official}"
  MODEL_NAME="${MODEL_NAME:-qwen4-35b-a3b-udq4kxl-strata}"
  PLE_IO="${PLE_IO:-direct}"
  DFLASH2="${DFLASH2:-0}"
  SPEC="${SPEC:-2}"
  DRAFT_CONF="${DRAFT_CONF:-0.35}"
  PCIE_FRAC="${PCIE_FRAC:-}"
elif [[ "$QUANT" == "gsq-iq3xxs" || "$QUANT" == "iq3xxs" ]]; then
  OP="${OP:-$HOME/.cache/huggingface/packs/qwen4-35b-gsq-iq3xxs-official}"
  MODEL_NAME="${MODEL_NAME:-qwen4-35b-a3b-gsq-iq3xxs-strata}"
  PLE_IO="${PLE_IO:-direct}"
  DFLASH2="${DFLASH2:-1}"
  SPEC="${SPEC:-4}"
  DRAFT_CONF="${DRAFT_CONF:-0.60}"
  PCIE_FRAC="${PCIE_FRAC:-0.35}"
else
  OP="${OP:-$HOME/.cache/huggingface/packs/qwen4-35b-ud-iq3s-v35-official}"
  MODEL_NAME="${MODEL_NAME:-qwen4-35b-a3b-ud-iq3s-v35-strata}"
  PLE_IO="${PLE_IO:-direct}"
  DFLASH2="${DFLASH2:-1}"
  SPEC="${SPEC:-4}"
  DRAFT_CONF="${DRAFT_CONF:-0.60}"
  PCIE_FRAC="${PCIE_FRAC:-0.35}"
fi

TELEMETRY="${TELEMETRY:-1}"
PIDFILE="$LOGDIR/strata-qwen4.pid"
TPIDFILE="$LOGDIR/telemetry.pid"
CFG="$OP/strata-xps15-9560.json"
STAMP=$(date +%Y%m%d-%H%M)
LOG="${LOG:-$LOGDIR/strata-qwen4-${QUANT}-${STAMP}.log}"
TLOG="${TLOG:-$LOGDIR/telemetry-${QUANT}-${STAMP}.csv}"

stop_srv() {
  if [[ -f "$PIDFILE" ]]; then
    local pid
    pid=$(cat "$PIDFILE" 2>/dev/null || true)
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
      kill -TERM "$pid" 2>/dev/null || true
    fi
    rm -f "$PIDFILE"
  fi
  pkill -TERM -f "serve/server.py" 2>/dev/null || true
  pkill -TERM -x strata 2>/dev/null || true
  for _ in $(seq 1 20); do
    pgrep -x strata >/dev/null 2>&1 || pgrep -f "serve/server.py" >/dev/null 2>&1 || break
    sleep 1
  done
  pkill -KILL -x strata 2>/dev/null || true
  pkill -KILL -f "serve/server.py" 2>/dev/null || true
  if [[ -f "$TPIDFILE" ]]; then
    local tpid
    tpid=$(cat "$TPIDFILE" 2>/dev/null || true)
    [[ -n "$tpid" ]] && kill -TERM "$tpid" 2>/dev/null || true
    rm -f "$TPIDFILE"
  fi
}

status_srv() {
  if curl -s -m 2 "http://127.0.0.1:${PORT}/health" 2>/dev/null | grep -q "\"ok\""; then
    echo "running on http://${HOST}:${PORT}/v1 (VRAM: $(nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader))"
    return 0
  else
    echo "stopped"
    return 1
  fi
}

case "${1:-start}" in
  stop)   stop_srv; echo "stopped"; exit 0 ;;
  status) status_srv; exit $? ;;
  start)  ;;
  *)      echo "Usage: $0 [start|stop|status]"; exit 1 ;;
esac

stop_srv

args=(
  --pack "$OP/pack"
  --native "$OP/trunk40.gguf"
  --native-dense-gguf "$OP/trunk40.gguf"
  --ple-gguf "$S2"
  --ple-io "$PLE_IO"
  --expert-cache auto
  --prefill "$PREFILL"
  --max-context "$CTX"
  --kv int8
  --expert-profile "$OP/pack/expert-profile-learned-snap.bin"
  --expert-profile-save "$OP/pack/expert-profile-learned.bin"
  --vram-reserve-mib "$VRAM_RESERVE"
  --pool-workers "$POOL_WORKERS"
  --conversation-cache-mib 512
  --spec "$SPEC"
)

[[ -n "$PCIE_FRAC" ]] && args+=(--pcie-frac "$PCIE_FRAC")
[[ -n "$KV_RESIDENT" && "$KV_RESIDENT" != "0" ]] && args+=(--kv-resident "$KV_RESIDENT")

if [[ "$DFLASH2" == "1" ]]; then
  args+=(
    --spec-min-p 0.5
    --draft dflash2
    --draft-model "$DF2/qwen4-35b-a3b-dflash2.q4_0-selq4.pack"
    --draft-fallback none
    --mtp-draft-vocab "$DF2/draft_vocab.bin"
    --draft-conf "$DRAFT_CONF"
    --draft-tap block-input
  )
fi

[[ -n "$EXTRA" ]] && read -r -a _extra <<< "$EXTRA" && args+=("${_extra[@]}")

EFFORT="$EFFORT" MODEL_NAME="$MODEL_NAME" PORT="$PORT" python3 - "$CFG" "$EXE" "$ENGDIR" "$OP/pack/tokenizer" "$LOG" "$SRV" "${args[@]}" <<'PY'
import json, os, sys
cfg, exe, libdir, tok, log, srv, *args = sys.argv[1:]
eff = {"off": "none"}.get(os.environ.get("EFFORT") or "", os.environ.get("EFFORT") or None)
if eff not in (None, "none", "low", "medium", "high"):
    sys.exit(f"EFFORT must be off|low|medium|high, not {eff}")
json.dump({
    "exe": exe,
    "args": args,
    "args_written": args,
    "cwd": srv,
    "tokenizer": tok,
    "model_name": os.environ["MODEL_NAME"],
    "log": log + ".engine",
    "lib_dirs": [libdir],
    "port": int(os.environ["PORT"]),
    "env": {
        "CUDA_MODULE_LOADING": "LAZY",
        "STRATA_ROUTE_TAIL_SKIP": "0",
        "STRATA_NATIVE_DENSE_ARENA": "1",
        "STRATA_CUDA_STACK_BYTES": "256",
        "STRATA_KV_AUTO_RESIDENT": "0",
        "STRATA_HC_Q8": "1",
        "STRATA_CPU_IQ_ALL_EXACT1": "1",
        "STRATA_QFUSE": "1",
        "STRATA_HC_UPMIX": "1",
        "STRATA_ATTN_DAILY": "1",
        "STRATA_SMALL_UNR": "3",
        "STRATA_TSUM": "1",
        "STRATA_GR_NORM_FAST": "1",
        "STRATA_SH_STREAM": "1",
        "STRATA_PLE_COPY_STREAM": "1",
        "STRATA_PLE_BATCH_FUSED": "1",
        "STRATA_IQ4NL_GATHER_VECTOR": "1",
        "STRATA_GDN_AB_KBURST": "1",
        "STRATA_ADAPT_FETCH": "2",
        "STRATA_ADAPT_FETCH_DMA": "1",
        "STRATA_ADAPT_FETCH_MIN": "0",
        "STRATA_ADAPT_FETCH_MARGIN": "0.2",
    },
    "gpu": 0,
    "gpus_asked": True,
    **({"reasoning_effort": eff} if eff else {}),
}, open(cfg, "w"), indent=2)
PY

( cd "$SRV" && exec "$TPY" serve/server.py --engine strata --config "$CFG" --host "$HOST" --port "$PORT" --no-api-key ) > "$LOG" 2>&1 < /dev/null &
SPID=$!
echo "$SPID" > "$PIDFILE"
if [[ "$TELEMETRY" == "1" && -x "$HOME/DEV/AI/telemetry-logger.py" ]]; then
  python3 "$HOME/DEV/AI/telemetry-logger.py" "$TLOG" 1 >/dev/null 2>&1 < /dev/null &
  echo "$!" > "$TPIDFILE"
fi

for _ in $(seq 1 120); do
  if curl -s -m 3 "http://127.0.0.1:${PORT}/health" 2>/dev/null | grep -q "\"ok\""; then
    break
  fi
  if ! kill -0 "$SPID" 2>/dev/null; then
    echo "server failed to start — tail of $LOG:"
    tail -n 25 "$LOG"
    exit 1
  fi
  sleep 2
done

if ! curl -s -m 3 "http://127.0.0.1:${PORT}/health" 2>/dev/null | grep -q "\"ok\""; then
  echo "timed out waiting for server health"
  exit 1
fi

echo "listening on http://${HOST}:${PORT}/v1 (model=${MODEL_NAME}, quant=${QUANT}, ctx=${CTX}, dflash2=${DFLASH2}, ple_io=${PLE_IO}, pid=${SPID}, log=${LOG}, telemetry=${TLOG}), VRAM $(nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader)"
