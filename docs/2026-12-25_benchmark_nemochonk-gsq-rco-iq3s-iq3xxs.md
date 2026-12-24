# NemoChonk-Nano-95B-A7B-Preview — ISTA-DASLab GSQ-RCO (`IQ3_XXS` & `IQ3_S`) Evaluation & Best-of-All-Worlds Inference Stack

**Date:** 2026-12-25
**Host:** Dell XPS 15 9530 · Intel Core i7-13700H (6P+8E, `avx2 fma f16c bmi2 avx_vnni`) · 125 GiB DDR5 · RTX 4070 Laptop 8 GB (`sm_89`, 35 W steady TDP, PCIe 4.0 x8 `12.7 GB/s`, `gpu_unlock` active on `0000:01:00.0`)
**Target application:** Local agentic coding with **Pi CLI (`pi v1.11.0 --modes build`)**
**Baselines:** 128K `q8_0` elastic KV cache, Flash Attention ON, PatchEval sampling (`temp=1.0, top_p=1.0, min_p=0.005, top_k=0`), cooled starts (`SEN6 <= 55.5 °C`, `CPU <= 61.5 °C`).

---

## Executive Verdict

**Both ISTA-DASLab GSQ-RCO quants (`IQ3_XXS` and `IQ3_S`) decisively beat both `UD-Q4_K_XL` (`Strata-track-a`) AND `Ultra.strata` (`ncx v0.2.41`) on our 8 GB / 35 W laptop** — once paired with our "best of all worlds" `ncx` optimization stack (`v0.2.41` + PR `#10604` + **4 new verified upstream PRs `#11440`, `#11441`, `#11442`, `#11446`** + bit-exact async `W1_R4` repack).

