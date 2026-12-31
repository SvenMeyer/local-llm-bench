#!/usr/bin/env bash
# Qwen4-35B-A3B on Strata (official v0.2.47 / q4_lite 0.1.99 + Control 0.1.99 — includes Universal ALL-GPU Dynamic Vision, #10852 ASPM wake, #11104 CpuMoeMissPool fix, and #11117 hybrid P+E L3_PF fix).
# Tuned for the 8 GB RTX 4070 Laptop + 125 GB RAM (2026-12-29 v3.5 UD-IQ3_S verified):
#   QUANT=ud-iq3s (default): Unsloth Dynamic v3.5 UD-IQ3_S (18.4 GB Shard 1 + shared 11.5 GB IQ4_NL PLE Shard 2) + DFlash2 + --kv-resident 16384 --prefill auto
#     + CUDA_MODULE_LOADING=LAZY + --vram-reserve-mib 256 + default hybrid 10w (6P+4E) dynamic pool (#11117),
#     256k int8 KV + 8 winning env flags: 2,828 VRAM expert slots (305 MiB vfree_min, 9.0 s cold boot), 90.9 t/s ABBA mean (131.5 t/s peak agent,
#     84.2 t/s steady 32 W), 1,826 tok/s 5.3k PP, 63k stress 46.2 s (0 overflows, 0 s brake), PatchEval t04 PASS in 25.2m (77.1 t/s @ 96-136k ctx),
#     Unsloth 5-bench recovery 96.1% / 0.0181 KLD.
#   QUANT=gsq-iq3xxs: ISTA-DASLab GSQ-RCO IQ3_XXS (15.5 GB, 3.25 bpw) + DFlash2, 256k int8 KV (3,522 slots, 88.5 t/s ABBA mean).
#   QUANT=ud-q4kxl: Unsloth UD-Q4_K_XL (25.1 GB) + DFlash2, 256k int8 KV (1,745 slots LAZY, 71.2 t/s steady).
# Starts the OpenAI-compatible server on :8099 and leaves it running.   Usage: [QUANT=ud-iq3s|gsq-iq3xxs|ud-q4kxl] ./qwen4-35b-strata-official-serve.sh [stop]
# Optional env overrides:
#   PORT=8099   EFFORT=off|low|high   CTX=<tokens>   PREFILL=<chunk>   SPEC=<window>   EXTRA="<engine flags>"
#   POWERCAP=0|1  (1 = apply validated Dell XPS 15 sustained power limit via /usr/local/sbin/xps15-powercap; auto-reset on `stop`)
#   EXE=<engine bin>      SRV=<server dir>   TPY=<python>   OP=<pack dir>   MODEL_NAME=<served id>
#   MTPRT=<drafter dir>   NOMTP=1   SPEC_COST=1   ENGINE_ENV="K=V ..."   LOG=<server log>
#   LOOP=<Loop .safetensors> [LOOP_PASSES=2|3] [LOOP_CODA=universal|none] [LOOP_CD_OMEGA=F]
set -uo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
ENGINES=${ENGINES:-$HOME/DEV/AI/engines}
cd "$ROOT"
mkdir -p "$ROOT/runs"
QUANT=${QUANT:-ud-iq3s}
PORT=${PORT:-8099}
HOST=${HOST:-127.0.0.1}
OPEN=${OPEN:-0}
EXE=${EXE:-$HOME/.local/share/strata/components/shapes/q4_lite/engine/0.1.99-linux-x86_64-cuda-cuda13/strata}
[[ -x "$EXE" ]] || EXE=$HOME/.local/share/strata/components/shapes/q4_lite/engine/0.1.97-linux-x86_64-cuda-cuda13/strata
[[ -x "$EXE" ]] || EXE=$ENGINES/Strata-v0241-q4/build-q4/strata
SRV=${SRV:-$HOME/.local/share/strata/components/control/0.1.99}
TPY=${TPY:-$SRV/python/bin/python3.12}
M=$HOME/.cache/huggingface/models/unsloth/Qwen4-35B-A3B-GGUF
S2=${S2:-$M/Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf}                # PLE / n-gram table (IQ4_NL, 11 GB in RAM)
DF2=$HOME/.cache/huggingface/dflash2                                     # DFlash2 drafter (RadixArk/Qwen4-35B-A3B-Dflash2, 399 MiB VRAM)
MTPRT=${MTPRT:-$HOME/.cache/huggingface/packs/qwen4-35b-udq4kxl-mtp-rt-dec7-native}

