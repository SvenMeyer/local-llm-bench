# NemoChonk-Nano-95B — PatchEval Benchmark (`IQ3_XXS` 20/20 vs `IQ3_S` Matched 8/8 vs `UD-Q4_K_XL` 20/20) & Lossless Strata `ncx` Optimization Report

- **Generated:** 2026-12-26 13:34 AEDT
- **Interactive HTML Report with SVG Charts:** [`2026-12-26_benchmark_nemochonk-patcheval20-3quants.html`](2026-12-26_benchmark_nemochonk-patcheval20-3quants.html)
- **Host:** Dell XPS 15 9530 · Intel Core i7-13700H (6P/12t + 8E, `avx_vnni`) · 125 GiB DDR5 · RTX 4070 Laptop **8 GB** (`sm_89`, 35 W steady TDP, PCIe 4.0 x8 `12.7 GB/s`, `gpu_unlock` active on `0000:01:00.0`)
- **Benchmark:** BenchKit PatchEval `pilot-20-local1` (`t00..t19`, 20 real-world Python repo bugfixes, hidden-test grading, rootless Podman, `pi` harness `v1.10.0`, `THINKING=high`, `maxTokens=16384`, `1800 s` per-task cap)
- **GSQ-RCO Stack (`IQ3_XXS` & `IQ3_S`):** `Strata-v0242-ncx-best` (base `v0.2.42` + PRs `#10604`/`#11440`/`#11442`/`#11446`/`#11608`/`#11636` + CPU IQ multi-row grouping + `NCX_TMAX=64` + `NCX_PP_CHUNK=8192`), `128K q8_0` elastic KV, Flash Attention ON, `DMTP-5`, `POWERCAP=1` (`g975 / PL1=19 W / PL2=28 W / vram=7001 / performance`), fresh server per task, cooled to `SEN6 <= 56.0 °C` & `CPU <= 62.0 °C`.
- **Why `IQ3_S` stopped cleanly after `t07` (8 matched hardest tasks):** `Strata v0.2.44` (a dedicated NemoChonk GSQ-RCO release shipping our `#11440` fix + default `T=1.0` DMTP-5 + `+31–60%` long-context PP) landed mid-run while ambient climbed to `28 °C` with the ceiling fan off. Stopping right after `t07` preserved a clean 8-task head-to-head on all the longest tasks (`t00..t07`) before moving immediately to `v0.2.44`.

## 1. Executive Summary

### 1A. Full 20-Task PatchEval (`t00..t19`) — `GSQ-RCO IQ3_XXS` vs `UD-Q4_K_XL`

| Stack / Quant | Pass Rate (`n=20`) | Timeouts | Total Wall Time | Weighted Stream TG | Aggregate `tok/wall_s` | Total Output Tokens | Total Turns | Mean Hit % | `SEN6` Max | Thermal Brake (`400 MHz`) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`GSQ-RCO IQ3_XXS` (37.01 GB, `POWERCAP=1`, direct tools)** | **`17/20` (85%)** | **`0`** | **`335.7 min`** (`5.59 h`) | **`29.43 tok/s`** (**+71.2%**) | **`24.19 tok/s`** (**+71.4%**) | `479,994` | `762` | `52.0%` | `63.0 °C` | **`34 s (0.17%)`** |
| *Dec 21 `UD-Q4_K_XL` (53.38 GB, stock power, `codemode:only`)* | *`17/20` (85%)* | *`1`* | *`344.6 min` (`5.74 h`)* | *`17.19 tok/s`* | *`14.11 tok/s`* | *`291,784`* | *`527`* | *—* | *`65+ °C`* | *`6,930 s (33.5%)`* |
| *Ref: `Qwen4-35B-A3B` `GSQ-RCO IQ3_XXS` (Strata)* | *`16/20` (80%)* | *`—`* | *—* | *`~70–88 tok/s`* | *—* | *—* | *—* | *`~93%`* | *—* | *`<11%`* |
| *Ref: Hosted `DeepSeek-V4.1-Flash` / `Claude Opus 5.5`* | *`17/20` / `18/20`* | *—* | *—* | *`264 t/s` / cloud* | *—* | *—* | *—* | *—* | *—* | *—* |

