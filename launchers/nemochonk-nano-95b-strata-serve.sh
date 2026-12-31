#!/usr/bin/env bash
# NemoChonk-Nano-95B-A7B (Mistral 5 Nano, Unsloth UD-Q4_K_XL native 56/56 MXFP4, ~99.2 Kindex T1)
# on Strata-v0247-ncx-best (v0.2.47 with merged #11455 split-MXFP4 GGUF, #10604 sparse MXFP4 AVX-VNNI,
# #12312 VRAM DSA indexer keys under --kv-resident, + open PR #11636 single-pass serve prefill).
# Tuned for Dell XPS 15 9530 (RTX 4070 Laptop 8 GB + i7-13700H 6P+8E + 125 GB RAM, 2026-12-31 v0.2.47 verified):
#   - 128K q8_0 streamed KV (--kv-resident 16384 -> 0 hot-slot evictions to 128K + 256 MiB VRAM indexer keys)
#   - Explicit --dmtp5 (DMTP-5 1-layer lossless MTP head, 64/512 hot experts, 422 MiB delta) + NCX_CPU_INT8=1 (#10604)
#   - NCX_SCRATCH_MAX=16 + NCX_TMAX=128 + NCX_PP_CHUNK=8192 (#11636):
#     431 hot VRAM slots (257 MiB min free VRAM), 34.60 t/s POWERCAP=1 (code_lru 38.2, sustained_512 32.7 t/s,
#     26.7 W GPU, SEN6 53->56 C, 0 s brake), 503.6 t/s 5K PP (632.4 t/s plain w/ 547 slots & -43% PCIe).
#   - Legacy Track-A fallback: EXE=$ENGINES/Strata-track-a/build/strata-nemochonk (uses legacy CLI flags).
#
# Starts the OpenAI-compatible HTTP+SSE server (+ WebUI & /api-monitor) on :8099 and leaves it running.
# Usage:
#   ./launchers/nemochonk-nano-95b-strata-serve.sh              # stock power
#   POWERCAP=1 ./launchers/nemochonk-nano-95b-strata-serve.sh   # zero-brake sustained coding (g1050/PL1=19/t14)
#   ./launchers/nemochonk-nano-95b-strata-serve.sh stop
#
# Optional env overrides:
#   PORT=8099  HOST=127.0.0.1  CTX=131072  KV=q8_0  KV_RES=16384 (-1=auto, 0=elastic)  SPEC=1  MTP=1  THREADS=10 (auto 14 when POWERCAP=1)
#   POWERCAP=0|1  GPU_CLK=1050  CPU_PL1=19  CPU_PL2=28
#   NCX_CPU_INT8=1  NCX_SCRATCH_MAX=16  NCX_TMAX=128  NCX_PP_CHUNK=8192  NCX_MTP_HOT_EXPERTS=<N>
#   DMTP5=<path.strata>  EXE=<ncx binary>  MODEL=<shard-1.gguf>  MODEL_NAME=<name>  OPEN=0|1  LOG=<log>
set -uo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
ENGINES=${ENGINES:-$HOME/DEV/AI/engines}
cd "$ROOT"
mkdir -p "$ROOT/runs"

