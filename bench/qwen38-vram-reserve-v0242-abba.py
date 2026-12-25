#!/usr/bin/env python3
"""Cooled 2-pass reversed ABBA comparing --vram-reserve-mib 128 vs 208 on
Qwen3.8-Flash-Next GSQ-RCO IQ3_XXS with Strata v0.2.42 (engine 0.1.94 + Control 0.1.94,
256K int8 KV, --kv-resident 16384, DFlash2).

Checks whether promoting 128 -> 208 MiB cleanly unlocks layer-major prefill, improves 5.3K / 36K
prefill & decode speed, lowers SEN6 max, and has zero OOMs or regressions on engine 0.1.94.
"""
import glob, json, os, re, statistics as st, subprocess, sys, threading, time, urllib.request

ROOT = "/home/sum/DEV/AI/local-llm-bench"
OUT_DIR = os.path.join(ROOT, "runs/qwen38-vram-reserve-v0242-abba")
os.makedirs(OUT_DIR, exist_ok=True)

EXE = "/home/sum/.local/share/strata/components/engine/0.1.94-linux-x86_64-cuda-cuda13/strata"
LIB_DIR = os.path.dirname(EXE)
SRV = "/home/sum/.local/share/strata/components/control/0.1.94"
TPY = f"{SRV}/python/bin/python3.12"
HF = "/home/sum/.cache/huggingface"
PACK = f"{HF}/packs/iq3_xxs"
MDIR = f"{HF}/models/ISTA-DASLab/Qwen3.8-Flash-Next-GSQ-RCO-IQ3_XXS-GGUF"
S1 = f"{MDIR}/Qwen3.8-Flash-Next-GSQ-RCO-IQ3_XXS-00001-of-00002.gguf"
S2 = f"{MDIR}/Qwen3.8-Flash-Next-GSQ-RCO-IQ3_XXS-00002-of-00002.gguf"
PROF = f"{PACK}/expert-profile-learned-snap.bin"
DF2 = f"{HF}/dflash2"

BASE_ENV = {
    "STRATA_ROUTE_TAIL_SKIP": "0",
    "STRATA_ROUTE_PRIOR": "1.5",
    "STRATA_NATIVE_DENSE_ARENA": "1",
    "STRATA_CUDA_STACK_BYTES": "256",
    "STRATA_HC_SOA128": "1",
    "STRATA_GDN_PIPE_T8": "1",
    "STRATA_KV_STREAM_FAST": "1",
}

BK = os.path.expanduser("~/DEV/AI/engines/BenchKit/src/benchkit/")
rd = lambda f: open(BK + f).read().rstrip("\n")
CHUNK = rd("jobs.py") + "\n\n" + rd("config.py")