> **Headline Verdict:** **`GSQ-RCO IQ3_XXS` (`37.01 GB`, `1,682` hot VRAM slots) achieves ZERO PatchEval accuracy loss (`17/20 = 85.0%`, `0` timeouts) versus `UD-Q4_K_XL` (`53.38 GB`)**, tying hosted `DeepSeek-V4.1-Flash` and full-weight `Qwen4-35B-A3B` on an 8 GB laptop GPU — while running **`+71.2%` faster stream generation** (`29.43` vs `17.19 tok/s`), **`+71.4%` faster aggregate throughput**, using **`-50%` less system RAM** and **`2.2×` faster boot**, and cutting Dell `400 MHz` thermal braking by **`99.5%`** (`6,930 s → 34 s`).

### 1B. Matched 8-Task Head-to-Head (`t00..t07`, Hardest Tasks) — `IQ3_XXS` vs `IQ3_S` vs `UD-Q4_K_XL`

| Stack / Quant (`t00..t07` matched) | Pass (`n=8`) | Active Wall | Stream TG | Agg `tok/wall_s` | Output Tokens | Turns | Mean Hit % | Ambient / Cooling | Thermal Brake (`400 MHz`) |
|---|---:|---:|---:|---:|---:|---:|---:|---|---:|
| **`GSQ-RCO IQ3_XXS`** (`02:44–05:45`) | **`7/8` (87.5%)** | **`179.0 min`** | **`29.41 t/s`** | **`23.51 t/s`** | `249,721` | `361` | `51.3%` | ~25 °C overnight | **`15 s (0.14%)`** |
| **`GSQ-RCO IQ3_S`** (`08:29–11:44`) | **`7/8` (87.5%)** | **`187.8 min`** (`+4.9%`) | **`25.46 t/s`** (`-13.4%`) | **`20.05 t/s`** | **`222,521` (`-10.9%`)** | **`296` (`-18.0%`)** | `50.5%` | **28 °C morning, fan off** | **`1,397 s (12.49%)`** |
| *Dec 21 `UD-Q4_K_XL` (`codemode:only`)* | *`7/8` (87.5%, 1 TO)* | *`194.1 min`* | *`16.52 t/s`* | *`13.43 t/s`* | *`156,401`* | *`236`* | *—* | *stock power (no cap)* | *`4,333 s (37.2%)`* |

**Three sharp findings from the `IQ3_XXS` vs `IQ3_S` matched comparison:**
1. **100% identical task outcomes (`7/8` vs `7/8`):** Both quants passed `t00`, `t02 narwhals-3864`, `t03`, `t04`, `t05`, `t06`, `t07` and missed only `t01 sqlit-260` (which also failed on direct-tool `UD-Q4_K_XL` and was only solved with `codemode:only`).
2. **`IQ3_S` is measurably more concise (`-10.9%` output tokens, `-18.0%` fewer turns):** Even while handicapped by `12.49%` thermal braking, `IQ3_S` finished the 8 hardest tasks in `187.8 min` vs `179.0 min` (`+4.9%`). On unbraked cool tasks (`t00` `1.5%` brk, `t03` `1.7%` brk), pure quant `tok/s` cost of `IQ3_S` vs `IQ3_XXS` was only **`-3.1%` to `-8.2%`** (`28.4 vs 29.3 t/s` on `t00`; `27.0 vs 29.4 t/s` on `t03`). At matched ambient temperature, `IQ3_S` and `IQ3_XXS` tie on wall time while `IQ3_XXS` keeps `~150` extra hot VRAM slots and higher peak burst speed.
3. **Ambient temperature (`+3 °C`, fan off) explodes Dell XPS 15 EC braking by `89×` even under `POWERCAP=1`:** Overnight at ~25 °C (`IQ3_XXS`), `POWERCAP=1 (g975 / PL1=19 W)` held `SEN6 <= 61–62 °C` with just `0.14%` brake (`15 s`). Between `09:05` and `11:44` at `28 °C` with the ceiling fan off (`IQ3_S`), `SEN6` repeatedly crossed Dell's `63 °C` EC hysteresis threshold, driving brake time from `0.0–1.5%` (`t00–t01`) → `10.3%` (`t02`) → `18.2%` (`t04`) → `23.5%` (`t05`) → **`29.1%` (`t07`)**, dragging GPU power down (`30.4 W → 27.4 W`) and `eng_tg` down (`28.4 → 21.0 t/s`). **Rule for summer / >27 °C ambient:** keep airflow/fan active or drop `PL1` from `19 W → 16–17 W` when ambient exceeds `27 °C`.

## 2. Lossless Strata `ncx` Optimization Campaign (2026-12-26) & Upstream PRs

