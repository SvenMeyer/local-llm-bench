# Fresh-Session Handover: High-ROI Optimization Opportunities Beyond Release Tracking

**Date:** 2026-12-23 16:45 AEDT
**Hardware:** Dell XPS 15 9530 · Intel Core i7-13700H (6 P-cores / 12 threads + 8 E-cores = 14c/20t, `avx2 fma f16c bmi2 avx_vnni`, no AVX-512) · 125 GiB DDR5 · NVIDIA RTX 4070 Laptop GPU 8 GB (`sm_89`, 35 W steady TDP, ~170 GB/s P3 GDDR6 ceiling, PCIe Gen4 x8 `12.6–12.7 GB/s`, `gpu_unlock` active on `0000:01:00.0`).
**Repo:** `/home/sum/DEV/AI/local-llm-bench` · **Engines:** `~/DEV/AI/engines/`

---

## 0. Current Verified Baselines (as of Strata `v0.2.40` / `2026-12-23`)

| Model | Engine / Binary | Config | Measured Performance (cooled `SEN6 <= 56 °C`, 8-bit KV, FA on) |
|---|---|---|---|
| **Qwen4-35B-A3B** (`GSQ-RCO IQ3_XXS`, 15.5 GB) | `~/DEV/AI/engines/Strata-v0240-q4-pr10852/build-q4/strata-pr10852-fix150` (`v0.2.40` `q4_lite 0.1.92` + `#10852` + `#11104`, Control `0.1.92`) | 256K `int8` KV, `--kv-resident 16384 --prefill 4096 --vram-reserve-mib 160 --pool-affinity p-cores --pool-workers 5`, DFlash-2 (`--spec 6 --draft-conf 0.35`), 8 env flags (`3,502` VRAM slots, `319 MiB` free) | **88.8 t/s** short ABBA mean (**100.7 t/s** peak agent / **100.0 t/s** peak prose), **1,567 tok/s** 5.3K PP, `0/12` braked, `23.2 GB/s` P-core CPU pool |
| **NemoChonk-Nano-95B** (`UD-Q4_K_XL` GGUF, 53.4 GB — daily quality pick) | `~/DEV/AI/engines/Strata-track-a/build/strata-nemochonk` (`track-a-opt`, Control `0.1.92`) | 128K elastic `q8_0` KV (`--kv-init 4096 --vram-reserve-gb 0.35`), `529` VRAM slots, `DMTP5.strata` (`MTP_VRAM=0`, `SHORT_VOCAB=65536`, `--mtp-depth 3 --mtp-adaptive 1`) + `--lookup 3`, `--cpu-threads 10` | **44.9 t/s** `CODE_NEW`, **34.5 t/s** `PROSE`, **70.1 t/s** `CODE_EDIT`, **38.8 t/s** PatchEval-sampled, **23.4 t/s** sustained 4.5k thinking; **17/20 PASS** PatchEval (`pi` v1.10.0) |
| **NemoChonk-Nano-95B** (`Compact.strata`, 38.2 GB — official `ncx`) | `~/DEV/AI/engines/Strata-v0240-ncx-pr10604/build-ncx/ncx` (`v0.2.40` `0.1.91` + `#10604`) | 128K elastic `--kv q8_0`, `DMTP5.strata`, `NCX_CPU_INT8=1` (`avxvnniq`), 10 CPU threads, `7.43 GiB` VRAM | **39.50 t/s** `spec2` (`+21.9%` vs official FP32 `32.40 t/s`), **33.73 t/s** `bench` plain TG, **879 tok/s** 4K PP |

