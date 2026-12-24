#!/usr/bin/env python3
"""Phase 2 & 3: Cooled 10-minute (600s) sustained thermal-equilibrium benchmark harness.

Supports:
  - udq4  : NemoChonk-Nano-95B UD-Q4_K_XL (Strata-track-a via launchers/nemochonk-nano-95b-strata-serve.sh)
  - ultra : NemoChonk-Nano-95B Ultra.strata (ncx 0.1.91 + #10604 via Control 0.1.92)
  - qwen4 : Qwen4-35B-A3B GSQ-RCO IQ3_XXS (via launchers/qwen4-35b-strata-official-serve.sh)

Enforces strict house rules:
  - Cooldown to SEN6 <= 55.5 C & CPU <= 61.5 C before every arm
  - Fresh server restart from pristine golden eprof before every arm
  - Exact 1 Hz CPU_W (RAPL energy_uj) + GPU_W + SEN6/SKIN/SEN5/SEN9 + fan + brake + PCIe telemetry
  - Always resets /usr/local/sbin/xps15-powercap on exit.
"""
import argparse, atexit, datetime, glob, json, os, shlex, subprocess, sys, threading, time, urllib.request

ROOT = os.path.expanduser("~/DEV/AI/local-llm-bench")
ENGINES = os.path.expanduser("~/DEV/AI/engines")
POWERCAP = ["sudo", "/usr/local/sbin/xps15-powercap"]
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
    return max(num(f"/sys/devices/system/cpu/cpu{c}/cpufreq/scaling_cur_freq", 1000.0) or 0.0 for c in (0, 2, 4, 6, 8, 10))

def read_fans():
    if not SMM_PATH: return None, None
    return num(SMM_PATH + "/fan1_input", 1.0), num(SMM_PATH + "/fan2_input", 1.0)

def cooldown(max_sen6=55.5, max_cpu=61.5, timeout_s=600):
    safe_reset()
    t0 = time.time()
    while True:
        s = sample_sys()
        s6 = s.get("SEN6") or 0.0
        pk = num(PKG_PATH, 1000.0) or 0.0
        if s6 <= max_sen6 and pk <= max_cpu:
            return round(time.time() - t0, 1), s6, pk
        if time.time() - t0 >= timeout_s:
            return round(time.time() - t0, 1), s6, pk
        time.sleep(4)

def stop_all_servers():
    subprocess.run([os.path.join(ROOT, "launchers/nemochonk-nano-95b-strata-serve.sh"), "stop"],
                   cwd=ROOT, capture_output=True, text=True, timeout=60)
    subprocess.run([os.path.join(ROOT, "launchers/qwen4-35b-strata-official-serve.sh"), "stop"],
                   cwd=ROOT, capture_output=True, text=True, timeout=60)
    subprocess.run(["pkill", "-TERM", "-f", "build-ncx/ncx serve"], capture_output=True)
    time.sleep(1)
    subprocess.run(["pkill", "-KILL", "-f", "build-ncx/ncx serve"], capture_output=True)

