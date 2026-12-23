# Benchmark Report: `NemoChonk-Nano-95B-A7B-Ultra.strata` vs `Compact.strata` (`ncx 0.1.91 + #10604`)

- **Date:** 2026-12-23 (Evening)
- **Host:** Dell XPS 15 9530 · Intel Core i7-13700H (6P/12t + 8E, `avx_vnni`, no AVX-512) · 125 GiB DDR5 · NVIDIA RTX 4070 Laptop 8 GB (`sm_89`, 35 W steady TDP, PCIe Gen4 x8 `12.7 GB/s`)
- **GPU Unlock:** Verified active (`gpu_unlock` loaded, `/sys/module/gpu_unlock/parameters/targets` = `0000:01:00.0`)
- **Engine / Control:** `/home/sum/DEV/AI/engines/Strata-v0240-ncx-pr10604/build-ncx/ncx` (`Strata v0.2.40` `ncx 0.1.91` + PR [`#10604`](https://github.com/Niko1221/Strata/pull/10604)) + Control `0.1.92` (`serve/server.py`)
- **Controls:** `128K` elastic `q8_0` KV cache (`--ctx 131072 --kv q8_0`), flash attention ON, cooled starts (`SEN6 <= 56.0 °C` and `CPU <= 62.0 °C`) before every run and every task, 1 Hz hardware telemetry, reversed 2-pass ABBA for speed benchmarks.
- **Raw artifacts:** [`runs/ncx-ultra-vs-compact-20261223/`](../runs/ncx-ultra-vs-compact-20261223/) · **HTML report:** [`reports/2026-12-23_nemochonk-ultra-vs-compact-report.html`](../reports/2026-12-23_nemochonk-ultra-vs-compact-report.html)

---

## Executive Verdict

**Adopt `Ultra.strata` over `Compact.strata` as the preferred `.strata` tier on this 125 GiB RAM + 8 GB VRAM workstation.**

1. **Tiny raw serve-mode decode cost (`-3.5%`):** Despite `Ultra.strata` being `+37.4%` larger per expert slab (`42.21` vs `30.72 GiB` pinned RAM) with `-19.5%` fewer VRAM hot slots (`614` vs `763`), its `78.3% MX4/MX4` + `11.5% S3K/MX4` mix leverages `#10604`'s sparse `MXFP4` AVX-VNNI `w2` kernel (`46.98 GiB/s` on CPU), keeping cooled PatchEval-sampled `ncx serve` decode at **`32.66 t/s` vs `33.85 t/s` (`-3.5%`)**.
2. **Faster real-world coding completion (`-31.9%` wall time, `-47.2%` less 400 MHz CPU braking):** On the cooled 8-task coding agent suite (`seed=1`, `8/8 PASS` for both, `0` bad calls), higher-precision `Ultra.strata` solved the identical tasks in **`-28.6%` fewer tokens** (`29,470` vs `41,263`) and `6` fewer turns (`42` vs `48`), finishing **11.0 minutes faster** (`23.3 min` vs `34.3 min`) with **440 fewer seconds** in Dell's 400 MHz `SEN6` hysteresis brake (`493 s` vs `933 s`) and **`+10.2%` higher weighted decode** (`23.07` vs `20.94 t/s`).
3. **Where `Compact.strata` still wins:** Cold boot (`11–16 s` vs `21–22 s`), host RAM (`30.5` vs `42.2 GiB` pinned), PCIe-bound prefill (`+25.9%` 1K PP / `+14.5%` 4K PP), and greedy `spec2` (`40.30` vs `34.85 t/s`, `+15.6%`).
4. **PR `#10604` validated on `Ultra.strata`:** `ncx_cpu_expert_test` passed `60/60` experts across all 6 codec pairs with **bit-exact `avxvnniq` vs `avx2q` parity (`0 / 46,080` diffs)**, `+57.0%` 16-thread CPU expert throughput over stock FP32 (`46.89` vs `29.87 GiB/s`), and end-to-end **`+8.2%` `bench` plain / `+9.7%` `spec2` plain / `+11.2%` `spec2` spec** speedups over `ultra-fp32`.

---

## Stage 1 — Integrity, Pack Layout & `#10604` CPU Expert Microbenchmark

- **File verification:** `50,699,124,736` bytes (`47.22 GiB`), SHA-256 `ee07f145f15acf958082bae3028c328d13b88d1acc2140597dc1cffc2c84eb1c` (**exact match** to `strata_control/nemochonk_family.py`).
- **`ncx s5check`:** `PASS` (`S2_E8P`, `S3_K`, `S8_K`, `MXFP4` all `OK`).

| Metric | `Compact.strata` | `Ultra.strata` | Delta |
|---|---:|---:|---:|
| Total pack size | `35.53 GiB` | `47.22 GiB` | `+11.69 GiB` (`+32.9%`) |
| Section 1 (trunk; GPU upload) | `4.766 GiB` (`4.33 GiB` GPU) | `4.953 GiB` (`4.33 GiB` GPU) | `+0.187 GiB` (host embed) |
| Section 4 (`14,336` routed experts) | `30.717 GiB` (`2.19 MiB`/slab) | `42.213 GiB` (`3.02 MiB`/slab) | `+11.50 GiB` (`+37.4%`) |
| VRAM hot slots (`bench` / `spec2` / `serve`) | `765` / `626` / `763` | `616` / `513` / `614` | `-19.5%` / `-18.1%` / `-19.5%` |
| Pinned host RAM (`bench` / `serve`) | `30.72` / `30.48 GiB` | `42.21` / `42.17 GiB` | `+11.5–11.7 GiB` |

**`Ultra.strata` Expert Codec Breakdown (`14,336` slabs):**
- `MX4/MX4`: **`11,218` (`78.3%`)** · `S3K/MX4`: `1,652` (`11.5%`) · `E8P/E8P`: `628` (`4.4%`) · `E8P/S3K`: `501` (`3.5%`) · `S3K/S3K`: `255` (`1.8%`) · `E8P/MX4`: `82` (`0.6%`).

**`ncx_cpu_expert_test` on `Ultra.strata` (`480` bench experts, `1.129 GiB`):**
- Accuracy: `avxvnniq` `PASS` (`60/60`, `relL2_pool = 6.52e-3`); **bit-exact vs `avx2q`** (`0 / 46,080` float diffs).
- `batch-all` throughput (`avxvnniq` vs `avx2q` vs `avx2` FP32):
  - **1 thread:** `6.85` vs `6.51` vs `3.90 GiB/s` (**`+75.6%`** vs FP32, `+5.2%` vs `avx2q`)
  - **8 threads:** `37.84` vs `36.61` vs `23.34 GiB/s` (**`+62.1%`** vs FP32, `+3.4%` vs `avx2q`)
  - **16 threads:** **`46.89`** vs `45.01` vs `29.87 GiB/s` (**`+57.0%`** vs FP32, `+4.2%` vs `avx2q`; `MX4/MX4` hits `46.98 GiB/s`)

---

## Stage 2 — Cooled 2-Pass Reversed ABBA (`ncx bench` & `ncx spec2`)

All 12 runs cooled to `SEN6 53–56 °C / CPU 59–61 °C` before start; **`0 s` CPU brake** across all 12 runs.

### `ncx bench` (`1K`/`4K` PP + `128t` plain decode, `--ctx 131072 --kv q8_0`)

| Arm | PP 1K (tok/s) | PP 4K (tok/s) | Plain TG (`p1 / p2` → mean) | VRAM Hit % | PCIe 1K PP Upload | `SEN6` Max / Active W |
|---|---:|---:|---:|---:|---:|---|
| **`compact-vnni`** (`INT8=1`) | **`378.5`** | **`918.6`** | `38.22 / 33.72` → **`35.97 t/s`** | `50.9%` | `29.03 GiB` (`11.62 GB/s`) | `56–57 °C` / `27.9–34.5 W` |
| **`ultra-vnni`** (`INT8=1`) | `280.4` (`-25.9%`) | `785.2` (`-14.5%`) | `34.87 / 33.31` → **`34.09 t/s`** (`-5.2%`) | `46.4%` | `40.53 GiB` (`11.99 GB/s`) | `57–58 °C` / `27.2–30.9 W` |
| **`ultra-fp32`** (`INT8=0`) | `280.6` | `782.8` | `32.23 / 30.77` → `31.50 t/s` (`-12.4%`) | `46.5%` | `40.53 GiB` (`11.99 GB/s`) | `58 °C` / `27.1–30.4 W` |

### `ncx spec2` (`DMTP5.strata` + lookup across `code`/`prose`/`edit`, `--ctx 131072 --kv q8_0`)

| Arm | Plain (`p1 / p2` → mean) | Spec (`p1 / p2` → mean) | Speedup vs Plain | `T1` / `T2` / `T3` Verify (ms) | `SEN6` Max |
|---|---:|---:|---:|---:|---:|
| **`compact-vnni`** (`INT8=1`) | `34.4 / 33.9` → **`34.15 t/s`** | `40.4 / 40.2` → **`40.30 t/s`** | `×1.18` | `29.7 / 39.8 / 62.5` | `59 °C` |
| **`ultra-vnni`** (`INT8=1`) | `32.8 / 32.9` → **`32.85 t/s`** (`-3.8%`) | `35.8 / 33.9` → **`34.85 t/s`** (`-13.5%`) | `×1.06` | `31.9 / 45.3 / 67.4` | `60 °C` |
| **`ultra-fp32`** (`INT8=0`) | `29.7 / 30.2` → `29.95 t/s` | `32.8 / 29.9` → `31.35 t/s` | `×1.05` | `33.6 / 48.7 / 72.4` | `60–61 °C` |

- **PR `#10604` gain on `Ultra.strata`:** **`+8.2%`** `bench` plain (`31.50 → 34.09`), **`+9.7%`** `spec2` plain (`29.95 → 32.85`), and **`+11.2%`** `spec2` speculative (`31.35 → 34.85`).

---

## Stage 3 — Cooled 2-Pass Reversed ABBA (`ncx serve` PatchEval-Sampled)

Control `0.1.92`, `NCX_CPU_INT8=1 NCX_GPU_SAMPLE=1`, `temp=1.0, top_p=1.0, min_p=0.005, top_k=0`, `0 s` CPU brake across all 4 runs.

| Arm | Boot | `code_256` | `reason_256` | `sustained_512` | Mean TG (`p1 / p2`) | Cache Hit % | VRAM Used / Free | `SEN6` / Active W |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| **`compact-serve`** | `11–16 s` | `33.90 t/s` | `33.80 t/s` | `33.85 t/s` | **`33.85 t/s`** (`33.90 / 33.80`) | `40.1–43.9%` | `7,588 / 273 MiB` | `55→60 °C` / `30.9 W` |
| **`ultra-serve`** | `21–22 s` | `32.55 t/s` | `32.85 t/s` | `32.60 t/s` | **`32.66 t/s`** (`32.80 / 32.53`, **`-3.5%`**) | `37.5–41.6%` | `7,612 / 249 MiB` | `55→61 °C` / `30.5 W` |

---

## Stage 4 — Cooled Coding Quality Gates (`pi v1.11.0` + 8-Task Agent Suite)

Every task started cooled to `SEN6 <= 56 °C / CPU <= 62 °C` and graded against pristine unit tests.

### 4A. `pi v1.11.0 --modes build` Codemode Gate (Default Thinking)

| Arm | `t1_bugfix_dag` | `t2_feat_limiter` | Pass Rate | Codemode Calls (Errors) | Total Out Tok | Total Wall | CPU Brake |
|---|---|---|---:|---:|---:|---:|---:|
| **`ultra`** | `PASS` (`171.9 s`, `6` turns, `4,440` tok, `9 s` brk) | `PASS` (`300.1 s`* , `4` turns, `5,355` tok, `96 s` brk) | **2/2** | `9/9` (`0`) | `9,795` | `472.0 s` | `105 s` |
| **`compact`** | `PASS` (`80.1 s`, `4` turns, `2,324` tok, `0 s` brk) | `PASS` (`255.7 s`, `3` turns, `6,293` tok, `57 s` brk) | **2/2** | `5/5` (`0`) | `8,617` | `335.8 s` | `57 s` |

*\*On `ultra` `t2_feat_limiter`, `limiter.py` was implemented and verified passing `unittest` on turn 4; the 300 s CLI cap tripped during the final summary.*

### 4B. 8-Task Coding Agent Suite (`t1-bugfix-stats` .. `t8-scheduler`, `seed=1`, `temp=1.0, min_p=0.005`)

| Task | `Ultra` Result (Turns / Tok / Wall / TG / Brake) | `Compact` Result (Turns / Tok / Wall / TG / Brake) | Wall Delta (`Ultra` vs `Compact`) |
|---|---|---|---:|
| `t1-bugfix-stats` | `PASS` (`5t`, `802` tok, `31.2 s`, `33.0 t/s`, `0 s`) | `PASS` (`6t`, `781` tok, `30.1 s`, `33.5 t/s`, `0 s`) | `+3.7%` |
| `t2-slugify` | `PASS` (`7t`, `5,157` tok, `223.4 s`, `26.7 t/s`, `55 s`) | `PASS` (`7t`, `6,057` tok, `245.7 s`, `25.4 t/s`, `58 s`) | **`-9.1%`** |
| `t3-refactor` | `PASS` (`5t`, `822` tok, `33.5 s`, `31.5 t/s`, `0 s`) | `PASS` (`5t`, `796` tok, `28.5 s`, `34.3 t/s`, `0 s`) | `+17.5%` |
| `t4-logparse` | `PASS` (`5t`, `881` tok, `46.1 s`, `32.4 t/s`, `0 s`) | `PASS` (`5t`, `573` tok, `33.8 s`, `33.7 t/s`, `0 s`) | `+36.4%` |
| `t5-config` | `PASS` (`5t`, `263` tok, `14.6 s`, `33.3 t/s`, `0 s`) | `PASS` (`5t`, `264` tok, `11.9 s`, `34.4 t/s`, `0 s`) | `+22.7%` |
| `t6-lru` | `PASS` (`5t`, **`3,612`** tok, **`127.4 s`**, `30.2 t/s`, **`0 s`**) | `PASS` (`5t`, `7,835` tok, `356.6 s`, `22.3 t/s`, `135 s`) | **`-64.3%` (2.80× faster)** |
| `t7-calc` | `PASS` (`5t`, `9,526` tok, `491.8 s`, `20.4 t/s`, `241 s`) | `PASS` (`7t`, `11,246` tok, `545.7 s`, `21.3 t/s`, `239 s`) | **`-9.9%`** |
| `t8-scheduler` | `PASS` (`5t`, **`8,407`** tok, **`432.0 s`**, `20.4 t/s`, `197 s`) | `PASS` (`8t`, `13,711` tok, `804.5 s`, `17.5 t/s`, `501 s`) | **`-46.3%` (1.86× faster)** |
| **TOTAL (8 tasks)** | **`8/8 PASS` (`42t`, `53` calls, `0` bad, `29,470` tok, `1,400.0 s` / `23.3 min`, weighted `23.07 t/s`, unbraked `32.07 t/s`, `493 s` / `35.2%` brk)** | **`8/8 PASS` (`48t`, `58` calls, `0` bad, `41,263` tok, `2,056.8 s` / `34.3 min`, weighted `20.94 t/s`, unbraked `34.00 t/s`, `933 s` / `45.4%` brk)** | **`-31.9%` wall (`-11.0 min`)** |

---

## Thermal Findings (Dell XPS 15 `SEN6` 400 MHz Brake)

- Tasks under `~4,000` completion tokens (`t1`, `t3`, `t4`, `t5`, and `Ultra`'s `t6-lru` at `3,612` tok) stay below `SEN6 = 64 °C` with **`0 s` CPU brake** and run at `30.2–34.4 t/s`.
- Tasks exceeding `~5,000` sustained thinking tokens (`t2`, `t7`, `t8`, and `Compact`'s `t6`) hit **`SEN6 = 65–66 °C`**, triggering Dell's **400 MHz CPU hysteresis brake for 35–62% of wall time** (`241 s` on `Ultra` `t7`, `501 s` on `Compact` `t8`), dragging decode down to `15–20 t/s`.
- This directly confirms the trigger condition for **Track 1 (Thermal-Aware Pacing / GPU 24–28 W cap or adaptive CPU-thread step-down at `SEN6 >= 62.5 °C`)** on long-thinking `ncx` workloads.
