#!/usr/bin/env bash
# Throttle-aware decode A/B: Qwen3.8 GSQ IQ3_S, 64k, DFlash2, tail skip off + route prior 1.5, SSD conversation cache off.
# Each start: code, prose, ~5K agent prompt, three rounds, streamed. A second counts as throttled when every physical
# P-core reads 600 MHz or less (this XPS 15 drops to 400 MHz and PCIe Gen 1). Reports overall and unthrottled t/s.
# Usage: ORDER="base p5 p4 p4 p5 base" ./strata-throttle-ab.sh > strata-throttle-ab-$(date +%Y%m%d-%H%M).txt 2>&1 < /dev/null
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
STRATA=~/.local/bin/strata; PORT=8099; COOL=$(echo "$COOL_C" | grep -E '^[0-9]+$' || echo 65)
MODEL_DIR=/home/sum/.cache/huggingface/models/ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-IQ3_S-GGUF
ORDER=$(echo "$AB_ORDER"); [[ -n $ORDER ]] || ORDER="base p5 p4 p4 p5 base"
TSV=strata-throttle-ab-$(date +%Y%m%d-%H%M).tsv
cpu_t() { sensors 2>/dev/null | awk '/Package id 0/{gsub(/[+°C]/,"",$4); print int($4)}'; }
say() { echo "[$(date +%H:%M:%S)] $*"; }
arm_sets() { case $1 in
    base) echo "";;
    p6) echo "--set pool-affinity=p-cores --set pool-workers=6";;
    p5) echo "--set pool-affinity=p-cores --set pool-workers=5";;
    p4) echo "--set pool-affinity=p-cores --set pool-workers=4";;
    *) echo BAD_ARM;;
esac; }
echo -e "start\tarm\tround\tprompt\ttokens\tgen_s\ttps\tthrottled_s\tclean_tokens\tclean_s\tclean_tps\tcpu_max_c" > $TSV
say "# throttle A/B  order: $ORDER  engine: $($STRATA --version | awk '{print $4}' | tr -d ';')  table: $TSV"
i=0
for a in $ORDER; do
    i=$((i+1)); sets=$(arm_sets $a); [[ $sets == BAD_ARM ]] && { say "unknown arm $a"; continue; }
    $STRATA launch --stop </dev/null >/dev/null 2>&1
    for k in $(seq 1 60); do [[ $(cpu_t) -lt $COOL ]] && break; sleep 5; done
    say "=== start $i: $a [$sets] (CPU $(cpu_t)C)"
    $STRATA launch --model-path $MODEL_DIR --model iq3_s --context 64k --vision off --access local --port $PORT \
      --no-api-key --yes --no-tui --restart --drafting dflash2 --set STRATA_ROUTE_TAIL_SKIP=0 --set STRATA_ROUTE_PRIOR=1.5 \
      --set conversation-spill-mib=0 $sets </dev/null >/dev/null 2>&1
    ok=0; for k in $(seq 1 90); do curl -s -m3 localhost:$PORT/v1/models | grep -q '"loaded"' && { ok=1; break; }; sleep 2; done
    (( ok )) || { say "start $i: not ready"; continue; }
    python3 -I - "$i" "$a" "$TSV" "$PORT" <<'EOF'
import glob,json,sys,threading,time,urllib.request
start,arm,tsv,port=sys.argv[1:5]
S='benchkit-src/BenchKit/src/benchkit/'
rd=lambda f:open(S+f).read().rstrip('\n')
LONG=f"Below are two Python modules from a benchmark harness.\n\n### jobs.py\n{rd('jobs.py')}\n\n### config.py\n{rd('config.py')}\n\nTask: review parse_slice and slice_label in jobs.py. List every input that is handled wrongly or inconsistently, then write a corrected version of both functions and pytest cases that cover the edge cases."
CODE="Write a Python function parse_iso8601_duration(s) that turns strings like 'P3DT4H5M6.5S' or 'PT0.25S' into seconds as a float. Reject invalid input with ValueError. Then write pytest tests for it."
PROSE="Explain to a new backend engineer how a hash map handles collisions, why the load factor matters, and when you would pick open addressing over separate chaining. Use one small worked example."
def rf(p):
    try: return open(p).read().strip()
    except OSError: return None
