# MedGemma-2 26B-A4B Long-Context TG Optimization on PolyStrata (RTX 4070 Laptop 8 GB `sm_89`)

- **Date:** 2027-01-02
- **Model:** `unsloth/medgemma-2-26B-A4B-it-GGUF` (`UD-Q4_K_XL`, `17.01 GB`, `arch=gemma4`, 30 MoE layers × 128 experts, top-8, `n_embd=2816`, `n_ff_exp=704`, 5 global K=V `dim=512` layers + 25 SWA-1024 `dim=256` layers) + `mtp-gemma-4-26B-A4B-it-Q8_0.gguf` drafter (`--leviathan`) + `mmproj-F16.gguf` elastic GPU vision
- **Engine Branch:** `SvenMeyer/PolyStrata` local branch `feat/sm89-8g-medgemma2-longctx` (off `37cb87b`) in `~/DEV/AI/engines/PolyStrata`
- **Hardware:** Dell XPS 15 9530 · Intel Core i7-13700H (6P/12t + 8E = 20 logical CPUs, `avx_vnni`) · 125.5 GiB DDR5 · NVIDIA RTX 4070 Laptop **8 GB** (`sm_89`, 36 SMs, 35 W steady TDP / ~39.5 W `performance` profile / ~43 W burst, 256 GB/s GDDR6, PCIe 4.0 x8 `12.7 GB/s`, **`gpu_unlock` verified active on `0000:01:00.0`**)
- **House Controls:** `--kv int8` (64k context) + Flash Attention ON · **Zero quality loss** (kept `UD-Q4_K_XL`, rejected all lossy quants & pruning flags) · Per-turn cooldown (`SEN6 <= 54 °C`, `CPU <= 60 °C`) + 1 Hz GPU W / `SEN6` / VRAM / brake telemetry.

---

## 1. Executive Summary

Starting from the `37cb87b` baseline where MedGemma-2 26B-A4B dropped from **`57.0–58.3 t/s`** (short) down to **`29.4–33.0 t/s`** at 56k context on 8 GB VRAM, we profiled the exact GPU/CPU phase bottlenecks and engineered a **100% lossless** end-to-end optimization stack (long-context Q8 Flash-Decode kernels for `dim=512` & `dim=256`, native `Q5_1`+`GeGLU` GPU grouped MoE, AVX-VNNI `Q5_1`/`Q8_0` CPU kernels, `Gemma4` GPU doorbell + whole-pass CUDA Graphs + `bell_early_ring()` overlap, unified twin-buffer VRAM reclaim, and a dedicated 25-feature `sm89-8g-linux-partial` autotune tier).

### Headline Speedups (Zero Quality Loss · `8/8` 56k Needle Recall · `0` VRAM Guard Events)

| Context & Mode | Pre-session `37cb87b` (34.5 W) | `orig_rollback` Steady (`33.5–34.8 W`) | **`final_opt` Stock Steady (`33.5–34.7 W`, auto `sm89-8g-linux-partial`, `--mtp-window 5`)** | Speedup vs Rollback / Pre-opt | **`final_opt` + `POWERCAP=1` (`--profile performance --epp performance`, `~39.4 W`)** |
|---|---:|---:|---:|---:|---:|
| Short DKA (Greedy) | `57.0–58.3` | `59.0` | **`63.6 t/s`** | `1.08×` / `1.10×` | **`75.5 t/s`** (`1.28×`) |
| Short DOAC (Greedy) | `57.0–58.3` | `59.4` | **`63.5 t/s`** | `1.07×` / `1.10×` | **`76.0 t/s`** (`1.28×`) |
| 11k Research (Greedy) | `~51–53` | `52.2` | **`63.3 t/s`** | `1.21×` | **`71.1 t/s`** (`1.36×`) |
| 28k Research (Greedy) | `43.0` | `43.6` | **`55.5 t/s`** *(up to `60.3`)* | `1.27×` / `1.29×` | **`65.5 t/s`** (`1.50×`) |
| **56k Clinical Needle (Greedy)** | **`29.4–33.0`** | **`33.1`** | **`57.3 t/s`** (`56.3 / 58.2`) | **`1.73×`** / **`1.74–1.95×`** | **`59.9–60.6 t/s`** (**`1.83×` / `~2.0×`**) |
| Short DKA / DOAC (Studio 1.0) | `53.5` | `56.7 / 50.6` | **`61.1 / 60.6 t/s`** | `1.08–1.20×` / `1.14×` | **`66.0 / 60.5 t/s`** |
| 11k Research (Studio 1.0) | `50.7` | `49.9` | **`64.9 t/s`** | `1.30×` / `1.28×` | **`65.0 t/s`** |
| 28k Research (Studio 1.0) | `~40–41` | `41.6` | **`56.4 t/s`** *(up to `60.4`)* | `1.35×` | **`66.0 t/s`** *(cooled `longonly`)* |
| **56k Clinical Needle (Studio 1.0)** | **`~30–33`** | **`37.7`** | **`67.4 t/s`** (`66.6 / 68.1`, wall **`68.2 t/s`**) | **`1.79×`** / **`~2.1×`** | **`69.6 t/s`** (wall **`70.6 t/s`**, `0 s` brakes) |
| Cached GPU Experts @ 56k | `~890` (`arena=2,626 MiB`) | `890–891` (`15–18` VRAM guards) | **`1,007`** (**`+117` experts**, **`0` VRAM guards**, `179 MiB` free) | **`+117` slots** | **`1,006`** (**`0` VRAM guards**) |