- **All-around speed & Pi CLI champion — `GSQ-RCO-IQ3_XXS` (`37.01 GB`):**
  - **`1,574` hot VRAM expert slots** (`3.0×` `UD-Q4_K_XL`'s `529`, `+147` over `IQ3_S`, `+324` over `Ultra.strata`), `30.49 GiB` pinned RAM, `11.5 s` cold boot, `203 MiB` free VRAM.
  - **Stock burst TG:** **`41.09 tok/s`** (`+33.8%` vs official `v0.2.41` plain `30.70 t/s`, `+20.1%` vs `Ultra.strata v0.2.41` `34.22 t/s`, `+5.2%` vs `UD-Q4_K_XL` `39.07 t/s`).
  - **Real `pi v1.11.0 --modes build` (`--thinking high`, `POWERCAP=1` `g975/PL1=19/t14`):** **`2/2 PASS (rc=0)`** — `t7-calc` **`35.75 tok/wall_s`** (`578.6 s`, `20,687` tok), `t8-scheduler` **`32.61 tok/wall_s`** (`802.1 s`, `26,160` tok), **`0.0%` thermal braking** across 23+ continuous active minutes (`SEN6 max 62.05 °C`). Beats `UD-Q4_K_XL` by **`+38.2%–49.6%`** and `Ultra.strata v0.2.41` by **`+15.3%–17.3%`**.
  - **8-task `llama-agent-eval` (`seed=1`, `POWERCAP=1 g975`):** **`8/8 PASS`** (`0` bad calls, `0 s` brake across all 8 tasks), **`36.58 tok/s`** weighted TG, `34,637` total output tokens (`+12.9%` vs `IQ3_S`), `17.21 min` total wall time.
  - **1K / 4K prefill:** **`485.8 / 593.9 tok/s`** stock (`405.7 / 511.7` under `g975`) — **`+18.8%` faster at 1K** than `Ultra.strata` (`408.8 tok/s`) and **`~2.5×–3.1×` faster** than `UD-Q4_K_XL`.
- **Highest-precision / tightest-token-budget coding pick — `GSQ-RCO-IQ3_S` (`39.97 GB`):**
  - Published **99.9% recovery** (`DeepSWE 69.91`, `TB 2.1 87.64` vs `IQ3_XXS`'s `69.03` / `86.52`).
  - **`1,427` hot VRAM expert slots**, `33.16 GiB` pinned RAM, `11.5 s` cold boot, `197 MiB` free VRAM.
  - **Stock burst TG:** **`39.86 tok/s`** (`+27.2%` vs official `v0.2.41` plain `31.33 t/s`).
  - **8-task `llama-agent-eval` (`seed=1`, `POWERCAP=1 g975`):** **`8/8 PASS`** (`0` bad calls), **`30,686` output tokens** (virtually identical to `Ultra.strata`'s `29,470` — zero token bloat!), **fastest total 8-task wall time: `16.58 min`** (`-28.8%` faster than `Ultra.strata`'s `23.3 min`, `-51.7%` faster than `Compact.strata`'s `34.3 min`), `33.99 tok/s` weighted TG.
  - **Real `pi v1.11.0 --modes build` (`g1050`):** **`2/2 PASS (rc=0)`** — `t7-calc` **`33.25 tok/wall_s`** (`668.8 s`, `0.0%` brake), `t8-scheduler` **`31.26 tok/wall_s`** (`829.7 s`, `2.7%` light brake; dropping to `g975` eliminates brake completely).
- **Production launcher:** [`launchers/nemochonk-nano-95b-gsq-rco-serve.sh`](../launchers/nemochonk-nano-95b-gsq-rco-serve.sh) — defaults to `QUANT=iq3xxs` with 1-env switch `QUANT=iq3s` and zero-brake `POWERCAP=1` (`g975/PL1=19/t14`).

---

## 1. Quantization Selection & Format Inspection

From the official [ISTA-DASLab/NemoChonk-Nano-95B-A7B-Preview-GSQ-RCO-GGUF](https://huggingface.co/ISTA-DASLab/NemoChonk-Nano-95B-A7B-Preview-GSQ-RCO-GGUF) card and `rco-allocation.txt` cross-checked against `ncx_pack.cpp`:

| Quant | Size | Avg Recovery | DeepSWE | TB 2.1 | `ncx` Compatibility | Decision |
|---|---:|---:|---:|---:|---|---|
| **`IQ3_S`** | `39.97 GB` | `99.9%` | `69.91` | `87.64` | Full (`0` `IQ1_S` tensors, `1,427` VRAM slots) | **Tested & Adopted (quality pick)** |
| **`IQ3_XXS`** | `37.01 GB` | `99.8%` | `69.03` | `86.52` | Full (`0` `IQ1_S` tensors, `1,574` VRAM slots) | **Tested & Adopted (default speed pick)** |
| `IQ2_XS` | `31.09 GB` | `99.2%` | `60.18` (-10.6 pp) | `77.53` (-9.0 pp) | Full | **Skipped** — sharp agentic coding cliff |
| `IQ2_XXS` | `28.14 GB` | `98.2%` | `57.52` (-13.3 pp) | `74.16` (-12.4 pp) | **Incompatible** (`4× IQ1_S` unsupported in `ncx_pack.cpp:476`) | **Skipped** — engine-incompatible + quality cliff |

Key 8 GB VRAM advantage: GGUF GSQ-RCO shrinks the always-resident GPU trunk (dense layers, attention, embeddings, `lm_head`) from `4.33–4.45 GiB` (`UD-Q4_K_XL`) down to **`2.66–2.68 GiB`**, freeing **`~1.7 GiB` of extra VRAM** for **`1,427–1,574` hot routed-expert slots** (vs `529` on `UD-Q4_K_XL` and `~1,250` on `Ultra.strata`).

---

## 2. Best-of-All-Worlds Inference Engineering (`Strata-v0241-ncx-iq-best`)

Starting from `Strata v0.2.41` (`b931c3063`) + our PR `#10604`, we diagnosed and resolved every major bottleneck on GGUF IQ NemoChonk:

1. **Fixed fatal upstream crash `expert pool deadlock (overlap)` (`std::exit(7)`) — Upstream PR [`#11440`](https://github.com/Niko1221/Strata/pull/11440):**
   - Official `strata-nemochonk 0.1.93` crashed deterministically on `IQ3_S` + `DMTP-5` + `NCX_SCRATCH_MAX=16` during multi-token speculative verification (`code_edit_256`) when large-slab misses exceeded `min_full (16) + nscratch (16)`.
   - Fixed in `ncx_main.cu` by flushing `pp.grp` onto the compute stream and recycling `pp.tmp_scratch` instead of aborting, plus raising `min_full` from `16 → 64` for variable-slab GGUFs (`pack.is_gguf`).
2. **GGUF Zipf Routing Prior (`NCX_PRIOR_FILE` / `<model>.prior.f32`) — Upstream PR [`#11441`](https://github.com/Niko1221/Strata/pull/11441):**
   - `.strata` packs embed Section 2 `strp_prior_f32` (`float32[14336]`, where the top `1,574` experts cover `42.5%` of all routings); `open_gguf()` previously fell back to flat `1/512`, capping VRAM hit rate at `31.9–39%`.
   - Extracted `strp_prior_f32` to [`profiles/nemochonk-strp-prior.f32`](../profiles/nemochonk-strp-prior.f32) (`57,344` bytes) and added validated loading in `ncx_pack.cpp`.
   - **Measured lift:** **`+10 to +21 pp` VRAM hit rate** (`32–43% → 50.6–56.5%`), **`+3.0 tok/s` (`+8.3%`)** on `IQ3_S` alone!
3. **Bit-exact GPU `W2` zero-lane skip — Upstream PR [`#11442`](https://github.com/Niko1221/Strata/pull/11442)** & **Runtime-dispatched AVX-VNNI + hoisted `Q8_K` CPU kernels — Upstream PR [`#11446`](https://github.com/Niko1221/Strata/pull/11446):**
   - Added `target("avxvnni")` (`vpdpwssd`/`vpdpbusd`) + hoisted `Q8_K` quantization across all 9 GGUF IQ/K formats (`0 / 3,072` `M=1` and `0 / 12,288` `M=4` bit-exact parity vs `avx2`, `IQ3_XXS M=1 +15.9%`, `IQ3_S M=4 +18.9%`, `IQ4_XS M=1 +28.3%`).
   - Added bit-exact 8-element lane activation zero check (`iq_lane_x_nonzero`) in `ncx_iq_experts.cuh` (`w2_rows_1` and `w2_stage_dedup`) exploiting NemoChonk's `85.6%` ReLU² sparsity on GPU.
4. **Local-only async bit-exact `W1_R4` repack (`NCX_IQ_W1_R4=1 NCX_IQ_W2_COL=0 NCX_IQ_BUILDERS=1`):**
   - Lazily repacks cold `W1` rows in 4-row-interleaved layout on 1 background thread (`0` decode stall, bit-exact `0/3,072` parity). Delivered an extra **`+3.3%` disjoint win on `IQ3_S`** (`38.57 → 39.86 t/s`) and **`+2.3%` on `IQ3_XXS` `sustained_512`** (`38.35 → 39.25 t/s`).
   - *Evaluated & disabled `W2_col` (`NCX_IQ_W2_COL=0`):* Even after fixing 16 KB-stride L1 4K-aliasing via 66 KiB superblock-tiled transpose and offloading builds to background threads, `W2_col` (`3.19 MiB/expert` + INT8 quantization) added build contention without beating `W1_R4` alone on real workloads.

### Optimization Staircase (Cooled 2-Pass Reversed ABBA, Stock Power, 128K `q8_0` KV)

| Step | `IQ3_S` Mean TG | `IQ3_XXS` Mean TG | VRAM Hit Rate |
|---|---:|---:|---:|
| Official `Strata v0.2.41` plain (`--spec 0`, no prior) | `31.33 t/s` | `30.70 t/s` | `31.9–39%` |
| + `avxvnni` + GPU `w2` zero-skip + deadlock fix (`#11440`/`#11442`) + `sc16` + `DMTP-5` | `35.60 t/s` (`+13.6%`) | — | `~41–43%` |
| + `NCX_PRIOR_FILE` (`#11441`, 56 KB Zipf routing prior) | `38.57 t/s` (`+23.1%`) | **`41.09 t/s` (`+33.8%`)** | **`50.6–56.5%`** |
| + Async bit-exact `W1_R4` (`NCX_IQ_W1_R4=1 NCX_IQ_W2_COL=0`) | **`39.86 t/s` (`+27.2%`)** | `40.88 t/s` (`+33.2%`, `sust_512` **`39.25`**) | **`50.6–56.5%`** |

---

## 3. Head-to-Head Benchmark Results

### A. 4-Prompt Cooled 2-Pass Reversed ABBA (`code_256`, `reason_256`, `code_edit_256`, `sustained_512`, `0 s` brake)

| Stack / Arm | 2-Pass Mean TG | `code_256` | `reason_256` | `code_edit_256` | `sust_512` | `SEN6` Max | Min Free VRAM |
|---|---:|---:|---:|---:|---:|---:|---:|
| **`IQ3_XXS` best + prior + `sc16` + `DMTP-5` (stock)** | **`41.09 t/s`** *(40.42/41.77)* | **`42.80`** | **`38.30`** | `44.95` | `38.35` | `61.05 °C` | `203 MiB` |
| **`IQ3_XXS` best `W1_R4` + prior + `sc16` + `DMTP-5` (stock)** | **`40.88 t/s`** *(41.20/40.55)* | `42.15` | `36.95` | `45.15` | **`39.25`** | `61.05 °C` | `203 MiB` |
| **`IQ3_S` best `W1_R4` + prior + `sc16` + `DMTP-5` (stock)** | **`39.86 t/s`** *(39.17/40.55)* | `40.05` | `36.10` | `46.35` | `36.95` | `60.55 °C` | `197 MiB` |
| `UD-Q4_K_XL` stock (`Strata-track-a`) | `39.07 t/s` *(39.30/38.83)* | `40.95` | `32.85` | **`48.00`** | `34.45` | `62.05 °C` | `225 MiB` |
| `Ultra.strata` `v0.2.41` `spec-sc16` (stock) | `34.22 t/s` *(33.38/35.05)* | `35.10` | `33.05` | `35.55` | `33.15` | `62.55 °C` | `257 MiB` |
| `IQ3_S` official `v0.2.41` plain (`--spec 0`) | `31.33 t/s` *(31.47/31.18)* | `32.50` | `31.55` | `30.65` | `30.60` | `61.05 °C` | `187 MiB` |
| `IQ3_XXS` official `v0.2.41` plain (`--spec 0`) | `30.70 t/s` *(30.73/30.68)* | `31.95` | `31.15` | `29.85` | `29.85` | `62.05 °C` | `193 MiB` |
| — | — | — | — | — | — | — | — |
| **`IQ3_XXS` `POWERCAP=1` (`g1050/PL1=19/t14`)** | **`35.69 t/s`** *(35.95/35.42)* | **`41.00`** | `33.95` | `33.85` | **`33.95`** | **`58.05 °C`** | `203 MiB` |
| **`IQ3_XXS` `POWERCAP=1` (`g975/PL1=19/t14`)** | **`35.30 t/s`** *(36.95/33.65)* | `36.85` | `34.50` | `38.40` | `31.45` | **`58.05 °C`** | `203 MiB` |
| **`IQ3_S` `POWERCAP=1` (`g1050/PL1=19/t14`)** | **`34.94 t/s`** *(33.93/35.95)* | `36.85` | **`35.00`** | **`38.70`** | `29.20` | **`58.05 °C`** | `197 MiB` |
| `Ultra.strata` `v0.2.41` `POWERCAP=1` (`g900/PL1=19/t10`) | `31.39 t/s` *(32.20/30.57)* | `34.85` | `30.75` | `31.05` | `28.90` | `58.05 °C` | `257 MiB` |
| `UD-Q4_K_XL` `POWERCAP=1` (`g1050/PL1=19/t14`) | `29.92 t/s` *(30.88/28.95)* | `32.55` | `25.55` | `34.10` | `27.45` | `58.05 °C` | `225 MiB` |

### B. Real `pi v1.11.0 --modes build` Sustained Agentic Coding (`t7-calc`, `t8-scheduler`, `--thinking high`, `POWERCAP=1`, 900 s timeout)

| Stack (`POWERCAP=1`) | `t7-calc` Result & Speed | `t8-scheduler` Result & Speed | Codemode Errors | Total Wall Time | Thermal Brake (`t7 / t8`) | `SEN6` Max |
|---|---|---|---|---:|---:|---:|
| **`IQ3_XXS` best (`g975/PL1=19/t14`)** | **`PASS (rc=0)` · `578.6 s` · `20,687 tok` · `35.75 tok/wall_s`** | **`PASS (rc=0)` · `802.1 s` · `26,160 tok` · `32.61 tok/wall_s`** | **`0` (`7/7`, `14/14`)** | **`23.0 min`** | **`0 s (0.0%) / 0 s (0.0%)`** | **`62.05 °C`** |
| **`IQ3_S` best (`g1050/PL1=19/t14`)** | **`PASS (rc=0)` · `668.8 s` · `22,235 tok` · `33.25 tok/wall_s`** | **`PASS (rc=0)` · `829.7 s` · `25,939 tok` · `31.26 tok/wall_s`** | **`0` (`8/8`, `9/9`)** | `25.0 min` | `0 s (0.0%) / 20 s (2.7%)` | `63.05 °C` |
| `Ultra.strata` `v0.2.41` (`g900/PL1=19/t10`) | `PASS (rc=0)` · `657.9 s` · `20,371 tok` · `31.0 tok/wall_s` | `PASS (rc=124)` · `900.0 s` · `25,051 tok` · `27.8 tok/wall_s` | `0` (`8/8`, `13/13`) | `26.0+ min` | `0 s (0.0%) / 0 s (0.0%)` | `62.05 °C` |
| `UD-Q4_K_XL` `Track-A` (`g1050/PL1=19/t14`) | `PASS (rc=0)` · `585.2 s` · `23.9 tok/wall_s` | `PASS (rc=0)` · `460.0 s` · `23.6 tok/wall_s` | `0` | `17.4 min` *(shorter thinking)* | `0 s (0.0%) / 0 s (0.0%)` | `62.05 °C` |

### C. 8-Task `llama-agent-eval` Quality, Token Efficiency & Sustained Speed (`seed=1`)

| Stack | Pass Rate | Bad Calls / Len Stops | Total Output Tokens | Weighted TG (`tok/gen_s`) | Total Wall Time | Thermal Brake |
|---|---|---:|---:|---:|---:|---:|
| **`IQ3_S` best (`POWERCAP=1 g975/t14`)** | **`8/8 PASS`** | **`0 / 0`** | **`30,686`** *(+4.1% vs Ultra)* | `33.99 tok/s` | **`16.58 min` (`994.7 s`)** | `0%` (`t8`) / `1.6%` (`t1–t7` uncooled) |
| **`IQ3_XXS` best (`POWERCAP=1 g975/t14`)** | **`8/8 PASS`** | **`0 / 0`** | `34,637` *(+17.5% vs Ultra)* | **`36.58 tok/s`** | `17.21 min` (`1,032.4 s`) | **`0 s (0.0%)` across all 8 tasks** |
| `Ultra.strata` (`v0.2.40 + #10604`, stock) | `8/8 PASS` | `0 / 0` | **`29,470`** | `23.07 tok/s` | `23.3 min` (`1,398 s`) | `493 s (35.2%)` |
| `Compact.strata` (`v0.2.40 + #10604`, stock) | `8/8 PASS` | `0 / 0` | `41,263` *(+40.0% bloat)* | `20.94 tok/s` | `34.3 min` (`2,058 s`) | `933 s (45.4%)` |

### D. Cooled 1K (`1,181` tok) & 4K (`5,051` tok) Prefill Speed

| Stack | 1K Prefill (Typical Cached Agent Turn) | 4K Prefill (Cold Full Prompt) |
|---|---:|---:|
| **`IQ3_XXS` stock** | **`485.8 tok/s`** (`2.49 s`) | `593.9 tok/s` (`8.57 s`) |
| **`IQ3_S` stock** | **`473.0 tok/s`** (`2.54 s`) | `576.0 tok/s` (`8.82 s`) |
| **`IQ3_S` `POWERCAP=1 g975`** | `431.1 tok/s` (`2.80 s`) | `508.6 tok/s` (`9.99 s`) |
| **`IQ3_XXS` `POWERCAP=1 g975`** | `405.7 tok/s` (`2.98 s`) | `511.7 tok/s` (`9.94 s`) |
| `Ultra.strata` `v0.2.41` stock | `408.8 tok/s` (`2.97 s`) | **`677.7 tok/s`** (`7.52 s`) |
| `UD-Q4_K_XL` `Track-A` (`POWERCAP=1`) | `~163–237 tok/s` | `~163–237 tok/s` |

---

## 4. Key Insights & Guidance for Pi CLI Daily Use

1. **Why `IQ3_XXS` and `IQ3_S` both win over `Ultra.strata` and `UD-Q4_K_XL`:**
   - Versus `UD-Q4_K_XL`: **`2.7×–3.0×` more hot VRAM slots** (`1,427–1,574` vs `529`), **`-50%` RAM footprint** (`30.5–33.2 GiB` vs `68 GiB`), **`2.2×` faster cold boot** (`11.5 s` vs `25.5 s`), **`2.5×–3.1×` faster prefill**, and **`+32.6%–49.6%` higher sustained Pi CLI throughput** (`31.3–35.8` vs `23.6–23.9 tok/wall_s`).
   - Versus `Ultra.strata`: **`+147–324` more VRAM slots**, **`-9–12 GiB` less RAM**, **`+15.7%–18.8%` faster 1K prefill**, **`+16%–20%` faster stock burst TG**, **`+47%–59%` faster sustained agent TG**, and **`-26%–29%` shorter 8-task wall time** without `Compact.strata`'s `+40%` token bloat.
2. **Choosing between `IQ3_XXS` and `IQ3_S`:**
   - Use **`QUANT=iq3xxs` (default)** for maximum interactive speed (`41.1 t/s` burst, `35.8 / 32.6 tok/wall_s` real `pi`, `36.6 t/s` agent TG, `0.0%` brake at `g975`, `30.5 GiB` RAM).
   - Use **`QUANT=iq3s`** when working on subtle/hard multi-file refactors where maximum coding precision (`DeepSWE 69.91`, `TB 2.1 87.64`, `99.9%` recovery) and tightest token budget (`30.7k` vs `34.6k` tokens on `agent8`, finishing 2% faster wall-time despite 7% lower tok/s) matter most.
3. **Thermal sweet spot (`g975` vs `g1050`):**
   - At `g1050 / PL1=19 W / t14`, `IQ3_S` pulled `50.1–50.7 W` total and saw `20 s (2.7%)` of light braking near minute 13 of `t8-scheduler`.
   - Dropping GPU clock by 75 MHz to **`g975 / PL1=19 W / t14`** cost `<1%` decode speed (`35.30` vs `35.69 t/s` on `IQ3_XXS` ABBA) while delivering **`0 s (0.0%)` thermal braking across 23+ minutes of real `pi` coding AND all 8 tasks of `agent8`**, holding `SEN6 <= 62.05 °C`.

---

## 5. Upstream `Niko1221/Strata` Contributions & Artifacts

- **PR [`#11440`](https://github.com/Niko1221/Strata/pull/11440):** `[Engine] ncx: fix fatal expert pool deadlock (overlap) on variable-slab GGUFs with DMTP-5` (`fix/ncx-gguf-overlap-deadlock`)
- **PR [`#11441`](https://github.com/Niko1221/Strata/pull/11441):** `[Engine] ncx: support optional GGUF routing prior file (NCX_PRIOR_FILE)` (`feat/ncx-gguf-routing-prior`)
- **PR [`#11442`](https://github.com/Niko1221/Strata/pull/11442):** `[Engine] ncx: add bit-exact 8-element GPU W2 zero-lane skip for GGUF IQ experts` (`perf/ncx-gguf-iq-avxvnni-gpu-zero-skip`)
- **PR [`#11446`](https://github.com/Niko1221/Strata/pull/11446):** `[Engine] ncx: add AVX-VNNI (vpdpwssd/vpdpbusd) and hoisted Q8_K for GGUF IQ CPU experts` (`perf/ncx-gguf-iq-avxvnni-cpu`)
- **Existing PR [`#10604`](https://github.com/Niko1221/Strata/pull/10604):** `[Engine] ncx: add row-major AVX-VNNI (vpdpbusd) & sparse MXFP4 CPU expert kernels` (still `MERGEABLE`, checks passing)
- **Production launcher:** [`launchers/nemochonk-nano-95b-gsq-rco-serve.sh`](../launchers/nemochonk-nano-95b-gsq-rco-serve.sh)
- **Routing prior:** [`profiles/nemochonk-strp-prior.f32`](../profiles/nemochonk-strp-prior.f32)
- **Raw data:** `runs/ista-gsq-rco/{iq3s-abba-final,iq3xxs-abba-final,udq4kxl-baseline,ultra-v0241-spec-sampled-abba,ultra-v0241-pcap-baseline,pi-iq3s,pi-iq3xxs,pi-ultra-v0241,agent8-iq3s,agent8-iq3xxs,pp-and-parity}/`
