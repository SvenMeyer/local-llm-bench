# Track A Round 2: `strata-nemochonk` GPU Sparse MXFP4, Lossless `DMTP5.strata`, `pi` v1.10.0 PatchEval, & `Compact.strata` Audit

**Date:** 2026-12-20  
**Hardware:** Dell XPS 15 9530 — RTX 4070 Laptop 8 GB (`sm_89`, 35 W steady TDP, `gpu_unlock` kernel `6.18.68-1-MANJARO` active on `0000:01:00.0` unlocking 2× FP16-accum Tensor Cores), Intel i7-13700H (6P+8E AVX-VNNI, no AVX-512), 125 GiB DDR5-4800. Ambient temperature during Round 5F–6A: **~25.5 °C** (~2 °C cooler than Round 1 baseline runs).  
**Engine worktree:** `~/DEV/AI/engines/Strata-track-a` (branch `track-a-opt`, based on PR `#10138` `5f988b2`). `check_isa_guard.py`: **0 violations** across 2,974 functions; `nc_unit_test`: **ALL PASS**.  
**Winning Model Stack (Stage 1 Lossless):** `NemoChonk-Nano-95B-A7B-Preview` `UD-Q4_K_XL` (53.38 GB native MXFP4 + Q8_0 dense) + official 1-layer **`NemoChonk-Nano-95B-A7B-DMTP5.strata`** (`1.08 GB`, SHA-256 `af6e0322...`).

---

## 1. Headline Wins (All Cooled `SEN6 <= 56 °C`, `q8_0` KV, Flash Attention ON)

| Benchmark | Pre-Track-A Baseline (`5f988b2` / `04693a0`) | Track A Round 1 (no MTP) | **Track A Round 2 Winner (`DMTP5 + GPU Sparse w2 + 529 slots`)** | Gain vs Baseline |
|---|---:|---:|---:|---:|
| **`CODE_NEW` (`temp=0`)** | `29.66 tok/s` | `36.80 tok/s` | **`44.88 tok/s`** | **`+51.3%`** |
| **`PROSE` (`temp=0`)** | `27.57 tok/s` | `31.02 tok/s` | **`34.45 tok/s`** | **`+25.0%`** |
| **`CODE_EDIT` (`temp=0`, verbatim)** | `29.74 tok/s` | `73.20 tok/s` | **`70.13 tok/s`** (exact SHA `adffff8818be`) | **`+135.8%`** |
| **PatchEval Sampled (`temp=1.0, min_p=0.005`)** | `28.91 tok/s` | `36.71 tok/s` | **`38.84 tok/s`** | **`+34.3%`** |
| **Sustained 4,500-tok `reasoning_effort=high`** | `11.6–12.7 tok/s` | — | **`23.36 tok/s`** (`thr=10`, `61 s` brake) | **`~1.9×`** |
| **Full `8/8` `llama-agent-eval.py`** | `8/8` (`0` bad, `12.52 t/s`, `54.0 min` wall) | `4/4` subset | **`8/8` (`0` bad, `18.98 t/s` weighted / `25.2 t/s` `t1..t6`, `17.5 min` wall, `42.2%` draft acc)** | **`3.09×` wall speedup** |
| **PatchEval (`BenchKit` + `pi` v1.10.0, `t7/t8/t9/t10`)** | `t8: 29.98`, `t9: 23.42`, `t7: 21.16` | — | **`4/4 PASS` (`145/145` clean `pi` tool calls, `0` errs): `t8: 33.98` (peak `47.3`), `t9: 29.34` (peak `50.3`), `t7: 23.59`, `t10 pypdf-3982: 20.06` (`PASS`)** | **`+11.5%` to `+25.3%`** |
| **Teacher-Forced KL vs Pure-FP32 (`NC_KL_DUMP`, 512 tok)** | `0.0000` (FP32 ref) | — | **`0.00121` mean KL (`0.000086` median), `100.0%` top-5, `0/291` high-conf (>90%) flips** | **Noise-floor lossless** |

Cumulative `UD-Q4_K_XL` PatchEval score across `t0..t10` is now **`10 / 11` (`90.9%`)**.

---

## 2. Engineering Changes in `Strata-track-a` (Round 2)

1. **GPU VRAM Routed MXFP4 `85.6%`-Sparse Column-Major `w2` (`STRATA_NC_GPU_MXFP4_SPARSE_W2`, default ON):**
   - Repacks VRAM routed MXFP4 `w2` slots to column-major block-32 `w2_col` (**0 extra VRAM**, `2,088,960 B` identical), handling both initial load (falling back to GPU repack when `pinned_mxfp4_no_host` is true) and async LRU promotions.
   - Zero-shared-memory, zero-`__syncthreads()` warp kernels (`k_mxfp4_w2_col_sparse_batched`, `k_mxfp4_w2_col_sparse_grouped`) using `__ballot_sync + __ffs + __shfl_sync` plus `k_mxfp4_w2_col_tc_grouped` for WMMA prefill.
   - Cold-DRAM microbenchmark (`20` experts = `84 MiB > 32 MiB L2`, `85.6%` sparse): **`8.42 ms → 4.38 ms` (`1.92×`, `cos=1.0000000`)**.
   - **Double win on 35 W laptop:** Cutting GDDR6 `w2` traffic prevented RTX 4070 Laptop `P3 (7001 MHz) → P4 (5501 MHz)` memory clock downclocking (`50–55 s` vs `23 s` at `7001 MHz` in R5C; `96.4%` at `7001 MHz` across 3.2-min R5F), delivering `+4.2%` to `+8.1%` real-world decode gains at `SEN6=55 °C`.