def start_server(stack, threads, log_abs):
    stop_all_servers()
    log_abs = os.path.abspath(log_abs)
    rel_log = os.path.relpath(log_abs, ROOT)
    if stack == "udq4":
        env = os.environ.copy()
        env["THREADS"] = str(threads)
        env["PORT"] = str(PORT)
        env["LOG"] = rel_log
        p = subprocess.run([os.path.join(ROOT, "launchers/nemochonk-nano-95b-strata-serve.sh")],
                           cwd=ROOT, env=env, capture_output=True, text=True, timeout=240)
        if p.returncode != 0:
            raise RuntimeError(f"udq4 start failed: {p.stdout}\n{p.stderr}")
        return "nemochonk-nano-95b-udq4kxl", None
    elif stack == "qwen4":
        env = os.environ.copy()
        env["PORT"] = str(PORT)
        env["LOG"] = rel_log
        p = subprocess.run([os.path.join(ROOT, "launchers/qwen4-35b-strata-official-serve.sh")],
                           cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)
        if p.returncode != 0:
            raise RuntimeError(f"qwen4 start failed: {p.stdout}\n{p.stderr}")
        return "qwen4-35b-a3b-gsq-iq3xxs-strata", None
    elif stack == "ultra":
        srv = "/home/sum/.local/share/strata/components/control/0.1.92"
        tpy = f"{srv}/python/bin/python3.12"
        exe = os.path.join(ENGINES, "Strata-v0240-ncx-pr10604/build-ncx/ncx")
        model = os.path.expanduser("~/DEV/AI/models/nemochonk-strata/NemoChonk-Nano-95B-A7B-Ultra.strata")
        tok = os.path.expanduser("~/DEV/AI/models/nemochonk-strata/strata-tokenizer")
        cfg_path = f"/tmp/strata-ultra-{PORT}.json"
        ncx_args = ["serve", "--model", model, "--ctx", "131072", "--kv", "q8_0"]
        if threads and int(threads) > 0:
            ncx_args += ["--cpu-experts", str(threads)]
        cfg = {
            "arch": "nemochonk", "exe": exe, "args": ncx_args, "args_written": ncx_args,
            "cwd": srv, "tokenizer": tok, "model_name": "nemochonk-ultra",
            "log": log_abs + ".engine", "lib_dirs": [], "port": PORT,
            "env": {"NCX_CPU_INT8": "1", "NCX_GPU_SAMPLE": "1"},
            "gpu": 0, "gpus_asked": True, "engine_ready_s": 240,
        }
        with open(cfg_path, "w") as f:
            json.dump(cfg, f, indent=1)
        lf = open(log_abs, "w")
        proc = subprocess.Popen(
            [tpy, "serve/server.py", "--engine", "strata", "--config", cfg_path,
             "--host", "127.0.0.1", "--port", str(PORT), "--api-monitor", "--no-api-key"],
            cwd=srv, stdout=lf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL
        )
        for _ in range(180):
            if proc.poll() is not None:
                lf.close()
                raise RuntimeError(f"ultra server died: {open(log_abs).read()[-1500:]}")
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=2) as r:
                    if b'"ok"' in r.read():
                        return "nemochonk-ultra", (proc, lf)
            except Exception:
                pass
            time.sleep(1)
        raise RuntimeError("ultra server health timeout")
    else:
        raise ValueError(f"Unknown stack: {stack}")

def build_prompts():
    src = os.path.expanduser("~/DEV/AI/engines/BenchKit/src/benchkit/")
    files = {}
    for fn in ("jobs.py", "config.py", "cli.py", "runner.py"):
        fp = os.path.join(src, fn)
        if os.path.exists(fp):
            files[fn] = open(fp).read()[:4000]
    ctx_a = f"### jobs.py\n{files.get('jobs.py','')}\n\n### config.py\n{files.get('config.py','')}"
    ctx_b = f"### cli.py\n{files.get('cli.py','')}\n\n### runner.py\n{files.get('runner.py','')}"
    p1 = (
        ctx_a + "\n\nTask: Design and implement a complete, production-grade Python async job scheduler "
        "with DAG topological execution, cycle diagnostics, per-resource semaphores, priority queues, "
        "exponential backoff with jitter, graceful cancellation, and thorough unit tests covering edge cases. "
        "Reason carefully through every subtle concurrency bug before writing the complete code."
    )
    p2 = (
        ctx_b + "\n\nTask: Implement a full recursive-descent expression parser and bytecode VM in Python "
        "supporting variables, closures, short-circuit boolean logic, floating-point + integer arithmetic, "
        "custom functions, detailed source-span error messages, constant folding optimization, and full unittest coverage. "
        "Think step by step through operator precedence, scoping, and error recovery."
    )
    p3 = (
        ctx_a[:3000] + "\n\n" + ctx_b[:3000] + "\n\nTask: Implement an in-memory transactional key-value store "
        "with MVCC snapshot isolation, write-ahead log serialization/recovery, secondary B-tree range indexes, "
        "TTL expiration, and stress tests verifying serializability and crash recovery."
    )
    return [p1, p2, p3]

PROMPTS = build_prompts()

