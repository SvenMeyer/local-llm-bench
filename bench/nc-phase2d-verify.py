#!/usr/bin/env python3
"""Phase 2D verification:
  1. --lookup 0 vs --lookup 3 (real HTTP prose, code-edit, and agent prompts)
  2. 5-minute sustained thermal stability check (checking SEN6 400 MHz brake under continuous load)
  3. Cooled long-context scaling (32k, 64k, 128k needle-in-a-haystack fill + exact recall + decode + VRAM headroom)
"""
import glob, json, os, re, shutil, subprocess, sys, threading, time, urllib.request

NC = os.path.expanduser('~/DEV/AI/engines/Strata-nemochonk/build-nemochonk/strata-nemochonk')
MODEL = sorted(glob.glob(os.path.expanduser(
    '~/.cache/huggingface/hub/models--unsloth--NemoChonk-Nano-95B-A7B-Preview-GGUF/snapshots/*/UD-Q4_K_XL/*-00001-of-00002.gguf'
)))[0]
EPROF = os.path.expanduser('~/DEV/AI/local-llm-bench/profiles/nemochonk-nano-95b-eprof.bin')
OUT_DIR = os.path.expanduser('~/DEV/AI/local-llm-bench/runs/p2d-verify')
os.makedirs(OUT_DIR, exist_ok=True)

def rf(p):
    try: return open(p).read().strip()
    except OSError: return None

def num(p, div=1.0):
    v = rf(p)
    return int(v) / div if v and v.lstrip('-').isdigit() else None

SEN6_PATH = next((z + '/temp' for z in sorted(glob.glob('/sys/class/thermal/thermal_zone*')) if rf(z + '/type') == 'SEN6'), None)
CORETEMP_DIR = next((d for d in sorted(glob.glob('/sys/class/hwmon/hwmon*')) if rf(d + '/name') == 'coretemp'), None)
PKG_PATH = (CORETEMP_DIR + '/temp1_input') if CORETEMP_DIR else None

def read_temps():
    return (num(SEN6_PATH, 1000.0) if SEN6_PATH else 0.0,
            num(PKG_PATH, 1000.0) if PKG_PATH else 0.0)

def cooldown(max_sen6=56.0, max_cpu=62.0, timeout_s=600):
    t0 = time.time()
    while True:
        s6, pk = read_temps()
        if s6 <= max_sen6 and pk <= max_cpu:
            return round(time.time() - t0, 1), s6, pk
        if time.time() - t0 > timeout_s:
            return round(time.time() - t0, 1), s6, pk
        time.sleep(5)

