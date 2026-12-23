#!/usr/bin/env python3
"""Standardized cooled 2-pass reversed ABBA benchmark for Qwen4-35B-A3B GSQ-RCO IQ3_XXS on a Strata release.

Enforces SEN6 <= 56 C and CPU <= 62 C before every run, runs bench/strata-throttle-trace.py (code/prose/5.3k agent x2)
plus greedy hash check, extracts PCIe probe / CpuMoeMissPool / prefill / VRAM slots, and saves runs/qwen4-<tag>-abba/summary.json.

Example:
  python3 bench/strata-release-qwen4-abba.py --tag v0.2.41 \
    --control /home/sum/.local/share/strata/components/control/0.1.93 \
    --bin-official /home/sum/.local/share/strata/components/shapes/q4_lite/engine/0.1.93-linux-x86_64-cuda-cuda13/strata \
    --bin-stock ~/DEV/AI/engines/Strata-v0241-q4/build-q4/strata-stock \
    --bin-patched ~/DEV/AI/engines/Strata-v0241-q4/build-q4/strata-patched
"""
import argparse, glob, hashlib, json, os, re, statistics as st, subprocess, sys, time, urllib.request

ROOT = "/home/sum/DEV/AI/local-llm-bench"
OP = "/home/sum/.cache/huggingface/packs/qwen4-35b-gsq-iq3xxs-official"
S2 = "/home/sum/.cache/huggingface/models/unsloth/Qwen4-35B-A3B-GGUF/Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf"
DF2 = "/home/sum/.cache/huggingface/dflash2"
MTPRT = "/home/sum/.cache/huggingface/packs/qwen4-35b-udq4kxl-mtp-rt-dec7-native"

BASE_ARGS = [
    "--pack", f"{OP}/pack",
    "--native", f"{OP}/trunk40.gguf",
    "--native-dense-gguf", f"{OP}/trunk40.gguf",
    "--ple-gguf", S2,
    "--ple-io", "ram",
    "--expert-cache", "auto",
    "--max-context", "262144",
    "--kv", "int8",
    "--expert-profile", f"{OP}/pack/expert-profile-learned-snap.bin",
    "--spec", "6",
    "--mtp", MTPRT,
    "--spec-min-p", "0.5",
    "--draft", "dflash2",
    "--draft-model", f"{DF2}/qwen4-35b-a3b-dflash2.q4_0-selq4.pack",
    "--draft-fallback", "none",
    "--mtp-draft-vocab", f"{DF2}/draft_vocab.bin",
    "--draft-conf", "0.35",
    "--draft-tap", "block-input",
]

TUNED_CLI = [
    "--prefill", "4096",
    "--kv-resident", "16384",
    "--vram-reserve-mib", "160",
    "--pool-affinity", "p-cores",
    "--pool-workers", "5",
]

TUNED_ENV = {
    "STRATA_ROUTE_TAIL_SKIP": "0",
    "STRATA_NATIVE_DENSE_ARENA": "1",
    "STRATA_CUDA_STACK_BYTES": "256",
    "STRATA_HC_SOA128": "1",
    "STRATA_GDN_PIPE_T8": "1",
    "STRATA_KV_STREAM_FAST": "1",
    "STRATA_QSA_SPLIT_ATTN": "2",
    "STRATA_PROMPT_ATTN_P2": "3",
}


def rf(p):
    try:
        return open(p).read().strip()
    except OSError:
        return None


def temps():
    s6 = next((int(rf(z + "/temp")) / 1000.0 for z in sorted(glob.glob("/sys/class/thermal/thermal_zone*")) if rf(z + "/type") == "SEN6"), 0.0)
    cd = next((d for d in sorted(glob.glob("/sys/class/hwmon/hwmon*")) if rf(d + "/name") == "coretemp"), None)
    cpu = int(rf(cd + "/temp1_input")) / 1000.0 if cd and rf(cd + "/temp1_input") else 0.0
    return s6, cpu


def cool_down(max_s6=56.0, max_cpu=62.0, timeout_s=300):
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
    subprocess.run(["pkill", "-TERM", "-x", "strata"], stderr=subprocess.DEVNULL)
    for _ in range(25):
        if subprocess.run(["pgrep", "-f", "serve/server.py --engine strata|strata-host"], stdout=subprocess.DEVNULL).returncode != 0:
            break
        time.sleep(1)
    subprocess.run(["pkill", "-KILL", "-f", "serve/server.py --engine strata --config "], stderr=subprocess.DEVNULL)
    subprocess.run(["pkill", "-KILL", "-x", "strata-host"], stderr=subprocess.DEVNULL)
    time.sleep(1)


