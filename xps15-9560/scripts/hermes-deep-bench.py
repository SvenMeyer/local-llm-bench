#!/usr/bin/env python3
"""Phase 5 confirmation harness: multi-prompt + 10K Hermes-scale cold prefill + turn-2 prefix reuse."""
import importlib.util
import json
import os
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

spec_mod = importlib.util.spec_from_file_location("sweep", Path(__file__).with_name("overnight-qwen4-sweep.py"))
sw = importlib.util.module_from_spec(spec_mod)
spec_mod.loader.exec_module(sw)


def build_10k_prompt():
    # Deterministic ~10,000-token synthetic Hermes coding/system + multi-file review context
    header = (
        "You are Hermes, an autonomous engineering agent running on Linux. "
        "Below is a repository snapshot of a rate-limiting and caching service. "
        "Analyze it carefully and prepare to answer questions and propose exact patches.\n\n"
    )
    chunk_tpl = (
        "### File: src/services/worker_{i:02d}.py\n"
        "```python\n"
        "import asyncio, time, threading, logging\n"
        "from collections import OrderedDict, deque\n\n"
        "logger = logging.getLogger('worker.{i:02d}')\n\n"
        "class WorkerPool{i:02d}:\n"
        "    def __init__(self, max_rate: float = {rate:.1f}, burst: int = {burst}, ttl_s: float = 60.0):\n"
        "        self.max_rate = max_rate\n"
        "        self.burst = burst\n"
        "        self.ttl_s = ttl_s\n"
        "        self.tokens = float(burst)\n"
        "        self.last_refill = time.monotonic()\n"
        "        self.cache = OrderedDict()\n"
        "        self.queue = deque(maxlen=256)\n"
        "        self.lock = threading.Lock()\n\n"
        "    def acquire(self, cost: float = 1.0) -> bool:\n"
        "        now = time.monotonic()\n"
        "        dt = max(0.0, now - self.last_refill)\n"
        "        self.tokens = min(float(self.burst), self.tokens + dt * self.max_rate)\n"
        "        self.last_refill = now\n"
        "        with self.lock:\n"
        "            if self.tokens >= cost:\n"
        "                self.tokens -= cost\n"
        "                return True\n"
        "            return False\n\n"
        "    def put_cached(self, key: str, value: dict):\n"
        "        with self.lock:\n"
        "            if key in self.cache:\n"
        "                self.cache.move_to_end(key)\n"
        "            elif len(self.cache) >= 512:\n"
        "                self.cache.popitem(last=False)\n"
        "            self.cache[key] = (value, time.monotonic() + self.ttl_s)\n\n"
        "    def metrics(self) -> dict:\n"
        "        return {{'id': {i}, 'tokens': self.tokens, 'cached': len(self.cache), 'queued': len(self.queue)}}\n"
        "```\n\n"
    )
    body = "".join(chunk_tpl.format(i=i, rate=10.0 + i * 0.5, burst=20 + i) for i in range(28))
    tail = (
        "Task (Turn 1): Identify the single most critical concurrency bug shared across WorkerPool00..WorkerPool27 "
        "(specifically check `acquire` lock scope) and write a concise unified diff patch fix for WorkerPool07 only. "
        "Keep the answer under 180 words."
    )
    return header + body + tail


WIN_STACK = {
    "STRATA_CPU_IQ_ALL_EXACT1": "1",
    "STRATA_QFUSE": "1",
    "STRATA_HC_UPMIX": "1",
    "STRATA_ATTN_DAILY": "1",
    "STRATA_SMALL_UNR": "3",
    "STRATA_TSUM": "1",
    "STRATA_GR_NORM_FAST": "1",
    "STRATA_SH_STREAM": "1",
    "STRATA_PLE_COPY_STREAM": "1",
    "STRATA_PLE_BATCH_FUSED": "1",
    "STRATA_IQ4NL_GATHER_VECTOR": "1",
    "STRATA_GDN_AB_KBURST": "1",
    "STRATA_HC_Q8": "1",
    "STRATA_ADAPT_FETCH": "2",
    "STRATA_ADAPT_FETCH_MIN": "0",
    "STRATA_ADAPT_FETCH_MARGIN": "0.2",
}


