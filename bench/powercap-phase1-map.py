#!/usr/bin/env python3
"""Phase 1: 3D GPU/VRAM/CPU power-cap sensitivity map on NemoChonk-Nano-95B UD-Q4_K_XL.

Measures exact (GPU_W, CPU_W, TOT_W, 4K PP tok/s, sampled TG tok/s, P-core MHz, GPU/VRAM MHz, SEN6)
across GPU clock, VRAM clock, CPU PL1/PL2, EPP, and CPU thread counts while staying below the
SEN6 400 MHz brake threshold (cools to SEN6 <= 57 C whenever SEN6 > 59 C).

Always resets /usr/local/sbin/xps15-powercap on exit.
"""
import argparse, atexit, datetime, glob, json, os, shutil, signal, subprocess, sys, threading, time, urllib.request

ROOT = os.path.expanduser("~/DEV/AI/local-llm-bench")
POWERCAP = ["sudo", "/usr/local/sbin/xps15-powercap"]
OUT_DIR = os.path.join(ROOT, "runs/powercap-20261224/phase1")
os.makedirs(OUT_DIR, exist_ok=True)
PORT = 8099

def powercap(*args):
    p = subprocess.run(POWERCAP + list(args), capture_output=True, text=True, timeout=15)
    if p.returncode != 0:
        raise RuntimeError(f"powercap {' '.join(args)} failed: {p.stdout} {p.stderr}")
    return p.stdout

def safe_reset():
    try:
        subprocess.run(POWERCAP + ["reset"], capture_output=True, text=True, timeout=15)
    except Exception:
        pass

atexit.register(safe_reset)

def sample_sys():
    out = powercap("sample")
    return json.loads(out.strip().splitlines()[-1])

def rf(p):
    try: return open(p).read().strip()
    except OSError: return None

def num(p, d=1.0):
    v = rf(p)
    return int(v) / d if v and v.lstrip("-").isdigit() else None

PKG_PATH = next((d + "/temp1_input" for d in sorted(glob.glob("/sys/class/hwmon/hwmon*")) if rf(d + "/name") == "coretemp"), None)
SMM_PATH = next((d for d in sorted(glob.glob("/sys/class/hwmon/hwmon*")) if rf(d + "/name") == "dell_smm"), None)

def read_pmax():
    vals = [num(f"/sys/devices/system/cpu/cpu{c}/cpufreq/scaling_cur_freq", 1000.0) or 0.0 for c in (0, 2, 4, 6, 8, 10)]
    return max(vals)

def read_fans():
    if not SMM_PATH: return None, None
    return num(SMM_PATH + "/fan1_input", 1.0), num(SMM_PATH + "/fan2_input", 1.0)

def cooldown(max_sen6=56.0, max_cpu=62.0, timeout_s=300):
    t0 = time.time()
    while True:
        s = sample_sys()
        s6 = s.get("SEN6") or 0.0
        pk = num(PKG_PATH, 1000.0) or 0.0
        if s6 <= max_sen6 and pk <= max_cpu:
            return round(time.time() - t0, 1), s6, pk
        if time.time() - t0 >= timeout_s:
            return round(time.time() - t0, 1), s6, pk
        time.sleep(3)

def start_udq4(threads=10, log_path=None):
    env = os.environ.copy()
    env["THREADS"] = str(threads)
    env["PORT"] = str(PORT)
    if log_path:
        env["LOG"] = os.path.relpath(log_path, ROOT)
    p = subprocess.run([os.path.join(ROOT, "launchers/nemochonk-nano-95b-strata-serve.sh")],
                       cwd=ROOT, env=env, capture_output=True, text=True, timeout=240)
    if p.returncode != 0:
        raise RuntimeError(f"Launcher failed (rc={p.returncode}):\n{p.stdout}\n{p.stderr}")
    print(f"  [server] {p.stdout.strip().splitlines()[-1]}", flush=True)

def stop_udq4():
    subprocess.run([os.path.join(ROOT, "launchers/nemochonk-nano-95b-strata-serve.sh"), "stop"],
                   cwd=ROOT, capture_output=True, text=True, timeout=60)

