#!/usr/bin/env python3
"""Phase 4: Real Pi coding task & PatchEval benchmark harness with 1 Hz power/thermal telemetry.

Two modes:
  1) --mode pi-tasks : Runs host `pi` v1.11.0 (`--modes build --provider strata --model localhost-port-8099
                       --thinking high --mode json --no-session -p`) on multi-file repos from
                       ~/DEV/AI/engines/datasets/agent-tasks/ (e.g. t7-calc, t8-scheduler, t6-lru, t2-slugify)
                       with pristine tests/ restoration & unittest grading.
  2) --mode patcheval: Runs BenchKit PatchEval (bench/patcheval-qwen4-35b.sh, rootless Podman,
                       codemode:only + codemode-guidance prompt, hidden-test grading) on selected task indices.

Enforces cooldown (SEN6 <= 55.5 C & CPU <= 61.5 C), fresh server restart from golden eprof before every task,
applies/resets /usr/local/sbin/xps15-powercap cleanly, and logs 1 Hz CPU_W/GPU_W/SEN6/SKIN/brake telemetry.
"""
import argparse, atexit, datetime, glob, json, os, re, shutil, subprocess, sys, tempfile, threading, time, urllib.request

ROOT = os.path.expanduser("~/DEV/AI/local-llm-bench")
ENGINES = os.path.expanduser("~/DEV/AI/engines")
TASK_DIR = os.path.join(ENGINES, "datasets/agent-tasks")
POWERCAP = ["sudo", "/usr/local/sbin/xps15-powercap"]
PORT = 8099

CODEMODE_GUIDANCE = "\n".join([
    "When calling `codemode`, write tight JavaScript that keeps returned context small:",
    "- Never return raw logs, large files, or unfiltered directory/command dumps. Parse, filter, slice, and aggregate inside JavaScript first, returning only compact extracted facts or relevant lines.",
    '- Start read-heavy or exploratory scripts with `// @options: {"max_output_tokens": 2000}` unless you specifically need more.',
    '- Return compact plain text (e.g. `lines.join("\\n")`) or small summary objects—never verbose per-line `{line, text}` JSON arrays.',
    "- Batch independent reads, checks, or edits into a single script with `Promise.allSettled([...])` instead of issuing serial turns; for read-only questions, aim to gather what you need in 1–2 scripts and answer.",
    "- Remember tool shapes: `tools.read({ path, offset?, limit? })` takes an object and returns a string; `tools.bash({ command, timeout? })` returns `{ output, exit_code, truncated }` (use `.output`, never `.stdout`); use `store(k, v)` / `load(k)` to keep small state across scripts.",
])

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
    return json.loads(powercap("sample").strip().splitlines()[-1])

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

