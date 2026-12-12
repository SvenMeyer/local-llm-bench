#!/usr/bin/env bash
# Decode-speed sweep on one engine: Qwen3.8 GSQ IQ3_S, 64k, DFlash2, tail skip off + route prior 1.5, SSD conversation cache off.
# Same 3 prompts, seed and token count as strata-drafter-check.sh. ORDER runs forward then reversed so drift hits every arm.
# Each request also records background CPU (cores busy outside the engine), max CPU temp, GPU power, power limit and clock.
# Usage: ORDER="base cap6 ..." ./strata-speed-sweep.sh > strata-speed-sweep-$(date +%Y%m%d-%H%M).txt 2>&1 < /dev/null
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
STRATA=~/.local/bin/strata; PORT=8099; COOL=${COOL:-65}; MAXTOK=${MAXTOK:-700}
MODEL_DIR=/home/sum/.cache/huggingface/models/ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-IQ3_S-GGUF
LOG=~/.local/state/strata/launch/iq3_s-64k.engine.log
ORDER=${ORDER:-"base cap6 cap8 p5 aux aux p5 cap8 cap6 base"}
TSV=strata-speed-sweep-$(date +%Y%m%d-%H%M).tsv
cpu_t() { sensors 2>/dev/null | awk '/Package id 0/{gsub(/[+°C]/,"",$4); print int($4)}'; }
say() { echo "[$(date +%H:%M:%S)] $*"; }
arm_sets() { case $1 in
    base) echo "";;
    cap6) echo "--set draft-cap=6";;
    cap8) echo "--set draft-cap=8";;
    p5)   echo "--set pool-affinity=p-cores --set pool-workers=5";;
    aux)  echo "--set aux-cpus=auto";;
    p5aux) echo "--set pool-affinity=p-cores --set pool-workers=5 --set aux-cpus=auto";;
    *)    echo "BAD_ARM";;
esac; }

SRC=benchkit-src/BenchKit/src/benchkit
LONG="Below are two Python modules from a benchmark harness.

### jobs.py
$(cat $SRC/jobs.py)

### config.py
$(cat $SRC/config.py)

Task: review parse_slice and slice_label in jobs.py. List every input that is handled wrongly or inconsistently, then write a corrected version of both functions and pytest cases that cover the edge cases."
CODE="Write a Python function parse_iso8601_duration(s) that turns strings like 'P3DT4H5M6.5S' or 'PT0.25S' into seconds as a float. Reject invalid input with ValueError. Then write pytest tests for it."
PROSE="Explain to a new backend engineer how a hash map handles collisions, why the load factor matters, and when you would pick open addressing over separate chaining. Use one small worked example."

