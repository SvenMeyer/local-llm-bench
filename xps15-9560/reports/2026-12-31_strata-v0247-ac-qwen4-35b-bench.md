# XPS 15 9560 — Strata `v0.2.47` (`q4_lite 0.1.99`) AC-Powered Qwen4-35B-A3B Benchmark (2026-12-31)

- **Machine:** Dell XPS 15 9560 (BIOS `1.13.0`) · Intel Core i7-7700HQ (4c/8t AVX2) · 31 GiB DDR4 · NVIDIA GeForce GTX 1050 Mobile 4 GiB (`sm_61`, Pascal, PCIe Gen 3 x16 @ `13.1 GB/s`) · Samsung SSD 990 PRO 1TB NVMe · Manjaro Linux (`linux618` `6.18.68-1` LTS, `nvidia-580xx` `580.196.11`)
- **EC & Power State Recovery:** After a 6-day full battery drain (`71% → 0%`) + dead `ML1220` CMOS battery caused a hard EC + RTC cold reset, the Dec 25 EC lockup (`ACPI Error: AE_TIME` / `_Q66`, `0 W` charging, `800 MHz` `BD_PROCHOT` clamp) cleared completely. Both arms below ran on **AC power (`ac_online=1`, battery charging at `~28 W`)** with **full CPU turbo (`2.88–3.52 GHz`)**, **full GPU `P0` (`1,652–1,656 MHz` avg, `1,733 MHz` peak)**, and **0 EC errors** across the entire boot.
- **Fork vs Official Parity Note:** All 6 fork-only commits on `SvenMeyer/Strata:rtx40xx-8gb` above `v0.2.47` (`03bfd7fa6`) touch exclusively `engine/src/nemochonk/ncx/*` (NemoChonk-Nano-95B), and our earlier Qwen4 fixes (`link >= 1.50 * cpu_gbs`, `probe_pcie_h2d_gbps`, `attn_pf_dev`) are already merged into upstream `v0.2.47`. Therefore official `strata-q4-lite-0.1.99-linux-x86_64-cuda-cuda12.tar.gz` (CUDA 12.9, `archs: 60;61;...;89`) + `strata-control-0.1.99-linux-x86_64.tar.gz` matches our fork's `q4_lite` code 100% while providing prebuilt Pascal `sm_61` binaries.
- **Model & Controls:** `Qwen4-35B-A3B` (`ISTA-DASLab GSQ-RCO-IQ3_XXS`) + DFlash-2 (`q4_0-selq4`, `--spec 6`, `--draft-conf 0.35`), `16k int8` KV (auto `--kv-resident 8192/16384`), `PLE_IO=direct` (NVMe), `--vram-reserve-mib 160`, `--pool-workers 3`, `EFFORT=off`, identical `smoke` (`17*23 → 391`) + `warmup` (96t) before measured prompts.
- **Runner & Raw Artifacts:** [`scripts/bench-qwen4-compare.py`](../scripts/bench-qwen4-compare.py) · raw logs & 1 Hz telemetry CSVs in `xps15-9560/runs/v0247-ac-bench/`.

---

## 1. AC-Powered Comparison (`0.1.94-base` vs `0.1.99-base`)

