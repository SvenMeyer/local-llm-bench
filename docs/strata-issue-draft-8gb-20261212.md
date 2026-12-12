## Summary

On an **8 GB NVIDIA RTX 4070 Laptop (`sm_89` Ada, 35 W steady TDP)** running Qwen4-35B-A3B, Strata's stock 8 GB configuration (`strata launch --tune quick`) disables speculative drafting (`[ok] MTP: off`) and uses `--kv-resident 4096`. Enabling **DFlash2**, raising **`--kv-resident` to `8192`/`16384`** with **`--prefill 4096`**, and pairing with **ISTA-DASLab `GSQ-RCO IQ3_XXS`** increases steady decode speed by **+43% on the same `UD-Q4_K_XL` file (47.9 → 68.4 t/s)** and **+57% with `GSQ-RCO IQ3_XXS` (47.9 → 75.3 t/s)** — while fitting **128k `int8` context** with zero KV overflows and **+45% to +72% higher real-world PatchEval decode speed**.

## Environment
- **GPU:** NVIDIA GeForce RTX 4070 Laptop GPU (8 GB VRAM, `sm_89` Ada, 35 W steady TDP, driver 620.70.06, CUDA 13.4/13.5)
- **CPU / RAM:** Intel Core i7-13700H (6P+8E, AVX-VNNI), 125 GB DDR5 RAM, Linux 6.18
- **Strata:** Release `v0.2.29` (`strata-q4-lite 0.1.77`, Terminal `0.1.77`) + native `sm_89` build of `main` (`7db50583b`)
- **Models tested:** `unsloth/Qwen4-35B-A3B-GGUF` (`UD-Q4_K_XL`, 24 GB) and `ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF` (`IQ3_XXS`, 15.5 GB, 3.25 bpw), both with `int8` KV

## Benchmark Results (PatchEval pilot-20 via `pi 1.8.0`, `thinking=high`, 30 min/task)

| Setup | Score | Wall Time | BenchKit Stream t/s | Engine Decode t/s | Short-Prompt Trace (35 W steady, 3 passes) | VRAM Expert Slots |
|---|---:|---:|---:|---:|---:|---:|
| Strata stock (`strata launch --tune quick`, `UD-Q4_K_XL`, no drafter, `--kv-resident 4096`) | 16/20 | 3h 41m | 40.5 | — | 47.9 | 1,742 |
| Tuned `UD-Q4_K_XL` (`0.1.77`, DFlash2 `--spec 6 --draft-conf 0.35`, learned profile, full 64k KV) | **17/20** | **2h 43m** | 52.6 | 56.3 | 63.1 med / 65.4 mean | 1,319 |
| Tuned `UD-Q4_K_XL` (`main` native, DFlash2, **`--kv-resident 8192 --prefill 4096`**) | — | — | — | — | **68.4 med / 68.3 mean (+43% vs stock)** | 1,612 |
| **Tuned `GSQ-RCO IQ3_XXS`** (`main` native, DFlash2, **`--kv-resident 8192 --prefill 4096`**) | **16/20** | 3h 14m | **58.9 (+45%)** | **69.8 (+24% vs Dec 9)** | **74.7–77.6** | **3,348** (92.53% hit rate) |
| **Tuned `GSQ-RCO IQ3_XXS` (128k `int8` KV, `--kv-resident 16384 --prefill 4096`)** | — | — | — | — | **74.2 med / 75.3 mean (+57% vs stock)** | **3,183** |

*(Raw logs, scripts, and per-task data are public in [SvenMeyer/local-llm-bench](https://github.com/SvenMeyer/local-llm-bench).)*

## Key Findings & Asks for 8 GB NVIDIA Cards

1. **Enable DFlash2 (`RadixArk/Qwen4-35B-A3B-Dflash2`) by default on 8 GB cards instead of turning drafting off.**
   - `strata launch` currently disables drafting on 8 GB (`[ok] MTP: off`, `+0 MiB for the draft head`), leaving **+30% to +45% real-world decode speed** unused.
   - DFlash2 takes only 399 MiB VRAM (`--spec 6 --draft-conf 0.35 --draft-tap block-input --spec-min-p 0.5`), fits comfortably alongside `--kv-resident` + 64k–128k `int8` KV, and achieves 56–64% acceptance over 750–950 real coding turns.

2. **`--kv-resident` sizing: `4096` overflows at long context; `8192` / `16384` + `--prefill 4096` is the sweet spot.**
   - Strata's `--kv-resident` KV streaming is a major win on 8 GB cards when paired with DFlash2 and `--prefill 4096` (which cuts prompt-path expert cache borrowing from 1,433 → 788 slots on `UD-Q4_K_XL`).
   - However, on a 63k multi-turn stress test (`kvgrow_stress.py`), `--kv-resident 4096` hit `KV streaming: OVERFLOW (too few resident cells)` on every step 10k–63k, dropping step 4 decode to **24.8 tok/s** and spiking step 5 (63k) to **39 s (284 tok/s prefill)**.
   - Raising to **`--kv-resident 8192`** on `UD-Q4_K_XL` cost only 20 expert slots (1,612 vs 1,632), eliminated all 63k stress overflows, and lifted 42k–63k decode from 59 → **65.1 tok/s**.
   - On `GSQ-RCO IQ3_XXS`, **`--kv-resident 16384`** eliminated all overflows even on 63k multi-turn sessions (96.5% KV VRAM hit rate, **70.1 tok/s at 63k**) and scales to **128k `int8` KV** with 3,183 expert slots.

3. **Live `sm_89` feedback on `main` (`394d47330` / `STRATA_Q4_ARCH=1`):**
   - `HANDOFF.md` noted `sm_89` Ada had not been live-tested yet. On RTX 4070 Laptop 8 GB (`7db50583b`, native `sm_89` + `AVX-VNNI` build, `GSQ-RCO IQ3_XXS`, 2 alternating passes):
     - `STRATA_Q4_ARCH` off (17 Ada switches): **76.2 med / 75.6 mean t/s**
     - `STRATA_Q4_ARCH=1 STRATA_Q4_ARCH_EXACT=1` (19 switches, adding `QFUSE=1` and `SMALL_UNR=3`): **69.5 med / 71.7 mean t/s** (-5–9% regression)
     - `STRATA_Q4_ARCH=1` (fast mode): **75.0 med / 74.7 mean t/s**
   - Suggest keeping `QFUSE=1` / `SMALL_UNR=3` off on 8 GB `sm_89` cards until re-profiled.

4. **Two minor CLI / UX discrepancies:**
   - `strata launch --plan` prints `drafting: MTP sidecar (on)` even when the engine launches with `[ok] MTP: off` — `--plan` should reflect what actually runs.
   - `strata models inspect qwen4-35b-a3b/UD-Q4_K_XL` fails with `"model ID must be a setup config name without a path"`.
   - *(Minor note carried from #5000: `STRATA_ROUTE_PRIOR` is still not logged at startup when off.)*

## Tuned Flags Used
```bash
--kv int8 --kv-resident 16384 --prefill 4096 --max-context 131072 \
--expert-cache auto --vram-reserve-mib 160 --pool-affinity p-cores --pool-workers 5 \
--spec 6 --spec-min-p 0.5 --draft dflash2 --draft-conf 0.35 --draft-tap block-input --draft-fallback none
```
*(Use `--kv-resident 8192 --max-context 65536` for `UD-Q4_K_XL`.)*

## Related Issues
- #8748 (`--model-path`), #8749 (Dec-7 MTP / native drafter), #8750 (`--kv-grow` OOM past ~32k + `--prefill 4096` workaround).
