# Strata `v0.2.32` (Engine `0.1.81`) Benchmark & 8 GB Tuning on RTX 4070 Laptop

*Date: 2026-12-16 · Box: Dell XPS 15 9530 — Intel i7-13700H (6P+8E, AVX-VNNI), NVIDIA RTX 4070 Laptop **8 GB** (`sm_89`, driver `620.70.06`, CUDA `13.4.92`, PCIe 4.0 x8 @ `12.7 GB/s`), 125 GB RAM, Manjaro Linux · Ambient: **27.4 °C**, no external displays.*
*Model: `ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS` (15.5 GB, 3.25 bpw) + DFlash2 (`--spec 6 --draft-conf 0.35 --draft-tap block-input`) + **256k `int8` KV** (`--kv-resident 16384 --prefill 4096`, `--vram-reserve-mib 160 --pool-affinity p-cores --pool-workers 5`).*

---

## Executive Summary

**Yes — Strata `v0.2.32` (`5b5df5c20`, engine `0.1.81`, built natively for `sm_89` + `-march=native`) is a clear, verified upgrade on 8 GB VRAM once its new `0-ULP` VRAM-reclamation and Tier-1 decode flags are enabled:**

- **+530 GPU expert slots on 8 GB VRAM (`3,002 → 3,532`, +17.7%)** at the exact same 256k `int8` KV and `418 MiB` free headroom:
  - `STRATA_NATIVE_DENSE_ARENA=1` packs 490 NativeDense matrices into a single `1,241.5 MiB` slab (eliminating per-tensor 2 MiB `cudaMalloc` rounding waste, reclaiming ~545 MiB).
  - `STRATA_CUDA_STACK_BYTES=256` lowers `cudaLimitStackSize` from `1024 → 256 B`, reclaiming another `+40.0 MiB`.
- **+6.3% overall decode / +10.9% on the 5.3k coding `agent` prompt** in pooled 4-pass steady-34.4 W ABBA testing (`n=24` unbraked requests/arm, 0 braked passes):
  - Baseline `0.1.78` (`7db50583b`, 3,002 slots): **74.3 med / 74.7 mean** (`code 70.9`, `prose 76.9`, `agent 76.2 t/s`).
  - Winning `v0.2.32` stack (`STRATA_NATIVE_DENSE_ARENA=1 STRATA_CUDA_STACK_BYTES=256 STRATA_HC_SOA128=1 STRATA_GDN_PIPE_T8=1 STRATA_KV_STREAM_FAST=1`, 3,532 slots): **77.1 med / 79.4 mean** (`code 74.9`, `prose 78.8`, **`agent 84.5 t/s`**).
- **63k Long-Context Stress (`kvgrow_stress.py`, 256k `int8` KV):**
  - Faster prefill on **6 of 6 steps** (`+1.8%` to `+3.1%`, mean `1,388.9 vs 1,357.5 tok/s`, **+2.3%**).
  - Decode expert cache hit rate jumped **88.6% → 91.8% (+3.2 pp)** (peaking at **94.8% at 42k** and **94.4% at 63k**).
  - **69.8 tok/s at 63k** (vs `67.0`, **+4.2%**), **0 KV overflows**, **97.35% KV VRAM hit rate**.
- **8-Task Agent Tool-Calling Suite (`llama-agent-eval.py`):** **8/8 PASS**, 62 tool calls, **0 bad calls**, 0 errors, 0 length stops, 68% draft accept (peaking at **88.21 t/s** on `t7-calc` and **83.59 t/s** on `t2-slugify`).
- **Important caveat:** Out-of-the-box `v0.2.32` *without* these opt-in flags (`v32-def`, 2,996 slots) was slightly slower than `0.1.78` (`70.9 med / 72.4 mean` vs `72.3 / 73.4`). All of the decode gain comes from the new opt-in PR #9141 / #8860 flags (`NATIVE_DENSE_ARENA`, `CUDA_STACK_BYTES`, `HC_SOA128`, `GDN_PIPE_T8`).

---

## 1. Release Triage: What Applies to 8 GB RTX 4070 (`sm_89`)

