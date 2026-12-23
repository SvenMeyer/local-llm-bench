# Handover & Benchmark Report: Strata `v0.2.39` / `v0.2.40` (Qwen4-35B-A3B & NemoChonk-Nano-95B)

**Date:** 2026-12-23 16:35 AEDT (`2026-12-23T05:35Z`)
**Hardware:** Dell XPS 15 9530 · Intel Core i7-13700H (6P+8E, `avx2 fma f16c bmi2 avx_vnni`) · 125 GiB DDR5 · NVIDIA RTX 4070 Laptop GPU 8 GB (`sm_89`, 35 W TDP, PCIe Gen4 x8 `12.6–12.7 GB/s`, `gpu_unlock` active for `0000:01:00.0`).
**Installed Strata CLI:** `0.2.40` (Control `0.1.92`, `strata-engine 0.1.91` [`flash_next`], `strata-q4-lite 0.1.89` [stale in upstream feed, `#11057`], `strata-nemochonk 0.1.91` downloaded to `~/DEV/AI/engines/strata-nemochonk-official-0.1.91/`).
**Upstream `Niko1221/Strata:main` HEAD:** `715c2c3b1` (`v0.2.40`; 1-commit catalog bump over `v0.2.39` `4258c7b21`, identical `0.1.91` engine binaries).

---

## 1. Upstream PR & Issue Status (`@SvenMeyer` on `Niko1221/Strata`)

### Active Open PRs (All `MERGEABLE`, `check:SUCCESS`)

