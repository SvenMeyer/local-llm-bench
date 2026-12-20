#!/usr/bin/env python3
"""Controlled cooled benchmark runner for strata-nemochonk Phase 2 sweeps.
Enforces SEN6 <= 56.0 C AND CPU Package <= 62.0 C before every arm, copies the
golden eprof to a scratch path so every arm starts from identical cache state,
samples 1 Hz thermal/power/VRAM/brake telemetry, and parses --bench output.
"""
import argparse, glob, json, os, re, shutil, subprocess, sys, threading, time

def rf(p):
    try:
        return open(p).read().strip()
    except OSError:
        return None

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
            print(f"[WARN] cooldown timeout after {timeout_s}s: SEN6={s6:.1f}C CPU={pk:.1f}C", flush=True)
            return round(time.time() - t0, 1), s6, pk
        time.sleep(5)

def run_bench_arm(arm, nc_bin, model, eprof_src, out_dir):
    cool_s, s6_0, cpu_0 = cooldown()
    name = arm['name']
    print(f"\n=== ARM {name} (cooled {cool_s}s: SEN6={s6_0:.1f}C CPU={cpu_0:.1f}C) ===", flush=True)

    eprof_arg = arm.get('eprof', 'golden')
    tmp_eprof = None
    if eprof_arg == 'golden' and eprof_src and os.path.exists(eprof_src):
        tmp_eprof = f"/tmp/nc-arm-{name}.eprof"
        shutil.copy2(eprof_src, tmp_eprof)
        eprof_flag = tmp_eprof
    elif eprof_arg == 'off':
        eprof_flag = 'off'
    else:
        eprof_flag = eprof_arg

    cmd = [
        arm.get('bin', nc_bin),
        '--model', model,
        '--ctx', str(arm.get('ctx', 131072)),
        '--kv', arm.get('kv', 'q8_0'),
        '--elastic', str(arm.get('elastic', 1)),
        '--kv-init', str(arm.get('kv_init', 4096)),
        '--vram-reserve-gb', str(arm.get('vram_reserve_gb', 0.25)),
        '--cpu-threads', str(arm.get('cpu_threads', 6)),
        '--chunk', str(arm.get('chunk', 256)),
        '--expert-profile', eprof_flag,
        '--bench',
        '--pp', str(arm.get('pp', '512,2048')),
        '--tg', str(arm.get('tg', 256)),
        '--repeats', str(arm.get('repeats', 2)),
    ]
    if arm.get('taskset'):
        cmd = ['taskset', '-c', str(arm['taskset'])] + cmd
    if arm.get('cuda_graph') is not None:
        cmd += ['--cuda-graph', str(arm['cuda_graph'])]
    if arm.get('promote') is not None:
        cmd += ['--promote', str(arm['promote'])]
    if arm.get('lookup') is not None:
        cmd += ['--lookup', str(arm['lookup'])]
    for extra in arm.get('extra', []):
        cmd.append(str(extra))

    env = os.environ.copy()
    for k, v in arm.get('env', {}).items():
        env[k] = str(v)

    log_path = os.path.join(out_dir, f"{name}.log")
    trace_path = os.path.join(out_dir, f"{name}.jsonl")

    stop = threading.Event()
    samples = []
    gpu_latest = {}
    q = 'power.draw,power.limit,clocks.gr,temperature.gpu,utilization.gpu,memory.used,memory.free'
    nv = subprocess.Popen(
        ['nvidia-smi', f'--query-gpu={q}', '--format=csv,noheader,nounits', '-lms', '1000'],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True
    )
    def gpu_loop():
        for line in nv.stdout:
            f = [x.strip() for x in line.split(',')]
            if len(f) >= 7:
                try:
                    gpu_latest.update(
                        gw=float(f[0]), gclk=float(f[2]), gc=float(f[3]), gu=float(f[4]),
                        vram_used=float(f[5]), vram_free=float(f[6])
                    )
                except ValueError:
                    pass
    def sample_loop():
        while not stop.is_set():
            s6, pk = read_temps()
            pf = [num(f'/sys/devices/system/cpu/cpu{c}/cpufreq/scaling_cur_freq', 1000.0) or 0.0 for c in (0, 2, 4, 6, 8, 10)]
            samples.append({'t': round(time.time(), 2), 'sen6': s6, 'cpu': pk, 'pmax': round(max(pf), 1), **gpu_latest})
            stop.wait(1.0)

    threading.Thread(target=gpu_loop, daemon=True).start()
    time.sleep(0.5)
    tsmp = threading.Thread(target=sample_loop, daemon=True)
    tsmp.start()

    t0 = time.time()
    proc = subprocess.run(cmd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    wall = round(time.time() - t0, 1)

    stop.set()
    tsmp.join(timeout=2)
    try:
        nv.kill(); nv.wait(timeout=2)
    except Exception:
        pass
    if tmp_eprof and os.path.exists(tmp_eprof):
        os.remove(tmp_eprof)

    with open(log_path, 'w') as f:
        f.write(proc.stdout)
    with open(trace_path, 'w') as f:
        for s in samples:
            f.write(json.dumps(s) + '\n')

    # Parse --bench output
    slots_m = re.search(r'Total VRAM experts:\s*(\d+)/(\d+)', proc.stdout)
    kv_m = re.search(r'dense=([\d.]+) GiB, kv\+scratch=([\d.]+) GiB, experts=([\d.]+) GiB', proc.stdout)
    rows = []
    for line in proc.stdout.splitlines():
        m = re.match(r'\|\s*\S+\s*\|\s*\d+\s*\|\s*(\d+)\s*\|\s*(\d+)\s*\|\s*([\d.]+)\s*\|\s*([\d.]+)\s*\|\s*([\d.]+)%\s*\|\s*(\d+)\s*\|', line)
        if m:
            rows.append({
                'pp_len': int(m.group(1)), 'tg_len': int(m.group(2)),
                'pp': float(m.group(3)), 'tg': float(m.group(4)),
                'hit': float(m.group(5)), 'promos': int(m.group(6)),
            })

    pp_by_len = {}
    for r in rows:
        pp_by_len.setdefault(r['pp_len'], []).append(r['pp'])
    pp_avg = {k: round(sum(v)/len(v), 2) for k, v in sorted(pp_by_len.items())}
    tg_avg = round(sum(r['tg'] for r in rows)/len(rows), 2) if rows else None
    tg_max = round(max(r['tg'] for r in rows), 2) if rows else None
    hit_avg = round(sum(r['hit'] for r in rows)/len(rows), 1) if rows else None

    s6s = [s['sen6'] for s in samples if s.get('sen6') is not None]
    cpus = [s['cpu'] for s in samples if s.get('cpu') is not None]
    gws = [s['gw'] for s in samples if s.get('gw') is not None]
    act_gws = [s['gw'] for s in samples if (s.get('gu') or 0) >= 10 or (s.get('gw') or 0) >= 15.0]
    vused = [s['vram_used'] for s in samples if s.get('vram_used') is not None]
    vfree = [s['vram_free'] for s in samples if s.get('vram_free') is not None]
    cpu_brk = sum(1 for s in samples if (s.get('pmax') or 9999) <= 600)
    gpu_brk = sum(1 for s in samples if (s.get('gu') or 0) >= 20 and (s.get('gw') or 999) < 21.0)

    res = {
        'name': name,
        'rc': proc.returncode,
        'wall_s': wall,
        'cool_s': cool_s,
        'slots': int(slots_m.group(1)) if slots_m else None,
        'kv_scratch_gib': float(kv_m.group(2)) if kv_m else None,
        'pp_avg': pp_avg,
        'tg_avg': tg_avg,
        'tg_max': tg_max,
        'hit_avg': hit_avg,
        'sen6': f"{s6s[0]:.1f}->{max(s6s):.1f}->{s6s[-1]:.1f}" if s6s else None,
        'cpu': f"{cpus[0]:.0f}->{max(cpus):.0f}" if cpus else None,
        'gpu_w_act': round(sum(act_gws)/len(act_gws), 1) if act_gws else None,
        'gpu_w_mean': round(sum(gws)/len(gws), 1) if gws else None,
        'vram_max_mib': round(max(vused), 0) if vused else None,
        'vram_free_min_mib': round(min(vfree), 0) if vfree else None,
        'cpu_brk_s': cpu_brk,
        'gpu_brk_s': gpu_brk,
        'rows': rows,
    }
    print(f"  rc={res['rc']} slots={res['slots']} vram_free_min={res['vram_free_min_mib']}MiB | "
          f"PP={res['pp_avg']} TG={res['tg_avg']} (max {res['tg_max']}) hit={res['hit_avg']}% | "
          f"SEN6={res['sen6']}C CPU={res['cpu']}C W={res['gpu_w_act']}W brk(cpu={cpu_brk}s,gpu={gpu_brk}s)", flush=True)
    return res

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--spec', required=True)
    ap.add_argument('--out-dir', required=True)
    ap.add_argument('--nc-bin', default=os.path.expanduser('~/DEV/AI/engines/Strata-0.2.35/build-nemochonk/strata-nemochonk'))
    ap.add_argument('--model', required=True)
    ap.add_argument('--eprof', default=os.path.expanduser('~/DEV/AI/local-llm-bench/profiles/nemochonk-nano-95b-eprof.bin'))
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    arms = json.load(open(args.spec))
    results = []
    for arm in arms:
        r = run_bench_arm(arm, args.nc_bin, args.model, args.eprof, args.out_dir)
        results.append(r)
        with open(os.path.join(args.out_dir, 'results.json'), 'w') as f:
            json.dump(results, f, indent=2)

    print("\n=== SUMMARY TABLE ===", flush=True)
    for r in results:
        print(f"{r['name']:22} slots={str(r['slots']):>4} free={str(r['vram_free_min_mib']):>5} "
              f"TG={str(r['tg_avg']):>6} hit={str(r['hit_avg']):>5}% PP={r['pp_avg']} "
              f"SEN6={r['sen6']} CPU={r['cpu']} W={r['gpu_w_act']} brk={r['cpu_brk_s']}/{r['gpu_brk_s']}", flush=True)

if __name__ == '__main__':
    main()