2. **Pure-FP32 CPU MXFP4 `w1` & `w2_col` AVX2 Optimizations:**
   - Bit-exact `e8m0_half_f32_avx2`, 2-way FMA chain in `nc_mxfp4_gemv_4rows_deint_f32_avx2_impl`, new `nc_mxfp4_row_multi_tok_deint_f32_avx2_impl` for `cnt > 1` verify, and first-lane direct store in `nc_mxfp4_w2_col_block_accum_avx2_impl` (removes `3 KiB` `memset` per block).
3. **`~240 MiB` Free VRAM Recovery (`448 → 529` Trunk Slots with `DMTP5.strata` Loaded):**
   - Skip `57 MiB` of unused K-quant MoE Q8 buffers (`d_moe_lat_q8 / d_moe_glat_q8 / d_moe_inter_q8`) on MXFP4 GGUFs (`KQ_exp = 0`).
   - Skip `126 MiB` of GPU `.strata` MoE scratch (`2× d_moe_inter` + `d_strata_inter_q8`) when pairing GGUF trunk with `STRATA_NC_MTP_VRAM_MIB=0` (running the tiny 1-layer 2-bit `DMTP5` MoE on CPU).
   - Distribute `STRATA_NC_OPT_BUDGET` integer-floor remainder slots (`~60–85 MiB`) across the hottest MoE layers.
4. **Zero-VRAM Prefix `lm_head` Shortlist for MTP/DFlash2 (`STRATA_NC_MTP_SHORT_VOCAB=65536`):**
   - Slices the first 65,536 rows of row-major `Q8_0` `output.weight` (**0 extra VRAM**, 100% lossless via full-vocab verify), cutting `DMTP5` draft `lm_head` from `5.03 ms → 1.25 ms` (**`-11.3 ms`** per 3-token draft step) and lifting `CODE_NEW` from `38.94 → 44.88 tok/s` (`+15.3%`).
5. **Four Upstream-Candidate Bugfixes:**
   - **OpenAI `timings` draft telemetry (`nc_http_server.hpp`):** Emits `draft_n`, `draft_n_accepted`, `lookup_drafted`, `lookup_accepted` (previously always `0` in `llama-agent-eval.py`).
   - **PCIe Gen1 ASPM cold-probe wakeup (`nc_engine.cu`):** Up to 4 probes with `15 ms` sleep retry when `cur < 10.0 GB/s` so laptop Gen1 ASPM wakeups don't falsely disable cold-expert GPU prefill (`4.1 → 12.7 GB/s`).
   - **GGUF trunk + `.strata` MTP VRAM double-spend OOM fix (`nc_engine.cu`):** Cleanly partitions `avail_b` between GGUF trunk and `.strata` MTP pools (`STRATA_NC_MTP_VRAM_MIB`).
   - **Stale `gpu_buckets`/`cpu_buckets` misaligned read (`pool + 0x91`) fix (`nc_engine.cu`):** Non-strata grouped MoE path left `gpu_buckets`/`cpu_buckets` dirty after GGUF Layer 39; `DMTP5.strata`'s `sparse_touch` skipped clearing them, causing `strata_slot_off[(size_t)-1]` to read the glibc chunk header (`0x91 = 145`) and crash `k_strata_moe_w1_grouped<4>` (while silently bleeding Layer 39 buckets into `DMTP5`). Clearing buckets on consumption eliminates both the crash and silent corruption (`compute-sanitizer` / 300-tok + full 8/8 agent + 4/4 PatchEval verified clean).

---

## 3. Key Experimental Tables

### A. Stage 1 Lossless Sweep (`runs/track-a/r5d` & `r5e`, `SEN6 = 52–55 °C`, `0 s` brake)

