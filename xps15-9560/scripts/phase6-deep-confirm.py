#!/usr/bin/env python3
import importlib.util, json, os, sys
from pathlib import Path

mod_spec = importlib.util.spec_from_file_location("hd", Path(__file__).with_name("hermes-deep-bench.py"))
hd = importlib.util.module_from_spec(mod_spec)
mod_spec.loader.exec_module(hd)

outdir = Path(sys.argv[1])
outdir.mkdir(parents=True, exist_ok=True)
jsonl = outdir / "results.jsonl"
done = set()
if jsonl.exists():
    for line in jsonl.read_text().splitlines():
        if line.strip():
            try: done.add(json.loads(line)["spec"]["name"])
            except Exception: pass

prompt_10k = hd.build_10k_prompt()
arms = [
    hd.make_arm("p6_kv8k_pf1024_p2", prefill="1024", extra_args=["--kv-resident", "8192"], extra_env={"STRATA_KV_AUTO_RESIDENT": "0"}),
    hd.make_arm("p6_kv4k_pf1024", prefill="1024", extra_args=["--kv-resident", "4096"], extra_env={"STRATA_KV_AUTO_RESIDENT": "0", "STRATA_KV_RESIDENT_MIN": "4096"}),
    hd.make_arm("p6_kv8k_pf2048", prefill="2048", extra_args=["--kv-resident", "8192"], extra_env={"STRATA_KV_AUTO_RESIDENT": "0"}),
    hd.make_arm("p6_kv8k_pf1024_pf035", prefill="1024", pf="0.35", extra_args=["--kv-resident", "8192"], extra_env={"STRATA_KV_AUTO_RESIDENT": "0"}),
    hd.make_arm("p6_kv8k_pf1024_dma", prefill="1024", extra_args=["--kv-resident", "8192"], extra_env={"STRATA_KV_AUTO_RESIDENT": "0", "STRATA_ADAPT_FETCH_DMA": "1"}),
    hd.make_arm("p6_kv8k_pf1024_c45", prefill="1024", conf="0.45", extra_args=["--kv-resident", "8192"], extra_env={"STRATA_KV_AUTO_RESIDENT": "0"}),
    hd.make_arm("p6_kv8k_pf1024_c60", prefill="1024", conf="0.60", extra_args=["--kv-resident", "8192"], extra_env={"STRATA_KV_AUTO_RESIDENT": "0"}),
    hd.make_arm("p6_xxs_kv8k_pf1024", pack="xxs", prefill="1024", extra_args=["--kv-resident", "8192"], extra_env={"STRATA_KV_AUTO_RESIDENT": "0"}),
]
with jsonl.open("a") as fh:
    for s in arms:
        if s["name"] in done:
            continue
        rec = hd.run_arm_deep(outdir, s, 8099, prompt_10k)
        fh.write(json.dumps(rec) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
        if rec["ec_errors"] > 0:
            print(f"ABORTING: EC errors {rec['ec_errors']}", flush=True)
            sys.exit(2)