| Metric | `0.1.94-base` (`v0.2.42`, AC `P0`) | **`0.1.99-base` (`v0.2.47`, AC `P0`, deployed)** | Delta (`0.1.99` vs `0.1.94`) |
|---|---:|---:|---:|
| **Cold Boot (Server Ready)** | `13.0 s` | **`13.0 s`** | `0.0%` *(vs `38.1 s` clamped on Dec 25: **2.9× faster**)* |
| **GPU Expert Slots** | `440` (`0.50 GiB`) | `408` (`0.46 GiB`) | `-32` slots (`-7.3%`, ~40 MiB larger binary/ctx) |
| **Free VRAM (Req Start)** | `290 MiB` | `292 MiB` | `+2 MiB` |
| **Auto KV-Spill** | `8,192 / 16,384` | `8,192 / 16,384` | Identical (`99.2–99.7%` VRAM KV hit) |
| **`CpuMoeMissPool` Calib** | `7.4 GB/s` CPU vs `13.1 GB/s` PCIe → `pcie_frac=1.00` | `8.1 GB/s` CPU vs `13.1 GB/s` PCIe → `pcie_frac=1.00` | Both select full PCIe DMA (`13.1 / 8.1 = 1.62 ≥ 1.50`) |
| **`smoke` (`17*23`, 39→4t)** | `391` · PP `27.7` · TG `14.5 t/s` (`1.69 s`) | `391` · PP `27.9` · TG `14.6 t/s` (`1.76 s`) | Parity exact (`391`) |
| **`warmup` (52→96t, greedy)** | PP `29.9` · TG `21.4 t/s` (`6.22 s`) | **PP `30.0` · TG `22.1 t/s` (`6.09 s`)** | **`+3.3%` TG** (`-2.1%` wall) |
| **`p1_short_code` (79→160t, greedy)** | PP `72.3` · TG `19.6 t/s` (`9.24 s`, `67.8%` hit) | **PP `73.2` · TG `19.8 t/s` (`9.18 s`, `68.2%` hit)** | **`+1.2%` PP · `+1.0%` TG** |
| **`p2_med_code` (595→256t, greedy)** | PP `156.2` · **TG `18.8 t/s`** (`17.41 s`, `67.0%` hit, `187/229` draft) | **PP `156.6`** · TG `16.9 t/s` (`18.97 s`, `65.0%` hit, `178/256` draft) | `+0.3%` PP · `-10.1%` TG *(draft acc `81.7%→69.5%`, per-step latency `-1.5%` faster: `194 vs 197 ms/step`)* |
| **`p3_sampled` (101→256t, `T=0.7`)** | **PP `93.7` · TG `13.1 t/s`** (`20.55 s`, `87.8%` hit) | PP `93.0` · TG `12.8 t/s` (`21.13 s`, `85.1%` hit) | `-0.7%` PP · `-2.3%` TG (`-2.7 pp` hit from `-32` slots) |
| **Total Wall (`p1+p2+p3`)** | `47.21 s` | `49.28 s` | `+4.4%` (`+2.07 s`, almost all from `p2` draft variance) |
| **GPU Clock (`P0` avg / max)** | `1,656 / 1,733 MHz` (`77 °C` max) | `1,652 / 1,733 MHz` (`78 °C` max) | Identical (no GPU throttling) |
| **CPU Clock (`P0` avg / max)** | `2,875 / 3,491 MHz` (`97 °C` max) | `2,899 / 3,522 MHz` (`99 °C` max) | Identical (no `800 MHz` brake!) |
| **VRM `SEN2` (start → peak)** | `39.0 → 64.0 °C` (fan max `4,714 RPM`) | `51.0 → 69.0 °C` (fan max `4,896 RPM`) | Clean, `0` EC `AE_TIME` errors |

---

## 2. Key Insights