| Arm (`UD-Q4_K_XL + DMTP5.strata`, `--lookup 3`) | Trunk Slots | `CODE_NEW` | `PROSE` | `CODE_EDIT` | `PE` (`t=1.0`) | `CODE` Hit% |
|---|---:|---:|---:|---:|---:|---:|
| R5D `dmtp5_d3_full_mvdef` (before VRAM fix, ~52 MiB MTP VRAM) | 448+16 | `41.74` | `32.74` | `68.27` | `33.99` | `33.5%` |
| R5D `dmtp5_d3_full_mv0` (`MTP_VRAM=0`, full 262k) | 448 | `41.93` | `32.58` | `69.89` | `36.94` | `32.3%` |
| R5D `dmtp5_d5_full_mv0` (`d=5`, full 262k) | 448 | `36.79` | `33.36` | `65.02` | `33.00` | `31.1%` |
| R5D `dmtp5_d3_v32k_mv0` (`V32k`) | 448 | `41.46` | `34.33` | `66.19` | `36.45` | `32.2%` |
| R5D `dmtp5_d3_full_fp32` (`VNNI=0` pure-FP32) | 448 | `37.18` | `30.99` | `57.16` | `34.11` | `31.4%` |
| **R5E `d3_v64k_vram` (`d=3`, `V64k`, `MTP_VRAM=0`, `pcie=0`)** | **529** | **`44.88`** | **`34.45`** | **`70.13`** | **`38.84`** | **`35.6%`** |
| R5E `d2_v64k_pcie2` (`d=2`, `V64k`, `pcie=2`) | 529 | `43.28` | `34.13` | `70.10` | `37.93` | `34.1%` |
| R5E `d3_v64k_pcie2` (`d=3`, `V64k`, `pcie=2`) | 529 | `41.48` | `34.90` | `69.68` | `38.44` | `34.5%` |

### B. Exact Teacher-Forced KL Audit (`runs/track-a/kl/kl_results.json`, 512 code+prose tokens)

| Arm vs `ref_fp32_dense` (`VNNI=0`, `GPU_MXFP4_SPARSE_W2=0`) | `mean_kl` | `median_kl` | `p95_kl` | `top1` | `top5` | High-Conf (>90%) Flips |
|---|---:|---:|---:|---:|---:|---:|
| `fp32_gpu_sparse` (`VNNI=0`, `GPU_MXFP4_SPARSE_W2=1`) | `0.00110` | `0.000079` | `0.00587` | `99.02%` | `100.0%` | `0 / 291` (`0.00%`) |
| `vnni_gpu_sparse` (`VNNI=1`, `GPU_MXFP4_SPARSE_W2=1`) | `0.00121` | `0.000086` | `0.00553` | `98.83%` | `100.0%` | `0 / 291` (`0.00%`) |

### C. Stage 2 — Why `Compact.strata` (`35.53 GiB`) Lost `~2.0×` on This 8 GB AVX2 Laptop (`runs/track-a/r6a-compact`)

| Arm (`SEN6=55 °C` start) | Slots | `CODE_NEW` | `PROSE` | `CODE_EDIT` | `PE` | `LONG_4500` (`high`) | `CODE` Hit% | `EDIT` PP |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **`UD-Q4_K_XL + DMTP5` (`d3_v64k_vram`)** | **529** | **`44.88`** | **`34.45`** | **`70.13`** | **`38.84`** | **`23.36` (`61 s` brk)** | **`35.6%`** | `236.9` |
| `Compact.strata` (`no_mtp_lk3`, `thr=10`) | 590 | `24.12` | `24.34` | `31.54` | `23.44` | — | `5.7%` | **`429.3`** |
| `Compact.strata + DMTP5` (`d=3`, `Draft32K`, `thr=14`) | 523 | `24.42` | `22.53` | `31.75` | `19.86` | `11.66` (`191 s` brk, `t10`) | `5.6%` | `409.6` |

- `S2_E8P`'s `FWHT128` rotation destroys `85.6%` ReLU² `w2` sparsity and is compute-bound on AVX2 without AVX-512, whereas our fused ReLU²-sparse MXFP4 `w2_col` kernel reads nearly the same DDR5 bytes (`~1.8 MB` vs `1.72 MB`) with `35×` lower KL (`0.0012` vs `0.0418`) and `3×` less sustained CPU braking. Static `STRP` pinning on 8 GB VRAM (~3.5% slots) also scored only `5.6–12.9%` VRAM hits vs `35.6–44.2%` with dynamic LRU + `OPT_BUDGET`.

---

## 4. Production Launcher & Upstream PR Readiness

- Updated [`launchers/nemochonk-nano-95b-strata-serve.sh`](../launchers/nemochonk-nano-95b-strata-serve.sh) and [`profiles/nemochonk-nano-95b.json`](../profiles/nemochonk-nano-95b.json) to default to the verified Stage 1 lossless winner (`UD-Q4_K_XL + DMTP5.strata`, `MTP_VRAM=0`, `SHORT_VOCAB=65536`, `GPU_MXFP4_SPARSE_W2=1`, `--lookup 3`, `THREADS=10`).
- **Ready for upstream PRs on `Niko1221/Strata` (pending user confirmation):**
  1. CPU fused ReLU²-sparse MXFP4 `w2_col` + `OPT_BUDGET` (Round 1 + Round 2 FP32/remainder fixes)
  2. GPU VRAM routed MXFP4 ReLU²-sparse `w2_col` kernels (`STRATA_NC_GPU_MXFP4_SPARSE_W2`)
  3. GGUF trunk + `.strata` MTP fixes (VRAM budget partition, stale `gpu_buckets`/`cpu_buckets` `0x91` crash fix, `~240 MiB` scratch recovery, `STRATA_NC_MTP_SHORT_VOCAB`)
  4. OpenAI `timings` draft telemetry (`nc_http_server.hpp`) & PCIe Gen1 ASPM probe wakeup retry
