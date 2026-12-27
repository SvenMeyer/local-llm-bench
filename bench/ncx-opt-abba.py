#!/usr/bin/env python3
"""Cooled ABBA benchmark harness for Strata ncx optimization experiments (IQ3_XXS / IQ3_S).

Supports comparing arbitrary (exe, env) arms on:
  - 4 deterministic greedy (temp=0) coding/reasoning/edit/sustained prompts (zero stochastic tau noise!)
  - Optional PatchEval-sampled prompts (temp=1.0, min_p=0.005, seed=42)
  - Optional 1K & 5K prefill prompts (captures [pp-pool] PCIe GiB & GB/s + TTFT/PP tok/s)
Enforces SEN6 <= 56.0 C AND CPU <= 62.0 C before every arm pass, logs 1 Hz GPU W / SEN6 / CPU / brake_s,
and parses exact engine ms/cyc, tau, MTP acceptance, VRAM slots, and hit rate.
"""
import argparse, datetime, glob, hashlib, json, os, re, statistics as st, subprocess, sys, threading, time, urllib.request

ROOT = "/home/sum/DEV/AI/local-llm-bench"
SRV = sorted(p for p in glob.glob("/home/sum/.local/share/strata/components/control/*") if os.path.isdir(p))[-1]
TPY = f"{SRV}/python/bin/python3.12"
TOK = os.path.expanduser("~/DEV/AI/models/nemochonk-strata/strata-tokenizer")
DEFAULT_EXE = os.path.expanduser("~/DEV/AI/engines/Strata-v0244-ncx-best/build-ncx/ncx")
MODELS = {
    "iq3xxs": os.path.expanduser("~/DEV/AI/models/nemochonk-gsq-rco/NemoChonk-Nano-95B-A7B-Preview-GSQ-RCO-IQ3_XXS.gguf"),
    "iq3s": os.path.expanduser("~/DEV/AI/models/nemochonk-gsq-rco/NemoChonk-Nano-95B-A7B-Preview-GSQ-RCO-IQ3_S.gguf"),
    "iq2s": os.path.expanduser("~/DEV/AI/models/nemochonk-gsq-rco/NemoChonk-Nano-95B-A7B-Preview-GSQ-RCO-IQ2_S.gguf"),
}
DMTP5 = os.path.expanduser("~/DEV/AI/models/nemochonk-strata/NemoChonk-Nano-95B-A7B-DMTP5.strata")
POWERCAP_BIN = "/usr/local/sbin/xps15-powercap"

GREEDY_PROMPTS = [
    ("code_lru_256", "Write a well-typed Python implementation of an LRU cache with O(1) get and put using a doubly linked list and dict, plus 3 concise unit tests.", 256, 0.0, "none"),
    ("reason_raft_256", "In a 5-node Raft cluster {A, B, C, D, E} where A is leader at term 4, a network partition isolates {A, B} from {C, D, E}. Walk step-by-step through what happens to client writes, elections, and log reconciliation when the partition heals.", 256, 0.0, "none"),
    ("code_edit_256", "Refactor this Python function to add exponential backoff retries with jitter on transient HTTP 429/5xx errors and per-request timeouts:\n\n```python\ndef fetch_batch(client, urls):\n    results = []\n    for u in urls:\n        r = client.get(u)\n        results.append(r.text)\n    return results\n```\nReturn only the updated code.", 256, 0.0, "none"),
    ("sustained_512", "Design a lock-free single-producer single-consumer ring buffer in C++20 with cache-line padding and acquire/release memory ordering. Explain every memory order choice and show the complete header implementation.", 512, 0.0, "none"),
]

SAMPLED_PROMPTS = [
    ("s_code_256", GREEDY_PROMPTS[0][1], 256, 1.0, "none"),
    ("s_reason_256", GREEDY_PROMPTS[1][1], 256, 1.0, "none"),
    ("s_edit_256", GREEDY_PROMPTS[2][1], 256, 1.0, "none"),
    ("s_sust_512", GREEDY_PROMPTS[3][1], 512, 1.0, "none"),
]


