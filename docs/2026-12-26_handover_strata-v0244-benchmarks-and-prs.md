# Strata v0.2.44 Release Evaluation — Benchmarks, PR Audit & Next Actions (2026-12-26)

## 1. Release Preflight (`v0.2.42 → v0.2.44`, Feed seq `170`, Control `0.1.96`)

- **GPU unlock:** Active (`gpu_unlock` on `0000:01:00.0`).
- **Qwen4-35B-A3B (`q4_lite`):** **`0` commits** in `v0.2.42..v0.2.44` (`q4_lite` remains `0.1.94` from `v0.2.42`). Early-exit gate applied — skipped redundant Qwen4 build/bench.
- **NemoChonk-Nano-95B (`ncx`):** Bumped to **`0.1.96`** (`strata-nemochonk-official-0.1.96`), landing commit `0cf920432` (**P03, P06–P10, P13, P15, P17, P20, P22**):
  - **Shipped our PR `#11440`** (expert-pool deadlock flush fix — confirmed by `@Niko1221`).
  - P07 (no unused `super_T` hot-slot eviction), P09 (auto host-RAM conversation cache up to 8 GiB), P13 (pinned `h_lat`/`h_ycpu`, skip unused INT8 trunk workspace), P15 (layer-major server super-batches), P17 (aligned 16-bit IQ loads + 6-way fused GDP input kernel for all GGUF IQ codecs), P20 (parallel 128-thread IQ verify grouping + `NcxBatchSampler`), P22 (`O(1)` bucketed `VictimLru`).

## 2. Cooled 2-Pass Reversed ABBA Benchmark (`GSQ-RCO IQ3_XXS`, `128K q8_0` KV, Flash Attention ON)

Run directory: `runs/ncx-v0244-iq3xxs-abba/` (`SEN6 <= 56 °C`, `CPU <= 62 °C` cooldown before every arm pass; `10` CPU threads, `DMTP-5`, `NCX_TMAX=64`, greedy 4-prompt suite + `PP1k`/`PP5k`):

| Arm (`IQ3_XXS`) | Pass 1 TG (`GPU W`) | Pass 2 TG (`34 W` steady) | ABBA Mean TG | `ms/cyc` | `tau` | Hot Slots | `PP1k` | `PP5k` (`4,804` tok) | `PP5k` PCIe | Brake |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`v0242_best`** (`ncx-best` + `#11636`) | `43.05` (`37.2 W`) | `43.00` (`34.2 W`) | `43.02 t/s` | `39.59` | `1.699` | `1,682` | `490.4` | **`741.4 t/s`** (`833.7`/`649.1`) | **`22.27 GiB` (`10,471` copies)** | `2 s` |
| **`v0244_official`** (`0.1.96` stock + `SPEC_SAMPLED=1`) | `47.52` (`39.0 W` boost) | `40.35` (`34.0 W`) | `43.94 t/s` (`+2.1%`) | `38.08` | `1.632` | `1,660` | `479.8` | `554.5 t/s` (`555.1`/`553.8`) | `28.25 GiB` (`13,259` copies) | `0 s` |
| **`v0244_patched`** (`v0.2.44` + `#10604`/`#11442`/`#11446`/`#11608` + IQ group + 2-row `M=1`) | **`45.52`** (`33.9 W`) | **`44.05`** (`33.9 W`) | **`44.78 t/s`** (**`+4.1%` vs `v0242`**, **`+11.0%` vs `v0244_official` @ 34 W**) | `39.11` | `1.748` | `1,660` | `446.2` | `558.7 t/s` (`561.6`/`555.7`) | `28.25 GiB` (`13,259` copies) | `2 s` |

### Key Findings

