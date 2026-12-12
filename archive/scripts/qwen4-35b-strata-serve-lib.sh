#!/usr/bin/env bash
# Qwen4-35B-A3B UD-Q4_K_XL on Strata PR #7790 (local build, geometry q4_35b) vs llama.cpp (Unsloth b12966-mix).
# Runs after qwen4-35b-pipeline.sh (llama.cpp speed probes + agent suite). Stages:
#   prep : wait for both shards, pack the trunk (iq_pack --compat-bf16) and the MTP drafter (mtp_rt_q4), write the config
#   waitL: wait until the llama.cpp pipeline (PID $LPID) has exited
#   Ltr  : llama.cpp 3-prompt trace (strata-throttle-trace.py, TRACE_ROUNDS), MTP as the pipeline decided
#   Str  : Strata start (MTP --spec 2; falls back to no MTP if the smoke test fails), smoke, same trace
#   Sag  : Strata agent suite (llama-agent-eval.py, 8 tasks, SEEDS, same MAX_TOKENS as the llama.cpp run)
# Usage: LPID=<pipeline pid> ./qwen4-35b-strata.sh
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
STAGES="${STAGES:-prep waitL Ltr Str Sag}"
LPID="${LPID:-}"
SEEDS="${SEEDS:-1}"
export TRACE_ROUNDS="${TRACE_ROUNDS:-3}"
SRC=/home/sum/Downloads/AI-Runtime/strata-src
EXE=$SRC/build-q4/strata
TPY=/home/sum/.local/share/strata/terminal/0.1.52/python/bin/python3.12
M=/home/sum/.cache/huggingface/models/unsloth/Qwen4-35B-A3B-GGUF
S1=$M/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf
S2=$M/Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf
PACK=/home/sum/.cache/huggingface/packs/qwen4-35b-udq4kxl
MTPRT=/home/sum/.cache/huggingface/packs/qwen4-35b-udq4kxl-mtp-rt
CFG=$SRC/build-q4/strata-qwen4-35b-udq4kxl.json
LABEL=qwen4-35b-udq4kxl
TAG=$(date +%Y%m%d-%H%M)
say() { echo "[$(date +%H:%M:%S)] $*"; }
cpu_t() { sensors 2>/dev/null | awk '/Package id 0/{gsub(/[+°C]/,"",$4); print int($4)}'; }
cool() { for i in $(seq 1 20); do [[ $(cpu_t) -lt 65 ]] && break; sleep 15; done; say "  start cpu=$(cpu_t)C"; }
stop_all() {
  [[ -n "${SPID:-}" ]] && kill -TERM $SPID 2>/dev/null
  pkill -TERM -x llama-server; pkill -TERM -x strata-host
  for i in $(seq 1 40); do pgrep -x llama-server >/dev/null || pgrep -x strata-host >/dev/null || break; sleep 1; done
  pkill -KILL -x llama-server; pkill -KILL -x strata-host; SPID=""
}
power_summary() { awk '{c6=$8; gsub(/cpu=|C/,"",c6); w+=$3; c+=c6; if(c6+0>m)m=c6+0; n++} END{if(n) printf "  mean GPU W %.1f  mean CPU %.0fC max %dC  (%d samples)\n", w/n, c/n, m, n}' "$1"; }
smoke() {
  local out
  out=$(curl -s -m 900 http://127.0.0.1:8099/v1/chat/completions -H 'Content-Type: application/json' \
    -d '{"model":"x","messages":[{"role":"user","content":"What is 17*23? Reply with just the number."}],"max_tokens":4096}' \
    | python3 -c 'import json,sys; d=json.load(sys.stdin); m=d["choices"][0]["message"]; print(repr((m.get("content") or "")[:80]), "usage=%s" % d.get("usage",{}).get("completion_tokens"))' 2>&1)
  say "  smoke: $out"; [[ "$out" == *391* ]]
}
btop_on() { BT=$(mktemp -d); mkdir -p $BT/btop
  printf 'update_ms = 1000\nshown_boxes = "cpu"\nshow_cpu_watts = True\nshow_gpu_info = "Off"\n' > $BT/btop/btop.conf
  tmux -L strata-probe kill-server 2>/dev/null; tmux -L strata-probe new-session -d -x 170 -y 34 "env XDG_CONFIG_HOME=$BT btop"; sleep 2; }
