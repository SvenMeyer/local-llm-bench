#!/usr/bin/env python3
"""Crash-safe, resumable overnight Qwen4-35B-A3B Strata tuning harness for xps15-9560.

Runs exclusively on xps15-9560. Logs every arm immediately (fsync) to results.jsonl.
Strict thermal cooldown between arms, EC-error abort guard, full engine + telemetry parsing.
"""
import argparse
import csv
import glob
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

HOME = Path.home()
ENG_ROOT = HOME / "DEV/AI/engines"
CTL_ROOT = HOME / ".local/share/strata/control"
OP_V35 = HOME / ".cache/huggingface/packs/qwen4-35b-ud-iq3s-v35-official"
OP_XXS = HOME / ".cache/huggingface/packs/qwen4-35b-gsq-iq3xxs-official"
S2 = HOME / ".cache/huggingface/models/unsloth/Qwen4-35B-A3B-GGUF/Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf"
DF2 = HOME / ".cache/huggingface/dflash2"
MTP_DIR = HOME / ".cache/huggingface/packs/qwen4-35b-udq4kxl-mtp-rt-dec7-native"
TELEMETRY_SCRIPT = HOME / "DEV/AI/telemetry-logger.py"

PROMPTS = [
    ("smoke", "What is 17 * 23? Answer with just the number.", 16, 0.0, 42),
    ("warmup", "Write a concise Python function `binary_search(arr: list[int], target: int) -> int` with a docstring and edge-case handling.", 96, 0.0, 42),
    ("p1_short_code", "Write a clean Python function `merge_sorted_lists(a: list[int], b: list[int]) -> list[int]` that merges two sorted integer lists without using `sort()` or `sorted()`. Include type hints, a brief complexity note, and 3 unit test assertions.", 160, 0.0, 42),
    ("p2_med_code", """Review the following Python utility module for concurrency bugs, edge cases, and subtle correctness issues. Group your findings by class and suggest concise fixes.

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
```""", 256, 0.0, 42),
    ("p3_sampled", "Explain the key architectural trade-offs when caching sparse MoE expert weights on a laptop with 4 GB GPU VRAM, a 13 GB/s PCIe Gen3 x16 bus, 32 GB DDR4 RAM, and a 4-core AVX2 CPU. Cover cache eviction policy, PCIe-vs-CPU miss routing, KV cache quantization, and speculative drafting.", 256, 0.7, 42),
]

BASE_ENV = {
    "CUDA_MODULE_LOADING": "LAZY",
    "STRATA_ROUTE_TAIL_SKIP": "0",
    "STRATA_NATIVE_DENSE_ARENA": "1",
    "STRATA_CUDA_STACK_BYTES": "256",
    "STRATA_HC_Q8": "0",
}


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
            text=True, timeout=3,
        ).strip()
        return float(out.splitlines()[0].strip())
    except Exception:
        return None


def ec_error_count():
    out = subprocess.run(
        ["bash", "-lc", "journalctl -b 0 -k --no-pager | grep -cE 'AE_TIME|EmbeddedControl|Power key' || true"],
        text=True, capture_output=True,
    ).stdout.strip()
    return int(out) if out.isdigit() else -1


def wait_cooldown(cpu_max=52.0, gpu_max=46.0, sen2_max=52.0, timeout_s=150):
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
    for _ in range(18):
        r1 = subprocess.run(["pgrep", "-x", "strata"], stdout=subprocess.DEVNULL).returncode
        r2 = subprocess.run(["pgrep", "-f", "serve/server.py"], stdout=subprocess.DEVNULL).returncode
        if r1 != 0 and r2 != 0:
            break
        time.sleep(1)
    subprocess.run(["pkill", "-KILL", "-x", "strata"], stderr=subprocess.DEVNULL)
    subprocess.run(["pkill", "-KILL", "-f", "serve/server.py"], stderr=subprocess.DEVNULL)
    time.sleep(1)