1. **`v0.2.44` + our patches is the new decode champion:** At matched steady 34 W GPU power, `v0244_patched` hits **`44.78 tok/s`** (peak `50.5 t/s`), **`+11.0%`** faster than `v0.2.44` official (`40.35 t/s` @ 34 W, which runs `avx2` without AVX-VNNI/hoisted Q8_K/W1_R4/GPU W2 zero-skip) and **`+4.1%`** faster than our previous overnight `v0242_best` (`43.02 t/s`).
2. **PR `#11636` is NOT superseded by `v0.2.44` P15 — it still beats `v0.2.44` by `+33.7%` on `PP5k`!**
   - `v0.2.44`'s `prefill_super_chunks` (`super 4802, S=2`, `4096 + 706`) still uploaded **`28.25 GiB` (`13,259` expert copies)** in `8.39 s` (`554.5 tok/s`).
   - `#11636` (`super 4802, S=1`, single `4,802`-token pass) uploaded **`22.27 GiB` (`10,471` copies = `-21.2%` PCIe traffic)** in `5.63 s` (`741.4 tok/s`, **`+33.7%`** faster) using slightly *less* borrowed VRAM (`1.14 GiB` / `573` slots vs `1.16 GiB` / `583` slots)!
   - `#11636` cherry-picked cleanly onto `Strata-v0244-ncx-best` (`a52a267c6`) with zero conflicts.
3. **Cold-boot PCIe ASPM sleep bug also hits `ncx`:** `v0244_official_p1` probed `host link 6.5 GB/s` on cold boot vs `12.7 GB/s` warm — same root cause we fixed for `q4_lite` in merged PR `#10852` (good small future fix if `ncx` auto-disables CPU experts at the 18 GB/s threshold or logs misleading link speed).

## 3. Upstream PR Status & Recommended Action Plan (Confirm Before Public GitHub Edits)

| PR | Status on `v0.2.44` | Cleanroom / Parity | Recommended Action |
|---|---|---|---|
| **`#11440`** (pool deadlock) | **SHIPPED in `v0.2.44`** (closed by `@Niko1221`) | — | Done! |
| **`#11446`** (AVX-VNNI + 2-row M=1 + hoisted `Q8_K`) | **OPEN / `MERGEABLE`** — triage (`@zacharyblasczyk`) verified locally on Ryzen 9 9950X3D + RTX 5090 (`0/3072` & `0/12288` bit-exact) and **selected `#11446` as the winning base** of `#11444/#11446/#11605` | `IQ SELF-TEST: PASS` | **Priority 1:** Update `#11446` per triage instructions: reuse `#10604`'s CPUID probe/runtime check + preserve `#11605`'s distinct `IQ1_S` 2-row loop + keep `#11446` as base. |
| **`#11636`** (single-pass serve prefill + `pp_max=8192`) | **OPEN / `MERGEABLE`** (`Intake / check: SUCCESS`, 0 bot issues) | `nc_unit_test: PASS` | **Priority 2:** Post `v0.2.44` receipt proving **`+33.7%` 5K PP (`554.5 → 741.4 t/s`, `-21.2%` PCIe `28.25 → 22.27 GiB`)** even against `v0.2.44` P15 `prefill_super_chunks`! |
| **`#11608`** (async CPU W1 R4 repack) | **OPEN / `MERGEABLE`**, has `needs-format` + `1356 > 600` lines (stacked on `#11446`) | `IQ SELF-TEST: PASS` | **Priority 3:** Wait for `#11446` merge (or rebase on `#11446` once merged so diff drops below 600 lines) and fill verbatim PR template headings (`item-check.js` validated). |
| **`#11442`** (GPU W2 zero-lane skip) | **OPEN / `MERGEABLE`** | Cleanly applies to `v0.2.44` | **Priority 4:** Post concise `v0.2.44` re-verification receipt (keep un-rebased per review etiquette). |
| **`#10604`** (MXFP4 AVX-VNNI) | **OPEN / `MERGEABLE`** | Cleanly applies to `v0.2.44` | Coordinate with `#11446` shared CPUID probe. |

## 4. Active Local Stack & Worktrees

- **Production NemoChonk GSQ-RCO launcher:** [`launchers/nemochonk-nano-95b-gsq-rco-serve.sh`](../launchers/nemochonk-nano-95b-gsq-rco-serve.sh) → `~/DEV/AI/engines/Strata-v0244-ncx-best/build-ncx/ncx` (`v0.2.44` + `#10604`/`#11442`/`#11446`/`#11608`/`#11636` + CPU IQ multi-row grouping + 2-row `M=1`) + `Control 0.1.96`.
- **Official binaries:** `~/DEV/AI/engines/strata-nemochonk-official-0.1.96/strata-nemochonk`, `strata 0.2.44 (Control 0.1.96)`.
