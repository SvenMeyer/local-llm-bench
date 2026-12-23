#!/usr/bin/env bash
# LFM3-1.7B / LFM3-VL-2B llama.cpp CUDA 12.8 server launcher for xps15-9560 (GTX 1050 4 GB sm_61).
# Usage:
#   ~/DEV/AI/serve-lfm3.sh [start|stop|status]             # default: LFM3-1.7B (agentic text)
#   VISION=1 ~/DEV/AI/serve-lfm3.sh start                  # LFM3-VL-2B + Q8_0 mmproj (vision)
# Optional overrides:
#   PORT=8098  HOST=127.0.0.1  CTX=32768  KV_TYPE=q8_0  BACKEND=cuda|vulkan  VISION=0|1
#   MODEL=...  MMPROJ=...  TEMP=0.1  TOP_K=50  REPEAT_PENALTY=1.1  TELEMETRY=1  EXTRA="..."
set -euo pipefail

VISION="${VISION:-0}"
BACKEND="${BACKEND:-cuda}"
CUDA_DIR="${CUDA_DIR:-$HOME/DEV/AI/engines/llama-b13565-cuda12.8}"
STRATA_CUDA_DIR="${STRATA_CUDA_DIR:-$HOME/DEV/AI/engines/strata-q4-lite-0.1.84-cuda12}"
VK_DIR="${VK_DIR:-$HOME/DEV/AI/engines/llama-b13565-vulkan}"
if [[ "$VISION" == "1" ]]; then
  MODEL="${MODEL:-$HOME/.cache/huggingface/models/LiquidAI/LFM3-VL-2B-GGUF/LFM3-VL-2B-QAD-Q4_0.gguf}"
  MMPROJ="${MMPROJ:-$HOME/.cache/huggingface/models/LiquidAI/LFM3-VL-2B-GGUF/mmproj-LFM3-VL-2B-Q8_0.gguf}"
else
  MODEL="${MODEL:-$HOME/.cache/huggingface/models/LiquidAI/LFM3-1.7B-GGUF/LFM3-1.7B-QAD-Q4_0.gguf}"
  MMPROJ="${MMPROJ:-}"
fi
LOGDIR="${LOGDIR:-$HOME/DEV/AI/runs}"
mkdir -p "$LOGDIR"

PORT="${PORT:-8098}"
HOST="${HOST:-127.0.0.1}"
CTX="${CTX:-32768}"
KV_TYPE="${KV_TYPE:-q8_0}"
TEMP="${TEMP:-0.1}"
TOP_K="${TOP_K:-50}"
REPEAT_PENALTY="${REPEAT_PENALTY:-1.1}"
TELEMETRY="${TELEMETRY:-1}"
EXTRA="${EXTRA:-}"

PIDFILE="$LOGDIR/llama-lfm3.pid"
TPIDFILE="$LOGDIR/telemetry-lfm3.pid"
STAMP=$(date +%Y%m%d-%H%M)
LOG="${LOG:-$LOGDIR/llama-lfm3-${BACKEND}-${STAMP}.log}"
TLOG="${TLOG:-$LOGDIR/telemetry-lfm3-${BACKEND}-${STAMP}.csv}"

stop_srv() {
  if [[ -f "$PIDFILE" ]]; then
    local pid
    pid=$(cat "$PIDFILE" 2>/dev/null || true)
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
      kill -TERM "$pid" 2>/dev/null || true
      for _ in $(seq 1 15); do
        kill -0 "$pid" 2>/dev/null || break
        sleep 1
      done
      kill -KILL "$pid" 2>/dev/null || true
    fi
    rm -f "$PIDFILE"
  fi
  if [[ -f "$TPIDFILE" ]]; then
    local tpid
    tpid=$(cat "$TPIDFILE" 2>/dev/null || true)
    [[ -n "$tpid" ]] && kill -TERM "$tpid" 2>/dev/null || true
    rm -f "$TPIDFILE"
  fi
}

status_srv() {
  if curl -s -m 2 "http://127.0.0.1:${PORT}/health" 2>/dev/null | grep -q "ok"; then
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
  -m "$MODEL"
  -ngl 99
  -fa on
  -ctk "$KV_TYPE"
  -ctv "$KV_TYPE"
  -c "$CTX"
  --jinja
  --temp "$TEMP"
  --top-k "$TOP_K"
  --repeat-penalty "$REPEAT_PENALTY"
  --host "$HOST"
  --port "$PORT"
)
if [[ -n "$MMPROJ" ]]; then
  args+=(--mmproj "$MMPROJ" --top-p 1.0 --min-p 0.0)
fi
[[ -n "$EXTRA" ]] && read -r -a _extra <<< "$EXTRA" && args+=("${_extra[@]}")

if [[ "$BACKEND" == "vulkan" ]]; then
  (
    unset VK_LOADER_DRIVERS_DISABLE
    export VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/nvidia_icd.json
    export LD_LIBRARY_PATH="$VK_DIR${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
    exec "$VK_DIR/llama-server" "${args[@]}"
  ) > "$LOG" 2>&1 < /dev/null &
else
  (
    export LD_LIBRARY_PATH="$CUDA_DIR:$STRATA_CUDA_DIR${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
    exec "$CUDA_DIR/llama-server" "${args[@]}"
  ) > "$LOG" 2>&1 < /dev/null &
fi
SPID=$!
echo "$SPID" > "$PIDFILE"

if [[ "$TELEMETRY" == "1" && -x "$HOME/DEV/AI/telemetry-logger.py" ]]; then
  python3 "$HOME/DEV/AI/telemetry-logger.py" "$TLOG" 1 >/dev/null 2>&1 < /dev/null &
  echo "$!" > "$TPIDFILE"
fi

for _ in $(seq 1 30); do
  if curl -s -m 2 "http://127.0.0.1:${PORT}/health" 2>/dev/null | grep -q "ok"; then
    break
  fi
  if ! kill -0 "$SPID" 2>/dev/null; then
    echo "server failed to start — tail of $LOG:"
    tail -n 25 "$LOG"
    exit 1
  fi
  sleep 1
done

if ! curl -s -m 2 "http://127.0.0.1:${PORT}/health" 2>/dev/null | grep -q "ok"; then
  echo "timed out waiting for server health"
  exit 1
fi

echo "listening on http://${HOST}:${PORT}/v1 (model=$(basename "$MODEL"), backend=${BACKEND}, ctx=${CTX}, kv=${KV_TYPE}, pid=${SPID}, log=${LOG}, telemetry=${TLOG}), VRAM $(nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader)"