if [[ "$QUANT" == "ud-q4kxl" || "$QUANT" == "unsloth" ]]; then
  OP=${OP:-$HOME/.cache/huggingface/packs/qwen4-35b-udq4kxl-v35-official}
  MODEL_NAME=${MODEL_NAME:-qwen4-35b-a3b-udq4kxl-v35-strata}
  CTX=${CTX:-262144}
  KV_RES_DEFAULT="--kv-resident 16384"
elif [[ "$QUANT" == "gsq-iq3xxs" || "$QUANT" == "gsq" ]]; then
  OP=${OP:-$HOME/.cache/huggingface/packs/qwen4-35b-gsq-iq3xxs-official}
  MODEL_NAME=${MODEL_NAME:-qwen4-35b-a3b-gsq-iq3xxs-strata}
  CTX=${CTX:-262144}
  KV_RES_DEFAULT="--kv-resident 16384"
else
  OP=${OP:-$HOME/.cache/huggingface/packs/qwen4-35b-ud-iq3s-v35-official}
  MODEL_NAME=${MODEL_NAME:-qwen4-35b-a3b-ud-iq3s-v35-strata}
  CTX=${CTX:-262144}
  KV_RES_DEFAULT="--kv-resident 16384"
fi

PREFILL=${PREFILL:-auto}
SPEC=${SPEC:-6}
EXTRA=${EXTRA---spec-min-p 0.5 --draft dflash2 --draft-model $DF2/qwen4-35b-a3b-dflash2.q4_0-selq4.pack --draft-fallback none --mtp-draft-vocab $DF2/draft_vocab.bin --draft-conf 0.35 --draft-tap block-input $KV_RES_DEFAULT}
CFG=$OP/strata-qwen4-35b-official.json
POWERCAP=${POWERCAP:-0}
POWERCAP_BIN=${POWERCAP_BIN:-/usr/local/sbin/xps15-powercap}
LOG=${LOG:-runs/strata-serve-qwen4-35b-${QUANT}${LOOP:+-loop${LOOP_PASSES:-2}}-$(date +%Y%m%d-%H%M).log}
stop() { pkill -TERM -f "serve/server.py --engine strata --config "; pkill -TERM -x strata-host
         for i in $(seq 1 30); do pgrep -x strata-host >/dev/null || break; sleep 1; done; pkill -KILL -x strata-host;
         if [[ -f /tmp/strata-powercap-active && -x "$POWERCAP_BIN" ]]; then sudo -n "$POWERCAP_BIN" reset >/dev/null 2>&1 || true; rm -f /tmp/strata-powercap-active; fi; }
[[ "${1:-}" == stop ]] && { stop; echo stopped; exit 0; }
stop
if [[ "$POWERCAP" == "1" ]]; then
  if [[ -x "$POWERCAP_BIN" ]]; then
    sudo -n "$POWERCAP_BIN" reset >/dev/null 2>&1 || true
    sudo -n "$POWERCAP_BIN" apply --profile performance --vram-clk 7001 --gpu-clk 1200 --cpu-pl1 18 --cpu-pl2 28 --cpu-tw 16 --epp performance >/dev/null \
      && touch /tmp/strata-powercap-active \
      || echo "WARNING: POWERCAP=1 failed to apply $POWERCAP_BIN; continuing at stock power" >&2
  else
    echo "WARNING: POWERCAP=1 requested but $POWERCAP_BIN not installed" >&2
  fi
fi
args=(--pack $OP/pack --native $OP/trunk40.gguf --native-dense-gguf $OP/trunk40.gguf --ple-gguf $S2 --ple-io ram
      --expert-cache auto --prefill "$PREFILL" --max-context $CTX --kv int8
      --expert-profile $OP/pack/expert-profile-learned-snap.bin --expert-profile-save $OP/pack/expert-profile-learned.bin
      )