ask() {  # name prompt engine_pid -> prints one TSV row
    local pf; pf=$(mktemp); printf '%s' "$2" > $pf
    python3 -I - "$1" "$pf" "$MAXTOK" "$PORT" "$3" <<'EOF'
import glob,json,re,subprocess,sys,threading,time,urllib.request
name,pf,maxtok,port,pid=sys.argv[1],sys.argv[2],int(sys.argv[3]),sys.argv[4],sys.argv[5]
prompt=open(pf).read()
temp=None
for d in glob.glob('/sys/class/hwmon/hwmon*'):
    try:
        if open(d+'/name').read().strip()=='coretemp': temp=d+'/temp1_input'
    except OSError: pass
def cpu():
    a=list(map(int,open('/proc/stat').readline().split()[1:9])); busy=sum(a)-a[3]-a[4]
    s=open(f'/proc/{pid}/stat').read().rsplit(')',1)[1].split()
    return busy,int(s[11])+int(s[12])
W=[];LIM=[];MHZ=[];T=[];stop=threading.Event()
def sample():
    while not stop.wait(2):
        try:
            q=subprocess.run(['nvidia-smi','-q','-d','POWER'],capture_output=True,text=True).stdout
            m=re.search(r'Instantaneous Power Draw\s*:\s*([\d.]+)',q); l=re.search(r'Current Power Limit\s*:\s*([\d.]+)',q)
            if m: W.append(float(m.group(1)))
            if l: LIM.append(float(l.group(1)))
            c=subprocess.run(['nvidia-smi','--query-gpu=clocks.gr','--format=csv,noheader,nounits'],capture_output=True,text=True).stdout.strip()
            if c.isdigit(): MHZ.append(int(c))
            if temp: T.append(int(open(temp).read())//1000)
        except Exception: pass
th=threading.Thread(target=sample,daemon=True); th.start()
b0,e0=cpu(); t=time.time()
body=json.dumps({"model":"qwen3.8-flash-next-iq3_s","max_tokens":maxtok,"seed":7,"messages":[{"role":"user","content":prompt}]}).encode()
req=urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions",body,{"Content-Type":"application/json"})
r=json.load(urllib.request.urlopen(req,timeout=900)); wall=time.time()-t
b1,e1=cpu(); stop.set(); th.join(5)
other=max(0,((b1-b0)-(e1-e0))/100/wall)
tm=r.get("timings",{}); u=r.get("usage",{})
mean=lambda x: sum(x)/len(x) if x else float('nan')
print(f'{name}\t{u.get("prompt_tokens")}\t{tm.get("predicted_n")}\t{tm.get("predicted_per_second")}\t{tm.get("prompt_per_second")}\t{tm.get("draft_n_accepted",0)}/{tm.get("draft_n",0)}\t{wall:.1f}\t{other:.2f}\t{max(T) if T else 0}\t{mean(W):.1f}\t{min(LIM) if LIM else 0:.0f}\t{mean(MHZ):.0f}')
EOF
    local rc=$?; rm -f $pf; return $rc
}

echo -e "start\tarm\tslots\tfree_mib\tssd_tier\tprompt\tprompt_tok\tgen_tok\tdecode_tps\tprompt_tps\tdrafts_acc\twall_s\tother_cores\tcpu_max_c\tgpu_w\tgpu_limit_w\tgpu_mhz" > $TSV
say "# speed sweep  order: $ORDER  engine: $($STRATA --version | awk '{print $4}' | tr -d ';')  max_tokens $MAXTOK  table: $TSV"
i=0
for a in $ORDER; do
    i=$((i+1)); sets=$(arm_sets $a)
    [[ $sets == BAD_ARM ]] && { say "unknown arm $a, skipped"; continue; }
    $STRATA launch --stop </dev/null >/dev/null 2>&1
    for k in $(seq 1 60); do [[ $(cpu_t) -lt $COOL ]] && break; sleep 10; done
    say "=== start $i: $a [$sets] (CPU $(cpu_t)C)"
    n0=$(wc -l < $LOG)
    $STRATA launch --model-path $MODEL_DIR --model iq3_s --context 64k --vision off --access local --port $PORT \
        --no-api-key --yes --no-tui --restart --drafting dflash2 \
        --set STRATA_ROUTE_TAIL_SKIP=0 --set STRATA_ROUTE_PRIOR=1.5 --set conversation-spill-mib=0 $sets </dev/null >/dev/null 2>&1
    ok=0; for k in $(seq 1 90); do curl -s -m3 localhost:$PORT/v1/models | grep -q '"loaded"' && { ok=1; break; }; sleep 3; done
    (( ok )) || { say "=== start $i: server not ready, skipped"; tail -n +$((n0+1)) $LOG | grep -iE 'error|out of memory|fail' | tail -3; continue; }
    L=$(tail -n +$((n0+1)) $LOG)
    slots=$(grep -oE 'expert cache [0-9]+ slots' <<<"$L" | tail -1 | grep -oE '[0-9]+')
    free=$(grep -oE '[0-9]+ MiB of VRAM free with everything loaded' <<<"$L" | tail -1 | grep -oE '^[0-9]+')
    ssd=$(grep -c 'conversation cache: SSD tier' <<<"$L")
    pid=$(pgrep -x strata-host | head -1)
    say "    slots $slots, free ${free} MiB, SSD conversation tier lines: $ssd, engine pid $pid"
    ask warmup "Say hi." "$pid" >/dev/null
    for p in code prose agent8k; do
        case $p in code) txt=$CODE;; prose) txt=$PROSE;; agent8k) txt=$LONG;; esac
        row=$(ask $p "$txt" "$pid") || { say "    $p: request failed"; continue; }
        echo -e "$i\t$a\t$slots\t$free\t$ssd\t$row" >> $TSV; say "    $row"
    done
done
$STRATA launch --stop </dev/null >/dev/null 2>&1
say "# done; table: $TSV"
python3 -I - $TSV <<'EOF'
import csv,sys,statistics as st
rows=list(csv.DictReader(open(sys.argv[1]),delimiter="\t"))
arms=list(dict.fromkeys(x["arm"] for x in rows))
def agg(r):
    g=sum(int(x["gen_tok"]) for x in r); s=sum(int(x["gen_tok"])/float(x["decode_tps"]) for x in r); return g/s
base=agg([x for x in rows if x["arm"]=="base"]) if any(x["arm"]=="base" for x in rows) else None
for a in arms:
    r=[x for x in rows if x["arm"]==a]; v=agg(r)
    d=f'{(v/base-1)*100:+.1f}%' if base else ''
    print(f'{a:6} decode {v:.1f} t/s {d:7} n={len(r)}  median: '+", ".join(f'{p} {st.median(float(x["decode_tps"]) for x in r if x["prompt"]==p):.1f}' for p in ("code","prose","agent8k"))+
          f'  bg cores {st.mean(float(x["other_cores"]) for x in r):.2f}  cpu max {max(int(x["cpu_max_c"]) for x in r)}C  gpu limit min {min(float(x["gpu_limit_w"]) for x in r):.0f}W')
EOF
