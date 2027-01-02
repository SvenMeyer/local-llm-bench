#!/usr/bin/env python3
"""Cooled long-context benchmark & profiler for MedGemma-2 26B-A4B on PolyStrata.

Enforces local-llm-bench house rules:
- Verifies gpu_unlock (0000:01:00.0)
- 8-bit KV cache (--kv int8) and flash attention ON
- Cooldown to SEN6 <= 56 C and CPU <= 62 C before every arm
- Identical warm-up before measurements
- Reversed ABBA pass order when --passes >= 2
- 1 Hz telemetry: GPU W, SM clock, VRAM MiB, SEN6 start->max->end, CPU max, 400 MHz brake s
- Measures Short (DKA + DOAC), 11k, 28k, and 55k clinical research prompts (Greedy & Studio)
- Checks 8/8 exact clinical needle recall at 55k and saves transcripts for greedy parity checks
- Optional STRATA_POLY_PHASE_PROF=1 capture for exact GPU phase timing breakdown
"""
import argparse
import glob
import json
import os
import re
import signal
import statistics as st
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path("/home/sum/DEV/AI/local-llm-bench")
sys.path.insert(0, str(ROOT / "bench"))
import importlib.util

_spec = importlib.util.spec_from_file_location("med_ab", str(ROOT / "bench/medgemma2-polystrata-ab.py"))
med_ab = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(med_ab)

POLY_REPO = med_ab.POLY_REPO
DEFAULT_BIN = med_ab.POLY_BIN
POLY_SRV = med_ab.POLY_SRV
POLY_PY = med_ab.POLY_PY
MED_GGUF = med_ab.MED_GGUF
MTP_GGUF = med_ab.MTP_GGUF
TOK_DIR = med_ab.TOK_DIR
EPROF = Path(os.path.expanduser("~/.cache/huggingface/packs/medgemma2-26b-a4b-polystrata/expert-profile.bin"))

NEEDLE_55K_FOOTER = (
    "TASK (Answer concisely with exact values from the evidence records above):\n"
    "For Vignette C-003 and Vignette C-012, report:\n"
    "1. Exact eGFR, UACR, serum K+, and LVEF values.\n"
    "2. Whether Finerenone initiation is safe (Yes/No) based on baseline serum K+ <= 4.8 mmol/L.\n"
    "3. Then provide a detailed 3-paragraph clinical synthesis of SGLT2i + GLP-1 RA + finerenone sequencing.\n"
)


def build_long_prompt(target_words: int, needle_task: bool = False) -> str:
    txt = med_ab.build_medical_research_prompt(target_words)
    if needle_task:
        idx = txt.rfind("TASK:\n")
        if idx >= 0:
            txt = txt[:idx] + NEEDLE_55K_FOOTER
    return txt


def check_needle_recall(text: str) -> tuple[int, int, dict]:
    """Verify 8/8 exact clinical metrics for Vignette C-003 & C-012."""
    low = text.lower()
    checks = {
        "c003_egfr_45": bool(re.search(r"c-?003.{0,260}\b45\b", low, re.S)),
        "c003_uacr_456": bool(re.search(r"c-?003.{0,260}\b456\b", low, re.S)),
        "c003_k_5.0": bool(re.search(r"c-?003.{0,260}\b5\.0\b", low, re.S)),
        "c003_lvef_57": bool(re.search(r"c-?003.{0,260}\b57\b", low, re.S)),
        "c012_egfr_60": bool(re.search(r"c-?012.{0,260}\b60\b", low, re.S)),
        "c012_uacr_1689": bool(re.search(r"c-?012.{0,260}\b1,?689\b", low, re.S)),
        "c012_k_4.4": bool(re.search(r"c-?012.{0,260}\b4\.4\b", low, re.S)),
        "c012_lvef_30": bool(re.search(r"c-?012.{0,260}\b30\b", low, re.S)),
    }
    return sum(checks.values()), len(checks), checks


