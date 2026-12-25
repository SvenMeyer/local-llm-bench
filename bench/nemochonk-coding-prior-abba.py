#!/usr/bin/env python3
"""Cooled 2-pass reversed ABBA A/B test of coding-workload NemoChonk routing priors (NCX_PRIOR_FILE)
vs v0.2.42 stock embedded STRP prior on NemoChonk-Nano-95B GSQ-RCO IQ3_XXS.

All evaluation prompts are 100% held-out from the agent8 + PatchEval training corpora.
Uses deterministic temp=0 on 5 held-out prompts (4 coding + 1 reasoning) to eliminate stochastic tau noise,
plus 1 sampled coding prompt (temp=0.7, seed=7). Logs exact [ncx] REQ_HITS, MTP_STATS (ms/cyc, tau),
tg_tps, wall_s, SEN6, brake_s, and DDR5 spd5118 DIMM temps.
"""
import argparse, glob, json, os, re, statistics as st, subprocess, sys, threading, time, urllib.request

ROOT = "/home/sum/DEV/AI/local-llm-bench"
OUT_DIR = os.path.join(ROOT, "runs/nemochonk-coding-prior-abba")
os.makedirs(OUT_DIR, exist_ok=True)

SRV = "/home/sum/.local/share/strata/components/control/0.1.94"
TPY = f"{SRV}/python/bin/python3.12"
TOK = os.path.expanduser("~/DEV/AI/models/nemochonk-strata/strata-tokenizer")
EXE = os.path.expanduser("~/DEV/AI/engines/Strata-v0242-ncx-best/build-ncx/ncx")
MODEL = os.path.expanduser("~/DEV/AI/models/nemochonk-gsq-rco/NemoChonk-Nano-95B-A7B-Preview-GSQ-RCO-IQ3_XXS.gguf")
DMTP5 = os.path.expanduser("~/DEV/AI/models/nemochonk-strata/NemoChonk-Nano-95B-A7B-DMTP5.strata")

BK = os.path.expanduser("~/DEV/AI/engines/BenchKit/src/benchkit/")
rd = lambda f: open(BK + f).read().rstrip("\n")

PROMPTS = [
    (
        "code_lru_256",
        "Write a well-typed Python implementation of an LRU cache with O(1) get and put using a doubly linked list and dict, plus 4 concise unit tests.",
        256,
        0.0,
    ),
    (
        "code_edit_256",
        "Refactor this Python function to add exponential backoff retries with jitter on transient HTTP 429/5xx errors and per-request timeouts:\n\n```python\ndef fetch_batch(client, urls):\n    results = []\n    for u in urls:\n        r = client.get(u)\n        results.append(r.text)\n    return results\n```\nReturn only the updated code.",
        256,
        0.0,
    ),
    (
        "code_cli_512",
        "Write a self-contained Python CLI tool (using argparse and sqlite3) that tracks local LLM benchmark runs: subcommands `add`, `list`, `compare`, and `export-csv`. Include schema creation and clean error handling.",
        512,
        0.0,
    ),
    (
        "code_review_5k",
        "Below are two Python modules from a benchmark harness.\n\n### jobs.py\n"
        + rd("jobs.py")
        + "\n\n### config.py\n"
        + rd("config.py")
        + "\n\nTask: review parse_slice and slice_label in jobs.py. List every input handled wrongly or inconsistently, then write a corrected version of both functions.",
        512,
        0.0,
    ),
    (
        "reason_raft_256",
        "In a 5-node Raft cluster {A, B, C, D, E} where A is leader at term 4, a network partition isolates {A, B} from {C, D, E}. Walk step-by-step through what happens to client writes, elections, and log reconciliation when the partition heals.",
        256,
        0.0,
    ),
    (
        "code_sampled_512",
        "Write a Python module implementing a thread-safe token-bucket rate limiter supporting burst limits, async wait(), and Prometheus-style stats export, with pytest tests.",
        512,
        0.7,
    ),
]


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
    s6 = next((int(rf(z + "/temp")) / 1000.0 for z in sorted(glob.glob("/sys/class/thermal/thermal_zone*")) if rf(z + "/type") == "SEN6"), 0.0)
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


