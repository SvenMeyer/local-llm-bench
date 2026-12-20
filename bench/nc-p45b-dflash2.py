#!/usr/bin/env python3
"""Lossless Speed Lab Part B:
  1. DFlash2-Q8 exact speculative drafting (TensorFold/NemoChonk-Nano-95B-A7B-DFlash2 + STRATA_NC_DF2_Q8=1)
     with SHA-256 greedy bit-exact parity check vs Base across prose, coding, and code-edit prompts.
  2. DFlash2-Q8 5-minute sustained thermal check (if DFlash2-Q8 loads and beats Base).
  3. True ~124k-token long-context needle-in-a-haystack verification.
"""
import glob, hashlib, json, os, re, shutil, subprocess, sys, threading, time, urllib.request

NC = os.path.expanduser('~/DEV/AI/engines/Strata-nemochonk/build-nemochonk/strata-nemochonk')
MODEL = sorted(glob.glob(os.path.expanduser(
    '~/.cache/huggingface/hub/models--unsloth--NemoChonk-Nano-95B-A7B-Preview-GGUF/snapshots/*/UD-Q4_K_XL/*-00001-of-00002.gguf'
)))[0]
DF2_DIR = sorted(glob.glob(os.path.expanduser(
    '~/.cache/huggingface/hub/models--TensorFold--NemoChonk-Nano-95B-A7B-DFlash2/snapshots/*'
)))[0]
EPROF = os.path.expanduser('~/DEV/AI/local-llm-bench/profiles/nemochonk-nano-95b-eprof.bin')
OUT_DIR = os.path.expanduser('~/DEV/AI/local-llm-bench/runs/p45b-dflash2')
os.makedirs(OUT_DIR, exist_ok=True)

def rf(p):
    try: return open(p).read().strip()
    except OSError: return None
def num(p, div=1.0):
    v = rf(p)
    return int(v) / div if v and v.lstrip('-').isdigit() else None

SEN6_PATH = next((z + '/temp' for z in sorted(glob.glob('/sys/class/thermal/thermal_zone*')) if rf(z + '/type') == 'SEN6'), None)
PKG_PATH = next((d + '/temp1_input' for d in sorted(glob.glob('/sys/class/hwmon/hwmon*')) if rf(d + '/name') == 'coretemp'), None)

def read_temps():
    return num(SEN6_PATH, 1000.0), num(PKG_PATH, 1000.0)

def cooldown():
    t0 = time.time()
    while True:
        s6, pk = read_temps()
        if s6 <= 56.0 and pk <= 62.0:
            return round(time.time() - t0, 1), s6, pk
        time.sleep(5)