def make_prefill_prompt(n_blocks):
    # Deterministic code corpus ~110 tokens per block
    blk = (
        "def process_record(idx: int, payload: dict, cache: dict) -> tuple[int, float]:\n"
        "    key = f'rec_{idx % 97}_{payload.get(\"kind\", \"default\")}'\n"
        "    if key in cache:\n"
        "        return idx, float(cache[key])\n"
        "    total = sum((i * 17 + idx) % 251 for i in range(16)) / 16.0\n"
        "    cache[key] = total\n"
        "    return idx, total\n\n"
    )
    body = "".join(f"# Block {i}\n" + blk.replace("process_record", f"process_record_{i}") for i in range(n_blocks))
    return body + "\nSummarize the return type and caching behavior of these functions in one sentence."


def rf(p):
    try:
        return open(p).read().strip()
    except OSError:
        return None


def num(p, d=1.0):
    v = rf(p)
    return int(v) / d if v and v.lstrip("-").isdigit() else None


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
            print(f"  [cool] ready: SEN6={s6:.1f}C CPU={cpu:.1f}C ({time.time()-t0:.0f}s)", flush=True)
            return s6, cpu
        if time.time() - t0 > timeout_s:
            print(f"  [cool] timeout: SEN6={s6:.1f}C CPU={cpu:.1f}C", flush=True)
            return s6, cpu
        time.sleep(5)


def stop_server():
    subprocess.run(["pkill", "-TERM", "-f", "[s]erve/server.py --engine strata --config "], stderr=subprocess.DEVNULL)
    subprocess.run(["pkill", "-TERM", "-f", "[n]cx.*serve"], stderr=subprocess.DEVNULL)
    for _ in range(20):
        if subprocess.run(["pgrep", "-f", "[s]erve/server.py --engine strata|[n]cx.*serve"], stdout=subprocess.DEVNULL).returncode != 0:
            break
        time.sleep(0.5)
    subprocess.run(["pkill", "-KILL", "-f", "[s]erve/server.py --engine strata|[n]cx.*serve"], stderr=subprocess.DEVNULL)
    subprocess.run(["sudo", "-n", POWERCAP_BIN, "reset"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(0.5)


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
            ["nvidia-smi", "--query-gpu=power.draw,clocks.gr,temperature.gpu,memory.free", "--format=csv,noheader,nounits", "-lms", "1000"],
            stdout=subprocess.PIPE, text=True,
        )
        def gl():
            for line in self.nv.stdout:
                f = [x.strip() for x in line.split(",")]
                try:
                    self.gpu[int(time.time())] = dict(gw=float(f[0]), gclk=float(f[1]), gc=float(f[2]), vfree=float(f[3]))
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
                )
        threading.Thread(target=gl, daemon=True).start()
        threading.Thread(target=sl, daemon=True).start()
        time.sleep(1.1)

    def stop(self):
        self.stop_ev.set()
        if self.nv:
            self.nv.kill()
            self.nv.wait()

    def stats(self, t0, t1):
        secs = range(int(t0), max(int(t0) + 1, int(t1) + 1))
        gws = [self.gpu[k]["gw"] for k in secs if k in self.gpu]
        vf = [self.gpu[k]["vfree"] for k in secs if k in self.gpu]
        s6s = [self.sys[k]["sen6"] for k in secs if k in self.sys and self.sys[k]["sen6"] is not None]
        brk = sum(1 for k in secs if (k in self.sys and self.sys[k]["pmax"] <= 600) or (k in self.gpu and self.gpu[k]["gclk"] <= 400))
        return dict(
            gpu_w=round(st.mean(gws), 1) if gws else None,
            vfree_min=round(min(vf), 0) if vf else None,
            sen6_start=round(s6s[0], 1) if s6s else None,
            sen6_max=round(max(s6s), 1) if s6s else None,
            sen6_end=round(s6s[-1], 1) if s6s else None,
            brake_s=brk,
        )


