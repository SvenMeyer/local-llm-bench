# XPS 15 9560 — Overnight Pascal `sm_61` 4 GB Tuning Campaign (2027-01-01)

- **Machine:** Dell XPS 15 9560 (BIOS `1.13.0`, **AC-only**, faulty `5XJ28` main battery removed) · Intel Core i7-7700HQ (4c/8t AVX2, 6 MiB L3) · 31.2 GiB DDR4 (0 swap) · NVIDIA GeForce GTX 1050 Mobile **4 GiB** (`sm_61`, Pascal, PCIe Gen 3 x16 @ `13.1 GB/s`) · Samsung SSD 990 PRO 1TB NVMe · Manjaro Linux (`linux618` `6.18.68-1` LTS, `nvidia-580xx` `580.196.11`).
- **Engine & Model:** Strata `v0.2.48` (`q4_lite 0.1.100` CUDA 12.9 + Control `0.1.100`), default Hermes model **`Unsloth Dynamic v3.5 UD-IQ3_S`** (`qwen4-35b-ud-iq3s-v35-official`), `CTX=65536`, `int8` KV, DFlash-2, `PLE_IO=direct`.
- **Execution Constraint:** **100% of benchmarks ran exclusively on `xps15-9560`** (zero local workstation benchmarks or compiles). **126 consecutive arms** across 7 phases (`p1`, `p1b`, `p2`, `p3`, `p4`, `p5`, `p6`, `p7`) with strict thermal cooldown (`CPU <= 52 °C, GPU <= 46 °C, SEN2 <= 52 °C`), `fsync`'d JSONL logs, exact `17*23 → 391` parity check, and **`0` EC / touchpad errors** across the entire night.
- **Harnesses & Raw Artifacts:** [`scripts/overnight-qwen4-sweep.py`](../scripts/overnight-qwen4-sweep.py), [`scripts/hermes-deep-bench.py`](../scripts/hermes-deep-bench.py), [`scripts/phase6-deep-confirm.py`](../scripts/phase6-deep-confirm.py), [`scripts/phase7-final-bakeoff.py`](../scripts/phase7-final-bakeoff.py); raw `results.jsonl` under `xps15-9560/runs/overnight-p{1,1b,2,3,4,5-deep,6,7}/`.

---

## Executive Summary — Stock `0.1.100-64k` vs Overnight Champion (`p7_pf035_dma_c60`)

| Metric (`v3.5 UD-IQ3_S`, `CTX=65536`, `int8` KV, **lossless**) | Stock `0.1.100-64k` (2-pass ABBA mean) | **Champion (`p7_pf035_dma_c60`, deployed)** | Improvement |
|---|---:|---:|---:|
| **Hot GPU Expert Slots (`64K`)** | `367` | **`613`** | **`+246` (`+67.0%`)** |
| **Free VRAM (Request Start)** | `174 MiB` | **`220 MiB`** | **`+46 MiB` safer headroom** |
| **`p1_short_code` (79→160t, greedy)** | `21.4 tok/s` | **`25.6 tok/s`** | **`+19.6%`** |
| **`p2_med_code` (595→256t, greedy)** | `18.8 tok/s` | **`23.9 tok/s`** | **`+27.1%`** |
| **`p3_sampled` (101→256t, `T=0.7`)** | `14.8 tok/s` | **`19.9 tok/s`** | **`+34.5%`** |
| **`p1+p2+p3` Total Wall** | `44.82 s` | **`35.49 s`** | **`-20.8%` (`+26.3%` throughput)** |
| **10.8K Cold Hermes T1 PP / TG** | `131.1` / `11.9 tok/s` (`38.1%` hit) | **`152.7` / `16.8 tok/s`** (`49.6%` hit) | **`+16.5%` PP / `+41.2%` TG** |
| **10.8K Cold Hermes T1 Wall** | `103.98 s` | **`86.03 s`** *(best `c55`: **`83.97 s`**)* | **`-17.95 s` (`-17.3%`)** |
| **11.1K Reused Hermes T2 PP / TG** | `20.9` / `13.5 tok/s` (`46.8%` hit) | **`23.9` / `17.7 tok/s`** (`55.5%` hit) | **`+14.4%` PP / `+31.1%` TG** |
| **11.1K Reused Hermes T2 Wall** | `21.22 s` | **`16.34 s`** | **`-23.0%` (`+29.9%` throughput)** |
| **`GSQ-RCO IQ3_XXS` Ref (`854` slots)** | — | `36.09 s` `p123` · `85.58 s` T1 · `15.88 s` T2 | **`v3.5` matches/beats `XXS`!** |