> **Result vs `llama.cpp b13604` (`~18–20 t/s` @ 56k):** **`~3.0×–3.4×` faster** at 56k context with identical `UD-Q4_K_XL` weights and `int8` KV cache.

---

## 2. Engineering Stack Implemented (`~/DEV/AI/engines/PolyStrata`)

All changes live cleanly on `feat/sm89-8g-medgemma2-longctx` (`18` modified files + `4` new files, zero temporary overrides, atomic rollback via `STRATA_CUDA_AUTOTUNE=0` and per-kernel env switches):

1. **SM80+ Split-K Flash-Decode Q8_0 Attention (`dim=512, per=8` — 5 global layers + 1 MTP global layer):**
   - Added [attn_flash_dec512_q8.hpp](file:///home/sum/DEV/AI/engines/PolyStrata/engine/src/poly/attn_flash_dec512_q8.hpp) & [attn_flash_dec512_q8.cuh](file:///home/sum/DEV/AI/engines/PolyStrata/engine/src/poly/attn_flash_dec512_q8.cuh); wired in [kernels.hpp](file:///home/sum/DEV/AI/engines/PolyStrata/engine/include/strata/poly/kernels.hpp), [kernels.cu](file:///home/sum/DEV/AI/engines/PolyStrata/engine/src/poly/kernels.cu), and [engine.cpp](file:///home/sum/DEV/AI/engines/PolyStrata/engine/src/poly/engine.cpp).
   - Uses `cp.async.ca` raw `int8+scale` Q8_0 tiles with FP32 MMA accumulation, 8-warp path for `rows <= 2` (`0.652 ms` @ 56k, `188.6 GB/s`) and parallel `QGROUPS=2,3 × 4 D-slices` (`46.8 KiB <= 48 KiB` static SMEM, `0` spills) for `rows = 3..6`:
     - `56,532` keys, `rows=5`: **`8.488 → 1.213 ms` (`7.00×`)**
     - `56,532` keys, `rows=6` (`--mtp-window 5`): **`9.721 → 1.031–1.221 ms` (`7.92–7.96×`)**
   - **Unit test (`test_flash_dec512_q8`):** **13/13 PASS** incl. CUDA Graph capture; max FP64 error `7.7e-4` (**8× more accurate** than legacy `6.3e-3`).

2. **SM80+ Ring-Aware Flash-Decode Q8_0 Attention (`dim=256, per=2` — 25 SWA-1024 layers + 3 MTP SWA layers):**
   - Added [attn_flash_dec256_q8.cuh](file:///home/sum/DEV/AI/engines/PolyStrata/engine/src/poly/attn_flash_dec256_q8.cuh).
   - **Unit test (`test_flash_dec256_q8`):** **7/7 PASS** across wrapped ring boundaries + CUDA Graph capture; `164–165 GB/s` (`0.1128 → 0.0571 ms`, **`1.98×`**), max FP64 error `2.7e-3` (**15× more accurate** than legacy `4.1e-2`).

3. **Native `Q5_1` (`d_type=7`) + `GeGLU` GPU Grouped Fused MoE:**
   - Updated [moe_grouped.hpp](file:///home/sum/DEV/AI/engines/PolyStrata/engine/src/poly/moe_grouped.hpp), [moe_grouped_kernels.cuh](file:///home/sum/DEV/AI/engines/PolyStrata/engine/src/poly/moe_grouped_kernels.cuh), [moe_grouped.cu](file:///home/sum/DEV/AI/engines/PolyStrata/engine/src/poly/moe_grouped.cu), `moe_grouped_kquant.cu`, `moe_grouped_iq2.cu`, `moe_grouped_iq13.cu`, and `engine.cpp` (`!gelu_` gate lifted, `Split<7>` decodes 5-bit `Q5_1` weights once across all grouped tokens, `TD == 7 || TD == 8` batch weight reuse in `poly_down_lds_kernel`).
   - **Unit test (`test_moe_q5_1_geglu`):** **PASS (0 fails)**, **0-ULP bit-exact** (`max_abs=0.00e+00`, `rel_l2=0.00e+00`), **`1.61–1.80×`** faster at `n_tok=5..6`, CUDA Graph capture verified.

4. **CPU AVX-VNNI / AVX2 `Q5_1` `dot_x4` + 6-Row `dot_rows` & AVX-VNNI `Q8_0` `dot_x4`:**
   - Added [x86_q5_1_ext.inc](file:///home/sum/DEV/AI/engines/PolyStrata/engine/src/quant/x86/x86_q5_1_ext.inc); wired in [dot_avxvnni.cpp](file:///home/sum/DEV/AI/engines/PolyStrata/engine/src/quant/x86/dot_avxvnni.cpp), [dot_avx2.cpp](file:///home/sum/DEV/AI/engines/PolyStrata/engine/src/quant/x86/dot_avx2.cpp), `registry.hpp`, `dispatch.cpp`, and `cpu_x4_test.cpp`.
   - Drives cold-DRAM CPU experts to **`78–80 us/exp`** (`3.72 MB / 78 us ≈ 47.7 GB/s`, ~90% of dual-channel DDR5-4800 ceiling).
   - **Unit test (`cpu_x4_test`):** **0-ULP bit-exact PASS** (`q5_1 x4`: `0/1792`, `q8_0 x4`: `0/1792`, `q5_1 1..8 rows`: `0/6912`, `9` types end-to-end `cpu_iq8` PASS).

5. **`Gemma4` GPU Doorbell + Whole-Pass CUDA Graphs + `bell_early_ring()` + VRAM Reclaim + Fusions:**
   - Updated [gemma4.hpp](file:///home/sum/DEV/AI/engines/PolyStrata/engine/src/poly/gemma4.hpp) & [gemma4.cpp](file:///home/sum/DEV/AI/engines/PolyStrata/engine/src/poly/gemma4.cpp):
     - Enabled `bells()`, `bell_optin()`, `bell_early_ring()` (overlapping CPU cold experts with `Gemma4::moe_shared()` dense MLP!), `card_route_supported()`, `router_rows_to_host()` skip under `bell_`/`whole_rec_`, and vision-safe `can_record()` image guard (gated by `STRATA_GEMMA4_BELL`, default ON on CUDA).
     - Unified `Gemma4::on_end_read()` twin KV buffer reclaim (`224 MiB`) into `Engine::end_read()`'s single `grow_cache()` pass + added `gemma4` to `STRATA_POLY_DENSE_TC_KEEP` (`13.1 MiB`), raising 56k cached GPU experts from **`890 → 1,007` (`+117` experts)** with **`0` VRAM guard events**.
     - Fused `wk+wv` into `lin_pair` across all 25 SWA layers, fused `rms_norm + Q8_1` via `q8_` in `Gemma4::mlp()`, and fused `draft_step()` (`native_add_rms_norm_q8_1` + `lin_pair(ffn_gate, ffn_up)` → **`455.8 tok/s`** draft speed).

6. **Dedicated `sm89-8g-linux-partial` Autotune Tier:**
   - Added `is_cuda_sm89_8g_linux_hw()`, `is_cuda_sm89_8g_linux_partial_tier()`, and `is_cuda_sm89_8g_linux_early()` in [cuda_hw_topo.hpp](file:///home/sum/DEV/AI/engines/PolyStrata/engine/src/poly/cuda_hw_topo.hpp) with **25 verified lossless flags** (zero manual env vars needed at runtime; atomic `STRATA_CUDA_AUTOTUNE=0` rollback) and full unit test coverage (`test_sm89_8g_linux_partial_graduation` in [cuda_hw_topo_test.cpp](file:///home/sum/DEV/AI/engines/PolyStrata/engine/src/poly/cuda_hw_topo_test.cpp), **PASS**).

---

## 3. Optimization Progression & Key Ablations (Steady ~34.5 W)

| Stage / Experiment | Run Directory | Short G | 11k Studio | 28k G | **56k G** (`ms/step`) | Notes |
|---|---|---:|---:|---:|---:|---|
| Baseline (`37cb87b`, `--mtp-window 4`) | handover / `final-abba-clean` | `57.0–59.0` | `49.9–50.7` | `43.0–43.6` | **`29.4–33.1`** | Legacy `attend_int8` (`8.5–9.7 ms`/layer), `15–18` VRAM guards, `890` slots |
| + Flash-Decode Q8 (`dim=512` & `256`) + `--mtp-window 5` | `medgemma2-longctx-track1a-batch2` | `63.0` | `58.4` | `54.1` | **`52.6`** | `QGROUPS=3` fills 100% of `rows=6` tile (`1.03 ms` vs `1.21 ms` @ `rows=5`) |
| + Wave 1 (`Q5_1+GeGLU` GPU MoE + AVX-VNNI `Q5_1`/`Q8_0` + twin reclaim + `draft_step`) | `medgemma2-longctx-wave1-q51-moe-draft` | `63.4` | `62.4–70.8` | `57.6–58.1` | **`55.6`** | `arena` jumped `2,754 → 3,048 MiB`; `draft` hit `387.6 tok/s` |
| + Wave 2 `Gemma4` Doorbell (`bell_on` vs `bell_off`) | `medgemma2-longctx-wave2-bell-tier-ablation` | `65.8` | `62.4` | `58.2` (`51.15`) | `54.3` (`65.94`) | `-9.7%` 28k `ms/step`, **`0` VRAM guards** (`13 → 0`), `178 MiB` free |
| Wave 2 `cg_smemx` (`wide_mmvq_cg_smemx`) | `medgemma2-longctx-wave2-bell-tier-ablation` | `64.4` | `62.8` | **`60.8`** (`50.43`) | `56.4` (`60.52`) | **Winner** — `-8.2%` 56k `ms/step` |
| Wave 2 `bell_swap` (`bell_fast + direct_bulk_swap + bulk_pin_hot_rank + spin_backoff`) | `medgemma2-longctx-wave2-bell-tier-ablation` | `65.8` | `64.3` | `58.0` (`50.73`) | **`57.6`** (`63.04`) | **Winner** — highest single-lever 56k TG |
| Wave 2 `wide_tiled` (`wide_fast_n32 + cuda_moe_tiled`) | `medgemma2-longctx-wave2-bell-tier-ablation` | **`66.6`** | **`70.0`** | `58.4` (`52.19`) | `55.2` (**`60.23`**) | **Winner** — lowest 56k `ms/step`, `1.0000` bit-identical parity |
| Wave 2 `prefill_ada` (`pipe64 + moe_kquant_tc + q8_prefill_grp=256`) | `medgemma2-longctx-wave2-bell-tier-ablation` | `65.9` | `65.3` | `60.4` (`51.69`) | `56.3` (`63.15`) | **Winner** — highest steady PP (`1215` / `848`); dropped `f32_small_tf32` |
| Wave 2 `cuda_hybrid_cold` *(rejected)* | `medgemma2-longctx-wave2-bell-tier-ablation` | `61.0` | `61.8` | `53.4` (`56.73`) | `49.0` (`70.13`) | **Rejected (-6% to -11%)**: AVX-VNNI CPU (`78 us`) beats PCIe x8 pull (`299 us`) |
| Wave 2 `--mtp-window 6` *(rejected)* | `medgemma2-longctx-wave2-bell-tier-ablation` | `66.5` | `60.6` | `57.2` (`53.92`) | `56.0` (`64.39`) | **Rejected**: 0 acc gain (`370` vs `371`), 2× KV scan tiles, `2 s` brakes |
| Wave 3 Stacked Winners (`stack_burst` / `stack_base`, steady 34.5 W) | `medgemma2-longctx-wave3-stack-tune` | `64.2` | `68.2` | `61.3` (`51.95`) | **`57.2–58.1`** (`61.31`) | **Graduated into `sm89-8g-linux-partial`** |
| Wave 3 `--threads 18` / `gpu_topk+fast_topp+prearm` / `cuda_moe_agg` *(rejected)* | `medgemma2-longctx-wave3-stack-tune` | `61.9–65.8` | `62.4–68.2` | `57.0–61.3` | `50.0 / 54.1 / 53.6` | **All rejected** (slower `ms/step` and/or extra brakes) |

---

## 4. Hardware Power Envelope A/B (`xps15-powercap`, `longonly` Suite)

Tested on the finalized zero-env-var `sm89-8g-linux-partial` binary (`--mtp-window 5`):

| Power Arm | Settings | GPU `W_act` | 28k G PP / TG | 28k S TG | **56k G PP / TG** | **56k S PP / TG** | 56k Brakes |
|---|---|---:|---:|---:|---:|---:|---:|
| `stock_power` | `balanced` (stock) | `34.3 W` | `1,226 / 56.0` | `68.4` | `1,030 / 55.1` | `1,011 / 61.7` | `0 s / 1 s` |
| **`perf_only`** *(winner)* | `--profile performance --epp performance` | **`39.4 W`** | **`1,340 / 63.3`** | `66.0` | **`1,124 / 60.6`** (**+10.0%**) | **`1,108 / 69.6`** (**+12.8%**) | **`0 s / 0 s`** |
| `perf_pl30` *(rejected)* | `+ --vram-clk 8001 --cpu-pl1 30 --cpu-pl2 42` | `39.4→35.7 W` | `1,334 / 66.8` | `64.2` | `1,130 / 61.0` | `871 / 69.5` | `1 s / 21 s` |
| `launcher_pc` *(old preset, replaced)* | `--gpu-clk 1200 --vram-clk 7001 --cpu-pl1 18 --cpu-pl2 28` | `34.3 W` | `1,223 / 55.3` | `58.5` | `1,088 / 51.3` (**-6.9%**) | `1,082 / 55.3` (**-10.4%**) | `0 s / 1 s` |

Updated `POWERCAP=1` in [medgemma2-26b-polystrata-serve.sh](file:///home/sum/DEV/AI/local-llm-bench/launchers/medgemma2-26b-polystrata-serve.sh) to `--profile performance --epp performance` (100% stock clocks and stock thermal protection).

---

## 5. Final Per-Turn-Cooled 2-Pass Reversed ABBA (`final-abba-clean`, Stock `balanced`)

Run directory: [runs/medgemma2-longctx-final-abba-clean](file:///home/sum/DEV/AI/local-llm-bench/runs/medgemma2-longctx-final-abba-clean) · Pre-cooled to `SEN6 <= 52 °C`, cooled to `SEN6 <= 54 °C / CPU <= 60 °C` before every 28k and 55k turn (`--cool-between-long`). Pass order: `p0_orig_rollback → p0_final_opt → p1_final_opt → p1_orig_rollback`.

*(Note: `p0_orig_rollback` received a 41–44 W cold-start Dynamic Boost advantage on turns 1–8 after the 180 s pre-cool, whereas `p1_orig_rollback` and both `final_opt` passes ran at matched steady `33.1–34.8 W`. Both raw 2-pass ABBA means and power-matched steady-state ratios are reported below.)*

| Case | Mode | `orig_rollback` p0 (`W`) | `orig_rollback` p1 (`W`) | `final_opt` p0 (`W`) | `final_opt` p1 (`W`) | `final_opt` Mean | Steady Speedup (`34 W`) | Raw ABBA Speedup | 56k Needle |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| `short_dka` | Greedy | `67.0` (`44.5 W`) | `59.0` (`34.8 W`) | `64.2` (`34.6 W`) | `63.0` (`34.7 W`) | **`63.60 t/s`** | **`1.08×`** | `1.01×` | — |
| `short_doac` | Greedy | `68.8` (`43.1 W`) | `59.4` (`34.8 W`) | `60.5` (`34.6 W`) | `66.5` (`34.7 W`) | **`63.50 t/s`** | **`1.07×`** | `0.99×` | — |
| `ctx_11k` | Greedy | `53.9` (`42.9 W`) | `52.2` (`34.0 W`) | `61.0` (`33.8 W`) | `65.5` (`33.7 W`) | **`63.25 t/s`** | **`1.21×`** | `1.19×` | — |
| `ctx_28k` | Greedy | `48.7` (`42.6 W`) | `43.6` (`33.5 W`) | `57.5` (`33.1 W`) | `53.5` (`33.1 W`) | **`55.50 t/s`** | **`1.27×`** | `1.20×` | — |
| **`ctx_55k`** | **Greedy** | `36.6` (`42.7 W`) | `33.1` (`33.7 W`) | `56.3` (`33.9 W`) | `58.2` (`33.9 W`) | **`57.25 t/s`** | **`1.73×`** | **`1.64×`** | **`8/8` (4/4)** |
| `short_dka` | Studio | `67.6` (`41.4 W`) | `56.7` (`34.1 W`) | `59.3` (`34.0 W`) | `62.8` (`33.8 W`) | **`61.05 t/s`** | **`1.08×`** | `0.98×` | — |
| `short_doac` | Studio | `65.0` (`41.1 W`) | `50.6` (`34.5 W`) | `64.1` (`34.5 W`) | `57.0` (`34.4 W`) | **`60.55 t/s`** | **`1.20×`** | `1.05×` | — |
| `ctx_11k` | Studio | `55.5` (`42.0 W`) | `49.9` (`34.2 W`) | `64.7` (`34.0 W`) | `65.1` (`34.1 W`) | **`64.90 t/s`** | **`1.30×`** | `1.23×` | — |
| `ctx_28k` | Studio | `43.3` (`33.6 W`) | `39.9` (`33.9 W`) | `55.5` (`33.6 W`) | `57.2` (`33.5 W`) | **`56.35 t/s`** | **`1.35×`** | **`1.35×`** | — |
| **`ctx_55k`** | **Studio** | `36.1` (`33.8 W`) | `39.3` (`33.9 W`) | `66.6` (`33.8 W`) | `68.1` (`34.0 W`) | **`67.35 t/s`** | **`1.79×`** | **`1.79×`** | **`8/8` (4/4)** |

- **VRAM stability:** `final_opt` maintained **`1,007` cached GPU experts**, `VRAM_max = 7,681 MiB`, `free_min = 179 MiB`, and **`0` VRAM pressure guard events** on both passes (vs `orig_rollback`: `890–891` slots, `7,743 MiB` peak, **`15` & `18` VRAM guard events**).
- **Thermal headroom:** In uncooled 10-turn stress (`final-abba-full`), `final_opt` completed all `10/10` turns with **`0 s` brakes** (`SEN6max = 62 °C`), whereas `orig_rollback` tripped Dell's 19 W GPU latch (`SEN6 = 63 °C`, `93–95 s` GPU brake) on both passes.

---

## 6. Quality, Vision & Unit-Test Verification (100% PASS)

1. **56k Clinical Needle Recall (`Vignette C-003` & `C-012`):** **`8/8` exact values** across all 8 passes of `final-abba-clean` (Greedy & Studio), plus `ratio = 0.9216` greedy text match vs `orig_rollback` at 56k (`0.8594` on `short_dka`).
2. **Multi-Turn Follow-Ups (`logit_bias: {"1": -10}`):** **`12/12` non-empty** clinical responses across 6 × 2-turn Greedy & Studio conversations.
3. **Elastic GPU Vision OCR ([synthetic_dka_lab.png](file:///home/sum/DEV/AI/local-llm-bench/runs/medgemma2-longctx-vision-20270102/synthetic_dka_lab.png)):** **`11/11` exact lab recall** (`Na 131`, `K 5.4`, `Cl 98`, `HCO3 14`, `Glucose 482`, `Cr 1.85`, `eGFR 39`, `BHB 5.2`, `pH 7.18`, `HbA1c 10.4`, `AG 19 + DKA`), **`0 MiB` residual `strata-vision` VRAM** after encode (`Gemma4::can_record()` image guard verified).
4. **C++/CUDA Unit Tests (5/5 PASS):**
   - `cuda_hw_topo_test`: **PASS** (incl. `test_sm89_8g_linux_partial_graduation` positive/negative/rollback checks)
   - `cpu_x4_test`: **PASS** (`0-ULP` bit-exact `Q5_1` & `Q8_0` AVX-VNNI/AVX2)
   - `test_moe_q5_1_geglu`: **PASS (0 fails)** (`0-ULP` bit-exact `Q4_K`/`Q5_1` + `GeGLU` + CUDA Graph)
   - `test_flash_dec512_q8`: **13/13 PASS** (FP64 err `7.7e-4` + CUDA Graph)
   - `test_flash_dec256_q8`: **7/7 PASS** (wrapped ring + CUDA Graph)
5. **PolyStrata Python Server Tests:** **53/53 OK** (`serve/test_logit_bias.py`, `serve/test_gemma.py`, `serve/test_model_card_sampling.py`).
