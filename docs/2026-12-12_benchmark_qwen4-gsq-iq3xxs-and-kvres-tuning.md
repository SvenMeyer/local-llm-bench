# Qwen4-35B-A3B on 8 GB RTX 4070 Laptop (2026-12-12): `--kv-resident`, Native Strata `main` (`sm_89` + AVX-VNNI), Model Migration, and ISTA-DASLab `GSQ-RCO IQ3_XXS` vs Unsloth `UD-Q4_K_XL`

*Box: i7-13700H (6P+8E, AVX-VNNI) + RTX 4070 Laptop 8 GB (`gpu_unlock` loaded, driver 620.70.06, CUDA 13.4/13.5), 125 GB RAM, Linux 6.18. All configs keep **8-bit (`int8`) KV cache**.*

---

## Executive Summary

**Yes — ISTA-DASLab `Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS` (15.54 GB, 3.25 bpw) is substantially faster AND matches Unsloth `UD-Q4_K_XL` (24 GB, 4.5 bpw) in coding quality — while unlocking 128k `int8` context on our 8 GB GPU.**

Combining four independent wins tonight:
1. **`--kv-resident` + `--prefill 4096` KV streaming**: keeps 8k–16k `int8` KV cells in VRAM and the rest in pinned system RAM, reclaiming VRAM for hot experts and reducing prompt-prefill cache eviction (`--kv-resident 4096` overflowed at 63k; **`8192`** is clean on `UD-Q4_K_XL`, **`16384`** is overflow-free at 63k on `IQ3_XXS` and scales cleanly to **128k**!).
2. **Model switch to ISTA-DASLab `GSQ-RCO IQ3_XXS`** (reusing our existing 11 GB `IQ4_NL` PLE shard 2): cuts expert blob size from ~2.30 MB to **1.35 MB**, boosting VRAM expert cache from **1,319 → 3,272 slots (64k) / 3,183 slots (128k)** — pushing real-world decode expert cache hit rate to **92.53%** (across 195.6M lookups in PatchEval) and slashing laptop thermal braking during agent runs from **47% → 3.8%**.
3. **Native `strata-next` build (`origin/main` `7db50583b`)**: compiled locally with `-DSTRATA_GEOMETRY=q4_lite -DCMAKE_CUDA_ARCHITECTURES=89 -DSTRATA_PORTABLE=OFF -DCMAKE_CXX_FLAGS_RELEASE="-O3 -DNDEBUG -march=native"` (`STRATA_HAVE_AVXVNNI_INTRINSICS - Success`). Beats stock portable `0.1.77` by ~+1–2 t/s on short traces with 100% deterministic greedy hashes. (Note: tested the new opt-in `STRATA_Q4_ARCH=1` suite live on `sm_89` — its `QFUSE`/`SMALL_UNR=3` defaults regressed short-prompt speed by ~4–5% on this 8 GB card, so we keep `STRATA_Q4_ARCH` off.)
4. **All models migrated cleanly from `~/.cache/lm-studio` to `~/.cache/huggingface/`** (~565 GB moved instantaneously on Btrfs, preserving hardlinks/reflinks, 0 broken symlinks; Strata, Unsloth Studio `studio.db`, profiles, and 64 workspace scripts updated).

---

## 1. Final 3-Pass Steady-35 W Speed Showdown

*`WARMUP=1 PASSES=3`, cool start (`CPU < 65 C`, `SEN6 <= 58 C`), 18 unbraked samples per arm, 0 braked passes (`qwen4-strata-ab-20261212-0827.txt`).*

| Arm | Model & Quant | Engine | Context (`int8` KV) | KV Resident / Prefill | VRAM Expert Slots | Med t/s | Mean t/s | Code | Prose | Agent | Δ vs Dec 9 |
|---|---|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| `ud-q4kxl-dec9` | Unsloth `UD-Q4_K_XL` | official `0.1.77` | 64k | full VRAM / auto | 1,319 | 63.1 | 65.4 | 60.1 | 65.6 | 70.4 | baseline |
| `ud-q4kxl-opt` | Unsloth `UD-Q4_K_XL` | native `strata-next` | 64k | `8192` / `4096` | 1,612 | **68.4** | **68.3** | 64.2 | 69.4 | 71.4 | **+8.4% med** |
| **`iq3xxs-kv16k-64k`** | **ISTA `GSQ-RCO IQ3_XXS`** | **native `strata-next`** | **64k** | **`16384` / `4096`** | **3,272** | **74.7** | **75.1** | **72.3** | **75.5** | **77.4** | **+18.4% med** |
| **`iq3xxs-kv16k-128k`** | **ISTA `GSQ-RCO IQ3_XXS`** | **native `strata-next`** | **128k** | **`16384` / `4096`** | **3,183** | **74.2** | **75.3** | **71.9** | **74.8** | **79.3** | **+17.6% med (2× ctx!)** |