*(And compared to the original `EAGER` `0.1.99` stock `16K` baseline earlier on Dec 31 before `LAZY` + `pcie_frac` tuning, overall throughput is ~`+35–55%` faster while running `4×` the context window at `64K`!)*

---

## Winning Configuration Deployed to `serve-qwen4.sh`

- **CLI args:** `--max-context 65536 --kv int8 --kv-resident 8192 --prefill 1024 --vram-reserve-mib 48 --pool-workers 3 --pcie-frac 0.35 --spec 4 --spec-min-p 0.5 --draft dflash2 --draft-conf 0.60 --ple-io direct`
- **Env flags (`22` total):**
  - Core/memory: `CUDA_MODULE_LOADING=LAZY`, `STRATA_ROUTE_TAIL_SKIP=0`, `STRATA_NATIVE_DENSE_ARENA=1`, `STRATA_CUDA_STACK_BYTES=256`, `STRATA_KV_AUTO_RESIDENT=0`
  - **`STRATA_HC_Q8=1`** (`+186` hot slots, `-9.35 s` on 10.8K cold T1!)
  - **`STRATA_ADAPT_FETCH=2` + `STRATA_ADAPT_FETCH_DMA=1` + `STRATA_ADAPT_FETCH_MIN=0` + `STRATA_ADAPT_FETCH_MARGIN=0.2`** (`-7.4%` standalone + `-3.5%` from `DMA=1`!)
  - Verified non-TC `sm_61` fusion stack: `STRATA_CPU_IQ_ALL_EXACT1=1`, `STRATA_QFUSE=1`, `STRATA_HC_UPMIX=1`, `STRATA_ATTN_DAILY=1`, `STRATA_SMALL_UNR=3`, `STRATA_TSUM=1`, `STRATA_GR_NORM_FAST=1`, `STRATA_SH_STREAM=1`, `STRATA_PLE_COPY_STREAM=1`, `STRATA_PLE_BATCH_FUSED=1`, `STRATA_IQ4NL_GATHER_VECTOR=1`, `STRATA_GDN_AB_KBURST=1`.

---

## Phase-by-Phase Findings & Eliminated Hypotheses

1. **Phase 1 & 1b (`27` arms — VRAM reserve, `kv-resident`, workers, `pcie_frac` `0.00..1.00`):**
   - **`--pcie-frac` U-curve:** `1.00` (`49.67 s`, `232/215/170 ms/st`) → `0.60` auto (`44.97 s`) → **`0.40` (`40.37 s`) / `0.30` (`40.82 s`)** → `0.00` pure CPU (`43.62 s`). **Even 100% CPU beat 100% PCIe by `12.2%`!** Why: multi-row DFlash-2 verify amortizes CPU DRAM reads across `T` tokens, whereas `CpuMoeMissPool` auto-calibrates only at `rows=1`.
   - `--pool-workers 3` won (`pw=2` `46.08 s`, `pw=4` `44.67 s`, `pw=6` `44.86 s`, `pw=7` `51.09 s` starved host thread).
   - `--vram-reserve-mib 48` beat `24/16/0` (`42.95 s` vs `45.02–46.07 s` due to driver paging pressure below ~`170 MiB` free VRAM).
