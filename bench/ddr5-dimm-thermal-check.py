#!/usr/bin/env python3
"""10-minute sustained NemoChonk-Nano-95B GSQ-RCO IQ3_XXS run at stock power,
logging 1 Hz spd5118 DDR5 DIMM temps, SEN6, CPU pkg, P-core freq (400 MHz brake),
GPU W/clk/temp, AND per-request decode tok/s + ms/cycle + hit rate to determine whether
DDR5 DIMM heat (>55 C high / >65 C) causes bandwidth throttling independently of SEN6 braking.
"""
import glob, json, os, re, statistics as st, subprocess, sys, threading, time, urllib.request

ROOT = "/home/sum/DEV/AI/local-llm-bench"
OUT_DIR = os.path.join(ROOT, "runs/ddr5-dimm-10m-nemochonk")
os.makedirs(OUT_DIR, exist_ok=True)

SRV = "/home/sum/.local/share/strata/components/control/0.1.94"
TPY = f"{SRV}/python/bin/python3.12"
TOK = os.path.expanduser("~/DEV/AI/models/nemochonk-strata/strata-tokenizer")
EXE = os.path.expanduser("~/DEV/AI/engines/Strata-v0242-ncx-best/build-ncx/ncx")
MODEL = os.path.expanduser("~/DEV/AI/models/nemochonk-gsq-rco/NemoChonk-Nano-95B-A7B-Preview-GSQ-RCO-IQ3_XXS.gguf")
DMTP5 = os.path.expanduser("~/DEV/AI/models/nemochonk-strata/NemoChonk-Nano-95B-A7B-DMTP5.strata")