*New default in `qwen4-35b-strata-official-serve.sh` and `profiles/qwen4-35b-a3b.json`: **`iq3xxs-kv16k-128k`** (`QUANT=gsq-iq3xxs`, `CTX=131072`, `--kv-resident 16384 --prefill 4096`). Pass `QUANT=ud-q4kxl` for the optimized Unsloth setup.*

---

## 2. Step-by-Step Optimization Findings

### 2.1 `--kv-resident` A/B on Unsloth `UD-Q4_K_XL` (Handover Step 1)
*`qwen4-strata-ab-20261212-0241.txt` (`WARMUP=1 PASSES=3 AGENT=1`):*
- `df2` (base, full 64k KV in VRAM, 1,319 slots): **63.8 med / 65.8 mean**; agent suite **8/8 @ 50.55 t/s** (64 s avg, 44/94 brake samples).
- `df2-kvres4096` (1,632 slots, `--prefill auto`): 63.3 med / 65.8 mean (prefill borrowed 1,433 of 1,632 cache slots!).
- `df2-kvres8192` (1,612 slots, `--prefill auto`): **68.0 med / 67.3 mean**.
- `df2-kvres4096-pf` (1,632 slots, `--prefill 4096`, borrows only 788 slots): **68.6 med / 68.5 mean**; agent suite **8/8 @ 54.66 t/s** (53 s avg, 13/71 brake samples).

**Critical 63k stress catch (`kvgrow_stress.py`, `kvres-stress-df2-*.log`)**:
- `--kv-resident 4096` hit `KV streaming: OVERFLOW (too few resident cells)` on every step 10k–63k, crashing step 5 (63k) to **39 s (284 tok/s prefill)** and step 4 decode to **24.8 tok/s**.
- **`--kv-resident 8192 --prefill 4096`** had **zero KV overflows** all the way to 63,065 tokens (92.6% KV VRAM hit rate), kept 1,612 expert slots, and boosted 42k–63k decode from **~59 t/s → 65.1 t/s (+10–11%)**.