| PR | Area / Branch | Summary & `v0.2.40` Status |
|---|---|---|
| **[#11104](https://github.com/Niko1221/Strata/pull/11104)** *(NEW)* | `core` (`SvenMeyer:fix/cpu-moe-pool-mid-pcie-ratio`, `d4b357825`) | Fixes **[#11103](https://github.com/Niko1221/Strata/issues/11103)** (`v0.2.39` commit `b16be0cb3` regression). Changes `10–20 GB/s` branch in `CpuMoeMissPool::on_window()` (`engine/src/core/cpu_moe_pool.cpp:286`) from `link_gbs >= cpu_gbs` to `link_gbs >= 1.50 * cpu_gbs` + unit test #12. Preserves `#10761` (`13.5 / 6.8 = 1.99 >= 1.50`) while restoring out-of-the-box decode **`66.8 → 73.0 t/s` (`+9.3%`)** and 5.3K PP **`1,580.1 → 1,617.5 tok/s` (`+2.4%`)** on PCIe Gen4 x8 (`12.7 GB/s`). |
| **[#10852](https://github.com/Niko1221/Strata/pull/10852)** | `q4_lite` / `generate` (`SvenMeyer:fix/q4-pcie-probe-aspm-wake`) | **Not in `v0.2.39`/`v0.2.40`**. Re-verified on `v0.2.40`: recovers `1.7–3.4 → 12.6–12.7 GB/s` H2D probe, lifts tuned `q4_lite` to **`88.8 t/s`** mean (`100.7 t/s` peak), and exposed `#11103` on stock mixed P+E workers. Comment updated with `v0.2.40` receipts & `#11103`/`#11104` cross-links. |
| **[#10604](https://github.com/Niko1221/Strata/pull/10604)** | `ncx` (`SvenMeyer:perf/ncx-avxvnni-sparse-mxfp4`) | **Not in `v0.2.39`/`v0.2.40`**. Cleanly `MERGEABLE` alongside new GSQ-RCO GGUF commits (`7e0888e1b`/`9b9342eb4`; neighboring `#10657` is now conflicting). Updated with `v0.2.40` (`ncx 0.1.91`) 2-pass cooled ABBA receipts: `spec2` **`32.40 → 39.50 t/s` (`+21.9%` vs official FP32)**, cutting `T1/T2/T3/T4` verify latency **`-11.0% / -9.4% / -11.3% / -13.3%`** vs `avx2q`. |

### Closed / Updated Today (2026-12-23)
- **[#10854](https://github.com/Niko1221/Strata/pull/10854) (`CLOSED`):** Exact same 1-line fix (`qsa_decode_attn.cu:2926`) landed in `v0.2.39` via `5b8c2188c` (`#10693`). Closed cleanly with thanks to `@Burntgogi`.
- **[#11057](https://github.com/Niko1221/Strata/issues/11057) (commented):** Confirmed `v0.2.40` feed sequence `166` still ships `strata-q4-lite 0.1.89` (from `v0.2.37`) across all platforms while `strata-engine 0.1.91` is compiled for `flash_next`.
- **[#11103](https://github.com/Niko1221/Strata/issues/11103) (`OPEN`):** New bug report for the `b16be0cb3` `1.00×` mid-PCIe `CpuMoeMissPool` regression, fixed by `#11104`.

---

## 2. Qwen4-35B-A3B (`GSQ-RCO IQ3_XXS`, 256K `int8` KV, DFlash-2, Control `0.1.92`)

All runs: 2-pass cooled reversed ABBA (`SEN6 <= 56 °C / CPU <= 62 °C` start, `0` braked requests across all 84 measured requests, `33.7–34.8 W`), raw logs in [`runs/qwen4-v0240-abba/`](../runs/qwen4-v0240-abba/) and [`runs/qwen4-v0240-fix150-abba/`](../runs/qwen4-v0240-fix150-abba/).

| Arm | Mean Decode (t/s) | Eng Mean (t/s) | 5.3K PP (tok/s) | VRAM Slots (Used/Free) | PCIe Probe | `CpuMoeMissPool` State |
|---|---:|---:|---:|---|---|---|
| `v0240-stock` (`0.1.92`, 0 env, `--prefill auto`) | 72.4 | 72.1 | **1,645.3** | 2,670 (7,226 / 635 MiB) | `1.7–3.4 GB/s` (ASPM bug) | `10.2 GB/s` (9w 5P+4E) → `pcie_frac 0.30` |
| `v0240-pr10852-stock` (`+ #10852`, 0 env) | 66.3 | 66.2 | 1,614.4 | 2,670 (7,226 / 635 MiB) | **`12.7 GB/s`** | `10.3 GB/s` (9w 5P+4E) → `pcie_frac 1.00` (`#11103`) |
| `v0240-pr10852+11104-stock` (`+ #10852 + #11104`, 0 env) | **73.0** | **72.8** | 1,617.5 | 2,670 (7,226 / 635 MiB) | **`12.6–12.7 GB/s`** | `10.3 GB/s` (9w 5P+4E) → `pcie_frac 0.60` |
| `v0240-pr10852-cli` (`+ #10852`, tuned CLI, 0 env) | 82.9 | 82.7 | 1,537.4 | 2,966 (7,542 / 319 MiB) | **`12.6–12.7 GB/s`** | P-cores (5w) → `pcie_frac 0.25` |
| `official-0189-tuned` (`0.1.89`, tuned CLI + 8 env) | 86.6 | 86.4 | 1,565.5 | 3,510 (7,550 / 311 MiB) | `1.7–3.4 GB/s` | Stuck at `pcie_frac 0.10` |
| **`v0240-pr10852-tuned` (`0.1.92 + #10852`, CLI + 8 env)** | **88.8** | **88.7** | 1,566.6 | **3,502** (7,542 / 319 MiB) | **`12.6 GB/s`** | **`23.2 GB/s` (5P)** → `pcie_frac 0.25–0.30` |

**Best Qwen4-35B-A3B config for RTX 4070 Mobile 8 GB + i7-13700H + 128 GB RAM (now default in [`launchers/qwen4-35b-strata-official-serve.sh`](../launchers/qwen4-35b-strata-official-serve.sh)):**
- **Binary:** `~/DEV/AI/engines/Strata-v0240-q4-pr10852/build-q4/strata-pr10852-fix150` (`v0.2.40` `q4_lite 0.1.92`, `sm_89` native + `#10852` + `#11104`) + Control `0.1.92`.
- **CLI flags:** `--prefill 4096 --kv-resident 16384 --vram-reserve-mib 160 --pool-affinity p-cores --pool-workers 5` (`--pool-affinity p-cores --pool-workers 5` alone raises CPU-miss throughput **2.25×** from `10.3 → 23.2 GB/s`!).
- **8 Env flags (still worth `+536` VRAM slots & `+5.9 t/s` on `v0.2.40`):** `STRATA_ROUTE_TAIL_SKIP=0 STRATA_NATIVE_DENSE_ARENA=1 STRATA_CUDA_STACK_BYTES=256 STRATA_HC_SOA128=1 STRATA_GDN_PIPE_T8=1 STRATA_KV_STREAM_FAST=1 STRATA_QSA_SPLIT_ATTN=2 STRATA_PROMPT_ATTN_P2=3`.
- **Result:** **88.8 t/s mean** (`100.7 t/s` peak agent / `100.0 t/s` peak prose), `1,567 tok/s` 5.3K prefill, `3,502` VRAM slots, 256K `int8` KV, `0/12` braked.

---

## 3. NemoChonk-Nano-95B-A7B (`ncx 0.1.91` vs `v0.2.40 + #10604` vs `Strata-track-a`)

2-pass cooled reversed ABBA on `Compact.strata` + `DMTP5.strata` (`--ctx 131072 --kv q8_0`, `SEN6 55–56 → 58–61 °C`, `0s` CPU brake), raw logs in [`runs/ncx-v0240-abba/`](../runs/ncx-v0240-abba/):

| Arm | `bench` 1K / 4K PP (tok/s) | `bench` Plain TG 128t | `spec2` Plain / Spec (t/s) | `T1` / `T2` / `T3` / `T4` (ms) |
|---|---:|---:|---:|---|
| `official-0191-fp32` (`INT8=0`) | 379.4 / 877.3 | 31.14 | 30.30 / 32.40 | 37.4 / 52.6 / 68.2 / 96.5 |
| `v0240-fp32` (`sm_89`, `INT8=0`) | 378.3 / 878.7 | 31.59 | 31.15 / 32.55 | 36.6 / 48.3 / 79.4 / 82.2 |
| `v0240-avx2q` (`INT8=1, ISA=avx2`) | 378.6 / 879.9 | 33.38 | 34.10 / 39.30 | 32.7 / 43.6 / 65.7 / 80.0 |
| **`v0240-pr10604-vnni` (`INT8=1`, `#10604`)** | **378.8 / 879.0** | **33.73 (+8.3%)** | **34.50 / 39.50 (+21.9%)** | **29.1 / 39.5 / 58.3 / 69.4** |

**Best NemoChonk-Nano-95B configs for our hardware:**
1. **Highest coding quality (`UD-Q4_K_XL` GGUF, `17/20 PASS` PatchEval):** Keep [`launchers/nemochonk-nano-95b-strata-serve.sh`](../launchers/nemochonk-nano-95b-strata-serve.sh) (updated to Control `0.1.92`, `Strata-track-a/build/strata-nemochonk`, `44.9 t/s` code / `70.1 t/s` edit, `38.8 t/s` PatchEval-sampled). Note: `ncx 0.1.91` added cleanroom GGUF support for **ISTA-DASLab GSQ-RCO single-file IQ*/Q4_K GGUFs**, not multi-shard Unsloth `UD-Q4_K_XL` (`MXFP4` + `Q6_K`).
2. **Official `.strata` pack (`Compact.strata` + `DMTP5.strata`, Vision + elastic 128K `q8_0` KV):** Use `~/DEV/AI/engines/Strata-v0240-ncx-pr10604/build-ncx/ncx` with `--ctx 131072 --kv q8_0` + `NCX_CPU_INT8=1` (`39.5 t/s` spec2, `+21.9%` over official `0.1.91` FP32, `879 tok/s` 4K PP).

---

## 4. Active Engine Directories (`~/DEV/AI/engines/`)

- `Strata` (`origin/main` = `v0.2.40` `715c2c3b1`)
- `Strata-v0240-q4-pr10852` (`build-q4/strata-pr10852-fix150` [active Qwen4 daily driver], `strata-pr10852`, `strata-stock`)
- `Strata-v0240-ncx-pr10604` (`build-ncx/ncx`, `build-ncx/ncx_cpu_expert_test`)
- `Strata-v0240-fix-cpupool` (branch `fix/cpu-moe-pool-mid-pcie-ratio` for `#11104`)
- `strata-nemochonk-official-0.1.91` (official `v0.2.39`/`v0.2.40` CUDA 13 binary)
- `Strata-v0237-ncx-avxvnni` & `Strata-v0238-pcie-probe` (worktrees for `#10604` & `#10852` branches)
- `Strata-track-a` & `Strata-nemochonk` (`UD-Q4_K_XL` GGUF daily driver)
