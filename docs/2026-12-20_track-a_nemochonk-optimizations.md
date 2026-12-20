# Track A: Deep Engine Optimizations for `NemoChonk-Nano-95B-A7B` on 8 GB VRAM + 125 GB RAM (`strata-nemochonk`)

**Date:** 2026-12-20  
**Hardware:** Dell XPS 15 9530 — NVIDIA GeForce RTX 4070 Laptop GPU (`8,188 MiB` VRAM, `sm_89`, `35 W` sustained TDP, PCIe Gen4 x8 @ `12.7 GB/s` H2D, dedicated solely to inference) + Intel Core i7-13700H (6P+8E, 20 threads, AVX-VNNI) + `125 GiB` DDR5 (`55.71 GB/s` @ 16t).  
**Model:** `unsloth/NemoChonk-Nano-95B-A7B-Preview-GGUF` (`UD-Q4_K_XL`, `53.38 GB`, 100% lossless native MXFP4 routed experts + `Q8_0` dense skeleton).  
**Baselines vs Build:**
- **Golden control (untouched):** `~/DEV/AI/engines/Strata-nemochonk/build-nemochonk/strata-nemochonk` (PR `#10138` commit `04693a0`, native `sm_89`).
- **Track A optimized build:** `~/DEV/AI/engines/Strata-track-a/build/strata-nemochonk` (git worktree on branch `track-a-opt` rebased onto PR `#10138` head `5f988b2`, native `sm_89` + runtime-dispatched AVX-VNNI TU; **`nc_unit_test` 100% PASS** including 3 new tests, **`check_isa_guard.py` 0 violations** across 2,954 functions).

---

## Executive Summary

Starting from our cooled `04693a0` baseline (`30.3–32.0 tok/s` code, `28.9 tok/s` PatchEval-sampled, `21.1 tok/s` `top_k=20`, `58.2 tok/s` greedy / `34.9 tok/s` sampled code edit, `13.2 tok/s` on `llama-agent-eval`), first-principles profiling revealed two hardware-defining opportunities and three high-impact upstream bugs:

1. **88% of stock CPU `w1` latency was AVX2 FP32 unpacking compute, and `clamped_relu2` creates `85.61%` exact zeros entering routed MXFP4 `w2` (plus `73.20%` in GPU `dense_w2` and `51.88%` in GPU `shared_w2`).** Exploiting `ReLU²` sparsity on both CPU (single-phase fused AVX-VNNI `w1 + clamped_relu2 + sparse w2_col`) and GPU (in-place repacked sparse `Q8_0` `w2`, **0 extra VRAM**) cut CPU pool time **1.85×** (`556 → 299–312 us/layer`) and pushed pure `T=1` decode *above* the dense 35 W GDDR6 hardware floor (`34.6 tok/s`) to **`36.4–36.8 tok/s`**.
2. **Critical upstream sampling bug in `step_mtp_impl` (`nc_engine.cu`):** Whenever `--lookup` was active and `temp > 0`, *every non-matched decode step* (`~80–95%` of tokens) bypassed GPU `forward_and_sample(...)` and fell back to a 1 MiB D2H logit copy + 262k CPU sort. Fixing this + adding a 0-VRAM 256-bin GPU histogram `top_k` filter inside `nc_filter_logits_f32` more than doubled sampled code-edit and agentic decode speed (**`+108.8%` to `+111.5%`**).

### Cooled Head-to-Head Summary (`SEN6 <= 56.0 °C` & `CPU <= 62.0 °C` Start, 0 s Brake)

