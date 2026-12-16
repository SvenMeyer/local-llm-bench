# Overnight Lossless (0-ULP) Speed Optimization Plan — Strata `v0.2.32` on 8 GB VRAM

*Created: 2026-12-16 · Target Budget: **12+ hours** (designed for a fresh unattended session, e.g. `/goal`) · Hardware: Dell XPS 15 9530 — Intel i7-13700H (6P+8E, AVX-VNNI), NVIDIA RTX 4070 Laptop **8 GB** (`sm_89`, driver `620.70.06`, CUDA `13.4.92`, PCIe 4.0 x8 @ `12.7 GB/s`), **125 GB RAM**, Manjaro Linux (Btrfs `/home`).*

---

## 1. Self-Contained Context & Current Promoted Baselines

All third-party engines live outside this repo under `~/DEV/AI/engines/`:
- **Strata repo:** `~/DEV/AI/engines/Strata` at tag **`v0.2.32`** (`5b5df5c20`, engine `0.1.81`).
  - **Qwen4-35B-A3B binary (`q4_lite`):** `~/DEV/AI/engines/Strata/build-q4-native/strata` (built natively for `sm_89` + `-march=native`).
  - **Qwen3.8-Flash-Next binary (`flash_next`):** `~/DEV/AI/engines/Strata/build-fn-native/strata` (built natively for `sm_89` + `-march=native`).
  - **Server wrapper:** `/home/sum/.local/share/strata/terminal/0.1.77/python/bin/python3.12 serve/server.py`.
- **Models & packs:** `~/.cache/huggingface/` (all active paths verified; 0 broken symlinks).

### Active Promoted Baselines (Repo `main` @ `ab767f9`)

1. **Qwen4-35B-A3B (`ISTA-DASLab GSQ-RCO-IQ3_XXS`)** — `./serve.sh qwen4-35b-a3b`
   - Launcher: `launchers/qwen4-35b-strata-official-serve.sh` · Profile: `profiles/qwen4-35b-a3b.json`
   - Args: `256k` `int8` KV, `--kv-resident 16384 --prefill 4096 --vram-reserve-mib 160 --pool-affinity p-cores --pool-workers 5`, DFlash2 (`--spec 6 --draft-conf 0.35 --draft-tap block-input`), learned expert profile (`expert-profile-learned-snap.bin`).
   - Env defaults: `STRATA_ROUTE_TAIL_SKIP=0 STRATA_NATIVE_DENSE_ARENA=1 STRATA_CUDA_STACK_BYTES=256 STRATA_HC_SOA128=1 STRATA_GDN_PIPE_T8=1 STRATA_KV_STREAM_FAST=1`.
   - Baseline steady-34.4 W performance ([`2026-12-16_benchmark_strata-v0232.md`](2026-12-16_benchmark_strata-v0232.md)): **3,532 GPU expert slots** (`418 MiB` free), **79.4 t/s mean / 77.1 med** (`code 74.9`, `prose 78.8`, `agent 5.3k 84.5`), 63k stress **69.8 t/s** (`1,388.9 t/s` mean prefill, 0 KV overflows), 8/8 agent tool-calling suite.

2. **Qwen3.8-Flash-Next (`ISTA-DASLab GSQ-RCO-IQ3_XXS`)** — `./serve.sh qwen38-flash-next`
   - Launcher: `launchers/qwen38-flash-next-strata-serve.sh` · Profile: `profiles/qwen38-flash-next.json`
   - Args: `64k` `int8` KV, `--kv-resident 16384 --vram-reserve-mib 160 --pool-affinity p-cores --pool-workers 5`, DFlash2 (`--spec 6 --draft-conf 0.8`), static `expert-profile.bin`.
   - Env defaults: `STRATA_ROUTE_TAIL_SKIP=0 STRATA_ROUTE_PRIOR=1.5` + the 5 0-ULP flags (`HC_SOA128` is a no-op on `flash_next`).
   - Baseline steady-34.3 W performance: **1,222 GPU expert slots** (`374 MiB` free, 82.0% hit rate), `code 31.21`, `prose 30.48`, `agent 5.3k 38.45 t/s` (`602.8 t/s` prefill), `1/55` thermal brake samples.

### Mandatory Local Benchmarking House Rules (from `AGENTS.md`)

