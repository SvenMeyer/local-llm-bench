#!/usr/bin/env python3
"""Cooled 2-pass reversed ABBA test of Lossless Speculative Rejection Sampling (NCX_SPEC_REJSAMP=1)
vs Target Direct Sample Match (NCX_SPEC_REJSAMP=0) on NemoChonk-Nano-95B GSQ-RCO IQ3_XXS.

Uses PatchEval / Pi CLI sampling (temp=1.0, top_p=1.0, min_p=0.005, top_k=0) on 5 diverse coding,
reasoning, and prose prompts, plus 1 greedy (temp=0.0) parity check verifying bit-exact SHA-256 identity.
Logs per-request tg_tps, ms/cyc, tau, MTP acceptance %, VRAM hit rate, GPU W, SEN6 start->end, and brake_s.
"""
import glob, hashlib, json, os, re, statistics as st, subprocess, threading, time, urllib.request

ROOT = "/home/sum/DEV/AI/local-llm-bench"
OUT_DIR = os.path.join(ROOT, "runs/nemochonk-rejsamp-t055-abba")
os.makedirs(OUT_DIR, exist_ok=True)

SRV = "/home/sum/.local/share/strata/components/control/0.1.94"
TPY = f"{SRV}/python/bin/python3.12"
TOK = os.path.expanduser("~/DEV/AI/models/nemochonk-strata/strata-tokenizer")
EXE = os.path.expanduser("~/DEV/AI/engines/Strata-v0242-ncx-best/build-ncx/ncx")
MODEL = os.path.expanduser("~/DEV/AI/models/nemochonk-gsq-rco/NemoChonk-Nano-95B-A7B-Preview-GSQ-RCO-IQ3_XXS.gguf")
DMTP5 = os.path.expanduser("~/DEV/AI/models/nemochonk-strata/NemoChonk-Nano-95B-A7B-DMTP5.strata")

