#!/usr/bin/env python3
"""Standardized cooled 2-pass reversed ABBA benchmark for NemoChonk-Nano-95B ncx on a Strata release.

Runs both `ncx bench` (1K/4K PP + 128t plain decode) and `ncx spec2` (DMTP5 + lookup across code/prose/edit)
at 128K --kv q8_0, cooled to SEN6 <= 56 C and CPU <= 62 C before every run with 1 Hz telemetry.

Example:
  python3 bench/strata-release-ncx-abba.py --tag v0.2.41 \
    --bin-official ~/DEV/AI/engines/strata-nemochonk-official-0.1.93/strata-nemochonk \
    --bin-patched  ~/DEV/AI/engines/Strata-v0241-ncx-pr10604/build-ncx/ncx
"""
import argparse, glob, json, os, re, statistics as st, subprocess, sys, time
from pathlib import Path

ROOT = Path("/home/sum/DEV/AI/local-llm-bench")
MODEL = "/home/sum/DEV/AI/models/nemochonk-strata/NemoChonk-Nano-95B-A7B-Compact.strata"
DMTP5 = "/home/sum/DEV/AI/models/nemochonk-strata/NemoChonk-Nano-95B-A7B-DMTP5.strata"
PROMPTS = str(ROOT / "bench/prompts/ncx_prompts.json")
MONITOR = str(ROOT / "bench/nc-run-monitored.py")


def rf(p):
    try:
        return open(p).read().strip()
    except OSError:
        return None


sen6_path = next((z + "/temp" for z in sorted(glob.glob("/sys/class/thermal/thermal_zone*")) if rf(z + "/type") == "SEN6"), None)
coretemp_dir = next((d for d in sorted(glob.glob("/sys/class/hwmon/hwmon*")) if rf(d + "/name") == "coretemp"), None)
pkg_path = (coretemp_dir + "/temp1_input") if coretemp_dir else None


def read_temps():
    s6 = int(rf(sen6_path)) / 1000.0 if sen6_path and rf(sen6_path) else 0.0
    pk = int(rf(pkg_path)) / 1000.0 if pkg_path and rf(pkg_path) else 0.0
    return s6, pk


def cool_down(max_sen6=56.0, max_cpu=62.0, timeout_s=300):
    t0 = time.time()
    while True:
        s6, pk = read_temps()
        if s6 <= max_sen6 and pk <= max_cpu:
            print(f"[COOL] Ready: SEN6={s6:.1f}C CPU={pk:.1f}C (waited {time.time()-t0:.0f}s)", flush=True)
            return s6, pk
        if time.time() - t0 > timeout_s:
            print(f"[COOL] Timeout: SEN6={s6:.1f}C CPU={pk:.1f}C", flush=True)
            return s6, pk
        time.sleep(5)