def call_chat(model_name, prompt, max_tokens, temp, seed=42, effort="none"):
    payload = {
        "model": model_name,
        "messages": [{"role": "user", "content": prompt}],
        "reasoning_effort": effort,
        "temperature": temp,
        "max_tokens": max_tokens,
        "seed": seed,
    }
    if temp > 0:
        payload["top_p"] = 1.0
        payload["min_p"] = 0.005
        payload["top_k"] = 0
    body = json.dumps(payload).encode()
    req = urllib.request.Request("http://127.0.0.1:8099/v1/chat/completions", body, {"Content-Type": "application/json"})
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=300) as r:
        d = json.loads(r.read().decode())
    dt = time.time() - t0
    msg = d["choices"][0]["message"]
    txt = (msg.get("reasoning_content") or "") + "\n" + (msg.get("content") or "")
    u = d.get("usage", {})
    tm = d.get("timings", {})
    return dict(
        dt=round(dt, 3),
        ptok=u.get("prompt_tokens", 0),
        ctok=u.get("completion_tokens", 0),
        pp_tps=round(tm.get("prompt_per_second", 0.0), 1),
        tg_tps=round(tm.get("predicted_per_second", 0.0), 2),
        pp_ms=round(tm.get("prompt_ms", 0.0), 1),
        tg_ms=round(tm.get("predicted_ms", 0.0), 1),
        sha12=hashlib.sha256(txt.encode()).hexdigest()[:12],
    )


def start_server(exe, model_path, model_name, env_overrides, log_path, threads=10, spec=1, powercap=0, gpu_clk=975, clean_env=False):
    stop_server()
    if powercap:
        subprocess.run(
            ["sudo", "-n", POWERCAP_BIN, "apply", "--profile", "performance", "--vram-clk", "7001",
             "--gpu-clk", str(gpu_clk), "--cpu-pl1", "19", "--cpu-pl2", "28", "--cpu-tw", "16", "--epp", "performance"],
            check=True, stdout=subprocess.DEVNULL,
        )
    base_env = {} if clean_env else {
        "NCX_CPU_INT8": "1",
        "NCX_GPU_SAMPLE": "1",
        "NCX_SPEC_SAMPLED": "1",
        "NCX_SCRATCH_MAX": "16",
        "NCX_IQ_FAST_CPU": "1",
        "NCX_IQ_W1_R4": "1",
        "NCX_IQ_W2_COL": "0",
        "NCX_IQ_BUILDERS": "1",
    }
    base_env.update({k: str(v) for k, v in env_overrides.items()})
    args = ["serve", "--model", model_path, "--ctx", "131072", "--kv", "q8_0", "--spec", str(spec), "--cpu-experts", str(threads)]
    cfg_path = "/tmp/strata-ncx-opt-abba.json"
    exe_dir = os.path.dirname(os.path.abspath(exe))
    lib_dirs = [exe_dir] if os.path.exists(os.path.join(exe_dir, "libcublas.so.13")) else []
    obj = {
        "arch": "nemochonk", "exe": exe, "args": args, "args_written": args, "cwd": SRV,
        "tokenizer": TOK, "model_name": model_name,
        "log": log_path + ".engine", "lib_dirs": lib_dirs, "port": 8099,
        "env": base_env, "gpu": 0, "gpus_asked": True, "engine_ready_s": 300,
    }
    if spec != 0:
        obj["nemochonk_dmtp5"] = DMTP5
    json.dump(obj, open(cfg_path, "w"), indent=1)
    lf = open(log_path, "w")
    proc = subprocess.Popen(
        [TPY, "serve/server.py", "--engine", "strata", "--config", cfg_path, "--host", "127.0.0.1", "--port", "8099", "--no-api-key"],
        cwd=SRV, stdout=lf, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
    )
    t0 = time.time()
    for _ in range(180):
        if proc.poll() is not None:
            lf.close()
            raise RuntimeError("Server died:\n" + open(log_path).read()[-1200:] + "\n" + (open(log_path + ".engine").read()[-1200:] if os.path.exists(log_path + ".engine") else ""))
        try:
            with urllib.request.urlopen("http://127.0.0.1:8099/health", timeout=2) as r:
                if b'"ok"' in r.read():
                    return proc, round(time.time() - t0, 1)
        except Exception:
            pass
        time.sleep(0.5)
    raise RuntimeError("Health timeout")


