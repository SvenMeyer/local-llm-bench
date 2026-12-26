#!/usr/bin/env bash
# NemoChonk-Nano-95B-A7B-Preview (ISTA-DASLab GSQ-RCO IQ3_XXS / IQ3_S) on optimized ncx (v0.2.42 + PRs #10604/#11440/#11442/#11446 + 2-row M=1 + async W1_R4).
# Upstream v0.2.42 (1e4384073) embeds Strata's 28x512 routing prior natively (no external NCX_PRIOR_FILE needed).
# Tuned for Dell XPS 15 9530 (RTX 4070 Laptop 8 GB dedicated inference + i7-13700H 6P+8E + 125 GB RAM, 2026-12-25 v0.2.42 verified):
#   - QUANT=iq3xxs (default, peak speed & lowest RAM): 37.01 GB GGUF, 1,574 VRAM expert slots (3.33 GiB, 42% expected hit mass),
#     30.49 GiB pinned RAM, 9.0s load, 40.75 t/s stock ABBA (+20.0% vs official v0.2.42 OOB 33.97 t/s, +2.2% vs 0.1.94 spec 39.88 t/s),
#     35.30–35.69 t/s POWERCAP=1, 485.8/593.9 t/s 1K/4K PP, 8/8 PASS agent8 (36.58 t/s wt TG, 17.21 min, 0.0% brake), 2/2 PASS pi v1.11.0.
#   - QUANT=iq3s (highest coding quality / tightest token budget, 99.9% recovery, DeepSWE 69.91, TB 2.1 87.64): 39.97 GB GGUF,
#     1,427 VRAM expert slots (3.30 GiB), 33.16 GiB pinned RAM, 39.29 t/s stock ABBA (-4.9% ms/cyc vs official v0.2.42 spec, +4.1% sust512),
#     34.94 t/s POWERCAP=1, 473.0/576.0 t/s 1K/4K PP, 8/8 PASS agent8 (33.99 t/s wt TG, 16.58 min, 30.7k tok), 2/2 PASS pi v1.11.0.
#
# Starts the OpenAI-compatible HTTP+SSE server (+ WebUI & /api-monitor) on :8099 and leaves it running.
# Usage:
#   ./launchers/nemochonk-nano-95b-gsq-rco-serve.sh              # stock power, IQ3_XXS (default)
#   POWERCAP=1 ./launchers/nemochonk-nano-95b-gsq-rco-serve.sh   # zero-brake sustained coding (g975/PL1=19/t14)
#   QUANT=iq3s POWERCAP=1 ./launchers/nemochonk-nano-95b-gsq-rco-serve.sh
#   ./launchers/nemochonk-nano-95b-gsq-rco-serve.sh stop
#
# Optional env overrides:
#   QUANT=iq3xxs|iq3s  PORT=8099  HOST=127.0.0.1  CTX=131072  KV=q8_0  SPEC=1  THREADS=10 (auto 14 when POWERCAP=1)
#   POWERCAP=0|1  GPU_CLK=975  CPU_PL1=19  CPU_PL2=28
#   NCX_SCRATCH_MAX=16  NCX_SPEC_SAMPLED=1  NCX_TMAX=64  NCX_PP_CHUNK=8192  NCX_IQ_FAST_CPU=1  NCX_IQ_W1_R4=1  NCX_IQ_W2_COL=0  NCX_IQ_BUILDERS=1
#   PRIOR=<path.f32>  DMTP5=<path.strata>  EXE=<ncx binary>  MODEL=<gguf>  MODEL_NAME=<name>  OPEN=0|1  LOG=<log>
set -uo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
ENGINES=${ENGINES:-$HOME/DEV/AI/engines}
cd "$ROOT"
mkdir -p "$ROOT/runs"

