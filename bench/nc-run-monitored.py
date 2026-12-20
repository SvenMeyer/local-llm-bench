#!/usr/bin/env python3
"""Run a command while sampling 1 Hz thermal/power/brake/VRAM telemetry on Dell XPS 15 9530.
Usage: nc-run-monitored.py <trace.jsonl> -- <cmd...>
Prints a concise telemetry summary to stderr on exit and returns the child's exit code.
"""
import glob, json, os, subprocess, sys, threading, time

def rf(p):
    try:
        return open(p).read().strip()
    except OSError:
        return None

def num(p, div=1.0):
    v = rf(p)
    if v and v.lstrip('-').isdigit():
        return int(v) / div
    return None

sen6_path = next((z + '/temp' for z in sorted(glob.glob('/sys/class/thermal/thermal_zone*')) if rf(z + '/type') == 'SEN6'), None)
coretemp_dir = next((d for d in sorted(glob.glob('/sys/class/hwmon/hwmon*')) if rf(d + '/name') == 'coretemp'), None)
pkg_path = (coretemp_dir + '/temp1_input') if coretemp_dir else None

def read_temps():
    s6 = num(sen6_path, 1000.0) if sen6_path else None
    pk = num(pkg_path, 1000.0) if pkg_path else None
    return s6, pk

def main():
    if '--' not in sys.argv:
        sys.exit("Usage: nc-run-monitored.py <trace.jsonl> -- <cmd...>")
    idx = sys.argv.index('--')
    out_path = sys.argv[1]
    cmd = sys.argv[idx + 1:]

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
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
                        gw=float(f[0]),
                        glim=float(f[1]) if f[1].replace('.', '', 1).isdigit() else None,
                        gclk=float(f[2]),
                        gc=float(f[3]),
                        gu=float(f[4]),
                        vram_used=float(f[5]),
                        vram_free=float(f[6]),
                    )
                except ValueError:
                    pass

    def sample_loop():
        while not stop.is_set():
            s6, pk = read_temps()
            p_freqs = [num(f'/sys/devices/system/cpu/cpu{c}/cpufreq/scaling_cur_freq', 1000.0) or 0.0 for c in (0, 2, 4, 6, 8, 10)]
            rec = {
                't': round(time.time(), 2),
                'sen6': s6,
                'cpu': pk,
                'pmax': round(max(p_freqs), 1),
                'pmin': round(min(p_freqs), 1),
                **gpu_latest,
            }
            samples.append(rec)
            stop.wait(1.0)

    t_gpu = threading.Thread(target=gpu_loop, daemon=True)
    t_smp = threading.Thread(target=sample_loop, daemon=True)
    t_gpu.start()
    time.sleep(0.5)
    t_smp.start()

    t0 = time.time()
    proc = subprocess.run(cmd)
    wall = time.time() - t0

    stop.set()
    t_smp.join(timeout=2)
    try:
        nv.kill()
        nv.wait(timeout=2)
    except Exception:
        pass

    with open(out_path, 'w') as f:
        for s in samples:
            f.write(json.dumps(s) + '\n')

    s6s = [s['sen6'] for s in samples if s.get('sen6') is not None]
    cpus = [s['cpu'] for s in samples if s.get('cpu') is not None]
    gws = [s['gw'] for s in samples if s.get('gw') is not None]
    vused = [s['vram_used'] for s in samples if s.get('vram_used') is not None]
    vfree = [s['vram_free'] for s in samples if s.get('vram_free') is not None]
    # Active samples: GPU util >= 5% or power >= 15W (for brake check, check CPU <= 600 MHz or GPU < 21W during active GPU)
    cpu_brk = sum(1 for s in samples if (s.get('pmax') or 9999) <= 600)
    gpu_brk = sum(1 for s in samples if (s.get('gu') or 0) >= 20 and (s.get('gw') or 999) < 21.0)
    active_gws = [s['gw'] for s in samples if (s.get('gu') or 0) >= 10 or (s.get('gw') or 0) >= 15.0]

    summary = {
        'wall_s': round(wall, 1),
        'n_samples': len(samples),
        'sen6_start': round(s6s[0], 1) if s6s else None,
        'sen6_max': round(max(s6s), 1) if s6s else None,
        'sen6_end': round(s6s[-1], 1) if s6s else None,
        'cpu_start': round(cpus[0], 1) if cpus else None,
        'cpu_max': round(max(cpus), 1) if cpus else None,
        'gpu_w_mean': round(sum(gws) / len(gws), 1) if gws else None,
        'gpu_w_active': round(sum(active_gws) / len(active_gws), 1) if active_gws else None,
        'vram_used_max': round(max(vused), 0) if vused else None,
        'vram_free_min': round(min(vfree), 0) if vfree else None,
        'cpu_brake_s': cpu_brk,
        'gpu_brake_s': gpu_brk,
        'exit_code': proc.returncode,
    }
    with open(out_path + '.summary.json', 'w') as f:
        json.dump(summary, f, indent=2)
    print(
        f"[TELEMETRY] wall={summary['wall_s']}s | SEN6={summary['sen6_start']}->{summary['sen6_max']}->{summary['sen6_end']}C | "
        f"CPU={summary['cpu_start']}->{summary['cpu_max']}C | GPU_W={summary['gpu_w_mean']}W (act {summary['gpu_w_active']}W) | "
        f"VRAM max={summary['vram_used_max']}MiB min_free={summary['vram_free_min']}MiB | "
        f"brake: cpu={cpu_brk}s gpu={gpu_brk}s",
        file=sys.stderr, flush=True
    )
    sys.exit(proc.returncode)

if __name__ == '__main__':
    main()