def run_one(out_dir, model, mode, arm_name, ncx_bin, ld_path, extra_env, extra_args, pass_idx):
    tag = f"{mode}_{arm_name}_p{pass_idx}"
    out_dir.mkdir(parents=True, exist_ok=True)
    trace = out_dir / f"{tag}.trace.jsonl"
    log = out_dir / f"{tag}.log"
    json_out = out_dir / f"{tag}.json"

    cool_down()
    env = os.environ.copy()
    for k in ("NCX_CPU_ISA", "NCX_CPU_INT8", "NCX_KV_TYPE"):
        env.pop(k, None)
    if ld_path:
        env["LD_LIBRARY_PATH"] = ld_path + (":" + env["LD_LIBRARY_PATH"] if env.get("LD_LIBRARY_PATH") else "")
    env.update(extra_env)

    if mode == "bench":
        ncx_cmd = [ncx_bin, "bench", "--model", model, "--prompts", PROMPTS, "--ids", "1024,4096",
                   "--gen", "128", "--ctx", "131072", "--kv", "q8_0", "--out", str(json_out)] + extra_args
    elif mode == "spec2":
        ncx_cmd = [ncx_bin, "spec2", "--model", model, "--dmtp5", DMTP5, "--prompts", PROMPTS,
                   "--first-prompt", "0", "--max-prompts", "3", "--gen", "128", "--ctx", "131072", "--kv", "q8_0"] + extra_args
    else:
        raise ValueError(mode)

    cmd = ["python3", MONITOR, str(trace), "--"] + ncx_cmd
    print(f"\n=== [{time.strftime('%H:%M:%S')}] RUN {tag} env={extra_env} ===", flush=True)
    with open(log, "w") as lf:
        p = subprocess.run(cmd, env=env, stdout=lf, stderr=subprocess.STDOUT)

    txt = log.read_text(errors="replace")
    tel = json.loads((Path(str(trace) + ".summary.json")).read_text()) if Path(str(trace) + ".summary.json").exists() else {}
    isa_line = next((l.strip() for l in txt.splitlines() if "CPU experts:" in l), "")
    kv_line = next((l.strip() for l in txt.splitlines() if "elastic KV" in l or "KV cache type" in l), "")
    res = {"tag": tag, "arm": arm_name, "pass": pass_idx, "rc": p.returncode, "isa": isa_line, "kv": kv_line, "tel": tel}

    if mode == "bench" and json_out.exists():
        res["bench"] = json.loads(json_out.read_text())
        b = res["bench"]
        print(f"  [{tag}] PP1k={b['prefill_tok_s'].get('1024')} PP4k={b['prefill_tok_s'].get('4096')} "
              f"TG={b['decode_tok_s']} hit={b['expert_hit_rate']:.3f} VRAM={b['vram_used_gib']}GiB | "
              f"SEN6={tel.get('sen6_start')}->{tel.get('sen6_max')}C GPU_W={tel.get('gpu_w_active')}W "
              f"brk=c{tel.get('cpu_brake_s')}/g{tel.get('gpu_brake_s')}s", flush=True)
    elif mode == "spec2":
        lines = [l.strip() for l in txt.splitlines() if l.strip().startswith("SPEC2")]
        res["spec2_lines"] = lines
        for l in lines:
            print(f"  [{tag}] {l}", flush=True)
        print(f"  [{tag}] SEN6={tel.get('sen6_start')}->{tel.get('sen6_max')}C GPU_W={tel.get('gpu_w_active')}W "
              f"brk=c{tel.get('cpu_brake_s')}/g{tel.get('gpu_brake_s')}s", flush=True)
    else:
        print(f"  [{tag}] FAILED rc={p.returncode}\n" + "\n".join(txt.splitlines()[-15:]), flush=True)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True, help="Release tag label for runs/ncx-<tag>-abba/")
    ap.add_argument("--model", default=MODEL)
    ap.add_argument("--bin-official", default="", help="Official prebuilt strata-nemochonk binary")
    ap.add_argument("--bin-patched", required=True, help="Source-built ncx binary (same binary runs fp32/avx2q/vnni)")
    ap.add_argument("--mode", choices=["bench", "spec2", "both"], default="both")
    ap.add_argument("--passes", type=int, default=2)
    args = ap.parse_args()

    out_dir = ROOT / "runs" / f"ncx-{args.tag}-abba"
    bp = os.path.expanduser(args.bin_patched)
    arms = []
    if args.bin_official:
        bo = os.path.expanduser(args.bin_official)
        arms.append(("official-fp32", bo, os.path.dirname(bo), {"NCX_CPU_INT8": "0"}, []))
    arms += [
        (f"{args.tag}-fp32",   bp, "", {"NCX_CPU_INT8": "0"},                        []),
        (f"{args.tag}-avx2q",  bp, "", {"NCX_CPU_INT8": "1", "NCX_CPU_ISA": "avx2"}, []),
        (f"{args.tag}-vnni",   bp, "", {"NCX_CPU_INT8": "1"},                        []),
    ]

    modes = ["bench", "spec2"] if args.mode == "both" else [args.mode]
    for mode in modes:
        results = []
        for p in range(1, args.passes + 1):
            order = arms if p % 2 == 1 else list(reversed(arms))
            for arm in order:
                results.append(run_one(out_dir, args.model, mode, *arm, p))
                (out_dir / f"summary_{mode}.json").write_text(json.dumps(results, indent=2))
        print(f"\n=== NCX {args.tag} {mode.upper()} SUMMARY ===", flush=True)
        for name, *_ in arms:
            rs = [r for r in results if r["arm"] == name]
            if mode == "bench":
                pp1 = st.mean([r["bench"]["prefill_tok_s"]["1024"] for r in rs if "bench" in r])
                pp4 = st.mean([r["bench"]["prefill_tok_s"]["4096"] for r in rs if "bench" in r])
                tg = st.mean([r["bench"]["decode_tok_s"] for r in rs if "bench" in r])
                print(f"  {name:20} PP1k={pp1:5.1f} PP4k={pp4:5.1f} TG={tg:5.2f} t/s", flush=True)
            else:
                pl, sp = [], []
                for r in rs:
                    for l in r.get("spec2_lines", []):
                        m = re.search(r"SPEC2 TOTAL plain ([\d.]+) tok/s, spec ([\d.]+) tok/s", l)
                        if m:
                            pl.append(float(m[1])); sp.append(float(m[2]))
                print(f"  {name:20} plain={st.mean(pl):5.2f} spec={st.mean(sp):5.2f} t/s", flush=True)


if __name__ == "__main__":
    main()