def parse_engine_tail(eng_path, offset):
    txt = open(eng_path).read()[offset:]
    new_off = offset + len(txt)
    m_mtp = re.findall(r"MTP_STATS used=(\d+) accepted=(\d+) drafted=(\d+) cycles=(\d+) emitted=(\d+)", txt)
    m_sp = re.findall(r"spec: .*?(\d+) tokens in (\d+) ms", txt)
    m_hit = re.findall(r"REQ_HITS hits=(\d+) lookups=(\d+) rate=([\d.]+)%", txt)
    m_pp = re.findall(r"PCIe during the prefill: ([\d.]+) GiB.*?= ([\d.]+) GiB/s \(([\d.]+) GB/s\).*?(\d+) expert copies", txt)
    out = {}
    if m_mtp:
        u, acc, dr, cyc, em = map(int, m_mtp[-1])
        out.update(mtp_used=u, mtp_acc=acc, mtp_drafted=dr, cycles=cyc, emitted=em, tau=round(em / max(cyc, 1), 3))
    if m_sp:
        tok, ms = map(int, m_sp[-1])
        out.update(eng_tok=tok, eng_ms=ms, eng_tps=round(tok * 1000.0 / max(ms, 1), 2))
        if out.get("cycles"):
            out["ms_per_cyc"] = round(ms / out["cycles"], 2)
    if m_hit:
        out["hit_pct"] = float(m_hit[-1][2])
    if m_pp:
        out["pp_pcie_gib"] = round(sum(float(x[0]) for x in m_pp), 2)
        out["pp_pcie_gbs"] = round(st.mean(float(x[2]) for x in m_pp), 2)
        out["pp_copies"] = sum(int(x[3]) for x in m_pp)
    return out, new_off


def parse_load_info(eng_path):
    txt = open(eng_path).read()
    info = {}
    m = re.search(r"trunk uploaded: ([\d.]+) GiB", txt)
    if m: info["trunk_gib"] = float(m.group(1))
    m = re.search(r"POOL (\d+) exact-size hot slots", txt)
    if m: info["hot_slots"] = int(m.group(1))
    m = re.search(r"GPU used ([\d.]+) GiB of ([\d.]+) GiB", txt)
    if m: info["gpu_used_gib"] = float(m.group(1))
    return info