def make_arm(name, *, pack="v35", kv="int8", prefill="512", snum=4, conf="0.55",
             pf="0.40", extra_args=None, extra_env=None, use_stock=False):
    if use_stock:
        env = {}
        ea = []
    else:
        env = dict(WIN_STACK)
        if extra_env:
            env.update(extra_env)
        ea = (["--pcie-frac", pf] if pf else []) + list(extra_args or [])
    return sw.make_spec(
        name, ver="0.1.100", pack=pack, ctx=65536, kv=kv, vram_reserve=48,
        pw=3, prefill=prefill, ple_io="direct", drafter="dflash2",
        spec=snum, draft_conf=conf, spec_min_p="0.5", extra_args=ea, extra_env=env,
    )


def run_arm_deep(outdir: Path, s: dict, port: int, prompt_10k: str):
    import subprocess
    sw.kill_existing()
    cpu_c, gpu_c, sen2_c, cool_s = sw.wait_cooldown()
    op = sw.OP_V35 if s["pack"] == "v35" else sw.OP_XXS
    model_name = "qwen4-35b-a3b-ud-iq3s-v35-strata" if s["pack"] == "v35" else "qwen4-35b-a3b-gsq-iq3xxs-strata"
    engdir = sw.ENG_ROOT / f"strata-q4-lite-{s['ver']}-cuda12"
    srv = sw.CTL_ROOT / s["ver"]
    tpy = srv / "python/bin/python3.12"
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    log = outdir / f"{s['name']}-{stamp}.log"
    elog = outdir / f"{s['name']}-{stamp}.log.engine"
    tlog = outdir / f"{s['name']}-{stamp}-telemetry.csv"
    cfg_path = outdir / f"{s['name']}-cfg.json"

    args = [
        "--pack", str(op / "pack"),
        "--native", str(op / "trunk40.gguf"),
        "--native-dense-gguf", str(op / "trunk40.gguf"),
        "--ple-gguf", str(sw.S2),
        "--ple-io", s["ple_io"],
        "--expert-cache", "auto",
        "--prefill", str(s["prefill"]),
        "--max-context", str(s["ctx"]),
        "--kv", s["kv"],
        "--expert-profile", str(op / "pack/expert-profile-learned-snap.bin"),
        "--vram-reserve-mib", str(s["vram_reserve"]),
        "--pool-workers", str(s["pw"]),
        "--conversation-cache-mib", "512",
        "--spec", str(s["spec"]),
        "--spec-min-p", str(s["spec_min_p"]),
        "--draft", "dflash2",
        "--draft-model", str(sw.DF2 / "qwen4-35b-a3b-dflash2.q4_0-selq4.pack"),
        "--draft-fallback", "none",
        "--mtp-draft-vocab", str(sw.DF2 / "draft_vocab.bin"),
        "--draft-conf", str(s["draft_conf"]),
        "--draft-tap", "block-input",
    ] + s["extra_args"]

    env = dict(sw.BASE_ENV)
    env.update(s["extra_env"])
    cfg = {
        "exe": str(engdir / "strata"), "args": args, "args_written": args,
        "cwd": str(srv), "tokenizer": str(op / "pack/tokenizer"),
        "model_name": model_name, "log": str(elog), "lib_dirs": [str(engdir)],
        "port": port, "env": env, "gpu": 0, "gpus_asked": True, "reasoning_effort": "none",
    }
    cfg_path.write_text(json.dumps(cfg, indent=2))

    print(f"\n>>> DEEP {s['name']} | prefill={s['prefill']} kv={s['kv']} spec={s['spec']} conf={s['draft_conf']} | start cpu={cpu_c:.0f}C gpu={gpu_c:.0f}C sen2={sen2_c:.0f}C (cool {cool_s}s)", flush=True)
    tproc = subprocess.Popen(["python3", str(sw.TELEMETRY_SCRIPT), str(tlog), "1"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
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
            for pname, prompt, max_tok, temp, seed in sw.PROMPTS:
                res = sw.chat_request(port, model_name, prompt, max_tok, temp, seed)
                res.pop("content", None)
                results[pname] = res
                print(f"    {pname:14s}: wall={res['wall_s']:6.2f}s ct={res['completion_tokens']:3d} tps={res['wall_tok_s']:5.2f}", flush=True)
            # 10K cold Hermes agent prompt (turn 1)
            t1_msgs = [{"role": "user", "content": prompt_10k}]
            r1 = sw.chat_request(port, model_name, "", 256, 0.0, 42, messages=t1_msgs, timeout=480)
            t1_reply = r1.pop("content", "")
            results["hermes_10k_t1"] = r1
            print(f"    {'hermes_10k_t1':14s}: wall={r1['wall_s']:6.2f}s pt={r1['prompt_tokens']} ct={r1['completion_tokens']:3d}", flush=True)
            # Turn 2 with prefix reuse
            t2_msgs = t1_msgs + [
                {"role": "assistant", "content": t1_reply},
                {"role": "user", "content": "Now write 3 concise pytest unit tests verifying that the fixed WorkerPool07.acquire() is thread-safe under 8 concurrent threads. Reply with code only."},
            ]
            r2 = sw.chat_request(port, model_name, "", 256, 0.0, 42, messages=t2_msgs, timeout=300)
            r2.pop("content", None)
            results["hermes_10k_t2"] = r2
            print(f"    {'hermes_10k_t2':14s}: wall={r2['wall_s']:6.2f}s pt={r2['prompt_tokens']} ct={r2['completion_tokens']:3d}", flush=True)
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
    sw.kill_existing()
    tproc.terminate()
    try:
        tproc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        tproc.kill()
    lf.close()

    ec_err = sw.ec_error_count()
    eng = sw.parse_engine_log(elog)
    tel = sw.parse_telemetry(tlog)
    smoke_ok = ready and req_err is None and "391" in results.get("smoke", {}).get("preview", "")
    wall_p123 = round(results["p1_short_code"]["wall_s"] + results["p2_med_code"]["wall_s"] + results["p3_sampled"]["wall_s"], 2) if all(k in results for k in ("p1_short_code", "p2_med_code", "p3_sampled")) else None
    rec = {
        "ts": datetime.now().astimezone().isoformat(timespec="seconds"),
        "spec": s, "ready": ready, "boot_s": boot_s, "smoke_ok": smoke_ok,
        "req_err": req_err, "wall_p123": wall_p123, "ec_errors": ec_err,
        "prompts": results, "engine": eng, "telemetry": tel,
        "files": {"log": str(log), "engine_log": str(elog), "telemetry": str(tlog)},
    }
    print(f"<<< DONE DEEP {s['name']} | ok={smoke_ok} p123={wall_p123}s t1={results.get('hermes_10k_t1',{}).get('wall_s')}s t2={results.get('hermes_10k_t2',{}).get('wall_s')}s slots={eng.get('slots')} vfree={eng.get('free_req_mib')}MiB ec={ec_err}", flush=True)
    return rec


def main():
    outdir = Path(sys.argv[1]) if len(sys.argv) > 1 else sw.HOME / "DEV/AI/runs/overnight-p5-deep"
    outdir.mkdir(parents=True, exist_ok=True)
    jsonl = outdir / "results.jsonl"
    done = set()
    if jsonl.exists():
        for line in jsonl.read_text().splitlines():
            if line.strip():
                try:
                    done.add(json.loads(line)["spec"]["name"])
                except Exception:
                    pass
    prompt_10k = build_10k_prompt()
    arms = [
        make_arm("p5_stock_01100_64k", prefill="512", snum=6, conf="0.35", use_stock=True),
        make_arm("p5_win_pf512", prefill="512"),
        make_arm("p5_win_pf1024", prefill="1024"),
        make_arm("p5_win_pf2048", prefill="2048"),
        make_arm("p5_win_pf1024_kv8k", prefill="1024", extra_args=["--kv-resident", "8192"], extra_env={"STRATA_KV_AUTO_RESIDENT": "0"}),
        make_arm("p5_win_pf1024_nohcq8", prefill="1024", extra_env={"STRATA_HC_Q8": "0"}),
        make_arm("p5_win_pf1024_pf035", prefill="1024", pf="0.35"),
        make_arm("p5_win_k8v4_pf1024", prefill="1024", kv="k8v4"),
        make_arm("p5_win_q4_0_pf1024", prefill="1024", kv="q4_0"),
        make_arm("p5_xxs_win_pf1024", pack="xxs", prefill="1024"),
        # Second pass of top int8 candidate + stock for clean ABBA mean!
        make_arm("p5_win_pf1024_pass2", prefill="1024"),
        make_arm("p5_stock_01100_pass2", prefill="512", snum=6, conf="0.35", use_stock=True),
    ]
    with jsonl.open("a") as fh:
        for s in arms:
            if s["name"] in done:
                print(f"SKIP {s['name']}", flush=True)
                continue
            rec = run_arm_deep(outdir, s, 8099, prompt_10k)
            fh.write(json.dumps(rec) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
            if rec["ec_errors"] > 0:
                print(f"ABORTING: EC errors {rec['ec_errors']}", flush=True)
                sys.exit(2)


if __name__ == "__main__":
    main()