1. **Keep 8-bit (`int8`) KV cache and flash attention ON** — never trade away KV precision or exact routing (`STRATA_ROUTE_TAIL_SKIP=0`).
2. **Control for NVIDIA Dynamic Boost & Dell XPS 15 `SEN6` brake:**
   - First ~2 minutes on a cold laptop run at **~42–44 W Dynamic Boost** before settling to **~34.3–35.0 W steady state**. Always run a discarded warmup arm (`WARMUP=1` in `bench/qwen4-strata-ab.sh`) before comparing arms, and **never compare a 42 W arm against a 34.4 W arm**.
   - Cool down to **`SEN6 <= 58 °C`** and CPU `< 65 °C` before each arm; use **ABBA reversed pass order** across passes; log GPU W, `SEN6` max, and `400 MHz` P-core brake samples.
3. **Zero-quality-loss gate:** Every promoted optimization must either be **0-ULP / bit-exact** (or lossless speculative decoding targeting the exact same distribution) AND pass greedy sanity + `bench/llama-agent-eval.py` (`8/8`, 0 bad calls) + long-context stress (`0` KV overflows).
4. **Document every tested-and-rejected flag** in `docs/evaluated-alternatives.md` (with numbers and revisit trigger).

---

## 2. Already Tested & Tonight's 6-Arm Screening Results

### Already Rejected (Do NOT Re-Test)
- `STRATA_Q4_ARCH=1`, `STRATA_QFUSE=1`, `STRATA_SMALL_UNR=3` (regressed -5–9% on `sm_89`).
- `STRATA_DF2_KV_FUSE=1`, `STRATA_DF2_ATTN_SPLIT=1`, `STRATA_IQ3_SH9=1`, `STRATA_HC_Q8_Q4=1 STRATA_HC_Q8_FAST=2` (all regressed in `2026-12-16_benchmark_strata-v0232.md`).
- `STRATA_PCIE_FAST_LINK=1` (strict no-op on our `12.7 GB/s` PCIe 4.0 x8 link).
- `STRATA_ONE_TOKEN_COMMIT=1`, `STRATA_GDN_CONVL2=2`, `STRATA_GDN_TC=1`, `STRATA_DF2_BF16_RING=1`, `STRATA_DENSE_I8_TC=1` (for `T>=4`): **already ON by default** on Linux CUDA `sm_89`.

### Tonight's 6-Arm Quick Screening Pass (`2026-12-16 21:15–21:22`, 1 round × 3 prompts)
*Logs: `runs/screen-*-20261216-21*.log.engine` · Note: first 3 Qwen4 arms ran during 42.4 W Dynamic Boost; arm 4 (`q4-prefill`) settled to steady 34.4 W.*

| Arm | Slots | Free VRAM | Hit % | Code | Prose | Agent (5.3k) | Mean | Agent PP | GPU W | Braked | Takeaway |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `q4-base` | 3,532 | 418 MiB | 92.7% | 89.43 | 103.80 | 93.25 | 95.49 | 1,497.6 | 42.5 | 0 | Baseline (42.5 W boost) |
| **`q4-ubtree1`** (`STRATA_UBTREE=1`) | **3,532** | **416 MiB** | 91.8% | **101.65** | 90.63 | **102.34** | **98.21** | **1,515.2** | 42.4 | 0 | **BIG WIN (+13.7% code, +9.7% agent, +2 MiB VRAM only! Draft accept 62.0% → 66.2%)** |
| `q4-verify0ulp` (`GR_DOWN_NOSPILL + VERIFY_ASYNC_LAUNCH + FUSE_WAIT`) | 3,532 | 418 MiB | 93.0% | 84.27 | 97.51 | 75.33 | 85.70 | 1,515.8 | 42.2 | 0 | **Bundle regressed (-10.3% mean, -19.2% agent)** — isolate individually in Tier 2 |
| **`q4-prefill`** (`PROMPT_ATTN_P2=3 + QSA_SPLIT_ATTN=2`) | **3,532** | **418 MiB** | **93.6%** | 71.06 | 81.11 | **92.70** | **81.62** | 1,420.2 | **34.4** | 0 | **VERY PROMISING at steady 34.4 W** (`81.62` mean / **`92.70` agent** vs ~79.4 / 84.5 steady baseline!) |
| `q38-conf035` (`--draft-conf 0.35`) | 1,222 | 374 MiB | 82.6% | 31.21 | 31.24 | 38.30 | 33.58 | 576.3 | 34.3 | 2 | Ties `0.8` (`33.38`) |
| `q38-ubtree1` (`--draft-conf 0.35 + UBTREE=1`) | 1,222 | 372 MiB | 82.7% | 31.64 | 30.39 | 35.32 | 32.45 | 602.2 | 34.3 | 4 | Slight regression on 125B (tree verify CPU misses cost more than accept gain) |

---

## 3. Master 12-Hour Optimization Plan (3 Priority Tiers)

