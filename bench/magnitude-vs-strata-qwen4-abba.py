#!/usr/bin/env python3
"""Cooled 2-pass reversed ABBA head-to-head: Magnitude 0.3.52 vs Strata v0.2.42 (q4_lite 0.1.94)
on Qwen4-35B-A3B GSQ-RCO IQ3_XXS (256K context, DFlash2).

Enforces SEN6 <= 56 C and CPU <= 62 C before every run, warms both adaptive caches identically,
runs exact bench/strata-throttle-trace.py prompts (2 rounds x {code, prose, 5.3k agent}), logs
per-second GPU W, SEN6, CPU pkg, P-core 400 MHz brake seconds, and DDR5 spd5118 DIMM temps.
Also runs a cooled 32K & 64K context scaling check on Magnitude at the end.
"""
import argparse, glob, hashlib, json, os, re, statistics as st, subprocess, sys, threading, time, urllib.request

ROOT = "/home/sum/DEV/AI/local-llm-bench"
MAG_BIN = os.path.expanduser("~/.magnitude/bin/magnitude")
MAG_URL = "http://127.0.0.1:10100/inference/v1/chat/completions"
MAG_MODEL = "local:qwen4-35b-a3b-gsq-rco-iq3_xxs:5c5ca03e63b9"
MAG_LOG = os.path.expanduser("~/.magnitude/logs/inference.log")

STRATA_URL = "http://127.0.0.1:8099/v1/chat/completions"
STRATA_MODEL = "qwen4-35b-a3b-gsq-iq3xxs-strata"
STRATA_EXE = "/home/sum/.local/share/strata/components/shapes/q4_lite/engine/0.1.94-linux-x86_64-cuda-cuda13/strata"
STRATA_SRV = "/home/sum/.local/share/strata/components/control/0.1.94"
STRATA_TPY = f"{STRATA_SRV}/python/bin/python3.12"
OP = "/home/sum/.cache/huggingface/packs/qwen4-35b-gsq-iq3xxs-official"
S2 = "/home/sum/.cache/huggingface/models/unsloth/Qwen4-35B-A3B-GGUF/Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf"
DF2 = "/home/sum/.cache/huggingface/dflash2"
MTPRT = "/home/sum/.cache/huggingface/packs/qwen4-35b-udq4kxl-mtp-rt-dec7-native"

STRATA_ARGS = [
    "--pack", f"{OP}/pack",
    "--native", f"{OP}/trunk40.gguf",
    "--native-dense-gguf", f"{OP}/trunk40.gguf",
    "--ple-gguf", S2,
    "--ple-io", "ram",
    "--expert-cache", "auto",
    "--prefill", "auto",
    "--max-context", "262144",
    "--kv", "int8",
    "--expert-profile", f"{OP}/pack/expert-profile-learned-snap.bin",
    "--vram-reserve-mib", "160",
    "--spec", "6",
    "--mtp", MTPRT,
    "--spec-min-p", "0.5",
    "--draft", "dflash2",
    "--draft-model", f"{DF2}/qwen4-35b-a3b-dflash2.q4_0-selq4.pack",
    "--draft-fallback", "none",
    "--mtp-draft-vocab", f"{DF2}/draft_vocab.bin",
    "--draft-conf", "0.35",
    "--draft-tap", "block-input",
    "--kv-resident", "16384",
]

STRATA_ENV = {
    "STRATA_ROUTE_TAIL_SKIP": "0",
    "STRATA_NATIVE_DENSE_ARENA": "1",
    "STRATA_CUDA_STACK_BYTES": "256",
    "STRATA_HC_SOA128": "1",
    "STRATA_GDN_PIPE_T8": "1",
    "STRATA_KV_STREAM_FAST": "1",
    "STRATA_QSA_SPLIT_ATTN": "2",
    "STRATA_PROMPT_ATTN_P2": "3",
}

