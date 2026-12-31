#!/usr/bin/env python3
"""Apples-to-apples Qwen4-35B-A3B Strata benchmark runner for xps15-9560.

Compares multiple Strata engine/control versions under strict thermal cooldown,
identical smoke + warmup cache priming, 1 Hz crash-safe telemetry, and engine
log parsing.
"""
import argparse
import csv
import glob
import json
import os
import re
import signal
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

HOME = Path.home()
OP = HOME / ".cache/huggingface/packs/qwen4-35b-gsq-iq3xxs-official"
S2 = HOME / ".cache/huggingface/models/unsloth/Qwen4-35B-A3B-GGUF/Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf"
DF2 = HOME / ".cache/huggingface/dflash2"
TELEMETRY_SCRIPT = HOME / "DEV/AI/telemetry-logger.py"

PROMPTS = [
    (
        "smoke",
        "What is 17 * 23? Answer with just the number.",
        16,
        0.0,
        42,
    ),
    (
        "warmup",
        "Write a concise Python function `binary_search(arr: list[int], target: int) -> int` with a docstring and edge-case handling.",
        96,
        0.0,
        42,
    ),
    (
        "p1_short_code",
        "Write a clean Python function `merge_sorted_lists(a: list[int], b: list[int]) -> list[int]` that merges two sorted integer lists without using `sort()` or `sorted()`. Include type hints, a brief complexity note, and 3 unit test assertions.",
        160,
        0.0,
        42,
    ),
    (
        "p2_med_code",
        """Review the following Python utility module for concurrency bugs, edge cases, and subtle correctness issues. Group your findings by class and suggest concise fixes.

```python
import time
import threading
from collections import OrderedDict


class TokenBucket:
    def __init__(self, rate: float, capacity: float):
        self.rate = rate
        self.capacity = capacity
        self.tokens = capacity
        self.last = time.time()
        self.lock = threading.Lock()

    def allow(self, cost: float = 1.0) -> bool:
        now = time.time()
        elapsed = now - self.last
        self.tokens = min(self.capacity, self.tokens + elapsed * self.rate)
        self.last = now
        with self.lock:
            if self.tokens >= cost:
                self.tokens -= cost
                return True
            return False

    def wait_and_take(self, cost: float = 1.0) -> None:
        while not self.allow(cost):
            deficit = cost - self.tokens
            time.sleep(deficit / self.rate)


class TTLCache:
    def __init__(self, maxsize: int = 128, ttl_s: float = 60.0):
        self.maxsize = maxsize
        self.ttl_s = ttl_s
        self.data = OrderedDict()
        self.lock = threading.Lock()

    def get(self, key, default=None):
        with self.lock:
            item = self.data.get(key)
            if item is None:
                return default
            val, exp = item
            if time.monotonic() > exp:
                del self.data[key]
                return default
            self.data.move_to_end(key)
            return val

    def set(self, key, value, ttl_s=None):
        exp = time.monotonic() + (ttl_s or self.ttl_s)
        with self.lock:
            if len(self.data) >= self.maxsize:
                self.data.popitem(last=False)
            self.data[key] = (value, exp)

    def purge_expired(self):
        now = time.monotonic()
        for k, (_, exp) in self.data.items():
            if now > exp:
                del self.data[k]


def retry_call(fn, retries: int = 3, base_delay: float = 0.2, exceptions=(Exception,)):
    attempt = 0
    while attempt < retries:
        try:
            return fn()
        except exceptions:
            attempt += 1
            if attempt == retries:
                raise
            time.sleep(base_delay * (2 ** attempt))
```""",
        256,
        0.0,
        42,
    ),
    (
        "p3_sampled",
        "Explain the key architectural trade-offs when caching sparse MoE expert weights on a laptop with 4 GB GPU VRAM, a 13 GB/s PCIe Gen3 x16 bus, 32 GB DDR4 RAM, and a 4-core AVX2 CPU. Cover cache eviction policy, PCIe-vs-CPU miss routing, KV cache quantization, and speculative drafting.",
        256,
        0.7,
        42,
    ),
]


def read_tz(name: str):
    for p in glob.glob("/sys/class/thermal/thermal_zone*"):
        try:
            if Path(f"{p}/type").read_text().strip() == name:
                return int(Path(f"{p}/temp").read_text().strip()) / 1000.0
        except OSError:
            pass
    return None