def chat_request(port: int, model_name: str, prompt: str, max_tokens: int, temp: float, seed: int, messages=None, timeout=360):
    url = f"http://127.0.0.1:{port}/v1/chat/completions"
    payload = {
        "model": model_name,
        "messages": messages if messages is not None else [{"role": "user", "content": prompt}],
        "max_tokens": max_tokens,
        "temperature": temp,
        "seed": seed,
        "stream": False,
    }
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"}, method="POST",
    )
    t0 = time.monotonic()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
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
        "preview": msg.replace("\n", " ")[:120],
        "content": msg,
    }


def parse_engine_log(path: Path):
    txt = path.read_text(errors="replace") if path.exists() else ""
    info = {"reqs": [], "calib": [], "errors": []}
    for pat, key, cast in [
        (r"expert cache (\d+) slots,\s*([0-9.]+) GiB", "slots", int),
        (r"(\d+) MiB of VRAM free with everything loaded", "free_loaded_mib", int),
        (r"(\d+) MiB of the card's memory are free at the start", "free_req_mib", int),
        (r"KV streaming:\s*([0-9]+ of [0-9]+ cells)", "kv_stream", str),
        (r"auto KV-spill:\s*([^\n]+)", "auto_kv_spill", str),
        (r"loaded ([0-9.]+ GiB at [0-9.]+ GiB/s)", "arena_load", str),
        (r"the prompt path borrows (\d+) CUDA0 cache slots", "prompt_borrow_slots", int),
        (r"strata start:\s*([^\n]+)", "start_line", str),
    ]:
        m = re.search(pat, txt)
        if m:
            info[key] = cast(m.group(1))
    for m in re.finditer(r"CPU pool takes ([0-9.]+) us/expert \(([0-9.]+) GB/s\).*?pcie_frac ([0-9.]+)", txt):
        info["calib"].append({"us": float(m.group(1)), "cpu_gbps": float(m.group(2)), "pcie_frac": float(m.group(3))})
    for m in re.finditer(
        r"prompt (\d+) tokens = (\d+) reused \+ (\d+) read in (\d+) ms \(([0-9.]+) tok/s\), "
        r"(\d+) generated in (\d+) ms \(([0-9.]+) tok/s\), drafts accepted (\d+) of (\d+)", txt
    ):
        pt, reused, read, pms, ptps, ct, tms, ttps, da, dt = m.groups()
        steps = max(1, int(ct) - int(da))
        info["reqs"].append({
            "prompt_tok": int(pt), "reused_tok": int(reused), "read_tok": int(read),
            "pp_ms": int(pms), "pp_tps": float(ptps),
            "gen_tok": int(ct), "tg_ms": int(tms), "tg_tps": float(ttps),
            "draft_acc": int(da), "draft_tot": int(dt),
            "acc_pct": round(100.0 * int(da) / max(1, int(dt)), 1),
            "ms_per_step": round(float(tms) / steps, 1),
        })
    for i, m in enumerate(re.finditer(r"decode expert cache hit rate: ([0-9.]+)% \((\d+) hits / (\d+) lookups\)(?:; (\d+) more read by the GPU over PCIe.*?\(([0-9.]+)%)?", txt)):
        if i < len(info["reqs"]):
            info["reqs"][i]["hit_pct"] = float(m.group(1))
            info["reqs"][i]["hits"] = int(m.group(2))
            info["reqs"][i]["lookups"] = int(m.group(3))
            if m.group(5):
                info["reqs"][i]["pcie_pct"] = float(m.group(5))
    # Also handle plain (no-draft) format
    if not info["reqs"]:
        for m in re.finditer(
            r"prompt (\d+) tokens = (\d+) reused \+ (\d+) read in (\d+) ms \(([0-9.]+) tok/s\), "
            r"(\d+) generated in (\d+) ms \(([0-9.]+) tok/s\)", txt
        ):
            pt, reused, read, pms, ptps, ct, tms, ttps = m.groups()
            info["reqs"].append({
                "prompt_tok": int(pt), "reused_tok": int(reused), "read_tok": int(read),
                "pp_ms": int(pms), "pp_tps": float(ptps),
                "gen_tok": int(ct), "tg_ms": int(tms), "tg_tps": float(ttps),
                "draft_acc": 0, "draft_tot": 0, "acc_pct": 0.0,
                "ms_per_step": round(float(tms) / max(1, int(ct)), 1),
            })
    for line in txt.splitlines():
        if re.search(r"error|failed|out of memory|OOM|CUDA error|invalid|unknown option|refusing|fatal", line, re.I):
            if not any(ok in line for ok in ["upload no error, sync no error", "Below 512 MiB", "error="]):
                info["errors"].append(line.strip()[:220])
    return info