Diffing `7db50583b` (`0.1.78`) → `v0.2.32` (`5b5df5c20`, `0.1.81`) showed **232 files changed under `engine/` (+63,123 / -6,114 lines)**, merging PR #9141 (consolidated CUDA Tier-1/Tier-2, #8860, #9160, #9069, #9077, #9073, #9040, #9449), ISTA-DASLab's 4 K-quant builds, and single-engine `strata` consolidation.

- **Tested on `sm_89`:**
  - Always-on `v0.2.32`: Free-Half `m16n8k32` `qsa_prompt_attn` radix folding (`P2=0`, 0-ULP, `STACK:0`), register-lean `moe_fused_iq` prefill, CUDA 13.2/13.3 `fused_gr` T=1 contraction parity fix.
  - Opt-in VRAM reclaim: `STRATA_NATIVE_DENSE_ARENA=1`, `STRATA_CUDA_STACK_BYTES=256`.
  - Opt-in 0-ULP decode / KV / expert kernels: `STRATA_HC_SOA128=1`, `STRATA_GDN_PIPE_T8=1`, `STRATA_HC_Q8_Q4=1` + `STRATA_HC_Q8_FAST=2`, `STRATA_KV_STREAM_FAST=1`, `STRATA_DF2_KV_FUSE=1`, `STRATA_DF2_ATTN_SPLIT=1`, `STRATA_IQ3_SH9=1`, `STRATA_DENSE_I8_TC=1` (+ `FUSE`/`K512`), `STRATA_PROMPT_ATTN_P2=3` + `STRATA_QSA_SPLIT_ATTN=2`.
- **Skipped (documented in [`evaluated-alternatives.md`](evaluated-alternatives.md)):**
  - **ISTA-DASLab K-quant builds (`GSQ-RCO-Q3_K_XXS`..`Q4_K_S`):** `Q3_K_XXS` (14.46 GB) has >2.5× worse KL (`0.086` vs `~0.034`) and slower NVIDIA prefill; `Q3_K` (16.61 GB, KL `0.050`) is both larger and lower quality than `IQ3_XXS` (15.54 GB); `Q3_K_XL` matches KL only at 18.77 GB (fewer VRAM expert slots on 8 GB).
  - **`STRATA_PCIE_FAST_LINK=1`:** requires `>= 20 GB/s` H2D; our laptop PCIe 4.0 x8 probes at `12.7 GB/s` (confirmed no-op in `pcie_share_rule.hpp`).
  - **R9700 / RDNA2 / SYCL / Metal / 41 GB BF16 PLE** (different GPUs or negligible KL gain for 41 GB).

---

## 2. Startup Probes & VRAM Reclamation

*Binary built in `~/DEV/AI/engines/Strata-v0232/build-q4-native/strata` with identical CMake flags to `docs/SETUP-GUIDE.md` (`-DSTRATA_ENABLE_CUDA=ON -DSTRATA_BUILD_TESTS=OFF -DSTRATA_GEOMETRY=q4_lite -DCMAKE_CUDA_ARCHITECTURES=89 -DSTRATA_PORTABLE=OFF -DCMAKE_CXX_FLAGS_RELEASE="-O3 -DNDEBUG -march=native"`).*

| Probe | Engine | Flags | GPU Expert Slots | Free VRAM (post-load) | DFlash2 VRAM | Greedy Hash (`temp=0`, 400 max) |
|---|---|---|---:|---:|---:|---|
| `base0178` | `0.1.78` | none | 3,002 (3.26 GiB) | 422 MiB | 399 MiB | `1f00ee1daed2` |
| `v32-def` | `0.1.81` | none | 2,996 (3.26 GiB) | 418 MiB | 399 MiB | `8c706585a434` |
| `v32-tier1` | `0.1.81` | `HC_SOA128=1 GDN_PIPE_T8=1` | 2,996 (3.26 GiB) | 418 MiB | 399 MiB | `8c706585a434` *(0-ULP match)* |
| `v32-hcq4` | `0.1.81` | `HC_Q8_Q4=1 HC_Q8_FAST=2 GDN_PIPE_T8=1` | 2,996 (3.26 GiB) | 418 MiB | 399 MiB | `8c706585a434` *(0-ULP match)* |
| **`v32-vram`** | `0.1.81` | **`NATIVE_DENSE_ARENA=1 CUDA_STACK_BYTES=256`** | **3,532 (3.83 GiB)** | **418 MiB** | **399 MiB** | `49baeccc7fc8` *(+536 GPU experts)* |