# tuned defaults (2026-12-29 v3.5 UD-IQ3_S LAZY verified); a flag given in EXTRA replaces its default here
for kv in "--vram-reserve-mib 256"; do [[ " ${EXTRA:-} " == *" ${kv%% *} "* ]] || args+=($kv); done
if [[ "${NOMTP:-0}" == 1 ]]; then args+=(--spec 2); else args+=(--spec "$SPEC" --mtp $MTPRT); fi
[[ -n "${EXTRA:-}" ]] && read -r -a _extra <<< "$EXTRA" && args+=("${_extra[@]}")
[[ -n "${LOOP:-}" ]] && args+=(--loop-adapter "$LOOP" --loop-passes "${LOOP_PASSES:-2}")
[[ -n "${LOOP:-}" && "${LOOP_CODA:-universal}" != none ]] && args+=(--loop-coda "${LOOP_CODA:-universal}")
[[ -n "${LOOP:-}" && -n "${LOOP_CD_OMEGA:-}" ]] && args+=(--loop-cd-omega "$LOOP_CD_OMEGA")
EFFORT="${EFFORT:-}" SPEC_COST="${SPEC_COST:-}" ENGINE_ENV="${ENGINE_ENV:-}" MODEL_NAME="$MODEL_NAME" PORT="$PORT" python3 -I - "$CFG" "$EXE" "$OP/pack/tokenizer" "$PWD/$LOG" "$SRV" "${args[@]}" <<'EOF'
import json,os,sys
cfg,exe,tok,log,srv,*args=sys.argv[1:]
eff={"off":"none"}.get(os.environ.get("EFFORT") or "", os.environ.get("EFFORT") or None)
if eff not in (None,"none","low","medium","high"): sys.exit(f"EFFORT must be off|low|medium|high, not {eff}")
json.dump({"exe":exe,"args":args,"args_written":args,"cwd":srv,"tokenizer":tok,"model_name":os.environ.get("MODEL_NAME","qwen4-35b-a3b-ud-iq3s-v35-strata"),
           "log":log+".engine","lib_dirs":[os.path.dirname(exe)],"port":int(os.environ.get("PORT","8099")),"env":{"CUDA_MODULE_LOADING":"LAZY","STRATA_ROUTE_TAIL_SKIP":"0","STRATA_NATIVE_DENSE_ARENA":"1","STRATA_CUDA_STACK_BYTES":"256","STRATA_HC_SOA128":"1","STRATA_GDN_PIPE_T8":"1","STRATA_KV_STREAM_FAST":"1","STRATA_QSA_SPLIT_ATTN":"2","STRATA_PROMPT_ATTN_P2":"3",**({"STRATA_SPEC_COST":"1"} if os.environ.get("SPEC_COST")=="1" else {}),**dict(kv.split("=",1) for kv in os.environ.get("ENGINE_ENV","").split())},"gpu":0,"gpus_asked":True,**({"reasoning_effort":eff} if eff else {})},open(cfg,"w"),indent=1)
EOF
srv_args=(serve/server.py --engine strata --config "$CFG" --host "$HOST" --port "$PORT" --api-monitor --no-api-key)
[[ "$OPEN" == "1" ]] && srv_args+=(--open)
( cd $SRV && exec $TPY "${srv_args[@]}" ) > "$LOG" 2>&1 < /dev/null &
SPID=$!
for i in $(seq 1 150); do
  curl -s -m3 http://127.0.0.1:$PORT/health 2>/dev/null | grep -q '"ok"' && break
  kill -0 $SPID 2>/dev/null || { echo "server died:"; tail -20 "$LOG"; exit 1; }
  sleep 2
done
out=$(curl -s -m 600 http://127.0.0.1:$PORT/v1/chat/completions -H 'Content-Type: application/json' \
  -d '{"model":"x","messages":[{"role":"user","content":"What is 17*23? Reply with just the number."}],"max_tokens":4096}' \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); print((d["choices"][0]["message"].get("content") or "")[:40], d.get("usage",{}).get("completion_tokens"))' 2>&1)
echo "WebUI: http://${HOST}:${PORT}/  | API: http://${HOST}:${PORT}/v1  | Monitor: http://${HOST}:${PORT}/api-monitor (model ${MODEL_NAME}, quant ${QUANT}, ctx ${CTX}, PID ${SPID}, log ${LOG}), VRAM $(nvidia-smi --query-gpu=memory.used --format=csv,noheader), smoke: $out"
[[ "$out" == *391* ]]