class Telemetry:
    def __init__(self, out_jsonl):
        self.out_jsonl = out_jsonl
        self.stop = threading.Event()
        self.samples = []; self.gpu = {}
    def start(self):
        q = 'power.draw,clocks.gr,temperature.gpu,utilization.gpu,memory.used,memory.free'
        self.nv = subprocess.Popen(['nvidia-smi', f'--query-gpu={q}', '--format=csv,noheader,nounits', '-lms', '1000'],
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        def gl():
            for l in self.nv.stdout:
                f = [x.strip() for x in l.split(',')]
                if len(f) >= 6:
                    try: self.gpu.update(gw=float(f[0]), gclk=float(f[1]), gc=float(f[2]), gu=float(f[3]), vused=float(f[4]), vfree=float(f[5]))
                    except ValueError: pass
        def sl():
            while not self.stop.is_set():
                s6, pk = read_temps()
                pf = [num(f'/sys/devices/system/cpu/cpu{c}/cpufreq/scaling_cur_freq', 1000.0) or 0.0 for c in (0,2,4,6,8,10)]
                self.samples.append({'t': round(time.time(), 1), 'sen6': s6, 'cpu': pk, 'pmax': round(max(pf), 1), **self.gpu})
                self.stop.wait(1.0)
        threading.Thread(target=gl, daemon=True).start()
        time.sleep(0.5)
        self.ts = threading.Thread(target=sl, daemon=True); self.ts.start()
    def finish(self):
        self.stop.set(); self.ts.join(timeout=2)
        try: self.nv.kill(); self.nv.wait(timeout=2)
        except Exception: pass
        with open(self.out_jsonl, 'w') as f:
            for s in self.samples: f.write(json.dumps(s) + '\n')
        s6s = [s['sen6'] for s in self.samples if s.get('sen6') is not None]
        act_w = [s['gw'] for s in self.samples if (s.get('gu') or 0) >= 10 or (s.get('gw') or 0) >= 15.0]
        vfree = [s['vfree'] for s in self.samples if s.get('vfree') is not None]
        vused = [s['vused'] for s in self.samples if s.get('vused') is not None]
        cpu_brk = sum(1 for s in self.samples if (s.get('pmax') or 9999) <= 600)
        return {
            'n_s': len(self.samples),
            'sen6': f"{s6s[0]:.1f}->{max(s6s):.1f}->{s6s[-1]:.1f}" if s6s else None,
            'gpu_w_act': round(sum(act_w)/len(act_w), 1) if act_w else None,
            'vram_max': round(max(vused), 0) if vused else None,
            'vram_free_min': round(min(vfree), 0) if vfree else None,
            'cpu_brk_s': cpu_brk,
        }

def start_server(tag, extra_args, extra_env, chunk=1024, reserve=0.30, thr=14, ctx=131072):
    tmp_ep = f'/tmp/nc-p45b-{tag}.eprof'
    shutil.copy2(EPROF, tmp_ep)
    log_p = os.path.join(OUT_DIR, f'srv-{tag}.log')
    lf = open(log_p, 'w')
    env = os.environ.copy()
    env['STRATA_PCIE_COLD_PREFILL'] = '1'
    env.update(extra_env)
    cmd = [
        NC, '--model', MODEL, '--port', '8099', '--host', '127.0.0.1',
        '--served-model-name', 'nemochonk-nano-95b-udq4kxl',
        '--ctx', str(ctx), '--kv', 'q8_0', '--elastic', '1', '--kv-init', '4096',
        '--vram-reserve-gb', str(reserve), '--cpu-threads', str(thr), '--chunk', str(chunk),
        '--cuda-graph', '1', '--temp', '1.0', '--top-p', '1.0', '--min-p', '0.005', '--top-k', '0',
        '--expert-profile', tmp_ep,
    ] + extra_args
    p = subprocess.Popen(cmd, env=env, stdout=lf, stderr=subprocess.STDOUT)
    for _ in range(90):
        if p.poll() is not None:
            lf.close()
            return None, None, tmp_ep, open(log_p).read()
        try:
            with urllib.request.urlopen('http://127.0.0.1:8099/health', timeout=2) as r:
                if b'"ok"' in r.read():
                    return p, lf, tmp_ep, log_p
        except Exception: pass
        time.sleep(1)
    p.kill(); lf.close()
    return None, None, tmp_ep, "TIMEOUT waiting for /health"

def stop_server(p, lf, tmp_ep):
    if p:
        p.terminate()
        try: p.wait(timeout=15)
        except Exception: p.kill(); p.wait(timeout=5)
    if lf: lf.close()
    if tmp_ep and os.path.exists(tmp_ep): os.remove(tmp_ep)

def chat(prompt, max_tokens=512, reasoning_effort='none', temp=0.0):
    body = {
        'model': 'nemochonk-nano-95b-udq4kxl',
        'messages': [{'role': 'user', 'content': prompt}],
        'max_tokens': max_tokens, 'temperature': temp,
        'top_p': 1.0, 'min_p': 0.005, 'top_k': 0, 'seed': 42,
        'reasoning_effort': reasoning_effort,
    }
    req = urllib.request.Request('http://127.0.0.1:8099/v1/chat/completions',
                                 json.dumps(body).encode(), {'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=900) as r:
        d = json.loads(r.read().decode('utf-8'))
    tm = d.get('timings', {})
    msg = d['choices'][0]['message']
    txt = (msg.get('reasoning_content') or '') + '||' + (msg.get('content') or '')
    return {
        'prompt_n': tm.get('prompt_n', d.get('usage', {}).get('prompt_tokens')),
        'pp_tps': round(tm.get('prompt_per_second', 0), 2),
        'gen_n': tm.get('predicted_n', d.get('usage', {}).get('completion_tokens')),
        'tg_tps': round(tm.get('predicted_per_second', 0), 2),
        'hit_pct': round(tm.get('vram_hit_pct', 0), 1),
        'mtp_pct': round(tm.get('mtp_accept_pct', 0), 1),
        'sha': hashlib.sha256(txt.encode()).hexdigest()[:12],
        'len': len(txt),
        'content_head': (msg.get('content') or '')[:200],
    }

BK = os.path.expanduser('~/DEV/AI/engines/BenchKit/src/benchkit/')
JOBS_PY = open(BK + 'jobs.py').read()[:6000]
CODE_NEW = "Write a Python function parse_iso8601_duration(s) that turns strings like 'P3DT4H5M6.5S' or 'PT0.25S' into seconds as a float. Reject invalid input with ValueError. Then write pytest tests for it."
PROSE = "Explain to a new backend engineer how a hash map handles collisions, why the load factor matters, and when you would pick open addressing over separate chaining. Use one small worked example."
CODE_EDIT = "Below is a Python module. Rewrite the ENTIRE file verbatim, making ONLY one change: add a docstring and input validation for negative `total` in `parse_slice`. Output the complete updated file.\n\n```python\n" + JOBS_PY + "\n```"

arms = [
    ('base_c1024',       [], {}, 1024, 0.30),
    ('lookup3_c1024',    ['--lookup', '3', '--lookup-max-t', '5'], {}, 1024, 0.30),
    ('df2_q8_d5_c512',   ['--dflash2', DF2_DIR, '--mtp-depth', '5'], {'STRATA_NC_DF2_Q8': '1', 'STRATA_NC_DF2_ADAPT': '1'}, 512, 0.30),
    ('df2_q8_d5_c1024',  ['--dflash2', DF2_DIR, '--mtp-depth', '5'], {'STRATA_NC_DF2_Q8': '1', 'STRATA_NC_DF2_ADAPT': '1'}, 1024, 0.30),
    ('df2_q8_d5_lk3_c512', ['--dflash2', DF2_DIR, '--mtp-depth', '5', '--lookup', '3', '--lookup-max-t', '5'], {'STRATA_NC_DF2_Q8': '1', 'STRATA_NC_DF2_ADAPT': '1'}, 512, 0.30),
    ('df2_q8_d3_c512',   ['--dflash2', DF2_DIR, '--mtp-depth', '3'], {'STRATA_NC_DF2_Q8': '1', 'STRATA_NC_DF2_ADAPT': '1'}, 512, 0.30),
]

all_res = {}
base_shas = {}
best_df2 = None

for tag, xargs, xenv, chk, resv in arms:
    cs, s6, cp = cooldown()
    print(f"\n=== ARM {tag} (cooled {cs}s: SEN6={s6:.1f}C CPU={cp:.1f}C) ===", flush=True)
    tel = Telemetry(os.path.join(OUT_DIR, f'{tag}.jsonl'))
    tel.start()
    p, lf, ep, log_info = start_server(tag, xargs, xenv, chunk=chk, reserve=resv)
    if p is None:
        tsum = tel.finish()
        print(f"  FAILED TO START: {log_info[-400:]}", flush=True)
        all_res[tag] = {'error': log_info[-400:], 'telemetry': tsum}
        if ep and os.path.exists(ep): os.remove(ep)
        continue
    try:
        r_code = chat(CODE_NEW, max_tokens=512, reasoning_effort='none', temp=0.0)
        r_prose = chat(PROSE, max_tokens=512, reasoning_effort='none', temp=0.0)
        r_edit = chat(CODE_EDIT, max_tokens=768, reasoning_effort='none', temp=0.0)
    except Exception as e:
        r_code = {'error': str(e)}; r_prose = {}; r_edit = {}
    finally:
        stop_server(p, lf, ep)
    tsum = tel.finish()
    srv_txt = open(log_info).read() if isinstance(log_info, str) and os.path.exists(log_info) else ""
    sl_m = re.search(r'Total VRAM experts:\s*(\d+)/(\d+)', srv_txt)
    df2_m = re.search(r'Loaded DFlash2 drafter.*', srv_txt)
    slots = int(sl_m.group(1)) if sl_m else None

    if tag == 'base_c1024' and 'sha' in r_code:
        base_shas = {'code': r_code['sha'], 'prose': r_prose['sha'], 'edit': r_edit['sha']}
    parity = {
        'code': (r_code.get('sha') == base_shas.get('code')) if base_shas else None,
        'prose': (r_prose.get('sha') == base_shas.get('prose')) if base_shas else None,
        'edit': (r_edit.get('sha') == base_shas.get('edit')) if base_shas else None,
    }
    all_res[tag] = {
        'slots': slots, 'df2_info': df2_m.group(0) if df2_m else None,
        'code': r_code, 'prose': r_prose, 'edit': r_edit,
        'parity': parity, 'telemetry': tsum
    }
    print(f"  slots={slots} | {df2_m.group(0) if df2_m else 'no-df2'}", flush=True)
    print(f"  code:  tg={r_code.get('tg_tps')} hit={r_code.get('hit_pct')}% acc={r_code.get('mtp_pct')}% sha={r_code.get('sha')} parity={parity['code']}", flush=True)
    print(f"  prose: tg={r_prose.get('tg_tps')} hit={r_prose.get('hit_pct')}% acc={r_prose.get('mtp_pct')}% sha={r_prose.get('sha')} parity={parity['prose']}", flush=True)
    print(f"  edit:  tg={r_edit.get('tg_tps')} pp={r_edit.get('pp_tps')} hit={r_edit.get('hit_pct')}% acc={r_edit.get('mtp_pct')}% sha={r_edit.get('sha')} parity={parity['edit']}", flush=True)
    print(f"  tel:   {tsum}", flush=True)
    if tag.startswith('df2_') and r_code.get('tg_tps'):
        avg_tg = (r_code['tg_tps'] + r_prose['tg_tps'] + r_edit['tg_tps']) / 3.0
        if best_df2 is None or avg_tg > best_df2[0]:
            best_df2 = (avg_tg, tag, xargs, xenv, chk)

# PART 2: If DFlash2-Q8 succeeded and beat base, run a 5-min sustained check on the winning DFlash2 arm!
if best_df2:
    _, btag, bxargs, bxenv, bchk = best_df2
    cs, s6, cp = cooldown()
    print(f"\n=== PART 2: SUSTAINED 5-MIN ON {btag} (cooled {cs}s: SEN6={s6:.1f}C CPU={cp:.1f}C) ===", flush=True)
    tel = Telemetry(os.path.join(OUT_DIR, f'sust5m-{btag}.jsonl'))
    tel.start()
    p, lf, ep, log_info = start_server(f'sust5m-{btag}', bxargs, bxenv, chunk=bchk, reserve=0.30)
    turns = []
    if p is not None:
        try:
            t0 = time.time(); idx = 0
            while time.time() - t0 < 300:
                idx += 1
                pr = CODE_EDIT if (idx % 2 == 1) else (f"Turn {idx}: " + CODE_NEW)
                r = chat(pr, max_tokens=512, reasoning_effort='high', temp=1.0)
                s6n, pkn = read_temps()
                r['sen6'] = s6n; r['cpu'] = pkn; r['elapsed_s'] = round(time.time()-t0, 1)
                turns.append(r)
                print(f"  turn {idx} ({r['elapsed_s']}s): pp={r['pp_tps']} tg={r['tg_tps']} acc={r['mtp_pct']}% hit={r['hit_pct']}% SEN6={s6n:.1f}C", flush=True)
        finally:
            stop_server(p, lf, ep)
    tsum = tel.finish()
    all_res['sustained_df2'] = {'arm': btag, 'turns': turns, 'telemetry': tsum}
    print(f"  SUSTAINED {btag}: {len(turns)} turns, mean_tg={round(sum(t['tg_tps'] for t in turns)/max(len(turns),1),2)} | {tsum}", flush=True)

# PART 3: True ~124k-token needle-in-a-haystack verification
cs, s6, cp = cooldown()
print(f"\n=== PART 3: TRUE ~124k CONTEXT VERIFICATION (cooled {cs}s: SEN6={s6:.1f}C CPU={cp:.1f}C) ===", flush=True)
FILLER = (
    "Module architecture notes: each distributed storage shard maintains an independent write-ahead log, "
    "a monotonic epoch counter, a bounded compaction queue, and checksummed block descriptors. "
    "Workers validate CRC32C digests prior to merging segment files and report latency histograms every ten seconds.\n"
)
NEEDLE = "DELTA-COBALT-88241-ZENITH"
# Phase 2D showed ~5.54 chars/tok for this exact filler -> for 124,000 tokens need ~687,000 chars!
half_chars = 340000
reps = half_chars // len(FILLER)
prompt_124k = (
    "Read the following technical log carefully. Somewhere inside is a single SECRET_RECOVERY_KEY.\n\n"
    + (FILLER * reps)
    + f"\nIMPORTANT RECORD: The SECRET_RECOVERY_KEY for this archive is {NEEDLE}.\n\n"
    + (FILLER * reps)
    + "\nQuestion: What is the exact SECRET_RECOVERY_KEY stated in the archive above? Reply with the exact key and a 100-word summary."
)
tel = Telemetry(os.path.join(OUT_DIR, 'ctx_124k.jsonl'))
tel.start()
p, lf, ep, log_info = start_server('ctx_124k', ['--lookup', '3', '--lookup-max-t', '5'], {}, chunk=1024, reserve=0.35, ctx=131072)
try:
    r124 = chat(prompt_124k, max_tokens=200, reasoning_effort='none', temp=0.0)
    r124['recalled'] = (NEEDLE in r124['content_head'])
except Exception as e:
    r124 = {'error': str(e), 'recalled': False}
finally:
    stop_server(p, lf, ep)
tsum = tel.finish()
all_res['ctx_124k'] = {'result': r124, 'telemetry': tsum}
print(f"  ctx_124k: prompt_n={r124.get('prompt_n')} pp={r124.get('pp_tps')} tg={r124.get('tg_tps')} "
      f"hit={r124.get('hit_pct')}% recalled={r124.get('recalled')} | {tsum}", flush=True)

json.dump(all_res, open(os.path.join(OUT_DIR, 'results.json'), 'w'), indent=2)
print("\n=== PHASE 4.5B DONE ===", flush=True)