class Telemetry:
    def __init__(self, out_jsonl):
        self.out_jsonl = out_jsonl
        self.stop = threading.Event()
        self.samples = []
        self.gpu = {}
    def start(self):
        q = 'power.draw,clocks.gr,temperature.gpu,utilization.gpu,memory.used,memory.free'
        self.nv = subprocess.Popen(
            ['nvidia-smi', f'--query-gpu={q}', '--format=csv,noheader,nounits', '-lms', '1000'],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True
        )
        def gl():
            for line in self.nv.stdout:
                f = [x.strip() for x in line.split(',')]
                if len(f) >= 6:
                    try:
                        self.gpu.update(gw=float(f[0]), gclk=float(f[1]), gc=float(f[2]),
                                        gu=float(f[3]), vused=float(f[4]), vfree=float(f[5]))
                    except ValueError:
                        pass
        def sl():
            while not self.stop.is_set():
                s6, pk = read_temps()
                pf = [num(f'/sys/devices/system/cpu/cpu{c}/cpufreq/scaling_cur_freq', 1000.0) or 0.0 for c in (0,2,4,6,8,10)]
                self.samples.append({'t': round(time.time(), 2), 'sen6': s6, 'cpu': pk, 'pmax': round(max(pf), 1), **self.gpu})
                self.stop.wait(1.0)
        threading.Thread(target=gl, daemon=True).start()
        time.sleep(0.5)
        self.ts = threading.Thread(target=sl, daemon=True)
        self.ts.start()
    def finish(self):
        self.stop.set()
        self.ts.join(timeout=2)
        try: self.nv.kill(); self.nv.wait(timeout=2)
        except Exception: pass
        with open(self.out_jsonl, 'w') as f:
            for s in self.samples: f.write(json.dumps(s) + '\n')
        s6s = [s['sen6'] for s in self.samples if s.get('sen6') is not None]
        cpus = [s['cpu'] for s in self.samples if s.get('cpu') is not None]
        act_w = [s['gw'] for s in self.samples if (s.get('gu') or 0) >= 10 or (s.get('gw') or 0) >= 15.0]
        vfree = [s['vfree'] for s in self.samples if s.get('vfree') is not None]
        vused = [s['vused'] for s in self.samples if s.get('vused') is not None]
        cpu_brk = sum(1 for s in self.samples if (s.get('pmax') or 9999) <= 600)
        gpu_brk = sum(1 for s in self.samples if (s.get('gu') or 0) >= 20 and (s.get('gw') or 999) < 21.0)
        return {
            'n_s': len(self.samples),
            'sen6': f"{s6s[0]:.1f}->{max(s6s):.1f}->{s6s[-1]:.1f}" if s6s else None,
            'cpu': f"{cpus[0]:.0f}->{max(cpus):.0f}" if cpus else None,
            'gpu_w_act': round(sum(act_w)/len(act_w), 1) if act_w else None,
            'vram_max': round(max(vused), 0) if vused else None,
            'vram_free_min': round(min(vfree), 0) if vfree else None,
            'cpu_brk_s': cpu_brk, 'gpu_brk_s': gpu_brk,
        }

def start_server(tag, extra_args=None, thr=14, chunk=1024, reserve=0.30, ctx=131072):
    tmp_ep = f'/tmp/nc-p2d-{tag}.eprof'
    shutil.copy2(EPROF, tmp_ep)
    cmd = [
        NC, '--model', MODEL, '--port', '8099', '--host', '127.0.0.1',
        '--served-model-name', 'nemochonk-nano-95b-udq4kxl',
        '--ctx', str(ctx), '--kv', 'q8_0', '--elastic', '1', '--kv-init', '4096',
        '--vram-reserve-gb', str(reserve), '--cpu-threads', str(thr), '--chunk', str(chunk),
        '--cuda-graph', '1', '--expert-profile', tmp_ep,
    ] + (extra_args or [])
    env = os.environ.copy()
    env['STRATA_PCIE_COLD_PREFILL'] = '1'
    log_f = open(os.path.join(OUT_DIR, f'srv-{tag}.log'), 'w')
    p = subprocess.Popen(cmd, env=env, stdout=log_f, stderr=subprocess.STDOUT)
    for _ in range(90):
        if p.poll() is not None:
            log_f.close()
            raise RuntimeError(f"Server {tag} died: {open(os.path.join(OUT_DIR, f'srv-{tag}.log')).read()[-500:]}")
        try:
            with urllib.request.urlopen('http://127.0.0.1:8099/health', timeout=2) as r:
                if b'"ok"' in r.read():
                    return p, log_f, tmp_ep
        except Exception:
            pass
        time.sleep(1)
    p.kill()
    raise RuntimeError(f"Server {tag} timed out waiting for /health")

def stop_server(p, log_f, tmp_ep):
    try:
        p.terminate()
        p.wait(timeout=15)
    except Exception:
        p.kill()
        p.wait(timeout=5)
    log_f.close()
    if os.path.exists(tmp_ep):
        os.remove(tmp_ep)

