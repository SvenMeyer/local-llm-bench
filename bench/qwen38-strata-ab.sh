#!/usr/bin/env bash
# Generic Strata thermal-controlled ABBA benchmark for Qwen3.8-Flash-Next (125B GSQ-RCO IQ3_XXS).
# Arms file format (pipe-separated):
#   name | prefill | workers | spec | draft_conf | extra_flags | engine_env
# Per arm: qwen38-flash-next-strata-serve.sh, temp-0 greedy probe, strata-throttle-trace (code/prose/agent x ROUNDS,
# 1s GPU/CPU samples), engine log parsing (slots, free VRAM, hit%, agent PP, drafts accepted).
# Usage: ARMS_FILE=arms.txt [ROUNDS=2] [PASSES=2] [WARMUP=0] ./bench/qwen38-strata-ab.sh
set -uo pipefail
ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
cd "$ROOT"
mkdir -p "$ROOT/runs"
ROUNDS=${ROUNDS:-2}; PASSES=${PASSES:-2}; WARMUP=${WARMUP:-0}
ARMS_FILE=${ARMS_FILE:?set ARMS_FILE}
ARMS=${ARMS:-$(awk -F'|' '!/^ *#/ && NF>=5 {gsub(/ /,"",$1); printf "%s ", $1}' "$ARMS_FILE")}
row() { awk -F'|' -v n="$1" '{k=$1; gsub(/ /,"",k)} k==n {print; exit}' "$ARMS_FILE"; }
start_arm() {
  local r pf wk sp dc xf ev; r=$(row "$1"); [[ -z "$r" ]] && { echo "no arm $1 in $ARMS_FILE"; return 1; }
  IFS='|' read -r _ pf wk sp dc xf ev <<< "$r"
  pf=$(echo $pf); wk=$(echo $wk); sp=$(echo $sp); dc=$(echo $dc); xf=$(echo $xf); ev=$(echo $ev)
  local prof="" kvres="" ctx="" extra_clean=""
  for tok in $xf; do
    if [[ $tok == PROF=* ]]; then prof=${tok#PROF=}
    elif [[ $tok == KV_RES=* ]]; then kvres=${tok#KV_RES=}
    elif [[ $tok == CTX=* ]]; then ctx=${tok#CTX=}
    else extra_clean+="$tok "; fi
  done
  local df2=/home/sum/.cache/huggingface/dflash2
  local base_extra="--draft dflash2 --draft-model $df2/qwen3.8-flash-next-dflash2.q4_0-selq4.pack --draft-fallback none --mtp-draft-vocab $df2/draft_vocab.bin --spec $sp --draft-conf $dc --kv-resident ${kvres:-16384} $extra_clean"
  (
    [[ -n "$prof" ]] && export PROF="$prof" || unset PROF
    LOG=$2 PREFILL=${pf:-auto} WORKERS=${wk:-5} SPEC=$sp DRAFT_CONF=$dc KV_RES=${kvres:-16384} CTX=${ctx:-65536} \
      EXTRA="$base_extra" ENGINE_ENV="$ev" \
      "$ROOT/launchers/qwen38-flash-next-strata-serve.sh"
  )
}
TS=$(date +%Y%m%d-%H%M); D=runs/qwen38-strata-ab-$TS.d; OUT=runs/qwen38-strata-ab-$TS.txt; mkdir -p "$D"
export TRACE_MODEL=qwen3.8-flash-next-iq3_xxs TRACE_ROUNDS=$ROUNDS
say() { echo "[$(date +%H:%M:%S)] $*" | tee -a "$OUT"; }
cpu_t() { sensors 2>/dev/null | awk '/Package id 0/{gsub(/[+°C]/,"",$4); print int($4)}'; }
sen6() { for z in /sys/class/thermal/thermal_zone*; do [[ $(cat "$z/type" 2>/dev/null) == SEN6 ]] && echo $(( $(cat "$z/temp")/1000 )) && return; done; echo 0; }
cool() { for i in $(seq 1 40); do [[ $(cpu_t) -lt 65 && $(sen6) -le 58 ]] && break; sleep 15; done; }
btop_on() { BT=$(mktemp -d); mkdir -p "$BT/btop"
  printf 'update_ms = 1000\nshown_boxes = "cpu"\nshow_cpu_watts = True\nshow_gpu_info = "Off"\n' > "$BT/btop/btop.conf"
  tmux -L strata-probe kill-server 2>/dev/null; tmux -L strata-probe new-session -d -x 170 -y 34 "env XDG_CONFIG_HOME=$BT btop"; sleep 2; }
btop_off() { tmux -L strata-probe kill-server 2>/dev/null; rm -rf "${BT:-/nonexistent}"; }
greedy() {
  curl -s -m 600 localhost:8099/v1/chat/completions -H 'Content-Type: application/json' \
    -d '{"model":"x","temperature":0,"max_tokens":400,"messages":[{"role":"user","content":"Write a Python function that merges overlapping intervals in a list of [start, end] pairs. Code only."}]}' \
  | python3 -I -c 'import json,sys,hashlib; m=json.load(sys.stdin)["choices"][0]["message"]; t=(m.get("reasoning_content") or m.get("reasoning") or "")+"|"+(m.get("content") or ""); print(hashlib.sha256(t.encode()).hexdigest()[:12], len(t))' 2>&1
}
run_arm() {
  local arm=$1 p=$2 tag=$1-p$2
  cool; say "## $tag  [$(row "$arm" | tr -s ' ')]  cpu=$(cpu_t)C sen6=$(sen6)C"
  if ! start_arm "$arm" "$D/serve-$tag.log" > "$D/start-$tag.txt" 2>&1; then
    say "  START/SMOKE FAILED: $(tail -3 "$D/start-$tag.txt" | tr '\n' ' ')"; echo "$arm $p FAIL" >> "$D/arms.txt"; return; fi
  say "  $(tail -1 "$D/start-$tag.txt")"
  local g; g=$(greedy); say "  greedy: $g"
  local mark; mark=$(wc -l < "$D/serve-$tag.log.engine")
  btop_on
  python3 -I "$ROOT/bench/strata-throttle-trace.py" "$tag" "$(pgrep -x strata-host | head -1)" "$D/trace-$tag.jsonl" 2>&1 | sed 's/^/  /' | tee -a "$OUT"
  btop_off
  echo "$arm $p OK $mark $g" >> "$D/arms.txt"
}
say "# Qwen3.8-Flash-Next Strata A/B ($ARMS_FILE)  arms='$ARMS' rounds=$ROUNDS passes=$PASSES  $(nvidia-smi --query-gpu=name,driver_version --format=csv,noheader)"
if [[ "$WARMUP" -ge 1 ]]; then
  for w in $(seq 1 "$WARMUP"); do say "## warm-up $w (discarded)"; run_arm "${ARMS%% *}" 0; done
  sed -i '/^[^ ]* 0 /d' "$D/arms.txt"
fi
for p in $(seq 1 "$PASSES"); do
  list=$ARMS; (( p % 2 == 0 )) && list=$(echo "$ARMS" | tr ' ' '\n' | tac | tr '\n' ' ')
  for a in $list; do run_arm "$a" "$p"; done
done
"$ROOT/launchers/qwen38-flash-next-strata-serve.sh" stop >/dev/null 2>&1
python3 -I - "$D" <<'EOF' | tee -a "$OUT"
import json,re,sys,statistics as st
D=sys.argv[1]; rows={}
for l in open(f'{D}/arms.txt'):
    f=l.split()
    if len(f)<3 or f[2]!='OK':
        rows.setdefault(f[0],{'fail':0}); rows[f[0]]['fail']=rows[f[0]].get('fail',0)+1; continue
    arm,p,mark,gh=f[0],f[1],int(f[3]),f[4]
    R=rows.setdefault(arm,{})
    for k,v in (('req',[]),('acc',[0,0]),('gu',[]),('gw',[]),('eng',[]),('brk',0),('gh',set()),('eg',[]),('pp',[]),('hit',[]),('slots',[]),('free',[])): R.setdefault(k,v)
    R['gh'].add(gh)
    tr=[json.loads(x) for x in open(f'{D}/trace-{arm}-p{p}.jsonl')]
    S={s['t']:s for s in tr if s['type']=='s'}
    for q in (x for x in tr if x['type']=='req'):
        secs=[S[k] for k in range(int(q['first'])+1,int(q['last'])) if k in S]
        brk=sum((s.get('pmax') or 9999)<=600 or (s.get('gclk') or 9999)<=400 for s in secs)
        R['brk']+=brk>0
        if brk==0: R['req'].append((q['prompt'],q['n']/(q['last']-q['first'])))
        R['gu']+=[s['gu'] for s in secs if 'gu' in s]; R['gw']+=[s['gw'] for s in secs if 'gw' in s]; R['eng']+=[s['engine'] for s in secs if 'engine' in s]
    full=open(f'{D}/serve-{arm}-p{p}.log.engine').read()
    ms=re.search(r'expert cache (\d+) slots',full)
    if ms: R['slots'].append(int(ms[1]))
    mf=re.search(r'(\d+) MiB of the card.s memory are free',full)
    if mf: R['free'].append(int(mf[1]))
    eng=full.split('\n')[mark:]
    gen=[l for l in eng if 'generated in' in l][1:]
    for l in gen:
        m=re.search(r'drafts accepted (\d+) of (\d+)',l)
        if m: R['acc'][0]+=int(m[1]); R['acc'][1]+=int(m[2])
        m=re.search(r'(\d+) generated in (\d+) ms',l)
        if m: R['eg'].append(int(m[1])/int(m[2])*1000)
        mp=re.search(r'prompt (\d+) tokens = 0 reused \+ \d+ read in \d+ ms \(([\d.]+) tok/s\)',l)
        if mp and int(mp[1])>4000: R['pp'].append(float(mp[2]))
    for l in eng:
        mh=re.search(r'decode expert cache hit rate: ([\d.]+)%',l)
        if mh: R['hit'].append(float(mh[1]))
mean=lambda x: st.mean(x) if x else float('nan')
print(f"\n{'arm':14} {'slots':>5} {'freeM':>5} {'med':>6} {'mean':>6} {'code':>6} {'prose':>6} {'agent':>6} {'agPP':>6} {'hit%':>6} {'MTP%':>6} {'GPU W':>6} {'CPUc':>5} {'brk':>3} {'n':>3}  greedy")
best=None
for arm,R in rows.items():
    if 'req' not in R: print(f"{arm:14} FAILED x{R.get('fail')}"); continue
    v=[t for _,t in R['req']]; pm=lambda n: mean([t for k,t in R['req'] if k==n])
    med=st.median(v) if v else float('nan'); a=R['acc']
    sl=R['slots'][0] if R['slots'] else 0; fr=min(R['free']) if R['free'] else 0
    print(f"{arm:14} {sl:5d} {fr:5d} {med:6.1f} {mean(v):6.1f} {pm('code'):6.1f} {pm('prose'):6.1f} {pm('agent'):6.1f} {mean(R['pp']):6.1f} {mean(R['hit']):5.1f}% {100*a[0]/max(a[1],1):5.1f}% {mean(R['gw']):6.1f} {mean(R['eng']):5.2f} {R['brk']:3d} {len(v):3d}  {','.join(sorted(R['gh']))}")
    if v and (best is None or mean(v)>best[1]): best=(arm,mean(v))
if best: print(f"\nWINNER {best[0]} {best[1]:.1f}")
EOF
say "# done; summary in $OUT"