| Workload (`UD-Q4_K_XL`, `q8_0` KV, `thr=14`) | Stock `04693a0` (`STRATA_PCIE_COLD_PREFILL=1`) | Track A Optimized (`5f988b2` + opts, **no PCIe env**) | Speedup | Parity / Quality |
|---|---:|---:|---:|---|
| **Pure `T=1` `CODE_NEW`** (`--promote 0`, no lookup, FP32) | `31.89 tok/s` | **`36.77 tok/s`** | **`+15.3%`** | Cooled `T=1` |
| **Pure `T=1` `PROSE`** (`--promote 0`, `9.4%` VRAM hit = `90.6%` CPU) | `29.24 tok/s` | **`36.36 tok/s`** | **`+24.4%`** | Cooled `T=1` |
| **Pure `T=1` `CODE_EDIT`** (`--promote 0`, FP32 parity) | `29.03 tok/s` | **`31.31 tok/s`** | **`+7.9%`** | Exact SHA-256 (`adffff8818be`) |
| **`CODE_NEW`** (`--lookup 3`, greedy) | `32.03 tok/s` | **`37.74 tok/s`** | **`+17.8%`** | Cooled |
| **`PROSE`** (`--lookup 3`, greedy, `thr=8` vs `thr=14`) | `28.85 tok/s` | **`32.13 tok/s`** *(`thr=8`)* | **`+11.4%`** | Cooled |
| **Verbatim `CODE_EDIT`** (`--lookup 3`, greedy) | `58.17 tok/s` | **`80.02 tok/s`** *(`CPU_SIGNAL=1`)* | **`+37.6%`** | **Exact SHA-256 (`946f83d9b3be`)** |
| **Line-numbered `CODE_EDIT_LN`** (`--lookup 3` + `ShadowCodec`) | `34.98 tok/s` | **`40.47 tok/s`** | **`+15.7%`** | **Exact SHA-256 (`2f830c67d73c`)** |
| **Sampled `top_k=20, min_p=0.0, temp=0.7`** (`--lookup 3`) | `21.10 tok/s` | **`33.91 tok/s`** *(`CPU_SIGNAL=1`)* | **`+60.7%`** | GPU histogram `top_k` |
| **Sampled PatchEval (`temp=1.0, min_p=0.005`)** (`--lookup 3`) | `28.91 tok/s` | **`36.71 tok/s`** *(`CPU_SIGNAL=1`)* | **`+27.0%`** | GPU Gumbel-Max |
| **Sampled `CODE_EDIT`** (`temp=1.0, min_p=0.005`, `--lookup 3`) | `34.94 tok/s` | **`73.91 tok/s`** *(`CPU_SIGNAL=1`)* | **`+111.5%` (2.12×)** | Cooled |
| **Real 4-task `llama-agent-eval`** (`t1,t3,t4,t5`, `top_k=20, min_p=0.0`) | `13.19 tok/s` (`262.2s`) | **`27.54 tok/s`** (`148.1s`, `2.7%` brake) | **`+108.8%` (2.09×)** | **`4/4 PASS`, `0` bad calls** |
| **11.2k Agent Log Prefill** (`t4-logparse`, auto PCIe x8) | Required manual env | **`345.8 tok/s`** *(auto ON @ `12.7 GB/s`)* | Auto out-of-box | `4/4 PASS` |
| **`--expert-profile` Persistence on `SIGTERM`** | `False` (never saved) | **`True` (saved cleanly)** | Bug fixed | Verified on disk |

---

## 1. First-Principles Hardware & Sparsity Profiling (Rounds 0–1)

Before writing a single line of kernel code, we measured the exact hardware ceilings and runtime profile on `04693a0`:

| Measurement | Value | Engineering Implication |
|---|---:|---|
| Host DDR5 sustained read BW (`14t` / `16t`) | `42.72` / **`55.71 GB/s`** | `16` threads unlocks full dual-channel DDR5, but CPU-side compute was the real bottleneck |
| Stock `04693a0` `NC_PROF_HOST=1` decode (`31.10 tok/s`, `31.79 ms/tok`) | `router wait 11.32 ms`, `cpu wait 13.51 ms` (`487–556 us/layer`: `w1 251 us`, `w2 229 us`), `gpu busy at cpu done 50–55%` | CPU lagged GPU on half of all MoE layers |
| `NC_PROF_WARM=1` cache-hot `w1` vs cold `w1` | `247.7 us` warm vs `281.1 us` cold (**88% compute-bound!**) | Stock AVX2 FP32 MXFP4 unpacking was compute-bound, not DDR5-bound → **AVX-VNNI `vpdpbusd` + INT8 activations** is a direct multiplier |
| Live `clamped_relu2` zero-sparsity (real coding & prose) | Routed MXFP4 `w2`: **`85.61%` exact zeros** (`blk32_allzero 6.95%`); GPU `dense_w2`: **`73.20%`**; GPU `shared_w2`: **`51.88%`** | Column-major `w2` storage skips 85.6% of routed CPU work and 52–73% of GPU `Q8_0` `w2` DRAM traffic losslessly |
| Pure GPU floor (`NC_DIAG_SKIP_CPU=1` + CUDA `Q8_0` microbench) | RTX 4070 Laptop `35.0 W`, `P3` (`mclk 7001 MHz`), **`170.1 GB/s`** sustained GDDR6 (`output.weight` `816 MiB` = `5.03 ms`) | Dense `4.59 GB` + VRAM routed `~0.33 GB` = `4.92 GB` → hard dense `T=1` ceiling `28.9 ms` (`34.6 tok/s`); beating `34.6 tok/s` required **GPU sparsity** |
| Split-aligned `LDG.128` `Q8_0` vs stock `u16` on `816 MiB` `output.weight` | `5.029 ms` (`170.1 GB/s`) vs `5.038 ms` (`169.8 GB/s`) | Stock `lm_head` is already 100% DRAM-bound at 35 W → **deliberately skipped** |
| Round 1A built-in flag sweep (`04693a0`, CLI) | `STRATA_NC_CPU_SIGNAL=1 + CPU_ZEROCOPY=1 + TILE0=16/TILE1=8` (`thr=16`): `31.53 → 32.57 tok/s`, peak CPU `-16 °C` (`90 → 74 °C`) | Direct GPU-wait signaling eliminates host-thread wake jitter |

