# Handover & Benchmark Report: Strata `v0.2.41` (`engine 0.1.93`) — Qwen4-35B-A3B & NemoChonk-Nano-95B

- **Date:** 2026-12-24 16:45 AEDT (`2026-12-24T05:45Z`)
- **Hardware:** Dell XPS 15 9530 · Intel Core i7-13700H (6P+8E, `avx2 fma f16c bmi2 avx_vnni`) · 125 GiB DDR5 · NVIDIA RTX 4070 Laptop GPU 8 GB (`sm_89`, 35 W TDP, PCIe Gen4 x8 `12.7–12.8 GB/s`)
- **Kernel GPU Unlock:** Verified active (`gpu_unlock` loaded, `/sys/module/gpu_unlock/parameters/targets` = `0000:01:00.0`)
- **Installed Strata CLI & Official Engines:** Strata `0.2.41` · Control `0.1.93` · `strata-engine 0.1.93` (`flash_next`) · `strata-q4-lite 0.1.93` (bumped from stale `0.1.89`, closing `#11057`!) · `strata-nemochonk 0.1.93` (downloaded to `~/DEV/AI/engines/strata-nemochonk-official-0.1.93/`)
- **Upstream `Niko1221/Strata:main` HEAD:** `b931c3063` (`v0.2.41`, 80 commits over `v0.2.40` `715c2c3b1`; 9 commits in `q4lite/core/kernels/program`, 11 commits in `nemochonk`)
- **Controls:** 8-bit (`int8` / `q8_0`) KV cache + Flash Attention ON; stock power limits for apples-to-apples ABBA comparisons; mandatory cooldown to `SEN6 <= 56 °C` and `CPU <= 62 °C` before every run; `0` braked requests across all 48 Qwen4 requests and `0 s` CPU brake across `#10604` `ncx` runs.
- **High-Level HTML Report:** [`docs/2026-12-24_benchmark_strata-v0241.html`](2026-12-24_benchmark_strata-v0241.html)

---

## Executive Verdict

`Strata v0.2.41` (`engine 0.1.93`) is a **milestone release** for our RTX 4070 Laptop 8 GB + i7-13700H workstation with **zero regressions**:

1. **Three of our four upstream PRs (`#10852`, `#11104`, `#11117`) merged and shipped live in official `strata-q4-lite 0.1.93`** (which finally bumped off stale `0.1.89`).
2. **Qwen4-35B-A3B out-of-the-box decode jumped `+13.5%` (`72.4 → 82.2 t/s`)** and 5.3K prefill rose **`+3.2%` (`1,645.3 → 1,697.6 tok/s`)** with `0` env vars: `#10852` wakes the PCIe link cleanly to `12.7–12.8 GB/s` on 8/8 runs, `#11117` boosts the default 10-worker mixed P+E CPU-miss pool **2.53× (`10.3 → 25.9–26.1 GB/s`)**, and `#11104` prevents the `1.00` collapse so `pcie_frac` lands directly on `0.25`.
3. **Official prebuilt `strata-q4-lite 0.1.93` now replaces our custom source build for Qwen4-35B-A3B:** hits **`86.7 t/s`** mean tuned (`88.8 t/s` pass 1, `1,564.5 tok/s` 5.3K PP) with **`3,510` VRAM expert slots** (`+8` more than our `sm_89` source build) and lets us drop the now-redundant `STRATA_L3_PF=0` env var.
4. **NemoChonk-Nano-95B (`ncx 0.1.93`):** Cleanly gains GDP halo fixes (`abc8b28ae`, `#11047`), async H2D race fix (`#10476`), and opt-in lossless `temp > 0` speculative decoding (`#11111`, `NCX_SPEC_SAMPLED=1`). Our sole remaining open PR **`#10604`** (`AVX-VNNI` + sparse MXFP4 CPU experts) cherry-picks cleanly onto `v0.2.41` (`MERGEABLE`, `check:SUCCESS`), passes `ncx_cpu_expert_test` and cleanroom checks, and lifts `spec2` **`+26.5%` (`33.05 → 41.80 t/s`)** over official `0.1.93` FP32 and **`+5.0%` over `avx2q` (`39.80 → 41.80 t/s`)** with disjoint pass ranges and **`-6.0%` verify latency/cycle**.

