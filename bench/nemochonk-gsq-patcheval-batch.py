#!/usr/bin/env python3
"""Cooled per-task PatchEval (pilot-20-local1) runner for NemoChonk-Nano-95B GSQ-RCO (IQ3_XXS / IQ3_S)
on Strata v0.2.42 ncx (launchers/nemochonk-nano-95b-gsq-rco-serve.sh).

Enforces SEN6 <= 56.0 C AND CPU <= 62.0 C before every task, starts a fresh server with POWERCAP=1
(zero-brake g975/PL1=19/t14 by default), runs bench/patcheval-qwen4-35b.sh with 1 Hz GPU/CPU/SEN6/DIMM
telemetry, stops the server cleanly (resetting powercap on exit), and writes structured per-task JSON.

Usage:
  python3 bench/nemochonk-gsq-patcheval-batch.py --quant iq3xxs --tasks 0-19 --powercap 1
  python3 bench/nemochonk-gsq-patcheval-batch.py --quant iq3s --tasks 0-19 --powercap 1 --skip-done
"""
import argparse, datetime, glob, json, os, re, subprocess, sys, threading, time

ROOT = os.path.expanduser("~/DEV/AI/local-llm-bench")
GSQ_LAUNCHER = os.path.join(ROOT, "launchers/nemochonk-nano-95b-gsq-rco-serve.sh")
UDQ4_LAUNCHER = os.path.join(ROOT, "launchers/nemochonk-nano-95b-strata-serve.sh")
PE_WRAPPER = os.path.join(ROOT, "bench/patcheval-qwen4-35b.sh")
BK_DIR = os.path.expanduser("~/DEV/AI/engines/BenchKit")


def rf(p):
    try:
        return open(p).read().strip()
    except OSError:
        return None


def num(p, div=1.0):
    v = rf(p)
    return int(v) / div if v and v.lstrip("-").isdigit() else None


SEN6_PATH = next((z + "/temp" for z in sorted(glob.glob("/sys/class/thermal/thermal_zone*")) if rf(z + "/type") == "SEN6"), None)
PKG_PATH = next((d + "/temp1_input" for d in sorted(glob.glob("/sys/class/hwmon/hwmon*")) if rf(d + "/name") == "coretemp"), None)


def read_temps():
    return num(SEN6_PATH, 1000.0) or 0.0, num(PKG_PATH, 1000.0) or 0.0


def read_dimm_max():
    vals = []
    for d in sorted(glob.glob("/sys/class/hwmon/hwmon*")):
        if rf(d + "/name") == "spd5118":
            t = num(d + "/temp1_input", 1000.0)
            if t is not None:
                vals.append(t)
    return round(max(vals), 2) if vals else None


def cooldown(max_sen6=56.0, max_cpu=62.0, timeout_s=600):
    t0 = time.time()
    while True:
        s6, pk = read_temps()
        if s6 <= max_sen6 and pk <= max_cpu:
            return round(time.time() - t0, 1), s6, pk
        if time.time() - t0 > timeout_s:
            return round(time.time() - t0, 1), s6, pk
        time.sleep(5)


