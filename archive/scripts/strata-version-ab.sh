#!/usr/bin/env bash
# Engine A/B: Strata engine 0.1.57 (app 0.2.11) vs 0.1.66 (app 0.2.20), Qwen3.8 GSQ IQ3_S, 64k, DFlash2, tail skip off + route prior 1.5.
# 0.1.66 also runs with its SSD conversation cache off. Alternating starts; each start = code, prose, ~5K agent prompt, three rounds.
# Each generation second is classed: throttled (P-cores <=600 MHz), link-stuck (PCIe below Gen 4 while the CPU is not throttled), or clean.
# Aborts (exit 3) when the link is stuck. Always stops the server and switches back to engine 0.1.66 on exit.
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
STRATA=~/.local/bin/strata; PORT=8099; COOL=65
MODEL_DIR=/home/sum/.cache/huggingface/models/ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-IQ3_S-GGUF
CFG=/home/sum/.local/state/strata/launch/iq3_s-64k.json.bak-20261123-pre0220
ORDER="0.1.66 0.1.57 0.1.57 0.1.66 0.1.66 0.1.57"
[[ -n "$(printenv AB_ORDER)" ]] && ORDER=$(printenv AB_ORDER)
TSV=strata-version-ab-$(date +%Y%m%d-%H%M).tsv
cpu_t() { sensors 2>/dev/null | awk '/Package id 0/{gsub(/[+°C]/,"",$4); print int($4)}'; }
say() { echo "[$(date +%H:%M:%S)] $*"; }
cleanup() { $STRATA launch --stop </dev/null >/dev/null 2>&1; $STRATA components use 0.1.66 --model-config $CFG </dev/null >/dev/null 2>&1; echo "[$(date +%H:%M:%S)] engine restored: $($STRATA components engines 2>&1 | grep 'in use' | awk '{print $1}')"; }
trap cleanup EXIT
trap 'exit 143' TERM INT
echo -e "start\tengine\tround\tprompt\ttokens\tttft_s\tgen_s\ttps\tthrottled_s\tstuck_s\tclean_tokens\tclean_s\tclean_tps\tcpu_max_c" > $TSV
say "# engine A/B  order: $ORDER  table: $TSV"
i=0
for v in $ORDER; do
    i=$((i+1))
    $STRATA launch --stop </dev/null >/dev/null 2>&1
    for k in $(seq 1 60); do [[ $(cpu_t) -lt $COOL ]] && break; sleep 5; done
    $STRATA components use $v --model-config $CFG </dev/null >/dev/null 2>&1 || { say "switch to $v failed"; exit 1; }
    extra=""; [[ $v == 0.1.66 ]] && extra="--set conversation-spill-mib=0"
    say "=== start $i: engine $v (CPU $(cpu_t)C)"
    $STRATA launch --model-path $MODEL_DIR --model iq3_s --context 64k --vision off --access local --port $PORT \
      --no-api-key --yes --no-tui --restart --drafting dflash2 --set STRATA_ROUTE_TAIL_SKIP=0 --set STRATA_ROUTE_PRIOR=1.5 $extra </dev/null >/dev/null 2>&1
    ok=0; for k in $(seq 1 90); do curl -s -m3 localhost:$PORT/v1/models | grep -q '"loaded"' && { ok=1; break; }; sleep 2; done
    (( ok )) || { say "start $i: not ready"; exit 1; }
    python3 -I - "$i" "$v" "$TSV" "$PORT" <<'EOF'
import glob,json,sys,threading,time,urllib.request
start,eng,tsv,port=sys.argv[1:5]
S='benchkit-src/BenchKit/src/benchkit/'
rd=lambda f:open(S+f).read().rstrip('\n')
LONG=f"Below are two Python modules from a benchmark harness.\n\n### jobs.py\n{rd('jobs.py')}\n\n### config.py\n{rd('config.py')}\n\nTask: review parse_slice and slice_label in jobs.py. List every input that is handled wrongly or inconsistently, then write a corrected version of both functions and pytest cases that cover the edge cases."
CODE="Write a Python function parse_iso8601_duration(s) that turns strings like 'P3DT4H5M6.5S' or 'PT0.25S' into seconds as a float. Reject invalid input with ValueError. Then write pytest tests for it."
PROSE="Explain to a new backend engineer how a hash map handles collisions, why the load factor matters, and when you would pick open addressing over separate chaining. Use one small worked example."
def rf(p):
    try: return open(p).read().strip()
    except OSError: return None