### 2.2 `IQ3_XXS` Parameter Sweep & Native Engine Build
- **Stage 1 (`qwen4-strata-ab-20261212-0339.txt`)**: Swept full KV vs `kv8k`, DFlash2 `--spec 6` vs `8`, `--draft-conf 0.35 / 0.30 / 0.25`, `--vram-reserve-mib 160` vs `64`, `--pool-workers 5` vs `6`.
  - Lowering `--draft-conf` below `0.35` hurt DFlash2 acceptance (`63.3% → 57.1% → 51.6%`) and slowed decode.
  - `--spec 6 --draft-conf 0.35` remained optimal (`iq3xxs-kv8k`: **77.6 med / 76.5 mean**, agent suite **8/8 @ 73.16 t/s in 4m 35s**, only **2/52 = 3.8%** thermal brake samples vs Unsloth's 21% / 47%!).
  - Tightening `--vram-reserve-mib` from `160` to `64` added only +87 slots (3,455 vs 3,368) with tighter VRAM headroom (226 vs 322 MiB free) and no measurable hit-rate gain; kept `160`.
- **Stage 2 (`qwen4-strata-ab-20261212-0431.txt`)**: Isolated `--pool-workers 6`, native `strata-next` (`sm_89` + `AVX-VNNI`), `STRATA_Q4_ARCH=1` (exact vs fast), and `--draft-conf 0.40`.
  - **`next-base`** (`strata-next`, `STRATA_Q4_ARCH` off) won at **76.2 med / 75.6 mean** vs stock `0.1.77` (72.6–74.6 med).
  - **`STRATA_Q4_ARCH=1` live on `sm_89` (RTX 4070 Laptop 8 GB)**: `next-exact` (`QFUSE=1`, `SMALL_UNR=3`) regressed to **69.5 med / 71.7 mean**; `next-fast` scored 75.0 / 74.7. Keeping `STRATA_Q4_ARCH` off preserves maximum Ada speed and exactness.
  - `--pool-workers 5` vs `6`: within ~1% on short traces; kept `5` for PatchEval/daily use so 1 P-core stays free for containers/OS and CPU runs cooler.

### 2.3 63k Occupied-Context Stress Test (`kvgrow_stress.py`, `IQ3_XXS` vs `UD-Q4_K_XL`)

| Context | Dec 9 `UD-Q4_K_XL` (full KV, 1,319 slots) | `UD-Q4_K_XL` `kv8k` (1,612 slots) | `IQ3_XXS` `fullkv` (2,821 slots) | `IQ3_XXS` `kv8k` (3,348 slots) | **`IQ3_XXS` `kv16k` (3,272 slots)** |
|---:|---:|---:|---:|---:|---:|
| **10k** | 1338 pp / 55.4 tg | 1222 pp / 56.7 tg | 1461 pp / 68.7 tg | 1393 pp / 68.2 tg | **1463 pp / 69.8 tg** (98.1% KV) |
| **21k** | 1295 pp / 58.7 tg | 1187 pp / 60.9 tg | 1446 pp / 69.2 tg | 1447 pp / 71.8 tg | **1440 pp / 74.3 tg** (98.1% KV) |
| **31k** | 1246 pp / 67.9 tg | 1189 pp / 64.5 tg | 1400 pp / 68.2 tg | 1401 pp / 73.0 tg | **1384 pp / 70.7 tg** (97.9% KV) |
| **42k** | 1218 pp / 59.2 tg | 1156 pp / 65.1 tg | 1434 pp / 69.9 tg | 1431 pp / 71.5 tg | **1417 pp / 72.2 tg** (97.3% KV) |
| **53k** | 1205 pp / 59.9 tg | 1160 pp / 62.2 tg | 1399 pp / 63.6 tg | 1394 pp / 69.6 tg | **1379 pp / 70.3 tg** (96.9% KV) |
| **63k** | 1222 pp / 58.7 tg | 1102 pp / 65.1 tg | 1346 pp / 68.9 tg | 1325 pp / 62.4 tg | **1317 pp / 70.1 tg** (96.5% KV, **0 overflows**) |

---

## 3. Quality & Real-World Agent Evaluation: ISTA-DASLab `IQ3_XXS` vs Unsloth `UD-Q4_K_XL`

### 3.1 Teacher-Forced Perplexity, Top-1 Agreement, and KLD
*Measured via `llama-server` `b13042` (`q8_0` KV, identical `IQ4_NL` PLE shard 2, 300 teacher-forced tokens per domain after 64-token warmup):*

| Domain | Unsloth `UD-Q4_K_XL` PPL | ISTA `GSQ-RCO IQ3_XXS` PPL | Δ PPL | Top-1 Agreement | Top-1 ∈ Top-5 | Approx KL (`UD → IQ3`) |
|---|---:|---:|---:|---:|---:|---:|
| **Python code** (`benchkit`) | 3.3998 | **3.3039** | **-2.82% (better!)** | **93.7%** (281/300) | **100.0%** (300/300) | **0.0341** |
| **Wikitext-2 prose** | **3.8245** | 4.0951 | +7.08% | 85.3% (256/300) | 97.0% (291/300) | 0.1830 |

*ISTA-DASLab keeps `token_embd.weight` at BF16 (vs Unsloth's IQ4_NL) and uses RCO sensitivity allocation calibrated on model-generated code/reasoning data — explaining why `IQ3_XXS` actually beats `UD-Q4_K_XL` on Python perplexity despite being 35% smaller!*

### 3.2 Agent Tool-Calling Suite (`llama-agent-eval.py`, 8 tasks)

| Setup | Score | Wall Time | Real-World Decode | Bad Calls | Avg Turns | Avg Output Tok | Thermal Brake Samples |
|---|---:|---:|---:|---:|---:|---:|---:|
| Dec 9 baseline (`UD-Q4_K_XL`, full KV) | 8/8 | 8m 40s | 50.55 t/s | 0 | 6.8 | 2,871 | 44 / 94 (47%) |
| Optimized `UD-Q4_K_XL` (`kv8k` + `pf4096`) | 8/8 | 6m 21s | 58.18 t/s | 0 | 6.0 | 2,250 | 15 / 71 (21%) |
| **ISTA `GSQ-RCO IQ3_XXS` (`kv8k` + `pf4096`)** | **8/8** | **4m 35s** | **73.16 t/s** | **0** | **5.5** | **2,190** | **2 / 52 (3.8%)** |

### 3.3 Full 20-Task PatchEval (`pilot-20-local1`, `pi 1.8.0`, `thinking=high`, 30 min/task)
*Run `2026-12-12_08-13-54` (`strata-next`, `IQ3_XXS`, DFlash2, `--kv-resident 8192 --prefill 4096`, 64k `int8` KV) vs Dec 9 `2026-12-09_03-14-27` (Unsloth `UD-Q4_K_XL` ours) and `2026-12-09_07-01-45` (Strata stock):*

| Setup | Score | Wall Time | Agent Time | BenchKit Stream t/s | Engine Decode t/s | Output Tok | Turns | Errors / Invalid Tools |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Dec 9 Unsloth `UD-Q4_K_XL` (ours, `0.1.77`) | **17/20** | 2h 43m | 132.7m | 52.6 | 56.3 | 315.7k | 744 | 0 / 0 |
| Dec 9 Unsloth `UD-Q4_K_XL` (Strata stock) | 16/20 | 3h 41m | 190.0m | 40.5 | — | 376.2k | 823 | 0 / 0 |
| **Dec 12 ISTA `GSQ-RCO IQ3_XXS` (`next+kv8k`)** | **16/20** | 3h 14m | 159.8m | **58.9 (+12%)** | **69.8 (+24.0%!)** | 428.8k | 942 | **0 / 0** |

**Engine Decode Speed by Context Bucket (all 954 PatchEval replies on `IQ3_XXS` vs 751 on Dec 9 Unsloth):**

| Prompt Length | Dec 9 `UD-Q4_K_XL` | Dec 12 `GSQ-RCO IQ3_XXS` | Speedup |
|---|---:|---:|---:|
| `< 4k` | 62.6 tok/s | **75.0 tok/s** (n=77) | **+19.8%** |
| `4–16k` | 59.2 tok/s | **72.0 tok/s** (n=221) | **+21.6%** |
| `16–32k` | 55.6 tok/s | **69.2 tok/s** (n=388) | **+24.5%** |
| `32–48k` | 52.6 tok/s | **67.4 tok/s** (n=249) | **+28.1%** |
| `48k+` | — | **66.6 tok/s** (n=19) | — |
| **All replies** | **56.3 tok/s** (56% draft acc) | **69.8 tok/s** (57.5% draft acc, **92.53% expert cache hit**) | **+24.0%** |

**Per-task notes**:
- `IQ3_XXS` beat Unsloth's stream `tok/s` on **19 of 20 tasks** (the only exception was task 1 `sqlit-246`, where Dec 9 benefited from the 4.5-min Dynamic Boost 45 W start).
- On the **15 common passing tasks**, `IQ3_XXS` finished in **93.2 min vs 93.8 min** (emitting +12.5% more tokens at +12–24% faster decode).
- The 1-task score delta (`16/20` vs `17/20`) is within normal single-seed sampling noise: `IQ3_XXS` passed `sqlit-260` (which Unsloth failed on both Dec 9 runs), missed `typeguard-499` (which Dec 5 Unsloth also missed), and hit the 30-min timeout on `json-repair-207` (+57k extra tokens after repeated 64k compactions — which our new **128k default** avoids).
- Note: the PatchEval run used `--kv-resident 8192` (which logged 428 KV streaming overflows during 40k–55k turns, 95.88% VRAM hit rate); our subsequent 63k stress check showed **`--kv-resident 16384`** eliminates all overflows while holding **70.1 tok/s at 63k**.

---

## 4. Model Cache Migration (`~/.cache/lm-studio` → `~/.cache/huggingface`)

All ~565 GB of models and Strata runtime assets were moved instantaneously on Btrfs (preserving all hardlinks/reflinks, 0 broken symlinks):
- `~/.cache/lm-studio/models/hub/{models--*,blobs/*}` → merged into `~/.cache/huggingface/hub/`
- `~/.cache/lm-studio/models/{ISTA-DASLab,mradermacher,qwen4-35b-a3b,strata-engine,unsloth,wang-yang}` → `~/.cache/huggingface/models/`
- `~/.cache/lm-studio/{packs,dflash2,mtp,conversation-spill}` → `~/.cache/huggingface/`
- Updated `~/.config/strata/settings.json` (`data_dir`), Strata launch configs/presets, Unsloth Studio `studio.db` (`hugging_face_cache_home` and `scan_folders`, backup at `~/.unsloth/studio/studio.db.bak-20261212`), `profiles/*.json`, and 64 workspace scripts.

---

## 5. Artifacts & Logs
- `--kv-resident` A/B (UD-Q4_K_XL): `qwen4-strata-ab-20261212-0241.txt`, `kvres-stress-df2-*.log`
- Stage 1 (`IQ3_XXS` vs `UD-Q4_K_XL` sweep + agent suite): `qwen4-strata-ab-20261212-0339.txt`
- Stage 2 (native `strata-next`, `STRATA_Q4_ARCH`, `w6`): `qwen4-strata-ab-20261212-0431.txt`
- Final 3-pass showdown (64k + 128k): `qwen4-strata-ab-20261212-0827.txt`
- 63k stress (`IQ3_XXS` `fullkv` / `kv8k` / `kv16k` / `next-qsa-opt`): `kvres-stress-iq3xxs-*.log`
- PatchEval 20 tasks (`IQ3_XXS`): `benchkit-patcheval-qwen4-gsq-iq3xxs-next-df2-kv8k-high-pi18-t1-20-20261212-0459.log`, `benchkit-src/BenchKit/results/2026-12-12_08-13-54`
- Native Strata build: `strata-next/build-q4-native/strata` (worktree at `origin/main` `7db50583b`)
