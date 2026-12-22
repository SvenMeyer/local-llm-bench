# Handover: Strata NemoChonk Upstream PRs (`v0.2.36.1` → `v0.2.37`) & Next-Session Guide

**Date:** 2026-12-21 20:41 AEDT (`2026-12-21T09:41Z`)
**Hardware:** Dell XPS 15, Intel Core i7-13700H (`avx2 fma f16c bmi2 avx_vnni`, no AVX-512), 125 GiB DDR5, RTX 4070 Laptop 8 GB (`sm_89`, 35 W TDP, PCIe Gen4 x8 ~12.7 GB/s, `gpu_unlock` active for `0000:01:00.0`).
**Upstream `Niko1221/Strata:main` HEAD:** `69332f62e` (`v0.2.36.1` / `strata-nemochonk 0.1.88`).

---

## 1. Status of All Open Upstream PRs & Issues (`@SvenMeyer`)

### Already Credited & Shipped in Official Strata `v0.2.36` / `v0.2.36.1`
- **ASPM / Gen1 PCIe probe wake-up retry (from [#10436](https://github.com/Niko1221/Strata/pull/10436)):** Integrated into `ncx/ncx_main.cu` (`c15a9a52`, light 32 MiB buffer + retries) and credited in the `v0.2.36` release notes.
- **ReLU²-sparse MXFP4 CPU exploration (from [#10438](https://github.com/Niko1221/Strata/pull/10438)):** Concept adapted into zero-extra-RAM row-major quarter/block skipping in `ncx_cpu_expert_avx2.cpp` / `ncx_cpu_expert_avx512.cpp` (`284a85a8`) and credited in `v0.2.36` release notes.
- **Also shipped independently in `v0.2.36` `ncx`:** 8 GB 128K elastic KV, CPU vision auto-routing (`< 22 GiB`), Fast Partial-MTP (`-1.11 GiB` VRAM), concurrent CPU miss compute + async background VRAM promotion.

### Active Open PRs on `Niko1221/Strata` (All `MERGEABLE`, Green Intake Checks)

| PR | Target Engine | Branch / HEAD | Status & Next Action When Maintainer Responds |
|---|---|---|---|
| **[#10604](https://github.com/Niko1221/Strata/pull/10604)** *(NEW, for `v0.2.37`)* | **`ncx/`** (shipped `.strata` engine) | `SvenMeyer:perf/ncx-avxvnni-sparse-mxfp4` (`02179f6e2`, off `v0.2.36.1` `69332f62e`) | **Ready for review, `check=SUCCESS`, 7 files, `+282/-119`, 0 new env vars, 0 extra RAM.** Adds runtime-dispatched row-major AVX-VNNI (`_mm256_dpbusd_avx_epi32`) + 2-row activation reuse + ReLU² zero-block skipping in `ncx_cpu_expert_avx2q*` and union-zero skip in `rows_mx_m`. Bit-exact with `avx2q` (`0 / 27,648` floats differ). If requested: add same `check_cxx_source_compiles` probe to `engine/src/nemochonk/hip/CMakeLists.txt` (intentionally omitted here so 100% of touched files were built & tested locally), or run end-to-end `ncx` ABBA decode/prefill numbers if Niko considers enabling `NCX_CPU_INT8` by default. |
| **[#10438](https://github.com/Niko1221/Strata/pull/10438)** | `nc_*` (GGUF / safetensors) | `SvenMeyer:perf/nemochonk-fused-sparse-mxfp4-cpu-gpu` (`c34140f`, no rebase/force-push) | Follow-up commit `c34140f` pushed fixing: (1) `sm_120` parity failure reported by `@wronglebowsk` (added matching `__CUDA_ARCH_FEAT_SM120_ALL` MXFP8 MMA path in `k_mxfp4_w2_col_tc_grouped` + replaced shared `s_nz` race with `__syncthreads_or`), and (2) 62 GiB host OOM reported by `@satwareAG-ironMike` (`STRATA_NC_SPARSE_W2=1` now checks `MemAvailable >= need + 2 GiB`). Waiting for `@wronglebowsk` live `sm_120` re-test and `@Niko1221` review (linked `#10604` as the zero-RAM `ncx` path for `v0.2.37`). |
| **[#10436](https://github.com/Niko1221/Strata/pull/10436)** | `nc_*` | `SvenMeyer:fix/nemochonk-telemetry-vram-aspm-shortvocab` (`411fd6a6`) | Niko already ported the ASPM retry into `ncx` (`v0.2.36`) and explicitly left `#10436` open to review the remaining 3 items (**57 MiB KQ VRAM reclaim**, **draft/lookup HTTP timings**, **opt-in MTP prefix shortlist**) for **`v0.2.37`**. Wait for Niko's review; if Niko asks to split or drop the ASPM hunk or port any of the 3 items into `ncx/`, do so via a non-force-push commit or small `ncx` PR. |
| **[#10407](https://github.com/Niko1221/Strata/pull/10407)** | `nc_*` | `SvenMeyer:fix/nemochonk-gpu-sampling-topk` (`081ea304`) | Consolidated with `#10363` + `#10473` into **`#10496`** (`@wronglebowsk`, open against `main`) and merged into `RubenTorney/Strata#141` (`#10138`). **Keep `#10407` open until `#10496` (or `#10138`) merges into `main`**, then close `#10407`. Note: if `#10407` is ever merged standalone instead of `#10496`, apply the 8-line `P0-11` fix (`min_p==0 && top_k==0` overflow fallback instead of `1e-6f`). |
| **[#10408](https://github.com/Niko1221/Strata/pull/10408)** | `nc_*` | `SvenMeyer:fix/nemochonk-sigterm-eprof` (`568abc46`) | Already merged into `RubenTorney/Strata#146` (`#10138`). Replied to `@cobra91` confirming this while leaving `#10408` open against `main` (`+37/-2`). Close once merged via `main` or `#10138`. |

### Related Upstream PRs to Watch
- **[#10496](https://github.com/Niko1221/Strata/pull/10496)** (`@wronglebowsk`): Consolidated sampled-decode sampling fixes (`#10363 + #10407 + #10473`, co-authored credit to Sven Meyer).
- **[#10469](https://github.com/Niko1221/Strata/pull/10469)** & **[#10470](https://github.com/Niko1221/Strata/pull/10470)** (`@Abdelhayali`): `ncx serve` GPU candidate sampling (`NCX_SAMPLE_GPU=1`) and sampled lookup/predicted-output verification (`NCX_SPEC_SAMPLED=1`). We avoided opening a competing PR for `ncx_sample` per `CONTRIBUTING.md`.
- **[#10138](https://github.com/Niko1221/Strata/pull/10138)** (`RubenTorney/Strata:feat/nemochonk-nano-95b`): Community `nc_*` consolidation branch, synced to `v0.2.36` (`616f12d`). Already contains `#10407` (via `#141`) and `#10408` (via `#146`).

### Open Issues (`@SvenMeyer`)
- **[#10390](https://github.com/Niko1221/Strata/issues/10390)** (PCIe x8 auto-cold-prefill + `top_k>0, min_p=0` sampling bug): Covered by `#10436` + `#10407`/`#10496` (ASPM probe shipped in `v0.2.36`).
- **[#10391](https://github.com/Niko1221/Strata/issues/10391)** (8 GB + 125 GB optimization findings & benchmarks): Active thread with `@satwareAG-ironMike`; good place to post `v0.2.36.1` re-test numbers once run.
- **[#10406](https://github.com/Niko1221/Strata/issues/10406)** (`--port` `SIGTERM` `eng.unload()` + DFlash2 dispatch guard): No comments yet; `SIGTERM` covered by `#10408`.

---

## 2. Local Engine Directories & Branch Lineage ("Are We Based on `v0.2.36.1`?")

**Important:** There are **two distinct NemoChonk codebases** inside `engine/src/nemochonk/`:
1. **`ncx/`** — Niko's shipped `.strata`-pack runtime (`v0.2.36.1` / `0.1.88`, runs `Compact.strata` / `Ultra.strata` + `DMTP5.strata`). All `v0.2.36` upstream commits landed here.
2. **`nc_*`** — Community GGUF/safetensors runtime (runs `UD-Q4_K_XL` GGUF). Had **zero changes** on `Niko1221/Strata:main` between `v0.2.35` and `v0.2.36.1`; community work lives on `RubenTorney/Strata:feat/nemochonk-nano-95b` (`#10138`).

| Directory (`~/DEV/AI/engines/`) | Branch / HEAD | Base | Built Binary | Purpose |
|---|---|---|---|---|
| **`Strata-v0237-ncx-avxvnni`** *(worktree of `Strata`)* | `perf/ncx-avxvnni-sparse-mxfp4` (`02179f6e2`) | **`v0.2.36.1` (`Niko1221/Strata:main` `69332f62e`)** | `build-ncx/ncx` (`0.1.88`), `build-ncx/ncx_cpu_expert_test` | **PR `#10604` — based directly on the latest release `v0.2.36.1`!** Ready for `ncx` benchmarking (`NCX_CPU_INT8=0` = vanilla `0.1.88` behavior; `NCX_CPU_INT8=1` = AVX-VNNI `#10604`; `NCX_CPU_ISA=avx2 NCX_CPU_INT8=1` = plain `avx2q`). |
| **`Strata`** | `main` (`eb6613fa6`, `v0.2.34`); `origin/main` fetched at `69332f62e` (`v0.2.36.1`) | `Niko1221/Strata` | *(none built here)* | Parent repo for `Strata-v0237-ncx-avxvnni` worktree. Fast-forward `main` to `origin/main` if you want a pure untouched `v0.2.36.1` checkout. |
| **`Strata-upstream-prs`** | `perf/nemochonk-fused-sparse-mxfp4-cpu-gpu` (`c34140f`) | `v0.2.35` (`1503ce9f`) — `MERGEABLE` on `v0.2.36.1` | `build-test/strata-nemochonk`, `build-test/nc_unit_test` | Holds our existing open PR branches (`#10436`, `#10438`) pushing to `fork` (`SvenMeyer/Strata`). |
| **`Strata-track-a`** *(worktree of `Strata-nemochonk`)* | `track-a-opt` (`ff13203`) | `RubenTorney/Strata` (`04693a0`) | `build/strata-nemochonk` | **Our daily-driver patched GGUF (`UD-Q4_K_XL`) build** (still on its own `track-a-opt` branch; NOT rebased onto `v0.2.36.1` because `v0.2.36.1` didn't change `nc_*`). |
| **`Strata-nemochonk`** | `feat/nemochonk-nano-95b` (`04693a0`, 21 commits behind `RubenTorney` `616f12d`) | `RubenTorney/Strata` | `build-nemochonk/strata-nemochonk` | Stock reference checkout of `#10138` (GGUF/safetensors). |
| **`Strata-0.2.35`** | detached `v0.2.35` (`1503ce9`) | `Niko1221/Strata` | `build-nemochonk/strata-nemochonk` | Old `v0.2.35` reference build (can be deleted once no longer needed). |
| Installed CLI (`~/.local/bin/strata`) | `0.2.29` (`0.1.77`) | Official release feed | `/home/sum/.local/bin/strata` | Run `strata update` twice if you want the official prebuilt `v0.2.36.1` Control + `strata-nemochonk 0.1.88`. |

### Local NemoChonk `.strata` Packs Available for `ncx` Benchmarking
- `/home/sum/DEV/AI/models/nemochonk-strata/NemoChonk-Nano-95B-A7B-Compact.strata`
- `/home/sum/DEV/AI/models/nemochonk-strata/NemoChonk-Nano-95B-A7B-DMTP5.strata`
- *(Note: `Ultra.strata` is not downloaded yet; GGUF `UD-Q4_K_XL` is used with `Strata-track-a`, while `ncx` runs `.strata` packs.)*

---

## 3. Strata `v0.2.36` Contributor Rules Checklist (Must Follow on Every Update!)

Upstream upgraded `.github/CONTRIBUTING.md` and `AGENTS.md` in `e11d37809`:
1. **Never rebase or force-push a PR after review begins** — always push regular follow-up commits.
2. **Fast-track size/scope limit:** `<= 15` files and `<= 600` lines, single engine (`engine/src/<family>`), 1 problem per PR, zero new env-var soup.
3. **Fill `.github/pull_request_template.md` verbatim and in order** (never rename/delete headings; use `n/a — <reason>`, never bare `n/a`).
4. **Opt-in defaults:** Default paths stay unchanged unless approved and proven faster across multi-run ABBA (reporting **both decode and prefill**).
5. **Only touch files for backends you build & test** (or open as **Draft** and list untouched backends in `Not run:`).
6. **Cleanroom checks required before pushing/PR:**
   ```bash
   python3 tools/check_no_ggml.py --sources
   python3 tools/check_no_ggml.py <binary>
   python3 tools/check_no_mmq.py <binary>
   python3 tools/check_isa_guard.py <archive_or_binary>   # for wide-ISA / AVX-VNNI / AVX-512 TUs
   ```
7. **House rules (`local-llm-bench/AGENTS.md`):**
   - Always confirm with the user before posting/editing public GitHub issues, comments, or PRs.
   - Start every new session with the `gpu_unlock` check (`lsmod | grep gpu_unlock` + `cat /sys/module/gpu_unlock/parameters/targets` -> `0000:01:00.0`).
   - State expected wall time + local ETA before starting benchmarks; cool to `SEN6 <= 56 °C` / `CPU <= 62 °C` between runs and log GPU W, `SEN6` start→end, and brake seconds.

---

## 4. Quick Start Commands for Next Session

### Check Maintainer Feedback on Our PRs
```bash
for pr in 10604 10438 10436 10407 10408 10496 10469; do
  echo "=== #$pr ==="
  gh pr view $pr -R Niko1221/Strata --json state,mergeable,updatedAt,comments,reviews --jq \
    '"\(.state) mergeable=\(.mergeable) upd=\(.updatedAt) comments=\(.comments|length) reviews=\(.reviews|length)"'
done
gh release list -R Niko1221/Strata -L 5
```

### Benchmark `v0.2.36.1` (`ncx 0.1.88`) Without Any Extra Patching
1. **CPU expert microbenchmark (already built, ~15 s):**
   ```bash
   ~/DEV/AI/engines/Strata-v0237-ncx-avxvnni/build-ncx/ncx_cpu_expert_test \
     /home/sum/DEV/AI/models/nemochonk-strata/NemoChonk-Nano-95B-A7B-Compact.strata \
     --n-acc 36 --n-bench 240 --threads 1,8,14 --iters 5 --gpu
   ```
2. **End-to-end `ncx 0.1.88` on RTX 4070 Laptop 8 GB (no patching needed):**
   - Stock `v0.2.36.1` behavior (`NCX_CPU_INT8=0`): run `~/DEV/AI/engines/Strata-v0237-ncx-avxvnni/build-ncx/ncx` (or `strata update` twice for the official prebuilt binary) on `Compact.strata` (and `Ultra.strata` if downloaded).
   - Compare same-binary A/B with `#10604` enabled:
     - Arm A (vanilla FP32 AVX2): default (`NCX_CPU_INT8=0`)
     - Arm B (`avx2q` int8): `NCX_CPU_ISA=avx2 NCX_CPU_INT8=1`
     - Arm C (`avxvnniq` int8, `#10604`): `NCX_CPU_INT8=1`
   - Remember to cool to `SEN6 <= 56 °C / CPU <= 62 °C` between arms and log GPU W / `SEN6` / brake seconds.