| Tier | Experiments | Estimated Time | Goal |
|---|---|---:|---|
| **Tier 1: High Priority** | `H1`–`H4` (Qwen4 UBTree + Split-Attn + Spec/Conf + 63k/179k Stress + Agent Eval) | **3.5 – 4.5 h** | Confirm & stack the two biggest leads (`STRATA_UBTREE` & `STRATA_QSA_SPLIT_ATTN` / `PROMPT_ATTN_P2`) at steady 34.4 W |
| **Tier 2: Medium Priority** | `M1`–`M3` (Qwen4 0-ULP kernel isolation + `DENSE_I8_TC` + `GDN_W64_PIPE` + `HC_Q8_UP_FAST=2`; Qwen3.8 learned profile & tuning) | **2.5 – 3.5 h** | Mine remaining 0-ULP CUDA kernel gains on Qwen4 and finish Qwen3.8 tuning |
| **Tier 3: Low Priority + Full Gate** | `L1`–`L3` (2 MiB Hugepages if sudo available, `--vram-reserve-mib` / `--kv-resident` fine-tune, **Full 20-task PatchEval** on final winner) | **4.0 – 4.5 h** | Squeeze final 1–3% + run gold-standard 20-task PatchEval verification |
| **Total** | Full sweep + final PatchEval + docs/promotion | **10.0 – 12.5 h** | Fits cleanly inside a 12-hour overnight window |

---

### Tier 1 — High Priority (~3.5 – 4.5 hours)

#### `H1` — Qwen4 `STRATA_UBTREE` + `STRATA_QSA_SPLIT_ATTN` + `STRATA_PROMPT_ATTN_P2` Steady-35 W ABBA Showdown (~75 min)
- **Why:** Tonight's screening showed **`STRATA_UBTREE=1`** hitting **101.65 t/s code / 102.34 t/s agent** at 42.4 W (+10–14% on coding prompts, +2 MiB VRAM), and **`STRATA_PROMPT_ATTN_P2=3 + STRATA_QSA_SPLIT_ATTN=2`** hitting **92.70 t/s agent at 34.4 W**!
- **Method:** Use `bench/qwen4-strata-ab.sh` with `WARMUP=1 PASSES=2 ROUNDS=2 AGENT=0` (12 unbraked reqs/arm at steady 34.4 W; ABBA reversed pass order; `SEN6 <= 58 °C` between arms).
- **Arms file (`bench/arms/qwen4-strata-ab-arms-20261217-h1.txt`):**
  1. `base`: promoted `v0.2.32` + 5 flags (exact current default)
  2. `ub1`: `+ STRATA_UBTREE=1` (Bayes-optimal DFlash2 tree + 0-ULP DFS GDN, sink on)
  3. `ub2`: `+ STRATA_UBTREE=2` (`r0_latch=1` variant — check `generate.cpp:30431`)
  4. `ub3`: `+ STRATA_UBTREE=3` (`sink=0` variant)
  5. `split2`: `+ STRATA_QSA_SPLIT_ATTN=2` (Split-K INT8 KV decode attention alone)
  6. `p2-3`: `+ STRATA_PROMPT_ATTN_P2=3` (IMMA + fused gate INT8 KV prefill attention alone)
  7. `ub1-split2`: `+ STRATA_UBTREE=1 STRATA_QSA_SPLIT_ATTN=2`
  8. `ub1-split2-p2`: `+ STRATA_UBTREE=1 STRATA_QSA_SPLIT_ATTN=2 STRATA_PROMPT_ATTN_P2=3`
- **Confirmation pass (~35 min):** Re-run top 3 arms + `base` with `WARMUP=1 PASSES=2 ROUNDS=2` (pooling `n=24` reqs/arm) to eliminate single-pass variance.

#### `H2` — Qwen4 Speculative Window & Draft-Confidence Sweep with Winning `UBTREE` Mode (~50 min)
- **Why:** `STRATA_UBTREE` explicitly supports `T<=8` trees (`generate.cpp:30431`), whereas our linear DFlash2 baseline was tuned at `--spec 6 --draft-conf 0.35`. Under tree speculation, `--spec 7` or `--spec 8` and slightly different `--draft-conf` (`0.20`, `0.30`, `0.35`, `0.45`) can increase accepted tokens per verify step with **zero quality loss** (target model still verifies every token).
- **Method:** `WARMUP=1 PASSES=2 ROUNDS=2 AGENT=0` via `bench/qwen4-strata-ab.sh` on top of `H1` winner:
  - `spec6-c35` (baseline from `H1`), `spec7-c35`, `spec8-c35`, `spec8-c25`, `spec8-c45`, `spec6-c25`.
  - Check VRAM headroom & CUDA graph capture stability up to `T=8` (`416 MiB` free at load; watch for any free VRAM drop below ~280 MiB).