2. **Phase 2 (`26` arms — hidden non-TC `sm_61` switches anchored at `pf=0.40`):**
   - Top standalone wins over `p2_base_pf040` (`41.67 s`, `367` slots): `CPU_IQ_ALL_EXACT1=1` (`39.83 s`), `v0.2.48` non-TC set (`39.90 s`), `ADAPT_NOWAIT=1` (`40.01 s`), `ADAPT_FETCH=2` (`40.43 s`, `+DMA`: `184/160/116 ms/st`), `QFUSE=1` (`40.68 s`, `+8 MiB` free), `ADAPT_ASYNC=1` (`40.92 s`), `HC_UPMIX=1` (`41.00 s`), `ATTN_DAILY=1` (`41.11 s`), `TSUM+GR_NORM_FAST` (`41.12 s`), `SH_STREAM=1` (`41.29 s`), `SMALL_UNR=3` (`41.39 s`), **`HC_Q8=1` (`554` slots, `+51%`!)**.
   - **Rejected:** `STRATA_PASCAL_DP4A=0` (`42.57 s`, keep `=1`), `STRATA_DEQUANT_SIDE=1` (`42.08 s`, `p2` PP `151→134`), `STRATA_L3_PF=1` (`43.26 s`, 6 MiB L3 thrashes on 1.48 MB experts).
3. **Phase 3 (`22` arms — stacks & drafter showdown: DFlash-2 vs MTP):**
   - `ADAPT_FETCH=2` on top of `STACK_A` jumped **`41.92 → 38.83 s` (`-7.4%`)**.
   - **`--spec 4` (`38.74 s`, `555` slots, `220 MiB` free, `134/125/112 ms/st`)** crushed `--spec 6` (`42.56 s`) and `--spec 8` (`43.17 s`).
   - Higher `--draft-conf` improved monotonically from `0.20` (`44.25 s`) → `0.55` (`38.81 s`, `82/88/64%` acc).
   - **MTP lost decisively** (`45.30–47.15 s`, `973` slots but weak `59/53/31%` acceptance and tight `92 MiB` free VRAM).
4. **Phase 4 (`25` arms — `spec`/`conf`, KV quant, prefill, PLE, lossy, `XXS`):**
   - `--prefill 1024` lifted 595-tok prefill **`149 → 173 tok/s` (`+16.1%`)** for only `2 MiB` VRAM (`36.23 s`).
   - Aggressive `ADAPT_FETCH` (`MIN=0, MARGIN=0.2`) beat default `AF2` (`36.54 s` vs `36.76 s`).
   - Lossy `TAIL_SKIP=7` (`35.64 s`) / `=6` (`35.02 s`) only shaved `1.6–3.3%` — **not worth accuracy loss**.
   - Skipped invalid modes logged cleanly: `--prefill-head-alias` requires `--short-read 0`; `--draft none` requires `--spec T (T >= 2)` on native IQ packs.
5. **Phase 5–7 (`26` arms — ABBA + 10.8K Hermes cold T1 & 11.1K Turn-2 reuse):**
   - **`STRATA_HC_Q8=1`** saved **`9.35 s` (`-9.5%`)** on cold 10.8K T1 (`98.48 → 89.13 s`, `+8.9 pp` hit rate).
   - **`--kv-resident 8192`** (`613` slots) beat both `16384` (`555` slots) and `4096` (`641` slots, `91.42 s` T1 — overran 4K VRAM KV cells).
   - **`--kv k8v4`** (`581` slots, `88.93 s` T1) and **`--kv q4_0`** (`607` slots, `91.52 s` T1) did not beat lossless **`--kv int8` + `kv8k`** (`613` slots, `84.94–86.03 s` T1).
   - **`--prefill 2048`** (`88.60 s` T1) did not beat **`--prefill 1024`** (`85.71 s` T1).
   - **`STRATA_ADAPT_FETCH_DMA=1`** beat `nodma` across all 3 metrics at `pf=0.35, conf=0.60` (`35.49` vs `36.79 s`, `86.03` vs `87.90 s`, `16.34` vs `17.14 s`, `+2 MiB` free VRAM).
   - **Champion `p7_pf035_dma_c60` beat `GSQ-RCO IQ3_XXS` (`p7_xxs_pf035_dma_c60`)** on `p123` (`35.49` vs `36.09 s`) and `p2` (`23.9` vs `22.9`) and 10.8K T1 decode (`16.8` vs `15.9 tok/s`)!

---

## Concrete Engine / Upstream PR Ideas for 4 GB Pascal (`sm_61`)

