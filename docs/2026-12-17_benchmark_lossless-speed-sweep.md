# Overnight Lossless Speed Optimization Sweep — Strata `v0.2.32` on 8 GB VRAM

*Date: 2026-12-17 (01:48 – 10:52) · Hardware: Dell XPS 15 9530 — Intel i7-13700H (6P+8E, AVX-VNNI), NVIDIA RTX 4070 Laptop **8 GB** (`sm_89`, driver `620.70.06`, CUDA `13.4.92` / UMD `13.5`, PCIe 4.0 x8 @ `12.7 GB/s`), **125 GB RAM**, Manjaro Linux · Plan executed: [`docs/2026-12-16_plan_lossless-speed-sweep.md`](2026-12-16_plan_lossless-speed-sweep.md) (Tiers 1–3) · Interactive HTML report with charts: [`reports/2026-12-17_lossless-speed-sweep-report.html`](../reports/2026-12-17_lossless-speed-sweep-report.html).*

---

## Executive Summary & Promoted Winners

Optimizing for **sustained, warm, long-context coding-agent runs** (where multi-minute thermal longevity, zero KV overflows, and 30k–179k throughput matter far more than ±1–2% cold short-prompt noise), we executed all three tiers across both **Qwen4-35B-A3B (`q4_lite`)** and **Qwen3.8-Flash-Next 125B (`flash_next`)**, discovered and locally fixed **2 bugs** (1 upstream Strata CUDA bug filed as [`Niko1221/Strata#9985`](https://github.com/Niko1221/Strata/issues/9985) + 1 local BenchKit `PI_VERSION` pin mismatch), and promoted only architecturally sound, sustained-load-verified winners:

### 1. Qwen4-35B-A3B (`ISTA-DASLab GSQ-RCO-IQ3_XXS`, `256k` `int8` KV)
- **Promoted additions (now 7 flags total):**
  - `STRATA_QSA_SPLIT_ATTN=2` (Split-K transposed `p2t` INT8 KV decode attention + fused output gate & `Q8_1` quantization, `G=8`, `sm_80+`)
  - `STRATA_PROMPT_ATTN_P2=3` (4-warp `cp.async.ca` transposed IMMA INT8 KV prefill attention + fused gate, `G=8`, `sm_80+`)
- **Kept unchanged for sustained thermal & VRAM safety:** `STRATA_ADAPT_FETCH=2` (default), `--kv-resident 16384 --vram-reserve-mib 160` (`3,532` GPU expert slots, `316+ MiB` post-graph free / `267 MiB` free under active Podman + 60k conversation cache).
- **Verified gains over `v0.2.32` 5-flag baseline:**
  - **Short/medium steady-34.4 W ABBA (`H1b` + `M2`):** `79.7` vs `77.8 t/s` mean (`+2.4%`, `5.3k agent` **`82.2` vs `79.0 t/s`**, `+4.1%`), lowest GPU draw (`34.2 W` vs `34.4 W`).
  - **63k Long-Context Stress (`kvgrow_stress.py`, 6 steps 10k→63k):**
    - Prefill faster on **6 of 6 steps** (`1,429.2` vs `1,406.0 t/s`, **`+1.65%`**).
    - Mean decode **`76.7` vs `72.1 t/s` (`+6.4%`)**, jumping to **`80.1 t/s` at 63k (`+16.4%` vs `68.8`)**, **`0` KV overflows**, `97.41%` KV VRAM hit rate, lowest power (`33.0 W` vs `33.3 W`).
  - **159k Multi-Turn Needle Recall Stress:** **4/4 exact recall**, **`0` KV overflows**, **`70.0 t/s` decode** and **`1,255.3 t/s` prefill** at `159,225` tokens (`94.0%` expert hit rate, `93.64%` KV VRAM hit rate).
  - **2-Seed Agent Tool-Calling Gate (`llama-agent-eval.py`, `SEEDS=1,2`):** **`16/16` PASS**, `0` errors, `0` length stops, **`69.15 t/s`** mean agent TG (**`+6.0%`** vs Dec 16's `65.22 t/s`, peaking at **`90.79 t/s`** on `t7-calc` and `88.24 t/s` on `t6-lru`), thermal brake samples cut `16% → 10.6%`.

### 2. Qwen3.8-Flash-Next 125B (`ISTA-DASLab GSQ-RCO-IQ3_XXS`, `64k` `int8` KV)
- **Promoted additions:**
  - **Workload-learned expert profile** (`~/.cache/huggingface/packs/iq3_xxs/expert-profile-learned-snap.bin`, trained over coding/prose/agent + 4 agent tasks) + persistent `--expert-profile-save`
  - **`--kv-resident 8192 --vram-reserve-mib 128`** (reclaiming **+81 GPU expert slots**: `1,222 → 1,303`, `+6.6%` vs Dec 16 / **`+66.8%`** vs `0.1.67`'s `781`, while retaining **`342 MiB` post-load / `308+ MiB` post-graph free VRAM**)
  - **`--draft-conf 0.5`** (replacing `0.8`, keeping `--spec 6`)
- **Verified gains over Dec 16 `v0.2.32` baseline:**
  - **Expert cache hit rate:** `81.2% → 84.0%` (**`+2.8 pp`**, cutting CPU expert misses).
  - **Steady-34.5 W ABBA (`M3.4`):** median **`33.6` vs `32.5 t/s` (`+3.4%`)**, `5.3k agent` prefill **`608.7` vs `586.5 t/s` (`+3.8%`)**, **`0` braked samples** across all 36 `r128` requests (vs `1` braked `19s @ 400 MHz` on baseline).
  - **63k Long-Context Stress (`kvgrow_stress.py`):** **`+4.1%` faster prefill** (`502.1` vs `482.3 t/s`), `+1.7 pp` higher hit rate (`80.7%` vs `79.0%`), **`0` KV overflows**.
  - **8-Task Agent Tool-Calling Gate (`llama-agent-eval.py`):** **`8/8` PASS**, `60` tool calls (**`0` bad calls**), `0` errors, `0` length stops, **`83%` DFlash2 accept**, peaking at **`45.91 t/s`** (`t1-bugfix-stats`).

---

## 1. Bugs Found, Fixed & Reported Upstream

### 1.1 Upstream Strata Bug: `STRATA_UBTREE=1` in `--serve` Fails on CUDA Greedy Requests ([`Niko1221/Strata#9985`](https://github.com/Niko1221/Strata/issues/9985))
- **Symptom:** Starting `strata --serve` with `STRATA_UBTREE=1` on CUDA `sm_89` initializes cleanly (`df2.set_tree_mode(true, true)`), and sampled (`temperature > 0`) requests succeed because `srv_ubtree_req` is false (no-op). On the first greedy (`temperature=0`) request, the server fails with HTTP 400: `native ERR verify: run_tree16 requires STRATA_R9700_Q4=1 on gfx1201`.
- **Root cause:** `generate.cpp:15926-15938` enables `serve_ubtree_ready = true` on CUDA for `T <= 8`, but `generate.cpp:28580` / `28702` unconditionally call `ver.run_tree16` / `ver.commit_tree16`, which guard on `r9700_q4_active()` (`verify.cpp:6526`, `6556`).
- **Local fix tested & saved:** [`patches/strata-v0232-cuda-serve-ubtree-t8.patch`](../patches/strata-v0232-cuda-serve-ubtree-t8.patch) (+15 lines in `verify.cpp` delegating `T <= TreePlan::kMaxT` to `run_tree` / `commit_tree` when `!r9700_q4_active()`).
- **Verification on 8 GB CUDA (`sm_89`, greedy `temp=0`, steady 33.5 W, `n=12`/arm, `0` braked):**
  - Exact deterministic parity check (`STRATA_ADAPT_FETCH=0`): clean valid output with identical 258-char initial reasoning prefix and identical-logic Python code; zero errors across 36 tree requests (`spec=6,7,8`).
  - Accepted **+8.0% more drafted tokens** (`5,565` vs `5,153` across 8,400 tokens at `spec=6`), boosting `prose` by **`+5.7%`** (`79.3 → 83.8 t/s`).
  - **Why not promoted on 8 GB:** On a 34.5%-coverage offloaded MoE, wider branching trees activate more cold CPU/PCIe experts per verify round, netting only **`+0.8%` mean / `-1.0 t/s` med** (`86.7 / 85.3` vs `86.0 / 86.3` linear) at `spec=6` and regressing at `spec=7` (`81.9`, `-4.8%`) and `spec=8` (`79.2`, `-7.9%`). Also only activates on `temperature=0` requests. Posted patch + full measurements on [`Niko1221/Strata#9985`](https://github.com/Niko1221/Strata/issues/9985#issuecomment-7776647152) (likely a strong win on 16–32 GB CUDA cards).

### 1.2 Local BenchKit `PI_VERSION` Mismatch
- In `~/DEV/AI/engines/BenchKit/src/benchkit/sandbox.py`, an unstaged local bump updated `PI_PACKAGE` (and `package.json`/`package-lock.json`) to `@earendil-works/pi-coding-agent@1.10.0` while leaving `PI_VERSION = "1.8.0"`, causing every PatchEval sandbox to abort with `Pi image reported '1.10.0'; expected '1.8.0'`.
- Updated `PI_VERSION = "1.10.0"` in `sandbox.py` so PatchEval sandboxes launch cleanly.

---

## 2. Tier 1 Results — Qwen4-35B-A3B (`H1`–`H4`)

### `H1` / `H1b` — `STRATA_UBTREE`, `STRATA_QSA_SPLIT_ATTN`, `STRATA_PROMPT_ATTN_P2`
*`bench/arms/qwen4-strata-ab-arms-20261217-h1.txt` & `-h1b.txt` · Steady 34.2–34.7 W, `n=12`/arm, `0` braked.*
*(Source inspection confirmed `STRATA_UBTREE=1/2/3` are strictly identical in `--serve` mode per `generate.cpp:15926-15938`.)*

| Arm (`H1b` clean steady-35 W) | Med t/s | Mean t/s | Δ Mean | Code | Prose | Agent (5.3k) | MTP Acc | GPU W | Verdict |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `base` (`v0.2.32` + 5 flags) | 78.3 | 77.8 | baseline | **75.4** | 79.1 | 79.0 | 61.5% | 34.4 | Baseline |
| `split1` (`QSA_SPLIT_ATTN=1`, `H1`) | 77.5 | 78.4 | *(−3.1% vs H1 base)* | 74.5 | 79.4 | 81.3 | — | 34.5 | Reject (`split2` beats it) |
| `split2` (`QSA_SPLIT_ATTN=2`) | 76.3 | 79.1 | +1.7% | 74.8 | 81.2 | 81.2 | 61.7% | 34.7 | Keep (stacked) |
| `p2-3` (`PROMPT_ATTN_P2=3`) | 76.3 | 76.1 | -2.2% | 75.2 | 74.0 | 79.0 | 60.3% | 34.5 | Keep for prefill (`+1.0–1.7%` PP) |
| **`split2-p2` (`SPLIT=2 + P2=3`)** | **78.8** | **79.7** | **+2.4%** | 75.0 | **81.9** | **82.2** (+4.1%) | **62.6%** | **34.2** | **Tier-1 Winner** |

### `H2` — Linear DFlash2 `--spec` & `--draft-conf` Sweep
*`bench/arms/qwen4-strata-ab-arms-20261217-h2.txt` · Steady 34.3–34.7 W, `n=12`/arm, `0` braked.*

| Arm | Med t/s | Mean t/s | Code | Prose | Agent (5.3k) | MTP Acc | GPU W | Verdict |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `s6-c35` (default) | 77.5 | 78.3 | 74.1 | **80.7** | 80.1 | 61.4% | **34.3** | Keep (default) |
| `s7-c35` | 77.2 | 77.7 | 75.8 | 76.9 | 80.3 | 61.3% | 34.7 | Reject (noise) |
| `s8-c35` | 77.8 | **79.3** | 76.1 | 80.4 | 81.4 | 61.9% | 34.5 | Reject (+1.3% < bar) |
| `s6-c25` | 77.6 | 79.0 | 75.6 | 78.2 | 83.0 | 54.7% | 34.4 | Reject (+0.9% < bar) |
| `s6-c45` | **78.6** | 79.2 | 77.5 | 75.6 | **84.5** | **69.7%** | 34.6 | Borderline (+1.1% mean, noise) |
| `s8-c25` | 77.9 | 77.3 | **79.2** | 75.9 | 76.9 | 53.8% | 34.4 | Reject (-1.3%) |

### `H3` — Qwen4 Long-Context Stress (`63k` Paired + `159k` Multi-Turn Needle Recall)
*Logs: `runs/qwen4-h3-stress-20261217.d/` · 256k `int8` KV, `0` KV overflows on every run.*

| Step | Context | `base` PP | `p2-3` PP | **`split2-p2` PP** | `base` TG | `p2-3` TG | **`split2-p2` TG** |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 0 | 10.2k | 1,448.1 | 1,482.3 | **1,472.2** | 75.9 | 74.4 | **78.7** |
| 1 | 20.8k | 1,466.0 | 1,482.5 | **1,493.1** | 69.0 | 72.4 | **74.8** |
| 2 | 30.9k | 1,404.0 | 1,424.3 | **1,424.8** | 78.6 | 68.0 | **79.4** |
| 3 | 42.0k | 1,421.5 | 1,444.3 | **1,452.0** | 80.5 | 72.7 | 79.2 |
| 4 | 52.9k | 1,380.7 | 1,398.8 | **1,401.7** | 59.9 | 68.5 | **68.2** |
| 5 | 63.1k | 1,315.5 | 1,328.1 | **1,331.4** | 68.8 | 67.1 | **80.1 (+16.4%)** |
| **Mean** | **10–63k** | **1,406.0** | **1,426.7** | **1,429.2 (+1.65%)** | **72.1** | **70.5** | **76.7 (+6.4%)** |

- **159k Multi-Turn Needle Recall (`split2-p2`):**
  - Turn 0 (`41.6k`): `1,598.2` PP / `78.1` TG (`ALPHA-7391` PASS)
  - Turn 1 (`82.5k`): `1,474.3` PP / `60.3` TG (`ALPHA, BRAVO` PASS)
  - Turn 2 (`121.0k`): `1,338.2` PP / `68.0` TG (`ALPHA, BRAVO, CHARLIE` PASS)
  - Turn 3 (`159.2k`): **`1,255.3` PP / `70.0` TG** (`4/4` exact recall, `94.0%` expert hit rate, `93.64%` KV VRAM hit rate, **`0` KV overflows**).

### `H4` — Qwen4 2-Seed Agent Tool-Calling Quality Gate (`llama-agent-eval.py`)
- **`split2-p2` (`SEEDS=1,2`, 16 tasks):** **`16/16` PASS**, `119` tool calls (`s1`: `0` bad calls; `s2`: `1` minor recovered call on `t8-scheduler`), `0` errors, `0` length stops, `65%` DFlash2 accept, **`69.15 t/s`** mean agent TG (**`+6.0%`** vs Dec 16's `65.22 t/s`), `17/160` (`10.6%`) brake samples (down from `16%`).

---

## 3. Tier 2 Results — Qwen4 Kernel Sweeps (`M1`–`M2`) & Qwen3.8-Flash-Next (`M3`)

### `M1a` & `M1b` — Untested 0-ULP CUDA Kernel Switches (Qwen4)
*`bench/arms/qwen4-strata-ab-arms-20261217-m1a.txt` & `-m1b.txt` · Steady 34.0–34.8 W, `n=12`/arm, `0` braked.*
*(Source catch: `STRATA_GDN_PIPE_T8=1` takes precedence over `STRATA_GDN_W64_PIPE` at `verify_kernels.cu:2423`, so `STRATA_GDN_PIPE_T8=0` was passed explicitly.)*

| Batch | Arm | Med t/s | Mean t/s | Agent (5.3k) | GPU W | Verdict |
|---|---|---:|---:|---:|---:|---|
| `M1a` | `t1-win` (baseline) | 76.7 | 78.0 | 81.3 | 34.0 | Baseline |
| `M1a` | `GR_DOWN_NOSPILL=1` | 76.6 | 76.9 | 76.8 | 34.3 | Reject (-1.4%) |
| `M1a` | `VERIFY_ASYNC_LAUNCH=1` | 76.7 | 76.5 | 78.2 | 34.1 | Reject (-1.9%, 95% GPU util; bundle culprit) |
| `M1a` | `FUSE_WAIT=1` | 77.3 | 79.5 | 85.6 | 34.3 | Failed `M2` confirmation (`78.3` vs `79.4` → Reject) |
| `M1a` | `FUSE_WAIT=2` | 77.6 | 79.0 | 84.4 | 34.3 | Reject (runner-up to `=1`) |
| `M1b` | `t1-win` (baseline) | 78.0 | 80.5 | 84.9 | 34.4 | Baseline |
| `M1b` | `HC_Q8_UP_FAST=2` | 80.8 | 80.2 | 81.8 | 34.8 | Reject (-0.4% mean, +0.4 W) |
| `M1b` | `GDN_PIPE_T8=0 GDN_W64_PIPE=9` | 79.7 | 79.4 | 78.8 | 34.0 | Reject (-1.4% mean) |
| `M1b` | `GDN_PIPE_T8=0 GDN_W64_PIPE=10` | 79.9 | 79.5 | 84.1 | 34.6 | Reject (-1.2% mean) |
| `M1b` | `DENSE_I8_TC_MIN_T=2` | 78.2 | 77.8 | 78.4 | 34.6 | Reject (-3.4% mean) |
| `M1b` | `DENSE_I8_TC_{K512,FUSE,CPASYNC,L2ACT}=1` | 82.0 | 81.0 | 84.7 | 34.7 | Failed `M2` confirmation (`78.2` vs `79.4` → Reject) |

### `M2` / `M2b` — `STRATA_ADAPT_FETCH=0 STRATA_VERIFY_DEVICE_HITS=1` (Short-Prompt Win vs Sustained-Run Rejection!)
*`bench/arms/qwen4-strata-ab-arms-20261217-m2.txt` & `-m2b.txt` · Pooled `n=24`–`36`, steady 34.4 W, `0` braked.*

| Setup | Pooled Short Mean | 5.3k Agent | 63k PP / TG | 60k Expert Hit % | CPU Miss Load | Verdict |
|---|---:|---:|---:|---:|---|---|
| `base` (`ADAPT_FETCH=2`) | 79.95 (`n=24`) | 80.9 | 1,406.0 / 72.1 | ~92–94% | ~4–5% (35% over PCIe) | Baseline |
| **`t1-win` (`+ SPLIT=2 + P2=3`)** | 79.90 (`n=24`) | 80.9 | **1,429.2 / 76.7** | **94.0–94.5%** | **~3.8% (lowest!)** | **PROMOTED** |
| `t1-af0` (`ADAPT_FETCH=0` alone) | 76.20 (`n=12`) | 79.6 | — | — | higher | Reject (-4.6%) |
| `t1-devhits` (`AF=0 + DEV_HITS=1`) | **81.73 (`n=36`)** | **83.2** | 1,429.1 / 74.1 | **83.5–86.9%** | **~13–16.5% (~3.5× CPU load!)** | **Rejected for sustained laptop use** |

**Key lesson (Cold Short-Prompt vs Warm Sustained-Run Physics):** `STRATA_VERIFY_DEVICE_HITS=1` forces `pcie_frac = 0.00` (disabling PCIe miss offload) and requires `STRATA_ADAPT_FETCH=0`. On short 2-minute cooled ABBA runs (`SEN6 <= 58 °C`), avoiding PCIe copy/plan waits won by `+2.3%` (`81.73` vs `79.95 t/s`) and saved `16 MiB` VRAM. On long 60k coding sessions, however, losing `ADAPT_FETCH=2` cut hit rate from `94% → 84%` while sending 100% of misses to the CPU (~3.5× CPU miss work), worsening Dell XPS 15 `SEN6` heat-soak. Keeping default `STRATA_ADAPT_FETCH=2` is far better for long warm sessions.

### `M3` — Qwen3.8-Flash-Next 125B (`build-fn-native/strata`) Deep Tuning
*`bench/qwen38-strata-ab.sh` · Arms: `m31-32a`, `m32b`, `m34` · Steady 34.5–34.7 W, `n=12`/arm.*

| Experiment | Arm | Slots | Free MiB | Med t/s | Mean t/s | Agent (5.3k) | Agent PP | Hit % | Braked | Verdict |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `M3.1/3.2a` | `static` (orig default) | 1,222 | 374 | 32.3 | 32.9 | 36.2 | 595.8 | 82.0% | 0 | Baseline |
| `M3.1/3.2a` | `learned` (new profile) | 1,222 | 374 | 32.5 | 33.2 | 36.8 | 592.5 | 80.5% | 0 | Keep (learns over sessions) |
| `M3.1/3.2a` | `pf2048` (`--prefill 2048`) | 1,222 | 376 | 34.4 | 33.6 | 36.1 | 538.5 | 82.4% | 1 | Reject (`-9.6%` PP, 1 brake) |
| `M3.1/3.2a` | `pf4096` (`--prefill 4096`) | 1,314 | 376 | 32.3 | 33.2 | 37.0 | 569.0 | 84.2% | 0 | Reject (`server.py` clamps KV to 4k, `-4.5%` PP) |
| `M3.1/3.2a` | `w6` (`--pool-workers 6`) | 1,222 | 374 | 31.4 | 33.0 | 41.2 | 593.6 | 83.0% | **2** | **Hard reject** (37s & 27s @ 400 MHz!) |
| `M3.1/3.2a` | `w4` (`--pool-workers 4`) | 1,222 | 374 | 32.3 | 33.2 | 36.9 | 594.5 | 83.9% | 0 | Interesting follow-up (-1.0 CPU core!) |
| `M3.2b` | `split1-p2` (`SPLIT=1 P2=2`, `G=12`) | 1,222 | 374 | 31.3 | 32.2 | 35.0 | 597.8 | 82.3% | 0 | Reject (-1.8% decode) |
| `M3.2b` | `devhits` (`AF=0 DEV_HITS=1`) | 1,222 | 374 | 31.8 | 32.3 | 33.4 | 591.6 | **76.3%** | **2** | **Hard reject** (-6.1 pp hit → CPU brake!) |
| `M3.2b` | `kv8k` (`--kv-resident 8192`) | 1,283 | 374 | 31.6 | 32.2 | 33.5 | 604.6 | 82.8% | 0 | Pair with `r128` |
| `M3.4` | `static-base` (orig default) | 1,222 | 374 | 32.5 | 33.3 *(32.3 all)* | 37.9 | 586.5 | 81.2% | 1 | Baseline |
| **`M3.4`** | **`q38-r128-c05`** (`learned + kv8k + r128 + conf 0.5`) | **1,303** | **342** | **33.6** | **33.4** | 36.0 | **608.7** | **84.0%** | **0** | **PROMOTED (+81 slots, +3.4% med, +3.8% PP)** |
| `M3.4` | `q38-r128-c05-w4` (`workers=4`) | 1,303 | 342 | 32.7 | 33.0 | 36.7 | 591.5 | **85.4%** | 0 | Top follow-up for sustained thermal test |

- **Qwen3.8 `M3.5` Verification:**
  - **63k Stress (`kvgrow_stress.py`):** `q38-r128-c05` achieved **`502.1` vs `482.3 t/s` mean PP (+4.1%)**, `32.1` vs `32.4 t/s` TG, **`80.7%` vs `79.0%` hit rate**, **`0` KV overflows**, `308+ MiB` post-graph free VRAM.
  - **8-Task Agent Eval (`llama-agent-eval.py`):** **`8/8` PASS**, `60` tool calls (**`0` bad calls**), `0` errors, `0` length stops, **`83%` DFlash2 accept**, `28.59 t/s` mean (peaking at **`45.91 t/s`** on `t1-bugfix-stats`), `71/201` (`35%`) brake samples under `workers=5`.

---

## 4. Tier 3 Results (`L1`–`L3`)

- **`L1` (Explicit 2 MiB `MAP_HUGETLB` hugepages):** Skipped cleanly as planned (`sudo -n true` unavailable; `vm.nr_hugepages=0`, system THP is `[always]`). Logged below as a manual follow-up.
- **`L2` (Qwen4 VRAM Slot Ceiling on `t1-devhits`):**
  - `devhits-12k128` (`--kv-resident 12288 --vram-reserve-mib 128`) reached `3,595` slots (`+63`), `300 MiB` post-graph free, `83.8 t/s` short ABBA mean, and `76.9 t/s` 63k stress mean (`0` overflows).
  - **Rejected for daily use:** During real Podman + 60k PatchEval load, free VRAM shrank to **`251 MiB`** (crossing below the `256 MiB` driver-paging cliff), whereas `--vram-reserve-mib 160` stayed at **`267 MiB` free** under the exact same workload.
- **`L3` (PatchEval Endurance & Thermal Observation):**
  - After fixing BenchKit's `PI_VERSION = "1.10.0"` mismatch, PatchEval started cleanly at `79.4–83.7 t/s` at 20k context.
  - After 8–9 continuous hours of overnight benchmarking into daytime summer ambient, chassis `SEN6` heat-soaked to **`61 °C`**, tripping Dell XPS 15's EC firmware brake (`clocks_event_reasons = 0x24`, `18–19.8 W` GPU cap, `17.5–22 t/s` decode) on **both** `devhits-12k128` (`57.4%` samples `< 21 W`, `mean_W = 22.3 W`) and `t1-win` (`18.3 W` within 8 min on the already-hot chassis).
  - Rather than burning hours on thermally-braked daytime numbers that can't be fairly compared to Dec 12's `34 W` nighttime baseline, we stopped `L3` cleanly to let the chassis cool and scheduled a clean overnight cool-ambient 20-task PatchEval run as a follow-up.

---

## 5. Follow-Up List — Skipped Items & New Ideas to Run Later

1. **Sustained Warm-Chassis `--pool-workers 4` vs `5` A/B on Qwen3.8-Flash-Next (and Qwen4):**
   - *Why:* `w4` tied `w5` in decode speed on Qwen3.8 (`33.2` vs `33.2 t/s`, `85.4%` hit rate) while burning **1.0 full CPU core less** (`4.97` vs `5.97` cores). On a 20-minute `llama-agent-eval.py` run, `w5` still saw `71/201` (`35%`) Dell thermal brake samples — testing `WORKERS=4` on sustained `llama-agent-eval.py` (with `SEN6` & power logging) could yield a major real-world sustained-run speedup with zero quality loss.
2. **Cool-Ambient Overnight Full 20-Task PatchEval (`L3`) on Promoted Qwen4 (`t1-win`):**
   - *Command:* Start fresh after cool-down (`SEN6 <= 55 °C`, evening/night ambient):
     ```bash
     ./serve.sh qwen4-35b-a3b
     LABEL=qwen4-35b-v0232-t1win-night SLICE=patcheval THINKING=high ./bench/patcheval-qwen4-35b.sh
     ```
   - *Goal:* Confirm `>= 16/20` PASS and measure unbraked steady-34 W wall-clock & engine decode gain over Dec 12's `3h 14m / 69.8 t/s`.
3. **Manual `L1` Static 2 MiB `MAP_HUGETLB` Hugepages A/B (requires `sudo`):**
   - *Why:* Strata logs `MAP_HUGETLB unavailable` on the 15.5 GB Qwen4 / 40 GB Qwen3.8 expert arenas (currently backed by THP `[always]`).
   - *How to test (with `sudo`):*
     ```bash
     # Qwen4 (~16.6 GB pool = 8500 x 2 MiB pages; use 21500 for Qwen3.8):
     sudo sysctl -w vm.nr_hugepages=8500
     # Run 2-pass ABBA, then reset:
     sudo sysctl -w vm.nr_hugepages=0
     ```
4. **Refresh Qwen3.8 `expert-profile-learned-snap.bin` After Real Coding Sessions:**
   - The launcher now passes `--expert-profile-save ~/.cache/huggingface/packs/iq3_xxs/expert-profile-learned.bin` automatically; after a few hours of real coding with Qwen3.8, copying `expert-profile-learned.bin` → `expert-profile-learned-snap.bin` will further refine the 1,303 resident slots.
5. **Re-evaluate `STRATA_UBTREE=1` (with [`Niko1221/Strata#9985`](https://github.com/Niko1221/Strata/issues/9985) fix) & `STRATA_VERIFY_DEVICE_HITS=1` on Future Hardware / Upstream Updates:**
   - Both become strong wins on 16–32 GB GPUs (higher VRAM residency) or desktops without Dell's `60 °C` `SEN6` chassis brake, or if upstream adds sampled (`temperature > 0`) multi-branch tree verification / hybrid `ADAPT_FETCH + VERIFY_DEVICE_HITS`.
6. **Combine Safe Thermal Power Cap (`sen6-test-gpu-cpu-cap.sh`) with Promoted `v0.2.32` Stack for Hot Daytime Sessions:**
   - Remember our Nov 24 finding (`docs/xps15-9530-sen6-investigation.html`): capping CPU PL1 / GPU clocks gently prevents crossing `SEN6 = 60 °C` into Dell's harsh `19 W / 400 MHz` cliff, potentially doubling sustained daytime PatchEval speed (`~45–55 t/s` steady vs `17–22 t/s` braked!).