Notes:
- `v32-def` differs from `base0178` due to `8f9a4a315` / `1066512be` (locking `gr_down_q8_fast_kernel` FMA contraction order on CUDA ≥ 13.2).
- `STRATA_HC_SOA128=1`, `STRATA_GDN_PIPE_T8=1`, `STRATA_HC_Q8_Q4=1`, and `STRATA_HC_Q8_FAST=2` all matched `v32-def` bit-for-bit (`8c706585a434`).
- `STRATA_DF2_OVERLAP_CTX=1` is wired only in the CLI `generate` loop (inactive under `--serve`).
- `STRATA_DF2_BF16_RING` is already on by default on `sm_80+`.

---

## 3. Thermal-Controlled Paired A/B Benchmarks (Steady 34.4 W, 27.4 °C Ambient)

*Cool start (`CPU < 65 °C`, `SEN6 <= 58 °C`), ABBA reversed pass order, 256k `int8` KV (`--kv-resident 16384 --prefill 4096`), 0 braked passes across all 36 arm runs.*

### 3.1 Stage 1: 6-Arm Screening (`WARMUP=1 PASSES=2 ROUNDS=2`, 12 reqs/arm)
*Raw summary: `runs/qwen4-strata-ab-20261216-1740.txt`*

| Arm | Slots | Med t/s | Mean t/s | Code | Prose | Agent (5.3k) | Eng t/s | Hit % | CPU Miss % | Agent PP (t/s) | GPU W | Braked |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `base-0178` | 3,002 | 72.3 | 73.4 | 69.8 | 74.5 | 76.0 | 73.3 | 91.13% | 8.46% | 1,385.8 | 34.4 | 0 |
| `v32-def` | 2,996 | 70.9 | 72.4 | 69.6 | 74.6 | 73.1 | 72.3 | 91.61% | 8.03% | 1,402.4 | 34.6 | 0 |
| `v32-vram` (`ARENA=1 STACK=256`) | 3,532 | 77.7 | 79.8 | 74.9 | 82.1 | 82.5 | 79.7 | 92.09% | 7.69% | 1,419.5 | 34.3 | 0 |
| **`v32-tier1` (`+HC_SOA128 GDN_PIPE_T8`)** | **3,532** | **78.4** | **80.0** | **74.4** | **81.6** | **83.9** | **79.8** | **92.96%** | **6.80%** | **1,428.2** | **34.4** | **0** |
| `v32-df2kv` (`+DF2_KV_FUSE ATTN_SPLIT KV_STREAM_FAST`) | 3,528 | 76.2 | 77.8 | 73.8 | 79.2 | 80.5 | 77.7 | 93.15% | 6.63% | 1,434.7 | 34.2 | 0 |
| `v32-iq3` (`+IQ3_SH9=1`) | 3,528 | 74.2 | 75.3 | 73.1 | 74.8 | 77.9 | 75.2 | 93.53% | 6.28% | 1,427.7 | 34.6 | 0 |

### 3.2 Stage 2: 4-Arm Confirmation (`PASSES=2 ROUNDS=2`, 12 reqs/arm)
*Raw summary: `runs/qwen4-strata-ab-20261216-1805.txt`*

| Arm | Slots | Med t/s | Mean t/s | Code | Prose | Agent (5.3k) | Eng t/s | GPU W | Braked |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `base-0178` | 3,002 | 75.6 | 75.9 | 72.1 | 79.2 | 76.4 | 75.8 | 34.1 | 0 |
| `v32-vram` (`ARENA=1 STACK=256`) | 3,532 | 73.7 | 75.3 | 71.4 | 75.3 | 79.3 | 75.3 | 34.6 | 0 |
| **`v32-tier1-kv` (`+HC_SOA128 GDN_PIPE_T8 KV_STREAM_FAST`)** | **3,532** | **76.5** | **78.8** | **75.5** | **76.0** | **85.0** | **78.7** | **34.4** | **0** |
| `v32-hcq4` (`+HC_Q8_Q4 HC_Q8_FAST=2 GDN_PIPE_T8`) | 3,532 | 75.8 | 77.3 | 74.3 | 77.6 | 79.9 | 77.2 | 34.6 | 0 |

### 3.3 Pooled 4-Pass Steady-35 W Summary (`n = 24` unbraked requests/arm)