QUANT=${QUANT:-iq3xxs}
PORT=${PORT:-8099}
HOST=${HOST:-127.0.0.1}
OPEN=${OPEN:-0}
SRV=${SRV:-/home/sum/.local/share/strata/components/control/0.1.94}
TPY=${TPY:-$SRV/python/bin/python3.12}
TOK_DIR=${TOK_DIR:-$HOME/DEV/AI/models/nemochonk-strata/strata-tokenizer}
EXE=${EXE:-$ENGINES/Strata-v0242-ncx-best/build-ncx/ncx}
DMTP5=${DMTP5:-$HOME/DEV/AI/models/nemochonk-strata/NemoChonk-Nano-95B-A7B-DMTP5.strata}
PRIOR=${PRIOR:-}

case "${QUANT,,}" in
  iq3xxs|iq3_xxs)
    DEFAULT_MODEL="$HOME/DEV/AI/models/nemochonk-gsq-rco/NemoChonk-Nano-95B-A7B-Preview-GSQ-RCO-IQ3_XXS.gguf"
    DEFAULT_NAME="nemochonk-nano-95b-gsq-iq3xxs"
    ;;
  iq3s|iq3_s)
    DEFAULT_MODEL="$HOME/DEV/AI/models/nemochonk-gsq-rco/NemoChonk-Nano-95B-A7B-Preview-GSQ-RCO-IQ3_S.gguf"
    DEFAULT_NAME="nemochonk-nano-95b-gsq-iq3s"
    ;;
  *)
    echo "ERROR: unsupported QUANT='$QUANT' (use iq3xxs or iq3s)" >&2
    exit 1
    ;;
esac

MODEL=${MODEL:-$DEFAULT_MODEL}
MODEL_NAME=${MODEL_NAME:-$DEFAULT_NAME}
CTX=${CTX:-131072}
KV=${KV:-q8_0}
SPEC=${SPEC:-1}

POWERCAP=${POWERCAP:-0}
POWERCAP_BIN=${POWERCAP_BIN:-/usr/local/sbin/xps15-powercap}
GPU_CLK=${GPU_CLK:-975}
CPU_PL1=${CPU_PL1:-19}
CPU_PL2=${CPU_PL2:-28}
if [[ "$POWERCAP" == "1" ]]; then
  THREADS=${THREADS:-14}
else
  THREADS=${THREADS:-10}
fi
LOG=${LOG:-runs/strata-serve-nemochonk-gsq-${QUANT,,}-$(date +%Y%m%d-%H%M).log}

stop() {
  pkill -TERM -f "[s]erve/server.py --engine strata --config " 2>/dev/null || true
  pkill -TERM -f "[b]uild-ncx/ncx.*serve" 2>/dev/null || true
  for _ in $(seq 1 20); do
    pgrep -f "[s]erve/server.py --engine strata|[b]uild-ncx/ncx.*serve" >/dev/null || break
    sleep 1
  done
  pkill -KILL -f "[s]erve/server.py --engine strata|[b]uild-ncx/ncx.*serve" 2>/dev/null || true
  if [[ -f /tmp/strata-powercap-active && -x "$POWERCAP_BIN" ]]; then
    sudo -n "$POWERCAP_BIN" reset >/dev/null 2>&1 || true
    rm -f /tmp/strata-powercap-active
  fi
}

[[ "${1:-}" == stop ]] && { stop; echo stopped; exit 0; }
[[ -x "$EXE" ]] || { echo "ERROR: ncx binary not found at $EXE" >&2; exit 1; }
[[ -f "$MODEL" ]] || { echo "ERROR: GGUF model not found at $MODEL" >&2; exit 1; }
[[ -x "$TPY" && -f "$SRV/serve/server.py" ]] || { echo "ERROR: Strata Control 0.1.94 not found at $SRV" >&2; exit 1; }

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