class OneHzTelemetry:
    def __init__(self, trace_path):
        self.trace_path = trace_path
        self.stop_ev = threading.Event()
        self.rows = []
        self.gpu = {}
        self.nv = None
        self.t_nv = None
        self.t_sys = None
        self.active = False

    def start(self):
        q = "power.draw,clocks.gr,clocks.mem,pcie.link.gen.current,utilization.gpu,temperature.gpu"
        self.nv = subprocess.Popen(
            ["nvidia-smi", f"--query-gpu={q}", "--format=csv,noheader,nounits", "-lms", "1000"],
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
            t0 = prev["ts"]
            with open(self.trace_path, "w") as tf:
                while not self.stop_ev.wait(1.0):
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
                        t=round(cur["ts"] - t0, 1), ts=cur["ts"], active=self.active,
                        sen6=cur.get("SEN6"), skin=cur.get("SKIN"),
                        sen5=cur.get("SEN5"), sen9=cur.get("SEN9"), tcpu=cur.get("TCPU"),
                        cpu_w=cpu_w, pl1_w=cur.get("pl1_msr_w"), pl2_w=cur.get("pl2_msr_w"),
                        profile=cur.get("profile"), epp=cur.get("epp"), uuid=cur.get("uuid"),
                        pmax=round(read_pmax(), 0), fan1=f1, fan2=f2,
                        **self.gpu
                    )
                    self.rows.append(row)
                    tf.write(json.dumps(row) + "\n")
                    tf.flush()
        self.t_nv = threading.Thread(target=nv_loop, daemon=True)
        self.t_sys = threading.Thread(target=sys_loop, daemon=True)
        self.t_nv.start()
        time.sleep(1.1)
        self.t_sys.start()

    def stop(self):
        self.stop_ev.set()
        if self.t_sys: self.t_sys.join(timeout=3)
        if self.nv:
            try: self.nv.kill(); self.nv.wait(timeout=2)
            except Exception: pass
        return self.rows