def read_gpu_temp():
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=temperature.gpu", "--format=csv,noheader,nounits"],
            text=True,
            timeout=3,
        ).strip()
        return float(out.splitlines()[0].strip())
    except Exception:
        return None


def read_ac_bat():
    ac = Path("/sys/class/power_supply/AC/online").read_text().strip() if Path("/sys/class/power_supply/AC/online").exists() else "?"
    cap = Path("/sys/class/power_supply/BAT0/capacity").read_text().strip() if Path("/sys/class/power_supply/BAT0/capacity").exists() else "?"
    st = Path("/sys/class/power_supply/BAT0/status").read_text().strip() if Path("/sys/class/power_supply/BAT0/status").exists() else "?"
    return ac, cap, st


def wait_cooldown(cpu_max=52.0, gpu_max=46.0, sen2_max=52.0, timeout_s=180):
    t0 = time.monotonic()
    while True:
        cpu = read_tz("x86_pkg_temp") or 0.0
        gpu = read_gpu_temp() or 0.0
        sen2 = read_tz("SEN2") or 0.0
        if cpu <= cpu_max and gpu <= gpu_max and sen2 <= sen2_max:
            return cpu, gpu, sen2, round(time.monotonic() - t0, 1)
        if time.monotonic() - t0 >= timeout_s:
            return cpu, gpu, sen2, round(time.monotonic() - t0, 1)
        time.sleep(3)


def kill_existing():
    subprocess.run(["pkill", "-TERM", "-f", "serve/server.py"], stderr=subprocess.DEVNULL)
    subprocess.run(["pkill", "-TERM", "-x", "strata"], stderr=subprocess.DEVNULL)
    for _ in range(15):
        if subprocess.run(["pgrep", "-x", "strata"], stdout=subprocess.DEVNULL).returncode != 0:
            break
        time.sleep(1)
    subprocess.run(["pkill", "-KILL", "-x", "strata"], stderr=subprocess.DEVNULL)
    time.sleep(1)