CFG="/tmp/strata-ncx-gsq-${PORT}.json"
MODEL_NAME="$MODEL_NAME" PORT="$PORT" SPEC="$SPEC" DMTP5="$DMTP5" PRIOR="$PRIOR" \
NCX_CPU_INT8="${NCX_CPU_INT8:-1}" \
NCX_GPU_SAMPLE="${NCX_GPU_SAMPLE:-1}" \
NCX_SPEC_SAMPLED="${NCX_SPEC_SAMPLED:-1}" \
NCX_SCRATCH_MAX="${NCX_SCRATCH_MAX:-16}" \
NCX_TMAX="${NCX_TMAX:-64}" \
NCX_PP_CHUNK="${NCX_PP_CHUNK:-8192}" \
NCX_IQ_FAST_CPU="${NCX_IQ_FAST_CPU:-1}" \
NCX_IQ_W1_R4="${NCX_IQ_W1_R4:-1}" \
NCX_IQ_W2_COL="${NCX_IQ_W2_COL:-0}" \
NCX_IQ_BUILDERS="${NCX_IQ_BUILDERS:-1}" \
"$TPY" - "$CFG" "$EXE" "$TOK_DIR" "$PWD/$LOG" "$SRV" "${engine_args[@]}" <<'EOF'
import json, os, sys
cfg, exe, tok, log, srv, *args = sys.argv[1:]
env = {k: os.environ[k] for k in (
    "NCX_CPU_INT8", "NCX_GPU_SAMPLE", "NCX_SPEC_SAMPLED", "NCX_SCRATCH_MAX",
    "NCX_TMAX", "NCX_PP_CHUNK",
    "NCX_IQ_FAST_CPU", "NCX_IQ_W1_R4", "NCX_IQ_W2_COL", "NCX_IQ_BUILDERS",
) if k in os.environ}
prior = os.environ.get("PRIOR", "")
if prior and os.path.isfile(prior):
    env["NCX_PRIOR_FILE"] = prior
obj = {
    "arch": "nemochonk", "exe": exe, "args": args, "args_written": args, "cwd": srv,
    "tokenizer": tok, "model_name": os.environ["MODEL_NAME"],
    "log": log + ".engine", "lib_dirs": [], "port": int(os.environ["PORT"]),
    "env": env, "gpu": 0, "gpus_asked": True, "engine_ready_s": 300,
}
dmtp5 = os.environ.get("DMTP5", "")
if os.environ.get("SPEC", "1") != "0" and dmtp5 and os.path.isfile(dmtp5):
    obj["nemochonk_dmtp5"] = dmtp5
json.dump(obj, open(cfg, "w"), indent=1)
EOF

srv_args=(serve/server.py --engine strata --config "$CFG" --host "$HOST" --port "$PORT" --api-monitor --no-api-key)
[[ "$OPEN" == "1" ]] && srv_args+=(--open)
( cd "$SRV" && exec "$TPY" "${srv_args[@]}" ) > "$LOG" 2>&1 < /dev/null &
SPID=$!

for _ in $(seq 1 180); do
  curl -s -m2 "http://127.0.0.1:${PORT}/health" 2>/dev/null | grep -q '"ok"' && break
  kill -0 "$SPID" 2>/dev/null || { echo "server died:"; tail -30 "$LOG"; exit 1; }
  sleep 1
done
curl -s -m2 "http://127.0.0.1:${PORT}/health" 2>/dev/null | grep -q '"ok"' || { echo "health timeout"; tail -30 "$LOG"; exit 1; }

out=$(curl -s -m 180 "http://127.0.0.1:${PORT}/v1/chat/completions" -H 'Content-Type: application/json' \
  -d "{\"model\":\"${MODEL_NAME}\",\"messages\":[{\"role\":\"user\",\"content\":\"What is 17*23? Reply with just the number.\"}],\"reasoning_effort\":\"none\",\"temperature\":0,\"max_tokens\":64}" \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); print((d["choices"][0]["message"].get("content") or "")[:40], d.get("usage",{}).get("completion_tokens"), round(d.get("timings",{}).get("predicted_per_second",0),1))' 2>&1)

echo "WebUI: http://${HOST}:${PORT}/  | API: http://${HOST}:${PORT}/v1  | Monitor: http://${HOST}:${PORT}/api-monitor (model ${MODEL_NAME}, quant ${QUANT,,}, ctx ${CTX}, kv ${KV}, thr ${THREADS}, pcap ${POWERCAP}, spec ${SPEC}, PID ${SPID}, log ${LOG}), VRAM $(nvidia-smi --query-gpu=memory.used,memory.free --format=csv,noheader), smoke: $out"
[[ "$out" == *391* ]]
