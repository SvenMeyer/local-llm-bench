# Handover & To-Do: Strata `v0.2.38` Verification, Active PRs & Deferred Items

**Date:** 2026-12-22 23:40 AEDT (`2026-12-22T12:40Z`)
**Hardware:** Dell XPS 15, Intel Core i7-13700H (`avx2 fma f16c bmi2 avx_vnni`), 125 GiB DDR5, RTX 4070 Laptop 8 GB (`sm_89`, 35 W TDP, PCIe Gen4 x8 `12.7 GB/s`, `gpu_unlock` active for `0000:01:00.0`).
**Installed Strata CLI:** `0.2.38` (`Control 0.1.90`, `q4_lite 0.1.89`, `inkling2 0.1.83`).
**Upstream `Niko1221/Strata:main` HEAD:** `dcdffb052` (`v0.2.38`; note `engine/src/nemochonk/` had 0 commits between `v0.2.36.1` and `v0.2.38`).

---

## 1. Active Upstream PRs on `Niko1221/Strata` (All `OPEN`, `MERGEABLE`)

| PR | Area / Branch | Summary & Status |
|---|---|---|
| **[#10604](https://github.com/Niko1221/Strata/pull/10604)** | `ncx` (`SvenMeyer:perf/ncx-avxvnni-sparse-mxfp4`) | Row-major AVX-VNNI (`vpdpbusd`) & sparse MXFP4 CPU expert kernels (`7` files, `+282/-119`, `check:SUCCESS`). Updated 2026-12-22 with end-to-end `ncx 0.1.88` ABBA receipts (`Compact.strata` + `DMTP5.strata`, 128K `q8_0` KV): `bench` plain TG `32.00 → 37.33 t/s` (`+16.6%` vs FP32, `+1.6%` vs `avx2q`, `961–966 tok/s` 4K PP), `spec2` `T=3` `-6.7%` (`68.5 → 63.9 ms`) and `T=4` `-9.4%` (`108.1 → 98.0 ms`). Watch neighboring `#10657` (`avx2q`). |
| **[#10852](https://github.com/Niko1221/Strata/pull/10852)** | `q4_lite` (`SvenMeyer:fix/q4-pcie-probe-aspm-wake`) | Fixes `v0.2.37`/`v0.2.38` `probe_pcie_h2d_gbps()` ASPM Gen1/Gen2 sleep regression (`1` file, `+9/-3`, `check:SUCCESS`). Replaces `10 ms` idle sleep with continuous `8 × 32 MiB` DMA train (`0` extra VRAM). 2-pass ABBA (`GSQ-RCO IQ3_XXS`, zero env vars, `0/12` braked): cold probe `1.7 → 12.6 GB/s`, decode `+5.9%` mean (`69.0 → 73.1 t/s`), 5.3k prefill `+2.3%` (`1,601.9 → 1,638.2 tok/s`). |
| **[#10854](https://github.com/Niko1221/Strata/pull/10854)** | `q4_lite` (`SvenMeyer:fix/qsa-decode-attn-pre75-template-arg`) | 1-line fix for `qsa_decode_attn.cu:2926` missing `SWAP_XZ=false` template argument (`<1, 8, false, 16> → <1, 8, false, false, 16>` matching line 3404). Fixes GCC 16.2.1 & Clang 23.1.7 `-std=c++20` compile failures (`STRATA_Q4_OPT=ON`). |

### Closed Today (2026-12-22)
- **Verified fixed on `v0.2.38` & closed:** `#8748` (`strata launch --model-path`), `#8750` (`--kv-grow` past 32K → passed 6/6 steps to 63,136 tok via auto KV-spill), `#9985` (`STRATA_UBTREE=1` CUDA `--serve` greedy → HTTP 200).
- **Superseded legacy `nc_*` closed (after Niko closed `#10138`, `#10436`, `#10438`):** PRs `#10407`, `#10408`; issues `#10390`, `#10406`.
- **Closed by Niko in tracker cleanup:** `#8749` (dup of `#8644`), `#9431` & `#10391` (benchmark discussions).

---

## 2. Local State & Latest `v0.2.38` Baselines

- **Qwen4-35B-A3B (`GSQ-RCO IQ3_XXS`, 256K `int8` KV, DFlash-2):**
  - Updated [`launchers/qwen4-35b-strata-official-serve.sh`](../launchers/qwen4-35b-strata-official-serve.sh) to official `v0.2.38` (`q4_lite 0.1.89` + `Control 0.1.90`).
  - 2-pass cooled ABBA (`0/12` braked, `34.2–34.7 W`): `v0238-stock` (0 env vars) **`71.4 t/s`** mean (`2,680` slots) → `v0234-tuned` (`0.1.84` native) **`78.2 t/s`** → **`v0238-tuned` (`0.1.89` + tuned flags) `84.5 t/s` mean / `90.7 t/s` 5.3k agent (`101.7 t/s` peak, `3,510` slots, `410 MiB` free)**.
- **Active engine directories (`~/DEV/AI/engines/`):**
  - `Strata` (`origin/main` = `v0.2.38` `dcdffb052`)
  - `Strata-v0237-ncx-avxvnni` (worktree for `#10604`, built `build-ncx/ncx`)
  - `Strata-v0238-pcie-probe` (worktree for `#10852` & `#10854`, built `build-q4/strata`)
  - `Strata-track-a` & `Strata-nemochonk` (local daily-driver patched `UD-Q4_K_XL` GGUF build, `17/20` PatchEval)
  - Cleaned up obsolete `Strata-0.2.35` and `Strata-upstream-prs`.

---

## 3. Deferred To-Do List *(skip if already superseded when picked up)*

1. **NemoChonk `Ultra.strata` on `ncx` (`0.1.88+`) + `#10604`:** Download `NemoChonk-Nano-95B-A7B-Ultra.strata` (heavier MXFP4 coverage than `Compact.strata`), run cooled ABBA speed (`stock-fp32` vs `avx2q` vs `#10604` `avxvnniq`) and PatchEval quality check against our `Strata-track-a` `UD-Q4_K_XL` baseline (`17/20 PASS`), *unless already superseded by a newer upstream NemoChonk engine/pack*.
2. **Pi CLI `v1.11.0+` agent harness check:** Evaluate `pi v1.11.0+` against NemoChonk (`ncx` / `UD-Q4_K_XL`) and Qwen4 `v0.2.38` (`0.1.89`), *unless already superseded by a newer harness/release*.