---

## 1. Upstream PR & Issue Audit (`@SvenMeyer` on `Niko1221/Strata`)

### Merged in `v0.2.41` (`strata-q4-lite 0.1.93`)
| PR / Issue | Commit | Status & Action Taken |
|---|---|---|
| **[#10852](https://github.com/Niko1221/Strata/pull/10852)** | `e93a95ef5` | **MERGED** — PCIe ASPM Gen1/Gen2 wake-up in `probe_pcie_h2d_gbps`. Verified `12.7–12.8 GB/s` on 8/8 `v0.2.41` runs. |
| **[#11104](https://github.com/Niko1221/Strata/pull/11104)** / **[#11103](https://github.com/Niko1221/Strata/issues/11103)** | `974e0ff52` | **MERGED / CLOSED** — Fixed mid-PCIe (`10–20 GB/s`) `CpuMoeMissPool` `1.50×` threshold. Replied to `@Niko1221` and `@pjsgsy` (who posted an independent RTX 3060 + i7-8700 confirmation) with our `v0.2.41` verification showing `pcie_frac` auto-landing on `0.25`. |
| **[#11117](https://github.com/Niko1221/Strata/pull/11117)** | `c88f6a47c` | **MERGED** — Auto-disables `STRATA_L3_PF` static row slices on mixed hybrid P+E CPU pools. Verified **2.53×** stock CPU-miss pool jump (`10.3 → 26.1 GB/s`). |
| **[#11057](https://github.com/Niko1221/Strata/issues/11057)** | Feed #167 | **CLOSED** — `strata-q4-lite` bumped from `0.1.89` → **`0.1.93`** in the official update feed. |

### Remaining Open PR (1)
| PR | Branch | Status & Action Taken |
|---|---|---|
| **[#10604](https://github.com/Niko1221/Strata/pull/10604)** | `SvenMeyer:perf/ncx-avxvnni-sparse-mxfp4` | **OPEN** (`MERGEABLE`, `check:SUCCESS`, `0` maintainer comments; neighboring `#10657` still open). Cherry-picked cleanly onto `v0.2.41`, passed `ncx_cpu_expert_test` (`RESULT: PASS`) + `check_no_ggml` / `check_no_mmq` / zero new `check_isa_guard` violations. Posted `v0.2.41` 2-pass cooled ABBA receipt (`+26.5%` vs official FP32, `+5.0%` vs `avx2q`). |

*Note on `v0.2.41` bugs:* **Zero regressions or new bugs found** on Qwen4-35B-A3B or NemoChonk-Nano-95B; no new upstream bug reports needed.

---

## 2. Suite 1 — Qwen4-35B-A3B (`GSQ-RCO IQ3_XXS`, 256K `int8` KV, DFlash-2, Control `0.1.93`)

Raw artifacts: [`runs/qwen4-v0.2.41-abba/summary.json`](../runs/qwen4-v0.2.41-abba/summary.json). All runs: 2-pass cooled reversed ABBA (`SEN6 54–55 → 60–61 °C`, `34.2–34.8 W`, `0/48` braked requests, stock power limits).

| Arm (`v0.2.41` vs `v0.2.40` reference) | Mean Decode (t/s) | Eng Mean (t/s) | 5.3K PP (tok/s) | VRAM Slots (Used / Free) | PCIe Probe | `CpuMoeMissPool` State |
|---|---:|---:|---:|---|---|---|
| *`v0.2.40-stock` (prev ref, 0 env)* | *72.4* | *72.1* | *1,645.3* | *2,670 (7,226 / 635 MiB)* | *`1.7–3.4 GB/s`* | *`10.2 GB/s` (9w) → `pcie_frac 0.30`* |
| **`v0.2.41-stock` (`sm_89`, 0 env, `--prefill auto`)** | **82.2 (+13.5%)** | **82.0** | **1,697.6 (+3.2%)** | 2,670 (7,226 / 635 MiB) | **`12.7 GB/s`** | **`25.9–26.1 GB/s` (10w)** → `pcie_frac 0.25` |
| **`v0.2.41-cli` (`sm_89`, 0 env, tuned CLI)** | **87.0 (+4.9%)** | **86.9** | 1,531.2 | 2,966 (7,542 / 319 MiB) | **`12.7–12.8 GB/s`** | `6w` P-core → `pcie_frac 0.25` |
| `v0.2.41-tuned` (`sm_89`, CLI + 8 env) | 84.6 *(p1 86.7 / peak 100.8)* | 84.6 | 1,559.8 | 3,502 (7,542 / 319 MiB) | **`12.7–12.8 GB/s`** | `23.2 GB/s` (6w) → `pcie_frac 0.25–0.30` |
| **`official-tuned` (`0.1.93`, CLI + 8 env)** | **86.7** *(p1 88.8 / p2 84.1)* | **86.5** | **1,564.5** | **3,510 (7,550 / 311 MiB)** | **`12.8 GB/s`** | `23.0–23.2 GB/s` (6w) → `pcie_frac 0.25–0.30` |

**Key Takeaways:**
- **`#11117` transforms stock performance:** The default 10-worker mixed P+E CPU-miss pool (`25.9–26.1 GB/s`, `45–46 us/expert`) is now **faster** than P-core-pinned 5-worker pooling (`23.1 GB/s`, `51 us/expert`), while keeping `--prefill auto` at `1,698 tok/s`!
- **Official `strata-q4-lite 0.1.93` wins for production:** Matches our custom `sm_89` source build while giving `+8` extra VRAM slots (`3,510` vs `3,502`) and zero local build maintenance. Updated [`launchers/qwen4-35b-strata-official-serve.sh`](../launchers/qwen4-35b-strata-official-serve.sh) to official `0.1.93` + Control `0.1.93` without `--pool-affinity` and without redundant `STRATA_L3_PF=0` (smoke verified: `3,504` slots, `12.7 GB/s` PCIe probe, `workers=10`, `391` answer).

---

## 3. Suite 2 — NemoChonk-Nano-95B (`ncx 0.1.93` vs `v0.2.41 + #10604`)

Raw artifacts: [`runs/ncx-v0.2.41-abba/summary_bench.json`](../runs/ncx-v0.2.41-abba/summary_bench.json) and [`runs/ncx-v0.2.41-abba/summary_spec2.json`](../runs/ncx-v0.2.41-abba/summary_spec2.json). All runs: `Compact.strata` + `DMTP5.strata`, 128K `--kv q8_0`, `7.43 GiB` VRAM (`257–281 MiB` min free), `SEN6 55 → 57–60 °C`, `0 s` CPU brake on `#10604`.

| Arm (`v0.2.41` / `ncx 0.1.93`, 2-pass ABBA) | `bench` 1K / 4K PP (tok/s) | `bench` Plain TG 128t | `spec2` Plain / Spec (t/s) | `spec2` Verify (ms/cyc) | `T1` / `T2` / `T3` / `T4` (ms) |
|---|---:|---:|---:|---:|---|
| `official-0.1.93-fp32` (`INT8=0`) | 355.1* / 876.5 | 30.43 | 30.25 / 33.05 | 47.85 | 36.7 / 48.6 / 71.2 / 93.1 |
| `v0.2.41-fp32` (`sm_89`, `INT8=0`) | 380.5 / 871.6 | 31.96 | 31.25 / 33.90 | 46.07 | 32.9 / 53.6 / 75.9 / 95.2 |
| `v0.2.41-avx2q` (`INT8=1, ISA=avx2`) | 380.4 / 874.2 | 33.95 | 34.25 / 39.80 *(40.7 / 38.9)* | 40.94 | 30.1 / 39.4 / 59.0 / 69.6 |
| **`v0.2.41-pr10604-vnni` (`INT8=1`, `#10604`)** | **381.6 / 870.2** | **34.06 (+11.9%)** | **34.55 / 41.80 (+26.5%)** *(41.6 / 42.0)* | **38.47 (-6.0% vs avx2q)** | **29.3 / 37.9 / 58.7 / 71.8** |

*\*`official-fp32` p1 1K PP was `329.9` on cold first launch vs `380.4` on p2.*

**Isolated `ncx_cpu_expert_test` (`RESULT: PASS` on `v0.2.41 + #10604`):**
- `1T batch-all`: `avxvnniq` `2,928 exp/s` vs `avx2q` `2,766` (`+5.9%`) vs `avx2` `1,668` (`+75.5%`); `lat-n1`: `0.342 ms` vs `0.389 ms` (`-12.1%`).
- `8T batch-all`: `avxvnniq` `14,544 exp/s` (`34.21 GB/s`) vs `avx2q` `13,695` (`+6.2%`) vs `avx2` `9,723` (`+49.6%`); `MX4/MX4`: `11,613` vs `10,323` (`+12.5%`).
- `14T batch-all`: `avxvnniq` `17,979 exp/s` (`42.29 GB/s`) vs `avx2q` `17,558` (`+2.4%`) vs `avx2` `11,544` (`+55.7%`).

**New `v0.2.41` `ncx` capability to note:** Commit `dd7ea3e1a` (`#11111`) added opt-in lossless `temp > 0` speculative decoding via Target Direct Sample (`NCX_SPEC_SAMPLED=1`), worth evaluating when using `.strata` packs with sampled coding agents. For maximum coding accuracy (`17/20 → 18/20` PatchEval with `POWERCAP=1`), our `UD-Q4_K_XL` GGUF stack (`Strata-track-a/build/strata-nemochonk` + Control `0.1.93`) remains #1.

---

## 4. Launcher Updates & Smoke Verification

All three launchers were updated to Control `0.1.93` (and official `0.1.93` engines where applicable) and verified cleanly with GPU left idle (`38 MiB` used / `7,823 MiB` free) and stock power restored (`PL1=115 W`, `balanced`):

- [`launchers/qwen4-35b-strata-official-serve.sh`](../launchers/qwen4-35b-strata-official-serve.sh): Switched default `EXE` to official `strata-q4-lite 0.1.93`, `SRV` to Control `0.1.93`, removed redundant `STRATA_L3_PF=0`. Verified both stock (`391`, `3,504` slots, `12.7 GB/s` PCIe, `workers=10`) and `POWERCAP=1` (`391`, `PL1=18/PL2=28 W`, `1200/7001 MHz`, `uuid=INVALID`, clean `stop` reset).
- [`launchers/nemochonk-nano-95b-strata-serve.sh`](../launchers/nemochonk-nano-95b-strata-serve.sh): Updated `SRV` to Control `0.1.93`. Verified `POWERCAP=1` (`391`, `thr=14`, `PL1=19/PL2=28 W`, `1050/7001 MHz`, `uuid=INVALID`, `253 MiB` free VRAM, clean `stop` reset).
- [`launchers/qwen38-flash-next-strata-serve.sh`](../launchers/qwen38-flash-next-strata-serve.sh): Updated `EXE` and `SRV` to official `engine/0.1.93` + Control `0.1.93`.

### Active `v0.2.41` Engine Directories (`~/DEV/AI/engines/`)
- `Strata` (`main` = `v0.2.41` `b931c3063`)
- `Strata-v0241-ncx-pr10604` (`build-ncx/ncx`, `build-ncx/ncx_cpu_expert_test` — best `.strata` `ncx` binary, `41.80 t/s` spec2)
- `Strata-v0241-q4` (`build-q4/strata` — native `sm_89` fallback for `q4_lite`)
- `strata-nemochonk-official-0.1.93` (official `v0.2.41` CUDA 13 binary)
- `Strata-track-a` (`UD-Q4_K_XL` GGUF daily driver)
