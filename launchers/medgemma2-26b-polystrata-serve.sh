#!/usr/bin/env bash
# MedGemma-2 26B-A4B (Unsloth UD-Q4_K_XL) on PolyStrata (strata-poly + elastic GPU strata-vision).
# Tuned for Dell XPS 15 9530 (RTX 4070 Laptop 8 GB sm_89 + i7-13700H AVX-VNNI + 125 GB RAM, gpu_unlock active).
# Auto-enables the verified 25-feature sm89-8g-linux-partial CUDA tier + Gemma4 GPU doorbell + Flash-Decode Q8 (dim=512/256)
# + native Q5_1 GeGLU grouped MoE + AVX-VNNI Q5_1/Q8_0 CPU kernels (zero manual engine env vars needed).
# Verified 2027-01-02 (per-turn-cooled 2-pass reversed ABBA, 64k int8 KV, MTP window 5 + --leviathan, 0 VRAM guard events):
#   - Stock balanced (~34.0 W steady):  Short 63.5-63.6 t/s G / 60.6-61.1 t/s S | 11k 63.3 G / 64.9 S
#                                       28k 55.5-60.3 G / 56.4-60.4 S | 56k 57.3 t/s G (1.73x) / 67.4 t/s S (1.79x), 8/8 needle
#   - POWERCAP=1 (performance, ~39.4 W): Short 75.5-76.0 G / 60.5-66.0 S | 11k 71.1 G / 65.0 S
#                                       28k 63.3-65.5 G / 66.0 S | 56k 59.9-60.6 t/s G / 69.6 t/s S (0 s brakes @ 56k, 8/8 needle)
#   - Elastic GPU Vision (mmproj-F16):  11/11 lab OCR recall, 0 MiB idle VRAM (releases immediately after encode)
#   - Default logit_bias {"1": -10}:    12/12 non-empty multi-turn follow-ups (53/53 PolyStrata Python server tests pass)
#
# Usage: ./launchers/medgemma2-26b-polystrata-serve.sh [stop]
# Optional env overrides:
#   PORT=8097  HOST=127.0.0.1  CTX=65536  VRAM_RESERVE=256  MTP_WINDOW=5  NOMTP=0
#   VISION=1|0  VISION_TOKENS=560  THREADS=""  PIN_WORKERS=""  POWERCAP=0|1  OPEN=0|1  EXTRA="..."
set -uo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
ENGINES=${ENGINES:-$HOME/DEV/AI/engines}
cd "$ROOT"
mkdir -p "$ROOT/runs"

POLY_REPO=${POLY_REPO:-$ENGINES/PolyStrata}
EXE=${EXE:-$POLY_REPO/build-poly-native/strata-poly}
VISION_EXE=${VISION_EXE:-$POLY_REPO/build-vision-native/bin/strata-vision}
SRV=${SRV:-$POLY_REPO/terminal}
TPY=${TPY:-$HOME/.local/share/strata/components/control/0.1.100/python/bin/python3.12}
[[ -x "$TPY" ]] || TPY=$(command -v python3)