PROMPT = (
    "Write a thorough, self-contained Python implementation of an asynchronous job queue with "
    "SQLite persistence, exponential backoff retries, dead-letter queue, worker heartbeats, "
    "and comprehensive unit tests. Include docstrings and type annotations."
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


def main():
    stop_server()
    s6_start, _ = cool_down()

    cfg_path = os.path.join(OUT_DIR, "cfg.json")
    srv_log = os.path.join(OUT_DIR, "srv.log")
    eng_log = srv_log + ".engine"
    tel_path = os.path.join(OUT_DIR, "telemetry_1hz.jsonl")
    engine_args = ["serve", "--model", MODEL, "--ctx", "131072", "--kv", "q8_0", "--spec", "1", "--cpu-experts", "10"]
    env = {
        "NCX_CPU_INT8": "1", "NCX_GPU_SAMPLE": "1", "NCX_SPEC_SAMPLED": "1",
        "NCX_SCRATCH_MAX": "16", "NCX_IQ_FAST_CPU": "1", "NCX_IQ_W1_R4": "1",
        "NCX_IQ_W2_COL": "0", "NCX_IQ_BUILDERS": "1",
    }
    cfg = {
        "arch": "nemochonk", "exe": EXE, "args": engine_args, "args_written": engine_args,
        "cwd": SRV, "tokenizer": TOK, "model_name": "nemochonk-nano-95b-gsq-iq3xxs",
        "log": eng_log, "lib_dirs": [], "port": 8099, "env": env,
        "gpu": 0, "gpus_asked": True, "engine_ready_s": 300, "nemochonk_dmtp5": DMTP5,
    }
    json.dump(cfg, open(cfg_path, "w"), indent=1)

    with open(srv_log, "w") as lf:
        sp = subprocess.Popen(
            [TPY, "serve/server.py", "--engine", "strata", "--config", cfg_path, "--host", "127.0.0.1", "--port", "8099", "--no-api-key"],
            cwd=SRV, stdout=lf, stderr=subprocess.STDOUT, start_new_session=True,
        )
    for _ in range(180):
        try:
            with urllib.request.urlopen("http://127.0.0.1:8099/health", timeout=2) as r:
                if b'"ok"' in r.read():
                    break
        except Exception:
            pass
        time.sleep(1)

    stop_ev = threading.Event()
    sen6_path = next((z + "/temp" for z in sorted(glob.glob("/sys/class/thermal/thermal_zone*")) if rf(z + "/type") == "SEN6"), None)
    coretemp = next((d for d in sorted(glob.glob("/sys/class/hwmon/hwmon*")) if rf(d + "/name") == "coretemp"), None)
    gpu_latest = {}
    samples = []
    nv = subprocess.Popen(
        ["nvidia-smi", "--query-gpu=power.draw,clocks.gr,temperature.gpu", "--format=csv,noheader,nounits", "-lms", "1000"],
        stdout=subprocess.PIPE, text=True,
    )

    def gl():
        for line in nv.stdout:
            f = [x.strip() for x in line.split(",")]
            try:
                gpu_latest.update(gw=float(f[0]), gclk=float(f[1]), gc=float(f[2]))
            except (ValueError, IndexError):
                pass

    def sl():
        with open(tel_path, "w") as tf:
            while not stop_ev.wait(1.0):
                pf = [(num(f"/sys/devices/system/cpu/cpu{c}/cpufreq/scaling_cur_freq", 1000.0) or 0) for c in (0, 2, 4, 6, 8, 10)]
                rec = dict(
                    t=round(time.time(), 2),
                    pmax=max(pf),
                    pkgc=num(coretemp + "/temp1_input", 1000.0) if coretemp else None,
                    sen6=num(sen6_path, 1000.0) if sen6_path else None,
                    dimms=read_dimms(),
                    **gpu_latest,
                )
                samples.append(rec)
                tf.write(json.dumps(rec) + "\n")
                tf.flush()

    threading.Thread(target=gl, daemon=True).start()
    threading.Thread(target=sl, daemon=True).start()
    time.sleep(1.5)

    t_run0 = time.time()
    turns = []
    lines_seen = 0
    idx = 0
    try:
        while time.time() - t_run0 < 600.0:
            idx += 1
            body = json.dumps({
                "model": "nemochonk-nano-95b-gsq-iq3xxs",
                "messages": [{"role": "user", "content": f"Variant #{idx}: " + PROMPT}],
                "reasoning_effort": "none",
                "temperature": 0.0,
                "max_tokens": 768,
                "seed": 7,
            }).encode()
            t0 = time.time()
            req = urllib.request.Request("http://127.0.0.1:8099/v1/chat/completions", body, {"Content-Type": "application/json"})
            with urllib.request.urlopen(req, timeout=300) as r:
                d = json.loads(r.read().decode())
            t1 = time.time()
            tim = d.get("timings") or {}
            tg = round(tim.get("predicted_per_second", 0.0), 2)
            tg_ms = tim.get("predicted_ms", 0.0)

            eng_lines = open(eng_log).read().splitlines()[lines_seen:]
            lines_seen += len(eng_lines)
            hit_m = [re.search(r"REQ_HITS hits=(\d+) lookups=(\d+) rate=([\d.]+)%", l) for l in eng_lines if "REQ_HITS" in l]
            mtp_m = [re.search(r"MTP_STATS used=(\d+) accepted=(\d+) drafted=(\d+) cycles=(\d+) emitted=(\d+)", l) for l in eng_lines if "MTP_STATS" in l]
            hit = float(hit_m[-1][3]) if hit_m and hit_m[-1] else None
            cyc = int(mtp_m[-1][4]) if mtp_m and mtp_m[-1] else None
            ms_cyc = round(tg_ms / cyc, 2) if cyc and tg_ms else None

            win = [s for s in samples if t0 <= s["t"] <= t1]
            brk = sum(1 for s in win if s["pmax"] <= 600 or (s.get("gclk") or 9999) <= 400)
            s6_max = max((s["sen6"] for s in win if s["sen6"] is not None), default=None)
            d50_max = max((s["dimms"].get("17-0050", 0) for s in win), default=None)
            d52_max = max((s["dimms"].get("17-0052", 0) for s in win), default=None)
            gw_mean = round(st.mean(s["gw"] for s in win if s.get("gw") is not None), 1) if win else None
            rec = dict(
                turn=idx, elapsed_s=round(t1 - t_run0, 1), tg_tps=tg, ms_cyc=ms_cyc, hit_pct=hit,
                brake_s=brk, sen6_max=s6_max, d50_max=d50_max, d52_max=d52_max, gpu_w=gw_mean,
            )
            turns.append(rec)
            print(
                f"[10m] t={rec['elapsed_s']:5.1f}s turn={idx:2d} tg={tg:5.2f} ms/cyc={ms_cyc} hit={hit}% "
                f"brk={brk:2d}s SEN6={s6_max}C D50={d50_max}C D52={d52_max}C W={gw_mean}",
                flush=True,
            )
    finally:
        stop_ev.set()
        nv.kill()
        nv.wait()
        stop_server()

    summary = dict(sen6_start=round(s6_start, 1), total_s=round(time.time() - t_run0, 1), turns=turns)
    json.dump(summary, open(os.path.join(OUT_DIR, "summary.json"), "w"), indent=2)
    unbrk = [x for x in turns if x["brake_s"] == 0]
    brkd = [x for x in turns if x["brake_s"] > 0]
    print("\n=== 10-MIN DDR5 DIMM vs SEN6 SUMMARY ===", flush=True)
    print(f"Total turns={len(turns)}, unbraked={len(unbrk)}, braked={len(brkd)}")
    if unbrk:
        print(f"Unbraked turns: tg={st.mean(x['tg_tps'] for x in unbrk):.2f} (min {min(x['tg_tps'] for x in unbrk):.2f}, max {max(x['tg_tps'] for x in unbrk):.2f}), D52 range={min(x['d52_max'] for x in unbrk):.2f}..{max(x['d52_max'] for x in unbrk):.2f}C")
    if brkd:
        print(f"Braked turns:   tg={st.mean(x['tg_tps'] for x in brkd):.2f}, SEN6={min(x['sen6_max'] for x in brkd):.1f}..{max(x['sen6_max'] for x in brkd):.1f}C, D52={min(x['d52_max'] for x in brkd):.2f}..{max(x['d52_max'] for x in brkd):.2f}C")


if __name__ == "__main__":
    main()