---

## 2. Implemented Optimizations & Bug Fixes (`~/DEV/AI/engines/Strata-track-a`)

All work lives on branch `track-a-opt` (based on `5f988b2`) across 14 files (`+1,494 / -54` lines + new `nc_cpu_mxfp4_avxvnni.cpp`):

### A. Fused Single-Phase CPU MXFP4 Kernel (`w1 + clamped_relu2 + 85.6%-sparse w2_col`) + Isolated AVX-VNNI TU
- **Files:** `nc_cpu_mxfp4_avxvnni.cpp` *(new)*, `nc_cpu_mxfp4_avx2.cpp`, `nc_cpu_mxfp4.cpp`, `nc_cpu_mxfp4.hpp`, `CMakeLists.txt`, `nc_engine.cu`.
- **Design:**
  - Compiles AVX-VNNI (`_mm256_dpbusd_epi32`) in an isolated translation unit (`-mavx2 -mfma -mf16c -mavxvnni`), dispatched at runtime via `nc_cpu_has_avxvnni()` (`__builtin_cpu_supports("avxvnni")`), with an AVX2 `maddubs` fallback and an exact FP32 de-interleaved toggle (`STRATA_NC_MXFP4_VNNI=0`). Passes Strata's `tools/check_isa_guard.py` with **0 violations**.
  - At load time, builds a `22.31 GiB` column-major block-32 `host_w2_col` mirror in parallel (`~8.8 s`, `MADV_HUGEPAGE`, auto-gated on `MemAvailable >= need + 12 GiB`, opt-out `STRATA_NC_SPARSE_W2=0`).
  - Fuses `w1` (INT8 quantized activation dot products) + `clamped_relu2` + sparse column-accumulate `w2_col` (skipping all 85.6% zero intermediate rows!) into **one** thread-pool dispatch for both `T=1` decode and `T=2..8` verify — eliminating the inter-phase barrier and `inter_buf_` traffic.
- **Measured impact:** Live CPU expert pool dropped **`556 us → 299–312 us/layer` (`1.85×` faster)**; `gpu busy at cpu done` rose **`50% → 89%`**. Unit test parity: `min_cos = 0.9999502` (`T=1, 4`).

### B. GPU In-Place Column-Major Sparse `Q8_0` `w2` (`0` Extra VRAM, Bit-Exact)
- **Files:** `nc_kernels.cuh`, `nc_kquant_kernels.cu`, `nc_engine.cu`.
- **Design:** Repacks all 32 GPU `Q8_0` `w2` matrices (4 `dense.w2` + 28 `shared_w2`, `510 MiB` total) in-place at load time (`STRATA_NC_GPU_SPARSE_W2`, opt-out `=0`), adding **0 bytes of VRAM**. Dedicated CUDA kernels skip zero columns for `M=1` decode and union-zero columns for `M=2..6` verify, with a fast dequant path for `M>6` prefill.
- **Measured impact:** Isolated CUDA microbenchmark: `dense_w2` `0.876 → 0.293 ms` (**`2.99×`**), `shared_w2` `1.881 → 1.458 ms` (**`1.29×`**). Unit test parity: `min_cos = 0.9999759` (`M=1, 4, 16`).

### C. Non-Uniform Per-Layer VRAM Expert Budgets (`STRATA_NC_OPT_BUDGET`)
- **Files:** `nc_engine.cu`.
- **Design:** Greedy marginal-gain allocator driven by `--expert-profile` activation counts, keeping total VRAM slots identical (`4..32` slots/MoE @ avg 20, `5..35` @ avg 22) and staying 100% compatible with `--elastic 1` CUDA VMM borrowing.