def parse_tasks(spec):
    out = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            out.extend(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    return out


def run_one_task(i, quant, out_dir, powercap, gpu_clk, pi_timeout, tag_date):
    launcher = UDQ4_LAUNCHER if quant == "udq4kxl" else GSQ_LAUNCHER
    subprocess.run([GSQ_LAUNCHER, "stop"], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run([UDQ4_LAUNCHER, "stop"], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    cs, s6_0, cpu_0 = cooldown()
    label = f"nemochonk-95b-{quant}-t{i}-{tag_date}"
    slc = f"patcheval:{i}-{i + 1}"
    print(f"\n=== PATCHEVAL t{i:02d} ({slc}, {quant}, pcap={powercap}) [cooled {cs}s: SEN6={s6_0:.1f}C CPU={cpu_0:.1f}C] ===", flush=True)

    srv_log_path = os.path.join(out_dir, f"t{i}-server.log")
    eng_log_path = srv_log_path + ".engine"
    launch_env = os.environ.copy()
    if quant == "udq4kxl":
        launch_env.update({
            "POWERCAP": str(powercap),
            "LOG": srv_log_path,
        })
    else:
        launch_env.update({
            "QUANT": quant,
            "POWERCAP": str(powercap),
            "GPU_CLK": str(gpu_clk),
            "LOG": srv_log_path,
        })

    stop = threading.Event()
    samples = []
    gpu = {}
    nv = subprocess.Popen(
        ["nvidia-smi", "--query-gpu=power.draw,clocks.gr,temperature.gpu,utilization.gpu,memory.used,memory.free",
         "--format=csv,noheader,nounits", "-lms", "1000"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
    )

    def gl():
        for l in nv.stdout:
            f = [x.strip() for x in l.split(",")]
            if len(f) >= 6:
                try:
                    gpu.update(gw=float(f[0]), gclk=float(f[1]), gc=float(f[2]),
                               gu=float(f[3]), vused=float(f[4]), vfree=float(f[5]))
                except ValueError:
                    pass

    def sl():
        while not stop.is_set():
            s6n, pkn = read_temps()
            pf = [num(f"/sys/devices/system/cpu/cpu{c}/cpufreq/scaling_cur_freq", 1000.0) or 0.0 for c in (0, 2, 4, 6, 8, 10)]
            samples.append({
                "t": round(time.time(), 1), "sen6": s6n, "cpu": pkn,
                "pmax": round(max(pf), 1), "dimm": read_dimm_max(), **gpu,
            })
            stop.wait(1.0)

    threading.Thread(target=gl, daemon=True).start()
    time.sleep(0.5)
    ts = threading.Thread(target=sl, daemon=True)
    ts.start()

    t0 = time.time()
    pe_rc = -1
    pe_out = ""
    try:
        lp = subprocess.run([launcher], cwd=ROOT, env=launch_env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=300)
        if lp.returncode != 0:
            raise RuntimeError(f"Launcher failed (rc={lp.returncode}):\n{lp.stdout[-800:]}")
        print(f"  [server] {lp.stdout.strip().splitlines()[-1]}", flush=True)

        pe_env = os.environ.copy()
        pe_env["LABEL"] = label
        pe_env["SLICE"] = slc
        pe_env["THINKING"] = "high"
        pe_env["PI_TIMEOUT"] = str(pi_timeout)
        p = subprocess.run([PE_WRAPPER], cwd=ROOT, env=pe_env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        pe_rc = p.returncode
        pe_out = p.stdout
    finally:
        wall = round(time.time() - t0, 1)
        stop.set()
        ts.join(timeout=2)
        try:
            nv.kill()
            nv.wait(timeout=2)
        except Exception:
            pass
        subprocess.run([launcher, "stop"], cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    with open(os.path.join(out_dir, f"t{i}-wrapper.log"), "w") as f:
        f.write(pe_out)
    with open(os.path.join(out_dir, f"t{i}-telemetry.jsonl"), "w") as f:
        for s in samples:
            f.write(json.dumps(s) + "\n")

    bk_log_path = os.path.join(ROOT, f"runs/benchkit-patcheval-{label}.log")
    bk_txt = open(bk_log_path).read() if os.path.exists(bk_log_path) else ""
    eng_txt = open(eng_log_path).read() if os.path.exists(eng_log_path) else ""

    status = "UNKNOWN"
    task_id = f"t{i}"
    m_st = re.search(r"\b\d+/\d+\s+(PASS|FAIL|TIMEOUT|ERROR|ERR)\s+(\S+)", bk_txt) or re.search(r"\b\d+/\d+\s+(PASS|FAIL|TIMEOUT|ERROR|ERR)\s+(\S+)", pe_out)
    if m_st:
        status = m_st.group(1)
        task_id = m_st.group(2)
    else:
        for kw in ("PASS", "FAIL", "TIMEOUT", "ERR"):
            if re.search(rf"\b{kw}\b", pe_out):
                status = kw
                break

    # Parse BenchKit saved results.json (works identically for ncx GSQ and Track-A UD-Q4_K_XL!)
    bk_saved = None
    bk_metrics = {}
    m_sv = re.search(r"Saved:\s+(\S+)", pe_out) or re.search(r"Saved:\s+(\S+)", bk_txt)
    if m_sv:
        bk_saved = os.path.join(BK_DIR, m_sv.group(1))
        rj = os.path.join(bk_saved, "results.json")
        if os.path.exists(rj):
            try:
                arr = json.load(open(rj))
                if arr and isinstance(arr, list):
                    b0 = arr[0]
                    bk_metrics = {
                        "bk_results_dir": m_sv.group(1),
                        "stream_tps": b0.get("tok_s"),
                        "agg_tps": b0.get("tok_s_aggregate"),
                        "out_tok": b0.get("total_output_tokens"),
                        "in_tok": b0.get("total_input_tokens"),
                        "gen_s": b0.get("sum_generation_time"),
                        "req_s": b0.get("sum_request_time"),
                        "bk_wall_s": b0.get("total_time"),
                        "turns": b0.get("model_turns"),
                        "loop_kills": b0.get("loop_kills", 0),
                    }
            except Exception:
                pass

    # Parse ncx REQ_HITS & spec/DONE stats from engine log (skip first smoke request)
    hits = [float(x) for x in re.findall(r"REQ_HITS hits=\d+ lookups=\d+ rate=([\d.]+)%", eng_txt)][1:]
    specs = re.findall(r"spec: .*?(\d+) tokens in (\d+) ms", eng_txt)[1:]
    tot_tg = bk_metrics.get("out_tok") or sum(int(x[0]) for x in specs)
    tot_tg_s = bk_metrics.get("gen_s") or (sum(int(x[1]) for x in specs) / 1000.0)
    weighted_tg = bk_metrics.get("stream_tps") or (round(tot_tg / tot_tg_s, 2) if tot_tg_s > 0 else 0.0)
    mean_hit = round(sum(hits) / len(hits), 1) if hits else 0.0

    s6s = [s["sen6"] for s in samples if s.get("sen6") is not None]
    cpus = [s["cpu"] for s in samples if s.get("cpu") is not None]
    dimms = [s["dimm"] for s in samples if s.get("dimm") is not None]
    act_w = [s["gw"] for s in samples if (s.get("gu") or 0) >= 10 or (s.get("gw") or 0) >= 15.0]
    vfree = [s["vfree"] for s in samples if s.get("vfree") is not None]
    cpu_brk = sum(1 for s in samples if (s.get("pmax") or 9999) <= 600)

    res = {
        "index": i, "task_id": task_id, "quant": quant, "status": status, "rc": pe_rc,
        "wall_s": wall, "cool_s": cs, "n_reqs": bk_metrics.get("turns") or len(specs),
        "tot_in_tok": bk_metrics.get("in_tok", 0), "tot_tg_tok": tot_tg,
        "gen_s": bk_metrics.get("gen_s"), "req_s": bk_metrics.get("req_s"),
        "bk_wall_s": bk_metrics.get("bk_wall_s"), "bk_results_dir": bk_metrics.get("bk_results_dir"),
        "engine_tg_tps": weighted_tg, "agg_tps": bk_metrics.get("agg_tps"), "mean_hit_pct": mean_hit,
        "sen6": f"{s6s[0]:.1f}->{max(s6s):.1f}->{s6s[-1]:.1f}" if s6s else None,
        "cpu": f"{cpus[0]:.0f}->{max(cpus):.0f}" if cpus else None,
        "dimm_max_c": max(dimms) if dimms else None,
        "gpu_w_act": round(sum(act_w) / len(act_w), 1) if act_w else None,
        "vram_free_min_mib": round(min(vfree), 0) if vfree else None,
        "cpu_brk_s": cpu_brk, "n_samples": len(samples),
        "cpu_brk_pct": round(100.0 * cpu_brk / max(len(samples), 1), 1),
        "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
    }
    with open(os.path.join(out_dir, f"t{i}-result.json"), "w") as f:
        json.dump(res, f, indent=2)
    print(
        f"  RESULT t{i:02d} ({task_id}): {status} | wall={wall}s | tg_tok={tot_tg} "
        f"eng_tg={weighted_tg} t/s hit={mean_hit}% | SEN6={res['sen6']}C W={res['gpu_w_act']}W "
        f"free={res['vram_free_min_mib']}MiB brk={cpu_brk}s ({res['cpu_brk_pct']}%)",
        flush=True,
    )
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--quant", default="iq3xxs", choices=["iq3xxs", "iq3s", "udq4kxl"])
    ap.add_argument("--tasks", default="0-19", help="Indices/ranges e.g. 0-19 or 0,1,2,7")
    ap.add_argument("--powercap", type=int, default=1, choices=[0, 1])
    ap.add_argument("--gpu-clk", type=int, default=975)
    ap.add_argument("--pi-timeout", type=int, default=1800)
    ap.add_argument("--skip-done", action="store_true", help="Skip task indices already saved with PASS/FAIL/TIMEOUT")
    ap.add_argument("--out-dir", default=None)
    args = ap.parse_args()

    tag_date = datetime.datetime.now().strftime("%Y%m%d")
    out_dir = args.out_dir or os.path.join(ROOT, f"runs/patcheval-nemochonk-gsq-{args.quant}-{tag_date}")
    os.makedirs(out_dir, exist_ok=True)
    summary_path = os.path.join(out_dir, "all_results.json")

    existing = {}
    if os.path.exists(summary_path):
        for r in json.load(open(summary_path)):
            existing[r["index"]] = r

    indices = parse_tasks(args.tasks)
    for idx in indices:
        if args.skip_done and idx in existing and existing[idx].get("status") in ("PASS", "FAIL", "TIMEOUT"):
            print(f"[skip] t{idx:02d} already done: {existing[idx]['status']} ({existing[idx]['wall_s']}s)", flush=True)
            continue
        r = run_one_task(idx, args.quant, out_dir, args.powercap, args.gpu_clk, args.pi_timeout, tag_date)
        existing[idx] = r
        ordered = [existing[k] for k in sorted(existing)]
        with open(summary_path, "w") as f:
            json.dump(ordered, f, indent=2)

    ordered = [existing[k] for k in sorted(existing)]
    passes = sum(1 for r in ordered if r.get("status") == "PASS")
    fails = sum(1 for r in ordered if r.get("status") == "FAIL")
    timeouts = sum(1 for r in ordered if r.get("status") == "TIMEOUT")
    tot_wall = sum(r.get("wall_s", 0.0) for r in ordered)
    tot_brk = sum(r.get("cpu_brk_s", 0) for r in ordered)
    tot_samp = max(1, sum(r.get("n_samples", 0) for r in ordered))
    print(
        f"\n=== PATCHEVAL SUMMARY ({args.quant}, n={len(ordered)}) ===\n"
        f"  PASS={passes}/{len(ordered)}  FAIL={fails}  TIMEOUT={timeouts}\n"
        f"  Total wall: {tot_wall/60:.1f} min  |  Total brake: {tot_brk}s ({100.0*tot_brk/tot_samp:.2f}%)\n"
        f"  Saved: {summary_path}",
        flush=True,
    )


if __name__ == "__main__":
    main()