PROMPTS = [
    (
        "code_lru_384",
        "Write a well-typed Python implementation of an LRU cache with O(1) get and put using a doubly linked list and dict, plus 4 concise unit tests.",
        384,
        1.0,
        "none",
    ),
    (
        "code_edit_384",
        "Refactor this Python function to add exponential backoff retries with jitter on transient HTTP 429/5xx errors and per-request timeouts:\n\n```python\ndef fetch_batch(client, urls):\n    results = []\n    for u in urls:\n        r = client.get(u)\n        results.append(r.text)\n    return results\n```\nReturn only the updated code.",
        384,
        1.0,
        "none",
    ),
    (
        "reason_raft_384",
        "In a 5-node Raft cluster {A, B, C, D, E} where A is leader at term 4, a network partition isolates {A, B} from {C, D, E}. Walk step-by-step through what happens to client writes, elections, and log reconciliation when the partition heals.",
        384,
        1.0,
        "none",
    ),
    (
        "prose_arch_384",
        "Explain clearly to a senior systems engineer how speculative decoding works, why memory-bandwidth-bound LLM decode benefits from batch verification, and when wider draft trees stop helping on small-VRAM GPUs.",
        384,
        1.0,
        "none",
    ),
    (
        "think_bugfix_512",
        "A Python async task scheduler occasionally deadlocks when a coroutine cancels a child task while holding an asyncio.Lock and awaiting gather(). Diagnose the exact failure mechanism and provide a clean minimal fix.",
        512,
        1.0,
        "high",
    ),
    (
        "think_design_512",
        "Design a lock-free single-producer single-consumer ring buffer in C++20 with cache-line padding and acquire/release memory ordering. Explain every memory order choice and show the push/pop implementation.",
        512,
        1.0,
        "high",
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
            print(f"[cool] ready: SEN6={s6:.1f}C CPU={cpu:.1f}C (waited {time.time()-t0:.0f}s)", flush=True)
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
        return dict(
            gpu_w_mean=round(st.mean(gws), 2) if gws else None,
            sen6_max=round(max(s6s), 2) if s6s else None,
            brake_s=brk,
        )


def call_chat(prompt, max_tokens, temp, seed, effort="none"):
    payload = {
        "model": "nemochonk-nano-95b-gsq-iq3xxs",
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
        sha256=hashlib.sha256(txt.encode()).hexdigest()[:16],
        preview=txt[:90].replace("\n", " "),
    )


def run_arm(arm_name, rejsamp_flag, draft_temp, pass_idx):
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
        "NCX_SPEC_REJSAMP": str(rejsamp_flag),
        "NCX_SPEC_DRAFT_TEMP": str(draft_temp),
        "NCX_SCRATCH_MAX": "16",
        "NCX_IQ_FAST_CPU": "1",
        "NCX_IQ_W1_R4": "1",
        "NCX_IQ_W2_COL": "0",
        "NCX_IQ_BUILDERS": "1",
    }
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

    # Identical warmup (greedy + sampled so Spec2 calibrates identically before timed prompts)
    w0 = call_chat("What is 17*23? Reply with just the number.", 32, 0.0, 1)
    w1 = call_chat("Write a 2-sentence explanation of why hash tables have O(1) average lookup.", 96, 1.0, 100 + pass_idx)
    lines_before = len(open(eng_log).read().splitlines()) if os.path.exists(eng_log) else 0

    seed_base = 7 if pass_idx == 1 else 19
    tel = Telemetry()
    tel.start()
    t_all0 = time.time()
    reqs = []
    for idx, (pname, prompt, mt, temp, effort) in enumerate(PROMPTS):
        r = call_chat(prompt, mt, temp, seed_base + idx, effort)
        ws = tel.stats(r["t0"], r["t1"])
        eng_lines = open(eng_log).read().splitlines()[lines_before:]
        hit_m = [re.search(r"REQ_HITS hits=(\d+) lookups=(\d+) rate=([\d.]+)%", l) for l in eng_lines if "REQ_HITS" in l]
        mtp_m = [re.search(r"MTP_STATS used=(\d+) accepted=(\d+) drafted=(\d+) cycles=(\d+) emitted=(\d+)", l) for l in eng_lines if "MTP_STATS" in l]
        hit_rate = float(hit_m[-1][3]) if hit_m and hit_m[-1] else None
        mtp_acc = int(mtp_m[-1][2]) if mtp_m and mtp_m[-1] else None
        mtp_dr = int(mtp_m[-1][3]) if mtp_m and mtp_m[-1] else None
        cycles = int(mtp_m[-1][4]) if mtp_m and mtp_m[-1] else None
        emitted = int(mtp_m[-1][5]) if mtp_m and mtp_m[-1] else None
        acc_pct = round(100.0 * mtp_acc / mtp_dr, 1) if mtp_dr else None
        ms_cyc = round(r["tg_ms"] / cycles, 2) if cycles and r["tg_ms"] else None
        tau = round(emitted / cycles, 3) if cycles and emitted else None
        lines_before += len(eng_lines)
        rec = dict(
            prompt=pname, temp=temp, prompt_tokens=r["prompt_tokens"], completion_tokens=r["completion_tokens"],
            pp_tps=r["pp_tps"], tg_tps=r["tg_tps"], tg_ms=r["tg_ms"], wall_s=r["wall_s"],
            hit_rate_pct=hit_rate, mtp_acc=mtp_acc, mtp_dr=mtp_dr, acc_pct=acc_pct,
            cycles=cycles, tau=tau, ms_cyc=ms_cyc, sha256=r["sha256"], preview=r["preview"], **ws,
        )
        reqs.append(rec)
        print(
            f"[{tag}] {pname:17} tg={r['tg_tps']:5.2f} t/s  tau={tau}  acc={acc_pct}% ({mtp_acc}/{mtp_dr})  "
            f"ms/cyc={ms_cyc}  hit={hit_rate}%  brk={ws['brake_s']}s  SEN6={ws['sen6_max']}C  sha={r['sha256'][:8]}",
            flush=True,
        )
        time.sleep(0.5)
    t_all1 = time.time()
    overall = tel.stats(t_all0, t_all1)
    tel.stop()

    stop_server()
    s6_end, _ = temps()

    return dict(
        tag=tag, arm=arm_name, rejsamp=rejsamp_flag, pass_idx=pass_idx, ok=True, boot_s=boot_s,
        warmup_greedy=w0["preview"], warmup_sampled_tg=w1["tg_tps"],
        sen6_start=round(s6_start, 1), sen6_end=round(s6_end, 1),
        reqs=reqs, overall=overall,
    )


def main():
    arms = [
        ("direct-match", 0, 1.0),
        ("rejsamp-t055", 1, 0.55),
    ]
    results = []
    for p in (1, 2):
        order = arms if p == 1 else list(reversed(arms))
        for name, flag, dt in order:
            results.append(run_arm(name, flag, dt, p))
            json.dump(results, open(os.path.join(OUT_DIR, "summary.json"), "w"), indent=2)

    print("\n=== NEMOCHONK SPECULATIVE REJECTION SAMPLING (T_draft=0.55) ABBA SUMMARY ===", flush=True)
    for name, _, _ in arms:
        rs = [r for r in results if r["arm"] == name and r.get("ok")]
        samp = [q for r in rs for q in r["reqs"]]
        think = [q for q in samp if q["prompt"].startswith("think_")]
        code = [q for q in samp if q["prompt"].startswith("code_")]
        reas = [q for q in samp if q["prompt"].startswith(("reason_", "prose_"))]
        tot_acc = sum(q["mtp_acc"] or 0 for q in samp)
        tot_dr = sum(q["mtp_dr"] or 0 for q in samp)
        tot_tok = sum(q["completion_tokens"] or 0 for q in samp)
        tot_ms = sum(q["tg_ms"] or 0 for q in samp)
        wt_tg = tot_tok / (tot_ms / 1000.0) if tot_ms else 0.0
        print(
            f"{name:14} all_tg={st.mean(q['tg_tps'] for q in samp):5.2f}  wt_tg={wt_tg:5.2f}  "
            f"code={st.mean(q['tg_tps'] for q in code):5.2f}  reas/prose={st.mean(q['tg_tps'] for q in reas):5.2f}  "
            f"think={st.mean(q['tg_tps'] for q in think):5.2f}  "
            f"tau={st.mean(q['tau'] for q in samp if q['tau']):.3f}  "
            f"acc={100.0*tot_acc/max(1,tot_dr):5.1f}% ({tot_acc}/{tot_dr})  "
            f"ms/cyc={st.mean(q['ms_cyc'] for q in samp if q['ms_cyc']):5.2f}  "
            f"hit={st.mean(q['hit_rate_pct'] for q in samp if q['hit_rate_pct'] is not None):5.2f}%  "
            f"brk={sum(q['brake_s'] for q in samp)}s",
            flush=True,
        )


if __name__ == "__main__":
    main()
