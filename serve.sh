#!/usr/bin/env bash
# Start / stop a model's tuned server from its profile (profiles/<name>.json) - the same profile studio-sync.py writes into
# Unsloth Studio. llama.cpp profiles start llama-server with the profile's args; strata profiles call their launcher script.
# Usage: ./serve.sh <name> [stop|args]      e.g. ./serve.sh medgemma2-26b-a4b ; ./serve.sh medgemma2-26b-a4b stop
#        ./serve.sh <name> args             prints the llama-server command line only
set -uo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
cd "$ROOT"
P=profiles/${1:?usage: ./serve.sh <name> [stop|args]  (profiles: $(ls profiles | sed 's/.json//' | tr '\n' ' '))}.json
[[ -f $P ]] || { echo "no profile $P"; exit 1; }
CMD=${2:-start}
get() { /usr/bin/python -I -c "import json,sys; d=json.load(open('$P')); v=d; [v:=v[k] for k in sys.argv[1].split('.')]; print(v if not isinstance(v,(list,dict)) else json.dumps(v))" "$1" 2>/dev/null; }
NAME=$(get name); ENGINE=$(get engine); PORT=$(get port); PIDF=runs/$NAME.pid; mkdir -p runs

if [[ $ENGINE == strata ]]; then
  L=$(get launcher); [[ "$L" = /* ]] || L="$ROOT/$L"; ENVJ=$(get launcher_env)
  EXP=$(/usr/bin/python -I -c "import json,sys,shlex; print(' '.join(f'{k}={shlex.quote(v)}' for k,v in json.loads(sys.argv[1] or '{}').items()))" "$ENVJ")
  [[ $CMD == stop ]] && exec "$L" stop
  [[ $CMD == args ]] && { echo "$EXP $L"; exit 0; }
  exec /usr/bin/python -I -c 'import json,os,sys; e=os.environ.copy(); e.update(json.loads(sys.argv[1] or "{}")); os.execvpe(sys.argv[2],[sys.argv[2]],e)' "$ENVJ" "$L"
fi

args=$(/usr/bin/python -I - "$P" <<'EOF'
import json, shlex, sys
d = json.load(open(sys.argv[1]))
a = [d["binary"], "-m", d["gguf"], "--port", str(d["port"]), "-c", str(d["ctx"]), "-np", str(d.get("parallel", 1)),
     "-ctk", d["kv"], "-ctv", d["kv"], "-ngl", str(d.get("gpu_layers", 99)), "--jinja"]
if d.get("n_cpu_moe"): a += ["-ncmoe", str(d["n_cpu_moe"])]
if d.get("vision") and d.get("mmproj"): a += ["--mmproj", d["mmproj"]]
s = d.get("spec")
if s: a += ["--model-draft", s["model"], "--spec-type", s["type"], "--spec-draft-n-max", str(s["n_max"]),
            "-ctkd", s.get("cache_type", d["kv"]), "-ctvd", s.get("cache_type", d["kv"])]
a += d.get("extra_args", [])
print(" ".join(shlex.quote(x) for x in a))
EOF
)
case $CMD in
  args) echo "$args" ;;
  stop)
    stopped=0
    if [[ -f $PIDF ]] && kill "$(cat "$PIDF")" 2>/dev/null; then
      for i in $(seq 1 20); do kill -0 "$(cat "$PIDF")" 2>/dev/null || break; sleep 1; done
      kill -0 "$(cat "$PIDF")" 2>/dev/null && kill -KILL "$(cat "$PIDF")" 2>/dev/null
      stopped=1
    fi
    rm -f "$PIDF"
    if pkill -TERM -f "llama-server.*--port $PORT(\s|$)" 2>/dev/null; then
      for i in $(seq 1 15); do pgrep -f "llama-server.*--port $PORT(\s|$)" >/dev/null || break; sleep 1; done
      pkill -KILL -f "llama-server.*--port $PORT(\s|$)" 2>/dev/null || true
      stopped=1
    fi
    if [[ $stopped == 1 ]]; then echo "stopped $NAME"; else echo "$NAME not running"; fi ;;
  start)
    if [[ -f $PIDF ]] && kill -0 "$(cat "$PIDF")" 2>/dev/null; then echo "$NAME already running (pid $(cat "$PIDF")) on :$PORT"; exit 0; fi
    if pgrep -f "llama-server.*--port $PORT(\s|$)" >/dev/null; then echo "$NAME already running on :$PORT (no pidfile)"; exit 0; fi
    LOG=runs/serve-$NAME-$(date +%Y%m%d-%H%M).log
    eval "exec $args" < /dev/null > "$LOG" 2>&1 & echo $! > "$PIDF"     # exec: the PID is llama-server itself, so stop kills it
    if "$ROOT/bench/llama-wait-ready.sh" "$PORT" 300 > /dev/null; then echo "$NAME ready — WebUI: http://127.0.0.1:$PORT/  | API: http://127.0.0.1:$PORT/v1 (pid $(cat $PIDF), log $LOG)"
    else echo "$NAME failed to start - see $LOG"; tail -3 "$LOG"; rm -f "$PIDF"; exit 1; fi ;;
  *) echo "unknown command $CMD"; exit 1 ;;
esac