def start_poly_server(arm: dict, port: int, out_dir: Path, run_tag: str, phase_prof: bool = False):
    log_path = out_dir / f"{run_tag}.server.log"
    eng_log = out_dir / f"{run_tag}.engine.log"
    cfg_path = out_dir / f"{run_tag}.poly.json"
    exe = str(arm.get("exe", DEFAULT_BIN))
    eng_args = [
        "--model", str(arm.get("gguf", MED_GGUF)),
        "--max-context", str(arm.get("ctx", 65536)),
        "--kv", arm.get("kv", "int8"),
        "--vram-reserve-mib", str(arm.get("vram_reserve", 256)),
    ]
    if arm.get("vram_pool", True):
        eng_args += ["--vram-pool"]
    if arm.get("expert_profile", True) and EPROF.exists():
        eng_args += ["--expert-profile", str(EPROF)]
    if arm.get("threads"):
        eng_args += ["--threads", str(arm["threads"])]
    if arm.get("pin_workers"):
        eng_args += ["--pin-workers", str(arm["pin_workers"])]
    mtp = arm.get("mtp", 4)
    if mtp:
        eng_args += ["--draft-model", str(arm.get("draft_gguf", MTP_GGUF))]
        if isinstance(mtp, int) and mtp > 0:
            eng_args += ["--mtp-window", str(mtp)]
        if arm.get("leviathan", True):
            eng_args += ["--leviathan"]
    if arm.get("draft_vocab") is not None:
        eng_args += ["--draft-vocab", str(arm["draft_vocab"])]
    eng_args += arm.get("extra_args", [])

    env = {"CUDA_MODULE_LOADING": "LAZY", **arm.get("env", {})}
    if phase_prof:
        env["STRATA_POLY_PHASE_PROF"] = "1"
        env["STRATA_POLY_PHASE_PROF_JSON"] = str(out_dir / f"{run_tag}.phase_prof.json")

    cfg = {
        "exe": exe,
        "args": eng_args,
        "args_written": eng_args,
        "cwd": str(POLY_SRV),
        "tokenizer": str(TOK_DIR),
        "model_name": "medgemma-2-26b-a4b",
        "arch": "gemma4",
        "log": str(eng_log),
        "lib_dirs": [os.path.dirname(exe), "/opt/cuda/lib64"],
        "port": port,
        "gpu": 0,
        "gpus_asked": True,
        "env": env,
        "sampling": {"logit_bias": {"1": -10}},
    }
    cfg_path.write_text(json.dumps(cfg, indent=1))
    cmd = [
        str(POLY_PY), str(POLY_SRV / "serve/server.py"),
        "--engine", "strata", "--config", str(cfg_path),
        "--host", "127.0.0.1", "--port", str(port), "--no-api-key",
    ]
    lf = open(log_path, "w")
    proc = subprocess.Popen(cmd, cwd=str(POLY_SRV), stdout=lf, stderr=subprocess.STDOUT, start_new_session=True)
    return proc, lf, log_path, eng_log


def stop_poly_clean(proc: subprocess.Popen, lf):
    # Send SIGINT/SIGTERM to server.py so it cleanly closes engine stdin and triggers PHASE_PROF flush
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except Exception:
        try:
            proc.terminate()
        except Exception:
            pass
    try:
        proc.wait(timeout=20)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        except Exception:
            proc.kill()
        proc.wait(timeout=5)
    try:
        lf.close()
    except Exception:
        pass
    time.sleep(3)


def parse_engine_log_details(eng_log: Path) -> dict:
    if not eng_log.exists():
        return {}
    txt = eng_log.read_text(errors="replace")
    out = {}
    m = re.search(r"loaded in ([0-9.]+) s;\s*(\d+)\s*of\s*(\d+)\s*routed experts in VRAM", txt)
    if m:
        out["load_s"] = float(m.group(1))
        out["init_gpu_experts"] = int(m.group(2))
        out["total_experts"] = int(m.group(3))
    m_topo = re.search(r"CUDA topology:.*", txt)
    if m_topo:
        out["topology"] = m_topo.group(0)
    arenas = re.findall(r"arena=(\d+)\s*MiB", txt)
    if arenas:
        out["arena_min_mib"] = min(int(x) for x in arenas)
        out["arena_last_mib"] = int(arenas[-1])
    shrinks = re.findall(r"expert cache\s*(\d+)\s*->\s*(\d+)\s*experts", txt)
    if shrinks:
        out["last_expert_slots"] = int(shrinks[-1][1])
    out["vram_guard_events"] = txt.count("VRAM pressure guard:")
    return out