def build_4k_prompt():
    src = os.path.expanduser("~/DEV/AI/engines/BenchKit/src/benchkit/")
    chunks = []
    for fn in ("jobs.py", "config.py", "cli.py", "runner.py"):
        fp = os.path.join(src, fn)
        if os.path.exists(fp):
            chunks.append(f"### {fn}\n{open(fp).read()[:4500]}")
    body = "\n\n".join(chunks)
    if len(body) < 13500:
        body = (body + "\n\n" + body)[:14500]
    else:
        body = body[:14500]
    return (
        "Below are Python source excerpts from a benchmark harness.\n\n"
        + body
        + "\n\nTask: Write a clean, well-structured Python module implementing a priority task scheduler "
        "with DAG dependency resolution, cycle detection, bounded concurrency, exponential-backoff retries, "
        "and comprehensive unittest tests. Think briefly and emit clean code."
    )

PROMPT_4K = build_4k_prompt()

class TelemetrySampler:
    def __init__(self):
        self.stop_ev = threading.Event()
        self.rows = []
        self.gpu = {}
        self.nv = None
        self.t_nv = None
        self.t_sys = None

    def start(self):
        q = "power.draw,clocks.gr,clocks.mem,pcie.link.gen.current,utilization.gpu,temperature.gpu"
        self.nv = subprocess.Popen(
            ["nvidia-smi", f"--query-gpu={q}", "--format=csv,noheader,nounits", "-lms", "500"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True
        )
        def nv_loop():
            for line in self.nv.stdout:
                f = [x.strip() for x in line.split(",")]
                if len(f) >= 6:
                    try:
                        self.gpu = dict(
                            gw=float(f[0]), gclk=float(f[1]), mclk=float(f[2]),
                            pcie=int(f[3]), gu=float(f[4]), gc=float(f[5])
                        )
                    except ValueError:
                        pass
        def sys_loop():
            prev = sample_sys()
            while not self.stop_ev.wait(0.5):
                cur = sample_sys()
                dt = cur["ts"] - prev["ts"]
                cpu_w = None
                if dt > 0 and cur.get("energy_uj") is not None and prev.get("energy_uj") is not None:
                    de = cur["energy_uj"] - prev["energy_uj"]
                    if de < 0:
                        de += cur["max_energy_uj"]
                    cpu_w = round((de / 1e6) / dt, 2)
                prev = cur
                f1, f2 = read_fans()
                row = dict(
                    ts=cur["ts"], sen6=cur.get("SEN6"), skin=cur.get("SKIN"),
                    sen5=cur.get("SEN5"), sen9=cur.get("SEN9"), tcpu=cur.get("TCPU"),
                    cpu_w=cpu_w, pl1_w=cur.get("pl1_msr_w"), pl2_w=cur.get("pl2_msr_w"),
                    pmax=round(read_pmax(), 0), fan1=f1, fan2=f2, uuid=cur.get("uuid"),
                    **self.gpu
                )
                self.rows.append(row)
        self.t_nv = threading.Thread(target=nv_loop, daemon=True)
        self.t_sys = threading.Thread(target=sys_loop, daemon=True)
        self.t_nv.start()
        time.sleep(0.6)
        self.t_sys.start()

    def stop(self):
        self.stop_ev.set()
        if self.t_sys: self.t_sys.join(timeout=3)
        if self.nv:
            try: self.nv.kill(); self.nv.wait(timeout=2)
            except Exception: pass
        return self.rows

def run_probe(name, cap_args, max_tokens=512, nonce=0):
    # Ensure we won't hit brake during short sensitivity probe
    s0 = sample_sys()
    if (s0.get("SEN6") or 0) > 58.0:
        cs, s6, pk = cooldown(max_sen6=56.0, max_cpu=62.0)
        print(f"    [cool {cs}s -> SEN6={s6:.1f}C CPU={pk:.0f}C]", flush=True)

    powercap("reset")
    if cap_args:
        powercap("apply", *cap_args)
    time.sleep(0.4)

    # Unique prefix so KV prefix cache doesn't skip prefill!
    prompt = f"[probe_id={nonce}_{name}]\n" + PROMPT_4K
    body = json.dumps({
        "model": "nemochonk-nano-95b-udq4kxl",
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": 1.0,
        "top_p": 1.0,
        "min_p": 0.005,
        "top_k": 0,
        "seed": 42,
        "stream": True,
        "stream_options": {"include_usage": True},
    }).encode()

    tel = TelemetrySampler()
    tel.start()
    t0 = time.time()
    t_first = None
    t_last = None
    chunks = 0
    usage = {}
    timings = {}
    req = urllib.request.Request(
        f"http://127.0.0.1:{PORT}/v1/chat/completions",
        data=body, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(req, timeout=600) as r:
        for raw in r:
            if not raw.startswith(b"data: ") or raw.startswith(b"data: [DONE]"):
                continue
            try:
                d = json.loads(raw[6:])
            except Exception:
                continue
            if d.get("usage"):
                usage = d["usage"]
            if d.get("timings"):
                timings = d["timings"]
            ch = d.get("choices") or []
            if ch:
                delta = ch[0].get("delta") or {}
                if delta.get("content") or delta.get("reasoning_content") or delta.get("reasoning"):
                    now = time.time()
                    if t_first is None:
                        t_first = now
                    t_last = now
                    chunks += 1
    t_end = time.time()
    rows = tel.stop()

    pp_tok = usage.get("prompt_tokens", 0)
    tg_tok = usage.get("completion_tokens", chunks)
    pp_s = (t_first - t0) if t_first else (t_end - t0)
    tg_s = (t_last - t_first) if (t_first and t_last and t_last > t_first) else 0.01
    pp_tps = round(pp_tok / max(pp_s, 0.01), 1)
    tg_tps = round(max(tg_tok - 1, 1) / max(tg_s, 0.01), 2)

    # Split telemetry into PP phase and TG phase
    pp_rows = [r for r in rows if t0 <= r["ts"] <= (t_first or t_end)]
    tg_rows = [r for r in rows if t_first and (t_first + 0.5) <= r["ts"] <= (t_last or t_end)]
    if not tg_rows:
        tg_rows = rows

    def avg(rs, k):
        vs = [r[k] for r in rs if r.get(k) is not None]
        return round(sum(vs) / len(vs), 2) if vs else None

    tg_gpu_w = avg(tg_rows, "gw")
    tg_cpu_w = avg(tg_rows, "cpu_w")
    pp_gpu_w = avg(pp_rows, "gw")
    pp_cpu_w = avg(pp_rows, "cpu_w")
    tot_w = round((tg_gpu_w or 0) + (tg_cpu_w or 0), 2)
    sen6_pred = round(46.2 + 0.19 * (tg_cpu_w or 0) + 0.41 * (tg_gpu_w or 0), 2)
    brk_s = sum(1 for r in rows if (r.get("pmax") or 9999) <= 600) * 0.5
    s6s = [r["sen6"] for r in rows if r.get("sen6") is not None]

    res = dict(
        name=name, cap_args=cap_args, pp_tok=pp_tok, tg_tok=tg_tok,
        pp_s=round(pp_s, 2), tg_s=round(tg_s, 2), pp_tps=pp_tps, tg_tps=tg_tps,
        tg_gpu_w=tg_gpu_w, tg_cpu_w=tg_cpu_w, tg_tot_w=tot_w,
        pp_gpu_w=pp_gpu_w, pp_cpu_w=pp_cpu_w,
        tg_gclk=avg(tg_rows, "gclk"), tg_mclk=avg(tg_rows, "mclk"),
        tg_pmax=avg(tg_rows, "pmax"),
        sen6_start=s6s[0] if s6s else None, sen6_max=max(s6s) if s6s else None,
        sen6_pred=sen6_pred, brk_s=brk_s,
        wall_s=round(t_end - t0, 2),
        timings=timings,
    )
    print(
        f"  {name:24s} | PP={pp_tps:5.1f} TG={tg_tps:5.2f} t/s | "
        f"TG: CPU={tg_cpu_w:4.1f}W GPU={tg_gpu_w:4.1f}W TOT={tot_w:4.1f}W | "
        f"clk={res['tg_gclk'] or 0:4.0f}/{res['tg_mclk'] or 0:4.0f} P={res['tg_pmax'] or 0:4.0f} | "
        f"SEN6={res['sen6_start']:.1f}->{res['sen6_max']:.1f} (pred={sen6_pred:.1f}) brk={brk_s:.1f}s",
        flush=True
    )
    return res

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", choices=["1a", "1b", "1c", "all"], default="all")
    args = ap.parse_args()

    out_jsonl = os.path.join(OUT_DIR, "sensitivity_map.jsonl")
    results = []
    nonce = int(time.time()) % 100000

    def record(r):
        results.append(r)
        with open(out_jsonl, "a") as f:
            f.write(json.dumps(r) + "\n")

    try:
        # ---- Stage 1A: GPU Clock x VRAM Clock (at fixed CPU PL1=24W, PL2=24W, threads=10) ----
        if args.stage in ("1a", "all"):
            print("\n=== STAGE 1A: GPU Clock x VRAM Clock Sensitivity (threads=10, CPU PL1=PL2=24W) ===", flush=True)
            cooldown(56.0, 62.0)
            start_udq4(threads=10, log_path=os.path.join(OUT_DIR, "srv-1a-t10.log"))
            # Warmup request
            run_probe("warmup", [], max_tokens=64, nonce=nonce); nonce += 1

            # Stock reference
            record(run_probe("stock_t10", [], max_tokens=512, nonce=nonce)); nonce += 1

            # Sweep VRAM x GPU clk at CPU PL1=PL2=24W
            grid_1a = [
                ("v5501_g750_c24",  ["--vram-clk", "5501", "--gpu-clk", "750",  "--cpu-pl1", "24", "--cpu-pl2", "24"]),
                ("v5501_g900_c24",  ["--vram-clk", "5501", "--gpu-clk", "900",  "--cpu-pl1", "24", "--cpu-pl2", "24"]),
                ("v5501_g1050_c24", ["--vram-clk", "5501", "--gpu-clk", "1050", "--cpu-pl1", "24", "--cpu-pl2", "24"]),
                ("v5501_g1200_c24", ["--vram-clk", "5501", "--gpu-clk", "1200", "--cpu-pl1", "24", "--cpu-pl2", "24"]),
                ("v5501_g1350_c24", ["--vram-clk", "5501", "--gpu-clk", "1350", "--cpu-pl1", "24", "--cpu-pl2", "24"]),
                ("v5501_g1500_c24", ["--vram-clk", "5501", "--gpu-clk", "1500", "--cpu-pl1", "24", "--cpu-pl2", "24"]),
                ("v7001_g750_c24",  ["--vram-clk", "7001", "--gpu-clk", "750",  "--cpu-pl1", "24", "--cpu-pl2", "24"]),
                ("v7001_g900_c24",  ["--vram-clk", "7001", "--gpu-clk", "900",  "--cpu-pl1", "24", "--cpu-pl2", "24"]),
                ("v7001_g1050_c24", ["--vram-clk", "7001", "--gpu-clk", "1050", "--cpu-pl1", "24", "--cpu-pl2", "24"]),
                ("v7001_g1200_c24", ["--vram-clk", "7001", "--gpu-clk", "1200", "--cpu-pl1", "24", "--cpu-pl2", "24"]),
                ("v7001_g1350_c24", ["--vram-clk", "7001", "--gpu-clk", "1350", "--cpu-pl1", "24", "--cpu-pl2", "24"]),
                ("v7001_g1500_c24", ["--vram-clk", "7001", "--gpu-clk", "1500", "--cpu-pl1", "24", "--cpu-pl2", "24"]),
                ("v8001_g750_c24",  ["--gpu-clk", "750",  "--cpu-pl1", "24", "--cpu-pl2", "24"]),
                ("v8001_g900_c24",  ["--gpu-clk", "900",  "--cpu-pl1", "24", "--cpu-pl2", "24"]),
                ("v8001_g1050_c24", ["--gpu-clk", "1050", "--cpu-pl1", "24", "--cpu-pl2", "24"]),
                ("v8001_g1200_c24", ["--gpu-clk", "1200", "--cpu-pl1", "24", "--cpu-pl2", "24"]),
                ("v8001_g1350_c24", ["--gpu-clk", "1350", "--cpu-pl1", "24", "--cpu-pl2", "24"]),
                ("v8001_g1500_c24", ["--gpu-clk", "1500", "--cpu-pl1", "24", "--cpu-pl2", "24"]),
            ]
            for name, cargs in grid_1a:
                record(run_probe(name, cargs, max_tokens=512, nonce=nonce)); nonce += 1

        # ---- Stage 1B: CPU PL1/PL2/EPP sensitivity at v7001_g1050 and v5501_g1050 ----
        if args.stage in ("1b", "all"):
            print("\n=== STAGE 1B: CPU PL1 / PL2 / EPP Sensitivity (threads=10) ===", flush=True)
            grid_1b = [
                ("v7001_g1050_c16", ["--vram-clk", "7001", "--gpu-clk", "1050", "--cpu-pl1", "16", "--cpu-pl2", "16"]),
                ("v7001_g1050_c18", ["--vram-clk", "7001", "--gpu-clk", "1050", "--cpu-pl1", "18", "--cpu-pl2", "18"]),
                ("v7001_g1050_c20", ["--vram-clk", "7001", "--gpu-clk", "1050", "--cpu-pl1", "20", "--cpu-pl2", "20"]),
                ("v7001_g1050_c22", ["--vram-clk", "7001", "--gpu-clk", "1050", "--cpu-pl1", "22", "--cpu-pl2", "22"]),
                ("v7001_g1050_c26", ["--vram-clk", "7001", "--gpu-clk", "1050", "--cpu-pl1", "26", "--cpu-pl2", "26"]),
                ("v7001_g1050_c28", ["--vram-clk", "7001", "--gpu-clk", "1050", "--cpu-pl1", "28", "--cpu-pl2", "28"]),
                ("v7001_g1050_c32", ["--vram-clk", "7001", "--gpu-clk", "1050", "--cpu-pl1", "32", "--cpu-pl2", "32"]),
                ("v7001_g1050_c38", ["--vram-clk", "7001", "--gpu-clk", "1050", "--cpu-pl1", "38", "--cpu-pl2", "38"]),
                ("v7001_g1050_c115", ["--vram-clk", "7001", "--gpu-clk", "1050"]),
                ("v5501_g1050_c20", ["--vram-clk", "5501", "--gpu-clk", "1050", "--cpu-pl1", "20", "--cpu-pl2", "20"]),
                ("v5501_g1050_c28", ["--vram-clk", "5501", "--gpu-clk", "1050", "--cpu-pl1", "28", "--cpu-pl2", "28"]),
                ("v5501_g1050_c34", ["--vram-clk", "5501", "--gpu-clk", "1050", "--cpu-pl1", "34", "--cpu-pl2", "34"]),
                ("v7001_g1050_c24_pl2_35", ["--vram-clk", "7001", "--gpu-clk", "1050", "--cpu-pl1", "24", "--cpu-pl2", "35"]),
                ("v7001_g1050_c24_eppbp", ["--vram-clk", "7001", "--gpu-clk", "1050", "--cpu-pl1", "24", "--cpu-pl2", "24", "--epp", "balance_power"]),
                ("v7001_g1050_c24_eppp",  ["--vram-clk", "7001", "--gpu-clk", "1050", "--cpu-pl1", "24", "--cpu-pl2", "24", "--epp", "performance"]),
                ("v7001_g1050_c24_noturbo", ["--vram-clk", "7001", "--gpu-clk", "1050", "--cpu-pl1", "24", "--cpu-pl2", "24", "--no-turbo", "1"]),
            ]
            for name, cargs in grid_1b:
                record(run_probe(name, cargs, max_tokens=512, nonce=nonce)); nonce += 1

        # ---- Stage 1C: CPU Thread Count under Power Cap (PL1=22W & PL1=28W at v7001_g1050) ----
        if args.stage in ("1c", "all"):
            print("\n=== STAGE 1C: CPU Thread Count under Constant CPU Power Cap ===", flush=True)
            for thr in (6, 8, 10, 12, 14):
                stop_udq4()
                cooldown(56.0, 62.0)
                start_udq4(threads=thr, log_path=os.path.join(OUT_DIR, f"srv-1c-t{thr}.log"))
                run_probe(f"warmup_t{thr}", [], max_tokens=64, nonce=nonce); nonce += 1
                for pl in (20, 24, 28):
                    cargs = ["--vram-clk", "7001", "--gpu-clk", "1050", "--cpu-pl1", str(pl), "--cpu-pl2", str(pl)]
                    record(run_probe(f"t{thr}_v7001_g1050_c{pl}", cargs, max_tokens=512, nonce=nonce)); nonce += 1
    finally:
        stop_udq4()
        safe_reset()

    print(f"\nPhase 1 complete! Wrote {len(results)} points to {out_jsonl}", flush=True)

if __name__ == "__main__":
    main()