def chat_request(port: int, prompt: str, max_tokens: int, temp: float, seed: int, model_name: str = "qwen4-35b-a3b-gsq-iq3xxs-strata"):
    url = f"http://127.0.0.1:{port}/v1/chat/completions"
    payload = {
        "model": model_name,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": temp,
        "seed": seed,
        "stream": False,
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.monotonic()
    with urllib.request.urlopen(req, timeout=300) as resp:
        data = json.loads(resp.read().decode())
    dt = time.monotonic() - t0
    msg = data["choices"][0]["message"].get("content", "")
    usage = data.get("usage", {})
    pt = usage.get("prompt_tokens", 0)
    ct = usage.get("completion_tokens", 0)
    return {
        "wall_s": round(dt, 3),
        "prompt_tokens": pt,
        "completion_tokens": ct,
        "wall_tok_s": round(ct / dt, 2) if dt > 0 else 0.0,
        "preview": msg.replace("\n", " ")[:100],
    }


def parse_engine_log(path: Path):
    txt = path.read_text(errors="replace") if path.exists() else ""
    info = {"engine_reqs": []}
    m = re.search(r"strata\s+v?([0-9]+\.[0-9]+\.[0-9]+[^\s]*)", txt)
    if m:
        info["engine_version"] = m.group(1)
    m = re.search(r"ExpertCache:\s+(\d+)\s+slots\s+\(([0-9.]+)\s+GiB", txt)
    if m:
        info["slots"] = int(m.group(1))
        info["slots_gib"] = float(m.group(2))
    m = re.search(r"kv[- ]resident[^0-9]*([0-9]+/[0-9]+)", txt, re.I)
    if m:
        info["kv_resident"] = m.group(1)
    m = re.search(r"PCIe H2D[^\n]*?([0-9.]+)\s*GB/s", txt)
    if m:
        info["pcie_gbps"] = float(m.group(1))
    m = re.search(r"CpuMoeMissPool:[^\n]*?([0-9.]+)\s*GB/s[^\n]*?pcie_frac=([0-9.]+)", txt)
    if m:
        info["cpu_gbps"] = float(m.group(1))
        info["pcie_frac"] = float(m.group(2))
    else:
        m2 = re.search(r"pcie_frac=([0-9.]+)", txt)
        if m2:
            info["pcie_frac"] = float(m2.group(1))
    m = re.search(r"Prompt chunk[^:\n]*:\s*([^\n]+)", txt)
    if m:
        info["prompt_chunk_note"] = m.group(1).strip()

    # Parse request timing lines (adapt to Strata 0.1.94 & 0.1.99 formats)
    for line in txt.splitlines():
        if "pp=" in line and "tg=" in line:
            req = {"raw": line.strip()}
            for key, pat in [
                ("prompt_tok", r"prompt=(\d+)"),
                ("pp_ms", r"pp=([0-9.]+)\s*ms"),
                ("pp_tps", r"pp=[0-9.]+\s*ms\s*\(([0-9.]+)\s*t/s"),
                ("gen_tok", r"gen=(\d+)"),
                ("tg_ms", r"tg=([0-9.]+)\s*ms"),
                ("tg_tps", r"tg=[0-9.]+\s*ms\s*\(([0-9.]+)\s*t/s"),
                ("hit_pct", r"hit=([0-9.]+)%"),
                ("pcie_pct", r"pcie=([0-9.]+)%"),
            ]:
                mm = re.search(pat, line)
                if mm:
                    req[key] = float(mm.group(1)) if "." in mm.group(1) or key.endswith(("tps", "pct", "ms")) else int(mm.group(1))
            mm = re.search(r"draft=(\d+)/(\d+)", line)
            if mm:
                req["draft_acc"] = int(mm.group(1))
                req["draft_tot"] = int(mm.group(2))
            info["engine_reqs"].append(req)
    return info


def parse_telemetry(path: Path):
    if not path.exists():
        return {}
    rows = []
    with path.open() as f:
        for row in csv.DictReader(f):
            rows.append(row)
    if not rows:
        return {}

    def col_floats(name):
        out = []
        for r in rows:
            v = r.get(name, "").strip()
            if v:
                try:
                    out.append(float(v))
                except ValueError:
                    pass
        return out

    def summarize(name):
        vals = col_floats(name)
        return (min(vals), round(sum(vals) / len(vals), 1), max(vals)) if vals else (None, None, None)

    pstates = sorted({r.get("gpu_pstate", "").strip() for r in rows if r.get("gpu_pstate", "").strip()})
    ac_vals = sorted({r.get("ac_online", "").strip() for r in rows if r.get("ac_online", "").strip()})
    return {
        "samples": len(rows),
        "ac_online": ac_vals,
        "gpu_pstates": pstates,
        "gpu_temp_c": summarize("gpu_temp_c"),
        "gpu_clk_mhz": summarize("gpu_clk_mhz"),
        "vram_mib": summarize("vram_mib"),
        "cpu_temp_c": summarize("tz_x86_pkg_temp"),
        "cpu_mhz_avg": summarize("cpu_mhz_avg"),
        "cpu_mhz_min": summarize("cpu_mhz_min"),
        "sen2_c": summarize("tz_SEN2"),
        "sen3_c": summarize("tz_SEN3"),
        "sen4_c": summarize("tz_SEN4"),
        "fan1_rpm": summarize("fan1_rpm"),
        "bat_w": summarize("bat_w"),
        "ram_avail_mib_min": summarize("ram_avail_mib")[0],
    }


def run_arm(outdir: Path, name: str, eng_ver: str, ctl_ver: str, port: int, extra_env=None, extra_args=None, vram_reserve=160, pack_dir=None, model_name="qwen4-35b-a3b-gsq-iq3xxs-strata", max_ctx=16384):
    kill_existing()
    cpu_c, gpu_c, sen2_c, cool_s = wait_cooldown()
    ac, cap, bstat = read_ac_bat()
    op = Path(pack_dir) if pack_dir else OP
    print(f"\n=== ARM {name} (engine={eng_ver}, pack={op.name}, ctx={max_ctx}, vram_reserve={vram_reserve}, extra_args={extra_args}, extra_env={extra_env}) ===", flush=True)
    print(f"Start: cpu={cpu_c:.1f}C gpu={gpu_c:.0f}C sen2={sen2_c:.1f}C (cooled {cool_s}s) ac={ac} bat={cap}% ({bstat})", flush=True)

    engdir = HOME / f"DEV/AI/engines/strata-q4-lite-{eng_ver}-cuda12"
    srv = HOME / f".local/share/strata/control/{ctl_ver}"
    tpy = srv / "python/bin/python3.12"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    log = outdir / f"{name}-{stamp}.log"
    elog = outdir / f"{name}-{stamp}.log.engine"
    tlog = outdir / f"{name}-{stamp}-telemetry.csv"
    cfg_path = outdir / f"{name}-cfg.json"

    args = [
        "--pack", str(op / "pack"),
        "--native", str(op / "trunk40.gguf"),
        "--native-dense-gguf", str(op / "trunk40.gguf"),
        "--ple-gguf", str(S2),
        "--ple-io", "direct",
        "--expert-cache", "auto",
        "--prefill", "512",
        "--max-context", str(max_ctx),
        "--kv", "int8",
        "--expert-profile", str(op / "pack/expert-profile-learned-snap.bin"),
        "--vram-reserve-mib", str(vram_reserve),
        "--pool-workers", "3",
        "--conversation-cache-mib", "512",
        "--spec", "6",
        "--spec-min-p", "0.5",
        "--draft", "dflash2",
        "--draft-model", str(DF2 / "qwen4-35b-a3b-dflash2.q4_0-selq4.pack"),
        "--draft-fallback", "none",
        "--mtp-draft-vocab", str(DF2 / "draft_vocab.bin"),
        "--draft-conf", "0.35",
        "--draft-tap", "block-input",
    ]
    if extra_args:
        args.extend(extra_args)
    env = {
        "STRATA_ROUTE_TAIL_SKIP": "0",
        "STRATA_NATIVE_DENSE_ARENA": "1",
        "STRATA_CUDA_STACK_BYTES": "256",
        "STRATA_HC_Q8": "0",
    }
    if extra_env:
        env.update(extra_env)

    cfg = {
        "exe": str(engdir / "strata"),
        "args": args,
        "args_written": args,
        "cwd": str(srv),
        "tokenizer": str(op / "pack/tokenizer"),
        "model_name": model_name,
        "log": str(elog),
        "lib_dirs": [str(engdir)],
        "port": port,
        "env": env,
        "gpu": 0,
        "gpus_asked": True,
        "reasoning_effort": "none",
    }
    cfg_path.write_text(json.dumps(cfg, indent=2))

    tproc = subprocess.Popen(
        ["python3", str(TELEMETRY_SCRIPT), str(tlog), "1"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    lf = log.open("w")
    t_boot0 = time.monotonic()
    sproc = subprocess.Popen(
        [str(tpy), "serve/server.py", "--engine", "strata", "--config", str(cfg_path),
         "--host", "127.0.0.1", "--port", str(port), "--no-api-key"],
        cwd=str(srv),
        stdout=lf,
        stderr=subprocess.STDOUT,
    )

    ready = False
    for _ in range(120):
        if sproc.poll() is not None:
            break
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as r:
                if b'"ok"' in r.read():
                    ready = True
                    break
        except Exception:
            pass
        time.sleep(1)
    boot_s = round(time.monotonic() - t_boot0, 1)
    print(f"Ready={ready} in {boot_s}s", flush=True)

    results = {}
    if ready:
        for pname, prompt, max_tok, temp, seed in PROMPTS:
            res = chat_request(port, prompt, max_tok, temp, seed, model_name=model_name)
            results[pname] = res
            print(f"  {pname}: wall={res['wall_s']}s pt={res['prompt_tokens']} ct={res['completion_tokens']} wall_tps={res['wall_tok_s']} | {res['preview'][:60]}", flush=True)

    sproc.terminate()
    try:
        sproc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        sproc.kill()
    kill_existing()
    tproc.terminate()
    try:
        tproc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        tproc.kill()
    lf.close()

    ec_err = subprocess.run(
        ["bash", "-lc", "journalctl -b 0 -k --no-pager | grep -cE 'AE_TIME|EmbeddedControl' || true"],
        text=True,
        capture_output=True,
    ).stdout.strip()

    return {
        "name": name,
        "engine_ver": eng_ver,
        "control_ver": ctl_ver,
        "ready": ready,
        "boot_s": boot_s,
        "start_cpu_c": cpu_c,
        "start_gpu_c": gpu_c,
        "start_sen2_c": sen2_c,
        "start_ac": ac,
        "start_bat_pct": cap,
        "ec_errors_in_boot": int(ec_err) if ec_err.isdigit() else ec_err,
        "prompts": results,
        "engine": parse_engine_log(elog),
        "telemetry": parse_telemetry(tlog),
        "files": {"log": str(log), "engine_log": str(elog), "telemetry": str(tlog)},
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", default=str(HOME / "DEV/AI/runs/v0247-ac-bench"))
    ap.add_argument("--port", type=int, default=8099)
    ap.add_argument("--arms", nargs="+", default=["0.1.94", "0.1.99"])
    ap.add_argument("--tune-0199", action="store_true", help="Run 4-arm lossless tuning sweep on 0.1.99")
    ap.add_argument("--v35-lazy", action="store_true", help="Benchmark LAZY CUDA loading on IQ3_XXS and v3.5 UD-IQ3_S")
    ap.add_argument("--v0248", action="store_true", help="Benchmark 0.1.99 vs 0.1.100 on v3.5 UD-IQ3_S (16K + 64K)")
    args = ap.parse_args()

    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    summary = []
    if args.v0248:
        op_v35 = HOME / ".cache/huggingface/packs/qwen4-35b-ud-iq3s-v35-official"
        lazy_env = {"CUDA_MODULE_LOADING": "LAZY"}
        plan = [
            ("v35-0.1.99-16k", "0.1.99", 16384),
            ("v35-0.1.100-16k", "0.1.100", 16384),
            ("v35-0.1.99-64k", "0.1.99", 65536),
            ("v35-0.1.100-64k", "0.1.100", 65536),
        ]
        for name, ver, ctx in plan:
            summary.append(run_arm(
                outdir, name, ver, ver, args.port,
                extra_env=lazy_env, extra_args=[], vram_reserve=48,
                pack_dir=op_v35, model_name="qwen4-35b-a3b-ud-iq3s-v35-strata",
                max_ctx=ctx,
            ))
    elif args.v35_lazy:
        op_v35 = HOME / ".cache/huggingface/packs/qwen4-35b-ud-iq3s-v35-official"
        lazy_env = {"CUDA_MODULE_LOADING": "LAZY"}
        plan = [
            ("iq3xxs-lazy-r48-pf62", OP, "qwen4-35b-a3b-gsq-iq3xxs-strata", 48, ["--pcie-frac", "0.62"], lazy_env),
            ("v35-iq3s-lazy-r48-auto", op_v35, "qwen4-35b-a3b-ud-iq3s-v35-strata", 48, [], lazy_env),
            ("v35-iq3s-lazy-r48-pf62", op_v35, "qwen4-35b-a3b-ud-iq3s-v35-strata", 48, ["--pcie-frac", "0.62"], lazy_env),
        ]
        for name, pdir, mname, vr, ea, ee in plan:
            summary.append(run_arm(outdir, name, "0.1.99", "0.1.99", args.port, extra_env=ee, extra_args=ea, vram_reserve=vr, pack_dir=pdir, model_name=mname))
    elif args.tune_0199:
        plan = [
            ("0.1.99-r48", 48, [], {}),
            ("0.1.99-r48-kvgrow", 48, ["--kv-grow"], {"STRATA_KV_AUTO_RESIDENT": "0"}),
            ("0.1.99-r48-pf62", 48, ["--pcie-frac", "0.62"], {}),
            ("0.1.99-r48-kvgrow-pf65", 48, ["--kv-grow", "--pcie-frac", "0.65"], {"STRATA_KV_AUTO_RESIDENT": "0", "STRATA_ADAPT_EVICT_SYNC": "0"}),
        ]
        for name, vr, ea, ee in plan:
            summary.append(run_arm(outdir, name, "0.1.99", "0.1.99", args.port, extra_env=ee, extra_args=ea, vram_reserve=vr))
    else:
        for ver in args.arms:
            summary.append(run_arm(outdir, f"{ver}-base", ver, ver, args.port))
    (outdir / "summary.json").write_text(json.dumps(summary, indent=2))
    print(f"\nWrote {outdir / 'summary.json'}", flush=True)


if __name__ == "__main__":
    main()