BK = os.path.expanduser("~/DEV/AI/engines/BenchKit/src/benchkit/")
rd = lambda f: open(BK + f).read().rstrip("\n")
LONG = (
    "Below are two Python modules from a benchmark harness.\n\n"
    f"### jobs.py\n{rd('jobs.py')}\n\n"
    f"### config.py\n{rd('config.py')}\n\n"
    "Task: review parse_slice and slice_label in jobs.py. List every input that is handled wrongly or "
    "inconsistently, then write a corrected version of both functions and pytest cases that cover the edge cases."
)
CODE = (
    "Write a Python function parse_iso8601_duration(s) that turns strings like 'P3DT4H5M6.5S' or 'PT0.25S' "
    "into seconds as a float. Reject invalid input with ValueError. Then write pytest tests for it."
)
PROSE = (
    "Explain to a new backend engineer how a hash map handles collisions, why the load factor matters, "
    "and when you would pick open addressing over separate chaining. Use one small worked example."
)
GREEDY = (
    "Write a Python function that merges overlapping intervals in a list of [start, end] pairs. Code only."
)


def rf(p):
    try:
        return open(p).read().strip()
    except OSError:
        return None


def num(p, d=1.0):
    v = rf(p)
    return int(v) / d if v and v.lstrip("-").isdigit() else None


def read_dimms():
    out = {}
    for d in sorted(glob.glob("/sys/class/hwmon/hwmon*")):
        if rf(d + "/name") == "spd5118":
            dev = os.path.basename(os.path.realpath(d + "/device"))
            t = num(d + "/temp1_input", 1000.0)
            if t is not None:
                out[dev] = round(t, 2)
    return out


def temps():
    s6 = next(
        (int(rf(z + "/temp")) / 1000.0 for z in sorted(glob.glob("/sys/class/thermal/thermal_zone*")) if rf(z + "/type") == "SEN6"),
        0.0,
    )
    cd = next((d for d in sorted(glob.glob("/sys/class/hwmon/hwmon*")) if rf(d + "/name") == "coretemp"), None)
    cpu = int(rf(cd + "/temp1_input")) / 1000.0 if cd and rf(cd + "/temp1_input") else 0.0
    return s6, cpu


def cool_down(max_s6=56.0, max_cpu=62.0, timeout_s=360):
    t0 = time.time()
    while True:
        s6, cpu = temps()
        if s6 <= max_s6 and cpu <= max_cpu:
            print(f"[cool] ready: SEN6={s6:.1f}C CPU={cpu:.1f}C dimms={read_dimms()} (waited {time.time()-t0:.0f}s)", flush=True)
            return s6, cpu
        if time.time() - t0 > timeout_s:
            print(f"[cool] timeout: SEN6={s6:.1f}C CPU={cpu:.1f}C", flush=True)
            return s6, cpu
        time.sleep(5)


def vram_info():
    return subprocess.check_output(
        ["nvidia-smi", "--query-gpu=memory.used,memory.free", "--format=csv,noheader"], text=True
    ).strip()


def stop_strata():
    subprocess.run(["pkill", "-TERM", "-f", "serve/server.py --engine strata --config "], stderr=subprocess.DEVNULL)
    subprocess.run(["pkill", "-TERM", "-x", "strata-host"], stderr=subprocess.DEVNULL)
    for _ in range(25):
        if subprocess.run(["pgrep", "-f", "serve/server.py --engine strata|strata-host"], stdout=subprocess.DEVNULL).returncode != 0:
            break
        time.sleep(1)
    subprocess.run(["pkill", "-KILL", "-f", "serve/server.py --engine strata --config "], stderr=subprocess.DEVNULL)
    subprocess.run(["pkill", "-KILL", "-x", "strata-host"], stderr=subprocess.DEVNULL)
    time.sleep(1)


