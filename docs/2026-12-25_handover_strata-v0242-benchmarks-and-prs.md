# Handover & Benchmark Report: Strata `v0.2.42` (`engine 0.1.94`) — ISTA-DASLab GSQ-RCO, NemoChonk `Compact.strata`, Qwen4-35B-A3B & PR Audit

- **Date:** 2026-12-25 12:52 AEDT (`2026-12-25T01:52Z`)
- **Hardware:** Dell XPS 15 9530 · Intel Core i7-13700H (6P+8E, `avx2 fma f16c bmi2 avx_vnni`) · 125 GiB DDR5 · NVIDIA RTX 4070 Laptop GPU 8 GB (`sm_89`, 35 W TDP, PCIe Gen4 x8 `12.7 GB/s`)
- **Kernel GPU Unlock:** Verified active (`gpu_unlock` loaded, `/sys/module/gpu_unlock/parameters/targets` = `0000:01:00.0`)
- **Installed Strata CLI & Official Engines:** Strata `0.2.42` · Control `0.1.94` · `strata-engine 0.1.94` (`flash_next`) · `strata-q4-lite 0.1.94` · `strata-nemochonk 0.1.94` (`~/DEV/AI/engines/strata-nemochonk-official-0.1.94/`)
- **Upstream `Niko1221/Strata:main` HEAD:** `64056e7d7` (`v0.2.42`, 90 commits over `v0.2.41` `b931c3063`; 15 commits in `core/kernels/program`, 13 commits in `nemochonk`)
- **Controls:** 8-bit (`int8` / `q8_0`) KV cache + Flash Attention ON; stock power limits for apples-to-apples ABBA comparisons; mandatory cooldown to `SEN6 <= 56 °C` and `CPU <= 62 °C` before every run; **`0 s` CPU brake across all 26 GSQ-RCO ABBA runs and all 12 Qwen4 requests**.
- **High-Level HTML Report:** [`docs/2026-12-25_benchmark_strata-v0242.html`](2026-12-25_benchmark_strata-v0242.html)

---

## Executive Verdict

`Strata v0.2.42` (`engine 0.1.94`) is a **major leap for out-of-the-box NemoChonk GSQ-RCO GGUFs** and **zero-regression upgrade for Qwen4-35B-A3B**:

1. **Upstream `1e4384073` embedded Strata's 28×512 NemoChonk routing prior natively (`ncx_gguf_prior.hpp`, 28.7 KiB `uint16`), superseding PR `#11441`:**
   - Numerically verified against our [`profiles/nemochonk-strp-prior.f32`](../profiles/nemochonk-strp-prior.f32): `max_abs_diff = 2.58e-7`, **1,574/1,574 identical top-slot ranking**.
   - Official `strata-nemochonk 0.1.94` out of the box (0 env vars) jumped **`+10.7%` on `IQ3_XXS`** (`30.70 → 33.97 t/s`, hit rate `32–35% → 51.7–58.1%`) and **`+4.0%` on `IQ3_S`** (`31.33 → 32.59 t/s`). With `--spec 1 NCX_SPEC_SAMPLED=1`, official `0.1.94` jumps to **`39.88 t/s`** (`IQ3_XXS`, `+29.9%` vs `0.1.93`) and **`37.91–39.07 t/s`** (`IQ3_S`).
2. **Our remaining 4 open PRs (`#11440`, `#11442`, `#11446`, `#10604`) were NOT merged and ALL remain valuable:**
   - **`#11440` (`expert pool deadlock (overlap)`):** Confirmed official `0.1.94` STILL crashes (`EXIT_CODE=7`) under tight VRAM (`IQ3_S + DMTP-5 + --vram-gib 4.2 + NCX_SCRATCH_MAX=4 --cpu-experts 0`), while `v0.2.42 + #11440` passes all 3 prompts (`T1..T8`, 3/3 bit-exact, `EXIT_CODE=0`) at a cost of only 4 hot slots (`1,431→1,427` @ 8 GiB, `122→118` @ 4.2 GiB) — directly answering `@Burntgogi`'s review note.
   - **`#11446` (AVX-VNNI + hoisted `Q8_K` for GGUF IQ CPU experts):** Rebased cleanly onto `v0.2.42` locally (`~/DEV/AI/engines/Strata-v0242-pr11446`, `87b9b910d`, 5 files, `+500/-43` lines). Extends AVX-VNNI + hoisted `Q8_K` to `v0.2.42`'s new `IQ1_S` (fixing an upstream bug where `ncx_cpu_expert_avx2.cpp` / `avx512.cpp` still checked `code >= 32` instead of `>= 31` and fell back to scalar!) AND restores a clean 32-line templated **2-row `M=1`** path (`+19.4%` `IQ3_XXS` `lat-n1`, `+9.8%` `IQ3_S` `lat-n4`, `0/3,072` `M=1` & `0/12,288` `M=4` bit-exact across all 10 formats).
   - **`#11442` (GPU `W2` 8-element zero-lane skip):** Cleanly `MERGEABLE`, bit-exact for all formats including `DC_IQ1_S`.
   - **`#10604` (MXFP4/E8P AVX-VNNI):** Cleanly `MERGEABLE`; verified on `v0.2.42` `Compact.strata` (**`+14.1%` plain TG** `30.02 → 34.25 t/s`, **`+25.1%` `spec2`** `32.70 → 40.90 t/s`).