def stop_server():
    subprocess.run(["pkill", "-TERM", "-f", "serve/server.py --engine strata --config "], stderr=subprocess.DEVNULL)
    subprocess.run(["pkill", "-TERM", "-f", "build-ncx/ncx.*serve"], stderr=subprocess.DEVNULL)
    for _ in range(20):
        if subprocess.run(["pgrep", "-f", "serve/server.py --engine strata|build-ncx/ncx.*serve"], stdout=subprocess.DEVNULL).returncode != 0:
            break
        time.sleep(1)
    subprocess.run(["pkill", "-KILL", "-f", "serve/server.py --engine strata|build-ncx/ncx.*serve"], stderr=subprocess.DEVNULL)
    time.sleep(1)


class Telemetry:
    def __init__(self):
        self.stop_ev = threading.Event()
        self.gpu = {}
        self.sys = {}
        self.sen6_path = next((z + "/temp" for z in sorted(glob.glob("/sys/class/thermal/thermal_zone*")) if rf(z + "/type") == "SEN6"), None)
        self.coretemp = next((d for d in sorted(glob.glob("/sys/class/hwmon/hwmon*")) if rf(d + "/name") == "coretemp"), None)
        self.nv = None

    def start(self):
        self.nv = subprocess.Popen(
            ["nvidia-smi", "--query-gpu=power.draw,clocks.gr,temperature.gpu", "--format=csv,noheader,nounits", "-lms", "1000"],
            stdout=subprocess.PIPE, text=True,
        )
        def gl():
            for line in self.nv.stdout:
                f = [x.strip() for x in line.split(",")]
                try:
                    self.gpu[int(time.time())] = dict(gw=float(f[0]), gclk=float(f[1]), gc=float(f[2]))
                except (ValueError, IndexError):
                    pass
        def sl():
            while not self.stop_ev.wait(1.0):
                k = int(time.time())
                pf = [(num(f"/sys/devices/system/cpu/cpu{c}/cpufreq/scaling_cur_freq", 1000.0) or 0) for c in (0, 2, 4, 6, 8, 10)]
                self.sys[k] = dict(
                    pmax=max(pf),
                    sen6=num(self.sen6_path, 1000.0) if self.sen6_path else None,
                    pkgc=num(self.coretemp + "/temp1_input", 1000.0) if self.coretemp else None,
                    dimms=read_dimms(),
                )
        threading.Thread(target=gl, daemon=True).start()
        threading.Thread(target=sl, daemon=True).start()
        time.sleep(1.2)

    def stop(self):
        self.stop_ev.set()
        if self.nv:
            self.nv.kill()
            self.nv.wait()

    def stats(self, t0, t1):
        secs = range(int(t0), max(int(t0) + 1, int(t1) + 1))
        gws = [self.gpu[k]["gw"] for k in secs if k in self.gpu]
        s6s = [self.sys[k]["sen6"] for k in secs if k in self.sys and self.sys[k]["sen6"] is not None]
        brk = sum(1 for k in secs if (k in self.sys and self.sys[k]["pmax"] <= 600) or (k in self.gpu and self.gpu[k]["gclk"] <= 400))
        dmax = {}
        for k in secs:
            if k in self.sys:
                for dk, dv in self.sys[k]["dimms"].items():
                    dmax[dk] = max(dmax.get(dk, 0.0), dv)
        return dict(
            gpu_w_mean=round(st.mean(gws), 2) if gws else None,
            sen6_max=round(max(s6s), 2) if s6s else None,
            brake_s=brk,
            dimm_max=dmax,
        )


