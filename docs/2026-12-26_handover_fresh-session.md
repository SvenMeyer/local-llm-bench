# Fresh-Session Handover — 2026-12-26 (Start Here With Blank Context)

*Generated: 2026-12-26 13:25 AEDT · Workstation left idle (`38 MiB` VRAM, `xps15-powercap reset` OK).*

---

## 1. Current Production State (All Verified & Pushed)

- **Host:** Dell XPS 15 9530 · i7-13700H (6P/12t + 8E, `avx_vnni`) · 125 GiB DDR5 · RTX 4070 Laptop **8 GB** (`sm_89`, 35 W steady TDP, PCIe 4.0 x8 `12.7 GB/s`, **`gpu_unlock` kernel module active on `0000:01:00.0`** — always verify at session start per `AGENTS.md`).
- **Strata CLI & Control:** **`Strata v0.2.44`** (`Control 0.1.96`, `strata-nemochonk-official-0.1.96`, `q4_lite` unchanged at `0.1.94`). All 4 Strata launchers in `launchers/` updated to `Control 0.1.96`.
- **NemoChonk-Nano-95B Production Stack:** [`launchers/nemochonk-nano-95b-gsq-rco-serve.sh`](../launchers/nemochonk-nano-95b-gsq-rco-serve.sh) → `~/DEV/AI/engines/Strata-v0244-ncx-best/build-ncx/ncx` (`v0.2.44` `464a7bde8` + `#10604`/`#11442`/`#11446`/`#11608`/`#11636` + CPU IQ multi-row grouping + 2-row `M=1`, `NCX_TMAX=64`, `NCX_PP_CHUNK=8192`, `128K q8_0` KV, Flash Attention ON, `DMTP-5`, `Control 0.1.96`).
  - **Smoke test:** `391`, `57.4 tok/s`, `281 MiB` free VRAM.
  - **`v0.2.44` Cooled 2-Pass ABBA (`IQ3_XXS`):** **`44.78 tok/s`** steady 34 W (**`+11.0%`** vs `v0.2.44` official `40.35 t/s` @ 34 W, **`+4.1%`** vs `v0.2.42` best `43.02 t/s`, peak `50.5 t/s`) + **`+33.7%` 5K serve prefill** via `#11636` (`741.4` vs `554.5 t/s`, `-21.2%` PCIe `28.25 → 22.27 GiB`).
  - **Full 20-Task PatchEval (`GSQ-RCO IQ3_XXS`, `POWERCAP=1 g975`):** **`17/20` (`85.0%`) PASS**, **`0` timeouts**, `335.7 min` (`5.59 h`), **`29.43 tok/s`** weighted stream TG (**`+71.2%`** vs Dec 21 `UD-Q4_K_XL` `17.19 t/s`), **`0.17%` brake** (`34 s`).
  - **Matched 8-Task PatchEval (`t00..t07`, `GSQ-RCO IQ3_S`):** **`7/8` (`87.5%`) PASS** (100% identical PASS/FAIL to `IQ3_XXS`), **`-10.9%` fewer tokens / `-18.0%` fewer turns**; unbraked quant speed cost is only `-3% to -8%`, tying `IQ3_XXS` on wall time at equal room temperature.
- **Key Reports:**
  - PatchEval MD & HTML (5 SVG charts): [`docs/2026-12-26_benchmark_nemochonk-patcheval20-3quants.md`](2026-12-26_benchmark_nemochonk-patcheval20-3quants.md) · [`docs/2026-12-26_benchmark_nemochonk-patcheval20-3quants.html`](2026-12-26_benchmark_nemochonk-patcheval20-3quants.html)
  - `Strata v0.2.44` Release Evaluation: [`docs/2026-12-26_handover_strata-v0244-benchmarks-and-prs.md`](2026-12-26_handover_strata-v0244-benchmarks-and-prs.md)
  - Sandboxed Claude Opus 5.6 Ideas (9/12 tested): [`docs/ideas/2026-12-26_claude-opus56-nemochonk-speed-ideas.md`](ideas/2026-12-26_claude-opus56-nemochonk-speed-ideas.md)
  - Tested & Rejected Alternatives: [`docs/evaluated-alternatives.md`](evaluated-alternatives.md)
  - Quick-Start Reference: [`MODELS-HOW-TO-START.md`](../MODELS-HOW-TO-START.md)

