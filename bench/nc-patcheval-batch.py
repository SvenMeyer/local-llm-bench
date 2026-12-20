#!/usr/bin/env python3
"""Cooled per-task PatchEval runner for strata-nemochonk (04693a0).
Enforces SEN6 <= 56.0 C AND CPU <= 62.0 C before every task, starts a fresh server
from the golden expert profile, runs bench/patcheval-qwen4-35b.sh with 1 Hz telemetry,
stops the server immediately after the task finishes, and records structured per-task JSON.
"""
import argparse, datetime, glob, json, os, re, shutil, subprocess, sys, threading, time, urllib.request

ROOT = os.path.expanduser('~/DEV/AI/local-llm-bench')
NC = os.path.expanduser('~/DEV/AI/engines/Strata-nemochonk/build-nemochonk/strata-nemochonk')
MODEL = sorted(glob.glob(os.path.expanduser(
    '~/.cache/huggingface/hub/models--unsloth--NemoChonk-Nano-95B-A7B-Preview-GGUF/snapshots/*/UD-Q4_K_XL/*-00001-of-00002.gguf'
)))[0]
EPROF = os.path.join(ROOT, 'profiles/nemochonk-nano-95b-eprof.bin')
OUT_DIR = os.path.join(ROOT, 'runs/p4-patcheval')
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

def cooldown(max_sen6=56.0, max_cpu=62.0, timeout_s=600):
    t0 = time.time()
    while True:
        s6, pk = read_temps()
        if s6 <= max_sen6 and pk <= max_cpu:
            return round(time.time() - t0, 1), s6, pk
        if time.time() - t0 > timeout_s:
            return round(time.time() - t0, 1), s6, pk
        time.sleep(5)