PROMPTS = [
    ("code", "Write a Python function parse_iso8601_duration(s) that turns strings like 'P3DT4H5M6.5S' into seconds as a float. Reject invalid input with ValueError. Then write pytest tests.", 400),
    ("agent_5k", f"Below are two Python modules.\n\n### jobs.py\n{rd('jobs.py')}\n\n### config.py\n{rd('config.py')}\n\nTask: review parse_slice and slice_label in jobs.py and write corrected versions.", 400),
    ("long_38k", "Below is a large codebase snapshot. Skim it and answer the question at the end.\n\n" + "\n".join(f"### Copy {i}\n{CHUNK}" for i in range(7)) + "\n\nQuestion: What does parse_slice('0:4') return? Also list 3 edge cases in parse_slice.", 300),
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
    subprocess.run(["pkill", "-TERM", "-x", "strata-host"], stderr=subprocess.DEVNULL)
    for _ in range(25):
        if subprocess.run(["pgrep", "-f", "serve/server.py --engine strata|strata-host"], stdout=subprocess.DEVNULL).returncode != 0:
            break
        time.sleep(1)
    subprocess.run(["pkill", "-KILL", "-f", "serve/server.py --engine strata --config "], stderr=subprocess.DEVNULL)
    subprocess.run(["pkill", "-KILL", "-x", "strata-host"], stderr=subprocess.DEVNULL)
    time.sleep(1)


class Telemetry:
    def __init__(self):
        self.stop_ev = threading.Event()
        self.gpu = {}
        self.sys = {}
        self.sen6_path = next((z + "/temp" for z in sorted(glob.glob("/sys/class/thermal/thermal_zone*")) if rf(z + "/type") == "SEN6"), None)
        self.nv = None

    def start(self):
        self.nv = subprocess.Popen(
            ["nvidia-smi", "--query-gpu=power.draw,clocks.gr,memory.free", "--format=csv,noheader,nounits", "-lms", "1000"],
            stdout=subprocess.PIPE, text=True,
        )
        def gl():
            for line in self.nv.stdout:
                f = [x.strip() for x in line.split(",")]
                try:
                    self.gpu[int(time.time())] = dict(gw=float(f[0]), gclk=float(f[1]), vfree=float(f[2]))
                except (ValueError, IndexError):
                    pass
        def sl():
            while not self.stop_ev.wait(1.0):
                k = int(time.time())
                pf = [(num(f"/sys/devices/system/cpu/cpu{c}/cpufreq/scaling_cur_freq", 1000.0) or 0) for c in (0, 2, 4, 6, 8, 10)]
                self.sys[k] = dict(pmax=max(pf), sen6=num(self.sen6_path, 1000.0) if self.sen6_path else None)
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
        vf = [self.gpu[k]["vfree"] for k in secs if k in self.gpu]
        s6s = [self.sys[k]["sen6"] for k in secs if k in self.sys and self.sys[k]["sen6"] is not None]
        brk = sum(1 for k in secs if (k in self.sys and self.sys[k]["pmax"] <= 600) or (k in self.gpu and self.gpu[k]["gclk"] <= 400))
        return dict(
            gpu_w_mean=round(st.mean(gws), 2) if gws else None,
            vfree_min=round(min(vf), 0) if vf else None,
            sen6_max=round(max(s6s), 2) if s6s else None,
            brake_s=brk,
        )


def call_chat(prompt, max_tokens):
    body = json.dumps({
        "model": "qwen3.8-flash-next-iq3_xxs",
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "seed": 7,
    }).encode()
    t0 = time.time()
    req = urllib.request.Request("http://127.0.0.1:8099/v1/chat/completions", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as r:
        d = json.loads(r.read().decode())
    t1 = time.time()
    usg = d.get("usage") or {}
    return dict(t0=t0, t1=t1, wall_s=round(t1 - t0, 2), prompt_tokens=usg.get("prompt_tokens"), completion_tokens=usg.get("completion_tokens"))


def run_arm(reserve_mib, pass_idx):
    tag = f"res{reserve_mib}-p{pass_idx}"
    stop_server()
    s6_start, _ = cool_down()

    cfg_path = os.path.join(OUT_DIR, f"cfg-{tag}.json")
    srv_log = os.path.join(OUT_DIR, f"srv-{tag}.log")
    eng_log = srv_log + ".engine"
    args = [
        "--pack", PACK, "--native", S1, "--ple-gguf", S2, "--ple-io", "ram",
        "--expert-profile", PROF, "--expert-cache", "auto", "--prefill", "auto",
        "--max-context", "262144", "--kv", "int8",
        "--vram-reserve-mib", str(reserve_mib),
        "--pool-affinity", "p-cores", "--pool-workers", "5",
        "--draft", "dflash2", "--draft-model", f"{DF2}/qwen3.8-flash-next-dflash2.q4_0-selq4.pack",
        "--draft-fallback", "none", "--mtp-draft-vocab", f"{DF2}/draft_vocab.bin",
        "--spec", "6", "--draft-conf", "0.5", "--kv-resident", "16384",
    ]
    cfg = {
        "exe": EXE, "args": args, "args_written": args, "cwd": SRV,
        "tokenizer": f"{PACK}/tokenizer", "model_name": "qwen3.8-flash-next-iq3_xxs",
        "log": eng_log, "lib_dirs": [LIB_DIR], "port": 8099,
        "env": BASE_ENV, "gpu": 0, "gpus_asked": True,
    }
    json.dump(cfg, open(cfg_path, "w"), indent=1)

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
        time.sleep(2)
    if not ready:
        stop_server()
        return dict(tag=tag, arm=f"res{reserve_mib}", pass_idx=pass_idx, ok=False)

    vram_load = subprocess.check_output(["nvidia-smi", "--query-gpu=memory.used,memory.free", "--format=csv,noheader"], text=True).strip()
    call_chat("What is 17*23? Reply with just the number.", 64)
    lines_before = len(open(eng_log).read().splitlines()) if os.path.exists(eng_log) else 0

    tel = Telemetry()
    tel.start()
    reqs = []
    for pname, prompt, mt in PROMPTS:
        r = call_chat(prompt, mt)
        ws = tel.stats(r["t0"], r["t1"])
        eng_lines = open(eng_log).read().splitlines()[lines_before:]
        lines_before += len(eng_lines)
        gen_l = next((l for l in reversed(eng_lines) if "generated in" in l), "")
        pp_m = re.search(r"prompt (\d+) tokens = \d+ reused \+ (\d+) read in (\d+) ms \(([\d.]+) tok/s\)", gen_l)
        tg_m = re.search(r"(\d+) generated in (\d+) ms", gen_l)
        pp_tps = float(pp_m[4]) if pp_m else None
        tg_tps = round(int(tg_m[1]) / int(tg_m[2]) * 1000.0, 2) if tg_m else None
        lm_lines = [l for l in eng_lines if "layer-major" in l.lower() or "overflow" in l.lower() or "prefill" in l.lower()]
        rec = dict(
            prompt=pname, prompt_tokens=r["prompt_tokens"], completion_tokens=r["completion_tokens"],
            wall_s=r["wall_s"], pp_tps=pp_tps, tg_tps=tg_tps, lm_notes=lm_lines[-3:], **ws,
        )
        reqs.append(rec)
        print(f"[{tag}] {pname:9} ptok={r['prompt_tokens']} pp={pp_tps} tg={tg_tps} wall={r['wall_s']}s brk={ws['brake_s']}s SEN6={ws['sen6_max']}C vfree={ws['vfree_min']}", flush=True)
        time.sleep(0.5)
    tel.stop()

    all_eng = open(eng_log).read().splitlines()
    slots_line = next((l for l in all_eng if "expert cache " in l and "slots," in l), "")
    prefill_lines = [l for l in all_eng if "layer-major" in l.lower() or "prefill" in l.lower() or "overflow" in l.lower()][:10]
    stop_server()
    s6_end, _ = temps()

    return dict(
        tag=tag, arm=f"res{reserve_mib}", pass_idx=pass_idx, ok=True,
        vram_load=vram_load, sen6_start=round(s6_start, 1), sen6_end=round(s6_end, 1),
        slots_line=slots_line, prefill_lines=prefill_lines, reqs=reqs,
    )


def main():
    results = []
    for p in (1, 2):
        order = [128, 208] if p == 1 else [208, 128]
        for res in order:
            results.append(run_arm(res, p))
            json.dump(results, open(os.path.join(OUT_DIR, "summary.json"), "w"), indent=2)

    print("\n=== QWEN3.8 VRAM RESERVE 128 vs 208 (engine 0.1.94) ABBA SUMMARY ===", flush=True)
    for arm in ("res128", "res208"):
        rs = [r for r in results if r["arm"] == arm and r.get("ok")]
        by_p = {}
        for r in rs:
            for q in r["reqs"]:
                by_p.setdefault(q["prompt"], []).append(q)
        parts = []
        for p in ("code", "agent_5k", "long_38k"):
            qs = by_p.get(p, [])
            pp = st.mean(q["pp_tps"] for q in qs if q["pp_tps"])
            tg = st.mean(q["tg_tps"] for q in qs if q["tg_tps"])
            parts.append(f"{p}:pp={pp:.0f}/tg={tg:.1f}")
        brk = sum(q["brake_s"] for r in rs for q in r["reqs"])
        s6 = max(q["sen6_max"] for r in rs for q in r["reqs"] if q["sen6_max"])
        vf = min(q["vfree_min"] for r in rs for q in r["reqs"] if q["vfree_min"] is not None)
        print(f"{arm:8} {' | '.join(parts)} | brk={brk}s SEN6max={s6:.1f}C vfree_min={vf:.0f}MiB | {rs[0]['slots_line']}", flush=True)


if __name__ == "__main__":
    main()
