# 2026-12-23 Optimization Tracks Report (Tracks 2, 3A, 3B, 4, 5A, 5B)

- **Host:** Dell XPS 15 9530 · Intel Core i7-13700H (6P/12t + 8E = 14c/20t, `avx2 fma f16c bmi2 avx_vnni`, no AVX-512) · 125 GiB DDR5 · RTX 4070 Laptop 8 GB (`sm_89`, 35 W steady TDP, PCIe Gen4 x8 `12.6–12.7 GB/s`)
- **Kernel GPU unlock:** Verified active (`gpu_unlock` loaded, `/sys/module/gpu_unlock/parameters/targets` = `0000:01:00.0`)
- **Baselines & controls:** 8-bit (`int8`/`q8_0`) KV cache, flash attention ON, cooled starts (`SEN6 <= 55–56 °C`, `CPU <= 60–62 °C`), reversed 2-pass ABBA, per-run telemetry logged. Track 1 (thermal-aware pacing) was intentionally skipped per request.

---

## Executive Summary

| Track | Target | Verdict | Headline Result |
|---|---|---|---|
| **2** | `ncx` GGUF IQ/K CPU expert kernels (AVX-VNNI + 2-row M=1 + Q8_K hoisting) | **CONFIRMED WIN** (pushed to fork) | `+15%` to `+45.6%` across `IQ1_M..IQ4_XS` & `Q8_0` (`IQ3_XXS` 10t M=1 `+28.9%`: `24.0→31.0 GiB/s`, `n1` decode `+26.3%`); `0` bit-diffs `avxvnni` vs `avx2`; GSQ-RCO GGUF still unreleased (`gsqrco_released: false`) |
| **3A** | Qwen4 `q4_lite` hybrid P+E CPU pool stall (`#7154`) + `--prefill auto` | **PROMOTED + UPSTREAM PR [#11117](https://github.com/Niko1221/Strata/pull/11117)** | `STRATA_L3_PF=0` lifts default `9w 5P+4E` pool **2.65×** (`9.5→25.2 GB/s`), `+8.6%` mean / **`+12.2%`** steady 34 W decode (`79.97 vs 71.28 t/s`); `--prefill auto` adds **`+10.2%`** 5.3K PP (`1,729 vs 1,570 tok/s`) with all `3,502` VRAM slots intact |
| **3B** | `ncx 0.1.91 + #10604` serve-mode tuning sweep (`Compact.strata`) | **KEEP DEFAULTS** (`NCX_GPU_SAMPLE=1` confirmed) | Combined knob overrides (`t12+r256+admit3+hot32`) regressed `spec2` **`-7.6%`** (`39.40→36.40 t/s`) due to DMTP-5 hot-expert eviction; default `NCX_GPU_SAMPLE=1` beat `=0` by `+2.1%` (`34.05 vs 33.35 t/s`) |
| **4** | `Strata-track-a` GPU MXFP4 `16K`/`32K` draft shortlist (`UD-Q4_K_XL`) | **REJECTED & REVERTED** | Trading `25.6–51.1 MiB` (`-8/-16` trunk VRAM expert slots) + lower draft acceptance lost net tok/s vs zero-VRAM `STRATA_NC_MTP_SHORT_VOCAB=65536` (`40.52` vs `41.06` `CODE_NEW`, `38.00` vs `38.74` `SAMPLED`) |
| **5A** | Qwen4 `v0.2.40` promoted config 63K + 148K long-context gate | **BIG PASS** | **`0` KV overflows**, **`4/4` exact needle recall @ 148K**, `209–211 MiB` free VRAM, `SEN6 55→57 °C` (`0 s` brake); **`+23.2%`** 10–63K PP (`1,761.1 tok/s`), **`+29.4%`** 148K PP (`1,624.9 tok/s`), **`+15.4%`** 148K TG (`80.8 t/s`) |
| **5B** | `pi` `1.10.0 → 1.11.0` `--modes build` codemode edit + `unittest` gate | **6/6 PASS** | All 3 stacks passed 2/2 cleanly: Qwen4 (`27.4s`), `ncx-0191` (`64.9s`, `0` tool errors, `9.6%` faster than `nc-tracka`), `nc-tracka` (`71.8s`, `0` tool errors) |

---

## Track 2 — `ncx` AVX-VNNI IQ/K CPU Expert Kernels

- **Worktree / Branch:** `/home/sum/DEV/AI/engines/Strata-v0240-ncx-iq-avxvnni` (`fork/ncx-iq-avxvnni`, commit `1abcb0ffc` on `v0.2.40` `715c2c3b1`, 6 files, `+882/-215`, `check_no_ggml.py --sources` = `0 problem(s)`).
- **Upstream GSQ-RCO Check:** `Strata/terminal/data/nemochonk-sources.json` and Hugging Face (`ISTA-DASLab`, `strata-engine`) confirm NemoChonk-Nano-95B GSQ-RCO GGUFs are not yet released (`"gsqrco_released": false, "gsqrco_sources": []`).
- **Key Changes:**
  1. CMake `NCX_CPUX_HAVE_AVXVNNI` probe (`_mm256_dpwssd_avx_epi32` + `_mm256_dpbusd_avx_epi32`).
  2. Dual-included `engine/src/nemochonk/ncx/ncx_cpu_expert_iq_avx2_rows.inc` (`avx2` + `target("avxvnni")`): `vpdpwssd` for `IQ1_M..IQ4_XS` & `Q4_K`, `vpdpbusd` for `Q8_0`, 2-row parallel `M=1` unroll for `IQ1_M..Q4_K` (1-row kept for `Q8_0` to avoid YMM spills at 272 B/sb).
  3. Hoisted `Q8_K` activation quantization (`quantize_q8k_avx2_buf` + `rows_dot_iq_q8k_avx2/avxvnni`) in `ncx_cpu_expert.cpp`: `W1` quantizes once per unit (was 32×), `W2` quantizes once when `p1_left` hits 0 (was 48×).
  4. Added `--iq-test` synthetic parity + microbenchmark harness to `ncx_cpu_expert_test.cpp`.
- **Verification:**
  - All 9 formats (`IQ1_M..Q8_0`) PASS accuracy (`1.6e-3` to `1.48e-2` relL2 vs scalar FP32; single-matmul `5.48e-3` to `7.74e-3`).
  - **Bit-exact parity `avxvnni` vs `avx2`:** `0 / 3,072` diffs (`M=1`), `0 / 12,288` diffs (`M=4`).
  - `Compact.strata` end-to-end `ncx_cpu_expert_test`: PASS.
  - ISA isolation (`objdump` + `nm` on all non-AVX512 objects in `libncx_cpuexp.a`): `0` AVX-VNNI/wide ops outside `vnni::*`, `0` static constructors.
- **Measured Speedups vs Unmodified Upstream `v0.2.40` (`i7-13700H`):**
  - `IQ3_XXS`: `+15.3%` (1t M=1), **`+28.9%`** (10t M=1: `24.0→31.0 GiB/s`), **`+26.3%`** (10t `n1` decode: `0.101→0.080 ms`), `+12.6%` (`n4`), `+11.5%` (10t M=4).
  - `IQ2_XXS`: **`+40.8%`** (10t M=1), `+24.2%` (`n1`).
  - `IQ2_S`: `+23.8%` (1t M=1), `+26.8%` (10t M=4).
  - `IQ4_XS`: **`+45.6%`** (1t M=1), `+16.9%` (10t M=4).
  - `IQ1_M`: `+20.0%` (`n1`).
  - `Q8_0`: `+17.1%` (1t M=4), `+15.9%` (10t M=4), `+2.8%` (1t M=1: `21.45→20.86 ms`).

---

## Track 3A — Qwen4 `q4_lite` Hybrid Intel P+E CPU Pool Stall (`#7154`) & Prefill Recovery

- **Root Cause:** `strata::core::l3_pf_auto_default()` (`engine/include/strata/core/low_vram_rules.hpp`) auto-armed `STRATA_L3_PF` -> `static row slices on` on default `9w` (5P+4E) pools because VRAM `<= 13 GiB`, coverage `< 50%`, and `pool_workers >= 8`. Equal `1/N` row slices stalled fast P-cores behind slow E-cores on every barrier and disabled `STRATA_POOL_DEP`.
- **Cooled 2-Pass Reversed ABBA (`runs/qwen4-track3a-abba/summary.json`, `strata-pr10852-fix150`, `SEN6 <= 55 °C` start, `0/60` braked):**

| Arm | Pool / Prefill | CPU pool calib | `pcie_frac` | Pass 1 decode (boost) | Pass 2 decode (34 W steady) | 2-pass decode mean | 2-pass 5.3K PP |
|---|---|---:|---:|---:|---:|---:|---:|
| `stock-default` | `9w 5P+4E`, auto `L3_PF=1`, `pf=auto` | `124–125 µs/exp` (`9.5–9.6 GB/s`) | `0.60–0.65` | `85.95 t/s` | `71.28 t/s` | `78.62 t/s` | `1,735.2 tok/s` |
| `stock-l3pf0` | `9w 5P+4E`, `L3_PF=0`, `pf=auto` | `46–48 µs/exp` (`24.6–25.7 GB/s`, **2.65×**) | `0.25` | `90.81 t/s` | **`79.97 t/s` (+12.2%)** | **`85.39 t/s` (+8.6%)** | **`1,826.5 tok/s` (+5.3%)** |
| `tuned-5p-pf4k` | `5w 5P`, `--prefill 4096` (old daily) | `52–53 µs/exp` (`22.4–22.8 GB/s`) | `0.30` | `83.91 t/s` | `88.31 t/s` | `86.11 t/s` | `1,569.5 tok/s` |
| `tuned-9pe-l3pf0` | `9w 5P+4E`, `L3_PF=0`, `--prefill 4096` | `50–51 µs/exp` (`23.4–23.5 GB/s`) | `0.25` | `86.38 t/s` | `88.79 t/s` | **`87.59 t/s` (+1.7%)** | `1,565.7 tok/s` |
| `tuned-5p-pfauto` | `5w 5P`, `--prefill auto` | `~22.6 GB/s` | `0.30` | `83.83 t/s` | `90.65 t/s` | `87.24 t/s` (+1.3%) | **`1,729.1 tok/s` (+10.2%)** |

- **Promoted Launcher:** [`launchers/qwen4-35b-strata-official-serve.sh`](../launchers/qwen4-35b-strata-official-serve.sh) updated to `strata-pr10852-fix150`, Control `0.1.92`, `PREFILL=auto`, `STRATA_L3_PF=0`, default hybrid `9w 5P+4E` (removed forced `--pool-affinity p-cores --pool-workers 5`).
- **Upstream Action Taken:**
  - Opened focused 4-file (`+17/-3`) PR **[`Niko1221/Strata#11117`](https://github.com/Niko1221/Strata/pull/11117)** (`fix/hybrid-l3-pf-static-slices`, commit `2b50ce35d`).
  - Posted `v0.2.40` repro and PR link on **[`Niko1221/Strata#7154`](https://github.com/Niko1221/Strata/issues/7154#issuecomment-7984912231)**.

---

## Track 3B — `ncx 0.1.91 + #10604` Serve-Mode Tuning Sweep (`Compact.strata`)

- **Stage 1 (`runs/ncx-track3b-sweep/summary.json`, 11 cooled `spec2` runs, `SEN6 55→60 °C`, `c0` CPU brake):**
  - Baseline (`t10, r384, admit=2, hot=64`): `33.80` plain / `39.00` spec (`626` hot slots).
  - Individually rejected: `thr-6` (`38.00`), `thr-8` (`37.70`), `admit-1` (`38.70`), `hot-96` (`38.70`), `homeless-1` (`38.50`).
  - Single-pass candidates tested in Stage 2: `thr-12` (`40.70`), `admit-3` (`41.10`), `res-256` (`39.70`, `675` slots), `hot-32` (`39.50`).
- **Stage 2 Combined 2-Pass Reversed ABBA (`runs/ncx-track3b-abba/summary_abba.json`):**
  - `ncx-default`: **`34.30` plain / `39.40` spec** (`[38.7, 40.1]`).
  - `ncx-tuned` (`t12 + r256 + admit=3 + hot=32`): `34.30` plain / `36.40` spec (**`-7.6%`**) — halving `NCX_MTP_HOT_EXPERTS=32` + delaying admission dropped DMTP-5 acceptance (`70%→47%`) and spiked `T3` verify cycles (`13→84`).
- **`ncx serve` `NCX_GPU_SAMPLE` A/B (`runs/ncx-track3b-abba/summary_serve_gpusample.json`, PatchEval sampling `temp=1.0, min_p=0.005`):**
  - `NCX_GPU_SAMPLE=1` (default ON): **`34.05 t/s`** (`[34.6, 33.5]`) vs `NCX_GPU_SAMPLE=0`: `33.35 t/s` (`[33.8, 32.9]`, **`+2.1%`**).
- **Verdict:** Keep upstream `ncx` defaults + `NCX_CPU_INT8=1` (`#10604`) + `NCX_GPU_SAMPLE=1`. Recorded rejected overrides in [`docs/evaluated-alternatives.md`](evaluated-alternatives.md).

---

## Track 4 — `Strata-track-a` GPU MXFP4 `16K`/`32K` Draft Shortlist (`UD-Q4_K_XL`)

- **Prototype:** Built GPU `Q8_0 → MXFP4` startup shortlist quantizer (`0.72–1.80 ms`, `25.6 MiB` 16K / `51.1 MiB` 32K) feeding existing `nc_mxfp4_shortlist_argmax_gpu`.
- **Cooled 2-Pass Reversed ABBA (`runs/nemochonk-track4-mxfp4-shortlist-abba/summary.json`, `SEN6 54–55→62 °C`):**

| Arm | Extra VRAM / Trunk Slots | `CODE_NEW` | `PROSE` | `CODE_EDIT` | `SAMPLED` |
|---|---:|---:|---:|---:|---:|
| `q8-65k` (existing baseline) | `0 MiB` (`529` slots) | **`41.06 t/s`** | `32.43 t/s` | `41.43 t/s` | **`38.74 t/s`** |
| `mxfp4-32k` | `51.1 MiB` (`513` slots, `-16`) | `40.52 t/s` | `32.48 t/s` | `41.64 t/s` | `38.00 t/s` |
| `mxfp4-16k` | `25.6 MiB` (`521` slots, `-8`) | `39.09 t/s` | `31.87 t/s` | `39.73 t/s` | `38.05 t/s` |

- **Verdict:** Rejected on 8 GB VRAM — losing `8–16` trunk expert slots plus lower draft acceptance (`50.2%→48.1%/45.4%`) outweighed ~2.8 ms draft `lm_head` savings. Reverted `/home/sum/DEV/AI/engines/Strata-track-a` cleanly to `ff13203`, rebuilt `strata-nemochonk`, and documented in [`docs/evaluated-alternatives.md`](evaluated-alternatives.md).

---

## Track 5A — Qwen4 `v0.2.40` Promoted Config Long-Context Gate (`63K` + `148K`)

- **Config tested:** Promoted [`launchers/qwen4-35b-strata-official-serve.sh`](../launchers/qwen4-35b-strata-official-serve.sh) (`strata-pr10852-fix150`, `--prefill auto`, `STRATA_L3_PF=0`, default `9w 5P+4E`, `--kv-resident 16384 --vram-reserve-mib 160`, 9 env flags).
- **Logs:** `runs/qwen4-v0240-track5a-longctx/summary.json`.
- **63K `kvgrow_stress.py`:** `STRESS OK`, **`0` KV overflows**, `209 MiB` free VRAM (`7,652 MiB` used), mean **`1,761.1 tok/s` PP** (**`+23.2%`** vs `v0.2.32`'s `1,429.2`) and **`79.8 tok/s` TG** (`84.9 t/s` @ 63.2K, `+4.0%`).
- **148K 4-Turn Needle Recall (`SEN6 55→57 °C`, `0 s` brake, `211 MiB` free VRAM on every turn, `0` KV overflows):**

| Turn | Prompt tokens | Wall time | Recall | PP speed | TG speed |
|---:|---:|---:|---|---:|---:|
| 0 | `38,648` | `20.5 s` | `1/1` (`ALPHA-7391`) | `2,064.4 tok/s` | — |
| 1 | `76,791` | `22.2 s` | `2/2` (`+BRAVO-4820`) | `1,841.1 tok/s` | — |
| 2 | `112,158` | `22.1 s` | `3/3` (`+CHARLIE-9154`) | `1,726.3 tok/s` | — |
| 3 | `148,030` | `23.8 s` | **`4/4`** (`+DELTA-6038`) | **`1,624.9 tok/s` (+29.4% vs v0.2.32)** | **`80.8 t/s` (+15.4% vs 70.0)** |

---

## Track 5B — `pi` `v1.11.0` `--modes build` Codemode Verification Across All 3 Stacks

- **Upgrade:** `pi update self` upgraded `pi` CLI cleanly from **`1.10.0` → `1.11.0`**.
- **Note on `pi-agent-modes`:** `pi-agent-modes` defaults to read-only `ask` mode unless `--modes build` is passed on the CLI (`[modes] Blocked by mode "ask"` observed during initial dry run).
- **End-to-End Cooled Verification (`runs/track5b-pi111-build-eval/summary.json`, `SEN6 55 °C` start, real multi-turn file edits + `unittest` execution):**

| Stack | `t1_bugfix_dag` | `t2_feat_limiter` | Pass Rate | Total Wall | Codemode Calls (Errors) | `SEN6` Range |
|---|---|---|---:|---:|---:|---:|
| **Qwen4 `v0.2.40` promoted** | `PASS` (`11.4s`, 3 turns) | `PASS` (`16.0s`, 5 turns) | **2/2** | **`27.4 s`** | `5/6` (`1` self-corrected) | `55→58 °C` |
| **NemoChonk `Compact.strata` (`ncx 0.1.91 + #10604`)** | `PASS` (`29.3s`, 3 turns) | `PASS` (`35.6s`, 4 turns) | **2/2** | **`64.9 s`** | `5/5` (`0` errors) | `55→60 °C` |
| **NemoChonk `UD-Q4_K_XL` (`Strata-track-a`)** | `PASS` (`29.2s`, 3 turns) | `PASS` (`42.6s`, 3 turns) | **2/2** | **`71.8 s`** | `4/4` (`0` errors) | `55→62 °C` |

All three production stacks achieved **100% pass rate (6/6)** on `pi v1.11.0` codemode with zero protocol or server failures; `ncx 0.1.91` (`Compact.strata`) ran **9.6% faster end-to-end** than `Strata-track-a` (`UD-Q4_K_XL`) on the identical agentic coding tasks.