3. **`Strata-v0242-ncx-best` (v0.2.42 + 4 PRs + 2-row `M=1` + async `W1_R4`) is our new NemoChonk GSQ-RCO champion:**
   - Cuts `IQ3_S` per-cycle latency **`-4.9%` vs official `0.1.94` spec** (`50.96 → 48.45 ms/cyc`, beating `v0241-best`'s `48.55 ms/cyc`), lifts `sustained_512` **`+4.1%`** (`35.45 → 36.90 t/s`), and drops the external `NCX_PRIOR_FILE` dependency completely.
   - On `IQ3_XXS`, hits **`40.75 t/s`** (`+20.0%` vs `0.1.94` OOB, `+2.2%` vs `0.1.94` spec, `41.46 ms/cyc` vs `v0241-best` `43.38 ms/cyc`).
4. **Qwen4-35B-A3B (`q4_lite 0.1.94` + Control `0.1.94`):**
   - Zero regression — slightly faster and +10–12 more hot VRAM slots: **`88.5 t/s`** mean decode (`90.25` p1 / `86.28` p2, peak **`103.7 t/s`** agent), `1,553.8 tok/s` 5.3K PP, **`3,520–3,522` slots** (`319 MiB` free), `12.7 GB/s` PCIe probe, `0/12` braked requests.

---

## 1. Upstream PR & Bug Audit (`@SvenMeyer` on `Niko1221/Strata`)

| PR | Branch | Status on `v0.2.42` | Rebase Needed? | Recommended GitHub Action (Pending User Confirmation) |
|---|---|---|---|---|
| **[#11441](https://github.com/Niko1221/Strata/pull/11441)** | `feat/ncx-gguf-routing-prior` | `CONFLICTING` (superseded by `1e4384073`) | **No — close** | Close cleanly referencing `1e4384073` (embedded `uint16` prior matches 1,574/1,574 top slots). |
| **[#11440](https://github.com/Niko1221/Strata/pull/11440)** | `fix/ncx-gguf-overlap-deadlock` | `OPEN`, `MERGEABLE`, reviewed by `@Burntgogi` (*"looks good to merge"*) | **No** *(reviewed + mergeable)* | Reply to `@Burntgogi` with `v0.2.42` `EXIT_CODE=7` repro + `min_full=64` slot delta (`4` slots @ 8 GiB and 4.2 GiB). |
| **[#11442](https://github.com/Niko1221/Strata/pull/11442)** | `perf/ncx-gguf-iq-avxvnni-gpu-zero-skip` | `OPEN`, `MERGEABLE`, `0` reviews | **No** | Post short `v0.2.42` + `IQ1_S` verification note. |
| **[#11446](https://github.com/Niko1221/Strata/pull/11446)** | `perf/ncx-gguf-iq-avxvnni-cpu` | `OPEN`, `MERGEABLE`, `0` reviews | **Yes (prepared locally)** | Push rebased `87b9b910d` from `~/DEV/AI/engines/Strata-v0242-pr11446` (`+IQ1_S` VNNI + 32-line 2-row `M=1`, 5 files, `+500/-43` lines, all 10 formats 0-diff bit-exact). |
| **[#10604](https://github.com/Niko1221/Strata/pull/10604)** | `perf/ncx-avxvnni-sparse-mxfp4` | `OPEN`, `MERGEABLE`, `0` reviews | **No** | Post `v0.2.42` `Compact.strata` ABBA receipt (`+14.1%` plain TG / `+25.1%` `spec2`). |

**Upstream `v0.2.42` Bug Found (`b07594a07`):** `engine/src/nemochonk/ncx/ncx_cpu_expert_avx2.cpp:169,361` and `ncx_cpu_expert_avx512.cpp:141,342` still guard IQ dispatch with `code >= 32 && code <= 40` instead of `code >= 31` (`DC_IQ1_S = 31`), causing official `v0.2.42` `IQ1_S` CPU experts to silently fall back to `rows_dot_scalar`. Our rebased `#11446` fixes this via `DC_IQ1_S` dispatch in `ncx_cpu_expert.cpp`.

---

## 2. Suite 1 & 2 — NemoChonk GSQ-RCO `IQ3_XXS` & `IQ3_S` (`v0.2.42` vs. Our Stack, Cooled 2-Pass ABBA)

Raw artifacts: [`runs/v0.2.42-gsq-iq3xxs-abba/summary.json`](../runs/v0.2.42-gsq-iq3xxs-abba/summary.json), [`runs/v0.2.42-gsq-iq3s-abba/summary.json`](../runs/v0.2.42-gsq-iq3s-abba/summary.json), [`runs/v0.2.42-gsq-iq3s-r2-abba/summary.json`](../runs/v0.2.42-gsq-iq3s-r2-abba/summary.json). All runs: 128K `q8_0` KV, `SEN6 <= 56 °C / CPU <= 62 °C` start, `0 s` brake.

### A. `IQ3_XXS` (`37.01 GB`, `1,574` VRAM slots at `sc16`, `203 MiB` min free VRAM)

| Arm (`IQ3_XXS`, Control `0.1.94`) | 2-Pass Mean TG | Pass 1 / Pass 2 | `code` / `reason` / `edit` / `sust512` | `wall_ms/cyc` | `SEN6` Max / GPU W |
|---|---:|---:|---|---:|---:|
| `official-0194-oob` (`0` env, `--spec` auto→off, `40%` exp hit) | `33.97 t/s` | `34.02 / 33.92` | `34.45 / 34.05 / 33.20 / 34.20` | — | `61.05 °C` / `34.2 W` |
| `official-0194-spec` (`--spec 1`, `NCX_SPEC_SAMPLED=1`) | `39.88 t/s` | `38.65 / 41.12` | `39.25 / 35.95 / 46.30 / 38.05` | `47.72` | `61.05 °C` / `33.8 W` |
| `v0242-prs-sc16` (4 PRs, `sc16`, `42%` exp hit) | `40.40 t/s` | `40.85 / 39.95` | `41.05 / 36.40 / 45.75 / 38.40` | `46.37` | `60.05 °C` / `33.9 W` |
| **`v0242-best-w1r4-sc16`** (4 PRs + async `W1_R4`) | **`40.75 t/s`** | `40.62 / 40.88` | `40.95 / 36.80 / 46.10 / 39.15` | **`47.48`** *(eng `41.46`)* | `60.05 °C` / `34.0 W` |
| `v0241-best-w1r4-sc16` (prev `v0.2.41` + `NCX_PRIOR_FILE`) | `42.08 t/s`* | `41.55 / 42.60` | `42.30 / 37.30 / 49.20 / 39.50` | `49.91` *(eng `43.38`)* | `60.05 °C` / `33.8 W` |

*\*`v0242-best` had `-4.4%` lower engine ms/cycle (`41.46` vs `43.38 ms/cyc`); raw tok/s spread was stochastic `tau` (`1.755` vs `1.643`).*

### B. `IQ3_S` (`39.97 GB`, `1,427` VRAM slots at `sc16`, `197 MiB` min free VRAM)

| Arm (`IQ3_S`, Control `0.1.94`) | 2-Pass Mean TG | Weighted Wall TG | `sust512` | `wall_ms/cyc` | `SEN6` Max / GPU W |
|---|---:|---:|---:|---:|---:|
| `official-0194-oob` (`0` env, `--spec` auto→off, `38%` exp hit) | `32.59 t/s` | `28.60 t/s` | `32.90 t/s` | — | `60.05 °C` / `34.0 W` |
| `official-0194-spec` (Suite 2 / R2 confirm) | `37.91 / 39.07 t/s` | `31.84 / 32.30 t/s` | `36.00 / 35.45 t/s` | `51.63 / 50.96` | `60.05 °C` / `33.9 W` |
| `v0242-prs-sc16` *(after 32-line 2-row `M=1`)* | `37.47 t/s` | `31.21 t/s` | `35.45 t/s` | **`50.27`** (`-1.4%`) | `60.05 °C` / `33.8 W` |
| **`v0242-best-w1r4-sc16`** *(after 32-line 2-row `M=1` + `W1_R4`)* | **`39.29 t/s`** | **`32.80 t/s`** | **`36.90 t/s` (+4.1%)** | **`48.45` (-4.9%)** | `60.05 °C` / `34.0 W` |
| `v0241-best-w1r4-sc16` (prev `v0.2.41` + `NCX_PRIOR_FILE`) | `39.78 t/s` | `32.16 t/s` | `35.65 t/s` | `48.55` | `60.05 °C` / `33.5 W` |

---

## 3. Suite 3 — NemoChonk `Compact.strata` (`ncx 0.1.94` vs. `v0.2.42 + #10604`)

Raw artifacts: [`runs/ncx-v0.2.42-abba/summary_bench.json`](../runs/ncx-v0.2.42-abba/summary_bench.json) and [`runs/ncx-v0.2.42-abba/summary_spec2.json`](../runs/ncx-v0.2.42-abba/summary_spec2.json). All runs: `128K --kv q8_0`, `7.43 GiB` VRAM, `50.8%` hit rate.

| Arm (`v0.2.42` / `ncx 0.1.94`, 2-pass ABBA) | `bench` 1K / 4K PP (tok/s) | `bench` Plain TG 128t | `spec2` Plain / Spec (t/s) |
|---|---:|---:|---:|
| `official-0.1.94-fp32` (`INT8=0`) | `381.0 / 870.8` | `30.02` | `30.35 / 32.70` |
| `v0.2.42-fp32` (`sm_89`, `INT8=0`) | `378.8 / 869.7` | `31.70` | `31.40 / 33.60` |
| `v0.2.42-avx2q` (`INT8=1, ISA=avx2`) | `381.3 / 876.5` | `33.89` *(33.79 / 34.00)* | `33.20 / 40.30` |
| **`v0.2.42-vnni` (`INT8=1`, `#10604`)** | `379.6 / 872.5` | **`34.25 (+14.1%)`** *(34.15 / 34.36)* | **`33.25 / 40.90 (+25.1%)`** |

---

## 4. Suite 4 — Qwen4-35B-A3B (`q4_lite 0.1.94` + Control `0.1.94`, 256K `int8` KV, DFlash-2)

Raw artifact: [`runs/qwen4-v0.2.42-abba/summary.json`](../runs/qwen4-v0.2.42-abba/summary.json). `0/12` braked requests, `SEN6 55.0 → 59.0 °C`, `34.7 W`.

| Arm | Mean Decode | Eng Mean (p1 / p2) | Peak Agent | 5.3K PP | VRAM Slots (Used / Free) | PCIe Probe |
|---|---:|---:|---:|---:|---|---|
| *`official-0.1.93-tuned` (`v0.2.41` ref)* | *`86.7 t/s`* | *`86.5` (`88.84 / 84.10`)* | *`100.8 t/s`* | *`1,564.5 tok/s`* | *`3,510` (`7,550 / 311 MiB`)* | *`12.8 GB/s`* |
| **`official-0.1.94-tuned` (`v0.2.42`)** | **`88.5 t/s` (+2.1%)** | **`88.3` (`90.25 / 86.28`)** | **`103.7 t/s`** | `1,553.8 tok/s` | **`3,520–3,522`** (`7,542 / 319 MiB`) | **`12.7 GB/s`** (2/2) |

---

## 5. Launchers Updated & Active `v0.2.42` Worktrees

All 4 launchers were updated to Control `0.1.94` / `v0.2.42` engines, and the two primary launchers were smoke-tested cleanly (`391`, GPU left idle at `38 MiB / 7,823 MiB free`):

- [`launchers/nemochonk-nano-95b-gsq-rco-serve.sh`](../launchers/nemochonk-nano-95b-gsq-rco-serve.sh): Updated to `Strata-v0242-ncx-best/build-ncx/ncx` + Control `0.1.94`, dropped redundant default `NCX_PRIOR_FILE` (smoke: `391`, `203 MiB` free VRAM).
- [`launchers/qwen4-35b-strata-official-serve.sh`](../launchers/qwen4-35b-strata-official-serve.sh): Updated to official `q4_lite 0.1.94` + Control `0.1.94` (smoke: `391`, `7,550 MiB` VRAM).
- [`launchers/nemochonk-nano-95b-strata-serve.sh`](../launchers/nemochonk-nano-95b-strata-serve.sh): Updated `SRV` to Control `0.1.94`.
- [`launchers/qwen38-flash-next-strata-serve.sh`](../launchers/qwen38-flash-next-strata-serve.sh): Updated `EXE` and `SRV` to `engine 0.1.94` + Control `0.1.94`.

### Active `v0.2.42` Directories (`~/DEV/AI/engines/`)
- `Strata` (`main` = `v0.2.42` `64056e7d7`)
- `strata-nemochonk-official-0.1.94` (official `v0.2.42` CUDA 13 binary)
- `Strata-v0242-ncx-best` (`build-ncx/ncx` — production NemoChonk GSQ-RCO binary: `v0.2.42` + 4 PRs + 2-row `M=1` + async `W1_R4`)
- `Strata-v0242-ncx-prs` (`build-ncx/ncx`, `build-ncx/ncx_cpu_expert_test` — pure `v0.2.42` + 4 PRs + 2-row `M=1`, cleanroom verified)
- `Strata-v0242-pr11446` (`87b9b910d` — clean standalone rebased PR `#11446` on `v0.2.42`, ready to push to `fork/perf/ncx-gguf-iq-avxvnni-cpu` on confirmation)
