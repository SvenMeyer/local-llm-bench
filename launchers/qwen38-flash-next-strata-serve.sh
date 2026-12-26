#!/usr/bin/env bash
# Qwen3.8-Flash-Next (125B) on Strata (official v0.2.42 / engine 0.1.94 + Control 0.1.94).
# Tuned for the 8 GB RTX 4070 Laptop + 125 GB RAM (2026-12-25 v0.2.42 verified):
#   ISTA-DASLab GSQ-RCO IQ3_XXS + learned expert profile (+ --expert-profile-save) + DFlash2 (--spec 6 --draft-conf 0.5)
#   + 256k int8 KV (--kv-resident 16384 --vram-reserve-mib 128 --pool-affinity p-cores --pool-workers 5) + winning 0-ULP env flags:
#     1,026 VRAM expert slots (1.70 GiB VRAM, 211 MiB min free, layer-major prefill auto-ON at 128 MiB on engine 0.1.94),
#     36.4 t/s code / 42.1 t/s 5.3K agent (598 tok/s PP) / 37.3 t/s @ 38K (609 tok/s PP), 0 s brake, SEN6 max 63.0 C.
#     (Do NOT bump --vram-reserve-mib to 208 on engine 0.1.94: loses -49 slots and regresses code -10.7%, 5.3K PP -11.2%, 38K TG -14.2%.)
# Starts the OpenAI-compatible server on :8099 and leaves it running.   Usage: ./qwen38-flash-next-strata-serve.sh [stop]
# Optional env overrides:
#   PORT=8099   CTX=262144   KV_RES=16384   SPEC=6   DRAFT_CONF=0.5   WORKERS=5   EXTRA="<engine flags>"
#   POWERCAP=0|1  GPU_CLK=1200  VRAM_CLK=5501  CPU_PL1=24  CPU_PL2=28  (validated sustained thermal cap via xps15-powercap; auto-reset on stop)
#   EXE=<engine bin>   SRV=<server dir>   TPY=<python>   PACK=<pack dir>   MODEL_DIR=<gguf dir>
#   MODEL_NAME=<served id>   ENGINE_ENV="K=V ..."   LOG=<server log>
set -uo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
ENGINES=${ENGINES:-$HOME/DEV/AI/engines}
cd "$ROOT"
mkdir -p "$ROOT/runs"

PORT=${PORT:-8099}
HOST=${HOST:-127.0.0.1}
OPEN=${OPEN:-0}
EXE=${EXE:-/home/sum/.local/share/strata/components/engine/0.1.94-linux-x86_64-cuda-cuda13/strata}
LIB_DIR=/home/sum/.local/share/strata/components/engine/0.1.94-linux-x86_64-cuda-cuda13
if [[ ! -x "$EXE" ]]; then
  EXE=$ENGINES/Strata/build-fn-native/strata
  LIB_DIR=""
fi
SRV=${SRV:-/home/sum/.local/share/strata/components/control/0.1.96}
TPY=${TPY:-$SRV/python/bin/python3.12}

HF=/home/sum/.cache/huggingface
PACK=${PACK:-$HF/packs/iq3_xxs}
MODEL_DIR=${MODEL_DIR:-$HF/models/ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-IQ3_XXS-GGUF}
S1=${S1:-$MODEL_DIR/Qwen3.8-Flash-Next-GSQ-RCO-IQ3_XXS-00001-of-00002.gguf}
S2=${S2:-$MODEL_DIR/Qwen3.8-Flash-Next-GSQ-RCO-IQ3_XXS-00002-of-00002.gguf}
PROF_DEFAULT="$PACK/expert-profile-learned-snap.bin"
[[ -f "$PROF_DEFAULT" ]] || PROF_DEFAULT=/home/sum/.local/share/strata/components/control/0.1.67/data/expert-profile.bin
PROF=${PROF:-$PROF_DEFAULT}
PROF_SAVE=${PROF_SAVE:-$PACK/expert-profile-learned.bin}
DF2=${DF2:-$HF/dflash2}
MODEL_NAME=${MODEL_NAME:-qwen3.8-flash-next-iq3_xxs}

CTX=${CTX:-262144}
KV_RES=${KV_RES:-16384}
PREFILL=${PREFILL:-auto}
SPEC=${SPEC:-6}
DRAFT_CONF=${DRAFT_CONF:-0.5}
WORKERS=${WORKERS:-5}
EXTRA=${EXTRA---draft dflash2 --draft-model $DF2/qwen3.8-flash-next-dflash2.q4_0-selq4.pack --draft-fallback none --mtp-draft-vocab $DF2/draft_vocab.bin --spec $SPEC --draft-conf $DRAFT_CONF --kv-resident $KV_RES}

CFG=$PACK/strata-qwen38-iq3xxs.json
POWERCAP=${POWERCAP:-0}
POWERCAP_BIN=${POWERCAP_BIN:-/usr/local/sbin/xps15-powercap}
GPU_CLK=${GPU_CLK:-1200}
VRAM_CLK=${VRAM_CLK:-5501}
CPU_PL1=${CPU_PL1:-24}
CPU_PL2=${CPU_PL2:-28}
LOG=${LOG:-runs/strata-serve-qwen38-iq3xxs-$(date +%Y%m%d-%H%M).log}

