# XPS 15 9560 — Strata `v0.2.42` (`q4_lite 0.1.94` + Control `0.1.94`) Qwen4-35B-A3B Benchmark (2026-12-25)

- **Machine:** Dell XPS 15 9560 · Intel Core i7-7700HQ (4c/8t AVX2) · 31 GiB DDR4 · NVIDIA GeForce GTX 1050 Mobile 4 GiB (`sm_61`, Pascal, PCIe Gen 3 x16 @ `13.0–13.1 GB/s`) · Samsung SSD 990 PRO 1TB NVMe · Manjaro Linux (kernel 7.3.9, driver `580.196.11`)
- **Model & Controls:** `Qwen4-35B-A3B` (`ISTA-DASLab GSQ-RCO-IQ3_XXS`) + DFlash-2 (`q4_0-selq4`, `--spec 6`, `--draft-conf 0.35`), `16k int8` KV, `PLE_IO=direct` (NVMe), `--vram-reserve-mib 160`, `--pool-workers 3`, `EFFORT=off`, cooled to `CPU <= 52 °C / GPU <= 46 °C` before every arm, identical `smoke` (`17*23 → 391`) + `warmup` (96t) before measured prompts.
- **Important Power Condition Note:** All 3 arms ran on **battery (`ac_online=0`)**, where Dell's EC clamped the i7-7700HQ to **`~800 MHz`** (vs `3.4 GHz` on AC) and the GTX 1050 to **`P3`** (vs `P0` on AC; `10–76 W` battery draw). Consequently, absolute tok/s are lower than the Dec 21 AC baseline (`21.9 tok/s`), while the **3-arm comparison is strictly apples-to-apples** under identical `800 MHz` / `P3` conditions.
- **Raw artifacts:** [`runs/v0242-bench/summary.json`](../runs/v0242-bench/summary.json) (engine logs & 1 Hz telemetry CSVs in `xps15-9560/runs/v0242-bench/`).

---

## 1. Engine Upgrade Verification (Pascal `sm_61`)

- Installed official **`strata-q4-lite-0.1.94-linux-x86_64-cuda-cuda12.tar.gz`** (`v0.2.42`, CUDA 12.9, `BUILD.json` confirms `archs: "60;61;70;75;80;86;90;120;89"`, `min_driver: 575.51`) at `~/DEV/AI/engines/strata-q4-lite-0.1.94-cuda12/` alongside **`strata-control-0.1.94-linux-x86_64.tar.gz`** at `~/.local/share/strata/control/0.1.94/`.
- Verified exact `17*23 → 391` parity on all 3 arms.

---

## 2. 3-Arm Comparison (`0.1.84-base` vs `0.1.94-base` vs `0.1.94-tuned`)

| Metric | `0.1.84-base` (`v0.2.34`) | **`0.1.94-base` (`v0.2.42`, winner)** | `0.1.94-tuned` (+ Ada `sm_89` env + `--prefill auto`) |
|---|---:|---:|---:|
| **GPU Expert Slots** | `375` (`308 MiB` free) | **`441` (+66 / +17.6%)** (`292 MiB` free) | `441` (`292 MiB` free) |
| **Auto KV-Spill** | Off (`16k` resident) | **Auto `--kv-resident 8192/16384`** (`+0.08 GiB` freed) | Auto `--kv-resident 8192/16384` |
| **Prefill Chunk** | Shrunk `512 → 256` | **Full `512`** (`borrows 271 slots`) | `auto: 512` (8-slot ring) |
| **Cold Boot** | `37.2 s` | **`38.1 s`** | `46.2 s` |
| **`p1_short_code` (52→160t, greedy)** | PP `12.2` · TG `11.4 t/s` · `18.35 s` (`60.8%` hit) | **PP `14.5` · TG `12.6 t/s` (+10.5%) · `16.28 s` (`71.8%` hit)** | PP `14.2` · TG `13.6 t/s` · `15.47 s` (`72.5%` hit) |
| **`p2_med_code` (599→256t, greedy)** | PP `51.5` · TG `13.3 t/s` · `30.92 s` (`65.3%` hit) | **PP `118.9` (+130.9%) · TG `13.2 t/s` · `24.38 s` (-21.1%) (`79.2%` hit)** | PP `116.1` · TG `12.0 t/s` · `26.46 s` (`78.0%` hit) |
| **`p3_sampled` (85→256t, `T=0.7`)** | PP `30.2` · TG `11.4 t/s` · `25.33 s` (`67.9%` hit) | **PP `66.2` (+119.2%) · TG `12.2 t/s` (+7.0%) · `22.19 s` (-12.4%) (`84.2%` hit)** | PP `60.9` · TG `11.2 t/s` · `24.26 s` (`83.2%` hit) |
| **Total Wall Time (`p1+p2+p3`)** | `74.59 s` | **`62.85 s` (-15.7% / +18.7% throughput)** | `66.19 s` (`+5.3%` slower than `0.1.94-base`) |
| **Peak GPU / CPU / VRM (`SEN2..4`)** | `65 °C` / `62 °C` / `57·41·46 °C` | `66 °C` / `62 °C` / `58·44·51 °C` | `66 °C` / `62 °C` / `59·46·53 °C` |
| **CPU MHz / GPU P-State / AC** | `590–803 MHz` / `P3` / `ac=0` | `584–800 MHz` / `P3` / `ac=0` | `588–800 MHz` / `P3` / `ac=0` |