def chat(prompt, max_tokens=512, reasoning_effort='low', temp=0.0):
    body = {
        'model': 'nemochonk-nano-95b-udq4kxl',
        'messages': [{'role': 'user', 'content': prompt}],
        'max_tokens': max_tokens,
        'temperature': temp,
        'seed': 42,
        'reasoning_effort': reasoning_effort,
    }
    req = urllib.request.Request('http://127.0.0.1:8099/v1/chat/completions',
                                 json.dumps(body).encode(), {'Content-Type': 'application/json'})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=900) as r:
        d = json.loads(r.read().decode('utf-8'))
    wall = round(time.time() - t0, 2)
    tm = d.get('timings', {})
    msg = d['choices'][0]['message']
    return {
        'wall_s': wall,
        'prompt_n': tm.get('prompt_n', d.get('usage', {}).get('prompt_tokens')),
        'pp_tps': round(tm.get('prompt_per_second', 0), 2),
        'gen_n': tm.get('predicted_n', d.get('usage', {}).get('completion_tokens')),
        'tg_tps': round(tm.get('predicted_per_second', 0), 2),
        'hit_pct': round(tm.get('vram_hit_pct', 0), 1),
        'mtp_pct': round(tm.get('mtp_accept_pct', 0), 1),
        'content': (msg.get('content') or '')[:300],
    }

BK = os.path.expanduser('~/DEV/AI/engines/BenchKit/src/benchkit/')
JOBS_PY = open(BK + 'jobs.py').read()[:6000]
PROSE = "Explain to a new backend engineer how a hash map handles collisions, why the load factor matters, and when you would pick open addressing over separate chaining. Use one small worked example."
CODE_EDIT = (
    "Below is a Python module. Rewrite the ENTIRE file verbatim, making ONLY one change: "
    "add a docstring and input validation for negative `total` in `parse_slice`. Output the complete updated file.\n\n```python\n"
    + JOBS_PY + "\n```"
)

results = {}

# PART 1: --lookup 0 vs --lookup 3 (prose + verbatim code edit)
for lval in (0, 3):
    tag = f"lookup{lval}"
    cs, s6, cp = cooldown()
    print(f"\n=== PART 1: {tag} (cooled {cs}s: SEN6={s6:.1f}C CPU={cp:.1f}C) ===", flush=True)
    tel = Telemetry(os.path.join(OUT_DIR, f'{tag}.jsonl'))
    tel.start()
    p, lf, ep = start_server(tag, extra_args=['--lookup', str(lval), '--lookup-max-t', '5'], thr=14)
    try:
        r_prose = chat(PROSE, max_tokens=512, reasoning_effort='none', temp=0.0)
        r_edit  = chat(CODE_EDIT, max_tokens=768, reasoning_effort='none', temp=0.0)
    finally:
        stop_server(p, lf, ep)
    tsum = tel.finish()
    results[tag] = {'prose': r_prose, 'code_edit': r_edit, 'telemetry': tsum}
    print(f"  prose:     pp={r_prose['pp_tps']} tg={r_prose['tg_tps']} hit={r_prose['hit_pct']}% draft={r_prose['mtp_pct']}%", flush=True)
    print(f"  code_edit: pp={r_edit['pp_tps']} tg={r_edit['tg_tps']} hit={r_edit['hit_pct']}% draft={r_edit['mtp_pct']}%", flush=True)
    print(f"  telemetry: {tsum}", flush=True)

# PART 2: 5-minute sustained thermal stability check (thr=14 vs thr=10 if thr=14 brakes!)
for thr in (14, 10):
    tag = f"sustained5m_t{thr}"
    cs, s6, cp = cooldown()
    print(f"\n=== PART 2: {tag} (cooled {cs}s: SEN6={s6:.1f}C CPU={cp:.1f}C) ===", flush=True)
    tel = Telemetry(os.path.join(OUT_DIR, f'{tag}.jsonl'))
    tel.start()
    p, lf, ep = start_server(tag, extra_args=['--lookup', '3', '--lookup-max-t', '5'], thr=thr)
    turns = []
    t_start = time.time()
    try:
        idx = 0
        while time.time() - t_start < 300:
            idx += 1
            pr = CODE_EDIT if (idx % 2 == 1) else (f"Turn {idx}: " + PROSE)
            r = chat(pr, max_tokens=512, reasoning_effort='high', temp=1.0)
            s6_now, cp_now = read_temps()
            r['sen6_end'] = s6_now; r['cpu_end'] = cp_now; r['elapsed_s'] = round(time.time() - t_start, 1)
            turns.append(r)
            print(f"  turn {idx} ({r['elapsed_s']}s): pp={r['pp_tps']} tg={r['tg_tps']} hit={r['hit_pct']}% SEN6={s6_now:.1f}C CPU={cp_now:.0f}C", flush=True)
    finally:
        stop_server(p, lf, ep)
    tsum = tel.finish()
    results[tag] = {'turns': turns, 'telemetry': tsum}
    print(f"  SUSTAINED {tag} telemetry: {tsum}", flush=True)
    # If thr=14 had <= 5s CPU brake over 5 full minutes, we don't even need thr=10 — wait, test both so we know for sure!