def run_arm(stack, arm_name, cap_args, threads, duration_s, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    cs, s6_0, pk_0 = cooldown(55.5, 61.5)
    print(f"\n=== [{stack}] ARM: {arm_name} (thr={threads}, dur={duration_s}s) | cooled {cs}s -> SEN6={s6_0:.1f}C CPU={pk_0:.0f}C ===", flush=True)
    print(f"    cap_args: {cap_args}", flush=True)

    srv_log = os.path.join(out_dir, f"{arm_name}-srv.log")
    model_name, extra_handle = start_server(stack, threads, srv_log)

    # Apply cap BEFORE warmup so the entire thermal ramp matches real usage
    powercap("reset")
    if cap_args:
        powercap("apply", *cap_args)
    time.sleep(0.5)

    # Identical tiny warmup so adaptive cache & CUDA graphs are warm
    wbody = json.dumps({
        "model": model_name,
        "messages": [{"role": "user", "content": "Write a 3-line Python function to compute factorial."}],
        "max_tokens": 96, "temperature": 0.0, "seed": 1,
    }).encode()
    urllib.request.urlopen(urllib.request.Request(
        f"http://127.0.0.1:{PORT}/v1/chat/completions", data=wbody, headers={"Content-Type": "application/json"}
    ), timeout=180).read()

    # Wait briefly if warmup pushed SEN6 slightly above 56.5? No, warmup is <4s and identical for all arms.
    trace_path = os.path.join(out_dir, f"{arm_name}-trace.jsonl")
    tel = OneHzTelemetry(trace_path)
    tel.start()

    reqs = []
    t_start = time.time()
    req_idx = 0
    try:
        while time.time() - t_start < duration_s:
            prompt = f"[turn={req_idx} arm={arm_name}]\n" + PROMPTS[req_idx % len(PROMPTS)]
            # Estimate remaining time; still request up to 3500 tokens so each turn is substantial
            rem = duration_s - (time.time() - t_start)
            if rem < 20:
                break
            max_tok = 3072 if rem > 90 else max(512, int(rem * 28))
            body = {
                "model": model_name,
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": max_tok,
                "temperature": 1.0,
                "top_p": 1.0,
                "min_p": 0.005,
                "top_k": 0,
                "seed": 100 + req_idx,
                "stream": True,
                "stream_options": {"include_usage": True},
            }
            if stack == "qwen4":
                body["top_p"] = 0.95
                body["top_k"] = 20
                body["min_p"] = 0.0

            tel.active = True
            rt0 = time.time()
            t_first = None
            t_last = None
            chunks = 0
            usage = {}
            req = urllib.request.Request(
                f"http://127.0.0.1:{PORT}/v1/chat/completions",
                data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json"}
            )
            with urllib.request.urlopen(req, timeout=900) as r:
                for raw in r:
                    if not raw.startswith(b"data: ") or raw.startswith(b"data: [DONE]"):
                        continue
                    try:
                        d = json.loads(raw[6:])
                    except Exception:
                        continue
                    if d.get("usage"):
                        usage = d["usage"]
                    ch = d.get("choices") or []
                    if ch:
                        delta = ch[0].get("delta") or {}
                        if delta.get("content") or delta.get("reasoning_content") or delta.get("reasoning"):
                            now = time.time()
                            if t_first is None:
                                t_first = now
                            t_last = now
                            chunks += 1
                    # Stop cleanly right at duration_s + small grace so arms match exact wall duration!
                    if time.time() - t_start >= duration_s:
                        break
            rt_end = time.time()
            tel.active = False

            pp_tok = usage.get("prompt_tokens", 0)
            tg_tok = usage.get("completion_tokens", chunks)
            pp_s = (t_first - rt0) if t_first else (rt_end - rt0)
            tg_s = (t_last - t_first) if (t_first and t_last and t_last > t_first) else 0.01
            pp_tps = round(pp_tok / max(pp_s, 0.01), 1)
            tg_tps = round(max(tg_tok - 1, 1) / max(tg_s, 0.01), 2)
            rel_t0 = round(rt0 - t_start, 1)
            rel_t1 = round(rt_end - t_start, 1)
            reqs.append(dict(
                idx=req_idx, rel_t0=rel_t0, rel_t1=rel_t1,
                pp_tok=pp_tok, tg_tok=tg_tok, pp_s=round(pp_s, 2), tg_s=round(tg_s, 2),
                pp_tps=pp_tps, tg_tps=tg_tps
            ))
            print(f"    req#{req_idx} [{rel_t0:5.1f}..{rel_t1:5.1f}s] pp={pp_tok} ({pp_tps:5.1f} t/s) tg={tg_tok:4d} ({tg_tps:5.2f} t/s)", flush=True)
            req_idx += 1
            time.sleep(0.5)
    finally:
        rows = tel.stop()
        stop_all_servers()
        if extra_handle:
            proc, lf = extra_handle
            try: proc.terminate(); proc.wait(timeout=10)
            except Exception: pass
            lf.close()
        safe_reset()

    # Compute comprehensive metrics
    wall_s = round(time.time() - t_start, 1)
    tot_tg = sum(r["tg_tok"] for r in reqs)
    tot_tg_s = sum(r["tg_s"] for r in reqs)
    tot_pp = sum(r["pp_tok"] for r in reqs)
    tot_pp_s = sum(r["pp_s"] for r in reqs)
    overall_tg_tps = round(tot_tg / max(tot_tg_s, 0.01), 2)
    overall_pp_tps = round(tot_pp / max(tot_pp_s, 0.01), 1)
    tok_per_wall_s = round(tot_tg / max(wall_s, 0.01), 2)

    # Early (rel_t0 < 150s) vs Steady (rel_t1 > 300s) TG
    early_reqs = [r for r in reqs if r["rel_t0"] < 150]
    steady_reqs = [r for r in reqs if r["rel_t1"] >= duration_s * 0.5]
    early_tg = round(sum(r["tg_tok"] for r in early_reqs) / max(sum(r["tg_s"] for r in early_reqs), 0.01), 2) if early_reqs else overall_tg_tps
    steady_tg = round(sum(r["tg_tok"] for r in steady_reqs) / max(sum(r["tg_s"] for r in steady_reqs), 0.01), 2) if steady_reqs else overall_tg_tps

    act = [r for r in rows if r.get("active")]
    steady_rows = [r for r in act if r["t"] >= duration_s * 0.65]
    if not steady_rows: steady_rows = act

    def avg(rs, k):
        vs = [r[k] for r in rs if r.get(k) is not None]
        return round(sum(vs) / len(vs), 2) if vs else None

    def mx(rs, k):
        vs = [r[k] for r in rs if r.get(k) is not None]
        return round(max(vs), 2) if vs else None

    brk_s = sum(1 for r in act if (r.get("pmax") or 9999) <= 600)
    brk_pct = round(100.0 * brk_s / max(len(act), 1), 1)
    first_brk = next((r["t"] for r in act if (r.get("pmax") or 9999) <= 600), None)
    pcie_g1_s = sum(1 for r in act if r.get("pcie") == 1)
    uuids = sorted(set(r.get("uuid") for r in rows if r.get("uuid")))

    summary = dict(
        stack=stack, arm=arm_name, cap_args=cap_args, threads=threads,
        duration_target_s=duration_s, wall_s=wall_s, cool_s=cs,
        pre_sen6=s6_0, pre_cpu=pk_0,
        tot_tg_tok=tot_tg, tot_pp_tok=tot_pp,
        overall_tg_tps=overall_tg_tps, early_tg_tps=early_tg, steady_tg_tps=steady_tg,
        overall_pp_tps=overall_pp_tps, tok_per_wall_s=tok_per_wall_s,
        active_s=len(act), cpu_brk_s=brk_s, cpu_brk_pct=brk_pct, first_brk_s=first_brk,
        pcie_g1_s=pcie_g1_s,
        sen6_start=act[0]["sen6"] if act else None,
        sen6_max=mx(act, "sen6"),
        sen6_steady=avg(steady_rows, "sen6"),
        sen6_end=act[-1]["sen6"] if act else None,
        skin_max=mx(act, "skin"), skin_steady=avg(steady_rows, "skin"),
        sen5_max=mx(act, "sen5"), sen9_max=mx(act, "sen9"), tcpu_max=mx(act, "tcpu"),
        cpu_w_act=avg(act, "cpu_w"), gpu_w_act=avg(act, "gw"),
        tot_w_act=round((avg(act, "cpu_w") or 0) + (avg(act, "gw") or 0), 2),
        cpu_w_steady=avg(steady_rows, "cpu_w"), gpu_w_steady=avg(steady_rows, "gw"),
        gclk_act=avg(act, "gclk"), mclk_act=avg(act, "mclk"), pmax_act=avg(act, "pmax"),
        fan1_max=mx(act, "fan1"), fan2_max=mx(act, "fan2"),
        fan1_steady=avg(steady_rows, "fan1"), fan2_steady=avg(steady_rows, "fan2"),
        uuids=uuids, reqs=reqs,
        timestamp=datetime.datetime.now().isoformat(timespec="seconds"),
    )
    print(
        f"  ==> SUMMARY {arm_name}: tok={tot_tg} ({tok_per_wall_s:.2f} tok/wall_s) | "
        f"TG overall={overall_tg_tps} early={early_tg} steady={steady_tg} t/s | PP={overall_pp_tps} | "
        f"W={summary['cpu_w_act']}+{summary['gpu_w_act']}={summary['tot_w_act']}W | "
        f"SEN6={summary['sen6_start']}->{summary['sen6_max']} (steady {summary['sen6_steady']}) SKIN_max={summary['skin_max']} | "
        f"brk={brk_s}s ({brk_pct}%) G1={pcie_g1_s}s fan={summary['fan1_steady']}/{summary['fan2_steady']}",
        flush=True
    )
    return summary

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stack", choices=["udq4", "ultra", "qwen4"], required=True)
    ap.add_argument("--arms-json", required=True, help="JSON file listing arms [{name, cap_args, threads}]")
    ap.add_argument("--duration", type=int, default=600)
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()

    arms = json.load(open(args.arms_json))
    out_jsonl = os.path.join(args.out_dir, "summary.jsonl")
    for a in arms:
        s = run_arm(
            stack=args.stack,
            arm_name=a["name"],
            cap_args=a.get("cap_args", []),
            threads=a.get("threads", 10),
            duration_s=a.get("duration", args.duration),
            out_dir=args.out_dir,
        )
        with open(out_jsonl, "a") as f:
            f.write(json.dumps(s) + "\n")

if __name__ == "__main__":
    main()