class OneHzTelemetry:
    def __init__(self, trace_path):
        self.trace_path = trace_path
        self.stop_ev = threading.Event()
        self.rows = []
        self.gpu = {}
        self.nv = None
        self.t_nv = None
        self.t_sys = None

    def start(self):
        q = "power.draw,clocks.gr,clocks.mem,pcie.link.gen.current,utilization.gpu,temperature.gpu,memory.used,memory.free"
        self.nv = subprocess.Popen(
            ["nvidia-smi", f"--query-gpu={q}", "--format=csv,noheader,nounits", "-lms", "1000"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True
        )
        def nv_loop():
            for line in self.nv.stdout:
                f = [x.strip() for x in line.split(",")]
                if len(f) >= 8:
                    try:
                        self.gpu = dict(
                            gw=float(f[0]), gclk=float(f[1]), mclk=float(f[2]),
                            pcie=int(f[3]), gu=float(f[4]), gc=float(f[5]),
                            vused=float(f[6]), vfree=float(f[7])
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
                        t=round(cur["ts"] - t0, 1), ts=cur["ts"],
                        sen6=cur.get("SEN6"), skin=cur.get("SKIN"),
                        sen5=cur.get("SEN5"), sen9=cur.get("SEN9"), tcpu=cur.get("TCPU"),
                        cpu_w=cpu_w, pl1_w=cur.get("pl1_msr_w"), pl2_w=cur.get("pl2_msr_w"),
                        profile=cur.get("profile"), uuid=cur.get("uuid"),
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

def summarize_tel(rows):
    def avg(rs, k):
        vs = [r[k] for r in rs if r.get(k) is not None]
        return round(sum(vs) / len(vs), 2) if vs else None
    def mx(rs, k):
        vs = [r[k] for r in rs if r.get(k) is not None]
        return round(max(vs), 2) if vs else None
    act = [r for r in rows if (r.get("gu") or 0) >= 10 or (r.get("gw") or 0) >= 14.0]
    brk_s = sum(1 for r in rows if (r.get("pmax") or 9999) <= 600)
    pcie_g1_s = sum(1 for r in act if r.get("pcie") == 1)
    s6s = [r["sen6"] for r in rows if r.get("sen6") is not None]
    return dict(
        n_samples=len(rows), active_s=len(act),
        cpu_brk_s=brk_s, cpu_brk_pct=round(100.0 * brk_s / max(len(rows), 1), 1),
        pcie_g1_s=pcie_g1_s,
        sen6_start=s6s[0] if s6s else None, sen6_max=mx(rows, "sen6"), sen6_end=s6s[-1] if s6s else None,
        skin_max=mx(rows, "skin"),
        cpu_w_act=avg(act, "cpu_w"), gpu_w_act=avg(act, "gw"),
        tot_w_act=round((avg(act, "cpu_w") or 0) + (avg(act, "gw") or 0), 2),
        gclk_act=avg(act, "gclk"), mclk_act=avg(act, "mclk"),
        fan1_max=mx(rows, "fan1"), fan2_max=mx(rows, "fan2"),
        vram_free_min_mib=min((r["vfree"] for r in rows if r.get("vfree") is not None), default=None),
    )

def parse_pi_jsonl(path):
    turns = 0; in_tok = 0; cache_tok = 0; out_tok = 0; cm_total = 0; cm_err = 0
    if not os.path.exists(path):
        return dict(turns=0, in_tok=0, cache_tok=0, out_tok=0, cm_total=0, cm_err=0)
    for line in open(path):
        line = line.strip()
        if not line.startswith("{"): continue
        try: d = json.loads(line)
        except Exception: continue
        tp = d.get("type")
        if tp == "turn_end":
            turns += 1
        elif tp == "message_end":
            msg = d.get("message") or {}
            if msg.get("role") == "assistant":
                u = msg.get("usage") or {}
                in_tok += int(u.get("input", 0) or 0)
                cache_tok += int(u.get("cacheRead", 0) or 0)
                out_tok += int(u.get("output", 0) or 0)
        elif tp == "tool_execution_end":
            if d.get("toolName") == "codemode":
                cm_total += 1
                if d.get("isError"):
                    cm_err += 1
    return dict(turns=turns, in_tok=in_tok, cache_tok=cache_tok, out_tok=out_tok, cm_total=cm_total, cm_err=cm_err)

def run_pi_task(stack, arm_name, cap_args, threads, task, thinking, timeout_s, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    cs, s6_0, pk_0 = cooldown(55.5, 61.5)
    print(f"\n=== [PI-TASK] {arm_name} | {stack} | {task} | thinking={thinking} | cooled {cs}s (SEN6={s6_0:.1f}C CPU={pk_0:.0f}C) ===", flush=True)

    srv_log = os.path.join(out_dir, f"{arm_name}_{task}_srv.log")
    model_name, extra_handle = start_server(stack, threads, srv_log)

    powercap("reset")
    if cap_args:
        powercap("apply", *cap_args)
    time.sleep(0.5)

    # Tiny uniform warmup
    wbody = json.dumps({
        "model": model_name,
        "messages": [{"role": "user", "content": "Reply OK."}],
        "max_tokens": 16, "temperature": 0.0, "seed": 1,
    }).encode()
    urllib.request.urlopen(urllib.request.Request(
        f"http://127.0.0.1:{PORT}/v1/chat/completions", data=wbody, headers={"Content-Type": "application/json"}
    ), timeout=180).read()

    src = os.path.join(TASK_DIR, task)
    work = tempfile.mkdtemp(prefix=f"pi_eval_{arm_name}_{task}_")
    shutil.copytree(src, work, dirs_exist_ok=True, ignore=shutil.ignore_patterns("TASK.md"))
    prompt = open(os.path.join(src, "TASK.md")).read().strip()

    jsonl_out = os.path.join(out_dir, f"{arm_name}_{task}_pi.jsonl")
    trace_out = os.path.join(out_dir, f"{arm_name}_{task}_trace.jsonl")
    tel = OneHzTelemetry(trace_out)
    tel.start()

    pi_rc = -1
    t0 = time.time()
    try:
        cmd = [
            os.path.expanduser("~/.local/bin/pi"),
            "--modes", "build",
            "--provider", "strata",
            "--model", "localhost-port-8099",
            "--thinking", thinking,
            "--mode", "json",
            "--no-session",
            "-p", prompt,
        ]
        with open(jsonl_out, "w") as jf:
            try:
                p = subprocess.run(cmd, cwd=work, stdout=jf, stderr=subprocess.STDOUT, timeout=timeout_s)
                pi_rc = p.returncode
            except subprocess.TimeoutExpired:
                pi_rc = 124
    finally:
        wall_s = round(time.time() - t0, 1)
        rows = tel.stop()
        stop_all_servers()
        if extra_handle:
            proc, lf = extra_handle
            try: proc.terminate(); proc.wait(timeout=10)
            except Exception: pass
            lf.close()
        safe_reset()

    # Restore pristine tests/ and run unittest
    pristine_tests = os.path.join(src, "tests")
    work_tests = os.path.join(work, "tests")
    if os.path.exists(pristine_tests):
        shutil.rmtree(work_tests, ignore_errors=True)
        shutil.copytree(pristine_tests, work_tests)
    ut = subprocess.run(["python3", "-m", "unittest", "discover", "-s", "tests", "-v"],
                        cwd=work, capture_output=True, text=True, timeout=60)
    passed = (ut.returncode == 0)
    shutil.rmtree(work, ignore_errors=True)

    pi_stats = parse_pi_jsonl(jsonl_out)
    tel_stats = summarize_tel(rows)
    eff_tps = round(pi_stats["out_tok"] / max(wall_s, 0.1), 2) if pi_stats["out_tok"] else 0.0

    res = dict(
        mode="pi-task", stack=stack, arm=arm_name, cap_args=cap_args, threads=threads,
        task=task, thinking=thinking, passed=passed, pi_rc=pi_rc,
        wall_s=wall_s, cool_s=cs, eff_out_tps=eff_tps,
        **pi_stats, **tel_stats,
        timestamp=datetime.datetime.now().isoformat(timespec="seconds"),
    )
    print(
        f"  ==> PI-TASK {arm_name} {task}: {'PASS' if passed else 'FAIL'} (rc={pi_rc}) | "
        f"wall={wall_s}s | turns={pi_stats['turns']} out={pi_stats['out_tok']} ({eff_tps:.1f} tok/wall_s) | "
        f"W={tel_stats['cpu_w_act']}+{tel_stats['gpu_w_act']}={tel_stats['tot_w_act']}W | "
        f"SEN6={tel_stats['sen6_start']}->{tel_stats['sen6_max']} brk={tel_stats['cpu_brk_s']}s ({tel_stats['cpu_brk_pct']}%)",
        flush=True
    )
    return res

def run_patcheval_task(stack, arm_name, cap_args, threads, task_idx, thinking, timeout_s, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    cs, s6_0, pk_0 = cooldown(55.5, 61.5)
    label = f"pc24-{arm_name}-{stack}-t{task_idx}"
    slc = f"patcheval:{task_idx}-{task_idx+1}"
    print(f"\n=== [PATCHEVAL] {arm_name} | {stack} | t{task_idx} ({slc}) | cooled {cs}s (SEN6={s6_0:.1f}C CPU={pk_0:.0f}C) ===", flush=True)

    srv_log = os.path.join(out_dir, f"{arm_name}_t{task_idx}_srv.log")
    model_name, extra_handle = start_server(stack, threads, srv_log)

    powercap("reset")
    if cap_args:
        powercap("apply", *cap_args)
    time.sleep(0.5)

    trace_out = os.path.join(out_dir, f"{arm_name}_t{task_idx}_trace.jsonl")
    tel = OneHzTelemetry(trace_out)
    tel.start()

    pe_rc = -1
    pe_out = ""
    t0 = time.time()
    try:
        pe_env = os.environ.copy()
        pe_env["LABEL"] = label
        pe_env["SLICE"] = slc
        pe_env["THINKING"] = thinking
        pe_env["PI_TIMEOUT"] = str(timeout_s)
        pe_env["BENCHKIT_PI_TOOLS"] = "+codemode"
        pe_env["BENCHKIT_PI_SETTINGS"] = json.dumps({"codemode": {"mode": "only"}})
        pe_env["BENCHKIT_PI_APPEND_PROMPT"] = CODEMODE_GUIDANCE
        p = subprocess.run(
            [os.path.join(ROOT, "bench/patcheval-qwen4-35b.sh")],
            cwd=ROOT, env=pe_env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
        )
        pe_rc = p.returncode
        pe_out = p.stdout
    finally:
        wall_s = round(time.time() - t0, 1)
        rows = tel.stop()
        stop_all_servers()
        if extra_handle:
            proc, lf = extra_handle
            try: proc.terminate(); proc.wait(timeout=10)
            except Exception: pass
            lf.close()
        safe_reset()

    with open(os.path.join(out_dir, f"{arm_name}_t{task_idx}_wrapper.log"), "w") as f:
        f.write(pe_out)

    bk_log = os.path.join(ROOT, f"runs/benchkit-patcheval-{label}.log")
    bk_txt = open(bk_log).read() if os.path.exists(bk_log) else ""
    status = "UNKNOWN"
    task_id = f"t{task_idx}"
    m_st = re.search(r"\b\d+/\d+\s+(PASS|FAIL|TIMEOUT|ERROR|ERR)\s+(\S+)", bk_txt) or \
           re.search(r"\b\d+/\d+\s+(PASS|FAIL|TIMEOUT|ERROR|ERR)\s+(\S+)", pe_out)
    if m_st:
        status, task_id = m_st.group(1), m_st.group(2)

    # Parse engine log for decode throughput
    eng_log = srv_log + ".engine"
    eng_txt = open(eng_log).read() if os.path.exists(eng_log) else ""
    reqs = re.findall(r"\[nc-http\] #(\d+) \S+ pp=(\d+) \(([\d.]+) tok/s\) tg=(\d+) \(([\d.]+) tok/s\) hit=([\d.]+)%", eng_txt)
    tot_pp = sum(int(r[1]) for r in reqs)
    tot_tg = sum(int(r[3]) for r in reqs)
    eng_tg_tps = round(tot_tg / sum(int(r[3]) / max(float(r[4]), 0.01) for r in reqs), 2) if tot_tg > 0 else None

    tel_stats = summarize_tel(rows)
    res = dict(
        mode="patcheval", stack=stack, arm=arm_name, cap_args=cap_args, threads=threads,
        task_idx=task_idx, task_id=task_id, status=status, rc=pe_rc,
        wall_s=wall_s, cool_s=cs, n_reqs=len(reqs),
        tot_pp_tok=tot_pp, tot_tg_tok=tot_tg, engine_tg_tps=eng_tg_tps,
        **tel_stats,
        timestamp=datetime.datetime.now().isoformat(timespec="seconds"),
    )
    print(
        f"  ==> PATCHEVAL {arm_name} t{task_idx} ({task_id}): {status} | wall={wall_s}s | "
        f"tg={tot_tg} ({eng_tg_tps} t/s) | W={tel_stats['cpu_w_act']}+{tel_stats['gpu_w_act']}={tel_stats['tot_w_act']}W | "
        f"SEN6={tel_stats['sen6_start']}->{tel_stats['sen6_max']} brk={tel_stats['cpu_brk_s']}s ({tel_stats['cpu_brk_pct']}%)",
        flush=True
    )
    return res

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["pi-tasks", "patcheval"], required=True)
    ap.add_argument("--stack", choices=["udq4", "ultra"], required=True)
    ap.add_argument("--arms-json", required=True)
    ap.add_argument("--tasks", required=True, help="Comma-separated task names (pi-tasks) or indices (patcheval)")
    ap.add_argument("--thinking", default="high")
    ap.add_argument("--timeout", type=int, default=1800)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--deadline", default="09:20")
    args = ap.parse_args()

    arms = json.load(open(args.arms_json))
    tasks = [x.strip() for x in args.tasks.split(",") if x.strip()]
    out_jsonl = os.path.join(args.out_dir, f"summary_{args.mode}.jsonl")
    dh, dm = map(int, args.deadline.split(":"))

    # Interleave by task (AB per task) so ambient temperature is paired per task!
    for t in tasks:
        for a in arms:
            now = datetime.datetime.now()
            if (now.hour > dh) or (now.hour == dh and now.minute >= dm):
                print(f"[DEADLINE] {now.strftime('%H:%M')} >= {args.deadline}, stopping cleanly.", flush=True)
                return
            if args.mode == "pi-tasks":
                r = run_pi_task(args.stack, a["name"], a.get("cap_args", []), a.get("threads", 10),
                                t, args.thinking, args.timeout, args.out_dir)
            else:
                r = run_patcheval_task(args.stack, a["name"], a.get("cap_args", []), a.get("threads", 10),
                                       int(t), args.thinking, args.timeout, args.out_dir)
            with open(out_jsonl, "a") as f:
                f.write(json.dumps(r) + "\n")

if __name__ == "__main__":
    main()