temp=next((d+'/temp1_input' for d in glob.glob('/sys/class/hwmon/hwmon*') if rf(d+'/name')=='coretemp'),None)
F={};T={};stop=threading.Event()
def loop():
    while not stop.wait(0.5):
        k=int(time.time()); v=[int(rf(f'/sys/devices/system/cpu/cpu{c}/cpufreq/scaling_cur_freq') or 0)/1000 for c in (0,2,4,6,8,10)]
        F[k]=min(F.get(k,99999),max(v)); T[k]=max(T.get(k,0),int(rf(temp) or 0)//1000 if temp else 0)
threading.Thread(target=loop,daemon=True).start()
def ask(p):
    body=json.dumps({"model":"qwen3.8-flash-next-iq3_s","max_tokens":700,"seed":7,"stream":True,"messages":[{"role":"user","content":p}]}).encode()
    R={};first=last=None;n=0
    with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions",body,{"Content-Type":"application/json"}),timeout=900) as r:
        for raw in r:
            if not raw.startswith(b'data: ') or raw.startswith(b'data: [DONE]'): continue
            try: ch=json.loads(raw[6:]).get('choices') or []
            except Exception: continue
            if ch and any(ch[0].get('delta',{}).get(x) for x in ('content','reasoning_content','reasoning')):
                now=time.time(); first=first or now; last=now; n+=1; R[int(now)]=R.get(int(now),0)+1
    return R,first,last,n
ask("Say hi.")
with open(tsv,'a') as out:
    for rnd in (1,2,3):
        for name,p in (('code',CODE),('prose',PROSE),('agent',LONG)):
            R,a,b,n=ask(p); time.sleep(0.6)
            secs=list(range(int(a)+1,int(b))); th=[k for k in secs if F.get(k,9999)<=600]; cl=[k for k in secs if k not in th]
            ct=sum(R.get(k,0) for k in cl); g=b-a
            row=[start,arm,rnd,name,n,f'{g:.1f}',f'{n/g:.1f}',len(th),ct,len(cl),f'{ct/len(cl):.1f}' if cl else '0',max([T.get(k,0) for k in secs] or [0])]
            out.write('\t'.join(map(str,row))+'\n'); out.flush()
            print(f'    r{rnd} {name:5} {n/g:5.1f} t/s  {g:5.1f}s  throttled {len(th):3d}s  clean {row[10]} t/s  max {row[11]}C',flush=True)
stop.set()
EOF
done
$STRATA launch --stop </dev/null >/dev/null 2>&1
say "# done; table: $TSV"
python3 -I - "$TSV" <<'EOF'
import csv,sys
rows=list(csv.DictReader(open(sys.argv[1]),delimiter="\t"))
arms=list(dict.fromkeys(x["arm"] for x in rows))
f=lambda r,k: sum(float(x[k]) for x in r)
print("arm     n   overall t/s   clean t/s   throttled share   clean t/s by prompt (code, prose, agent)")
for a in arms:
    r=[x for x in rows if x["arm"]==a]
    by=[(lambda q: f(q,"clean_tokens")/max(f(q,"clean_s"),1))([x for x in r if x["prompt"]==p]) for p in ("code","prose","agent")]
    print(f'{a:6} {len(r):3d}   {f(r,"tokens")/f(r,"gen_s"):10.1f}   {f(r,"clean_tokens")/max(f(r,"clean_s"),1):9.1f}   {100*f(r,"throttled_s")/f(r,"gen_s"):14.0f}%   '+", ".join(f"{v:.1f}" for v in by))
EOF
