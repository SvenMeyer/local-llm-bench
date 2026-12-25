#!/usr/bin/env python3
"""Harvest a coding-workload expert routing histogram from NemoChonk-Nano-95B GSQ-RCO IQ3_XXS
by running the 8-task real coding agent suite (bench/llama-agent-eval.py) under POWERCAP=1,
while logging 1 Hz SEN6, CPU, GPU, and DDR5 spd5118 DIMM telemetry.
"""
import glob, json, os, subprocess, sys, threading, time, urllib.request

ROOT = "/home/sum/DEV/AI/local-llm-bench"
OUT_DIR = os.path.join(ROOT, "runs/nemochonk-coding-prior")
os.makedirs(OUT_DIR, exist_ok=True)
ROUTE_DUMP = os.path.join(OUT_DIR, "agent8_route_counts.u64")
TEL_OUT = os.path.join(OUT_DIR, "agent8_powercap_telemetry.jsonl")
AGENT_OUT = os.path.join(OUT_DIR, "agent8_eval.jsonl")

SRV = "/home/sum/.local/share/strata/components/control/0.1.94"
TPY = f"{SRV}/python/bin/python3.12"
TOK = os.path.expanduser("~/DEV/AI/models/nemochonk-strata/strata-tokenizer")
EXE = os.path.expanduser("~/DEV/AI/engines/Strata-v0242-ncx-best/build-ncx/ncx")
MODEL = os.path.expanduser("~/DEV/AI/models/nemochonk-gsq-rco/NemoChonk-Nano-95B-A7B-Preview-GSQ-RCO-IQ3_XXS.gguf")
DMTP5 = os.path.expanduser("~/DEV/AI/models/nemochonk-strata/NemoChonk-Nano-95B-A7B-DMTP5.strata")
POWERCAP_BIN = "/usr/local/sbin/xps15-powercap"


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
            return
        if time.time() - t0 > timeout_s:
            print(f"[cool] timeout: SEN6={s6:.1f}C CPU={cpu:.1f}C", flush=True)
            return
        time.sleep(5)


def stop_all():
    subprocess.run(["pkill", "-TERM", "-f", "serve/server.py --engine strata --config "], stderr=subprocess.DEVNULL)
    subprocess.run(["pkill", "-TERM", "-f", "build-ncx/ncx.*serve"], stderr=subprocess.DEVNULL)
    for _ in range(20):
        if subprocess.run(["pgrep", "-f", "serve/server.py --engine strata|build-ncx/ncx.*serve"], stdout=subprocess.DEVNULL).returncode != 0:
            break
        time.sleep(1)
    subprocess.run(["pkill", "-KILL", "-f", "serve/server.py --engine strata|build-ncx/ncx.*serve"], stderr=subprocess.DEVNULL)
    subprocess.run(["sudo", "-n", POWERCAP_BIN, "reset"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def main():
    stop_all()
    cool_down()
    if os.path.exists(ROUTE_DUMP):
        os.remove(ROUTE_DUMP)
    if os.path.exists(AGENT_OUT):
        os.remove(AGENT_OUT)

    subprocess.run(
        ["sudo", "-n", POWERCAP_BIN, "apply", "--profile", "performance", "--vram-clk", "7001",
         "--gpu-clk", "975", "--cpu-pl1", "19", "--cpu-pl2", "28", "--cpu-tw", "16", "--epp", "performance"],
        check=True, stdout=subprocess.DEVNULL,
    )

    cfg_path = os.path.join(OUT_DIR, "cfg-harvest.json")
    srv_log = os.path.join(OUT_DIR, "srv-harvest.log")
    eng_log = srv_log + ".engine"
    engine_args = ["serve", "--model", MODEL, "--ctx", "131072", "--kv", "q8_0", "--spec", "1", "--cpu-experts", "14"]
    env = {
        "NCX_CPU_INT8": "1",
        "NCX_GPU_SAMPLE": "1",
        "NCX_SPEC_SAMPLED": "1",
        "NCX_SCRATCH_MAX": "16",
        "NCX_IQ_FAST_CPU": "1",
        "NCX_IQ_W1_R4": "1",
        "NCX_IQ_W2_COL": "0",
        "NCX_IQ_BUILDERS": "1",
        "NCX_ROUTE_DUMP": ROUTE_DUMP,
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
        stop_all()
        sys.exit("Server failed to start")
    print("[harvest] server ready; starting 1 Hz telemetry + agent8 suite...", flush=True)

    stop_ev = threading.Event()
    sen6_path = next((z + "/temp" for z in sorted(glob.glob("/sys/class/thermal/thermal_zone*")) if rf(z + "/type") == "SEN6"), None)
    coretemp = next((d for d in sorted(glob.glob("/sys/class/hwmon/hwmon*")) if rf(d + "/name") == "coretemp"), None)
    gpu_latest = {}
    nv = subprocess.Popen(
        ["nvidia-smi", "--query-gpu=power.draw,clocks.gr,clocks.mem,utilization.gpu,temperature.gpu", "--format=csv,noheader,nounits", "-lms", "1000"],
        stdout=subprocess.PIPE, text=True,
    )

    def gpu_loop():
        for line in nv.stdout:
            f = [x.strip() for x in line.split(",")]
            try:
                gpu_latest.update(gw=float(f[0]), gclk=float(f[1]), mclk=float(f[2]), gu=float(f[3]), gc=float(f[4]))
            except (ValueError, IndexError):
                pass

    def tel_loop():
        with open(TEL_OUT, "w") as tf:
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
                tf.write(json.dumps(rec) + "\n")
                tf.flush()

    threading.Thread(target=gpu_loop, daemon=True).start()
    threading.Thread(target=tel_loop, daemon=True).start()

    try:
        a_env = os.environ.copy()
        a_env["LABEL"] = "ncx-v0242-iq3xxs-harvest"
        a_env["PORT"] = "8099"
        a_env["SEEDS"] = "1"
        a_env["OUT"] = AGENT_OUT
        t0 = time.time()
        subprocess.run([sys.executable, "-u", os.path.join(ROOT, "bench/llama-agent-eval.py")], env=a_env, check=True)
        print(f"[harvest] agent8 finished in {(time.time()-t0)/60:.2f} min", flush=True)
    finally:
        stop_ev.set()
        nv.kill()
        nv.wait()
        stop_all()


if __name__ == "__main__":
    main()