btop_off() { tmux -L strata-probe kill-server 2>/dev/null; rm -rf "${BT:-/nonexistent}"; }
trace() {  # $1 arm label, $2 engine pid
  btop_on
  python3 -I strata-throttle-trace.py "$1" "$2" qwen4-35b-trace-$TAG-$1.jsonl 2>&1 | sed 's/^/  /'
  btop_off
  python3 -I - qwen4-35b-trace-$TAG-$1.jsonl <<'EOF'
import json,sys
R=[json.loads(l) for l in open(sys.argv[1]) if '"req"' in l]
t=sum(r['n'] for r in R); s=sum(r['last']-r['first'] for r in R)
print(f"  overall {t/s:.2f} t/s over {len(R)} requests ({t} tok, {s:.0f} s decode)")
EOF
}
start_strata() {  # $1 log, $2 = 1 with MTP
  local args=(--pack "$PACK" --native "$S1" --ple-gguf "$S2" --ple-io ram --expert-cache auto --prefill auto
              --max-context 65536 --kv int8 --pool-workers 9
              --expert-profile "${PROFILE:-$PACK/expert-profile-40x256-neutral.bin}" --expert-profile-save "$PACK/expert-profile-learned.bin")
  # a native pack needs --spec >= 2 even without a drafter; the MTP verify path needs the --expert-profile tier
  args+=(--spec "${SPEC:-2}"); [[ "$2" == 1 ]] && args+=(--mtp "$MTPRT")
  # tuning: extra engine args for this arm (space separated)
  [[ -n "${EXTRA:-}" ]] && read -r -a _extra <<< "$EXTRA" && args+=("${_extra[@]}")
  python3 -I - "$CFG" "$EXE" "$PACK/tokenizer" "$PWD/$1" "${args[@]}" <<'EOF'
import json,sys
cfg,exe,tok,log,*args=sys.argv[1:]
json.dump({"exe":exe,"args":args,"args_written":args,"cwd":"/home/sum/Downloads/AI-Runtime/strata-src/terminal","tokenizer":tok,
           "model_name":"qwen4-35b-a3b-udq4kxl-strata-pr7790","log":log+".engine","lib_dirs":[],"port":8099,
           "env":{"STRATA_ROUTE_TAIL_SKIP":"0"},"gpu":0,"gpus_asked":True},open(cfg,"w"),indent=1)
EOF
  ( cd $SRC/terminal && exec $TPY serve/server.py --engine strata --config "$CFG" --port 8099 --no-api-key ) > "$1" 2>&1 < /dev/null &
  SPID=$!
  for i in $(seq 1 300); do
    curl -s -m3 localhost:8099/health 2>/dev/null | grep -q '"ok"' && curl -s -m3 localhost:8099/v1/models | grep -q '"loaded"\|qwen4' && break
    kill -0 $SPID 2>/dev/null || { say "  strata server died:"; tail -15 "$1" | sed 's/^/    /'; return 1; }
    sleep 2
  done
  kill -0 $SPID 2>/dev/null || return 1
  say "  ready after $((i*2)) s, VRAM $(nvidia-smi --query-gpu=memory.used --format=csv,noheader)"
  grep -iE "expert|vram|kv|mtp|ple|geometry" "$1.engine" 2>/dev/null | tail -8 | sed 's/^/    /'
}
say "# qwen4-35b strata STAGES=$STAGES LPID=$LPID SEEDS=$SEEDS TRACE_ROUNDS=$TRACE_ROUNDS"
for s in $STAGES; do
  say "## stage $s"
  case $s in
  Start)   # start the server with the arm's settings and leave it running (no stop at the end)
    stop_all; cool
    start_strata strata-serve-$LABEL-pe-$TAG.log 1 && smoke || { say "  Strata start failed"; exit 1; }
    say "  server left running for the caller (PID $SPID)"; exit 0
    ;;
  prep)
    until [[ -f $S1 && -f $S2 ]]; do sleep 60; done
    say "  shards present"
    if [[ ! -f $PACK/native_experts.txt ]]; then
      ( cd $SRC/terminal && nice -n 19 $TPY tools/iq_pack.py --gguf "$S1" --out "$PACK" --compat-bf16 ) > $LABEL-strata-pack.log 2>&1
      say "  iq_pack exit $?: $(tail -2 $LABEL-strata-pack.log | tr '\n' ' ')"
    fi
    if [[ ! -f $MTPRT/experts.bin ]]; then
      ( cd $SRC/terminal && nice -n 19 $TPY tools/mtp_rt_q4.py --gguf "$S1" --out "$MTPRT" ) > $LABEL-strata-mtp.log 2>&1
      say "  mtp_rt_q4 exit $?: $(tail -2 $LABEL-strata-mtp.log | tr '\n' ' ')"
    fi
    du -sh $PACK $MTPRT | sed 's/^/  /'
    ;;
  waitL)
    [[ -n "$LPID" ]] && while kill -0 $LPID 2>/dev/null; do sleep 30; done
    say "  llama.cpp pipeline finished"
    ;;
  Ltr)
    stop_all; cool
    mtp=1; grep -q "MTP smoke failed" qwen4-35b-pipeline-20261204.txt && mtp=0
    MTP=$mtp CTX=65536 setsid ./llama-serve-qwen4-35b.sh > llama-serve-$LABEL-trace-$TAG.log 2>&1 < /dev/null &
    ./llama-wait-ready.sh 8099 600 || { say "  llama-server failed"; continue; }
    smoke || true
    trace llamacpp-mtp$mtp $(pgrep -x llama-server | head -1)
    ;;
  Str)
    stop_all; cool
    STRATA_MTP=1
    start_strata strata-serve-$LABEL-$TAG.log 1 && smoke || {
      say "  MTP start/smoke failed - retrying without MTP"; stop_all; STRATA_MTP=0
      start_strata strata-serve-$LABEL-nomtp-$TAG.log 0 && smoke || { say "  Strata without MTP failed too"; STRATA_MTP=x; continue; }
    }
    trace strata-pr7790-${ARM:-mtp$STRATA_MTP} $(pgrep -x strata-host | head -1)
    grep -iE "expert cache [0-9]+ slots|free with everything|hit rate" "$PWD/strata-serve-$LABEL-$TAG.log.engine" 2>/dev/null | tail -4 | sed "s/^/    /"
    ;;
  Sag)
    [[ "${STRATA_MTP:-1}" == x ]] && { say "  skipped: Strata not working"; continue; }
    if ! curl -s -m3 localhost:8099/health | grep -q '"ok"'; then stop_all; cool; start_strata strata-serve-$LABEL-agent-$TAG.log ${STRATA_MTP:-1} || continue; fi
    L2=$LABEL-strata-pr7790
    LABEL=$L2 SEEDS=$SEEDS python3 llama-agent-eval.py > llama-agent-eval-$L2.log 2>&1 & bp=$!
    ./llama-gpu-power-log.sh llama-agent-eval-$L2.log.power $bp & wait $bp
    grep -E 'PASS|FAIL|fail' llama-agent-eval-$L2.log | tail -12 | sed 's/^/  /'; power_summary llama-agent-eval-$L2.log.power
    python3 llama-agent-eval-summary.py $LABEL $L2 gsq-iq3xxs strata0220-iq3s-noskip-prior15-nospill 2>&1 | tail -8
    ;;
  esac
done
stop_all
say "# qwen4-35b strata done"