def stop_magnitude_model():
    subprocess.run([MAG_BIN, "models", "stop"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(30):
        used = int(
            subprocess.check_output(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"], text=True).strip()
        )
        if used < 200:
            break
        time.sleep(1)


class Telemetry:
    def __init__(self):
        self.stop_ev = threading.Event()
        self.gpu = {}
        self.sys = {}
        self.coretemp = next((d for d in glob.glob("/sys/class/hwmon/hwmon*") if rf(d + "/name") == "coretemp"), None)
        self.sen6_path = next(
            (z + "/temp" for z in sorted(glob.glob("/sys/class/thermal/thermal_zone*")) if rf(z + "/type") == "SEN6"),
            None,
        )
        self.nv = None
        self.threads = []

    def start(self):
        q = "power.draw,clocks.gr,clocks.mem,utilization.gpu,temperature.gpu"
        self.nv = subprocess.Popen(
            ["nvidia-smi", "--query-gpu=" + q, "--format=csv,noheader,nounits", "-lms", "1000"],
            stdout=subprocess.PIPE, text=True,
        )
        def gpu_loop():
            for line in self.nv.stdout:
                f = [x.strip() for x in line.split(",")]
                try:
                    self.gpu[int(time.time())] = dict(
                        gw=float(f[0]), gclk=float(f[1]), mclk=float(f[2]), gu=float(f[3]), gc=float(f[4])
                    )
                except (ValueError, IndexError):
                    pass

        def sys_loop():
            while not self.stop_ev.wait(1):
                k = int(time.time())
                pf = [(num(f"/sys/devices/system/cpu/cpu{c}/cpufreq/scaling_cur_freq", 1000.0) or 0) for c in (0, 2, 4, 6, 8, 10)]
                self.sys[k] = dict(
                    pmax=max(pf),
                    pkgc=num(self.coretemp + "/temp1_input", 1000.0) if self.coretemp else None,
                    sen6=num(self.sen6_path, 1000.0) if self.sen6_path else None,
                    dimms=read_dimms(),
                )

        for fn in (gpu_loop, sys_loop):
            t = threading.Thread(target=fn, daemon=True)
            t.start()
            self.threads.append(t)
        time.sleep(1.5)

    def stop(self):
        self.stop_ev.set()
        if self.nv:
            self.nv.kill()
            self.nv.wait()

    def window_stats(self, t_start, t_end):
        secs = range(int(t_start) + 1, max(int(t_start) + 2, int(t_end)))
        gws = [self.gpu[k]["gw"] for k in secs if k in self.gpu]
        gclks = [self.gpu[k]["gclk"] for k in secs if k in self.gpu]
        s6s = [self.sys[k]["sen6"] for k in secs if k in self.sys and self.sys[k]["sen6"] is not None]
        pkgs = [self.sys[k]["pkgc"] for k in secs if k in self.sys and self.sys[k]["pkgc"] is not None]
        brk = sum(
            1 for k in secs
            if (k in self.sys and self.sys[k]["pmax"] <= 600) or (k in self.gpu and self.gpu[k]["gclk"] <= 400)
        )
        dimm_max = {}
        for k in secs:
            if k in self.sys:
                for dk, dv in self.sys[k]["dimms"].items():
                    dimm_max[dk] = max(dimm_max.get(dk, 0.0), dv)
        return dict(
            gpu_w_mean=round(st.mean(gws), 2) if gws else None,
            gclk_mean=round(st.mean(gclks), 0) if gclks else None,
            sen6_max=round(max(s6s), 2) if s6s else None,
            pkgc_max=round(max(pkgs), 1) if pkgs else None,
            brake_s=brk,
            dimm_max=dimm_max,
        )


def stream_chat(url, model, prompt, max_tokens=700, seed=7, temperature=None):
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if seed is not None:
        payload["seed"] = seed
    if temperature is not None:
        payload["temperature"] = temperature
    body = json.dumps(payload).encode()
    req = urllib.request.Request(url, body, {"Content-Type": "application/json"})
    t0 = time.time()
    first = last = None
    chunks = 0
    usage = None
    timings = None
    text_parts = []
    with urllib.request.urlopen(req, timeout=900) as r:
        for raw in r:
            if not raw.startswith(b"data: ") or raw.startswith(b"data: [DONE]"):
                continue
            try:
                obj = json.loads(raw[6:])
            except Exception:
                continue
            if obj.get("usage"):
                usage = obj["usage"]
            if obj.get("timings"):
                timings = obj["timings"]
            ch = obj.get("choices") or []
            if ch:
                delta = ch[0].get("delta") or {}
                txt = delta.get("reasoning_content") or delta.get("reasoning") or delta.get("content") or ""
                if txt:
                    now = time.time()
                    first = first or now
                    last = now
                    chunks += 1
                    text_parts.append(txt)
    t_end = time.time()
    comp_toks = (usage or {}).get("completion_tokens") or chunks
    prompt_toks = (usage or {}).get("prompt_tokens")
    gen_s = (last - first) if (first and last and last > first) else max(t_end - t0, 1e-3)
    stream_tps = round(comp_toks / gen_s, 2)
    wall_s = round(t_end - t0, 3)
    ttft_s = round((first - t0), 3) if first else wall_s
    full_txt = "".join(text_parts)
    return dict(
        t0=t0, first=first or t0, last=last or t_end,
        wall_s=wall_s, ttft_s=ttft_s, gen_s=round(gen_s, 3),
        prompt_tokens=prompt_toks, completion_tokens=comp_toks,
        stream_tps=stream_tps, timings=timings,
        sha=hashlib.sha256(full_txt.encode()).hexdigest()[:12],
        text_len=len(full_txt),
    )


def run_magnitude_arm(out_dir, pass_idx, rounds, ctx="256k"):
    tag = f"magnitude-{ctx}-p{pass_idx}"
    stop_strata()
    stop_magnitude_model()
    s6_start, cpu_start = cool_down()

    subprocess.run([MAG_BIN, "models", "context", MAG_MODEL, ctx], check=True)
    log_pos = os.path.getsize(MAG_LOG) if os.path.exists(MAG_LOG) else 0
    t_load0 = time.time()
    subprocess.run([MAG_BIN, "models", "load", MAG_MODEL], check=True)
    for _ in range(240):
        st_out = subprocess.check_output([MAG_BIN, "status"], text=True)
        if "Active model    Qwen4" in st_out and "Loading" not in st_out:
            # verify ready in log
            with open(MAG_LOG, "rb") as f:
                f.seek(log_pos)
                tail = f.read().decode(errors="ignore")
            if 'residency.state="ready"' in tail:
                break
        time.sleep(1.5)
    load_s = round(time.time() - t_load0, 2)
    vram = vram_info()
    print(f"[{tag}] loaded in {load_s}s, VRAM={vram}", flush=True)

    # Identical warmup + greedy probe
    w = stream_chat(MAG_URL, MAG_MODEL, "Say hi.", max_tokens=16, seed=7)
    g = stream_chat(MAG_URL, MAG_MODEL, GREEDY, max_tokens=400, seed=7, temperature=0)
    print(f"[{tag}] warmup={w['stream_tps']} t/s, greedy={g['stream_tps']} t/s sha={g['sha']} len={g['text_len']}", flush=True)

    tel = Telemetry()
    tel.start()
    reqs = []
    t_bench0 = time.time()
    for rnd in range(1, rounds + 1):
        for pname, prompt in (("code", CODE), ("prose", PROSE), ("agent", LONG)):
            r = stream_chat(MAG_URL, MAG_MODEL, prompt, max_tokens=700, seed=7)
            ws = tel.window_stats(r["first"], r["last"])
            eng_tg = round(r["timings"]["predicted_per_second"], 2) if r["timings"] and "predicted_per_second" in r["timings"] else None
            eng_pp = round(r["timings"]["prompt_per_second"], 1) if r["timings"] and "prompt_per_second" in r["timings"] else None
            acc_n = (r["timings"] or {}).get("draft_n_accepted")
            acc_d = (r["timings"] or {}).get("draft_n")
            rec = dict(
                round=rnd, prompt=pname, stream_tps=r["stream_tps"], eng_tg=eng_tg, eng_pp=eng_pp,
                prompt_tokens=r["prompt_tokens"], completion_tokens=r["completion_tokens"],
                ttft_s=r["ttft_s"], wall_s=r["wall_s"], draft_n_accepted=acc_n, draft_n=acc_d, **ws
            )
            reqs.append(rec)
            print(
                f"[{tag}] r{rnd} {pname:5} stream={r['stream_tps']:5.1f} eng={eng_tg} pp={eng_pp} "
                f"ttft={r['ttft_s']:4.1f}s brk={ws['brake_s']}s W={ws['gpu_w_mean']} SEN6={ws['sen6_max']}C",
                flush=True,
            )
            time.sleep(0.6)
    t_bench1 = time.time()
    tel.stop()
    overall_ws = tel.window_stats(t_bench0, t_bench1)

    with open(MAG_LOG, "rb") as f:
        f.seek(log_pos)
        eng_tail = f.read().decode(errors="ignore")
    open(os.path.join(out_dir, f"mag-{tag}.log"), "w").write(eng_tail)
    bank_lines = [l for l in eng_tail.splitlines() if "expert bank:" in l or "expert engagement" in l or "the expert bank's growth ended" in l][-6:]

    stop_magnitude_model()
    s6_end, _ = temps()

    return dict(
        tag=tag, arm=f"magnitude-{ctx}", pass_idx=pass_idx, ok=True, load_s=load_s, vram=vram,
        greedy_sha=g["sha"], greedy_tps=g["stream_tps"], greedy_len=g["text_len"],
        sen6_start=round(s6_start, 1), sen6_end=round(s6_end, 1),
        reqs=reqs, overall=overall_ws, bank_lines=bank_lines,
    )


def run_strata_arm(out_dir, pass_idx, rounds):
    tag = f"strata-0194-p{pass_idx}"
    stop_magnitude_model()
    stop_strata()
    s6_start, cpu_start = cool_down()

    cfg_path = os.path.join(out_dir, f"cfg-{tag}.json")
    srv_log = os.path.join(out_dir, f"srv-{tag}.log")
    eng_log = srv_log + ".engine"
    cfg = {
        "exe": STRATA_EXE, "args": STRATA_ARGS, "args_written": STRATA_ARGS, "cwd": STRATA_SRV,
        "tokenizer": f"{OP}/pack/tokenizer", "model_name": STRATA_MODEL,
        "log": eng_log, "lib_dirs": [os.path.dirname(STRATA_EXE)], "port": 8099,
        "env": STRATA_ENV, "gpu": 0, "gpus_asked": True,
    }
    json.dump(cfg, open(cfg_path, "w"), indent=1)

    t_load0 = time.time()
    with open(srv_log, "w") as lf:
        sp = subprocess.Popen(
            [STRATA_TPY, "serve/server.py", "--engine", "strata", "--config", cfg_path, "--host", "127.0.0.1", "--port", "8099", "--no-api-key"],
            cwd=STRATA_SRV, stdout=lf, stderr=subprocess.STDOUT, start_new_session=True,
        )
    ready = False
    for _ in range(150):
        if sp.poll() is not None:
            break
        try:
            with urllib.request.urlopen("http://127.0.0.1:8099/health", timeout=2) as r:
                if b'"ok"' in r.read():
                    ready = True
                    break
        except Exception:
            pass
        time.sleep(1.0)
    if not ready:
        stop_strata()
        return dict(tag=tag, arm="strata-0194", pass_idx=pass_idx, ok=False)
    load_s = round(time.time() - t_load0, 2)
    vram = vram_info()
    print(f"[{tag}] loaded in {load_s}s, VRAM={vram}", flush=True)

    # Identical warmup + greedy probe
    w = stream_chat(STRATA_URL, STRATA_MODEL, "Say hi.", max_tokens=16, seed=7)
    g = stream_chat(STRATA_URL, STRATA_MODEL, GREEDY, max_tokens=400, seed=7, temperature=0)
    print(f"[{tag}] warmup={w['stream_tps']} t/s, greedy={g['stream_tps']} t/s sha={g['sha']} len={g['text_len']}", flush=True)
    eng_lines_before = len(open(eng_log).read().splitlines()) if os.path.exists(eng_log) else 0

    tel = Telemetry()
    tel.start()
    reqs = []
    t_bench0 = time.time()
    for rnd in range(1, rounds + 1):
        for pname, prompt in (("code", CODE), ("prose", PROSE), ("agent", LONG)):
            r = stream_chat(STRATA_URL, STRATA_MODEL, prompt, max_tokens=700, seed=7)
            ws = tel.window_stats(r["first"], r["last"])
            rec = dict(
                round=rnd, prompt=pname, stream_tps=r["stream_tps"], eng_tg=None, eng_pp=None,
                prompt_tokens=r["prompt_tokens"], completion_tokens=r["completion_tokens"],
                ttft_s=r["ttft_s"], wall_s=r["wall_s"], draft_n_accepted=None, draft_n=None, **ws
            )
            reqs.append(rec)
            print(
                f"[{tag}] r{rnd} {pname:5} stream={r['stream_tps']:5.1f} ttft={r['ttft_s']:4.1f}s "
                f"brk={ws['brake_s']}s W={ws['gpu_w_mean']} SEN6={ws['sen6_max']}C",
                flush=True,
            )
            time.sleep(0.6)
    t_bench1 = time.time()
    tel.stop()
    overall_ws = tel.window_stats(t_bench0, t_bench1)

    stop_strata()
    s6_end, _ = temps()

    eng_lines = open(eng_log).read().splitlines()
    gen_lines = [l for l in eng_lines[eng_lines_before:] if "generated in" in l]
    for rec, l in zip(reqs, gen_lines):
        m = re.search(r"(\d+) generated in (\d+) ms", l)
        if m:
            rec["eng_tg"] = round(int(m[1]) / int(m[2]) * 1000.0, 2)
        m = re.search(r"prompt (\d+) tokens = \d+ reused \+ (\d+) read in (\d+) ms \(([\d.]+) tok/s\)", l)
        if m:
            rec["eng_pp"] = round(float(m[4]), 1)
        m = re.search(r"drafts accepted (\d+) of (\d+)", l)
        if m:
            rec["draft_n_accepted"] = int(m[1])
            rec["draft_n"] = int(m[2])
    slots_line = next((l for l in eng_lines if "expert cache " in l and "slots," in l), "")

    return dict(
        tag=tag, arm="strata-0194", pass_idx=pass_idx, ok=True, load_s=load_s, vram=vram,
        greedy_sha=g["sha"], greedy_tps=g["stream_tps"], greedy_len=g["text_len"],
        sen6_start=round(s6_start, 1), sen6_end=round(s6_end, 1),
        reqs=reqs, overall=overall_ws, slots_line=slots_line,
    )


def run_magnitude_ctx_probe(out_dir):
    """Cooled long-context scaling probe on Magnitude (16K and 48K prompt at 256K ctx)."""
    stop_strata()
    stop_magnitude_model()
    s6_start, _ = cool_down()
    subprocess.run([MAG_BIN, "models", "context", MAG_MODEL, "256k"], check=True)
    log_pos = os.path.getsize(MAG_LOG) if os.path.exists(MAG_LOG) else 0
    subprocess.run([MAG_BIN, "models", "load", MAG_MODEL], check=True)
    for _ in range(240):
        with open(MAG_LOG, "rb") as f:
            f.seek(log_pos)
            tail = f.read().decode(errors="ignore")
        if 'residency.state="ready"' in tail:
            break
        time.sleep(1.5)
    stream_chat(MAG_URL, MAG_MODEL, "Say hi.", max_tokens=16, seed=7)

    base_chunk = (rd("jobs.py") + "\n" + rd("config.py") + "\n")
    tel = Telemetry()
    tel.start()
    probes = []
    for label, reps in (("ctx_16k", 3), ("ctx_48k", 9)):
        prompt = (
            "Here is a large Python codebase dump. Skim it and at the end answer one question.\n\n"
            + "\n".join(f"### Copy {i}\n{base_chunk}" for i in range(reps))
            + "\n\nQuestion: What does parse_slice return when given '0:4'? Reply concisely in 3 sentences."
        )
        r = stream_chat(MAG_URL, MAG_MODEL, prompt, max_tokens=200, seed=7)
        ws = tel.window_stats(r["t0"], r["last"])
        t = r["timings"] or {}
        rec = dict(
            label=label, prompt_tokens=r["prompt_tokens"], completion_tokens=r["completion_tokens"],
            ttft_s=r["ttft_s"], wall_s=r["wall_s"], stream_tps=r["stream_tps"],
            eng_pp=round(t["prompt_per_second"], 1) if "prompt_per_second" in t else None,
            eng_tg=round(t["predicted_per_second"], 2) if "predicted_per_second" in t else None,
            vram_after=vram_info(), **ws
        )
        probes.append(rec)
        print(f"[mag-ctx] {label} ptok={rec['prompt_tokens']} pp={rec['eng_pp']} tg={rec['eng_tg']} stream={rec['stream_tps']} ttft={rec['ttft_s']}s vram={rec['vram_after']} brk={ws['brake_s']}s", flush=True)
    tel.stop()
    with open(MAG_LOG, "rb") as f:
        f.seek(log_pos)
        open(os.path.join(out_dir, "mag-ctx-probe.log"), "w").write(f.read().decode(errors="ignore"))
    stop_magnitude_model()
    return dict(sen6_start=round(s6_start, 1), probes=probes)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=os.path.join(ROOT, "runs/magnitude-vs-strata-qwen4-abba"))
    ap.add_argument("--passes", type=int, default=2)
    ap.add_argument("--rounds", type=int, default=2)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    results = []
    for p in range(1, args.passes + 1):
        order = ["magnitude", "strata"] if p % 2 == 1 else ["strata", "magnitude"]
        for arm in order:
            if arm == "magnitude":
                results.append(run_magnitude_arm(args.out, p, args.rounds, ctx="256k"))
            else:
                results.append(run_strata_arm(args.out, p, args.rounds))
            json.dump({"abba": results}, open(os.path.join(args.out, "summary.json"), "w"), indent=2)

    ctx_probe = run_magnitude_ctx_probe(args.out)
    json.dump({"abba": results, "mag_ctx_probe": ctx_probe}, open(os.path.join(args.out, "summary.json"), "w"), indent=2)

    print("\n=== MAGNITUDE 0.3.52 vs STRATA v0.2.42 (QWEN4 IQ3_XXS 256K DFlash2) ABBA SUMMARY ===", flush=True)
    for arm in ("magnitude-256k", "strata-0194"):
        rs = [r for r in results if r["arm"] == arm and r.get("ok")]
        all_reqs = [q for r in rs for q in r["reqs"]]
        s_tps = [q["stream_tps"] for q in all_reqs]
        e_tps = [q["eng_tg"] for q in all_reqs if q["eng_tg"] is not None]
        pp5k = [q["eng_pp"] for q in all_reqs if q["prompt"] == "agent" and q["eng_pp"] is not None]
        brk = sum(q["brake_s"] for q in all_reqs)
        w = st.mean([q["gpu_w_mean"] for q in all_reqs if q["gpu_w_mean"] is not None])
        s6max = max(q["sen6_max"] for q in all_reqs if q["sen6_max"] is not None)
        acc_n = sum(q["draft_n_accepted"] or 0 for q in all_reqs)
        acc_d = sum(q["draft_n"] or 0 for q in all_reqs)
        print(
            f"{arm:16} stream_mean={st.mean(s_tps):5.1f} eng_mean={st.mean(e_tps) if e_tps else 0:5.1f} "
            f"pp5k={st.mean(pp5k) if pp5k else 0:6.1f} acc={100*acc_n/max(acc_d,1):4.1f}% "
            f"brk={brk}s W={w:4.1f} SEN6max={s6max:4.1f}C load={st.mean([r['load_s'] for r in rs]):4.1f}s",
            flush=True,
        )


if __name__ == "__main__":
    main()