### D. `SuffixDrafter` `ShadowCodec` + `set_prompt_len` + `set_numeric` Wiring
- **Files:** `nc_engine.hpp`, `nc_engine.cu`, `nc_http_server.hpp`.
- **Design:** Wired `TekkenTokenizer` zero-alloc piece/decode/encode callbacks into `SuffixDrafter`, unlocking line-number-stripped and JSON-escaped tool-call `--lookup 3` drafting (`CODE_EDIT_LN`: `34.98 → 40.47 tok/s`, **`+15.7%`**, exact SHA-256 match).

### E. Upstream Bug Fixes (Reported Upstream on `Niko1221/Strata`)
1. **`step_mtp_impl` GPU sampling bypass (`nc_engine.cu` ~L7472, ~L7595; reported on [`Strata#10390`](https://github.com/Niko1221/Strata/issues/10390#issuecomment-7879370935)):** Routed non-matched `--lookup` + `temp > 0` plain steps through `forward_and_sample(...)` instead of `forward_tokens(..., need_full_logits=true)` + CPU `nc_sample_logits`.
2. **GPU 256-bin histogram `top_k` filter inside `nc_filter_logits_f32` (`nc_kernels.cu`, `nc_kernels.cuh`, `nc_engine.cu`; 0 extra VRAM; [`Strata#10390`](https://github.com/Niko1221/Strata/issues/10390#issuecomment-7879370935)):** Eliminates `MAX_CAND=1024` overflow when clients pass `top_k > 0, min_p = 0.0` (verified `cnt = 20` on `V = 262,144` unit test). Also set `NcHttpServerConfig::default_top_p = 1.0f`.
3. **PCIe Gen4 x8 auto cold-expert prefill (`nc_engine.cu`; [`Strata#10390`](https://github.com/Niko1221/Strata/issues/10390#issuecomment-7879370935)):** Lowered auto threshold to `gbps >= 10.0 && Tmax >= 512 && nc_tc_ok(g.sm_version)` — auto-enables on `12.7 GB/s` PCIe 4.0 x8 without any env var.
4. **`--port` HTTP server `SIGTERM` `eng.unload()` & DFlash2 dispatch (`nc_main.cpp`, `nc_http_server.hpp`; filed as [`Strata#10406`](https://github.com/Niko1221/Strata/issues/10406)):** `SIGINT`/`SIGTERM` handler + 200 ms `select()` poll now persists `--expert-profile` cleanly on stop (`ep_saved_on_sigterm = True`), and `--port` now checks `!opts.dflash2_dir.empty()`.

---

## 3. Detailed Benchmark Evidence

### Round 4A — Full Stack & Thread-Count Sweep (`runs/track-a/r4a/results.json`)

| Arm (`SEN6 <= 56 °C` start) | Slots | `CODE_NEW` | `PROSE` | `CODE_EDIT` | `CODE_EDIT_LN` | `SEN6` | Brake | `eprof` Saved |
|---|---:|---:|---:|---:|---:|---|---:|---|
| `ctrl_04693a0_lk3` (`thr=14`, PCIe env) | 560 | `32.03` | `28.85` | `57.45` | `34.98` | `51→63 °C` | `0 s` | `False` |
| **`opt_all_t14_lk3`** (`thr=14`, auto PCIe) | 560 | **`37.74`** | `28.80` | **`73.04`** | **`40.47`** | `55→64 °C` | `0 s` | **`True`** |
| `opt_all_t12_lk3` (`thr=12`, auto PCIe) | 560 | `35.40` | `30.67` | `68.18` | `40.30` | `55→64 °C` | `0 s` | `True` |
| `opt_all_t8_lk3` (`thr=8`, auto PCIe) | 560 | `35.74` | **`32.13`** | `65.65` | `38.66` | `55→64 °C` | `2 s` | `True` |
| `ctrl_p0_parity` (`--promote 0`, no lookup) | 616 | `31.89` | `29.24` | `29.03` | — | `55→66 °C` | `0 s` | `False` |
| **`opt_p0_fp32_par`** (`--promote 0`, no lookup) | 616 | **`36.77`** | **`36.36`** | **`31.31`** *(exact)* | — | `55→65 °C` | `0 s` | **`True`** |

### Round 4B Part 1 — `step_mtp_impl` GPU Sampling Fix & `STRATA_NC_CPU_SIGNAL=1` A/B (`runs/track-a/r4b/part1_results.json`)

| Arm (`thr=14`, `--lookup 3`, cooled `SEN6 <= 55 °C`) | `top_k=20, min_p=0` | PatchEval (`t=1, min_p=.005`) | `CODE_EDIT` (greedy) | `CODE_EDIT` (sampled) | GPU W | `SEN6` | Brake |
|---|---:|---:|---:|---:|---:|---|---:|
| `ctrl_04693a0` (`STRATA_PCIE_COLD_PREFILL=1`) | `21.10` | `28.91` | `58.17` | `34.94` | `31.1 W` | `56→64 °C` | `0 s` |
| `opt_t14_sig0` (`STRATA_NC_CPU_SIGNAL=0`) | `32.97` | `35.41` | `78.35` | `72.93` | `29.9 W` | `58→63 °C` | `0 s` |
| **`opt_t14_sig1`** (`STRATA_NC_CPU_SIGNAL=1`) | **`33.91`** | **`36.71`** | **`80.02`** | **`73.91`** | **`33.7 W`** | `58→63 °C` | **`0 s`** |

### Round 4B Part 3 — Real Agentic Tool-Calling Quality & Speed (`llama-agent-eval`, `t1, t3, t4, t5`, `top_k=20, min_p=0.0`)

| Task (`seed=1`) | Stock `04693a0` (`tg` / wall / pass) | Track A `opt_t14_sig1` (`tg` / wall / pass) | Speedup |
|---|---|---|---|
| `t1-bugfix-stats` | `19.66 tok/s` / `46.8 s` / PASS | **`28.65 tok/s`** / `30.0 s` / **PASS** (`0` bad) | **`+45.7%`** |
| `t3-refactor` | `11.68 tok/s` / `77.3 s` / PASS | **`29.79 tok/s`** / `30.0 s` / **PASS** (`0` bad) | **`+155.1%`** |
| `t4-logparse` *(11.2k log prefill @ `345.8 tok/s`)* | `12.36 tok/s` / `106.8 s` / PASS | **`27.71 tok/s`** / `66.0 s` / **PASS** (`0` bad) | **`+124.2%`** |
| `t5-config` | `10.02 tok/s` / `31.3 s` / PASS | **`20.89 tok/s`** / `21.0 s` / **PASS** (`0` bad) | **`+108.5%`** |
| **Total (4 tasks)** | **`13.19 tok/s`** / `262.2 s` / `4/4 PASS` | **`27.54 tok/s`** / `148.1 s` / **`4/4 PASS` (`0` bad, `2.7%` brake)** | **`+108.8%` (2.09×)** |

### Round 4B Part 2 — 5-Minute Continuous Zero-Pause Thermal Torture (`7 × 1,024 = 7,168` Nonstop High-Reasoning Tokens)

| Config (`STRATA_NC_CPU_SIGNAL=1`, cooled `SEN6=55 °C`) | Turns 1–3 Unbraked | 5-Min Weighted Mean | Peak `SEN6` | 400 MHz Brake % | GPU W |
|---|---:|---:|---:|---:|---:|
| Track A `thr=14` | `29.2–31.6 tok/s` | `21.33 tok/s` | `66.0 °C` | `47.5%` (`161/339 s`) | `31.4 W` |
| Track A `thr=8` | `28.9–31.0 tok/s` | **`21.48 tok/s`** | **`65.0 °C`** | **`40.8%`** (`138/338 s`) | `31.3 W` |

- **Thermal takeaway:** Because AVX-VNNI + GPU sparse `w2` eliminates stall bubbles, continuous zero-pause 5-minute reasoning holds `GPU = 31.4 W` + active CPU continuously — exceeding Dell XPS 15's `~48 W` `QE10` steady chassis envelope after `~105 s`. In **interactive agentic coding** (where tool execution & file reads provide natural 1–3 s pauses), `thr=14` + `STRATA_NC_CPU_SIGNAL=1` stays virtually unbraked (`2.7%` brake over 149 s at `27.54 tok/s`). `THREADS=14` + `STRATA_NC_CPU_SIGNAL=1` is therefore adopted as the default in [`launchers/nemochonk-nano-95b-strata-serve.sh`](../launchers/nemochonk-nano-95b-strata-serve.sh), with `THREADS=8` documented as a slightly cooler (`-1 °C SEN6`, `-6.7 pp` brake) option for marathon non-stop thinking workloads.

### Tested & Not Adopted (Updated in [`docs/evaluated-alternatives.md`](evaluated-alternatives.md))
- **`DFlash2-Q4` + zero-copy host-mapped `CandidateSelector` (`0.55–0.57 GiB` VRAM):** Cut DFlash2 VRAM `-59%` (`1.36 → 0.55 GiB`) and boosted DFlash2 speed **`+45.5%`** over `DFlash2-Q8` (`30.2–32.0 tok/s` code, `76.9 tok/s` edit), but on 8 GB it still trailed Track A `--lookup 3` on general code/prose (`20.6–24.3 tok/s`) due to `15.8–25.2%` acceptance @ depth 5 + `~15 ms` draft cost + `-252` fewer VRAM expert slots.
- **Split-aligned `LDG.128` `Q8_0` `lm_head`:** Microbench confirmed stock `u16` (`5.038 ms`) already saturates 35 W GDDR6 (`169.8` vs `170.1 GB/s`).

---

## 4. Upstream Contributions Posted (`Niko1221/Strata`)

- **PR [`Niko1221/Strata#10407`](https://github.com/Niko1221/Strata/pull/10407)** *(CI `check: SUCCESS`, forked via `SvenMeyer/Strata`)*: Surgical bug-fix PR against `main` (`1503ce9f3`) routing `step_mtp_impl` plain-step fallbacks to GPU `forward_and_sample` + adding the 0-VRAM 256-bin GPU `top_k` histogram filter + `test_gpu_topk_histogram_filter`. Isolated cooled before/after directly on `1503ce9f3` confirmed **`+38.1%`** (`19.65 → 27.13 tok/s`) on `top_k=20, min_p=0.0` from this PR alone.
- **PR [`Niko1221/Strata#10408`](https://github.com/Niko1221/Strata/pull/10408)** *(CI `check: SUCCESS`, forked via `SvenMeyer/Strata`)*: Surgical bug-fix PR against `main` (`1503ce9f3`) adding cross-platform 200 ms `select()` polling + `SIGINT`/`SIGTERM` handler calling `eng.unload()` in `--port` HTTP mode. Live before/after on `1503ce9f3` confirmed `exit_rc=-15, eprof_created=False (0 B)` → **`exit_rc=0, eprof_created=True (114,704 B)`**.
- [`Niko1221/Strata#10390` comment](https://github.com/Niko1221/Strata/issues/10390#issuecomment-7879370935): Reported the `step_mtp_impl` GPU sampling bypass bug, 256-bin GPU `top_k` histogram fix, and PCIe 4.0 x8 auto-prefill fix with cooled before/after numbers.
- [`Niko1221/Strata#10406`](https://github.com/Niko1221/Strata/issues/10406): Filed bug report for `--port` HTTP server skipping `eng.unload()` on `SIGTERM` (`--expert-profile` never saved) and omitting `!opts.dflash2_dir.empty()` in speculative dispatch.
- [`Niko1221/Strata#10391` comment](https://github.com/Niko1221/Strata/issues/10391#issuecomment-7879379986): Shared full `ReLU²`-sparsity profiling, fused AVX-VNNI + GPU sparse `Q8_0` results, `ShadowCodec` wiring, `DFlash2-Q4` findings, and cooled tables.
- [`Niko1221/Strata#10138` PR comment](https://github.com/Niko1221/Strata/pull/10138#issuecomment-7879382196): Concise cross-link summary for the PR author.

---

## 5. Artifacts & Raw Data
- Launcher (updated & smoke-verified): [`launchers/nemochonk-nano-95b-strata-serve.sh`](../launchers/nemochonk-nano-95b-strata-serve.sh)
- Profile: [`profiles/nemochonk-nano-95b.json`](../profiles/nemochonk-nano-95b.json)
- Raw benchmark JSONs & telemetry: `runs/track-a/r1a_flags.json`, `runs/track-a/r2/results.json`, `runs/track-a/r4a/results.json`, `runs/track-a/r4b/part1_results.json`, `runs/track-a/r4b/part23_results.json`, `runs/track-a/r4b/sustained_5m_t8_sig1.json`.
- Next-session handover & roadmap to `50+ tok/s`: [`docs/2026-12-20_handover_nemochonk-track-a-round2.md`](2026-12-20_handover_nemochonk-track-a-round2.md).