def parse_telemetry(path: Path):
    if not path.exists():
        return {}
    with path.open() as f:
        rows = list(csv.DictReader(f))
    if not rows:
        return {}

    def col(name):
        out = []
        for r in rows:
            v = r.get(name, "").strip()
            if v:
                try:
                    out.append(float(v))
                except ValueError:
                    pass
        return out

    def summ(name):
        v = col(name)
        return [min(v), round(sum(v) / len(v), 1), max(v)] if v else [None, None, None]

    return {
        "samples": len(rows),
        "gpu_temp_c": summ("gpu_temp_c"),
        "gpu_clk_mhz": summ("gpu_clk_mhz"),
        "vram_mib": summ("vram_mib"),
        "cpu_temp_c": summ("tz_x86_pkg_temp"),
        "cpu_mhz_avg": summ("cpu_mhz_avg"),
        "sen2_c": summ("tz_SEN2"),
        "ram_avail_mib_min": summ("ram_avail_mib")[0],
    }


def make_spec(name, *, ver="0.1.100", pack="v35", ctx=65536, kv="int8", vram_reserve=48,
              pw=3, prefill="512", ple_io="direct", drafter="dflash2", spec=6,
              draft_conf="0.35", spec_min_p="0.5", suffix_draft=0, extra_args=None, extra_env=None,
              use_learned_profile=False):
    return {
        "name": name, "ver": ver, "pack": pack, "ctx": ctx, "kv": kv,
        "vram_reserve": vram_reserve, "pw": pw, "prefill": prefill, "ple_io": ple_io,
        "drafter": drafter, "spec": spec, "draft_conf": draft_conf, "spec_min_p": spec_min_p,
        "suffix_draft": suffix_draft, "extra_args": list(extra_args or []),
        "extra_env": dict(extra_env or {}), "use_learned_profile": use_learned_profile,
    }


def build_phase_arms(phase: str):
    if phase == "p1":
        # Phase 1: Core VRAM, KV-resident, CPU workers (HT), and pcie_frac curve at 64K
        return [
            make_spec("p1_base_r48_pw3_auto"),
            make_spec("p1_r24", vram_reserve=24),
            make_spec("p1_r16", vram_reserve=16),
            make_spec("p1_r0", vram_reserve=0),
            make_spec("p1_kvres_8192", extra_args=["--kv-resident", "8192"], extra_env={"STRATA_KV_AUTO_RESIDENT": "0"}),
            make_spec("p1_kvres_4096", extra_args=["--kv-resident", "4096"], extra_env={"STRATA_KV_AUTO_RESIDENT": "0", "STRATA_KV_RESIDENT_MIN": "4096"}),
            make_spec("p1_pw2", pw=2),
            make_spec("p1_pw4", pw=4),
            make_spec("p1_pw6", pw=6),
            make_spec("p1_pw7", pw=7),
            make_spec("p1_pf_035", extra_args=["--pcie-frac", "0.35"]),
            make_spec("p1_pf_045", extra_args=["--pcie-frac", "0.45"]),
            make_spec("p1_pf_050", extra_args=["--pcie-frac", "0.50"]),
            make_spec("p1_pf_055", extra_args=["--pcie-frac", "0.55"]),
            make_spec("p1_pf_060", extra_args=["--pcie-frac", "0.60"]),
            make_spec("p1_pf_070", extra_args=["--pcie-frac", "0.70"]),
            make_spec("p1_pf_080", extra_args=["--pcie-frac", "0.80"]),
            make_spec("p1_pf_100", extra_args=["--pcie-frac", "1.00"]),
        ]
    raise ValueError(f"Unknown phase {phase}")