# PART 3: Cooled Long-Context Scaling (32k, 64k, 128k needle recall + decode + VRAM headroom)
# Build deterministic filler text (~4 chars/token) with a unique hidden needle in the middle
FILLER_BLOCK = (
    "Module architecture notes: each distributed storage shard maintains an independent write-ahead log, "
    "a monotonic epoch counter, a bounded compaction queue, and checksummed block descriptors. "
    "Workers validate CRC32C digests prior to merging segment files and report latency histograms every ten seconds.\n"
)
NEEDLE_CODE = "ALPHA-QUARTZ-79413-ORBIT"

results['long_ctx'] = {}
for target_k in (32, 64, 128):
    tag = f"ctx_{target_k}k"
    cs, s6, cp = cooldown()
    print(f"\n=== PART 3: {tag} (cooled {cs}s: SEN6={s6:.1f}C CPU={cp:.1f}C) ===", flush=True)
    # Target ~target_k*1024 - 1200 tokens (~3.85 chars/tok for this technical English filler)
    target_chars = int((target_k * 1024 - 1500) * 3.85)
    half = target_chars // 2
    reps = max(1, half // len(FILLER_BLOCK))
    prompt = (
        "Read the following technical log carefully. Somewhere inside is a single SECRET_RECOVERY_KEY.\n\n"
        + (FILLER_BLOCK * reps)
        + f"\nIMPORTANT RECORD: The SECRET_RECOVERY_KEY for this archive is {NEEDLE_CODE}.\n\n"
        + (FILLER_BLOCK * reps)
        + "\nQuestion: What is the exact SECRET_RECOVERY_KEY stated in the archive above? "
          "Reply with the exact key, then write a 200-word summary of the module architecture notes."
    )
    tel = Telemetry(os.path.join(OUT_DIR, f'{tag}.jsonl'))
    tel.start()
    p, lf, ep = start_server(tag, extra_args=['--lookup', '3', '--lookup-max-t', '5'], thr=14, ctx=131072)
    try:
        r = chat(prompt, max_tokens=256, reasoning_effort='none', temp=0.0)
        recalled = (NEEDLE_CODE in r['content'])
        r['recalled'] = recalled
    except Exception as e:
        r = {'error': str(e), 'recalled': False}
    finally:
        stop_server(p, lf, ep)
    tsum = tel.finish()
    srv_log = open(os.path.join(OUT_DIR, f'srv-{tag}.log')).read()
    el_m = re.findall(r'Elastic VMM:.*', srv_log)
    results['long_ctx'][tag] = {'result': r, 'telemetry': tsum, 'elastic_lines': el_m[-4:]}
    print(f"  {tag}: prompt_n={r.get('prompt_n')} pp={r.get('pp_tps')} tg={r.get('tg_tps')} "
          f"hit={r.get('hit_pct')}% recalled={r.get('recalled')} | {tsum}", flush=True)
    if el_m:
        print(f"  elastic: {el_m[-1]}", flush=True)

with open(os.path.join(OUT_DIR, 'results.json'), 'w') as f:
    json.dump(results, f, indent=2)
print("\n=== PHASE 2D DONE ===", flush=True)
