#!/usr/bin/env bash
# Qwen4-35B-A3B UD-Q4_K_XL on the OFFICIAL Strata Qwen4 engine (strata-q4-lite 0.1.74 package from release v0.2.26,
# its GGUF 'strata' binary) with the official v0.2.27 server and install recipe (qwen4_split_gguf trunk view + iq_pack).
# Tuned for the 8 GB RTX 4070 Laptop (2026-12-05 A/B: 55.2 t/s = PR #7790 build 56.7 within noise).
# Starts the OpenAI-compatible server on :8099 and leaves it running.   Usage: ./qwen4-35b-strata-official-serve.sh [stop]
# Optional (2026-12-05 loop A/B): LOOP=<Loop .safetensors> [LOOP_PASSES=2|3] [LOOP_CODA=universal] adds Strata's Looped adapter;
# EFFORT=off|low|high sets the server's default thinking level for requests that name none (config "reasoning_effort", which
#   takes none|low|medium|high; off -> none; unset = the template default high). xhigh is not settable here (per request only).
# LOOP_CODA=none skips --loop-coda (author alesha-v3 checkpoints), LOOP_CD_OMEGA=F sets LoopCD; NOMTP=1 drops the MTP drafter (Strata's own setup turns MTP off while Loop is on for the UD-Q4_K_XL build).
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
EXE=${EXE:-/home/sum/Downloads/AI-Runtime/strata-official/q4lite-0.1.74/strata}
SRV=/home/sum/Downloads/AI-Runtime/strata-main/terminal          # git worktree of Niko1221/Strata at v0.2.27 (origin/main f73230dbd)
TPY=/home/sum/.local/share/strata/terminal/0.1.52/python/bin/python3.12
M=/home/sum/.cache/lm-studio/models/unsloth/Qwen4-35B-A3B-GGUF
S2=$M/Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf                # PLE / n-gram table
OP=/home/sum/.cache/lm-studio/packs/qwen4-35b-udq4kxl-official
MTPRT=/home/sum/.cache/lm-studio/packs/qwen4-35b-udq4kxl-mtp-rt    # drafter from the file's own MTP block (blk.40)
CTX=${CTX:-65536}
CFG=$OP/strata-qwen4-35b-official.json
LOG=strata-serve-qwen4-35b-official${LOOP:+-loop${LOOP_PASSES:-2}}-$(date +%Y%m%d-%H%M).log
stop() { pkill -TERM -f "serve/server.py --engine strata --config $CFG"; pkill -TERM -x strata-host
         for i in $(seq 1 30); do pgrep -x strata-host >/dev/null || break; sleep 1; done; pkill -KILL -x strata-host; }
[[ "${1:-}" == stop ]] && { stop; echo stopped; exit 0; }
stop
args=(--pack $OP/pack --native $OP/trunk40.gguf --native-dense-gguf $OP/trunk40.gguf --ple-gguf $S2 --ple-io ram
      --expert-cache auto --prefill auto --max-context $CTX --kv int8
      --expert-profile $OP/pack/expert-profile-learned-snap.bin --expert-profile-save $OP/pack/expert-profile-learned.bin
      --vram-reserve-mib 160 --pool-affinity p-cores --pool-workers 5)
if [[ "${NOMTP:-0}" == 1 ]]; then args+=(--spec 2); else args+=(--spec 2 --mtp $MTPRT); fi    # the IQ pack needs --spec >= 2 even without a drafter
[[ -n "${LOOP:-}" ]] && args+=(--loop-adapter "$LOOP" --loop-passes "${LOOP_PASSES:-2}")
[[ -n "${LOOP:-}" && "${LOOP_CODA:-universal}" != none ]] && args+=(--loop-coda "${LOOP_CODA:-universal}")   # LOOP_CODA=none for non-Strata (alesha-v3) files
[[ -n "${LOOP:-}" && -n "${LOOP_CD_OMEGA:-}" ]] && args+=(--loop-cd-omega "$LOOP_CD_OMEGA")
EFFORT="${EFFORT:-}" python3 -I - "$CFG" "$EXE" "$OP/pack/tokenizer" "$PWD/$LOG" "$SRV" "${args[@]}" <<'EOF'
import json,os,sys
cfg,exe,tok,log,srv,*args=sys.argv[1:]
eff={"off":"none"}.get(os.environ.get("EFFORT") or "", os.environ.get("EFFORT") or None)
if eff not in (None,"none","low","medium","high"): sys.exit(f"EFFORT must be off|low|medium|high, not {eff}")
json.dump({"exe":exe,"args":args,"args_written":args,"cwd":srv,"tokenizer":tok,"model_name":"qwen4-35b-a3b-udq4kxl-strata",
           "log":log+".engine","lib_dirs":[],"port":8099,"env":{"STRATA_ROUTE_TAIL_SKIP":"0"},"gpu":0,"gpus_asked":True,**({"reasoning_effort":eff} if eff else {})},open(cfg,"w"),indent=1)
EOF
( cd $SRV && exec $TPY serve/server.py --engine strata --config "$CFG" --port 8099 --no-api-key ) > "$LOG" 2>&1 < /dev/null &
SPID=$!
for i in $(seq 1 150); do
  curl -s -m3 localhost:8099/health 2>/dev/null | grep -q '"ok"' && break
  kill -0 $SPID 2>/dev/null || { echo "server died:"; tail -20 "$LOG"; exit 1; }
  sleep 2
done
out=$(curl -s -m 600 localhost:8099/v1/chat/completions -H 'Content-Type: application/json' \
  -d '{"model":"x","messages":[{"role":"user","content":"What is 17*23? Reply with just the number."}],"max_tokens":4096}' \
  | python3 -c 'import json,sys; d=json.load(sys.stdin); print((d["choices"][0]["message"].get("content") or "")[:40], d.get("usage",{}).get("completion_tokens"))' 2>&1)
echo "ready (PID $SPID, log $LOG), VRAM $(nvidia-smi --query-gpu=memory.used --format=csv,noheader), smoke: $out"
[[ "$out" == *391* ]]