**Active Open Upstream PRs on `Niko1221/Strata`:**
- **[#10604](https://github.com/Niko1221/Strata/pull/10604)** (`ncx` AVX-VNNI + sparse MXFP4 CPU experts)
- **[#10852](https://github.com/Niko1221/Strata/pull/10852)** (`q4_lite` `probe_pcie_h2d_gbps()` ASPM Gen1/Gen2 sleep fix)
- **[#11104](https://github.com/Niko1221/Strata/pull/11104)** (fixes [#11103](https://github.com/Niko1221/Strata/issues/11103): `CpuMoeMissPool` `10–20 GB/s` `link >= 1.50 * cpu_gbs` threshold, `+9.3%` stock decode)

**Do NOT waste time revisiting (already at hardware limit or rejected in `docs/evaluated-alternatives.md`):**
- Dense GPU GEMV micro-tuning on 35 W RTX 4070 Laptop (pinned at ~170 GB/s P3 GDDR6 hardware limit).
- Generic `-march=native` compiler sweeps on DDR5-bound CPU loops.
- DeepSeek-V4.1-Flash-1214 or Meta Muse-Glimmer 1.5 dense 30B on 8 GB VRAM.
- `STRATA_UBTREE=1`, `STRATA_KQP_SPILL=1`, `STRATA_DF2_KV_FUSE=1`, `STRATA_IQ3_SH9=1`, `DFlash2` on NemoChonk 8 GB.

---

## Track 1 (Highest Real-World Impact): Thermal-Aware Pacing for Zero-Brake Sustained Runs

**Why:** Short bursts are near the 35 W / DDR5 ceiling, but real multi-turn coding sessions (`pi` / PatchEval / 4.5k thinking) hit Dell XPS 15's **`SEN6 >= 65 °C` EC 400 MHz CPU hysteresis brake**, spending **31–39% of wall time** crawling at `9–11 t/s` (`docs/2026-12-18_qwen38-thermal-operating-points.md`, `docs/2026-12-20_handover_nemochonk-round3.md`).

**Hypotheses to test:**
1. **Static vs adaptive CPU worker stepping on sustained NemoChonk (`UD-Q4_K_XL` and `ncx`) & Qwen4:**
   - Measure 4,500-token sustained thinking + 10-turn coding workload with `--cpu-threads 6` vs `8` vs `10` (NemoChonk) and `--pool-workers 3` vs `4` vs `5` (Qwen4) — check total wall time & brake %.
   - Prototype an opt-in thermal governor (`STRATA_THERMAL_SEN6_MAX=63.5` or a lightweight external/in-engine `SEN6` reader): when `SEN6 >= 62.5 °C`, step active CPU worker threads down (`10 → 6 → 4`) and/or insert a tiny `1–3 ms` inter-token yield above `63.5 °C` so `SEN6` plateaus at `63–64 °C` (**0 s of 400 MHz hysteresis brake!**).
2. **Combined GPU clock/power operating point (`scripts/sen6-test-gpu-cpu-cap.sh`) on NemoChonk:**
   - On Qwen3.8, `1200/5501 MHz + 24 W` GPU cap lifted sustained decode from `22.7 → 27.4 t/s` (`9.4%` brake vs `28%`) because lower GPU heat gave the CPU +11 W inside the shared ~48 W `SEN6` thermal envelope. We have **never** tested a `24–28 W` GPU cap on NemoChonk (which is heavily CPU-bound on DDR5)!

**Relevant files:**
- `scripts/sen6-test-gpu-cpu-cap.sh`
- `bench/nc-run-monitored.py` & `bench/strata-throttle-trace.py`
- `docs/2026-12-18_qwen38-thermal-operating-points.md`
- `~/DEV/AI/engines/Strata-track-a/nc_cpu_mxfp4.cpp` (CPU pool dispatch)
- `~/DEV/AI/engines/Strata/engine/src/nemochonk/ncx/ncx_cpu_expert.cpp`

**Acceptance criterion:** ≥10% reduction in total wall time on the 4.5k sustained thinking benchmark or multi-task PatchEval subset (`t7`, `t8`, `t10`) with zero quality loss.

---

## Track 2 (Biggest New `v0.2.39` Angle): NemoChonk GSQ-RCO GGUF (`IQ3_XXS`/`IQ3_S`) + `ncx` AVX-VNNI IQ Kernels + `Ultra.strata`

**Why:** Strata `v0.2.39` (`3504e40c0`, `7e0888e1b`) added cleanroom **GSQ-RCO GGUF (`IQ1_M..IQ4_XS`, `Q4_K`) CUDA dp4a/TC/R4 + AVX2/AVX-512 CPU kernels + DMTP-5 + Vision** to `ncx`!
- Unlike `Compact.strata` (`S2_E8P` FWHT128 rotation destroys ReLU² sparsity, `KL 0.042`), GSQ-RCO GGUFs keep **85.6% ReLU² zero-block skipping** (`nz32` is already wired in `engine/src/nemochonk/ncx/ncx_cpu_expert_iq_avx2.cpp:55-413`!).
- **Missing piece in upstream `v0.2.40`:** `engine/src/nemochonk/ncx/ncx_cpu_expert_iq_avx2.cpp` has **zero AVX-VNNI (`_mm256_dpbusd_avx_epi32`) path** (verified `grep dpbusd` = 0 hits — only plain AVX2 `vpmaddubsw + vpmaddwd` and AVX-512). Adding a runtime-dispatched AVX-VNNI path (mirroring `#10604`'s clean pattern) is a natural upstream PR!

**Concrete steps:**
1. Check Hugging Face (`ISTA-DASLab` / `strata-engine`) for any published **NemoChonk-Nano-95B GSQ-RCO `IQ3_XXS` / `IQ3_S` / `IQ2_S` GGUF** (and check `terminal/` catalog in `~/DEV/AI/engines/Strata` for the exact HF repo/filename!).
2. If available (and fits comfortably on 283 GB free disk), download the best quality-per-byte GSQ-RCO GGUF (`IQ3_XXS` or `IQ3_S`) and benchmark on `ncx 0.1.91` (`--ctx 131072 --kv q8_0` + `DMTP5.strata`) vs `Compact.strata` (`39.5 t/s`) and `UD-Q4_K_XL` (`Strata-track-a`, `44.9 t/s` code, `17/20` PatchEval).
3. **Upstream PR candidate:** Implement runtime-dispatched AVX-VNNI (`vpdpbusd`) in `ncx_cpu_expert_iq_avx2.cpp` (guarded by `cpu_has("avxvnni")` + `check_isa_guard.py`), benchmark with `ncx_cpu_expert_test` + cooled 2-pass `ncx bench`/`spec2` ABBA, and submit PR to `Niko1221/Strata`.
4. **Also deferred from `v0.2.38`:** Optionally test `NemoChonk-Nano-95B-A7B-Ultra.strata` (much higher MXFP4 share than `Compact.strata`, where `#10604` `avxvnniq` hits `+16.6%` to `+28.2%` over `avx2q`) if GSQ-RCO GGUF does not supersede it.

**Relevant files:**
- `~/DEV/AI/engines/Strata/engine/src/nemochonk/ncx/ncx_cpu_expert_iq_avx2.cpp`
- `~/DEV/AI/engines/Strata/engine/src/nemochonk/ncx/ncx_cpu_expert_iq.hpp`
- `~/DEV/AI/engines/Strata/engine/src/nemochonk/ncx/ncx_pack.cpp` (lines `476–599`)
- `~/DEV/AI/engines/Strata/terminal/` (grep `gsqrco` / `nemochonk` for official catalog URLs)

---

## Track 3 (Clean Upstream PRs + Tuning): Hybrid Intel P+E Pool Fix (`q4_lite`) & `ncx 0.1.91` Serve Tuning

### 3A. Qwen4 (`q4_lite`) Hybrid Intel P+E CPU Pool & Prefill Recovery
- **Finding from `v0.2.40`:** Default `pool_plan.hpp:103-108` picks `p_cores - 1 + e_cores / 2` (`9` workers = `5P + 4E` + host on P0), which runs at **`115 µs/expert` (`10.3 GB/s`)**, vs **`51 µs/expert` (`23.2 GB/s`, 2.25× faster!)** with `--pool-affinity p-cores --pool-workers 5` because E-cores stall the uniform per-layer barrier.
- **Ideas to investigate:**
  1. Inspect `engine/src/kernels/cpu/pool.cpp` (`ExpertPool::worker`) to see if tasks are statically split or work-stolen — why do 4 E-cores make 6 P-cores **2.25× slower**? (Likely either static equal row chunks or E-core straggler on the final `P1/P2` chunk + `30` tasks/phase vs `18`!)
  2. Test whether **P-cores-only default** (when `p_cores >= 4 && e_cores > 0`) OR **smaller dynamic chunks / work-stealing** fixes the 2.25× slowdown across hybrid Intel CPUs cleanly (check `pool_plan_test.cpp` first!).
  3. Also check `engine/src/quant/x86/dot_avx2.cpp:654` (`dot_iq3_xxs_q8_K_opt` / `_x4_avx2`) vs `engine/src/kernels/cpu/iq_avx2.cpp` (which already has `STRATA_AVXVNNI`): confirm `q4_lite` is hitting the AVX-VNNI path on `IQ3_XXS` CPU misses and check if `PREFILL=4096` vs `8192` / `STRATA_PREFILL_CPU_SHARE_MAX` can recover the `-78 tok/s` 5.3K prefill gap (`1,567` vs stock `1,645`) without losing any of our `88.8 t/s` decode!

### 3B. NemoChonk `ncx 0.1.91 + #10604` Serve-Mode Tuning Sweep
We tested `ncx 0.1.91` at defaults (`10` unpinned threads, `reserve 0.375 GiB`, `NCX_CPU_ADMIT=2`, `bench` / `spec2`), but haven't swept the serve-mode knobs for our 8 GB laptop:
- `--cpu-threads` (`6` P-cores vs `10` vs `12` vs `14`) — remember on `Strata-track-a`, `10` beat `14` on sustained runs and P-core pinning hurt `nc_*`, check whether `ncx` behaves the same!
- `NCX_CPU_ADMIT` (`1` vs `2` vs `3`) and `--vram-reserve-mib` (`256` vs `384`).
- **New `v0.2.39` `NCX_GPU_SAMPLE=1`** (`096ea4762` portable GPU logit filter) in `ncx serve` with `temp=1.0, min_p=0.005` (PatchEval sampling settings — verify zero CPU-sampler fallback!).
- `NCX_KEEP_HOMELESS` & `NCX_MTP_HOT_EXPERTS` (`64` vs `32` vs `96` to trade DMTP-5 VRAM for trunk expert slots).

---

## Track 4 (`Strata-track-a` `UD-Q4_K_XL`): 16K/32K Frequency-Sorted MXFP4 Draft Shortlist (`+3–5 t/s` Lossless)

**Why:** On our highest-quality coding model (`UD-Q4_K_XL`, `17/20` PatchEval), `STRATA_NC_MTP_SHORT_VOCAB=65536` slices Tekken rows `0..65535` of `Q8_0` `output.weight`, costing `1.25 ms` per draft token (`3.75 ms` for depth 3), whereas `Compact.strata`'s frequency-sorted MXFP4 `Draft32K` runs in **`0.30 ms`**.
- **Idea:** At startup in `Strata-track-a`, quantize the top 16K or 32K Tekken rows of `output.weight` into MXFP4 (`~25–51 MiB` VRAM, ~0.15 s at load) and use it exclusively for the draft `lm_head` (target verification remains 100% full-vocab `Q8_0` → **strictly lossless**).
- **Expected gain:** Cuts draft `lm_head` from `3.75 ms → ~0.45–0.90 ms`, lifting `CODE_NEW` from **`44.9 → ~48–50 t/s`**.
- *(Only pursue if Track 2 GSQ-RCO GGUF on official `ncx` doesn't already beat `Strata-track-a` in both speed and PatchEval quality!)*

---

## Track 5 (Real-World Validation): Long-Context 64K–159K Gate & `pi v1.11.0+` Agent Check

1. **Qwen4 `v0.2.40` (`0.1.92 + #10852 + #11104`) long-context check:** Verify our new `88.8 t/s` daily driver (`launchers/qwen4-35b-strata-official-serve.sh`) maintains `0` KV overflows and `4/4` needle recall through 159K context (last checked on `v0.2.32` `0.1.81`).
2. **`pi` CLI upgrade (`1.10.0 → 1.11.0+`):** Check if `pi v1.11.0+` is out and test tool-calling / codemode stability & wall-clock speed against both Qwen4 (`0.1.92`) and NemoChonk (`UD-Q4_K_XL` vs `ncx 0.1.91`).

---

## Recommended Starting Order for the Next Session

1. **Start with a 5-minute reconnaissance:** Check `gpu_unlock`, check if `#10604` / `#10852` / `#11104` got maintainer feedback, and check HF / Strata catalog for NemoChonk GSQ-RCO GGUFs (Track 2).
2. **Pick ONE primary track per session** so measurements stay crisp and clean:
   - **Want highest real-world coding speed immediately?** → **Track 1** (Dell `SEN6` thermal pacing + `24–28 W` GPU cap on NemoChonk sustained 4.5k & PatchEval `t7/t8/t10`).
   - **Want biggest leap in official upstream `ncx` + a high-impact PR?** → **Track 2** (NemoChonk GSQ-RCO GGUF + AVX-VNNI for `ncx_cpu_expert_iq_avx2.cpp`) or **Track 3A** (`q4_lite` hybrid Intel P+E 2.25× CPU-pool root-cause fix).
3. **House rules reminder:** State expected wall time + absolute local-time ETA before every benchmark, cool to `SEN6 <= 56 °C / CPU <= 62 °C` between runs, and record any rejected ideas in `docs/evaluated-alternatives.md`.
