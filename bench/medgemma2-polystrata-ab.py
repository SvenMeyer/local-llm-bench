#!/usr/bin/env python3
"""Cooled ABBA medical benchmark comparing llama.cpp vs PolyStrata (strata-poly) on MedGemma-2 26B-A4B.

Enforces local-llm-bench house rules:
- Verifies gpu_unlock (0000:01:00.0)
- 8-bit KV cache (q8_0 / int8) and flash attention ON
- Cooldown to SEN6 <= 56 C and CPU <= 62 C between arms
- Identical warm-up before measured passes (eliminates Dynamic Boost 42W vs steady 35W bias)
- Reversed ABBA pass order across arms
- 1 Hz telemetry logging: GPU W, GPU SM clock, VRAM MiB, SEN6 start->max->end, CPU temp, 400 MHz P-core brake s
- Captures both engine timings (PP/TG/draft acceptance) and end-to-end HTTP wall/stream TTFT & TG tok/s
- Saves full outputs for clinical quality & greedy parity inspection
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
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path("/home/sum/DEV/AI/local-llm-bench")
POLY_REPO = Path(os.path.expanduser("~/DEV/AI/engines/PolyStrata"))
POLY_BIN = POLY_REPO / "build-poly-native/strata-poly"
POLY_SRV = POLY_REPO / "terminal"
POLY_PY = Path(os.path.expanduser("~/.local/share/strata/components/control/0.1.100/python/bin/python3.12"))
LLAMA_BIN = Path("/home/sum/DEV/AI/engines/llama-b13604-cuda13.5/llama-server")
MED_GGUF = Path(os.path.expanduser(
    "~/.cache/huggingface/hub/models--unsloth--medgemma-2-26B-A4B-it-GGUF/"
    "snapshots/355d36e82e0e1758b3c956f283d9352ea75d6d15/medgemma-2-26B-A4B-it-UD-Q4_K_XL.gguf"
))
MTP_GGUF = Path(os.path.expanduser(
    "~/.cache/huggingface/hub/models--unsloth--gemma-4-26B-A4B-it-GGUF/"
    "snapshots/c099eb48e663fd284577b04978a94ffccb261841/MTP/mtp-gemma-4-26B-A4B-it-Q8_0.gguf"
))
TOK_DIR = Path(os.path.expanduser("~/.cache/huggingface/packs/medgemma2-26b-a4b-polystrata/tokenizer"))

# Core 4 medical prompts (identical to 2026-12-07/08 llama.cpp benchmarks for apples-to-apples comparison)
MEDICAL_PROMPTS_SHORT = [
    ("dka",
     "Explain the pathophysiology, diagnosis and stepwise management of diabetic ketoacidosis in adults, "
     "including fluid, insulin and potassium protocols."),
    ("vision_loss",
     "A 67-year-old presents with sudden painless vision loss in one eye. Give a structured differential "
     "diagnosis with key exam findings and urgent workup for each."),
    ("doac_warfarin",
     "Compare the mechanisms, indications, contraindications and major adverse effects of DOACs versus "
     "warfarin for atrial fibrillation."),
    ("ckd_stages",
     "Write a patient-friendly explanation of chronic kidney disease stages, what eGFR and albuminuria "
     "mean, and lifestyle and medication measures at each stage."),
]

# Medical research synthesis prompt (~6.5k tokens when padded with structured clinical study abstracts)
def build_medical_research_prompt(target_words: int = 4500) -> str:
    """Build a deterministic ~6k-token clinical research literature & multi-patient EHR review prompt."""
    header = (
        "You are assisting a clinical pharmacology & internal medicine research team reviewing longitudinal "
        "evidence on SGLT2 inhibitors, GLP-1 receptor agonists, and non-steroidal MRAs (finerenone) in adults "
        "with overlapping type 2 diabetes, heart failure (HFrEF and HFpEF), and chronic kidney disease (CKD).\n\n"
        "Below are structured study summaries and de-identified cohort vignettes from our evidence table:\n\n"
    )
    trials = [
        ("DAPA-CKD (Heerspink et al.)",
         "n=4,304 adults with eGFR 25-75 mL/min/1.73m2 and UACR 200-5000 mg/g (67.5% T2D, 32.5% non-diabetic CKD). "
         "Dapagliflozin 10 mg daily vs placebo on top of maximally tolerated ACEi/ARB. Primary composite (>=50% sustained "
         "eGFR decline, ESKD, or renal/CV death) HR 0.61 (95% CI 0.51-0.72, p<0.001). All-cause mortality HR 0.69. "
         "Initial acute eGFR dip ~3-4 mL/min in first 2 weeks followed by slower chronic slope (-1.67 vs -3.59 mL/min/yr). "
         "Key safety: no excess DKA in non-diabetic arm; monitor volume depletion in patients on loop diuretics."),
        ("EMPA-KIDNEY (Herrington et al.)",
         "n=6,609 adults with eGFR 20-45 (any UACR) or eGFR 45-90 with UACR >=200 mg/g; 54% without diabetes. "
         "Empagliflozin 10 mg vs placebo. Kidney disease progression or CV death HR 0.72 (95% CI 0.64-0.82). "
         "Benefit persisted down to eGFR 20 mL/min/1.73m2; relative slope attenuation strongest in higher albuminuria "
         "strata (UACR >=300), though chronic eGFR slope improved across all UACR subgroups including A1 (<30 mg/g)."),
        ("FIDELITY pooled analysis (FIDELIO-DKD + FIGARO-DKD)",
         "n=13,026 patients with T2D and CKD (eGFR >=25, UACR 30-5000) on maximized RAS blockade. Finerenone 10-20 mg "
         "vs placebo. CV composite HR 0.86 (0.78-0.95); kidney composite (>=57% eGFR drop, ESKD, renal death) HR 0.77 "
         "(0.67-0.88). Hyperkalemia (>=5.5 mmol/L) 14.0% vs 6.9%, discontinuation 1.7% vs 0.6%. Baseline K+ <=4.8 mmol/L "
         "required for initiation; concurrent SGLT2i attenuated hyperkalemia risk (HR ~0.45 for K+ >5.5 in subgroup)."),
        ("FLOW Trial (Perkovic et al.)",
         "n=3,533 adults with T2D and CKD (eGFR 50-75 with UACR 300-5000, or eGFR 25-50 with UACR 100-5000). "
         "Subcutaneous semaglutide 1.0 mg weekly vs placebo. Stopped early for efficacy: major kidney disease events "
         "HR 0.76 (95% CI 0.66-0.88, p=0.0003). Mean annual eGFR slope -2.19 vs -3.36 mL/min/1.73m2/yr (+1.16 slower). "
         "MACE HR 0.82, all-cause death HR 0.80. GI adverse events caused 4.5% vs 1.1% discontinuation; gradual titration."),
        ("DELIVER & EMPEROR-Preserved (HFpEF/HFmrEF)",
         "Dapagliflozin (DELIVER, n=6,263, LVEF >40%) CV death/worsening HF HR 0.82 (0.73-0.92). Empagliflozin "
         "(EMPEROR-Preserved, n=5,988, LVEF >40%) HR 0.79 (0.69-0.90). Consistent benefit across LVEF >=60% and across "
         "baseline CKD and diabetes status; rapid separation of Kaplan-Meier curves within 14-28 days."),
        ("CONFIDENCE Combination Design (Finerenone + Empagliflozin)",
         "Evaluates simultaneous initiation of finerenone + empagliflozin vs either monotherapy on 180-day UACR reduction "
         "in T2D + CKD (eGFR 30-90, UACR 100-5000). Mechanistic rationale: SGLT2i restores tubuloglomerular feedback and "
         "promotes kaliuresis, offsetting finerenone hyperkalemia while providing additive anti-inflammatory/antifibrotic "
         "protection on podocytes and proximal tubules."),
    ]
    chunks = [header]
    words = len(header.split())
    cohort_id = 1
    while words < target_words:
        t_name, t_body = trials[(cohort_id - 1) % len(trials)]
        egfr = 24 + (cohort_id * 7) % 48
        uacr = 45 + (cohort_id * 137) % 1800
        k_val = 4.1 + ((cohort_id * 3) % 11) * 0.1
        a1c = 6.6 + ((cohort_id * 5) % 34) * 0.1
        bmi = 24.5 + ((cohort_id * 4) % 16) * 0.8
        lvef = 30 + (cohort_id * 9) % 36
        sbp = 114 + (cohort_id * 11) % 38
        block = (
            f"### Evidence Record #{cohort_id:02d} — Reference: {t_name}\n"
            f"Trial digest: {t_body}\n"
            f"Cohort Vignette C-{cohort_id:03d}: Age {52 + (cohort_id * 3) % 29}y, eGFR {egfr} mL/min/1.73m2, "
            f"UACR {uacr} mg/g, serum K+ {k_val:.1f} mmol/L, HbA1c {a1c:.1f}%, BMI {bmi:.1f} kg/m2, "
            f"LVEF {lvef}%, seated BP {sbp}/{68 + (cohort_id * 5) % 22} mmHg. Current regimen: "
            f"{'losartan 100 mg' if cohort_id % 2 == 0 else 'ramipril 10 mg'}, "
            f"{'metformin 1000 mg BID' if egfr >= 35 else 'metformin held (eGFR <30-35)'}, "
            f"{'furosemide 40 mg daily' if lvef < 45 else 'chlorthalidone 12.5 mg daily'}, atorvastatin 40 mg. "
            f"Clinical note: {'prior mild orthostasis after diuretic up-titration' if cohort_id % 3 == 0 else 'no recent AKI or DKA; adherent to lab monitoring'}.\n\n"
        )
        chunks.append(block)
        words += len(block.split())
        cohort_id += 1
    footer = (
        "TASK:\n"
        "1. Synthesize a practical pillar-sequencing algorithm for combining RASi, SGLT2i, GLP-1 RA, and finerenone "
        "across CKD eGFR/UACR strata (including eGFR 20-30 vs 30-45 vs >45).\n"
        "2. Identify which specific safety thresholds (serum K+, acute eGFR dip %, blood pressure, loop diuretic volume "
        "status, euglycemic DKA sick-day rules) determine initiation order and follow-up lab timing.\n"
        "3. Contrast management for Vignette C-003 vs Vignette C-012 from the evidence records above, citing their exact "
        "eGFR, UACR, K+, and LVEF values.\n"
    )
    chunks.append(footer)
    return "".join(chunks)


def rf(p):
    try:
        return open(p).read().strip()
    except OSError:
        return None


def num(p, div=1.0):
    v = rf(p)
    if v and v.lstrip("-").isdigit():
        return int(v) / div
    return None


SEN6_PATH = next((z + "/temp" for z in sorted(glob.glob("/sys/class/thermal/thermal_zone*")) if rf(z + "/type") == "SEN6"), None)
CORETEMP_DIR = next((d for d in sorted(glob.glob("/sys/class/hwmon/hwmon*")) if rf(d + "/name") == "coretemp"), None)
PKG_PATH = (CORETEMP_DIR + "/temp1_input") if CORETEMP_DIR else None


def read_temps():
    s6 = num(SEN6_PATH, 1000.0) if SEN6_PATH else 0.0
    pk = num(PKG_PATH, 1000.0) if PKG_PATH else 0.0
    return s6 or 0.0, pk or 0.0


def check_gpu_unlock():
    t = rf("/sys/module/gpu_unlock/parameters/targets")
    mods = subprocess.run(["lsmod"], capture_output=True, text=True).stdout
    ok = ("gpu_unlock" in mods) and (t == "0000:01:00.0")
    print(f"[CHECK] gpu_unlock active={ok} targets={t!r}", flush=True)
    if not ok:
        print("WARNING: gpu_unlock is NOT active on 0000:01:00.0!", file=sys.stderr, flush=True)
    return ok


def cool_down(max_sen6=56.0, max_cpu=62.0, timeout_s=300):
    t0 = time.time()
    while True:
        s6, pk = read_temps()
        if s6 <= max_sen6 and pk <= max_cpu:
            print(f"[COOL] Ready: SEN6={s6:.1f}C CPU={pk:.1f}C (waited {time.time()-t0:.0f}s)", flush=True)
            return s6, pk
        if time.time() - t0 > timeout_s:
            print(f"[COOL] Timeout ({timeout_s}s): SEN6={s6:.1f}C CPU={pk:.1f}C", flush=True)
            return s6, pk
        time.sleep(5)


class TelemetrySampler:
    def __init__(self):
        self.stop = threading.Event()
        self.samples = []
        self.gpu_latest = {}
        self._nv = None
        self._t_gpu = None
        self._t_smp = None

    def start(self):
        q = "power.draw,clocks.gr,temperature.gpu,utilization.gpu,memory.used,memory.free"
        self._nv = subprocess.Popen(
            ["nvidia-smi", f"--query-gpu={q}", "--format=csv,noheader,nounits", "-lms", "1000"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
        )
        def gpu_loop():
            for line in self._nv.stdout:
                f = [x.strip() for x in line.split(",")]
                if len(f) >= 6:
                    try:
                        self.gpu_latest.update(
                            gw=float(f[0]), gclk=float(f[1]), gc=float(f[2]),
                            gu=float(f[3]), vram_used=float(f[4]), vram_free=float(f[5]),
                        )
                    except ValueError:
                        pass
        def smp_loop():
            while not self.stop.is_set():
                s6, pk = read_temps()
                p_freqs = [num(f"/sys/devices/system/cpu/cpu{c}/cpufreq/scaling_cur_freq", 1000.0) or 0.0 for c in (0, 2, 4, 6, 8, 10)]
                self.samples.append({
                    "t": time.time(), "sen6": s6, "cpu": pk,
                    "pmax": round(max(p_freqs), 1), "pmin": round(min(p_freqs), 1),
                    **self.gpu_latest,
                })
                self.stop.wait(1.0)
        self._t_gpu = threading.Thread(target=gpu_loop, daemon=True)
        self._t_smp = threading.Thread(target=smp_loop, daemon=True)
        self._t_gpu.start()
        time.sleep(0.4)
        self._t_smp.start()

    def finish(self):
        self.stop.set()
        if self._t_smp:
            self._t_smp.join(timeout=2)
        if self._nv:
            try:
                self._nv.kill()
                self._nv.wait(timeout=2)
            except Exception:
                pass
        return self.summarize(0.0, 1e18)

    def summarize(self, t0: float, t1: float):
        s = [x for x in self.samples if t0 <= x["t"] <= t1]
        if not s:
            return {}
        s6s = [x["sen6"] for x in s if x.get("sen6") is not None]
        cpus = [x["cpu"] for x in s if x.get("cpu") is not None]
        gws = [x["gw"] for x in s if x.get("gw") is not None]
        act = [x["gw"] for x in s if (x.get("gu") or 0) >= 10 or (x.get("gw") or 0) >= 15.0]
        vused = [x["vram_used"] for x in s if x.get("vram_used") is not None]
        vfree = [x["vram_free"] for x in s if x.get("vram_free") is not None]
        cpu_brk = sum(1 for x in s if (x.get("pmax") or 9999) <= 600)
        gpu_brk = sum(1 for x in s if ((x.get("gu") or 0) >= 20 and (x.get("gw") or 999) < 21.0) or ((x.get("gclk") or 9999) < 500 and (x.get("gu") or 0) >= 20))
        return {
            "n_s": len(s),
            "sen6_start": round(s6s[0], 1) if s6s else None,
            "sen6_max": round(max(s6s), 1) if s6s else None,
            "sen6_end": round(s6s[-1], 1) if s6s else None,
            "cpu_max": round(max(cpus), 1) if cpus else None,
            "gpu_w_mean": round(sum(gws) / len(gws), 1) if gws else None,
            "gpu_w_active": round(sum(act) / len(act), 1) if act else None,
            "vram_max": round(max(vused), 0) if vused else None,
            "vram_free_min": round(min(vfree), 0) if vfree else None,
            "cpu_brake_s": cpu_brk,
            "gpu_brake_s": gpu_brk,
        }


def wait_health(port: int, proc: subprocess.Popen, timeout_s: int = 240):
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        if proc.poll() is not None:
            return False
        for path in ("/health", "/v1/models"):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=3) as r:
                    if r.status == 200:
                        body = r.read().decode("utf-8", "replace")
                        if path == "/v1/models" or ("ok" in body.lower()):
                            return True
            except Exception:
                pass
        time.sleep(1.0)
    return False


def stream_chat(port: int, messages, *, max_tokens: int, temperature: float, thinking: bool,
                top_k: int = 64, top_p: float = 0.95, seed: int = 4242, logit_bias=None):
    """Stream /v1/chat/completions to measure exact wall TTFT, decode TG tok/s, and engine timings."""
    body = {
        "model": "medgemma-2-26b-a4b",
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "stream": True,
        "stream_options": {"include_usage": True},
        "chat_template_kwargs": {"enable_thinking": thinking, "preserve_thinking": False},
    }
    if temperature > 0:
        body.update({"top_k": top_k, "top_p": top_p, "min_p": 0.0, "seed": seed})
    if logit_bias:
        body["logit_bias"] = logit_bias
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/v1/chat/completions",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    t0 = time.perf_counter()
    wall_t0 = time.time()
    first_tok_t = None
    content_parts = []
    reason_parts = []
    usage = {}
    timings = {}
    finish = None
    with urllib.request.urlopen(req, timeout=900) as resp:
        for raw in resp:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if payload == "[DONE]":
                break
            try:
                ev = json.loads(payload)
            except json.JSONDecodeError:
                continue
            if ev.get("usage"):
                usage = ev["usage"]
            if ev.get("timings"):
                timings = ev["timings"]
            choices = ev.get("choices") or []
            if choices:
                ch = choices[0]
                if ch.get("finish_reason"):
                    finish = ch["finish_reason"]
                delta = ch.get("delta") or {}
                c = delta.get("content") or ""
                r = delta.get("reasoning_content") or delta.get("reasoning") or ""
                if (c or r) and first_tok_t is None:
                    first_tok_t = time.perf_counter()
                if c:
                    content_parts.append(c)
                if r:
                    reason_parts.append(r)
    t1 = time.perf_counter()
    wall_t1 = time.time()
    total_s = t1 - t0
    ttft_s = (first_tok_t - t0) if first_tok_t is not None else total_s
    dec_s = max(1e-6, t1 - first_tok_t) if first_tok_t is not None else max(1e-6, total_s)
    comp_n = int(usage.get("completion_tokens") or timings.get("predicted_n") or 0)
    prompt_n = int(usage.get("prompt_tokens") or timings.get("prompt_n") or 0)
    # Wall decode tok/s: (comp_n - 1) / dec_s when comp_n > 1 (excludes TTFT/prefill)
    wall_tg = ((comp_n - 1) / dec_s) if comp_n > 1 else (comp_n / dec_s)
    eng_tg = float(timings.get("predicted_per_second") or 0.0)
    eng_pp = float(timings.get("prompt_per_second") or 0.0)
    if not eng_pp and timings.get("prompt_ms") and prompt_n:
        eng_pp = prompt_n / (float(timings["prompt_ms"]) / 1000.0)
    if not eng_tg and timings.get("predicted_ms") and comp_n:
        eng_tg = comp_n / (float(timings["predicted_ms"]) / 1000.0)
    wall_pp = (prompt_n / ttft_s) if (prompt_n and ttft_s > 0) else 0.0
    return {
        "t0": wall_t0, "t1": wall_t1, "total_s": round(total_s, 3), "ttft_s": round(ttft_s, 3),
        "prompt_n": prompt_n, "comp_n": comp_n, "finish": finish,
        "wall_tg": round(wall_tg, 2), "wall_pp": round(wall_pp, 1),
        "eng_tg": round(eng_tg, 2), "eng_pp": round(eng_pp, 1),
        "draft_n": int(timings.get("draft_n") or 0),
        "draft_acc": int(timings.get("draft_n_accepted") or 0),
        "timings": timings,
        "content": "".join(content_parts),
        "reasoning": "".join(reason_parts),
    }


def start_server(arm: dict, port: int, out_dir: Path, run_tag: str):
    log_path = out_dir / f"{run_tag}.server.log"
    eng_log = out_dir / f"{run_tag}.engine.log"
    kind = arm["kind"]
    if kind == "llama":
        cmd = [
            str(LLAMA_BIN), "-m", str(arm.get("gguf", MED_GGUF)),
            "--port", str(port), "--parallel", "1", "--no-context-shift",
            "-c", str(arm.get("ctx", 65536)), "-ngl", "99", "--fit", "off",
            "-ncmoe", str(arm.get("ncmoe", 24)), "--jinja",
            "-ctk", arm.get("kv", "q8_0"), "-ctv", arm.get("kv", "q8_0"),
            "-fa", "on", "--logit-bias", "1-10",
        ]
        if arm.get("mtp"):
            cmd += [
                "--model-draft", str(MTP_GGUF), "--spec-type", "draft-mtp",
                "--spec-draft-n-max", str(arm["mtp"]),
                "-ctkd", arm.get("kv", "q8_0"), "-ctvd", arm.get("kv", "q8_0"),
            ]
        cmd += arm.get("extra_args", [])
        lf = open(log_path, "w")
        proc = subprocess.Popen(cmd, stdout=lf, stderr=subprocess.STDOUT, start_new_session=True)
        return proc, lf, log_path, eng_log
    elif kind == "poly":
        cfg_path = out_dir / f"{run_tag}.poly.json"
        eng_args = [
            "--model", str(arm.get("gguf", MED_GGUF)),
            "--max-context", str(arm.get("ctx", 65536)),
            "--kv", arm.get("kv", "int8"),
        ]
        if arm.get("vram_reserve") is not None:
            eng_args += ["--vram-reserve-mib", str(arm["vram_reserve"])]
        if arm.get("threads"):
            eng_args += ["--threads", str(arm["threads"])]
        if arm.get("mtp"):
            eng_args += ["--draft-model", str(MTP_GGUF)]
            if isinstance(arm["mtp"], int) and arm["mtp"] > 0:
                eng_args += ["--mtp-window", str(arm["mtp"])]
        if arm.get("leviathan", True) and arm.get("mtp"):
            eng_args += ["--leviathan"]
            if arm.get("no_stochastic_mtp"):
                eng_args += ["--no-stochastic-mtp"]
            if arm.get("draw_temp") is not None:
                eng_args += ["--draw-temp", str(arm["draw_temp"])]
        eng_args += arm.get("extra_args", [])
        cfg = {
            "exe": str(POLY_BIN),
            "args": eng_args,
            "args_written": eng_args,
            "cwd": str(POLY_SRV),
            "tokenizer": str(TOK_DIR),
            "model_name": "medgemma-2-26b-a4b",
            "arch": "gemma4",
            "log": str(eng_log),
            "lib_dirs": [str(POLY_BIN.parent), "/opt/cuda/lib64"],
            "port": port,
            "gpu": 0,
            "gpus_asked": True,
            "env": {"CUDA_MODULE_LOADING": "LAZY", **arm.get("env", {})},
        }
        if arm.get("default_logit_bias"):
            cfg["sampling"] = {"logit_bias": arm["default_logit_bias"]}
        cfg_path.write_text(json.dumps(cfg, indent=1))
        cmd = [
            str(POLY_PY), str(POLY_SRV / "serve/server.py"),
            "--engine", "strata", "--config", str(cfg_path),
            "--host", "127.0.0.1", "--port", str(port), "--no-api-key",
        ]
        lf = open(log_path, "w")
        proc = subprocess.Popen(cmd, cwd=str(POLY_SRV), stdout=lf, stderr=subprocess.STDOUT, start_new_session=True)
        return proc, lf, log_path, eng_log
    else:
        raise ValueError(f"Unknown arm kind: {kind}")


def stop_server(proc: subprocess.Popen, lf):
    try:
        os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
    except Exception:
        try:
            proc.terminate()
        except Exception:
            pass
    try:
        proc.wait(timeout=15)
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


def parse_poly_engine_stats(eng_log: Path):
    if not eng_log.exists():
        return {}
    txt = eng_log.read_text(errors="replace")
    out = {}
    m = re.search(r"expert cache:\s*(\d+)\s*/\s*(\d+)", txt)
    if m:
        out["gpu_slots"] = int(m.group(1))
        out["total_experts"] = int(m.group(2))
    hits = re.findall(r"hit[s]?[=:]\s*([0-9.]+)%", txt)
    if hits:
        out["last_hit_pct"] = float(hits[-1])
    return out


DEFAULT_ARMS = {
    "llama_mtp2": {
        "kind": "llama", "ctx": 65536, "kv": "q8_0", "ncmoe": 24, "mtp": 2,
    },
    "llama_nodraft": {
        "kind": "llama", "ctx": 65536, "kv": "q8_0", "ncmoe": 22, "mtp": 0,
    },
    "poly_nodraft": {
        "kind": "poly", "ctx": 65536, "kv": "int8", "vram_reserve": 256, "mtp": 0,
        "default_logit_bias": {"1": -10},
    },
    "poly_mtp2": {
        "kind": "poly", "ctx": 65536, "kv": "int8", "vram_reserve": 256, "mtp": 2, "leviathan": True,
        "default_logit_bias": {"1": -10},
    },
    "poly_mtp3": {
        "kind": "poly", "ctx": 65536, "kv": "int8", "vram_reserve": 256, "mtp": 3, "leviathan": True,
        "default_logit_bias": {"1": -10},
    },
    "poly_mtp4": {
        "kind": "poly", "ctx": 65536, "kv": "int8", "vram_reserve": 256, "mtp": 4, "leviathan": True,
        "default_logit_bias": {"1": -10},
    },
    "poly_mtp4_t6": {
        "kind": "poly", "ctx": 65536, "kv": "int8", "vram_reserve": 256, "threads": 6, "mtp": 4, "leviathan": True,
        "default_logit_bias": {"1": -10},
    },
    "poly_mtp4_t8": {
        "kind": "poly", "ctx": 65536, "kv": "int8", "vram_reserve": 256, "threads": 8, "mtp": 4, "leviathan": True,
        "default_logit_bias": {"1": -10},
    },
    "poly_mtp4_t10": {
        "kind": "poly", "ctx": 65536, "kv": "int8", "vram_reserve": 256, "threads": 10, "mtp": 4, "leviathan": True,
        "default_logit_bias": {"1": -10},
    },
    "poly_mtp3_t8": {
        "kind": "poly", "ctx": 65536, "kv": "int8", "vram_reserve": 256, "threads": 8, "mtp": 3, "leviathan": True,
        "default_logit_bias": {"1": -10},
    },
    "poly_mtp4_t8_nostoch": {
        "kind": "poly", "ctx": 65536, "kv": "int8", "vram_reserve": 256, "threads": 8, "mtp": 4, "leviathan": True,
        "no_stochastic_mtp": True, "default_logit_bias": {"1": -10},
    },
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", default=time.strftime("%Y%m%d-%H%M"))
    ap.add_argument("--arms", default="llama_mtp2,poly_q8_mtp2,poly_q8_mtp4")
    ap.add_argument("--passes", type=int, default=2, help="Number of ABBA passes (2 = ABBA reversed)")
    ap.add_argument("--mode", choices=["greedy", "studio", "both"], default="both")
    ap.add_argument("--max-tokens", type=int, default=512)
    ap.add_argument("--include-research", action="store_true", help="Include ~6k-token medical research synthesis prompt")
    ap.add_argument("--research-words", type=int, default=4200)
    ap.add_argument("--warmup", type=int, default=1, help="Warmup prompts before measuring each arm")
    ap.add_argument("--max-sen6", type=float, default=56.0)
    ap.add_argument("--max-cpu", type=float, default=62.0)
    ap.add_argument("--port", type=int, default=8097)
    ap.add_argument("--arms-json", default="", help="Optional JSON file overriding/adding arm definitions")
    args = ap.parse_args()

    check_gpu_unlock()
    arm_defs = dict(DEFAULT_ARMS)
    if args.arms_json:
        arm_defs.update(json.loads(Path(args.arms_json).read_text()))

    arm_names = [a.strip() for a in args.arms.split(",") if a.strip()]
    for a in arm_names:
        if a not in arm_defs:
            sys.exit(f"Unknown arm {a!r}. Available: {sorted(arm_defs)}")

    out_dir = ROOT / "runs" / f"medgemma2-polystrata-{args.tag}"
    out_dir.mkdir(parents=True, exist_ok=True)

    prompts = list(MEDICAL_PROMPTS_SHORT)
    if args.include_research:
        prompts.append(("research_6k", build_medical_research_prompt(args.research_words)))

    modes = []
    if args.mode in ("greedy", "both"):
        modes.append(("greedy", 0.0, False))
    if args.mode in ("studio", "both"):
        modes.append(("studio", 1.0, True))

    # Build ABBA pass schedule
    schedule = []
    for p in range(args.passes):
        order = arm_names if (p % 2 == 0) else list(reversed(arm_names))
        for a in order:
            schedule.append((p, a))

    all_rows = []
    for pass_idx, arm_name in schedule:
        arm = arm_defs[arm_name]
        run_tag = f"p{pass_idx}_{arm_name}"
        print(f"\n================ [{time.strftime('%H:%M:%S')}] {run_tag} ================", flush=True)
        cool_down(args.max_sen6, args.max_cpu)
        proc, lf, log_path, eng_log = start_server(arm, args.port, out_dir, run_tag)
        if not wait_health(args.port, proc, timeout_s=240):
            print(f"ERROR: {run_tag} failed to start! Tail of {log_path}:", flush=True)
            print("\n".join(log_path.read_text(errors="replace").splitlines()[-20:]), flush=True)
            if eng_log.exists():
                print(f"Tail of {eng_log}:", flush=True)
                print("\n".join(eng_log.read_text(errors="replace").splitlines()[-20:]), flush=True)
            stop_server(proc, lf)
            continue

        tel = TelemetrySampler()
        tel.start()
        try:
            # Identical warm-up to pre-warm expert cache & settle Dynamic Boost
            for w in range(args.warmup):
                w_res = stream_chat(
                    args.port,
                    [{"role": "user", "content": "Briefly summarize the diagnostic criteria and first-line management of community-acquired pneumonia in adults."}],
                    max_tokens=256, temperature=0.0, thinking=False,
                    logit_bias={"1": -10} if arm["kind"] == "poly" and not arm.get("default_logit_bias") else None,
                )
                print(f"  [warmup {w+1}] {w_res['comp_n']} tok, wall_tg={w_res['wall_tg']} t/s, eng_tg={w_res['eng_tg']} t/s", flush=True)

            for m_name, temp, think in modes:
                for pi, (pname, ptext) in enumerate(prompts):
                    mtok = args.max_tokens if pname != "research_6k" else max(args.max_tokens, 768)
                    lb = {"1": -10} if (arm["kind"] == "poly" and not arm.get("default_logit_bias")) else None
                    res = stream_chat(
                        args.port,
                        [{"role": "user", "content": ptext}],
                        max_tokens=mtok, temperature=temp, thinking=think,
                        seed=4242 + pi, logit_bias=lb,
                    )
                    ptel = tel.summarize(res["t0"], res["t1"])
                    row = {
                        "pass": pass_idx, "arm": arm_name, "kind": arm["kind"],
                        "mode": m_name, "prompt": pname,
                        "prompt_n": res["prompt_n"], "comp_n": res["comp_n"], "finish": res["finish"],
                        "ttft_s": res["ttft_s"], "total_s": res["total_s"],
                        "wall_pp": res["wall_pp"], "wall_tg": res["wall_tg"],
                        "eng_pp": res["eng_pp"], "eng_tg": res["eng_tg"],
                        "draft_n": res["draft_n"], "draft_acc": res["draft_acc"],
                        "tel": ptel,
                    }
                    all_rows.append(row)
                    # Save transcript on pass 0
                    if pass_idx == 0:
                        (out_dir / f"{run_tag}_{m_name}_{pname}.txt").write_text(
                            f"REASONING:\n{res['reasoning']}\n\nCONTENT:\n{res['content']}\n"
                        )
                    acc_s = f" acc={res['draft_acc']}/{res['draft_n']}({res['draft_acc']/res['draft_n']:.2f})" if res["draft_n"] else ""
                    print(
                        f"  [{m_name:6s} {pname:13s}] p={res['prompt_n']:4d} c={res['comp_n']:4d} "
                        f"PP(eng={res['eng_pp']:6.0f} wall={res['wall_pp']:6.0f}) "
                        f"TG(eng={res['eng_tg']:5.1f} wall={res['wall_tg']:5.1f}){acc_s} "
                        f"SEN6={ptel.get('sen6_start')}->{ptel.get('sen6_max')}C "
                        f"W={ptel.get('gpu_w_active')}W brk=c{ptel.get('cpu_brake_s')}/g{ptel.get('gpu_brake_s')}s",
                        flush=True,
                    )
        finally:
            arm_tel = tel.finish()
            stop_server(proc, lf)
            estats = parse_poly_engine_stats(eng_log) if arm["kind"] == "poly" else {}
            print(f"  [ARM DONE {run_tag}] VRAM_max={arm_tel.get('vram_max')}MiB free_min={arm_tel.get('vram_free_min')}MiB "
                  f"SEN6={arm_tel.get('sen6_start')}->{arm_tel.get('sen6_max')}->{arm_tel.get('sen6_end')}C "
                  f"W_act={arm_tel.get('gpu_w_active')}W brk=c{arm_tel.get('cpu_brake_s')}/g{arm_tel.get('gpu_brake_s')}s {estats}", flush=True)

    (out_dir / "results.json").write_text(json.dumps(all_rows, indent=2))
    print("\n================ SUMMARY ================", flush=True)
    for m_name, _, _ in modes:
        print(f"\n--- Mode: {m_name} ---")
        print(f"{'arm':24s} {'short_tg_wall':>13s} {'short_tg_eng':>12s} {'short_pp_eng':>12s} {'res6k_pp':>9s} {'res6k_tg':>9s} {'acc':>6s} {'W_act':>6s} {'SEN6max':>7s} {'brk_s':>6s}")
        for a in arm_names:
            rs = [r for r in all_rows if r["arm"] == a and r["mode"] == m_name]
            if not rs:
                continue
            sh = [r for r in rs if r["prompt"] != "research_6k"]
            lg = [r for r in rs if r["prompt"] == "research_6k"]
            wtg = st.mean(r["wall_tg"] for r in sh) if sh else 0
            etg = st.mean(r["eng_tg"] for r in sh if r["eng_tg"] > 0) if any(r["eng_tg"] > 0 for r in sh) else 0
            epp = st.mean(r["eng_pp"] for r in sh if r["eng_pp"] > 0) if any(r["eng_pp"] > 0 for r in sh) else 0
            lpp = st.mean((r["eng_pp"] or r["wall_pp"]) for r in lg) if lg else 0
            ltg = st.mean(r["wall_tg"] for r in lg) if lg else 0
            dn = sum(r["draft_n"] for r in rs)
            da = sum(r["draft_acc"] for r in rs)
            acc = (da / dn) if dn else 0.0
            wact = st.mean(r["tel"]["gpu_w_active"] for r in rs if r["tel"].get("gpu_w_active")) if any(r["tel"].get("gpu_w_active") for r in rs) else 0
            s6m = max((r["tel"].get("sen6_max") or 0) for r in rs)
            brk = sum((r["tel"].get("cpu_brake_s") or 0) + (r["tel"].get("gpu_brake_s") or 0) for r in rs)
            print(f"{a:24s} {wtg:13.2f} {etg:12.2f} {epp:12.1f} {lpp:9.1f} {ltg:9.2f} {acc:6.2f} {wact:6.1f} {s6m:7.1f} {brk:6d}")
    print(f"\nSaved full results and transcripts to: {out_dir}")


if __name__ == "__main__":
    main()