def call_chat(prompt, max_tokens, temp):
    payload = {
        "model": "nemochonk-nano-95b-gsq-iq3xxs",
        "messages": [{"role": "user", "content": prompt}],
        "reasoning_effort": "none",
        "temperature": temp,
        "max_tokens": max_tokens,
        "seed": 7,
    }
    if temp > 0:
        payload["top_p"] = 0.95
    body = json.dumps(payload).encode()
    req = urllib.request.Request("http://127.0.0.1:8099/v1/chat/completions", body, {"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=300) as r:
        d = json.loads(r.read().decode())
    wall_s = round(time.time() - t0, 3)
    tim = d.get("timings") or {}
    usg = d.get("usage") or {}
    txt = (d["choices"][0]["message"].get("content") or "")
    return dict(
        t0=t0, t1=t0 + wall_s, wall_s=wall_s,
        prompt_tokens=usg.get("prompt_tokens"),
        completion_tokens=usg.get("completion_tokens"),
        pp_tps=round(tim.get("prompt_per_second", 0.0), 1),
        tg_tps=round(tim.get("predicted_per_second", 0.0), 2),
        tg_ms=round(tim.get("predicted_ms", 0.0), 1),
        preview=txt[:80].replace("\n", " "),
    )


def run_arm(arm_name, prior_file, pass_idx):
    tag = f"{arm_name}-p{pass_idx}"
    stop_server()
    s6_start, _ = cool_down()

    cfg_path = os.path.join(OUT_DIR, f"cfg-{tag}.json")
    srv_log = os.path.join(OUT_DIR, f"srv-{tag}.log")
    eng_log = srv_log + ".engine"
    engine_args = ["serve", "--model", MODEL, "--ctx", "131072", "--kv", "q8_0", "--spec", "1", "--cpu-experts", "10"]
    env = {
        "NCX_CPU_INT8": "1",
        "NCX_GPU_SAMPLE": "1",
        "NCX_SPEC_SAMPLED": "1",
        "NCX_SCRATCH_MAX": "16",
        "NCX_IQ_FAST_CPU": "1",
        "NCX_IQ_W1_R4": "1",
        "NCX_IQ_W2_COL": "0",
        "NCX_IQ_BUILDERS": "1",
    }
    if prior_file:
        env["NCX_PRIOR_FILE"] = prior_file
    cfg = {
        "arch": "nemochonk", "exe": EXE, "args": engine_args, "args_written": engine_args,
        "cwd": SRV, "tokenizer": TOK, "model_name": "nemochonk-nano-95b-gsq-iq3xxs",
        "log": eng_log, "lib_dirs": [], "port": 8099, "env": env,
        "gpu": 0, "gpus_asked": True, "engine_ready_s": 300, "nemochonk_dmtp5": DMTP5,
    }
    json.dump(cfg, open(cfg_path, "w"), indent=1)

    t_boot0 = time.time()
    with open(srv_log, "w") as lf:
        sp = subprocess.Popen(
            [TPY, "serve/server.py", "--engine", "strata", "--config", cfg_path, "--host", "127.0.0.1", "--port", "8099", "--no-api-key"],
            cwd=SRV, stdout=lf, stderr=subprocess.STDOUT, start_new_session=True,
        )
    ready = False
    for _ in range(180):
        if sp.poll() is not None:
            break
        try:
            with urllib.request.urlopen("http://127.0.0.1:8099/health", timeout=2) as r:
                if b'"ok"' in r.read():
                    ready = True
                    break
        except Exception:
            pass
        time.sleep(1)
    if not ready:
        stop_server()
        return dict(tag=tag, arm=arm_name, pass_idx=pass_idx, ok=False)
    boot_s = round(time.time() - t_boot0, 2)

    # Identical warmup
    w = call_chat("What is 17*23? Reply with just the number.", 32, 0.0)
    lines_before = len(open(eng_log).read().splitlines()) if os.path.exists(eng_log) else 0

    tel = Telemetry()
    tel.start()
    t_all0 = time.time()
    reqs = []
    for pname, prompt, mt, temp in PROMPTS:
        r = call_chat(prompt, mt, temp)
        ws = tel.stats(r["t0"], r["t1"])
        # Parse latest REQ_HITS & MTP_STATS from engine log
        eng_lines = open(eng_log).read().splitlines()[lines_before:]
        hit_m = [re.search(r"REQ_HITS hits=(\d+) lookups=(\d+) rate=([\d.]+)%", l) for l in eng_lines if "REQ_HITS" in l]
        mtp_m = [re.search(r"MTP_STATS used=(\d+) accepted=(\d+) drafted=(\d+) cycles=(\d+) emitted=(\d+)", l) for l in eng_lines if "MTP_STATS" in l]
        hit_rate = float(hit_m[-1][3]) if hit_m and hit_m[-1] else None
        cycles = int(mtp_m[-1][4]) if mtp_m and mtp_m[-1] else None
        emitted = int(mtp_m[-1][5]) if mtp_m and mtp_m[-1] else None
        ms_cyc = round(r["tg_ms"] / cycles, 2) if cycles and r["tg_ms"] else None
        tau = round(emitted / cycles, 3) if cycles and emitted else None
        lines_before += len(eng_lines)
        rec = dict(
            prompt=pname, temp=temp, prompt_tokens=r["prompt_tokens"], completion_tokens=r["completion_tokens"],
            pp_tps=r["pp_tps"], tg_tps=r["tg_tps"], tg_ms=r["tg_ms"], wall_s=r["wall_s"],
            hit_rate_pct=hit_rate, cycles=cycles, tau=tau, ms_cyc=ms_cyc, **ws,
        )
        reqs.append(rec)
        print(
            f"[{tag}] {pname:17} tg={r['tg_tps']:5.2f} t/s  ms/cyc={ms_cyc}  tau={tau}  "
            f"hit={hit_rate}%  pp={r['pp_tps']:6.1f}  brk={ws['brake_s']}s  SEN6={ws['sen6_max']}C",
            flush=True,
        )
        time.sleep(0.5)
    t_all1 = time.time()
    overall = tel.stats(t_all0, t_all1)
    tel.stop()

    all_eng = open(eng_log).read().splitlines()
    prior_line = next((l for l in all_eng if "routing prior:" in l), "")
    spec_line = next((l for l in all_eng if "expected hit mass" in l), "")
    experts_line = next((l for l in all_eng if "[ncx] experts:" in l), "")

    stop_server()
    s6_end, _ = temps()

    return dict(
        tag=tag, arm=arm_name, pass_idx=pass_idx, ok=True, boot_s=boot_s,
        warmup_preview=w["preview"], sen6_start=round(s6_start, 1), sen6_end=round(s6_end, 1),
        prior_line=prior_line, spec_line=spec_line, experts_line=experts_line,
        reqs=reqs, overall=overall,
    )


def main():
    arms = [
        ("stock-embedded", None),
        ("coding-prior", os.path.join(ROOT, "profiles/nemochonk-coding-prior.f32")),
        ("coding-blend", os.path.join(ROOT, "profiles/nemochonk-coding-blend-prior.f32")),
    ]
    results = []
    for p in (1, 2):
        order = arms if p == 1 else list(reversed(arms))
        for name, pf in order:
            results.append(run_arm(name, pf, p))
            json.dump(results, open(os.path.join(OUT_DIR, "summary.json"), "w"), indent=2)

    print("\n=== NEMOCHONK CODING ROUTING PRIOR ABBA SUMMARY ===", flush=True)
    for name, _ in arms:
        rs = [r for r in results if r["arm"] == name and r.get("ok")]
        all_q = [q for r in rs for q in r["reqs"]]
        code_q = [q for q in all_q if q["prompt"].startswith("code_")]
        det_code_q = [q for q in code_q if q["temp"] == 0.0]
        reas_q = [q for q in all_q if q["prompt"].startswith("reason_")]
        print(
            f"{name:16} all_tg={st.mean(q['tg_tps'] for q in all_q):5.2f} "
            f"det_code_tg={st.mean(q['tg_tps'] for q in det_code_q):5.2f} "
            f"det_code_ms/cyc={st.mean(q['ms_cyc'] for q in det_code_q if q['ms_cyc']):5.2f} "
            f"det_code_hit={st.mean(q['hit_rate_pct'] for q in det_code_q if q['hit_rate_pct'] is not None):5.2f}% "
            f"reason_tg={st.mean(q['tg_tps'] for q in reas_q):5.2f} "
            f"reason_hit={st.mean(q['hit_rate_pct'] for q in reas_q if q['hit_rate_pct'] is not None):5.2f}% "
            f"brk={sum(q['brake_s'] for q in all_q)}s",
            flush=True,
        )


if __name__ == "__main__":
    main()