def run_arm(outdir: Path, s: dict, port: int, prompts=PROMPTS):
    kill_existing()
    cpu_c, gpu_c, sen2_c, cool_s = wait_cooldown()
    op = OP_V35 if s["pack"] == "v35" else OP_XXS
    model_name = "qwen4-35b-a3b-ud-iq3s-v35-strata" if s["pack"] == "v35" else "qwen4-35b-a3b-gsq-iq3xxs-strata"
    engdir = ENG_ROOT / f"strata-q4-lite-{s['ver']}-cuda12"
    srv = CTL_ROOT / s["ver"]
    tpy = srv / "python/bin/python3.12"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    log = outdir / f"{s['name']}-{stamp}.log"
    elog = outdir / f"{s['name']}-{stamp}.log.engine"
    tlog = outdir / f"{s['name']}-{stamp}-telemetry.csv"
    cfg_path = outdir / f"{s['name']}-cfg.json"

    prof_file = op / ("pack/expert-profile-learned.bin" if s["use_learned_profile"] else "pack/expert-profile-learned-snap.bin")
    args = [
        "--pack", str(op / "pack"),
        "--native", str(op / "trunk40.gguf"),
        "--native-dense-gguf", str(op / "trunk40.gguf"),
        "--ple-gguf", str(S2),
        "--ple-io", s["ple_io"],
        "--expert-cache", "auto",
        "--prefill", str(s["prefill"]),
        "--max-context", str(s["ctx"]),
        "--kv", s["kv"],
        "--expert-profile", str(prof_file),
        "--vram-reserve-mib", str(s["vram_reserve"]),
        "--pool-workers", str(s["pw"]),
        "--conversation-cache-mib", "512",
    ]
    if s["drafter"] == "dflash2":
        args += [
            "--spec", str(s["spec"]),
            "--spec-min-p", str(s["spec_min_p"]),
            "--draft", "dflash2",
            "--draft-model", str(DF2 / "qwen4-35b-a3b-dflash2.q4_0-selq4.pack"),
            "--draft-fallback", "none",
            "--mtp-draft-vocab", str(DF2 / "draft_vocab.bin"),
            "--draft-conf", str(s["draft_conf"]),
            "--draft-tap", "block-input",
        ]
    elif s["drafter"] == "mtp":
        args += [
            "--spec", str(s["spec"]),
            "--spec-min-p", str(s["spec_min_p"]),
            "--mtp", str(MTP_DIR),
            "--draft", "mtp",
            "--mtp-draft-vocab", str(MTP_DIR / "draft_vocab.bin"),
        ]
    elif s["drafter"] == "none":
        pass  # omit --draft and --spec for plain autoregressive decode
    if s["suffix_draft"] > 0:
        args += ["--suffix-draft", str(s["suffix_draft"])]
    args += s["extra_args"]

    env = dict(BASE_ENV)
    env.update(s["extra_env"])

    cfg = {
        "exe": str(engdir / "strata"),
        "args": args, "args_written": args,
        "cwd": str(srv),
        "tokenizer": str(op / "pack/tokenizer"),
        "model_name": model_name,
        "log": str(elog),
        "lib_dirs": [str(engdir)],
        "port": port, "env": env,
        "gpu": 0, "gpus_asked": True,
        "reasoning_effort": "none",
    }
    cfg_path.write_text(json.dumps(cfg, indent=2))

    print(f"\n>>> ARM {s['name']} | ctx={s['ctx']} kv={s['kv']} r={s['vram_reserve']} pw={s['pw']} draft={s['drafter']}(spec={s['spec']}) | start cpu={cpu_c:.0f}C gpu={gpu_c:.0f}C sen2={sen2_c:.0f}C (cool {cool_s}s)", flush=True)
    tproc = subprocess.Popen(["python3", str(TELEMETRY_SCRIPT), str(tlog), "1"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    lf = log.open("w")
    t0 = time.monotonic()
    sproc = subprocess.Popen(
        [str(tpy), "serve/server.py", "--engine", "strata", "--config", str(cfg_path),
         "--host", "127.0.0.1", "--port", str(port), "--no-api-key"],
        cwd=str(srv), stdout=lf, stderr=subprocess.STDOUT,
    )
    ready = False
    for _ in range(150):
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
    boot_s = round(time.monotonic() - t0, 1)

    results = {}
    req_err = None
    if ready:
        try:
            for pname, prompt, max_tok, temp, seed in prompts:
                res = chat_request(port, model_name, prompt, max_tok, temp, seed)
                res.pop("content", None)
                results[pname] = res
                print(f"    {pname:14s}: wall={res['wall_s']:6.2f}s ct={res['completion_tokens']:3d} tps={res['wall_tok_s']:5.2f} | {res['preview'][:50]}", flush=True)
        except Exception as e:
            req_err = str(e)
            print(f"    REQUEST ERROR: {req_err}", flush=True)
    else:
        print(f"    FAILED TO BOOT in {boot_s}s", flush=True)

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

    ec_err = ec_error_count()
    eng = parse_engine_log(elog)
    tel = parse_telemetry(tlog)
    smoke_ok = ready and req_err is None and "391" in results.get("smoke", {}).get("preview", "")
    wall_p123 = None
    if all(k in results for k in ("p1_short_code", "p2_med_code", "p3_sampled")):
        wall_p123 = round(results["p1_short_code"]["wall_s"] + results["p2_med_code"]["wall_s"] + results["p3_sampled"]["wall_s"], 2)

    rec = {
        "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
        "spec": s, "ready": ready, "boot_s": boot_s, "smoke_ok": smoke_ok,
        "req_err": req_err, "wall_p123": wall_p123, "ec_errors": ec_err,
        "start_cpu_c": cpu_c, "start_gpu_c": gpu_c, "start_sen2_c": sen2_c,
        "prompts": results, "engine": eng, "telemetry": tel,
        "files": {"log": str(log), "engine_log": str(elog), "telemetry": str(tlog)},
    }
    print(f"<<< DONE {s['name']} | ok={smoke_ok} wall={wall_p123}s boot={boot_s}s slots={eng.get('slots')} vfree={eng.get('free_req_mib')}MiB ram_min={tel.get('ram_avail_mib_min')}MiB ec={ec_err}", flush=True)
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--outdir", required=True)
    ap.add_argument("--phase", default="p1")
    ap.add_argument("--spec-json", help="Path to JSON list of arm specs (overrides --phase)")
    ap.add_argument("--port", type=int, default=8099)
    ap.add_argument("--resume", action="store_true")
    args = ap.parse_args()

    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    jsonl = outdir / "results.jsonl"

    done = set()
    if args.resume and jsonl.exists():
        for line in jsonl.read_text().splitlines():
            if line.strip():
                try:
                    done.add(json.loads(line)["spec"]["name"])
                except Exception:
                    pass

    specs = json.loads(Path(args.spec_json).read_text()) if args.spec_json else build_phase_arms(args.phase)
    with jsonl.open("a") as fh:
        for s in specs:
            if s["name"] in done:
                print(f"SKIP {s['name']} (already in results.jsonl)", flush=True)
                continue
            rec = run_arm(outdir, s, args.port)
            fh.write(json.dumps(rec) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
            if rec["ec_errors"] > 0:
                print(f"ABORTING: EC errors detected ({rec['ec_errors']})", flush=True)
                sys.exit(2)


if __name__ == "__main__":
    main()