stop() { pkill -TERM -f "serve/server.py --engine strata --config "; pkill -TERM -x strata-host
         for i in $(seq 1 30); do pgrep -x strata-host >/dev/null || break; sleep 1; done; pkill -KILL -x strata-host;
         if [[ -f /tmp/strata-powercap-active && -x "$POWERCAP_BIN" ]]; then sudo -n "$POWERCAP_BIN" reset >/dev/null 2>&1 || true; rm -f /tmp/strata-powercap-active; fi; }
[[ "${1:-}" == stop ]] && { stop; echo stopped; exit 0; }
stop

if [[ "$POWERCAP" == "1" ]]; then
  if [[ -x "$POWERCAP_BIN" ]]; then
    sudo -n "$POWERCAP_BIN" reset >/dev/null 2>&1 || true
    sudo -n "$POWERCAP_BIN" apply --profile performance --vram-clk "$VRAM_CLK" --gpu-clk "$GPU_CLK" \
      --cpu-pl1 "$CPU_PL1" --cpu-pl2 "$CPU_PL2" --cpu-tw 16 --epp performance >/dev/null \
      && touch /tmp/strata-powercap-active \
      || echo "WARNING: POWERCAP=1 failed to apply $POWERCAP_BIN; continuing at stock power" >&2
  else
    echo "WARNING: POWERCAP=1 requested but $POWERCAP_BIN not installed" >&2
  fi
fi

args=(--pack "$PACK" --native "$S1" --ple-gguf "$S2" --ple-io ram
      --expert-profile "$PROF" --expert-profile-save "$PROF_SAVE" --expert-cache auto --prefill "$PREFILL"
      --max-context "$CTX" --kv int8)
for kv in "--vram-reserve-mib 128" "--pool-affinity p-cores" "--pool-workers $WORKERS"; do
  [[ " ${EXTRA:-} " == *" ${kv%% *} "* ]] || args+=($kv)
done
[[ -n "${EXTRA:-}" ]] && read -r -a _extra <<< "$EXTRA" && args+=("${_extra[@]}")

ENGINE_ENV="${ENGINE_ENV:-}" MODEL_NAME="$MODEL_NAME" PORT="$PORT" LIB_DIR="$LIB_DIR" python3 -I - "$CFG" "$EXE" "$PACK/tokenizer" "$PWD/$LOG" "$SRV" "${args[@]}" <<'EOF'
import json, os, sys
cfg, exe, tok, log, srv, *args = sys.argv[1:]
lib_dirs = [os.environ["LIB_DIR"]] if os.environ.get("LIB_DIR") else []
env = {
    "STRATA_ROUTE_TAIL_SKIP": "0",
    "STRATA_ROUTE_PRIOR": "1.5",
    "STRATA_NATIVE_DENSE_ARENA": "1",
    "STRATA_CUDA_STACK_BYTES": "256",
    "STRATA_HC_SOA128": "1",
    "STRATA_GDN_PIPE_T8": "1",
    "STRATA_KV_STREAM_FAST": "1",
    **dict(kv.split("=", 1) for kv in os.environ.get("ENGINE_ENV", "").split()),
}
json.dump({
    "exe": exe, "args": args, "args_written": args, "cwd": srv, "tokenizer": tok,
    "model_name": os.environ.get("MODEL_NAME", "qwen3.8-flash-next-iq3_xxs"),
    "log": log + ".engine", "lib_dirs": lib_dirs, "port": int(os.environ.get("PORT", "8099")),
    "env": env, "gpu": 0, "gpus_asked": True,
}, open(cfg, "w"), indent=1)
EOF

srv_args=(serve/server.py --engine strata --config "$CFG" --host "$HOST" --port "$PORT" --api-monitor --no-api-key)
[[ "$OPEN" == "1" ]] && srv_args+=(--open)
( cd "$SRV" && exec "$TPY" "${srv_args[@]}" ) > "$LOG" 2>&1 < /dev/null &
SPID=$!
for i in $(seq 1 180); do
  curl -s -m3 http://127.0.0.1:$PORT/health 2>/dev/null | grep -q '"ok"' && break
  kill -0 $SPID 2>/dev/null || { echo "server died:"; tail -20 "$LOG"; exit 1; }
  sleep 2
done
out=$(curl -s -m 600 http://127.0.0.1:$PORT/v1/chat/completions -H 'Content-Type: application/json' \
  -d '{"model":"x","messages":[{"role":"user","content":"What is 17*23? Reply with just the number."}],"max_tokens":512}' \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); print((d["choices"][0]["message"].get("content") or "")[:40], d.get("usage",{}).get("completion_tokens"))' 2>&1)
echo "WebUI: http://${HOST}:${PORT}/  | API: http://${HOST}:${PORT}/v1  | Monitor: http://${HOST}:${PORT}/api-monitor (model ${MODEL_NAME}, ctx ${CTX}, PID ${SPID}, log ${LOG}), VRAM $(nvidia-smi --query-gpu=memory.used --format=csv,noheader), smoke: $out"
[[ "$out" == *391* ]]