def run_arm_pass(arm_name, cfg, pass_idx, quant, out_dir, mode, include_pp, powercap, gpu_clk):
    s6_0, cpu_0 = cool_down()
    log_path = os.path.abspath(os.path.join(out_dir, f"{arm_name}_p{pass_idx}.log"))
    eng_path = log_path + ".engine"
    exe = cfg.get("exe", DEFAULT_EXE)
    threads = cfg.get("threads", 14 if powercap else 10)
    spec = cfg.get("spec", 1)
    arm_quant = cfg.get("quant", quant)
    model_path = MODELS[arm_quant]
    model_name = f"nemochonk-gsq-{arm_quant}"

    print(f"\n--- [{arm_name} p{pass_idx}] env={cfg.get('env', {})} thr={threads} spec={spec} pcap={powercap} ---", flush=True)
    tel = Telemetry()
    tel.start()
    try:
        proc, load_s = start_server(exe, model_path, model_name, cfg.get("env", {}), log_path, threads=threads, spec=spec, powercap=powercap, gpu_clk=gpu_clk, clean_env=bool(cfg.get("clean_env")))
        load_info = parse_load_info(eng_path)
        print(f"  loaded in {load_s}s: {load_info}", flush=True)
        # Identical pre-warm (smoke + 64-tok warm prompt, plus optional extra warm turns for lazy caches)
        sm = call_chat(model_name, "What is 17*23? Reply with just the number.", 32, 0.0)
        call_chat(model_name, "Write a 3-line Python function to check if a number is prime.", 64, 0.0)
        if cfg.get("warm_extra"):
            for wp in GREEDY_PROMPTS[:2]:
                call_chat(model_name, wp[1], 192, 0.0)
            time.sleep(3.0)
        off = os.path.getsize(eng_path)

        prompts = list(GREEDY_PROMPTS) if mode == "greedy" else (list(SAMPLED_PROMPTS) if mode == "sampled" else list(GREEDY_PROMPTS) + list(SAMPLED_PROMPTS))
        results = []
        t_start = time.time()
        for pname, ptxt, max_tok, temp, eff in prompts:
            t0 = time.time()
            r = call_chat(model_name, ptxt, max_tok, temp, seed=42, effort=eff)
            t1 = time.time()
            em, off = parse_engine_tail(eng_path, off)
            ts = tel.stats(t0, t1)
            row = dict(prompt=pname, **r, **em, **ts)
            results.append(row)
            print(f"  {pname:16s}: tg={row['tg_tps']:5.2f} ms/cyc={str(row.get('ms_per_cyc','-')):>5s} tau={str(row.get('tau','-')):>5s} hit={str(row.get('hit_pct','-')):>5s}% W={row['gpu_w']} SEN6={row['sen6_start']}->{row['sen6_max']} brk={row['brake_s']}s sha={row['sha12']}", flush=True)

        pp_results = []
        if include_pp:
            for label, nblk in [("pp_1k", 11), ("pp_5k", 46)]:
                ptxt = make_prefill_prompt(nblk)
                t0 = time.time()
                r = call_chat(model_name, ptxt, 16, 0.0)
                t1 = time.time()
                em, off = parse_engine_tail(eng_path, off)
                ts = tel.stats(t0, t1)
                row = dict(prompt=label, **r, **em, **ts)
                pp_results.append(row)
                print(f"  {label:16s}: ptok={row['ptok']} pp={row['pp_tps']:6.1f} t/s ({row['pp_ms']/1000:.2f}s) pcie={row.get('pp_pcie_gib','-')}GiB@{row.get('pp_pcie_gbs','-')}GB/s ({row.get('pp_copies','-')} copies) brk={row['brake_s']}s", flush=True)

        t_end = time.time()
        all_ts = tel.stats(t_start, t_end)
    finally:
        tel.stop()
        stop_server()

    ms_cycs = [r["ms_per_cyc"] for r in results if r.get("ms_per_cyc")]
    tgs = [r["tg_tps"] for r in results]
    hits = [r["hit_pct"] for r in results if r.get("hit_pct")]
    taus = [r["tau"] for r in results if r.get("tau")]
    summary = dict(
        arm=arm_name, pass_idx=pass_idx, load_s=load_s, load_info=load_info,
        mean_tg=round(st.mean(tgs), 2),
        mean_ms_cyc=round(st.mean(ms_cycs), 2) if ms_cycs else None,
        mean_tau=round(st.mean(taus), 3) if taus else None,
        mean_hit=round(st.mean(hits), 2) if hits else None,
        brake_s=sum(r["brake_s"] for r in results) + sum(r["brake_s"] for r in pp_results),
        sen6_max=all_ts["sen6_max"],
        vfree_min=all_ts["vfree_min"],
        gpu_w=all_ts["gpu_w"],
        prompts=results,
        prefill=pp_results,
    )
    print(f"  ==> [{arm_name} p{pass_idx}] mean_tg={summary['mean_tg']} t/s | ms/cyc={summary['mean_ms_cyc']} | tau={summary['mean_tau']} | hit={summary['mean_hit']}% | slots={load_info.get('hot_slots')} | brk={summary['brake_s']}s", flush=True)
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True, help="JSON file with dict of {arm_name: {exe?, env?, threads?, spec?}}")
    ap.add_argument("--quant", default="iq3xxs", choices=["iq3xxs", "iq3s", "iq2s"])
    ap.add_argument("--mode", default="greedy", choices=["greedy", "sampled", "both"])
    ap.add_argument("--passes", type=int, default=2)
    ap.add_argument("--prefill", action="store_true")
    ap.add_argument("--powercap", type=int, default=0, choices=[0, 1])
    ap.add_argument("--gpu-clk", type=int, default=975)
    ap.add_argument("--out-dir", required=True)
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    arms = json.load(open(args.config))
    names = list(arms.keys())
    runs = []
    for p in range(args.passes):
        order = names if (p % 2 == 0) else list(reversed(names))
        for name in order:
            r = run_arm_pass(name, arms[name], p + 1, args.quant, args.out_dir, args.mode, args.prefill, args.powercap, args.gpu_clk)
            runs.append(r)
            json.dump(runs, open(os.path.join(args.out_dir, "all_runs.json"), "w"), indent=2)

    print("\n================ ABBA SUMMARY ================", flush=True)
    base_ms = None
    base_tg = None
    agg = {}
    for name in names:
        rs = [r for r in runs if r["arm"] == name]
        mtg = round(st.mean(r["mean_tg"] for r in rs), 2)
        mcs = [r["mean_ms_cyc"] for r in rs if r["mean_ms_cyc"]]
        mmc = round(st.mean(mcs), 2) if mcs else 0.0
        hits = [r["mean_hit"] for r in rs if r["mean_hit"] is not None]
        mhit = round(st.mean(hits), 2) if hits else 0.0
        taus = [r["mean_tau"] for r in rs if r["mean_tau"]]
        mtau = round(st.mean(taus), 3) if taus else 0.0
        slots = rs[0]["load_info"].get("hot_slots")
        trunk = rs[0]["load_info"].get("trunk_gib")
        brk = sum(r["brake_s"] for r in rs)
        pp1k = [p["pp_tps"] for r in rs for p in r["prefill"] if p["prompt"] == "pp_1k"]
        pp5k = [p["pp_tps"] for r in rs for p in r["prefill"] if p["prompt"] == "pp_5k"]
        if base_ms is None:
            base_ms, base_tg = mmc, mtg
        dms = round(100.0 * (mmc - base_ms) / base_ms, 2) if base_ms else 0.0
        dtg = round(100.0 * (mtg - base_tg) / base_tg, 2) if base_tg else 0.0
        agg[name] = dict(mean_tg=mtg, dtg_pct=dtg, mean_ms_cyc=mmc, dms_pct=dms, mean_tau=mtau, mean_hit=mhit,
                         slots=slots, trunk_gib=trunk, brake_s=brk,
                         pp1k=round(st.mean(pp1k), 1) if pp1k else None,
                         pp5k=round(st.mean(pp5k), 1) if pp5k else None)
        pp_s = f" | PP1k={agg[name]['pp1k']} PP5k={agg[name]['pp5k']}" if pp1k else ""
        print(f"  {name:18s}: TG={mtg:5.2f} ({dtg:+5.2f}%) | ms/cyc={mmc:5.2f} ({dms:+5.2f}%) | tau={mtau:.3f} | hit={mhit:5.2f}% | slots={slots} trunk={trunk}G | brk={brk}s{pp_s}", flush=True)
    json.dump(agg, open(os.path.join(args.out_dir, "summary.json"), "w"), indent=2)


if __name__ == "__main__":
    main()