def greedy_probe():
    body = json.dumps({
        "model": "qwen4-35b-a3b-gsq-iq3xxs-strata",
        "temperature": 0,
        "max_tokens": 400,
        "messages": [{"role": "user", "content": "Write a Python function that merges overlapping intervals in a list of [start, end] pairs. Code only."}],
    }).encode()
    req = urllib.request.Request("http://127.0.0.1:8099/v1/chat/completions", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        d = json.loads(r.read().decode())
    m = d["choices"][0]["message"]
    t = (m.get("reasoning_content") or m.get("reasoning") or "") + "|" + (m.get("content") or "")
    return hashlib.sha256(t.encode()).hexdigest()[:12], len(t)


def latest_control_dir():
    cands = sorted(glob.glob("/home/sum/.local/share/strata/components/control/0.*"))
    return cands[-1] if cands else ""


def run_arm(out_dir, srv, tpy, name, exe, extra_args, env, lib_dirs, p, rounds):
    tag = f"{name}-p{p}"
    stop_server()
    s6_start, _ = cool_down()
    cfg_path = os.path.join(out_dir, f"cfg-{tag}.json")
    srv_log = os.path.join(out_dir, f"serve-{tag}.log")
    eng_log = srv_log + ".engine"
    trace_path = os.path.join(out_dir, f"trace-{tag}.jsonl")
    args = BASE_ARGS + extra_args
    cfg = {
        "exe": exe, "args": args, "args_written": args, "cwd": srv,
        "tokenizer": f"{OP}/pack/tokenizer",
        "model_name": "qwen4-35b-a3b-gsq-iq3xxs-strata",
        "log": eng_log, "lib_dirs": lib_dirs, "port": 8099,
        "env": env, "gpu": 0, "gpus_asked": True,
    }
    json.dump(cfg, open(cfg_path, "w"), indent=1)

    with open(srv_log, "w") as lf:
        sp = subprocess.Popen(
            [tpy, "serve/server.py", "--engine", "strata", "--config", cfg_path, "--host", "127.0.0.1", "--port", "8099", "--no-api-key"],
            cwd=srv, stdout=lf, stderr=subprocess.STDOUT, start_new_session=True,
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
        time.sleep(1.5)

    if not ready:
        stop_server()
        print(f"[{tag}] START FAILED", flush=True)
        return {"tag": tag, "arm": name, "pass": p, "ok": False}

    vram = subprocess.check_output(["nvidia-smi", "--query-gpu=memory.used,memory.free", "--format=csv,noheader"], text=True).strip()
    gh, glen = greedy_probe()
    eng_lines_before = len(open(eng_log).read().splitlines()) if os.path.exists(eng_log) else 0
    pid_out = subprocess.check_output(["pgrep", "-x", "strata-host"], text=True).strip().splitlines()
    eng_pid = pid_out[0] if pid_out else str(sp.pid)

    tr_env = os.environ.copy()
    tr_env["TRACE_MODEL"] = "qwen4-35b-a3b-gsq-iq3xxs-strata"
    tr_env["TRACE_ROUNDS"] = str(rounds)
    subprocess.run([sys.executable, "-I", os.path.join(ROOT, "bench/strata-throttle-trace.py"), tag, eng_pid, trace_path], env=tr_env, check=True)

    stop_server()
    s6_end, _ = temps()

    tr = [json.loads(x) for x in open(trace_path)]
    S = {s["t"]: s for s in tr if s["type"] == "s"}
    reqs, braked, gws, s6s, eng_cores = [], 0, [], [], []
    for q in (x for x in tr if x["type"] == "req"):
        secs = [S[k] for k in range(int(q["first"]) + 1, int(q["last"])) if k in S]
        brk = sum((s.get("pmax") or 9999) <= 600 or (s.get("gclk") or 9999) <= 400 for s in secs)
        if brk > 0:
            braked += 1
        reqs.append([q["prompt"], round(q["n"] / (q["last"] - q["first"]), 2), brk > 0])
        gws += [s["gw"] for s in secs if s.get("gw") is not None]
        s6s += [s["zones"]["SEN6"] for s in secs if s.get("zones", {}).get("SEN6") is not None]
        eng_cores += [s["engine"] for s in secs if s.get("engine") is not None]

    eng_txt = open(eng_log).read().splitlines()
    probe_line = next((l for l in eng_txt if "PCIe probe:" in l), "")
    calib_lines = [l for l in eng_txt if "CpuMoeMissPool:" in l]
    slots_line = next((l for l in eng_txt if "expert cache " in l and "slots," in l), "")
    gen_lines = [l for l in eng_txt[eng_lines_before:] if "generated in" in l][1:]
    eng_tps, pp5k, acc_n, acc_d = [], [], 0, 0
    for l in gen_lines:
        m = re.search(r"(\d+) generated in (\d+) ms", l)
        if m:
            eng_tps.append(int(m[1]) / int(m[2]) * 1000.0)
        m = re.search(r"prompt (\d+) tokens = 0 reused \+ (\d+) read in (\d+) ms \(([\d.]+) tok/s\)", l)
        if m and int(m[1]) >= 4000:
            pp5k.append(float(m[4]))
        m = re.search(r"drafts accepted (\d+) of (\d+)", l)
        if m:
            acc_n += int(m[1]); acc_d += int(m[2])

    res = {
        "tag": tag, "arm": name, "pass": p, "ok": True,
        "vram": vram, "greedy": gh, "greedy_len": glen,
        "reqs": reqs, "braked": braked,
        "eng_tps_mean": round(st.mean(eng_tps), 2) if eng_tps else None,
        "pp_5k_tps": pp5k,
        "draft_acc": f"{acc_n}/{acc_d} ({100.0*acc_n/max(acc_d,1):.1f}%)",
        "gpu_w_mean": round(st.mean(gws), 1) if gws else None,
        "sen6_start": round(s6_start, 1), "sen6_max": round(max(s6s), 1) if s6s else None, "sen6_end": round(s6_end, 1),
        "cpu_cores": round(st.mean(eng_cores), 2) if eng_cores else None,
        "probe_line": probe_line, "calib_lines": calib_lines, "slots_line": slots_line,
    }
    print(f"[{tag}] DONE eng={res['eng_tps_mean']} t/s pp5k={pp5k} brk={braked} W={res['gpu_w_mean']} SEN6={res['sen6_start']}->{res['sen6_max']}C | {probe_line}", flush=True)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True, help="Release tag label for runs/qwen4-<tag>-abba/")
    ap.add_argument("--control", default="", help="Strata Control dir (default: latest installed)")
    ap.add_argument("--bin-official", default="", help="Official prebuilt q4_lite strata binary")
    ap.add_argument("--bin-stock", default="", help="Source-built unpatched release strata binary")
    ap.add_argument("--bin-patched", default="", help="Source-built patched strata binary (with still-open PRs)")
    ap.add_argument("--passes", type=int, default=2)
    ap.add_argument("--rounds", type=int, default=2)
    args = ap.parse_args()

    srv = args.control or latest_control_dir()
    tpy = os.path.join(srv, "python/bin/python3.12")
    out_dir = os.path.join(ROOT, "runs", f"qwen4-{args.tag}-abba")
    os.makedirs(out_dir, exist_ok=True)

    arms = []
    if args.bin_stock:
        arms.append((f"{args.tag}-stock", os.path.expanduser(args.bin_stock), ["--prefill", "auto"], {}, []))
    if args.bin_patched:
        bp = os.path.expanduser(args.bin_patched)
        arms.append((f"{args.tag}-patched-stock", bp, ["--prefill", "auto"], {}, []))
        arms.append((f"{args.tag}-patched-cli",   bp, TUNED_CLI,             {}, []))
        arms.append((f"{args.tag}-patched-tuned", bp, TUNED_CLI,             TUNED_ENV, []))
    elif args.bin_stock:
        bs = os.path.expanduser(args.bin_stock)
        arms.append((f"{args.tag}-cli",   bs, TUNED_CLI, {}, []))
        arms.append((f"{args.tag}-tuned", bs, TUNED_CLI, TUNED_ENV, []))
    if args.bin_official:
        bo = os.path.expanduser(args.bin_official)
        arms.append(("official-tuned", bo, TUNED_CLI, TUNED_ENV, [os.path.dirname(bo)]))

    if not arms:
        sys.exit("Pass at least one of --bin-stock, --bin-patched, or --bin-official")

    results = []
    for p in range(1, args.passes + 1):
        order = arms if p % 2 == 1 else list(reversed(arms))
        for arm in order:
            results.append(run_arm(out_dir, srv, tpy, *arm, p, args.rounds))
            json.dump(results, open(os.path.join(out_dir, "summary.json"), "w"), indent=2)
    stop_server()

    print(f"\n=== QWEN4 {args.tag} ABBA SUMMARY ===", flush=True)
    for name, *_ in arms:
        rs = [r for r in results if r["arm"] == name and r.get("ok")]
        all_t = [t for r in rs for _, t, brk in r["reqs"] if not brk]
        eng_m = st.mean([r["eng_tps_mean"] for r in rs if r["eng_tps_mean"]])
        pp5 = [x for r in rs for x in r["pp_5k_tps"]]
        brk = sum(r["braked"] for r in rs)
        w = st.mean([r["gpu_w_mean"] for r in rs if r["gpu_w_mean"]])
        print(f"{name:24} mean={st.mean(all_t):5.1f} eng={eng_m:5.1f} pp5k={st.mean(pp5) if pp5 else 0:6.1f} brk={brk} W={w:4.1f} vram={rs[0]['vram']}", flush=True)


if __name__ == "__main__":
    main()