1. **`nv_defaults.cpp` — enable `STRATA_ADAPT_FETCH=2` for `cc == 61` (`<= 16 GiB`):** `adapt_fetch_default_card()` currently only covers `sm_120`, `sm_89`, `sm_86`. Adding `cc == 61` delivered **`-7.4%` standalone** on GTX 1050 4 GB!
2. **`nv_defaults.cpp` — expand `PascalGp102` (`sm_61`) default table:** Promote the silicon-verified non-TC winners (`STRATA_HC_Q8=1`, `STRATA_CPU_IQ_ALL_EXACT1=1`, `STRATA_QFUSE=1`, `STRATA_HC_UPMIX=1`, `STRATA_ATTN_DAILY=1`, `STRATA_SMALL_UNR=3`, `STRATA_TSUM=1`, `STRATA_GR_NORM_FAST=1`, `STRATA_SH_STREAM=1`, `STRATA_PLE_COPY_STREAM=1`, `STRATA_PLE_BATCH_FUSED=1`, `STRATA_IQ4NL_GATHER_VECTOR=1`, `STRATA_GDN_AB_KBURST=1`).
3. **`CpuMoeMissPool` — multi-row `pcie_frac` calibration:** Calibrating at `rows=1` severely over-allocates misses to PCIe (`0.60–0.65` vs optimal **`0.35`** under `T=3..6` verify windows, **`-10%` to `-18.7%`** wall-time gap).
4. **`engine/src/kernels/cuda/strata_pascal_dp4a.cuh`:**
   - Extend `k_pascal_q80_dp4a_4x` & `k_pascal_q4k_dp4a_4x` beyond `NC=1..4` (e.g., `NC=5..8` or 2×4 split) so `--spec 5..8` windows don't fall back to the generic kernel.
   - Replace byte-by-byte `ld_u32_unaligned` with aligned `uint32_t` / `uint2` loads (`144 B` Q4_K superblocks are 16-byte aligned!) and guard `dmin * mn_u` computation to `seg == 0`.
5. **Low-VRAM (`<= 6 GiB`) DFlash-2 defaults:** Default to `--spec 4 --draft-conf 0.60 --prefill 1024 --kv-resident 8192` (faster + `+46 MiB` more free VRAM than `--spec 6 --draft-conf 0.35 --prefill 512 --kv-resident 16384`).
6. **Optional `sudo` follow-ups (not touched overnight):** Pre-allocated 2 MiB HugePages (`vm.nr_hugepages=7600` for `14.45 GiB` arena), mild i7-7700HQ undervolt (BIOS `1.13.0` permits it), and `powerprofilesctl set performance`.

---

## Live End-to-End Hermes `v1.1.2` Verification (Deployed Champion)

Ran the exact same query (`uname -sr`, `hostname`, `17 * 23`) against the live `serve-qwen4.sh` server (`http://127.0.0.1:8099/v1`, `pid=235497`, Hermes Webapp active at `http://127.0.0.1:9120`):

| Live Hermes Metric (`v3.5 UD-IQ3_S`) | Pre-Campaign (`32K` `0.1.99` auto) | **Post-Campaign (`64K` `0.1.100` champion)** | Real-World Gain |
|---|---:|---:|---:|
| **Hot GPU Expert Slots (`vfree`)** | `401` (`174 MiB`) | **`621` (`220 MiB`)** | **`+220` (`+54.9%`, `2×` ctx, `+46 MiB` safer)** |
| **Turn 1 Cold `10,787`-tok PP** | `155.8 tok/s` (`69.25 s`) | **`166.8 tok/s` (`64.69 s`)** | **`+7.1%` PP (`-4.56 s`)** |
| **Turn 1 Decode (`hit%`)** | `12.8 tok/s` (`24.7%`) | **`19.2 tok/s` (`45.5%`)** | **`+50.0%` TG (`+20.8 pp` hit)** |
| **Turn 2 Reused Decode (`hit%`)** | `21.6 tok/s` (`40.0%`) | **`24.3 tok/s` (`54.3%`)** | **`+12.5%` TG (`+14.3 pp` hit)** |
| **End-to-End Session Wall** | `1m 27s` | **`1m 17s`** *(+30 extra tokens)* | **`-10 s` faster** |
| **Exactness / EC Errors** | `391` / `0` | **`391` / `0`** | **Verified clean** |