1. **Unclamping the EC (`3.5 GHz` + `P0` AC vs Dec 25's `800 MHz` + `P3`) delivered a massive speedup across the board:**
   - Cold boot dropped **`38.1 s → 13.0 s`** (**2.9× faster**).
   - `p1_short_code` decode jumped **`12.6 → 19.8 tok/s`** (**+57%**), `p2_med_code` prefill jumped **`118.9 → 156.6 tok/s`** (**+32%**) and decode **`13.2 → 16.9–18.8 tok/s`** (**+28–42%**), and total wall time dropped **`62.85 s → 47.2–49.3 s`**.
2. **`0.1.99` (`v0.2.47`) matches `0.1.94` on core throughput while adding 5 releases of stability/correctness fixes:**
   - `warmup` (`+3.3%`), `p1_short_code` (`+1.0%` TG, `+1.2%` PP), and `p2` prefill (`+0.3%`) are slightly faster on `0.1.99`, and `p2` per-verify-step latency is actually slightly lower (`194.2 ms/step` vs `197.1 ms/step`).
   - The small `-2.3%` gap on `p3_sampled` comes from `0.1.99`'s larger binary/CUDA context using `~40 MiB` more VRAM, reducing auto-allocated hot expert slots from `440 → 408` (`-32` slots, `-2.7 pp` cache hit rate). If desired later, `--vram-reserve-mib 128` can reclaim those ~32 slots while still leaving `~260 MiB` free VRAM.
3. **Thermal note for sustained workloads:** With the EC unstuck and full turbo active, `i7-7700HQ` briefly peaked at `97–99 °C` and `SEN2` reached `69 °C` during back-to-back runs without tripping `BD_PROCHOT` or `AE_TIME`. For long unattended sessions, setting a moderate RAPL cap (e.g. `PL1 = 25 W`) remains a good optional follow-up.
4. **Deployed default:** Updated [`xps15-9560/launchers/serve-qwen4.sh`](../launchers/serve-qwen4.sh) and `xps15-9560:~/DEV/AI/serve-qwen4.sh` to **`strata-q4-lite-0.1.99-cuda12`** + **`~/.local/share/strata/control/0.1.99`** with the winning tuned flags below (keeping `0.1.94` alongside for instant rollback).

---

## 3. Lossless 4-Arm Tuning Sweep on `0.1.99` (Slot Recovery + Hybrid CPU/PCIe Misses)

Raw artifacts: `xps15-9560/runs/v0247-tune-sweep/summary.json`. All 4 arms verified exact `17*23 → 391` parity, `16k int8` KV, `ac=1`, `0` EC errors:

| Arm (`0.1.99`) | Slots (Free VRAM) | `pcie_frac` | Boot | `warmup` (52→96t) | `p1_short_code` (79→160t) | `p2_med_code` (595→256t) | `p3_sampled` (101→256t, `T=0.7`) | Total Wall (`p1+p2+p3`) | Peak GPU / CPU / `SEN2` |
|---|---|---:|---:|---|---|---|---|---:|---|
| `0.1.99-base` (`r=160`) | `408` (`292 MiB`) | `1.00` (auto) | `13.0 s` | `30.0` PP · `22.1` TG | `73.2` PP · `19.8` TG (`9.18 s`) | `156.6` PP · `16.9` TG (`18.97 s`) | `93.0` PP · `12.8` TG (`21.13 s`) | `49.28 s` | `78 / 99 / 69 °C` |
| `0.1.99-r48` (`r=48`) | **`509`** (`180 MiB`) | `1.00` (auto) | `12.0 s` | `30.1` PP · `22.6` TG | `79.4` PP · `19.4` TG (`9.24 s`) | `156.9` PP · `17.3` TG (`18.58 s`) | `94.1` PP · `13.0` TG (`20.74 s`) | `48.56 s` (`-1.5%`) | `76 / 95 / 62 °C` |
| `0.1.99-r48-kvgrow` (`r=48`, `--kv-grow`, `AUTO_RES=0`) | `403` (`184 MiB`) | `1.00` (auto) | `12.0 s` | `29.9` PP · `22.2` TG | `77.1` PP · `20.2` TG (`8.93 s`) | `156.3` PP · `16.6` TG (`19.33 s`) | `94.2` PP · `13.6` TG (`20.04 s`) | `48.30 s` (`-2.0%`) | `77 / 98 / 68 °C` |
| **`0.1.99-r48-pf62` (deployed)** | **`509` (+101)** (`180 MiB`) | **`0.62`** | **`10.0 s`** | **`28.9` PP · `23.1` TG** | **`81.1` PP · `23.0` TG (`7.94 s`)** | **`158.2` PP · `20.0` TG (`16.60 s`)** | **`95.6` PP · `15.8` TG (`17.29 s`)** | **`41.83 s` (-15.1%)** | `81 / 99 / 70 °C` |
| `0.1.99-r48-kvgrow-pf65` (`+EVICT_SYNC=0`) | `403` (`184 MiB`) | `0.65` | `10.0 s` | `28.7` PP · `21.7` TG | `75.6` PP · `22.5` TG (`8.16 s`) | `157.7` PP · **`21.2` TG (`15.88 s`)** | `93.8` PP · `15.6` TG (`17.51 s`) | `41.55 s` (`-15.7%`) | `81 / 100 / 70 °C` |

### Key Tuning Takeaways
1. **`--vram-reserve-mib 48` + auto KV-spill (`8192/16384`) recovers `+101` hot GPU expert slots (`408 → 509`, `+24.8%`)** while still keeping **`180 MiB` free VRAM** at request start on the headless GTX 1050 (Intel iGPU drives the desktop). Disabling auto KV-spill for `--kv-grow` puts all `16,384` KV cells (`0.20 GiB`) in VRAM upfront and actually *loses* `106` slots (`509 → 403`).
2. **Explicit `--pcie-frac 0.62` is the biggest single win (`+16.2%` to `+23.4%` decode, `-15.1%` total wall time, `-3.0 s` faster boot):**
   - Auto-calibration saw `8.1 GB/s` CPU AVX2 vs `13.1 GB/s` PCIe (`ratio 1.62 ≥ 1.50`) and shut off the CPU miss pool (`pcie_frac = 1.00`).
   - Forcing `--pcie-frac 0.62` runs PCIe DMA (`13.1 GB/s`) and the 4-core AVX2 CPU pool (`8.1 GB/s`) **in parallel** (`~21.2 GB/s` combined miss bandwidth), pushing short-code decode to **`23.0 tok/s`**, medium-code review to **`20.0 tok/s`** (`158.2 tok/s` prefill), and sampled `T=0.7` decode from **`12.8 → 15.8 tok/s` (+23.4%)**!
3. **Deployed default (`serve-qwen4.sh`):** Updated to `CUDA_MODULE_LOADING=LAZY` + `VRAM_RESERVE=48`, promoting **`Unsloth Dynamic v3.5 UD-IQ3_S`** (`QUANT=ud-iq3s-v35`, auto `pcie_frac=0.55`) as default for background Hermes agent workloads, with `QUANT=gsq-iq3xxs` (`665` slots, `pcie_frac=0.62`) one env override away.

---

## 4. `CUDA_MODULE_LOADING=LAZY` + `Unsloth Dynamic v3.5 UD-IQ3_S` Head-to-Head (`0.1.99`)

Raw artifacts: `xps15-9560/runs/v0247-v35-lazy/summary.json`. All 3 arms ran with `CUDA_MODULE_LOADING=LAZY`, `--vram-reserve-mib 48`, `16k int8` KV (auto `8,192` resident), DFlash-2 `--spec 6`, `PLE_IO=direct`, exact `17*23 → 391` parity, `0` EC errors:

| Arm (`0.1.99`, `LAZY`, `r=48`) | Slots (Free VRAM) | RAM Free (Arena) | `pcie_frac` (CPU GB/s) | Boot | `p1_short_code` (79→160t) | `p2_med_code` (595→256t) | `p3_sampled` (101→256t, `T=0.7`) | Total Wall (`p1+p2+p3`) | Peak GPU / CPU / `SEN2` |
|---|---|---|---:|---:|---|---|---|---:|---|
| *Ref: `GSQ-IQ3_XXS` `EAGER r=160` (stock)* | *`408` (`292 MiB`)* | *`14.7 GiB` (`11.3`)* | *`1.00` (`8.1`)* | *`13.0 s`* | *`73.2` PP · `19.8` TG (`9.18 s`)* | *`156.6` PP · `16.9` TG (`18.97 s`)* | *`93.0` PP · `12.8` TG (`21.13 s`)* | *`49.28 s`* | *`78 / 99 / 69 °C`* |
| **`iq3xxs-lazy-r48-pf62`** | **`665` (+257)** (`176 MiB`) | `15.5 GiB` (`11.28`) | `0.62` (forced) | `13.0 s` | `72.8` PP · `23.4` TG (`7.92 s`) | `151.8` PP · **`21.0` TG (`16.11 s`)** | `96.0` PP · **`17.2` TG (`15.98 s`)** | **`40.02 s` (-18.8%)** | `79 / 99 / 66 °C` |
| **`v35-iq3s-lazy-r48-auto` (Hermes default)** | **`473`** (`174 MiB`) | **`13.0 GiB`** (`14.45`) | **`0.55` (auto, `12.0 GB/s`!)** | **`12.0 s`** | **`78.7` PP · `23.9` TG (`7.72 s`)** | **`159.1` PP** · `19.5` TG (`16.87 s`) | **`95.5` PP · `16.1` TG (`16.95 s`)** | **`41.53 s` (-15.7%)** | `80 / 99 / 70 °C` |
| `v35-iq3s-lazy-r48-pf62` | `473` (`174 MiB`) | `12.9 GiB` (`14.45`) | `0.62` (forced) | `12.0 s` | `78.4` PP · `23.0` TG (`7.99 s`) | `159.4` PP · `19.8` TG (`16.71 s`) | `94.9` PP · `15.0` TG (`18.12 s`) | `42.81 s` (`-13.1%`) | `81 / 99 / 71 °C` |

### Key Findings
1. **`CUDA_MODULE_LOADING=LAZY` is a huge free win on 4 GB Pascal:** Reclaimed **`~174 MiB` VRAM** from the 1.5 GB multi-arch CUDA binary — pushing `GSQ-RCO IQ3_XXS` from **`509 → 665` hot slots (`+156` more slots, `+63%` over stock `408`)** and cutting total wall time to **`40.02 s` (`-18.8%` / `+23.1%` throughput vs stock `0.1.99`, `p3` `+34.4%`: `12.8 → 17.2 tok/s`)**.
2. **`Unsloth Dynamic v3.5 UD-IQ3_S` (`auto`) is the ideal Hermes background-agent default on `xps15-9560`:**
   - **Faster CPU AVX2 dequant (`12.0 GB/s` vs `8.1 GB/s` on `IQ3_XXS`):** Because `12.0 GB/s` CPU matches the `13.1 GB/s` PCIe bus almost 1:1, Strata's auto-calibration **automatically selects hybrid `pcie_frac = 0.55`** (`~25.1 GB/s` combined miss bandwidth!) and beats forced `0.62` (`41.53 s` vs `42.81 s`).
   - **Matches tuned `IQ3_XXS` speed (`41.53 s` vs `40.02 s`, within `3.8%` — and actually beats it on `p1_short_code` `23.9` vs `23.4 t/s` and `p2` prefill `159.1 t/s`!)** while jumping **`+2.9 pp` in Unsloth 5-bench recovery (`96.1%` vs `93.2%`, `2×` lower KLD)** and keeping **`13.0 GiB` RAM free** + **`174 MiB` VRAM free** with DFlash-2 active.