PORT=${PORT:-8099}
HOST=${HOST:-127.0.0.1}
OPEN=${OPEN:-0}
SRV=${SRV:-$HOME/.local/share/strata/components/control/0.1.99}
TPY=${TPY:-$SRV/python/bin/python3.12}
TOK_DIR=${TOK_DIR:-$HOME/DEV/AI/models/nemochonk-strata/strata-tokenizer}
EXE=${EXE:-$ENGINES/Strata-v0247-ncx-best/build-ncx/ncx}
[[ -x "$EXE" ]] || EXE=$ENGINES/strata-nemochonk-official-0.1.99/strata-nemochonk
MODEL=${MODEL:-$(ls "$HOME"/.cache/huggingface/hub/models--unsloth--NemoChonk-Nano-95B-A7B-Preview-GGUF/snapshots/*/UD-Q4_K_XL/*-00001-of-00002.gguf 2>/dev/null | head -n 1)}
DMTP5=${DMTP5:-${MTP_DIR:-$HOME/DEV/AI/models/nemochonk-strata/NemoChonk-Nano-95B-A7B-DMTP5.strata}}
MTP=${MTP:-1}
SPEC=${SPEC:-1}
MODEL_NAME=${MODEL_NAME:-nemochonk-nano-95b-udq4kxl}

CTX=${CTX:-131072}
KV=${KV:-q8_0}
KV_RES=${KV_RES:-16384}

POWERCAP=${POWERCAP:-0}
POWERCAP_BIN=${POWERCAP_BIN:-/usr/local/sbin/xps15-powercap}
GPU_CLK=${GPU_CLK:-1050}
CPU_PL1=${CPU_PL1:-19}
CPU_PL2=${CPU_PL2:-28}
if [[ "$POWERCAP" == "1" ]]; then
  THREADS=${THREADS:-14}
else
  THREADS=${THREADS:-10}
fi
EXTRA=${EXTRA:-}
LOG=${LOG:-runs/strata-serve-nemochonk-95b-$(date +%Y%m%d-%H%M).log}

stop() {
  pkill -TERM -f "[s]erve/server.py --engine strata --config " 2>/dev/null || true
  pkill -TERM -f "[b]uild-ncx/ncx.*serve|[s]trata-nemochonk.*serve" 2>/dev/null || true
  for _ in $(seq 1 20); do
    pgrep -f "[s]erve/server.py --engine strata|[b]uild-ncx/ncx.*serve|[s]trata-nemochonk.*serve" >/dev/null || break
    sleep 1
  done
  pkill -KILL -f "[s]erve/server.py --engine strata|[b]uild-ncx/ncx.*serve|[s]trata-nemochonk.*serve" 2>/dev/null || true
  if [[ -f /tmp/strata-powercap-active && -x "$POWERCAP_BIN" ]]; then
    sudo -n "$POWERCAP_BIN" reset >/dev/null 2>&1 || true
    rm -f /tmp/strata-powercap-active
  fi
}

[[ "${1:-}" == stop ]] && { stop; echo stopped; exit 0; }
[[ -x "$EXE" ]] || { echo "ERROR: ncx binary not found at $EXE" >&2; exit 1; }
[[ -f "$MODEL" ]] || { echo "ERROR: NemoChonk UD-Q4_K_XL shard 1 not found" >&2; exit 1; }
[[ -x "$TPY" && -f "$SRV/serve/server.py" ]] || { echo "ERROR: Strata Control 0.1.99 not found at $SRV" >&2; exit 1; }

stop

if [[ "$POWERCAP" == "1" ]]; then
  if [[ -x "$POWERCAP_BIN" ]]; then
    sudo -n "$POWERCAP_BIN" reset >/dev/null 2>&1 || true
    sudo -n "$POWERCAP_BIN" apply --profile performance --vram-clk 7001 --gpu-clk "$GPU_CLK" \
      --cpu-pl1 "$CPU_PL1" --cpu-pl2 "$CPU_PL2" --cpu-tw 16 --epp performance >/dev/null \
      && touch /tmp/strata-powercap-active \
      || echo "WARNING: POWERCAP=1 failed to apply $POWERCAP_BIN; continuing at stock power" >&2
  else
    echo "WARNING: POWERCAP=1 requested but $POWERCAP_BIN not installed" >&2
  fi
fi

engine_args=(
  serve
  --model "$MODEL"
  --ctx "$CTX"
  --kv "$KV"
  --spec "$SPEC"
  --cpu-experts "$THREADS"
)
if [[ "$KV_RES" != "-1" ]]; then
  engine_args+=(--kv-resident "$KV_RES")
fi
if [[ "$MTP" != "0" && "$SPEC" != "0" && -f "$DMTP5" ]]; then
  engine_args+=(--dmtp5 "$DMTP5")
fi
[[ -n "$EXTRA" ]] && read -r -a _extra <<< "$EXTRA" && engine_args+=("${_extra[@]}")

EXE_DIR=$(dirname "$EXE")
LIB_DIR=""
[[ -f "$EXE_DIR/libcublas.so.13" ]] && LIB_DIR="$EXE_DIR"

CFG="/tmp/strata-nemochonk-${PORT}.json"
MODEL_NAME="$MODEL_NAME" PORT="$PORT" LIB_DIR="$LIB_DIR" \
NCX_CPU_INT8="${NCX_CPU_INT8:-1}" \
NCX_GPU_SAMPLE="${NCX_GPU_SAMPLE:-1}" \
NCX_SPEC_SAMPLED="${NCX_SPEC_SAMPLED:-1}" \
NCX_SCRATCH_MAX="${NCX_SCRATCH_MAX:-16}" \
NCX_TMAX="${NCX_TMAX:-128}" \
NCX_PP_CHUNK="${NCX_PP_CHUNK:-8192}" \
"$TPY" - "$CFG" "$EXE" "$TOK_DIR" "$PWD/$LOG" "$SRV" "${engine_args[@]}" <<'EOF'
import json, os, sys
cfg, exe, tok, log, srv, *args = sys.argv[1:]
env = {k: os.environ[k] for k in (
    "NCX_CPU_INT8", "NCX_GPU_SAMPLE", "NCX_SPEC_SAMPLED", "NCX_SCRATCH_MAX",
    "NCX_TMAX", "NCX_PP_CHUNK", "NCX_MTP_HOT_EXPERTS",
) if os.environ.get(k)}
lib_dirs = [os.environ["LIB_DIR"]] if os.environ.get("LIB_DIR") else []
json.dump({
    "arch": "nemochonk", "exe": exe, "args": args, "args_written": args, "cwd": srv,
    "tokenizer": tok, "model_name": os.environ["MODEL_NAME"],
    "log": log + ".engine", "lib_dirs": lib_dirs, "port": int(os.environ["PORT"]),
    "env": env, "gpu": 0, "gpus_asked": True, "engine_ready_s": 300,
}, open(cfg, "w"), indent=1)
EOF

srv_args=(serve/server.py --engine strata --config "$CFG" --host "$HOST" --port "$PORT" --api-monitor --no-api-key)
[[ "$OPEN" == "1" ]] && srv_args+=(--open)
( cd "$SRV" && exec "$TPY" "${srv_args[@]}" ) > "$LOG" 2>&1 < /dev/null &
SPID=$!

for _ in $(seq 1 240); do
  curl -s -m2 "http://127.0.0.1:${PORT}/health" 2>/dev/null | grep -q '"ok"' && break
  kill -0 "$SPID" 2>/dev/null || { echo "server died:"; tail -30 "$LOG"; exit 1; }
  sleep 1
done
curl -s -m2 "http://127.0.0.1:${PORT}/health" 2>/dev/null | grep -q '"ok"' || { echo "health timeout"; tail -30 "$LOG"; exit 1; }

out=$(curl -s -m 180 "http://127.0.0.1:${PORT}/v1/chat/completions" -H 'Content-Type: application/json' \
  -d "{\"model\":\"${MODEL_NAME}\",\"messages\":[{\"role\":\"user\",\"content\":\"What is 17*23? Reply with just the number.\"}],\"reasoning_effort\":\"none\",\"temperature\":0,\"max_tokens\":64}" \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); print((d["choices"][0]["message"].get("content") or "")[:40], d.get("usage",{}).get("completion_tokens"), round(d.get("timings",{}).get("predicted_per_second",0),1))' 2>&1)

echo "WebUI: http://${HOST}:${PORT}/  | API: http://${HOST}:${PORT}/v1  | Monitor: http://${HOST}:${PORT}/api-monitor (model ${MODEL_NAME}, ctx ${CTX}, kv ${KV}, kv_res ${KV_RES}, thr ${THREADS}, pcap ${POWERCAP}, spec ${SPEC}, mtp ${MTP}, PID ${SPID}, log ${LOG}), VRAM $(nvidia-smi --query-gpu=memory.used,memory.free --format=csv,noheader), smoke: $out"
[[ "$out" == *391* ]]