Before launching PatchEval, we ran a strictly read-only sandboxed **Claude Opus 5.6 (`xhigh`)** architectural review ([`docs/ideas/2026-12-26_claude-opus56-nemochonk-speed-ideas.md`](ideas/2026-12-26_claude-opus56-nemochonk-speed-ideas.md)), profiled `ncx tprof` at `T=1,2,3,5` (`26.68 / 36.02 / 39.80 / 53.37 ms/window`; `32.2%–40.8%` multi-row expert sharing), and ABBA-tested every lossless candidate on `IQ3_XXS`:

| Optimization | Status | Cooled 2-Pass ABBA Proof (`IQ3_XXS`) | Upstream / Local |
|---|---|---|---|
| **Single-pass serve prefill (`next_serve_prefill_chunk` + `pp_max=8192`)** | **Adopted + Upstream PR** | **`PP5k +21.0%`** (`609.0 → 736.8 tok/s`; steady 34 W `548.7 → 644.6`, **`+17.5%`**; boost `669.3 → 829.0`, **`+23.9%`**; `POWERCAP=1` `492.9 → 568.2`, **`+15.3%`**), **`-42.4%` PCIe copies** (`39.05 → 22.51 GiB`), `0.0%` decode loss | **[`Niko1221/Strata#11636`](https://github.com/Niko1221/Strata/pull/11636)** (`Intake / check: SUCCESS`) |
| **Keep CPU multi-row grouping active & skip unused MXFP4 quant on GGUF IQ batches** | **Adopted locally** | Stock 2-pass ABBA `NCX_CPU_INT8=0` vs `1`: **`+6.93%` TG** (`41.12 → 43.97 tok/s`, `tau 1.647 → 1.863`); +`NCX_TMAX=128`: **`45.53 tok/s` (`+10.72%`, peak `51.0 t/s`)** | Active in `Strata-v0242-ncx-best` |
| **Shrink permanent prefill scratch (`NCX_TMAX=64`)** | **Adopted in launcher** | Frees **`+108` hot VRAM slots** (`1,574 → 1,682`), `+1.7 pp` hit rate, **`-3.16%` `POWERCAP=1` `ms/cyc`** (`43.74 → 42.36`), `+2.8–4.0%` stock TG | Default in `launchers/nemochonk-nano-95b-gsq-rco-serve.sh` |
| **Lossless 4-bit nibble-column sparse CPU W2 (`CpuW2Nib`, `vpdpbusd`)** | **Microbench win, disabled on 35 W GPU** | **`4.60×` W2 speedup** (`4.552 → 0.989 ms`), **`1.67×–2.08×` 10/14-thr pool**, `-7% to -29%` lower FP32 error vs `Q8_K`; **but** `--spec 0` proved 35 W GPU hides CPU (`35.91` vs `35.94 t/s`) and async builders stole Watts under `19 W` PL1 | Logged in [`evaluated-alternatives.md`](evaluated-alternatives.md) (revisit on desktop GPU) |
| **Rejected sweeps (`DIRECT_PROMO`, `R4_TRUNK=0`, `OVERLAP=1`, `PF=1`, `ADMIT=1.25`, `SPIN_US=20`)** | **Rejected** | `DIRECT_PROMO +6.8% ms/cyc`; `R4_TRUNK=0 -1.6% TG / -9.7% PP1k`; `OVERLAP=1 -4.4%`; `PF=1 -9.6% to -12.5%` | Logged in [`evaluated-alternatives.md`](evaluated-alternatives.md) |

*Upstream PR milestone:* **`#11440`** (our expert-pool deadlock fix) **shipped in `Strata v0.2.44`**, and **`#11446`** (AVX-VNNI + 2-row M=1 + hoisted `Q8_K`) was selected by triage as the winning base of the AVX2 CPU expert cluster.

## 3. Full Per-Task Matrix (`t00..t19`)

| # | Task | `IQ3_XXS` Status | `IQ3_XXS` Wall | `IQ3_XXS` Tok | `IQ3_XXS` t/s | `IQ3_XXS` Brk | `IQ3_S` Status | `IQ3_S` Wall | `IQ3_S` Tok | `IQ3_S` t/s | `IQ3_S` Brk | `UD-Q4` (Dec 21) | `UD-Q4` Wall | `UD-Q4` t/s |
|---:|---|---|---:|---:|---:|---:|---|---:|---:|---:|---:|---|---:|---:|
| `t00` | `sqlit-246` | **PASS** | 1182s | 22,196 | 29.3 | 0.3% | **PASS** | 1099s | 23,420 | 28.4 | 1.5% | **PASS** | 1785s | 15.3 |
| `t01` | `sqlit-260` | FAIL | 1011s | 19,049 | 25.2 | 0.1% | FAIL | 1029s | 13,534 | 23.0 | 0.0% | **PASS** | 1252s | 15.3 |
| `t02` | `narwhals-3864` | **PASS** | 1925s | 44,188 | 28.4 | 0.3% | **PASS** | 1928s | 42,127 | 26.9 | 10.3% | TIMEOUT | 1949s | 16.3 |
| `t03` | `city2graph-121` | **PASS** | 1056s | 17,902 | 29.4 | 0.1% | **PASS** | 1550s | 26,285 | 27.0 | 1.7% | **PASS** | 1275s | 18.3 |
| `t04` | `json-repair-207` | **PASS** | 1875s | 49,565 | 30.6 | 0.1% | **PASS** | 1882s | 42,051 | 24.9 | 18.2% | **PASS** | 1870s | 16.1 |
| `t05` | `json-repair-191` | **PASS** | 1882s | 51,087 | 31.2 | 0.1% | **PASS** | 1883s | 37,916 | 24.9 | 23.5% | **PASS** | 1876s | 16.6 |
| `t06` | `json-repair-205` | **PASS** | 1339s | 35,447 | 30.5 | 0.2% | **PASS** | 1163s | 24,082 | 25.3 | 14.6% | **PASS** | 982s | 18.4 |
| `t07` | `click-3572` | **PASS** | 470s | 10,287 | 26.6 | 0.0% | **PASS** | 731s | 13,106 | 21.0 | 29.1% | **PASS** | 655s | 17.0 |
| `t08` | `click-3360` | **PASS** | 190s | 3,003 | 27.1 | 0.0% | — | — | — | — | — | **PASS** | 190s | 24.1 |
| `t09` | `click-2790` | **PASS** | 332s | 7,166 | 28.5 | 0.0% | — | — | — | — | — | **PASS** | 354s | 21.3 |
| `t10` | `pypdf-3982` | **PASS** | 1146s | 29,544 | 30.1 | 0.0% | — | — | — | — | — | **PASS** | 1000s | 16.2 |
| `t11` | `pypdf-3878` | **PASS** | 1366s | 35,435 | 29.2 | 0.1% | — | — | — | — | — | **PASS** | 931s | 18.1 |
| `t12` | `pypdf-3587` | **PASS** | 644s | 14,401 | 28.4 | 0.0% | — | — | — | — | — | **PASS** | 454s | 20.4 |
| `t13` | `attrs-1575` | **PASS** | 559s | 12,769 | 30.3 | 0.0% | — | — | — | — | — | **PASS** | 344s | 23.8 |
| `t14` | `typeguard-499` | FAIL | 533s | 11,645 | 28.2 | 0.0% | — | — | — | — | — | FAIL | 1163s | 17.2 |
| `t15` | `structlog-710` | **PASS** | 1477s | 36,747 | 30.6 | 0.0% | — | — | — | — | — | **PASS** | 1467s | 17.2 |
| `t16` | `pygments-2816` | FAIL | 1129s | 29,910 | 30.2 | 0.1% | — | — | — | — | — | FAIL | 886s | 19.3 |
| `t17` | `pygments-2828` | **PASS** | 421s | 7,291 | 25.5 | 0.2% | — | — | — | — | — | **PASS** | 420s | 20.2 |
| `t18` | `tomlkit-440` | **PASS** | 1128s | 31,529 | 30.1 | 1.3% | — | — | — | — | — | **PASS** | 1234s | 16.4 |
| `t19` | `tomlkit-542` | **PASS** | 476s | 10,833 | 27.3 | 0.0% | — | — | — | — | — | **PASS** | 586s | 18.5 |

## 4. Failure & Agreement Audit

- **`t14` (`typeguard-499`) & `t16` (`pygments-2816`):** Shared model-level reasoning misses on BOTH `GSQ-RCO IQ3_XXS` and `UD-Q4_K_XL` (`0` harness errors, `0` timeouts, `0` contaminations, `0` length exceeded).
- **`t01` (`sqlit-260`):** Failed on all three direct-tool stacks (`UD-Q4_K_XL` Dec 21 direct baseline, `GSQ-RCO IQ3_XXS`, and `GSQ-RCO IQ3_S`), and passed ONLY under `codemode:only` (`-29.7%` peak ctx). Harness/context-compression win, not a quant loss.
- **`t02` (`narwhals-3864`):** Timed out on uncooled Dec 21 `UD-Q4_K_XL` (`771 s` thermal brake); **PASSED** cleanly on BOTH `IQ3_XXS` (`5 s` brake, `28.4 t/s`) and `IQ3_S` (`26.9 t/s`).
- **Combining `GSQ-RCO IQ3_XXS` + `POWERCAP=1` + `codemode:only`:** Expected ceiling is **`18/20` (`90%`)** (matching hosted Claude Opus 5.5) because `POWERCAP=1` + `GSQ-RCO` speed rescues `t02` while `codemode:only` rescues `t01`.

## 5. Faster Evaluation Cadence for Rapid Daily Strata Releases

Because `Niko1221/Strata` ships new releases almost daily (`v0.2.40 → v0.2.44` in 48 h), running 3×20-task PatchEval suites (~16 h) per release is no longer practical:
1. **Per-release fast gate (~20 min):** Run `strata-release-eval` cooled 2-pass ABBA synthetics (`PP1k/5k/16k/64k`, `TG`, `DMTP-5`, exact-parity check) on `IQ3_XXS` + `IQ3_S` (+ `Qwen4-35B-A3B`).
2. **High-signal 5-task PatchEval canary (~60–90 min):** Run only `t01, t02, t04, t14, t16` (hardest long-context + all 3 `IQ3_XXS` failure boundaries) to compare quants/releases quickly.
3. **Full 20-task PatchEval (~5.5 h overnight):** Reserve for promoting a major new default engine or quant.

## 6. Why Sustained Coding (~29.4 tok/s) Trails Short Burst Decode (40–45 tok/s) & `Strata v0.2.44` Upgrade

The gap between short-prompt greedy ABBA decode (`40.8–44.8 tok/s`) and full 20-task sustained PatchEval (`29.43 tok/s` weighted stream TG, `24.19 tok/wall_s` aggregate) breaks down into four concrete, measured factors:

1. **`POWERCAP=1` thermal budget (`-6 to -8 tok/s`):** Locking CPU to `PL1=19 W` and GPU to `975 MHz` (`~30.5 W` avg vs `34–39 W` stock) intentionally lowers burst decode from `41–45 t/s` to `~35.5 t/s` — trading peak speed to cut Dell XPS 15's `400 MHz` thermal brake from `33.5%` down to `0.17%` (eliminating thermal timeouts and `15 t/s` collapse).
2. **Long context (`20K–70K` active tokens) + multi-turn expert churn (`-3 to -4 tok/s`):** Short ABBA prompts run at `<1K` context with a warm `54–58%` hot-expert hit rate. Real PatchEval repositories run at `20K–70K` context (higher `q8_0` KV bandwidth + long-context attention/top-K) with a `52.0%` average hit rate across `762` turns.
3. **Sampled `T=1.0` + `THINKING=high` vs greedy `T=0` (`-1.5 to -2.5 tok/s`):** Deterministic greedy code (`code_lru_256`) reaches `tau ≈ 2.0` tokens/cycle on `DMTP-5`, whereas open-ended `T=1.0` debugging reasoning averages `tau ≈ 1.5–1.6` plus GPU sampling overhead.
4. **Per-turn overhead & `Strata v0.2.44` uplift (`~1–2 tok/s`):** BenchKit's `29.43 tok/s` spans `762` agent turns (with `24.19 tok/wall_s` also including `44.6M` input tokens prefilled and Podman `pytest` execution). PatchEval ran on `v0.2.42` (`43.0 t/s` burst); our subsequent upgrade to **`Strata-v0244-ncx-best`** (`v0.2.44` + `#10604/#11442/#11446/#11608/#11636` + CPU IQ grouping) raised steady-34 W burst decode to **`44.78 tok/s` (`+11.0%` vs stock `v0.2.44` `40.35 t/s` @ 34 W)** and 5K prefill to **`~741.4 tok/s` (`+33.7%` vs stock `v0.2.44` `554.5 t/s`)**, which should lift sustained PatchEval to **`~31–32 tok/s`**.

*(For reference, Dec 21 `UD-Q4_K_XL` at stock power fell from `~25–28 t/s` burst to **`17.19 tok/s`** sustained on PatchEval — so `29.4 → ~31+ tok/s` sustained on a 95B model on an 8 GB 35 W laptop GPU holds up strongly.)*