SUITES = {
    # Fast diagnostic: warmup + short + 11k + 28k + 55k (greedy only)
    "diag": [
        ("short_dka", "greedy", med_ab.MEDICAL_PROMPTS_SHORT[0][1], 384, False),
        ("ctx_11k", "greedy", build_long_prompt(4000, False), 512, False),
        ("ctx_28k", "greedy", build_long_prompt(10500, False), 512, False),
        ("ctx_55k", "greedy", build_long_prompt(20800, True), 512, True),
    ],
    # Pure 55k isolated decode profile (for clean PHASE_PROF breakdown of 55k!)
    "prof55k": [
        ("ctx_55k", "greedy", build_long_prompt(20800, True), 512, True),
    ],
    # Pure 28k isolated decode profile
    "prof28k": [
        ("ctx_28k", "greedy", build_long_prompt(10500, False), 512, False),
    ],
    # Fast screening suite: short (greedy+studio) + 11k (studio) + 28k (greedy) + 55k (greedy+needle)
    "screen": [
        ("short_dka", "greedy", med_ab.MEDICAL_PROMPTS_SHORT[0][1], 384, False),
        ("short_dka", "studio", med_ab.MEDICAL_PROMPTS_SHORT[0][1], 384, False),
        ("ctx_11k", "studio", build_long_prompt(4000, False), 512, False),
        ("ctx_28k", "greedy", build_long_prompt(10500, False), 512, False),
        ("ctx_55k", "greedy", build_long_prompt(20800, True), 512, True),
    ],
    # Long-context focus: 28k (greedy + studio) + 55k (greedy + studio)
    "longonly": [
        ("ctx_28k", "greedy", build_long_prompt(10500, False), 512, False),
        ("ctx_28k", "studio", build_long_prompt(10500, False), 512, False),
        ("ctx_55k", "greedy", build_long_prompt(20800, True), 512, True),
        ("ctx_55k", "studio", build_long_prompt(20800, True), 512, True),
    ],
    # Full validation suite: 2 short + 11k + 28k + 55k across both Greedy & Studio
    "full": [
        ("short_dka", "greedy", med_ab.MEDICAL_PROMPTS_SHORT[0][1], 512, False),
        ("short_doac", "greedy", med_ab.MEDICAL_PROMPTS_SHORT[2][1], 512, False),
        ("ctx_11k", "greedy", build_long_prompt(4000, False), 512, False),
        ("ctx_28k", "greedy", build_long_prompt(10500, False), 512, False),
        ("ctx_55k", "greedy", build_long_prompt(20800, True), 512, True),
        ("short_dka", "studio", med_ab.MEDICAL_PROMPTS_SHORT[0][1], 512, False),
        ("short_doac", "studio", med_ab.MEDICAL_PROMPTS_SHORT[2][1], 512, False),
        ("ctx_11k", "studio", build_long_prompt(4000, False), 512, False),
        ("ctx_28k", "studio", build_long_prompt(10500, False), 512, False),
        ("ctx_55k", "studio", build_long_prompt(20800, True), 512, True),
    ],
}

