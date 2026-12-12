#!/usr/bin/env bash
# Generic Strata A/B for Qwen4-35B-A3B UD-Q4_K_XL (2026-12-08). Arms come from a table (ARMS_FILE), one per line:
#   name | engine (74|76|77|74old) | drafter (old|new|nat|none) | spec | extra engine flags | engine env (K=V ...)
# 74/76 = q4lite 0.1.74 / 0.1.76 engine with the Terminal 0.1.76 server; 74old = 0.1.74 with the v0.2.27 server (production until 2026-12-08).
# Per arm: qwen4-35b-strata-official-serve.sh (64k int8 KV, learned profile), temp-0 probe, strata-throttle-trace (code/prose/agent x ROUNDS,
# 1 s GPU/CPU samples), "drafts accepted" from the engine log. WARMUP=1: a discarded first arm (Dynamic Boost's 44 W start). Before every
# arm: CPU < 65 C and SEN6 <= 58 C (the firmware brake). PASSES passes, every second one reversed. Then AGENT=1: agent suite for the winner
# (+ BASE arm unless AGENT_BASE=0). Usage: ARMS_FILE=arms.txt [ARMS="a b"] [ROUNDS=2] [PASSES=2] [AGENT=1] [BASE=name] ./qwen4-strata-ab.sh
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
P=/home/sum/.cache/huggingface/packs
declare -A DR=([old]=$P/qwen4-35b-udq4kxl-mtp-rt [new]=$P/qwen4-35b-udq4kxl-mtp-rt-dec7 [nat]=$P/qwen4-35b-udq4kxl-mtp-rt-dec7-native)
ROUNDS=${ROUNDS:-2}; PASSES=${PASSES:-2}; AGENT=${AGENT:-1}
ARMS_FILE=${ARMS_FILE:?set ARMS_FILE}
ARMS=${ARMS:-$(awk -F'|' '!/^ *#/ && NF>=4 {gsub(/ /,"",$1); printf "%s ", $1}' $ARMS_FILE)}
BASE=${BASE:-$(echo $ARMS | cut -d' ' -f1)}
declare -A EX=([74]=/home/sum/Downloads/AI-Runtime/strata-official/q4lite-0.1.74/strata [74old]=/home/sum/Downloads/AI-Runtime/strata-official/q4lite-0.1.74/strata [76]=/home/sum/Downloads/AI-Runtime/strata-official/q4lite-0.1.76/strata [77]=/home/sum/Downloads/AI-Runtime/strata-official/q4lite-0.1.77/strata [next]=/home/sum/Downloads/AI-Runtime/strata-next/build-q4-native/strata)
T76=${SRV_DIR:-/home/sum/.local/share/strata/terminal/0.1.77}   # server for all arms but 74old (0.1.77 since 2026-12-08 evening)
row() { awk -F'|' -v n="$1" '{k=$1; gsub(/ /,"",k)} k==n {print; exit}' $ARMS_FILE; }
start_arm() {  # $1 arm $2 log -> starts the server for this arm
  local r e dr s x v; r=$(row $1); [[ -z "$r" ]] && { echo "no arm $1 in $ARMS_FILE"; return 1; }
  IFS='|' read -r _ e dr s x v <<< "$r"; e=${e// /}; dr=${dr// /}; s=${s// /}; x=$(echo $x); v=$(echo $v)
  if [[ "$e" == 74old ]]; then srv=/home/sum/Downloads/AI-Runtime/strata-main/terminal; tpy=/home/sum/.local/share/strata/terminal/0.1.52/python/bin/python3.12
  else srv=$T76; tpy=$T76/python/bin/python3.12; fi
  local pf=auto op="" ctx="" ev=""; for kv in $v; do
    if [[ $kv == PREFILL=* ]]; then pf=${kv#PREFILL=}
    elif [[ $kv == OP=* ]]; then op=${kv#OP=}
    elif [[ $kv == CTX=* ]]; then ctx=${kv#CTX=}
    else ev+="$kv "; fi
  done   # PREFILL=N / OP=DIR / CTX=N in the env column
  LOG=$2 EXE=${EX[$e]} SRV=$srv TPY=$tpy OP="$op" CTX="${ctx:-65536}" MTPRT=${DR[$dr]:-${DR[nat]}} SPEC=$s EXTRA="$x" ENGINE_ENV="$ev" PREFILL=$pf NOMTP=$([[ $dr == none ]] && echo 1 || echo 0) ./qwen4-35b-strata-official-serve.sh
}
TS=$(date +%Y%m%d-%H%M); D=qwen4-strata-ab-$TS.d; OUT=qwen4-strata-ab-$TS.txt; mkdir -p $D
export TRACE_MODEL=qwen4-35b-a3b-udq4kxl-strata TRACE_ROUNDS=$ROUNDS
say() { echo "[$(date +%H:%M:%S)] $*" | tee -a $OUT; }
cpu_t() { sensors 2>/dev/null | awk '/Package id 0/{gsub(/[+°C]/,"",$4); print int($4)}'; }
sen6() { for z in /sys/class/thermal/thermal_zone*; do [[ $(cat $z/type) == SEN6 ]] && echo $(( $(cat $z/temp)/1000 )) && return; done; echo 0; }
cool() { for i in $(seq 1 40); do [[ $(cpu_t) -lt 65 && $(sen6) -le 58 ]] && break; sleep 15; done; }
btop_on() { BT=$(mktemp -d); mkdir -p $BT/btop
  printf 'update_ms = 1000\nshown_boxes = "cpu"\nshow_cpu_watts = True\nshow_gpu_info = "Off"\n' > $BT/btop/btop.conf
  tmux -L strata-probe kill-server 2>/dev/null; tmux -L strata-probe new-session -d -x 170 -y 34 "env XDG_CONFIG_HOME=$BT btop"; sleep 2; }
btop_off() { tmux -L strata-probe kill-server 2>/dev/null; rm -rf "${BT:-/nonexistent}"; }
greedy() {  # temp-0 probe: sha of reasoning+content, so arms can be checked for identical text (verification is exact)
  curl -s -m 600 localhost:8099/v1/chat/completions -H 'Content-Type: application/json' \
    -d '{"model":"x","temperature":0,"max_tokens":400,"messages":[{"role":"user","content":"Write a Python function that merges overlapping intervals in a list of [start, end] pairs. Code only."}]}' \
  | python3 -I -c 'import json,sys,hashlib; m=json.load(sys.stdin)["choices"][0]["message"]; t=(m.get("reasoning_content") or m.get("reasoning") or "")+"|"+(m.get("content") or ""); print(hashlib.sha256(t.encode()).hexdigest()[:12], len(t))' 2>&1
}
run_arm() {  # $1 arm $2 pass
  local arm=$1 p=$2 tag=$1-p$2
  cool; say "## $tag  [$(row $arm | tr -s ' ')]  cpu=$(cpu_t)C sen6=$(sen6)C"
  if ! start_arm $arm $D/serve-$tag.log > $D/start-$tag.txt 2>&1; then
    say "  START/SMOKE FAILED: $(tail -3 $D/start-$tag.txt | tr '\n' ' ')"; echo "$arm $p FAIL" >> $D/arms.txt; return; fi
  say "  $(tail -1 $D/start-$tag.txt)"
  grep -E "draft layer loaded|MTP windows up to" $D/serve-$tag.log.engine | sed 's/^/    /' | tee -a $OUT
  local g; g=$(greedy); say "  greedy: $g"
  local mark; mark=$(wc -l < $D/serve-$tag.log.engine)
  btop_on
  python3 -I strata-throttle-trace.py $tag $(pgrep -x strata-host | head -1) $D/trace-$tag.jsonl 2>&1 | sed 's/^/  /' | tee -a $OUT
  btop_off
  echo "$arm $p OK $mark $g" >> $D/arms.txt
}
say "# Qwen4 Strata A/B ($ARMS_FILE)  arms='$ARMS' rounds=$ROUNDS passes=$PASSES  $(nvidia-smi --query-gpu=name,driver_version --format=csv,noheader)"
if [[ "${WARMUP:-0}" -ge 1 ]]; then for w in $(seq 1 $WARMUP); do say "## warm-up $w (discarded)"; run_arm ${ARMS%% *} 0; done; sed -i '/^[^ ]* 0 /d' $D/arms.txt; fi   # WARMUP=N: N discarded arms (Dynamic Boost lasts ~4.5 min)
for p in $(seq 1 $PASSES); do
  list=$ARMS; (( p % 2 == 0 )) && list=$(echo $ARMS | tr ' ' '\n' | tac | tr '\n' ' ')
  for a in $list; do run_arm $a $p; done
done
./qwen4-35b-strata-official-serve.sh stop >/dev/null 2>&1
python3 -I - $D <<'EOF' | tee -a $OUT
import json,re,sys,statistics as st
D=sys.argv[1]; rows={}
for l in open(f'{D}/arms.txt'):
    f=l.split()
    if f[2]!='OK':
        rows.setdefault(f[0],{'fail':0}); rows[f[0]]['fail']=rows[f[0]].get('fail',0)+1; continue
    arm,p,mark,gh=f[0],f[1],int(f[3]),f[4]
    R=rows.setdefault(arm,{}); 
    for k,v in (('req',[]),('acc',[0,0]),('suf',[0,0]),('gu',[]),('gw',[]),('eng',[]),('brk',0),('gh',set()),('eg',[])): R.setdefault(k,v)
    R['gh'].add(gh)
    tr=[json.loads(x) for x in open(f'{D}/trace-{arm}-p{p}.jsonl')]
    S={s['t']:s for s in tr if s['type']=='s'}
    for q in (x for x in tr if x['type']=='req'):
        secs=[S[k] for k in range(int(q['first'])+1,int(q['last'])) if k in S]
        brk=sum((s.get('pmax') or 9999)<=600 or (s.get('gclk') or 9999)<=400 for s in secs)
        R['brk']+=brk>0
        if brk==0: R['req'].append((q['prompt'],q['n']/(q['last']-q['first'])))
        R.setdefault('mc',[]); R['mc']+=[s['mclk'] for s in secs if 'mclk' in s]; R['gu']+=[s['gu'] for s in secs if 'gu' in s]; R['gw']+=[s['gw'] for s in secs if 'gw' in s]; R['eng']+=[s['engine'] for s in secs if 'engine' in s]
    eng=open(f'{D}/serve-{arm}-p{p}.log.engine').read().split('\n')[mark:]
    gen=[l for l in eng if 'generated in' in l][1:]   # drop the trace's warm-up "Say hi."
    for l in gen:
        m=re.search(r'drafts accepted (\d+) of (\d+)',l)
        if m: R['acc'][0]+=int(m[1]); R['acc'][1]+=int(m[2])
        m=re.search(r'(\d+) generated in (\d+) ms',l)
        if m: R['eg'].append(int(m[1])/int(m[2])*1000)
    for l in eng:
        m=re.search(r'suffix drafts: \d+ windows, (\d+) of (\d+)',l)
        if m: R['suf'][0]+=int(m[1]); R['suf'][1]+=int(m[2])
base=None
mean=lambda x: st.mean(x) if x else float('nan')
print(f"\n{'arm':14} {'t/s med':>7} {'mean':>6} {'code':>6} {'prose':>6} {'agent':>6} {'eng t/s':>7} {'MTP acc':>8} {'sfx acc':>8} {'GPU%':>5} {'GPU W':>6} {'CPU cores':>9} {'braked':>6} {'n':>3} {'memMHz':>6}  greedy")
best=None
for arm,R in rows.items():
    if 'req' not in R: print(f"{arm:14} FAILED x{R.get('fail')}"); continue
    v=[t for _,t in R['req']]; pm=lambda n: mean([t for k,t in R['req'] if k==n])
    med=st.median(v) if v else float('nan'); a=R['acc']; s=R['suf']
    same='same' if base and R['gh']=={base} else ('DIFF '+','.join(sorted(R['gh'])))
    fl=f"  (+{R['fail']} failed starts)" if R.get('fail') else ''
    print(f"{arm:14} {med:7.1f} {mean(v):6.1f} {pm('code'):6.1f} {pm('prose'):6.1f} {pm('agent'):6.1f} {mean(R['eg']):7.1f} {100*a[0]/max(a[1],1):7.1f}% {100*s[0]/max(s[1],1):7.1f}% {mean(R['gu']):5.0f} {mean(R['gw']):6.1f} {mean(R['eng']):9.2f} {R['brk']:6d} {len(v):3d} {mean(R['mc']):6.0f}  {same}{fl}")
    if v and (best is None or med>best[1]): best=(arm,med)
print(f"\nWINNER {best[0]} {best[1]:.1f}")
open(f'{D}/winner','w').write(best[0])
EOF
if [[ "$AGENT" == 1 && -s $D/winner ]]; then
  W=$(cat $D/winner); list=$W; [[ "$W" != "$BASE" && "${AGENT_BASE:-1}" == 1 ]] && list="$W $BASE"
  for arm in $list; do
    cool; say "## agent suite $arm  cpu=$(cpu_t)C sen6=$(sen6)C"
    start_arm $arm $D/serve-agent-$arm.log > $D/start-agent-$arm.txt 2>&1 || { say "  start failed"; continue; }
    L=qwen4-strata-ab-$arm-$TS
    LABEL=$L SEEDS=1 python3 llama-agent-eval.py > llama-agent-eval-$L.log 2>&1 & bp=$!
    ./llama-gpu-power-log.sh llama-agent-eval-$L.log.power $bp & wait $bp
    grep -E ' PASS | FAIL ' llama-agent-eval-$L.log | sed 's/^/  /' | tee -a $OUT
    awk -F'[ ,]+' '{n++; if($5+0>=1700 && $3+0<31) b++} END{printf "  brake signature (SM>=1700 MHz, <31 W) in %d of %d power samples\n", b, n}' llama-agent-eval-$L.log.power | tee -a $OUT
  done
  ./qwen4-35b-strata-official-serve.sh stop >/dev/null 2>&1
  labs=""; for arm in $list; do labs+=" qwen4-strata-ab-$arm-$TS"; done
  python3 llama-agent-eval-summary.py $labs 2>&1 | tail -14 | tee -a $OUT
fi
say "# done; summary in $OUT"