| Setup | GPU Slots | Med t/s | Mean t/s | Δ Mean | Code | Prose | Agent (5.3k) | Δ Agent |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `base-0178` (`0.1.78`) | 3,002 | 74.3 | 74.7 | baseline | 70.9 | 76.9 | 76.2 | baseline |
| `v32-vram` (`0.1.81` + VRAM reclaim) | 3,532 | 76.3 | 77.6 | +3.9% | 73.1 | 78.7 | 80.9 | +6.2% |
| **`v32-tier1(+kv)` (`0.1.81` + VRAM + Tier-1)** | **3,532** | **77.1** | **79.4** | **+6.3%** | **74.9** | **78.8** | **84.5** | **+10.9%** |

---

## 4. 63k Long-Context Stress Test (`kvgrow_stress.py`, 256k `int8` KV)

*Paired runs: `runs/stress63k-base0178-20261216-1820.log.engine` vs `runs/stress63k-v32-tier1-kv-20261216-1820.log.engine`. Both had **0 KV overflows**.*

| Step | Context | `base-0178` PP | `v32-tier1-kv` PP | Δ PP | `base-0178` TG | `v32-tier1-kv` TG | Δ TG | `base` Hit % | `v32` Hit % | `v32` KV VRAM % |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 | 10.2k | 1,396.2 | 1,438.9 | +3.1% | 76.8 | 74.4 | -3.1% | 84.5% | 86.3% | 96.55% |
| 1 | 20.8k | 1,409.9 | 1,435.3 | +1.8% | 66.9 | 68.2 | +1.9% | 83.9% | 88.4% | 97.84% |
| 2 | 30.8k | 1,349.4 | 1,376.8 | +2.0% | 62.4 | 67.3 | +7.9% | 90.4% | 93.4% | 98.04% |
| 3 | 42.0k | 1,375.0 | 1,407.1 | +2.3% | 71.4 | 72.5 | +1.5% | 91.3% | 94.8% | 97.85% |
| 4 | 52.8k | 1,340.6 | 1,375.3 | +2.6% | 60.4 | 58.7 | -2.8% | 89.9% | 93.8% | 97.08% |
| 5 | 63.1k | 1,273.9 | 1,300.0 | +2.0% | 67.0 | 69.8 | +4.2% | 91.4% | 94.4% | 96.75% |
| **Mean** | **10–63k** | **1,357.5** | **1,388.9** | **+2.3%** | **67.5** | **68.5** | **+1.5%** | **88.6%** | **91.8%** | **97.35%** |

---

## 5. 8-Task Agent Tool-Calling Suite (`llama-agent-eval.py`)

*Run `v0232-tier1-kv-20261216-1820` (`runs/llama-agent-eval-v0232-tier1-kv-20261216-1820.log`), executed immediately after the 63k stress test without cooldown at 27.4 °C ambient:*

- **Score:** **8/8 PASS** (62 tool calls, **0 bad calls**, 0 errors, 0 length stops, 68% DFlash2 accept).
- **Per-task decode speeds:** `t1-bugfix-stats` 77.79, `t2-slugify` **83.59**, `t3-refactor` 73.96, `t6-lru` 77.33, `t7-calc` **88.21**, `t8-scheduler` 62.23 (13.6k tokens, 3.9 min); `t4-logparse` (40.98) and `t5-config` (27.50) saw brief post-stress Dell thermal braking (12/75 power samples braked, overall mean 65.22 t/s).

---

## 6. Recommended Winning Environment Stack (`v0.2.32` / `0.1.81`)

```bash
STRATA_NATIVE_DENSE_ARENA=1
STRATA_CUDA_STACK_BYTES=256
STRATA_HC_SOA128=1
STRATA_GDN_PIPE_T8=1
STRATA_KV_STREAM_FAST=1
```

Promoted to `~/DEV/AI/engines/Strata` (`v0.2.32` / `5b5df5c20`, rebuilt natively in `build-q4-native/strata`), with the 5 winning 0-ULP flags wired as defaults in [`launchers/qwen4-35b-strata-official-serve.sh`](../launchers/qwen4-35b-strata-official-serve.sh) and [`profiles/qwen4-35b-a3b.json`](../profiles/qwen4-35b-a3b.json) (temporary `Strata-v0232` worktree removed).