DEFAULT_ARMS = {
    "baseline": {},
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default=time.strftime("%Y%m%d-%H%M"))
    ap.add_argument("--suite", choices=sorted(SUITES.keys()), default="screen")
    ap.add_argument("--arms", default="baseline")
    ap.add_argument("--arms-json", default="")
    ap.add_argument("--passes", type=int, default=1)
    ap.add_argument("--warmup", type=int, default=1)
    ap.add_argument("--max-sen6", type=float, default=56.0)
    ap.add_argument("--max-cpu", type=float, default=62.0)
    ap.add_argument("--port", type=int, default=8097)
    ap.add_argument("--phase-prof", action="store_true")
    ap.add_argument("--cool-between-long", action="store_true",
                    help="Cool to --max-sen6 / --max-cpu before every ctx_28k / ctx_55k prompt to prevent Dell SEN6 hysteresis.")
    args = ap.parse_args()

    med_ab.check_gpu_unlock()
    arm_defs = dict(DEFAULT_ARMS)
    if args.arms_json:
        arm_defs.update(json.loads(Path(args.arms_json).read_text()))

    arm_names = [a.strip() for a in args.arms.split(",") if a.strip()]
    for a in arm_names:
        if a not in arm_defs:
            sys.exit(f"Unknown arm {a!r}. Available: {sorted(arm_defs)}")

    out_dir = ROOT / "runs" / f"medgemma2-longctx-{args.tag}"
    out_dir.mkdir(parents=True, exist_ok=True)
    cases = SUITES[args.suite]

    schedule = []
    for p in range(args.passes):
        order = arm_names if (p % 2 == 0) else list(reversed(arm_names))
        for a in order:
            schedule.append((p, a))

    all_rows = []
    for pass_idx, arm_name in schedule:
        arm = arm_defs[arm_name]
        run_tag = f"p{pass_idx}_{arm_name}"
        print(f"\n================ [{time.strftime('%H:%M:%S')}] {run_tag} (suite={args.suite}) ================", flush=True)
        med_ab.cool_down(args.max_sen6, args.max_cpu)
        proc, lf, log_path, eng_log = start_poly_server(arm, args.port, out_dir, run_tag, phase_prof=args.phase_prof)
        if not med_ab.wait_health(args.port, proc, timeout_s=240):
            print(f"ERROR: {run_tag} failed to start! Tail of {eng_log}:", flush=True)
            if eng_log.exists():
                print("\n".join(eng_log.read_text(errors="replace").splitlines()[-30:]), flush=True)
            stop_poly_clean(proc, lf)
            continue

        tel = med_ab.TelemetrySampler()
        tel.start()
        try:
            for w in range(args.warmup):
                w_res = med_ab.stream_chat(
                    args.port,
                    [{"role": "user", "content": "Briefly summarize the diagnostic criteria and first-line management of community-acquired pneumonia in adults."}],
                    max_tokens=256, temperature=0.0, thinking=False,
                )
                print(f"  [warmup {w+1}] {w_res['comp_n']} tok, wall_tg={w_res['wall_tg']} t/s, eng_tg={w_res['eng_tg']} t/s", flush=True)

            for ci, (cname, mode, ptext, mtok, do_needle) in enumerate(cases):
                if args.cool_between_long and cname in ("ctx_28k", "ctx_55k"):
                    med_ab.cool_down(args.max_sen6, args.max_cpu)
                temp = 0.0 if mode == "greedy" else 1.0
                think = False if mode == "greedy" else True
                res = med_ab.stream_chat(
                    args.port,
                    [{"role": "user", "content": ptext}],
                    max_tokens=mtok, temperature=temp, thinking=think, seed=4242 + ci,
                )
                ptel = tel.summarize(res["t0"], res["t1"])
                needle_str = ""
                needle_hit = None
                if do_needle:
                    nh, nt, nd = check_needle_recall(res["content"] + "\n" + res["reasoning"])
                    needle_hit = f"{nh}/{nt}"
                    needle_str = f" needle={needle_hit}"
                row = {
                    "pass": pass_idx, "arm": arm_name, "case": cname, "mode": mode,
                    "prompt_n": res["prompt_n"], "comp_n": res["comp_n"], "finish": res["finish"],
                    "ttft_s": res["ttft_s"], "total_s": res["total_s"],
                    "wall_pp": res["wall_pp"], "wall_tg": res["wall_tg"],
                    "eng_pp": res["eng_pp"], "eng_tg": res["eng_tg"],
                    "draft_n": res["draft_n"], "draft_acc": res["draft_acc"],
                    "needle": needle_hit, "tel": ptel,
                }
                all_rows.append(row)
                if pass_idx == 0:
                    (out_dir / f"{run_tag}_{mode}_{cname}.txt").write_text(
                        f"REASONING:\n{res['reasoning']}\n\nCONTENT:\n{res['content']}\n"
                    )
                acc_s = f" acc={res['draft_acc']}/{res['draft_n']}({res['draft_acc']/res['draft_n']:.2f})" if res["draft_n"] else ""
                print(
                    f"  [{mode:6s} {cname:10s}] p={res['prompt_n']:5d} c={res['comp_n']:3d} "
                    f"PP={res['eng_pp']:6.0f} (ttft={res['ttft_s']:5.1f}s) "
                    f"TG(eng={res['eng_tg']:5.1f} wall={res['wall_tg']:5.1f}){acc_s}{needle_str} "
                    f"SEN6={ptel.get('sen6_start')}->{ptel.get('sen6_max')}C "
                    f"W={ptel.get('gpu_w_active')}W brk=c{ptel.get('cpu_brake_s')}/g{ptel.get('gpu_brake_s')}s",
                    flush=True,
                )
        finally:
            arm_tel = tel.finish()
            stop_poly_clean(proc, lf)
            ed = parse_engine_log_details(eng_log)
            print(
                f"  [ARM DONE {run_tag}] VRAM_max={arm_tel.get('vram_max')}MiB free_min={arm_tel.get('vram_free_min')}MiB "
                f"SEN6={arm_tel.get('sen6_start')}->{arm_tel.get('sen6_max')}->{arm_tel.get('sen6_end')}C "
                f"W_act={arm_tel.get('gpu_w_active')}W brk=c{arm_tel.get('cpu_brake_s')}/g{arm_tel.get('gpu_brake_s')}s {ed}",
                flush=True,
            )

    (out_dir / "results.json").write_text(json.dumps(all_rows, indent=2))
    print("\n================ SUMMARY ================", flush=True)
    case_keys = []
    for c in cases:
        k = (c[0], c[1])
        if k not in case_keys:
            case_keys.append(k)
    for cname, mode in case_keys:
        print(f"\n--- {cname} ({mode}) ---")
        print(f"{'arm':28s} {'PP_eng':>8s} {'TG_eng':>8s} {'TG_wall':>8s} {'acc':>6s} {'needle':>7s} {'W_act':>6s} {'SEN6max':>7s} {'brk_s':>6s}")
        for a in arm_names:
            rs = [r for r in all_rows if r["arm"] == a and r["case"] == cname and r["mode"] == mode]
            if not rs:
                continue
            pp = st.mean(r["eng_pp"] or r["wall_pp"] for r in rs)
            etg = st.mean(r["eng_tg"] or r["wall_tg"] for r in rs)
            wtg = st.mean(r["wall_tg"] for r in rs)
            dn = sum(r["draft_n"] for r in rs)
            da = sum(r["draft_acc"] for r in rs)
            acc = (da / dn) if dn else 0.0
            ndl = rs[0]["needle"] or "-"
            wact = st.mean(r["tel"]["gpu_w_active"] for r in rs if r["tel"].get("gpu_w_active")) if any(r["tel"].get("gpu_w_active") for r in rs) else 0
            s6m = max((r["tel"].get("sen6_max") or 0) for r in rs)
            brk = sum((r["tel"].get("cpu_brake_s") or 0) + (r["tel"].get("gpu_brake_s") or 0) for r in rs)
            print(f"{a:28s} {pp:8.1f} {etg:8.2f} {wtg:8.2f} {acc:6.2f} {ndl:>7s} {wact:6.1f} {s6m:7.1f} {brk:6d}")
    print(f"\nSaved results to: {out_dir}")


if __name__ == "__main__":
    main()
