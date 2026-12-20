# Overnight Benchmark & Optimization Report: `NemoChonk-Nano-95B-A7B` (`strata-nemochonk`) on 8 GB / 35 W Laptop (`2026-12-20`)

*Hardware: Dell XPS 15 9530 — Intel Core i7-13700H (6 P-cores + 8 E-cores = 14 physical cores / 20 threads), 125 GB DDR5 RAM, NVIDIA GeForce RTX 4070 Laptop GPU (8,188 MiB VRAM, Ada `sm_89`, PCIe Gen4 x8 @ 12.6 GB/s H2D, 35 W steady TDP, `platform_profile = balanced`, zero `sudo`). Display/GUI runs strictly on the Intel iGPU; the RTX 4070 is dedicated solely to inference (`38 MiB` idle).*
*Model: [`unsloth/NemoChonk-Nano-95B-A7B-Preview-GGUF`](https://huggingface.co/unsloth/NemoChonk-Nano-95B-A7B-Preview-GGUF) → `UD-Q4_K_XL` (`53.38 GB`, 2 shards, 1,048 tensors — 100% lossless native MXFP4 routed experts `44.62 GiB` + `Q8_0` dense skeleton `4.59–4.80 GiB`).*
*Interactive HTML companion report: [`2026-12-20_benchmark_nemochonk-nano-95b.html`](2026-12-20_benchmark_nemochonk-nano-95b.html) (also mirrored at [`reports/2026-12-20_nemochonk-nano-95b-report.html`](../reports/2026-12-20_nemochonk-nano-95b-report.html)).*

---

## 1. Executive Verdict

**ADOPTED — `NemoChonk-Nano-95B-A7B` (`UD-Q4_K_XL` native MXFP4) replaces `Qwen3.8-Flash-Next` (`125B IQ3_XXS`) as our #1 heavy local coding & reasoning model**, complementing our fast daily driver `Qwen4-35B-A3B` (`70–82 tok/s`, `16/20` PatchEval).

| Metric | `NemoChonk-Nano-95B` (`UD-Q4_K_XL`, `04693a0`) | `Qwen3.8-Flash-Next` (`GSQ-RCO IQ3_XXS`) | `Qwen4-35B-A3B` (`GSQ-RCO IQ3_XXS`) |
|---|---:|---:|---:|
| **PatchEval Discriminators (`t0..t5`)** | **`5 / 6` (83.3%) · 0 timeouts · 0 loops** | `3 / 6` (IQ3_XXS) / `2 / 6` (IQ3_S) | `4 / 6` (12-06) / `5 / 6` (12-05) |
| **PatchEval Contiguous (`t0..t9`)** | **`9 / 10` (90.0%)** (`9/11` incl. `t14`) | `7 / 10` (IQ3_XXS) / `6 / 10` (IQ3_S) | `9 / 10` (12-05) |
| **Solved `narwhals-3864`?** | **YES (`PASS`)** | NO (Timeout / Len) | NO on high (Timeout) |
| **8-Task Tool-Calling Agent Suite** | **`8 / 8` (100%) · 0 bad calls** | `8 / 8` (100%) · 0 bad calls | `16 / 16` (2 seeds) · 0 bad calls |
| **Cooled Burst Decode (`tg`)** | **`30.3–31.6 tok/s`** (`56.8–58.1` code edit w/ `--lookup 3`) | `33.6–35.9 tok/s` (41–46 cooled r208) | `70–82 tok/s` |
| **Sustained PatchEval Decode** | **`17.2–30.0 tok/s`** (task mean `20.9 tok/s`, bursts `47.5 tok/s`) | `~20 tok/s` (24–27 thermal-tuned) | `37–53 tok/s` |
| **Prefill (`PP` up to `121.6k`)** | **`355–404 tok/s` (`chunk=1024`) / `501.9` (`chunk=2048`)** | `500–600 tok/s` | `~1,255–1,400 tok/s` |
| **Long-Context Recall (`q8_0` KV)** | **4/4 exact (`21.6k / 44.2k / 89.2k / 121.6k`), `0` OOMs** | 4/4 exact (`159.5k`), `0` overflows | 4/4 exact (`159k`), `0` overflows |
| **Expert Quant Quality** | **100% lossless native MXFP4 QAT (`4.25 bpw`)** | Lossy `IQ3_XXS` (`3.25 bpw`) | Lossy `IQ3_XXS` (`3.25 bpw`) |

### Top 5 Takeaways From Tonight's Run

1. **Ties frontier models on the hardest PatchEval tasks:** NemoChonk scored **`5/6`** on the 6 discriminator tasks (tying **Claude Opus 5.5 `5/6`** and **DeepSeek V4.1 Flash `5/6`**, crushing `Qwen3.8-Flash-Next`'s `2–3/6`), **`9/10` (`90.0%`)** on contiguous `t0..t9`, and **`8/8`** (`0` bad tool calls) on the agent suite. Crucially, it solved **`narwhals-3864`** — a task where Claude Opus 5.5, Qwen4-35B high, and both Qwen3.8 quants all failed.
2. **PR `#10138` (`04693a0`) crushed official Strata `v0.2.35` (`0.1.85`) by +24.8% PP / +12.5% TG:** Official `v0.2.35` (`1503ce9f3b2`) cut its release branch *before* PR `#10138`'s automatic `44.62 GiB` host-expert pinning (`STRATA_NC_PIN_COLD`) and newer AVX2/CUDA pipeline optimizations landed (`353.4` vs `283.3 tok/s` PP, `29.34` vs `26.09 tok/s` TG at identical `644` VRAM slots).
3. **`STRATA_PCIE_COLD_PREFILL=1` + `--chunk 1024/2048` delivered a 3.5×–5.0× prefill speedup:** Strata's auto heuristic turns GPU cold-expert prefill OFF on our PCIe 4.0 x8 laptop link (`12.6 GB/s < 22 GB/s`), leaving the RTX 4070 starved at `15.9 W` and `103 tok/s` CPU prefill. Forcing `STRATA_PCIE_COLD_PREFILL=1` puts the GPU right at its `33–34 W / 35 W` cap and lifts prefill to **`355–404 tok/s` (`chunk=1024`, flat through `121.6k`)** and **`501.9 tok/s` (`chunk=2048`)**.
4. **`--lookup 3` (`0 GiB` VRAM, SHA-256 bit-exact) more than doubles code-edit decode (`+111% to +114%`):** On verbatim Python refactoring, lossless suffix drafting rocketed decode from **`26.9 → 56.8 tok/s`** (`27.2 → 58.1 tok/s` in Phase 2D) with identical SHA-256 output, and produced **`36.6–47.5 tok/s` bursts** inside live PatchEval turns. Conversely, **`DFlash2-Q8`** (`1.10 GiB` VRAM) regressed decode **-35% to -44%** on 8 GB by cannibalizing 59% of the VRAM expert cache (`616 → 252` slots).
5. **Avoid the `-33%` CPU-sampler fallback trap:** Sending `top_k > 0` with `min_p = 0.0` (as `bench/llama-agent-eval.py` hardcodes) disables both `strata-nemochonk`'s GPU Gumbel-Max sampler (`top_p >= 1.0 && top_k <= 0`) and its GPU `min_p` compact filter, forcing a 1 MiB D2H logit copy + 262k CPU sort on every token (`30.7 → 20.6 tok/s`). Setting **`--temp 1.0 --top-p 1.0 --min-p 0.005 --top-k 0`** (Mistral's recommended sampling) locks in 100% GPU-side sampling.

---

## 2. Phase 0–1: Builds, 8 GB Fit, Dedicated Inference GPU Override & Server Verification

Both engines were compiled cleanly for native Ada `sm_89` (CUDA `13.5.79`, GCC `16.2.1`, Ninja, `0 PTX register spills`), leaving `~/DEV/AI/engines/Strata/` (`v0.2.34`) completely untouched:

| Build | Source Dir | Version / Commit | Compile Time | PTX Spills | `nc_unit_test` | Key Feature Delta |
|---|---|---|---:|---:|---|---|
| **Official `v0.2.35`** | `~/DEV/AI/engines/Strata-0.2.35/build-nemochonk` | `0.1.85` / `1503ce9f3b2` | 26 s | **0** | **ALL PASS** | No auto `STRATA_NC_PIN_COLD` |
| **PR `#10138` (prev)** | `~/DEV/AI/engines/Strata-nemochonk/build-nemochonk` | `0.1.84` / `2215db7` | prebuilt | **0** | **ALL PASS** | Auto 44.62 GiB `STRATA_NC_PIN_COLD` |
| **PR `#10138` (HEAD)** | `~/DEV/AI/engines/Strata-nemochonk/build-nemochonk` | `0.1.84` / **`04693a0`** | 37 s | **0** | **ALL PASS** | + Round-6 kernels, MTP/GDP reset fix, DFlash2 |
| **PR `#10138` (`-march=native`)** | `~/DEV/AI/engines/Strata-nemochonk/build-nemochonk-native` | `0.1.84` / `04693a0` | 39 s | **0** | **ALL PASS** | `-march=native -mtune=native -funroll-loops` |

- **8 GB VRAM Elastic Fit (`q8_0` KV, `--elastic 1 --kv-init 4096`):**
  - `131k` context (`reserve=0.25`, `chunk=256`): `dense=4.59 GiB`, `kv+scratch=0.14 GiB`, `experts=2.35 GiB` (**`756/14,336` slots = `27/512` per MoE, `5.3%`**), `Host RAM experts=44.62 GiB`, `VRAM max=7,558 MiB / min_free=303 MiB`.
  - `262k` context (`reserve=0.25`, `chunk=256`): **0 expert slot loss** — exact same `756/14,336` slots (`kv+scratch=0.16 GiB`, +16 MiB), `VRAM max=7,574 MiB / min_free=287 MiB`.
- **Dedicated Inference GPU Memory Override:** Because GUI rendering runs strictly on the Intel iGPU (`38 MiB` idle on the RTX 4070), we bypass Strata's GUI-conservative memory presets and set `--vram-reserve-gb` directly (`0.30` for CLI/local, `0.35` for Podman/PatchEval + `--cuda-graph 1 --lookup 3`, maintaining `297–315 MiB` minimum free VRAM — cleanly above the `~260 MiB` NVIDIA driver paging cliff).
- **OpenAI HTTP Server Compatibility (`--port 8099`):** Verified `/health` (`{"status":"ok", ...}`), `/v1/models`, streaming SSE with `reasoning_effort="high"` (`391`, clean `reasoning_content`), and Mistral Tekken v15 `tool_calls` (`read_file`, clean JSON arguments). Built reusable coding expert profile [`profiles/nemochonk-nano-95b-eprof.bin`](../profiles/nemochonk-nano-95b-eprof.bin) (`113 KB`) via clean CLI `--chat` exit.

---

## 3. Phase 2: Controlled Cooled Optimization Sweep

*All arms strictly cooled to **`SEN6 <= 56.0 °C` AND `CPU <= 62.0 °C`** before start, initialized from an identical fresh read-only copy of `profiles/nemochonk-nano-95b-eprof.bin`, with 1 Hz `SEN6`, CPU, GPU W, VRAM, and 400 MHz CPU brake telemetry.*

### 3.1 Phase 2A — CPU Thread Sweep (`v0.2.35`, `chunk=256`, `reserve=0.25`, cold GPU prefill OFF, `756` slots)

| Arm | `pp512` (tok/s) | `pp2048` (tok/s) | `tg256` avg (tok/s) | `tg256` max | Hit% | `SEN6` (°C) | GPU W (act) | CPU 400 MHz brk |
|---|---:|---:|---:|---:|---:|---|---:|---:|
| `thr3` | 45.05 | 50.17 | 18.52 | 18.84 | 42.9% | 55 → 62 | 21.4 W | 0 s |
| `thr4` | 59.92 | 61.75 | 21.20 | 22.10 | 42.8% | 55 → 62 | 22.0 W | 0 s |
| `thr5` | 67.30 | 70.39 | 22.94 | 23.67 | 42.9% | 55 → 62 | 21.6 W | 0 s |
| `thr6` | 75.23 | 76.53 | 23.85 | 24.37 | 43.0% | 55 → 62 | 21.6 W | 0 s |
| `thr8` | 88.59 | 89.58 | 24.66 | 25.26 | 42.7% | 55 → 63 | 22.1 W | 0 s |
| **`thr10`** | **88.61** | **92.51** | **25.67** | **26.79** | **42.5%** | **55 → 63** | **22.1 W** | **0 s** |

### 3.2 Phase 2B — Cold Prefill (`STRATA_PCIE_COLD_PREFILL`) & `--chunk` Sweep (`v0.2.35`, `thr=10`, `reserve=0.25`)

| Arm | Slots | `min_free` | `pp512` | `pp2048` | `pp4096` | `pp16384` | `tg128` avg (max) | Hit% | `SEN6` | GPU W (act) | CPU brk |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|---:|
| `pcie0_c256` (default OFF) | 756 | 207 MiB | 93.7 | 103.0 | 105.7 | 103.3 | 25.71 (26.42) | 43.5% | 55 → 63 | 15.9 W | 0 s |
| `pcie1_c256` | 728 | 147 MiB | 100.9 | 110.3 | 113.4 | 103.5 | 26.77 (27.56) | 42.6% | 56 → 63 | 30.2 W | 40 s |
| `pcie1_c512` | 700 | 205 MiB | 155.1 | 181.6 | 187.0 | 194.3 | 26.63 (27.51) | 41.7% | 55 → 63 | 32.0 W | 0 s |
| **`pcie1_c1024`** | **644** | **171 MiB** | **155.6** | **283.8** | **292.5** | **302.7** | **26.58 (27.23)** | **40.1%** | **55 → 63** | **33.1 W** | **0 s** |
| **`pcie1_c2048`** | **476** | **203 MiB** | **153.6** | **392.0** | **378.6** | **387.6** | **27.20 (27.94)** | **32.8%** | **55 → 62** | **33.4 W** | **3 s** |

**Key finding:** Even on our PCIe Gen4 x8 link (`12.6 GB/s` full hardware line rate), `STRATA_PCIE_COLD_PREFILL=1` delivers a **2.93× (`chunk=1024`) to 3.75× (`chunk=2048`)** prefill jump while also raising decode by `+0.9–1.5 tok/s` because prefill runs on GPU Tensor Cores instead of thermally saturating the CPU beforehand. We chose `--chunk 1024` as the daily/PatchEval sweet spot because it preserves **+168 more VRAM expert slots** (`644` vs `476`) for elastic KV borrowing at `64k–128k`.

### 3.3 Phase 2C — VRAM Reserve, `--cuda-graph`, Official `v0.2.35` vs PR `#10138`, & P-Core Pinning

| Arm | Engine Build | Slots | `min_free` | `pp512` | `pp2048` | `pp4096` | `tg256` avg (max) | Hit% | `SEN6` | CPU brk |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|---:|
| `res015_c1024` | `v0.2.35 (0.1.85)` | 672 | 147 MiB | 154.2 | 283.1 | 291.3 | 26.06 (26.76) | 40.2% | 55 → 64 | 0 s |
| `res020_c1024` | `v0.2.35 (0.1.85)` | 644 | 235 MiB | 155.9 | 283.6 | 290.7 | 26.06 (27.33) | 39.0% | 55 → 63 | 1 s |
| `res025_c1024` | `v0.2.35 (0.1.85)` | 644 | 235 MiB | 156.3 | 283.3 | 290.7 | 26.09 (27.21) | 39.1% | 55 → 64 | 1 s |
| `res030_c1024` | `v0.2.35 (0.1.85)` | 616 | 325 MiB | 155.3 | 283.3 | 290.8 | 26.14 (27.23) | 38.1% | 55 → 64 | 1 s |
| `res0375_def` | `v0.2.35 (0.1.85)` | 588 | 339 MiB | 155.4 | 282.1 | 290.3 | 26.09 (27.32) | 37.3% | 55 → 63 | 1 s |
| `res025_cg1` | `v0.2.35 + cuda-graph` | 644 | 231 MiB | 155.6 | 283.2 | 290.2 | 26.17 (27.21) | 39.6% | 55 → 63 | 0 s |
| **`pr10138_0184`** | **PR `#10138 (2215db7)`** | **644** | **177 MiB** | **189.9** | **353.4** | **354.4** | **29.34 (30.19)** | **39.3%** | **55 → 63** | **0 s** |
| `head_t10_c1024_r030` | PR `#10138 (04693a0)` | 616 | 267 MiB | 187.9 | 351.5 | 355.9 | 29.38 (30.14) | 38.1% | 55 → 63 | 1 s |
| `head_t12_c1024_r030` | PR `#10138 (04693a0)` | 616 | 267 MiB | 186.8 | 352.5 | 356.3 | 29.72 (31.09) | 38.1% | 55 → 63 | 2 s |
| **`head_t14_c1024_r030`** | **PR `#10138 (04693a0)`** | **616** | **267 MiB** | **191.0** | **352.6** | **354.5** | **30.19 (31.06)** | **37.5%** | **55 → 63** | **0 s** |
| `head_t10_pcores (0-11)` | PR `#10138 (04693a0)` | 616 | 267 MiB | 188.8 | 352.3 | 355.8 | 27.51 (28.15) | 38.0% | 55 → 63 | 0 s |
| `head_t6_pphys (0,2..10)` | PR `#10138 (04693a0)` | 616 | 267 MiB | 189.2 | 352.4 | 356.8 | 23.41 (24.00) | 37.9% | 55 → 63 | 0 s |
| **`head_t10_c2048_r030`** | **PR `#10138 (04693a0)`** | **476** | **269 MiB** | **189.6** | **501.9** | **492.5** | **28.94 (29.93)** | **30.9%** | **55 → 63** | **0 s** |
| `head_t10_c1024_cg1` | PR `#10138 (04693a0) + cg1` | 616 | 263 MiB | 187.9 | 352.8 | 355.0 | 29.64 (30.42) | 38.0% | 55 → 63 | 0 s |

- **Why P-core pinning hurt (`-6.4%` to `-20.3%`):** Unlike Qwen3.8 (where 3–5 P-core threads suffice), NemoChonk's 95B MXFP4 model misses to CPU on ~60% of routed experts. Restricting 10 threads to 6 P-cores (`0-11`) creates SMT hyperthreading contention, whereas leaving threads unpinned at **`thr=14`** utilizes all 14 physical cores (6 P + 8 E) cleanly (`30.19` → `30.30 tok/s` with `--cuda-graph 1`).

### 3.4 Phase 2D — `--lookup 3`, 5-Minute Sustained Thermal Sweep & Long-Context Scaling (`21.6k → 121.6k`)

#### Lossless Suffix Drafting (`--lookup 0` vs `--lookup 3 --lookup-max-t 5`, `04693a0`, `thr=14`, `cg=1`)

| Arm | Prose `tg` | Code `tg` | Code Edit `tg` (`pp`) | Code Edit Speedup | SHA-256 Parity (`code` / `edit`) | `SEN6` | GPU W (act) |
|---|---:|---:|---:|---:|---|---|---:|
| `--lookup 0` (Base) | **31.59** (`30.85` rep) | 31.64 | 27.15 (`26.87` rep) | 1.00× | Reference (`4ce4fbda407d` / `adffff8818be`) | 55 → 64 °C | 31.5–32.8 W |
| **`--lookup 3`** | 30.29 (`29.68` rep) | **31.95** | **58.07** (**`56.78`** rep) | **`2.11–2.14× (+111–114%)`** | **Exact match (`True` / `True`)** | **55 → 62–63 °C** | **27.3–29.2 W** |

#### 5-Minute Continuous Zero-Pause Thermal Sweep (`thr=6, 8, 10, 14`, `--top-p 1.0 --min-p 0.005 --top-k 0`)

| Threads | Turns in 5 min | Mean `tg` (tok/s) | Burst `tg` (Turn 1) | `SEN6` (°C) | CPU 400 MHz Brake | GPU W (act) |
|---:|---:|---:|---:|---|---:|---:|
| `thr=6` | 11 | 22.36 | 27.13 | 55 → 65 → 61 | 87 s / 357 s (24.4%) | 29.7 W |
| `thr=8` | 11 | 22.63 | 29.28 | 55 → 65 → 61 | 100 s / 357 s (28.0%) | 29.3 W |
| `thr=10` | 11 | 23.22 | 29.60 | 55 → 65 → 62 | 107 s / 349 s (30.7%) | 29.3 W |
| **`thr=14`** | **12** | **24.35** | **30.69** | **55 → 65 → 64** | **97 s / 355 s (27.3%)** | **29.6 W** |

All four thread counts reach Dell's `SEN6 = 65 °C` hysteresis brake at ~2.5 min under zero-pause combined GPU+CPU load; **`thr=14`** wins both burst and 5-minute sustained throughput (`+8.9%` over `thr=6`, more completed turns, and lower brake % than `thr=8/10`).

#### Cooled Long-Context Scaling (`21.6k → 121.6k` actual tokens, `q8_0` elastic KV, `04693a0`, `thr=14`, `chunk=1024`)

| Target Bucket | Actual Prompt Tokens | `PP` (tok/s) | `TG` (tok/s) | VRAM Hit% | Exact Needle Recall | `VRAM max / min_free` | `SEN6` (°C) | CPU brk |
|---|---:|---:|---:|---:|---|---|---|---:|
| `32k` (`reserve=0.30`) | `21,579` | **398.72** | **29.69** | 34.5% | **PASS (`True`)** | `7,640 / 221 MiB` | 55 → 60 | 1 s |
| `64k` (`reserve=0.30`) | `44,151` | **404.40** | **29.84** | 30.8% | **PASS (`True`)** | `7,640 / 221 MiB` | 55 → 60 | 0 s |
| `128k` (`reserve=0.30`) | `89,187` | **400.83** | **28.72** | 22.9% | **PASS (`True`)** | `7,640 / 221 MiB` | 55 → 60 | 4 s |
| **`128k` true (`reserve=0.35`)** | **`121,579`** | **399.69** | **27.18** | **18.4%** | **PASS (`True`)** | **`7,550 / 311 MiB`** | **55 → 60** | **2 s** |

**DSA sparse attention + Elastic CUDA VMM result:** Prefill stays **completely flat at `~400 tok/s`** from `21.6k` all the way to **`121,579` tokens**, decode remains **`27.2–29.8 tok/s`**, VRAM stays rock-solid with **`311 MiB` free at `121.6k`**, and needle recall is **`4 / 4` (100%)**.

---

## 4. Phase 3: Quality Gate — 8-Task Tool-Calling Agent Suite (`bench/llama-agent-eval.py`)

*Config: `04693a0`, `thr=14`, `chunk=1024`, `reserve=0.35`, `cuda-graph=1`, `lookup=3`, `reasoning_effort=high`, `seed=1`, cooled start `SEN6=55.0 °C / CPU=56.0 °C`.*

| Task | Result | Turns | Tool Calls (Bad) | Gen Tokens | Wall (s) | `tg` (tok/s) |
|---|---|---:|---:|---:|---:|---:|
| `t1-bugfix-stats` | **PASS** | 6 | 6 (0) | 734 | 46.8 s | 19.66 |
| `t2-slugify` | **PASS** | 7 | 7 (0) | 3,870 | 306.4 s | 13.36 |
| `t3-refactor` | **PASS** | 5 | 13 (0) | 815 | 77.3 s | 11.68 |
| `t4-logparse` | **PASS** | 5 | 5 (0) | 863 | 106.8 s | 12.36 |
| `t5-config` | **PASS** | 5 | 5 (0) | 254 | 31.3 s | 10.02 |
| `t6-lru` | **PASS** | 6 | 6 (0) | 6,514 | 593.0 s | 11.63 |
| `t7-calc` | **PASS** | 7 | 7 (0) | 10,558 | 856.1 s | 12.45 |
| `t8-scheduler` | **PASS** | 10 | 12 (0) | 14,969 | 1,222.0 s | 12.68 |
| **Total (`8 / 8`)** | **`8 / 8` PASS (100%)** | **51** | **61 (0 bad)** | **38,577** | **54.0 min** | **12.52** |

- **Telemetry:** `SEN6 57.0 → 66.0 → 64.0 °C`, `CPU 64 → 100 °C`, `GPU 24.8 W` active (`23.5 W` mean), `VRAM max 7,550 MiB / min_free 311 MiB`, `cpu_brake = 1,311 s / 3,220 s` (`40.7%`, first brake at `t+144 s`).
- **Why `tg` was `12.5 tok/s` here vs `18–30 tok/s` in PatchEval:** Two compounding factors — (1) `bench/llama-agent-eval.py` sends `top_p=0.95, top_k=20, min_p=0.0`, disabling both GPU Gumbel-Max (`nc_engine.cu:6599`) and GPU `min_p` filtering (`-33%` decode: `30.7 → 20.6 tok/s` even before braking), and (2) running all 8 tasks back-to-back without per-task cooldown held `SEN6` at `64–66 °C` for 54 minutes (`40.7%` braked).

---

## 5. Phase 4: Cooled Per-Task PatchEval (`pi`, Real Codebases)

*Every task strictly cooled to **`SEN6 <= 56.0 °C` & `CPU <= 62.0 °C`**, fresh server started from golden `profiles/nemochonk-nano-95b-eprof.bin`, GPU Gumbel-Max sampling (`--temp 1.0 --top-p 1.0 --min-p 0.005 --top-k 0`), `THINKING=high`, `PI_TIMEOUT=1800`, server stopped immediately after each task.*

### 5.1 Per-Task Results & Full Telemetry (`11` Cooled Tasks Completed)

| # | Task | Result | Wall (s) | Reqs | Gen Tokens | Max PP Req | Engine `tg` (tok/s) | Mean Hit% | `SEN6` (°C) | GPU W (act) | `min_free` VRAM | CPU 400 MHz Brake |
|---:|---|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|
| `t0` | `sqlit-246` | **PASS** | 1,030 s | 12 | 11,833 | 10,873 | 18.66 | 37.5% | 55 → 65 → 54 | 28.9 W | 311 MiB | 252 s (24.6%) |
| `t1` | `sqlit-260` | FAIL | 1,416 s | 20 | 10,008 | 12,348 | 19.97 | 31.6% | 53 → 65 → 51 | 30.3 W | 311 MiB | 166 s (11.8%) |
| `t2` | `narwhals-3864` | **PASS** | 1,950 s | 57 | 26,819 | 9,559 | 18.23 | 31.1% | 50 → 65 → 57 | 28.2 W | 303 MiB | 623 s (32.1%) |
| `t3` | `city2graph-121` | **PASS** | 1,111 s | 20 | 11,120 | 12,543 | 20.93 | 33.0% | 55 → 65 → 57 | 30.8 W | 303 MiB | 173 s (15.6%) |
| `t4` | `json-repair-207` | **PASS** | 1,374 s | 30 | 18,278 | 13,437 | 17.48 | 31.8% | 55 → 65 → 60 | 28.3 W | 297 MiB | 454 s (33.3%) |
| `t5` | `json-repair-191` | **PASS** | 1,896 s | 29 | 26,099 | 10,851 | 17.15 | 31.7% | 55 → 65 → 58 | 28.0 W | 303 MiB | 735 s (39.0%) |
| `t6` | `json-repair-205` | **PASS** | 1,574 s | 29 | 21,382 | 10,171 | 18.57 | 31.3% | 55 → 65 → 58 | 28.5 W | 315 MiB | 497 s (31.8%) |
| `t7` | `click-3572` | **PASS** | 562 s | 15 | 6,896 | 9,667 | 21.16 | 34.4% | 55 → 65 → 58 | 29.7 W | 311 MiB | 128 s (22.9%) |
| `t8` | `click-3360` | **PASS** | 233 s | 12 | 2,863 | 4,815 | **29.98** | 38.9% | 55 → 64 → 58 | 31.8 W | 315 MiB | **0 s (0.0%)** |
| `t9` | `click-2790` | **PASS** | 478 s | 18 | 6,799 | 4,980 | 23.42 | 36.1% | 55 → 65 → 59 | 29.6 W | 311 MiB | 79 s (16.6%) |
| `t14` | `typeguard-499` | FAIL | 525 s | 16 | 6,636 | 9,073 | 24.12 | 37.4% | 56 → 65 → 58 | 31.0 W | 315 MiB | 85 s (16.3%) |
| **Summary** | **`t0..t9` (`t0..t9`+`t14`)** | **`9/10` (`9/11`)** | **193.7 min** (`202.5 min`) | **258** | **148,733** | **13,437** | **20.88 mean** | **34.1%** | **50–56 → 65 °C** | **29.6 W** | **297–315 MiB** | **22.2% mean** |

*Zero timeouts, zero repetition loops, zero harness errors across all 11 tasks and 258 requests. Inside live turns, `--lookup 3` produced peak bursts of `36.6–47.5 tok/s` (`t0` req #8 `41.6 tok/s`, `t5` req #11 `47.5 tok/s`).*

### 5.2 Side-by-Side Comparison Against Reference Models (`t0..t9` & `t14`)

| Task | **NemoChonk-95B (`UD-Q4_K_XL`, high)** | `Qwen4-35B` high (12-05) | `Qwen4-35B` high (12-06) | `Qwen3.8` `IQ3_XXS` | `Qwen3.8` `IQ3_S` | DeepSeek V4.1 Flash | Claude Opus 5.5 |
|---|---|---|---|---|---|---|---|
| `sqlit-246` | **PASS** (17.2 m) | PASS (3.8 m) | PASS (3 m) | PASS (30 m) | PASS (17 m) | PASS (2 m) | PASS (2 m) |
| `sqlit-260` | FAIL (23.6 m) | PASS (7.6 m) | FAIL (12 m) | PASS (30 m) | FAIL (24 m) | FAIL (3 m) | PASS (1 m) |
| **`narwhals-3864`** | **PASS** (32.5 m) | TIMEOUT (30 m) | FAIL (16 m) | TIMEOUT (30 m) | LEN (30 m) | PASS (5 m) | FAIL (3 m) |
| `city2graph-121` | **PASS** (18.5 m) | PASS (8.4 m) | PASS (10 m) | FAIL (1 m) | PASS (30 m) | PASS (3 m) | PASS (6 m) |
| `json-repair-207` | **PASS** (22.9 m) | PASS (26.9 m) | PASS (27 m) | LEN (30 m) | LEN (30 m) | PASS (5 m) | PASS (4 m) |
| `json-repair-191` | **PASS** (31.6 m) | PASS (9.6 m) | PASS (6 m) | PASS (30 m) | TIMEOUT (30 m) | PASS (4 m) | PASS (2 m) |
| `json-repair-205` | **PASS** (26.2 m) | PASS (16.9 m) | — | PASS (30 m) | PASS (30 m) | PASS (2 m) | PASS (2 m) |
| `click-3572` | **PASS** (9.4 m) | PASS (4.1 m) | — | PASS (30 m) | PASS (19 m) | PASS (2 m) | PASS (1 m) |
| `click-3360` | **PASS** (3.9 m) | PASS (1.6 m) | — | PASS (5 m) | PASS (5 m) | PASS (1 m) | PASS (1 m) |
| `click-2790` | **PASS** (8.0 m) | PASS (4.1 m) | — | PASS (10 m) | PASS (8 m) | PASS (1 m) | PASS (1 m) |
| `typeguard-499` (`t14`) | FAIL (8.8 m) | FAIL (10.8 m) | — | PASS (30 m) | PASS (30 m) | FAIL (3 m) | PASS (1 m) |
| **Discriminators (`t0..t5`)** | **`5 / 6` (83.3%)** | `5 / 6` | `4 / 6` | `3 / 6` | `2 / 6` | `5 / 6` | `5 / 6` |
| **Contiguous (`t0..t9`)** | **`9 / 10` (90.0%)** | `9 / 10` | — | `7 / 10` | `6 / 10` | `9 / 10` | `9 / 10` |

---

## 6. Bonus Lab (Phase 4.5): Additional 100% Lossless Speedup Experiments

After completing the core Phases 0–4 plan with time remaining before 11:00 AM, we hypothesized and benchmarked 7 additional zero-quality-loss speed optimizations (all cooled to `SEN6 <= 56 °C / CPU <= 62 °C`):

| Hypothesis | Arm / Config (`04693a0`, `chunk=1024`, `reserve=0.30`) | `tg` (tok/s) | vs Control | Verdict & Root Cause |
|---|---|---:|---:|---|
| Control baseline | `base_t14_cg1` (`thr=14`, `cg=1`, `616` slots) | 30.30 (max 31.58) | — | Reference (`SEN6 55→63 °C`, `0 s` brk) |
| **1. `-march=native` Raptor Lake AVX2 rebuild** | `build-nemochonk-native` (`-march=native -mtune=native -funroll-loops`) | 30.31 (max 30.81) | +0.0% | **Neutral** — proves CPU cold-expert decode is DDR5 memory-bandwidth bound, not ALU bound |
| **2. Thread ceiling (`thr=16` / `17`)** | `native_t16_cg1` / `native_t17_cg1` | **30.46** / 30.23 | +0.5% / -0.2% | **Plateau at `thr=14–16`** (`30.3–30.5 tok/s`) |
| **3. Static expert cache (`--promote 0`) vs aggressive (`1`)** | `native_prom0` / `native_prom1` | 29.97 / 30.32 | -1.1% / +0.1% | **Keep default `--promote 3`** (`--promote 0` collapsed hit rate `38.2% → 11.6%`) |
| **4. Smaller `--kv-init 1024`** | `native_kv1024` (`--elastic 1`) | 30.36 | +0.2% | **Neutral** (identical `616` slots; elastic VMM already tight at `4096`) |
| **5. Warp top-k router (`NCX_TOPK_WARP=1`)** | `native_topkwarp` | 29.92 | -1.3% | **Reject** (slower than block kernel on Ada `sm_89`, matching PRO 6000 note) |
| **6. Lossless `--lookup 3` parity check** | HTTP `code` / `code_edit` (`temp=0`) | **31.95 / 56.78** | **+1.0% / +111.3%** | **ADOPTED** — SHA-256 bit-identical (`4ce4fbda407d` / `adffff8818be`), `0 GiB` VRAM |
| **7. `DFlash2-Q8` (`TensorFold/NemoChonk-Nano-95B-A7B-DFlash2`)** | `STRATA_NC_DF2_Q8=1 STRATA_NC_DF2_SEL=0`, `ADAPT=1` / `ADAPT=0 d5` | **20.73 / 17.65** | **-34.5% / -44.2%** | **REJECTED on 8 GB** — `1.10 GiB` VRAM slashes slots `616 → 252` (`-59%`, hit `40.6% → 21.2%`); batched verify explodes unique cold CPU expert reads (`396k` vs `158k` lookups) across 512 experts faster than `1.43–2.18 tok/step` amortizes them |

---

## 7. Upstream Issues & Findings Filed

All discovered bugs and 8 GB + 125 GB RAM optimization findings have been reported upstream on `Niko1221/Strata`:

1. **PR `#10138` comment** ([`Niko1221/Strata#10138#issuecomment-7877749451`](https://github.com/Niko1221/Strata/pull/10138#issuecomment-7877749451)):
   - Bug 1: `k_df2_bilinear_select` CUDA illegal memory access at `nc_engine.cu:7210` with `TensorFold/NemoChonk-Nano-95B-A7B-DFlash2` + `STRATA_NC_DF2_Q8=1` (`STRATA_NC_DF2_SEL=0` workaround verified).
   - Bug 2: `nc_http_server.hpp` omits `!opts.dflash2_dir.empty()` check, so `--dflash2` allocates `1.10 GiB` VRAM in `--port` mode without ever drafting (`mtp=0.0%`).
   - Full `04693a0` vs `v0.2.35` (`0.1.85`) head-to-head + 8 GB tuning table.
2. **`[Engine]` Issue `#10390`** ([`Niko1221/Strata#10390`](https://github.com/Niko1221/Strata/issues/10390)): PCIe Gen4 x8 (`12.6 GB/s`) auto-disables cold-expert GPU prefill (`22 GB/s` threshold → 3.5–5.0× slower out of the box), plus `default_top_p=0.95` & `top_k > 0 / min_p == 0` CPU-sampler fallback (`-33%` decode).
3. **`[Benchmark]` Issue `#10391`** ([`Niko1221/Strata#10391`](https://github.com/Niko1221/Strata/issues/10391)): Full 8 GB VRAM + 125 GB RAM optimization guide for `NemoChonk-Nano-95B-A7B` (`UD-Q4_K_XL`, `355–502 tok/s` PP, `30–58 tok/s` TG, `121.6k` elastic KV, `8/8` agent, `9/10` PatchEval).

---

## 8. How to Run the Winning Setup

- **Launcher:** [`launchers/nemochonk-nano-95b-strata-serve.sh`](../launchers/nemochonk-nano-95b-strata-serve.sh) (verified start + `17*23=391` smoke + clean `stop` returning GPU to `38 MiB` idle).
- **Profile:** [`profiles/nemochonk-nano-95b.json`](../profiles/nemochonk-nano-95b.json) + learned coding expert profile [`profiles/nemochonk-nano-95b-eprof.bin`](../profiles/nemochonk-nano-95b-eprof.bin).

```bash
# Start OpenAI-compatible server on http://127.0.0.1:8099/v1 (131k q8_0 elastic KV, GPU Gumbel-Max, lossless --lookup 3)
./launchers/nemochonk-nano-95b-strata-serve.sh

# Stop cleanly and release all GPU VRAM
./launchers/nemochonk-nano-95b-strata-serve.sh stop
```

*Override `CHUNK=2048` for maximum `~500 tok/s` prefill on short-context heavy-read workloads, or `CTX=262144` for 256k elastic context (0 slot loss at idle).*
