# Fresh-Session Handover — 2026-12-26 (PatchEval 20/20 IQ3_XXS, Matched IQ3_S, PR #11636, Strata v0.2.44 Next)

## 1. Completed Overnight (2026-12-25 23:55 → 2026-12-26 11:45 AEDT)

1. **Sandboxed Claude Opus 5.6 (`xhigh`) Architectural Review:**
   - Executed via `os-box --profile review` (strictly read-only).
   - Full 541-line report saved at [`docs/ideas/2026-12-26_claude-opus56-nemochonk-speed-ideas.md`](ideas/2026-12-26_claude-opus56-nemochonk-speed-ideas.md).
2. **Lossless Strata `ncx` Optimization Campaign & Upstream PR `#11636`:**
   - **Shipped PR [`Niko1221/Strata#11636`](https://github.com/Niko1221/Strata/pull/11636):** Eliminated unnecessary 4,096-token serve prefill split (`next_serve_prefill_chunk`) and raised default NVIDIA `pp_max` `4096 → 8192` + 3 unit tests. Cooled 2-pass ABBA on `IQ3_XXS`: **`PP5k +21.0%`** (`609.0 → 736.8 tok/s`; steady 34 W `+17.5%`; `POWERCAP=1 +15.3%`), **`-42.4%` PCIe expert copies** (`39.05 → 22.51 GiB`), `0.0%` decode loss. Validated locally with `item-check.js` → **`Intake / check: SUCCESS`** on first try.
   - **Adopted locally in `~/DEV/AI/engines/Strata-v0242-ncx-best` & [`launchers/nemochonk-nano-95b-gsq-rco-serve.sh`](../launchers/nemochonk-nano-95b-gsq-rco-serve.sh):**
     - Kept CPU multi-row grouping (`I.group`) active and skipped unused MXFP4 quant on GGUF IQ batches (`+6.93%` stock TG `41.12 → 43.97 t/s`; `+10.72%` with `TMAX=128` to `45.53 t/s`, peak `51.0 t/s`).
     - Set `NCX_TMAX=64` (`+108` hot VRAM slots `1,574 → 1,682`, `-3.16%` `POWERCAP=1` `ms/cyc`) and `NCX_PP_CHUNK=8192`.
   - **Evaluated & logged in [`docs/evaluated-alternatives.md`](evaluated-alternatives.md):** `CpuW2Nib` (`4.60×` microbench W2 win, disabled on 35 W laptop GPU because GPU hides CPU at `T=1` and async builders steal Watts under `19 W` PL1 — **revisit on desktop GPU or prebuilt sidecar**), plus rejected env/code sweeps (`DIRECT_PROMO`, `R4_TRUNK=0`, `OVERLAP=1`, `PF=1`, `ADMIT_MARGIN=1.25`, `SPIN_US=20`).
3. **NemoChonk-Nano-95B PatchEval Results (Reports: [`MD`](2026-12-26_benchmark_nemochonk-patcheval20-3quants.md) · [`HTML`](2026-12-26_benchmark_nemochonk-patcheval20-3quants.html)):**
   - **`GSQ-RCO IQ3_XXS` (Full 20/20, `02:44–08:28`, ~25 °C overnight):** **`17 / 20` (`85.0%`) PASS**, **`0` timeouts**, `335.7 min` (`5.59 h`), **`29.43 tok/s`** weighted stream TG (**`+71.2%`** vs Dec 21 `UD-Q4_K_XL` `17.19 t/s`), **`24.19 tok/wall_s`** agg, `479,994` out tok, **`34 s (0.17%)`** brake. **Zero accuracy loss vs `UD-Q4_K_XL` (`17/20`)** at half the RAM!
   - **`GSQ-RCO IQ3_S` (Matched 8/8 hardest tasks `t00..t07`, `08:29–11:44`, 28 °C fan-off):** **`7 / 8` (`87.5%`) PASS** — **100% identical PASS/FAIL** to `IQ3_XXS` (`7/8`), **`-10.9%` fewer tokens** (`222.5k` vs `249.7k`), **`-18.0%` fewer turns** (`296` vs `361`), `25.46 t/s` (`187.8 min` vs `179.0 min`, `+4.9%`). Unbraked `t00`/`t03` quant speed delta was only `-3.1%` to `-8.2%`, showing `IQ3_S` ties `IQ3_XXS` on wall time at equal ambient temperature.
   - **Ambient Thermal Discovery:** `+3 °C` ambient (`25 °C` fan-on → `28 °C` fan-off) caused Dell XPS 15 `SEN6` to hit `63 °C` even under `POWERCAP=1 (PL1=19 W / g975)`, exploding `400 MHz` brake **89×** (`0.14% → 12.49%`, peaking at `29.1%` on `t07`). At ambient `> 27 °C`, keep fan airflow active or test `PL1=16–17 W`.

## 2. Upstream `Niko1221/Strata` PR Status (as of `v0.2.44`)

- **`#11440` (expert-pool deadlock fix):** **SHIPPED in `Strata v0.2.44`** (engine `0.1.96`, confirmed by `@Niko1221`).
- **`#11446` (AVX-VNNI + 2-row M=1 + hoisted `Q8_K`):** **OPEN / `MERGEABLE`** — triage (`@zacharyblasczyk`) **selected `#11446` as the winning base** of the AVX2 cluster (`#11444/#11446/#11605`) and requested reusing `#10604`'s CPUID probe + preserving `#11605`'s `IQ1_S` 2-row loop. **Highest-priority PR to update & get merged!**
- **`#11608` (async bit-exact CPU W1 R4 repack):** **OPEN / `MERGEABLE`** — needs PR body `## Problem and result` section filled in so the intake bot removes `needs-format`.
- **`#11442` (GPU W2 zero-lane skip):** **OPEN / `MERGEABLE`** — re-verify on `v0.2.44`.
- **`#11636` (single-pass serve prefill + `pp_max=8192`):** **OPEN / `MERGEABLE` (`Intake / check: SUCCESS`)** — check against `v0.2.44`'s new prefill optimizations (`+31–60%` long-context PP on RTX 4090/4060).

## 3. Immediate Next Priorities

1. **Run `strata-release-eval` playbook for `Strata v0.2.44` (engine `0.1.96`):**
   - Pull `v0.2.44`, update official CLI/engines (`strata update --yes`), inspect what `v0.2.44` changed in `ncx` and `q4_lite`, and run cooled 2-pass ABBA benchmarks on `NemoChonk-Nano-95B` (`IQ3_XXS` + `IQ3_S`) and `Qwen4-35B-A3B`.
2. **PR Maintenance (confirm before public GitHub edits/posts):**
   - Update **`#11446`** per triage instructions (`#10604` CPUID probe + `#11605` `IQ1_S` 2-row loop) and validate on `v0.2.44`.
   - Fix **`#11608`** PR description format (`item-check.js` verified).
   - Re-verify **`#11442`** and **`#11636`** against `v0.2.44` (close if superseded, or post fresh `v0.2.44` receipts if still additive).
3. **Adopt Faster 3-Tier Evaluation Cadence for Rapid Releases:**
   - **Tier 1 (per release, ~20 min):** Cooled 2-pass ABBA synthetics (`strata-release-eval`).
   - **Tier 2 (quant/release triage, ~60–90 min):** 5-task PatchEval canary (`t01, t02, t04, t14, t16`).
   - **Tier 3 (major milestone promotion, ~5.5 h overnight):** Full 20-task PatchEval (`pilot-20-local1`) — plus test `GSQ-RCO IQ3_XXS` + `codemode:only` (`POWERCAP=1`) to see if combining `t01` (`codemode` rescue) + `t02` (`POWERCAP` rescue) hits **`18/20` (`90%`)**!
4. **Remaining Lossless Speedup Ideas Worth Re-checking on `v0.2.44`:**
   - Idea 12 from Claude Opus 5.6: hybrid CPU+PCIe small-turn prefill (`M=8..64`).
   - Fused `g_in` `M=5/6` templates + direct `M=5` AVX-VNNI W1/W2 kernels.
   - `CpuW2Nib` sidecar cache (zero runtime build cost) if `v0.2.44` GPU optimizations shift the bottleneck back toward CPU under `19 W` PL1.