---

## 2. Upstream GitHub PR Status (`Niko1221/Strata` & `SvenMeyer/Strata` Fork)

`fork/main` is synced to `v0.2.44` (`464a7bde8`). All 5 open PRs are `MERGEABLE`, cleanly formatted (zero `needs-format` labels), and up to date with `v0.2.44` receipts:

| PR | Branch (`SvenMeyer/Strata`) | Head SHA | Status & Latest Action (2026-12-26) | Next Step |
|---|---|---|---|---|
| **`#11440`** | *(closed — shipped)* | — | **SHIPPED in `Strata v0.2.44`** (confirmed by `@Niko1221`). | Done! |
| **[`#11446`](https://github.com/Niko1221/Strata/pull/11446)** | `perf/ncx-gguf-iq-avxvnni-cpu` | `1f6801bc2` | **Priority 1 — Selected by triage (`@zacharyblasczyk`) as winning base of `#11444/#11446/#11605`.** Pushed follow-up commit `1f6801bc2` reusing `#10604`'s leaf-checked CPUID probe + adding `#11605`'s `IQ1_S` 2-row `M=1` loop; verified `--iq-test` 0-ULP bit-exact across all 10 codecs, no-AVXVNNI compile OK, cleanroom CLEAN; replied to triage. | Wait for reviewer/merge; once merged, rebase `#11608`! |
| **[`#11636`](https://github.com/Niko1221/Strata/pull/11636)** | `perf/ncx-serve-prefill-single-pass` | `c39ccfd57` | **`Intake / check: SUCCESS`**, `MERGEABLE` on `v0.2.44`. Posted `v0.2.44` receipt proving **`+33.7%` 5K PP (`554.5 → 741.4 t/s`, `-21.2%` PCIe)** even on top of `v0.2.44` P15 `prefill_super_chunks`. | Wait for maintainer review. |
| **[`#11608`](https://github.com/Niko1221/Strata/pull/11608)** | `perf/ncx-gguf-iq-w1-r4` | `b2efb65bc` | **Updated PR body to verbatim template → `Intake / check: SUCCESS` (`needs-format` cleared!).** Stacked on `#11446`. | Once `#11446` merges, rebase `#11608` onto `main` (reduces to 1 commit, 7 files) and re-verify. |
| **[`#11442`](https://github.com/Niko1221/Strata/pull/11442)** | `perf/ncx-gguf-iq-avxvnni-gpu-zero-skip` | `0fef61c1b` | `MERGEABLE` on `v0.2.44`. Posted `v0.2.44` re-verification receipt (`44.78 vs 40.35 t/s` steady 34 W in combined stack). | Wait for maintainer review. |
| **[`#10604`](https://github.com/Niko1221/Strata/pull/10604)** | `perf/ncx-avxvnni-sparse-mxfp4` | `02179f6e2` | `MERGEABLE` on `v0.2.44`. Posted `v0.2.44` receipt + noted shared CPUID probe alignment with `#11446`. | Wait for maintainer review (if `#11446` merges first, resolve tiny `CMakeLists.txt`/`cpu_has` overlap). |

---

## 3. Remaining Work & Backlog for Next Fresh Session

### A. When Upstream Feedback / Next Strata Release (`v0.2.45+`) Arrives
1. **Check all 5 open PRs** (`gh pr list -R Niko1221/Strata --author @me --state open`) — address any reviewer comments immediately.
   - As soon as **`#11446`** merges: rebase **`#11608`** onto `main` (and check `#10604` overlap), re-run `--iq-test` + cleanroom, and post receipt.
   - Also check whether our local **CPU IQ multi-row grouping fix** (`batch_use_q` in `Strata-v0244-ncx-best`, `+6.93%` stock TG when `NCX_CPU_INT8=1` is set alongside `#10604` + `#11446`) should be opened as a tiny follow-up PR once `#11446` + `#10604` land!
   - Also consider a tiny upstream PR for the **cold-boot PCIe ASPM sleep probe bug in `ncx`** (`6.5 GB/s` cold vs `12.7 GB/s` warm seen in `v0244_official_p1.log.engine` — exact same bug we fixed for `q4_lite` in merged PR `#10852`).
2. **Run `strata-release-eval` skill** for `v0.2.45+` using the new faster **3-tier evaluation cadence**:
   - **Tier 1 (per release, ~15–20 min):** Cooled 2-pass ABBA synthetics (`bench/ncx-opt-abba.py` + `bench/strata-release-preflight.py`, skipping untouched engines via early-exit gate).
   - **Tier 2 (quant/release triage, ~60–90 min):** **5-task PatchEval canary** (`t01 sqlit-260`, `t02 narwhals-3864`, `t04 json-repair-207`, `t14 typeguard-499`, `t16 pygments-2816`) instead of 3×20-task marathons between daily releases.
   - **Tier 3 (major milestone promotion, ~5.5 h overnight):** Full 20-task PatchEval (`pilot-20-local1`).

### B. High-Value Local Experiments Still Worth Running
1. **Test `18/20` (`90%`) PatchEval Ceiling (`GSQ-RCO IQ3_XXS` on `v0.2.44` + `POWERCAP=1` + `pi codemode:only`):**
   - Run the 5-task canary (`t01, t02, t04, t14, t16`, ~60–75 min): `POWERCAP=1` + `GSQ-RCO` already rescued `t02 narwhals-3864` (previously timed out on Dec 21 `UD-Q4_K_XL`), and `codemode:only` previously rescued `t01 sqlit-260` (`-29.7%` peak ctx). Together they should reach **`18/20`** (tying hosted Claude Opus 5.5 on an 8 GB laptop GPU!).
2. **Warm-Ambient Power-Cap Profile (`> 27 °C` room temp):**
   - Overnight at ~25 °C, `POWERCAP=1 (PL1=19 W / g975)` had `0.14%` brake; at 28 °C with fan off it hit `12.5%` (peaking at `29.1%`). Test `PL1=16–17 W` (or fan-on at 28 °C) to establish a summer zero-brake preset.
3. **3 Untested Claude Opus 5.6 Ideas (Optional / Medium-Low Priority):**
   - **Idea 9:** ReLU²-sparse GPU W2 for the trunk (`+1–2.5%` est, medium CUDA work — note `v0.2.44` P17 already refactored `ncx_iq_trunk.cuh`!).
   - **Idea 10:** `tpause` / `WAITPKG` spin-wait + 2 MiB-aligned R4 arena (`0–3%` under `POWERCAP=1`).
   - **Idea 12:** Hybrid CPU+PCIe prefill on small 100–400-token agent turns (`-25–45%` short-turn prefill, `<8%` total wall weight).
   - **Plus `CpuW2Nib` sidecar cache** (zero runtime build cost): only worth revisiting if future `v0.2.45+` GPU optimizations shift decode back to CPU-bound on 35 W TDP, or on a desktop GPU.

### C. Local Worktrees Hygiene (Optional Cleanup Later)
Active worktrees under `~/DEV/AI/engines/`:
- **Keep:** `Strata` (`main` @ `v0.2.44`), `Strata-v0244-ncx-best` (production binary!), `Strata-v0242-pr11446` (`#11446` branch `1f6801bc2`), `Strata-v0242-pr-w1r4` (`#11608` branch `b2efb65bc`), `Strata-v0237-ncx-avxvnni` (`#10604`), `strata-nemochonk-official-0.1.96`.
- **Safe to prune later** (`git worktree remove`): older `v0.2.38`/`v0.2.40`/`v0.2.41`/`v0.2.42` scratch worktrees once their PRs merge (`Strata-v0238-pcie-probe`, `Strata-v0240-fix-cpupool`, `Strata-v0240-fix-hybrid-l3pf`, `Strata-v0240-ncx-*`, `Strata-v0240-q4-*`, `Strata-v0241-*`, `Strata-v0242-ncx-best`, `Strata-v0242-ncx-prs`).