def run_one_task(i, thr=14, reserve=0.35, chunk=1024, pi_timeout=1800):
    cs, s6_0, cpu_0 = cooldown()
    label = f"nemochonk-95b-udq4kxl-t{i}-20261220"
    slc = f"patcheval:{i}-{i+1}"
    print(f"\n=== PATCHEVAL t{i} ({slc}) [cooled {cs}s: SEN6={s6_0:.1f}C CPU={cpu_0:.1f}C] ===", flush=True)

    tmp_ep = f"/tmp/nc-pe-t{i}.eprof"
    shutil.copy2(EPROF, tmp_ep)
    srv_log_path = os.path.join(OUT_DIR, f"t{i}-server.log")
    srv_lf = open(srv_log_path, 'w')
    env = os.environ.copy()
    env['STRATA_PCIE_COLD_PREFILL'] = '1'
    cmd = [
        NC, '--model', MODEL, '--port', '8099', '--host', '127.0.0.1',
        '--served-model-name', 'nemochonk-nano-95b-udq4kxl',
        '--ctx', '131072', '--kv', 'q8_0', '--elastic', '1', '--kv-init', '4096',
        '--vram-reserve-gb', str(reserve), '--chunk', str(chunk), '--cpu-threads', str(thr),
        '--cuda-graph', '1', '--lookup', '3', '--lookup-max-t', '5',
        '--temp', '1.0', '--top-p', '1.0', '--min-p', '0.005', '--top-k', '0',
        '--expert-profile', tmp_ep,
    ]
    srv = subprocess.Popen(cmd, env=env, stdout=srv_lf, stderr=subprocess.STDOUT)

    stop = threading.Event()
    samples = []; gpu = {}
    nv = subprocess.Popen(
        ['nvidia-smi', '--query-gpu=power.draw,clocks.gr,temperature.gpu,utilization.gpu,memory.used,memory.free',
         '--format=csv,noheader,nounits', '-lms', '1000'],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True
    )
    def gl():
        for l in nv.stdout:
            f = [x.strip() for x in l.split(',')]
            if len(f) >= 6:
                try:
                    gpu.update(gw=float(f[0]), gclk=float(f[1]), gc=float(f[2]),
                               gu=float(f[3]), vused=float(f[4]), vfree=float(f[5]))
                except ValueError: pass
    def sl():
        while not stop.is_set():
            s6n, pkn = read_temps()
            pf = [num(f'/sys/devices/system/cpu/cpu{c}/cpufreq/scaling_cur_freq', 1000.0) or 0.0 for c in (0,2,4,6,8,10)]
            samples.append({'t': round(time.time(), 1), 'sen6': s6n, 'cpu': pkn, 'pmax': round(max(pf), 1), **gpu})
            stop.wait(1.0)
    threading.Thread(target=gl, daemon=True).start()
    time.sleep(0.5)
    ts = threading.Thread(target=sl, daemon=True)
    ts.start()

    t0 = time.time()
    pe_rc = -1
    pe_out = ""
    try:
        for _ in range(90):
            if srv.poll() is not None:
                raise RuntimeError(f"Server died starting t{i}")
            try:
                with urllib.request.urlopen('http://127.0.0.1:8099/health', timeout=2) as r:
                    if b'"ok"' in r.read():
                        break
            except Exception: pass
            time.sleep(1)
        else:
            raise RuntimeError(f"Server health timeout on t{i}")

        pe_env = os.environ.copy()
        pe_env['LABEL'] = label
        pe_env['SLICE'] = slc
        pe_env['THINKING'] = 'high'
        pe_env['PI_TIMEOUT'] = str(pi_timeout)
        p = subprocess.run(
            [os.path.join(ROOT, 'bench/patcheval-qwen4-35b.sh')],
            cwd=ROOT, env=pe_env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
        )
        pe_rc = p.returncode
        pe_out = p.stdout
    finally:
        wall = round(time.time() - t0, 1)
        stop.set(); ts.join(timeout=2)
        try: nv.kill(); nv.wait(timeout=2)
        except Exception: pass
        srv.terminate()
        try: srv.wait(timeout=15)
        except Exception: srv.kill(); srv.wait(timeout=5)
        srv_lf.close()
        if os.path.exists(tmp_ep): os.remove(tmp_ep)

    with open(os.path.join(OUT_DIR, f"t{i}-wrapper.log"), 'w') as f:
        f.write(pe_out)
    with open(os.path.join(OUT_DIR, f"t{i}-telemetry.jsonl"), 'w') as f:
        for s in samples: f.write(json.dumps(s) + '\n')

    # Parse BenchKit log & server log
    bk_log_path = os.path.join(ROOT, f"runs/benchkit-patcheval-{label}.log")
    bk_txt = open(bk_log_path).read() if os.path.exists(bk_log_path) else ""
    srv_txt = open(srv_log_path).read() if os.path.exists(srv_log_path) else ""

    status = "UNKNOWN"
    task_id = f"t{i}"
    m_st = re.search(r'\b\d+/\d+\s+(PASS|FAIL|TIMEOUT|ERROR|ERR)\s+(\S+)', bk_txt)
    if not m_st:
        m_st = re.search(r'\b\d+/\d+\s+(PASS|FAIL|TIMEOUT|ERROR|ERR)\s+(\S+)', pe_out)
    if m_st:
        status = m_st.group(1)
        task_id = m_st.group(2)
    else:
        for kw in ('PASS', 'FAIL', 'TIMEOUT', 'ERR'):
            if re.search(rf'\b{kw}\b', pe_out):
                status = kw; break

    # Server per-request stats
    reqs = re.findall(r'\[nc-http\] #(\d+) \S+ pp=(\d+) \(([\d.]+) tok/s\) tg=(\d+) \(([\d.]+) tok/s\) hit=([\d.]+)%', srv_txt)
    tot_pp = sum(int(r[1]) for r in reqs)
    tot_tg = sum(int(r[3]) for r in reqs)
    weighted_tg = round(tot_tg / sum(int(r[3])/max(float(r[4]), 0.01) for r in reqs), 2) if tot_tg > 0 else 0.0
    mean_hit = round(sum(float(r[5]) for r in reqs)/len(reqs), 1) if reqs else 0.0
    max_pp_single = max((int(r[1]) for r in reqs), default=0)

    s6s = [s['sen6'] for s in samples if s.get('sen6') is not None]
    cpus = [s['cpu'] for s in samples if s.get('cpu') is not None]
    act_w = [s['gw'] for s in samples if (s.get('gu') or 0) >= 10 or (s.get('gw') or 0) >= 15.0]
    all_w = [s['gw'] for s in samples if s.get('gw') is not None]
    vfree = [s['vfree'] for s in samples if s.get('vfree') is not None]
    vused = [s['vused'] for s in samples if s.get('vused') is not None]
    cpu_brk = sum(1 for s in samples if (s.get('pmax') or 9999) <= 600)
    gpu_brk = sum(1 for s in samples if (s.get('gu') or 0) >= 20 and (s.get('gw') or 999) < 21.0)

    res = {
        'index': i, 'task_id': task_id, 'status': status, 'rc': pe_rc,
        'wall_s': wall, 'cool_s': cs, 'n_reqs': len(reqs),
        'tot_pp_tok': tot_pp, 'tot_tg_tok': tot_tg, 'max_pp_req': max_pp_single,
        'engine_tg_tps': weighted_tg, 'mean_hit_pct': mean_hit,
        'sen6': f"{s6s[0]:.1f}->{max(s6s):.1f}->{s6s[-1]:.1f}" if s6s else None,
        'cpu': f"{cpus[0]:.0f}->{max(cpus):.0f}" if cpus else None,
        'gpu_w_mean': round(sum(all_w)/len(all_w), 1) if all_w else None,
        'gpu_w_act': round(sum(act_w)/len(act_w), 1) if act_w else None,
        'vram_max_mib': round(max(vused), 0) if vused else None,
        'vram_free_min_mib': round(min(vfree), 0) if vfree else None,
        'cpu_brk_s': cpu_brk, 'gpu_brk_s': gpu_brk, 'n_samples': len(samples),
        'cpu_brk_pct': round(100.0 * cpu_brk / max(len(samples), 1), 1),
        'timestamp': datetime.datetime.now().isoformat(timespec='seconds'),
    }
    with open(os.path.join(OUT_DIR, f"t{i}-result.json"), 'w') as f:
        json.dump(res, f, indent=2)
    print(f"  RESULT t{i} ({task_id}): {status} | wall={wall}s | reqs={len(reqs)} tg_tok={tot_tg} "
          f"eng_tg={weighted_tg} tok/s hit={mean_hit}% | SEN6={res['sen6']}C W={res['gpu_w_act']}W "
          f"free={res['vram_free_min_mib']}MiB brk={cpu_brk}s ({res['cpu_brk_pct']}%)", flush=True)
    return res

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tasks', required=True, help='Comma-separated indices e.g. 0,1,2,3,4,5')
    ap.add_argument('--deadline', default='09:40', help='HH:MM local time cutoff to stop starting new tasks')
    ap.add_argument('--thr', type=int, default=14)
    args = ap.parse_args()

    dh, dm = map(int, args.deadline.split(':'))
    indices = [int(x) for x in args.tasks.split(',') if x.strip() != '']
    summary_path = os.path.join(OUT_DIR, 'all_results.json')
    existing = {}
    if os.path.exists(summary_path):
        for r in json.load(open(summary_path)):
            existing[r['index']] = r

    for idx in indices:
        now = datetime.datetime.now()
        if (now.hour > dh) or (now.hour == dh and now.minute >= dm):
            print(f"\n[DEADLINE] Reached {now.strftime('%H:%M')} >= {args.deadline}; stopping before t{idx}.", flush=True)
            break
        r = run_one_task(idx, thr=args.thr)
        existing[idx] = r
        ordered = [existing[k] for k in sorted(existing)]
        with open(summary_path, 'w') as f:
            json.dump(ordered, f, indent=2)

if __name__ == '__main__':
    main()