GGUF=${GGUF:-$(ls "$HOME"/.cache/huggingface/hub/models--unsloth--medgemma-2-26B-A4B-it-GGUF/snapshots/*/medgemma-2-26B-A4B-it-UD-Q4_K_XL.gguf 2>/dev/null | head -1)}
MMPROJ=${MMPROJ:-$(ls "$HOME"/.cache/huggingface/hub/models--unsloth--medgemma-2-26B-A4B-it-GGUF/snapshots/*/mmproj-F16.gguf 2>/dev/null | head -1)}
DRAFT=${DRAFT:-$(ls "$HOME"/.cache/huggingface/hub/models--unsloth--gemma-4-26B-A4B-it-GGUF/snapshots/*/MTP/mtp-gemma-4-26B-A4B-it-Q8_0.gguf 2>/dev/null | head -1)}

PACK_DIR=${PACK_DIR:-$HOME/.cache/huggingface/packs/medgemma2-26b-a4b-polystrata}
TOK_DIR="$PACK_DIR/tokenizer"
EPROF=${EPROF:-$PACK_DIR/expert-profile.bin}
CFG="$PACK_DIR/medgemma2-26b-polystrata.json"
PIDF="$ROOT/runs/medgemma2-26b-a4b-polystrata.pid"

PORT=${PORT:-8097}
HOST=${HOST:-127.0.0.1}
CTX=${CTX:-65536}
VRAM_RESERVE=${VRAM_RESERVE:-256}
MTP_WINDOW=${MTP_WINDOW:-5}
NOMTP=${NOMTP:-0}
VISION=${VISION:-1}
VISION_TOKENS=${VISION_TOKENS:-560}
THREADS=${THREADS:-}
PIN_WORKERS=${PIN_WORKERS:-}
MODEL_NAME=${MODEL_NAME:-medgemma-2-26b-a4b}
OPEN=${OPEN:-0}
POWERCAP=${POWERCAP:-0}
POWERCAP_BIN=${POWERCAP_BIN:-/usr/local/sbin/xps15-powercap}
LOG=${LOG:-$ROOT/runs/polystrata-serve-medgemma2-26b-$(date +%Y%m%d-%H%M).log}

stop() {
  if [[ -f "$PIDF" ]]; then
    local pid; pid=$(cat "$PIDF" 2>/dev/null || true)
    if [[ -n "$pid" ]] && kill -0 "$pid" 2>/dev/null; then
      kill -TERM "$pid" 2>/dev/null || true
      for _ in $(seq 1 20); do kill -0 "$pid" 2>/dev/null || break; sleep 1; done
      kill -0 "$pid" 2>/dev/null && kill -KILL "$pid" 2>/dev/null || true
    fi
    rm -f "$PIDF"
  fi
  pkill -TERM -f "serve/server.py --engine strata --config $CFG" 2>/dev/null || true
  pkill -TERM -f "$EXE .*medgemma-2-26B-A4B" 2>/dev/null || true
  for _ in $(seq 1 15); do pgrep -f "$EXE .*medgemma-2-26B-A4B" >/dev/null || break; sleep 1; done
  pkill -KILL -f "$EXE .*medgemma-2-26B-A4B" 2>/dev/null || true
  if [[ -f /tmp/medgemma2-powercap-active && -x "$POWERCAP_BIN" ]]; then
    sudo -n "$POWERCAP_BIN" reset >/dev/null 2>&1 || true
    rm -f /tmp/medgemma2-powercap-active
  fi
}

[[ "${1:-}" == "stop" ]] && { stop; echo "stopped medgemma2-26b-a4b (PolyStrata)"; exit 0; }

[[ -x "$EXE" ]] || { echo "ERROR: strata-poly binary not found at $EXE" >&2; exit 1; }
[[ -f "$GGUF" ]] || { echo "ERROR: MedGemma-2 GGUF not found ($GGUF)" >&2; exit 1; }

# Auto-extract tokenizer + Jinja chat template on first run
mkdir -p "$PACK_DIR"
if [[ ! -f "$TOK_DIR/vocab.json" ]]; then
  echo "Extracting MedGemma-2 tokenizer to $TOK_DIR ..."
  "$TPY" "$SRV/tools/strata_tokenizer.py" --gguf "$GGUF" --out "$PACK_DIR"
fi

stop

if [[ "$POWERCAP" == "1" ]]; then
  if [[ -x "$POWERCAP_BIN" ]]; then
    sudo -n "$POWERCAP_BIN" reset >/dev/null 2>&1 || true
    # Verified 2027-01-02: stock clocks + --profile performance --epp performance lifts sustained GPU TDP
    # 34.5 W -> 39.4 W with 0 s brakes at 56k (+10-13% TG: 59.9-60.6 G / 69.6 S). Avoid clamping CPU PL1=18 W
    # or VRAM=7001 MHz on MedGemma-2 (regresses 56k TG by -7% to -10%).
    sudo -n "$POWERCAP_BIN" apply --profile performance --epp performance >/dev/null \
      && touch /tmp/medgemma2-powercap-active \
      || echo "WARNING: POWERCAP=1 failed; continuing at stock power" >&2
  else
    echo "WARNING: POWERCAP=1 requested but $POWERCAP_BIN not installed" >&2
  fi
fi

args=(
  --model "$GGUF"
  --kv int8
  --max-context "$CTX"
  --vram-reserve-mib "$VRAM_RESERVE"
  --vram-pool
  --expert-profile "$EPROF"
)
if [[ "$NOMTP" != "1" && -f "$DRAFT" ]]; then
  args+=(--draft-model "$DRAFT" --mtp-window "$MTP_WINDOW" --leviathan)
fi
[[ -n "$THREADS" ]] && args+=(--threads "$THREADS")
[[ -n "$PIN_WORKERS" ]] && args+=(--pin-workers "$PIN_WORKERS")
[[ -n "${EXTRA:-}" ]] && read -r -a _extra <<< "$EXTRA" && args+=("${_extra[@]}")

MODEL_NAME="$MODEL_NAME" PORT="$PORT" VISION="$VISION" VISION_EXE="$VISION_EXE" MMPROJ="$MMPROJ" GGUF="$GGUF" \
  VISION_TOKENS="$VISION_TOKENS" ENGINE_ENV="${ENGINE_ENV:-}" \
  "$TPY" - "$CFG" "$EXE" "$TOK_DIR" "$LOG" "$SRV" "${args[@]}" <<'EOF'
import json, os, sys
cfg_path, exe, tok, log, srv, *args = sys.argv[1:]
env = {"CUDA_MODULE_LOADING": "LAZY"}
for kv in os.environ.get("ENGINE_ENV", "").split():
    if "=" in kv:
        k, v = kv.split("=", 1)
        env[k] = v
cfg = {
    "exe": exe,
    "args": args,
    "args_written": args,
    "cwd": srv,
    "tokenizer": tok,
    "model_name": os.environ.get("MODEL_NAME", "medgemma-2-26b-a4b"),
    "arch": "gemma4",
    "log": log + ".engine",
    "lib_dirs": [os.path.dirname(exe), "/opt/cuda/lib64"],
    "port": int(os.environ.get("PORT", "8097")),
    "env": env,
    "gpu": 0,
    "gpus_asked": True,
    "sampling": {"logit_bias": {"1": -10}},
}
if os.environ.get("VISION", "1") == "1" and os.path.isfile(os.environ.get("VISION_EXE", "")) and os.path.isfile(os.environ.get("MMPROJ", "")):
    cfg["vram_elastic"] = True
    cfg["vision"] = {
        "exe": os.environ["VISION_EXE"],
        "mmproj": os.environ["MMPROJ"],
        "model": os.environ["GGUF"],
        "gpu": True,
        "elastic": True,
        "elastic_release_after_encode": True,
        "max_tokens": int(os.environ.get("VISION_TOKENS", "560")),
    }
with open(cfg_path, "w", encoding="utf-8") as f:
    json.dump(cfg, f, indent=1)
EOF

srv_args=(serve/server.py --engine strata --config "$CFG" --host "$HOST" --port "$PORT" --api-monitor --no-api-key)
[[ "$OPEN" == "1" ]] && srv_args+=(--open)
( cd "$SRV" && exec "$TPY" "${srv_args[@]}" ) > "$LOG" 2>&1 < /dev/null &
SPID=$!
echo "$SPID" > "$PIDF"

ready=0
for _ in $(seq 1 120); do
  if curl -s -m3 "http://127.0.0.1:${PORT}/health" 2>/dev/null | grep -qi '"ok"'; then
    ready=1
    break
  fi
  if ! kill -0 "$SPID" 2>/dev/null; then
    echo "server died:" >&2
    tail -25 "$LOG" >&2
    rm -f "$PIDF"
    exit 1
  fi
  sleep 1
done
[[ "$ready" == "1" ]] || { echo "server timed out waiting for /health; see $LOG" >&2; stop; exit 1; }

out=$(curl -s -m 120 "http://127.0.0.1:${PORT}/v1/chat/completions" -H 'Content-Type: application/json' \
  -d '{"model":"medgemma-2-26b-a4b","messages":[{"role":"user","content":"What is 17*23? Reply with just the number."}],"max_tokens":64,"temperature":0,"chat_template_kwargs":{"enable_thinking":false}}' \
  | "$TPY" -c 'import json,sys; d=json.load(sys.stdin); print((d["choices"][0]["message"].get("content") or "").strip()[:40], d.get("usage",{}).get("completion_tokens"), round((d.get("timings") or {}).get("predicted_per_second",0),1))' 2>&1)
echo "WebUI: http://${HOST}:${PORT}/  | API: http://${HOST}:${PORT}/v1  | Monitor: http://${HOST}:${PORT}/api-monitor (model ${MODEL_NAME}, ctx ${CTX}, vision=${VISION}, PID ${SPID}, log ${LOG}), VRAM $(nvidia-smi --query-gpu=memory.used --format=csv,noheader), smoke: ${out}"
[[ "$out" == *391* ]]