temp=next((d+'/temp1_input' for d in glob.glob('/sys/class/hwmon/hwmon*') if rf(d+'/name')=='coretemp'),None)
F={};T={};LOW={};CNT={};stop=threading.Event()
def loop():
    while not stop.wait(0.5):
        k=int(time.time()); v=[int(rf(f'/sys/devices/system/cpu/cpu{c}/cpufreq/scaling_cur_freq') or 0)/1000 for c in (0,2,4,6,8,10)]
        F[k]=min(F.get(k,99999),max(v)); T[k]=max(T.get(k,0),int(rf(temp) or 0)//1000 if temp else 0)
        s=rf('/sys/bus/pci/devices/0000:01:00.0/current_link_speed') or '0'
        LOW[k]=LOW.get(k,0)+(float(s.split()[0])<16); CNT[k]=CNT.get(k,0)+1
threading.Thread(target=loop,daemon=True).start()
def ask(p):
    body=json.dumps({"model":"qwen3.8-flash-next-iq3_s","max_tokens":700,"seed":7,"stream":True,"messages":[{"role":"user","content":p}]}).encode()
    R={};first=last=None;n=0;t0=time.time()
    with urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/v1/chat/completions",body,{"Content-Type":"application/json"}),timeout=900) as r:
        for raw in r:
            if not raw.startswith(b'data: ') or raw.startswith(b'data: [DONE]'): continue
            try: ch=json.loads(raw[6:]).get('choices') or []
            except Exception: continue
            if ch and any(ch[0].get('delta',{}).get(x) for x in ('content','reasoning_content','reasoning')):
                now=time.time(); first=first or now; last=now; n+=1; R[int(now)]=R.get(int(now),0)+1
    return R,first,last,n,first-t0
ask("Say hi.")
with open(tsv,'a') as out:
    for rnd in (1,2,3):
        for name,p in (('code',CODE),('prose',PROSE),('agent',LONG)):
            R,a,b,n,ttft=ask(p); time.sleep(0.6)
            secs=list(range(int(a)+1,int(b)))
            th=[k for k in secs if F.get(k,9999)<=600]
            st=[k for k in secs if k not in th and LOW.get(k,0)*2>CNT.get(k,1)]
            cl=[k for k in secs if k not in th and k not in st]; ct=sum(R.get(k,0) for k in cl); g=b-a
            row=[start,eng,rnd,name,n,f'{ttft:.1f}',f'{g:.1f}',f'{n/g:.1f}',len(th),len(st),ct,len(cl),f'{ct/len(cl):.1f}' if cl else '0',max([T.get(k,0) for k in secs] or [0])]
            out.write('\t'.join(map(str,row))+'\n'); out.flush()
            print(f'    r{rnd} {name:5} {n/g:5.1f} t/s  {g:5.1f}s  ttft {ttft:4.1f}s  throttled {len(th):3d}s  stuck {len(st):3d}s  clean {row[12]} t/s  max {row[13]}C',flush=True)
            if len(st)>=max(10,len(secs)/2):
                print('LINK STUCK below Gen 4 with the CPU not throttled: aborting',flush=True); stop.set(); sys.exit(3)
stop.set()
EOF
    rc=$?
    (( rc == 0 )) || { say "start $i: stopped with code $rc"; exit $rc; }
done
$STRATA launch --stop </dev/null >/dev/null 2>&1
say "# done; table: $TSV"
python3 -I - "$TSV" <<'EOF'
import csv,statistics as st,sys
rows=list(csv.DictReader(open(sys.argv[1]),delimiter="\t"))
f=lambda r,k: sum(float(x[k]) for x in r)
print("engine   n   overall t/s   clean t/s   throttled   stuck   clean t/s (code, prose, agent)   fresh agent TTFT")
for e in dict.fromkeys(x["engine"] for x in rows):
    r=[x for x in rows if x["engine"]==e]
    by=[(lambda q:f(q,"clean_tokens")/max(f(q,"clean_s"),1))([x for x in r if x["prompt"]==p]) for p in ("code","prose","agent")]
    tt=st.median(float(x["ttft_s"]) for x in r if x["prompt"]=="agent" and x["round"]=="1")
    print(f'{e:7} {len(r):3d}   {f(r,"tokens")/f(r,"gen_s"):10.1f}   {f(r,"clean_tokens")/max(f(r,"clean_s"),1):9.1f}   {100*f(r,"throttled_s")/f(r,"gen_s"):8.0f}%   {100*f(r,"stuck_s")/f(r,"gen_s"):4.0f}%   '+", ".join(f"{v:.1f}" for v in by)+f'   {tt:.1f}s')
print("per start: "+"  ".join(f'{s}:{[x for x in rows if x["start"]==s][0]["engine"]}={f([x for x in rows if x["start"]==s],"clean_tokens")/max(f([x for x in rows if x["start"]==s],"clean_s"),1):.1f}' for s in dict.fromkeys(x["start"] for x in rows)))
EOF