#### `H3` — Qwen4 Long-Context Stress Test (63k + 179k, 256k `int8` KV) (~45 min)
- **Why:** `STRATA_QSA_SPLIT_ATTN=1|2` (Split-K decode attention) and `STRATA_PROMPT_ATTN_P2=1|2|3` (IMMA prefill attention) have their **largest theoretical impact at long context (30k–179k)**, where QSA attention overtakes MoE decode time. Also verifies `STRATA_UBTREE` has 0 KV overflows and stays fast at 63k–179k.
- **Method:**
  1. Run `python3 bench/kvgrow_stress.py` (6 steps, 10k → 63k) on `base` vs `H1+H2 winner` (plus test `STRATA_QSA_SPLIT_ATTN=1` vs `=2` if `=2` didn't already dominate).
  2. Run a 128k–179k multi-turn stress check on the winner (verify `0` KV overflows, recall accuracy at every turn, and decode tok/s at 90k–179k).

#### `H4` — Qwen4 Lossless / Quality Gate on Tier-1 Winner (~30 min)
- **Checks:**
  1. Greedy `temp=0` parity check (`seed=7`, `max_tokens=400`) comparing `base` vs Tier-1 winner (confirm 0-ULP match for non-tree flags, and verify clean deterministic code output for `UBTREE`).
  2. Run `LABEL=tier1-winner-s1 python3 bench/llama-agent-eval.py` and `SEEDS=2` (2 full passes of the 8-task tool-calling suite) — require **8/8 PASS, 0 bad tool calls, 0 errors**.

---

### Tier 2 — Medium Priority (~2.5 – 3.5 hours)

#### `M1` — Qwen4 Remaining Untested 0-ULP CUDA Kernel Switches (~75 min)
- **Why:** Several source-verified 0-ULP / `sm_80+` switches are still off by default on `sm_89`:
  1. **Isolate the `q4-verify0ulp` bundle** (bundle regressed -10%, likely due to `VERIFY_ASYNC_LAUNCH` or `FUSE_WAIT` — test each alone!):
     - `nospill`: `STRATA_GR_DOWN_NOSPILL=1` (0-ULP `STACK:0 LOCAL:0` Q8_0 down kernel)
     - `async`: `STRATA_VERIFY_ASYNC_LAUNCH=1`
     - `fusewait`: `STRATA_FUSE_WAIT=1`
  2. **Additional 0-ULP decode / GDN / dense-TC switches:**
     - `hc-up2`: `STRATA_HC_Q8_UP_FAST=2` (0-ULP decoupled Q8_0 HC up path without `sm_90+` DSM clusters — verify compatibility with `STRATA_HC_SOA128=1`)
     - `gdn-w64-9` / `gdn-w64-10` / `gdn-w64-12`: `STRATA_GDN_W64_PIPE=9|10|12` (extends double-buffered GDN pipe down to `T=1` single-token fallback steps, replacing `STRATA_GDN_PIPE_T8=1` which only runs for `T>=2`)
     - `i8tc-t2`: `STRATA_DENSE_I8_TC_MIN_T=2` (and `=3`, default is `4`)
     - `i8tc-ext`: `STRATA_DENSE_I8_TC_K512=1 STRATA_DENSE_I8_TC_FUSE=1 STRATA_DENSE_I8_TC_CPASYNC=1 STRATA_DENSE_I8_TC_L2ACT=1` (check greedy parity — reject if any quality drift or >0-ULP regression)
- **Method:** Screen in two 4-arm steady-35 W ABBA batches (`WARMUP=1 PASSES=2 ROUNDS=2`) on top of the Tier-1 winner. Only keep flags that beat the Tier-1 winner by ≥1.0% with 0-ULP / parity verified.

#### `M2` — Qwen4 `STRATA_ADAPT_FETCH=0 STRATA_VERIFY_DEVICE_HITS=1` vs Default `STRATA_ADAPT_FETCH=2` (~25 min)
- **Why:** `nv_defaults.cpp:161-162` turns on `STRATA_ADAPT_FETCH=2` on ≤16 GB GPUs (which explicitly disables `STRATA_VERIFY_DEVICE_HITS=1` and is slightly non-bit-exact). Now that we have 3,532 slots (34.5% coverage, 92–95% hit rate), check whether turning off `ADAPT_FETCH` and enabling on-device hit planning (`STRATA_VERIFY_DEVICE_HITS=1`) is faster or slower on steady-35 W decode & 63k stress.

#### `M3` — Qwen3.8-Flash-Next (`build-fn-native/strata`) Deep Tuning (~75 min)
- **Why:** Qwen3.8 already jumped to `1,222` slots / `38.45 t/s` agent / `602.8 t/s` prefill, leaving 3 untouched lossless levers:
  1. **Workload-learned expert profile (~25 min):** Run 2 passes of coding/agent prompts with `--expert-profile-save ~/.cache/huggingface/packs/iq3_xxs/expert-profile-learned.bin`, snapshot it, and A/B learned profile vs static `expert-profile.bin` (measure hit rate & decode gain).
  2. **Prefill chunk & P-core worker sweep (~30 min):** A/B `--prefill 2048` and `--prefill 4096` vs `auto` (`768`), and `--pool-workers 5` vs `6` (all 6 P-cores) vs `7` (watch 400 MHz brake samples!).
  3. **VRAM slot stretch (`--kv-resident 8192` vs `16384`) + 63k stress (~20 min):** Check how many extra slots `--kv-resident 8192` adds on 64k Qwen3.8 (`~1,340` slots?) and verify `0` KV overflows on `bench/kvgrow_stress.py`.
  4. **Check `STRATA_QSA_SPLIT_ATTN=2` & `STRATA_PROMPT_ATTN_P2=3`** on Qwen3.8 (both apply to `flash_next` `int8` KV!).

---

### Tier 3 — Low Priority & Final Gold-Standard Validation (~4.0 – 4.5 hours)

#### `L1` — Explicit 2 MiB Hugepages (`MAP_HUGETLB`) A/B on Qwen4 (~20 min)
- **Why:** Host has `vm.nr_hugepages = 0` (`THP = [always]`). Strata logs `MAP_HUGETLB unavailable (needed ~7800 2 MiB pages)` for Qwen4's 15.5 GB expert arena.
- **Note:** Requires `sudo sysctl -w vm.nr_hugepages=8500` (and reset `0` afterward). **Skip automatically if non-interactive `sudo -n true` is unavailable**; log as manual follow-up.

#### `L2` — Qwen4 Expert Slot Ceiling (`--vram-reserve-mib` & `--kv-resident` Fine-Tune) (~35 min)
- **Why:** With `v0.2.32`, post-load free VRAM is `418 MiB` (`316 MiB` after graph capture). Test `--vram-reserve-mib 128` and `--kv-resident 12288` vs `16384` on `256k` `int8` KV + 63k/179k stress to see if +150–250 extra GPU slots are stable without driver paging (<256 MiB free triggers paging — hard abort if decode drops or any KV overflow occurs!).

#### `L3` — Full 20-Task PatchEval Confirmation on Final Promoted Qwen4 Winner (~3.2 – 3.5 hours)
- **Why:** If Tier 1 + Tier 2 yield a ≥4% verified speedup over the `v0.2.32` baseline (e.g., if `UBTREE` + `QSA_SPLIT_ATTN` push steady-35 W decode into the **85–90+ t/s** range), run a full 20-task `bench/patcheval-qwen4-35b.sh` run!
- **Gate:** Must match or beat our **16/20** baseline with **0 errors / 0 invalid tool calls** and measurably faster wall-clock time / engine decode tok/s than Dec 12's `3.7 h / 69.8 tok/s`!

---

## 4. Promotion Criteria & Fresh-Session Deliverables

1. **Promote a flag/setting ONLY if:**
   - Pooled steady-35 W ABBA gain is **≥ +1.5%** (or ≥ +5% long-context prefill/decode with no short-prompt regression),
   - **0-ULP / lossless** (passes greedy sanity + `8/8` agent suite with 0 bad calls + `0` KV overflows at 63k–179k),
   - Does **not** increase Dell 400 MHz thermal brake rate or drop post-graph free VRAM below ~280 MiB.
2. **Files to update upon completion:**
   - Winners: `launchers/qwen4-35b-strata-official-serve.sh`, `profiles/qwen4-35b-a3b.json`, `launchers/qwen38-flash-next-strata-serve.sh`, `profiles/qwen38-flash-next.json`, `MODELS-HOW-TO-START.md`, `README.md`, `docs/SETUP-GUIDE.md`, `docs/lab-notebook.md`.
   - New benchmark report: `docs/2026-12-17_benchmark_lossless-speed-sweep.md` (with raw arm files under `bench/arms/`).
   - Rejected / no-op candidates: record every tested-and-rejected flag in `docs/evaluated-alternatives.md` with exact measurements and revisit triggers.
   - Commit & push everything cleanly; leave no Strata server running at the end (`./serve.sh qwen4-35b-a3b stop`).
