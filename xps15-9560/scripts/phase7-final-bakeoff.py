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

KV8 = ["--kv-resident", "8192"]
E_KV8 = {"STRATA_KV_AUTO_RESIDENT": "0"}
E_DMA = {"STRATA_KV_AUTO_RESIDENT": "0", "STRATA_ADAPT_FETCH_DMA": "1"}

prompt_10k = hd.build_10k_prompt()
arms = [
    hd.make_arm("p7_pf035_dma_c55", prefill="1024", pf="0.35", conf="0.55", extra_args=KV8, extra_env=E_DMA),
    hd.make_arm("p7_pf035_dma_c60", prefill="1024", pf="0.35", conf="0.60", extra_args=KV8, extra_env=E_DMA),
    hd.make_arm("p7_pf040_dma_c60", prefill="1024", pf="0.40", conf="0.60", extra_args=KV8, extra_env=E_DMA),
    hd.make_arm("p7_pf035_nodma_c60", prefill="1024", pf="0.35", conf="0.60", extra_args=KV8, extra_env=E_KV8),
    hd.make_arm("p7_pf035_dma_c55_p2", prefill="1024", pf="0.35", conf="0.55", extra_args=KV8, extra_env=E_DMA),
    hd.make_arm("p7_xxs_pf035_dma_c60", pack="xxs", prefill="1024", pf="0.35", conf="0.60", extra_args=KV8, extra_env=E_DMA),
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