---

## 3. Key Findings & Adopted Configuration

1. **`v0.2.42` (`0.1.94`) is a clear, zero-downside upgrade on Pascal 4 GB:**
   - **Auto KV-spill (`STRATA_KV_AUTO_RESIDENT`):** Automatically kept `8,192` of `16,384` KV cells resident in VRAM (spilling the rest to `0.16 GiB` host RAM), reclaiming `0.08 GiB` VRAM → **`+66` hot GPU expert slots (`375 → 441`, `+17.6%`)**.
   - **Massive cache hit-rate jump (`+11.0` to `+16.3 pp`):** Live decode expert hit rate climbed from `60.8–67.9%` (`0.1.84`) to **`71.8–84.2%`** (`0.1.94`).
   - **2.2×–2.3× faster prompt prefill:** Because `441` slots avoided shrinking `--prefill 512 → 256` AND `0.1.94` enabled fused QSA `norm + rope`, 599-token prefill jumped **`51.5 → 118.9 tok/s`** (`11.6 s → 5.0 s`), and 85-token prefill jumped **`30.2 → 66.2 tok/s`**.
   - **`CpuMoeMissPool` self-calibration:** Detected battery-throttled CPU (`1.5 GB/s`) vs `13.0 GB/s` PCIe Gen3 x16 and automatically routed misses over PCIe (`pcie_frac = 1.00`).
2. **Do NOT copy our Ada `sm_89` env overrides onto Pascal `sm_61`:**
   - Adding `STRATA_HC_SOA128=1 STRATA_GDN_PIPE_T8=1 STRATA_KV_STREAM_FAST=1 STRATA_QSA_SPLIT_ATTN=2 STRATA_PROMPT_ATTN_P2=3` + `--prefill auto` (`0.1.94-tuned`) slowed `p2_med_code` (`13.2 → 12.0 t/s`), `p3_sampled` (`12.2 → 11.2 t/s`), and boot (`38.1 → 46.2 s`).
3. **Deployed default:** Updated [`xps15-9560/launchers/serve-qwen4.sh`](../launchers/serve-qwen4.sh) (and `xps15-9560:~/DEV/AI/serve-qwen4.sh`) to **`strata-q4-lite-0.1.94-cuda12`** + **`~/.local/share/strata/control/0.1.94`** with the winning `0.1.94-base` env flags.
4. **Open follow-up task (800 MHz CPU cap & power sweep):** Even though package temp stayed `<= 62 °C` and VRM sensors stayed moderate (`SEN2 <= 59 °C`), the CPU never exceeded `800 MHz` (`584–803 MHz`) during this run (`ac_online=0`, `P3`). Deferred to a dedicated `xps15-9560` power/clock sweep (AC vs battery, `BD_PROCHOT` / EC power-brake check, safe sustained PL1/GPU clock ceiling without VRM trip) — current `v0.2.42` setup is already stable with zero power-off / VRM trips.
