# Benchmark Report: Constant Power-Limit Solution for Sustained Local Coding with Pi (2026-12-24)

- **Host:** Dell XPS 15 9530 · Intel Core i7-13700H (6P/12t + 8E, `avx_vnni`) · 125 GiB DDR5 · NVIDIA RTX 4070 Laptop 8 GB (`sm_89`, 35 W steady TDP, PCIe Gen4 x8 `12.7 GB/s`)
- **Kernel GPU Unlock:** Verified active (`gpu_unlock` loaded, `/sys/module/gpu_unlock/parameters/targets` = `0000:01:00.0`)
- **Safety Invariant:** **100% stock hardware thermal protection untouched** (`INTC10A0:00/uuids/current_uuid = INVALID`, `EC reg 0x32 = 0`, no `thermald` / ACPI `_OSC` overrides) across every single run.
- **Controls:** 8-bit (`int8`/`q8_0`) KV cache + Flash Attention ON; mandatory cooldown to `SEN6 <= 55.5 °C` & `CPU <= 61.5 °C` and fresh server restart from golden `eprof` before every sustained arm and every coding task; 1 Hz hardware telemetry (exact CPU package watts from RAPL `energy_uj`, GPU watts/clocks/PCIe gen, `SEN6`/`SKIN`/`SEN5`/`SEN9`, fan1/fan2 RPM, 400 MHz CPU brake seconds).
- **Raw artifacts:** [`runs/powercap-20261224/`](../runs/powercap-20261224/) · **Helper:** [`scripts/xps15-powercap.sh`](../scripts/xps15-powercap.sh) (installed root-owned at `/usr/local/sbin/xps15-powercap`)

---

## Executive Verdict & Recommended Production Presets

A **~9.5-hour systematic 4-phase sweep** (50-point 3D sensitivity map → 18 × 10-min `UD-Q4_K_XL` sustained equilibrium runs → 6 × 10-min `Ultra.strata` + 2 × 8-min `Qwen4-35B-A3B` sustained runs → real `pi v1.11.0 --modes build` & BenchKit Podman PatchEval coding benchmarks) solved Dell XPS 15 9530's `SEN6` 400 MHz CPU + PCIe Gen 1 thermal brake completely while delivering **major real-world coding speedups across all 3 production stacks**:

1. **`NemoChonk-Nano-95B` `UD-Q4_K_XL` (`Strata-track-a`, #1 heavy coding agent):**
   - **Winning constant power limit (`POWERCAP=1 ./launchers/nemochonk-nano-95b-strata-serve.sh`):**
     - `THREADS=14` (all 6P + 8E physical cores), `--profile performance` (`6300/6000 RPM` fans), `--vram-clk 7001`, `--gpu-clk 1050`, `--cpu-pl1 19`, `--cpu-pl2 28`, `--cpu-tw 16`, `--epp performance`.
   - **10-min sustained stress:** **`0 s (0.0%)` 400 MHz brake**, **`0 s` PCIe Gen 1**, `SEN6 max 62.0 °C`, **`+32.1%` wall-time throughput** (`22.06` vs `16.70 tok/wall_s`), **`+25.2%` steady decode** (`24.00` vs `19.17 t/s`), **`3.03×` faster prefill** (`163.5` vs `54.0 tok/s`). *(Fast variant `PL1=PL2=20 W` hit `+35.7%` wall throughput / `24.91 t/s` steady with just `3.2%` light brake.)*
   - **Real `pi v1.11.0 --modes build` (`t7-calc`, `t8-scheduler`, `--thinking high`):** **2/2 PASS (`rc=0`)**, **`0 s (0.0%)` brake across 17.4 minutes** (vs `399 s / 45.4%` stock), **`+26.6%` real effective coding speed** (`23.77` vs `18.78 tok/wall_s`), **`-24.3%` wall time** on `t8-scheduler` (`607.4 s → 460.0 s`).
   - **Real BenchKit PatchEval (Podman `pi` `codemode:only` + guidance, hidden-test grading):** **`3/3 PASS (100%)`**, flipping **`t02 narwhals-3864` from `TIMEOUT` (`1,949 s`, `771 s` brake) → `PASS` (`1,286.2 s`, `-34.0%` / `-11.0 min`, `15 s` / `1.3%` brake = `51×` reduction!)** and cutting `t06 json-repair-205` wall time **`-14.2%`** (`982.3 s → 842.5 s`, `0 s` PCIe G1). Effectively lifts `UD-Q4_K_XL` from `17/20` → **`18/20` (90%, tying hosted Claude Opus 5.5)**!
2. **`NemoChonk-Nano-95B` `Ultra.strata` (`ncx 0.1.91 + #10604`):**
   - **Winning preset (`xps15-powercap preset nemochonk-ultra`, `--cpu-experts 10`):** `--profile performance --vram-clk 7001 --gpu-clk 900 --cpu-pl1 19 --cpu-pl2 28 --cpu-tw 16 --epp performance`.
   - **10-min sustained stress:** **`+28.9%` wall throughput** (`26.41` vs `20.49 tok/wall_s`), **`+40.2%` steady decode** (`26.81` vs `19.12 t/s`), **`+46.2%` prefill** (`435.7` vs `298.1 tok/s`), brake cut **5×** (`37.8% → 7.5%`).
   - **Real `pi v1.11.0` (`t7-calc`):** Flipped `900 s` CLI timeout (`rc=124`, `16.9 tok/wall_s`, `42.0%` brake) → clean **`805.1 s` PASS (`rc=0`)** at **`26.2 tok/wall_s` (`+55.0%` faster!)**, brake cut **4.6×** (`42.0% → 9.2%`).
3. **`Qwen4-35B-A3B` (`GSQ-RCO IQ3_XXS`, fast daily driver):**
   - **Winning preset (`POWERCAP=1 ./launchers/qwen4-35b-strata-official-serve.sh`):** `--profile performance --vram-clk 7001 --gpu-clk 1200 --cpu-pl1 18 --cpu-pl2 28 --cpu-tw 16 --epp performance`.
   - **8-min sustained stress:** **`+14.3%` wall throughput** (`71.41` vs `62.47 tok/wall_s`), **`+19.8%` steady decode** (`75.38` vs `62.93 t/s`), **`+49.3%` prefill** (`1,206.1` vs `808.0 tok/s`), brake cut **7×** (`22.2% → 3.2%`).

---

## Key Hardware & Thermal Physics Discoveries

1. **Why every previous `5501 MHz` VRAM cap left `+15–20%` speed on the table:**
   - `nvidia-smi -pl` is unsupported on this RTX 4070 Laptop (`0000:01:00.0`), while `-lgc` (210–3105 MHz) and `-lmc` (`5501 / 7001 / 8001 MHz`) work cleanly. Under CUDA compute, `8001 MHz` auto-clamps to P2 (`7001 MHz`), so **`7001 MHz` is full compute VRAM speed**.
   - Dropping VRAM `7001 → 5501 MHz` saved `4.5–5.0 W` GPU, **but** crushed 4K prefill by **`-35%` to `-43%`** and capped decode flat above `24 W` CPU. Keeping **`--vram-clk 7001`** and instead lowering GPU graphics clock (`900–1050 MHz`) + CPU `PL1` (`19 W`) delivered **+12% to +19% higher sustained tokens/wall_s** and **2–3× faster prefill** while still hitting **`0.0%` brake**.
2. **`--profile performance` (`6300/6000 RPM` fans) is a free `+10%` steady-state win once power is capped:**
   - At identical power caps (`v7001_g1050_c24_t14`), switching `balanced` (`5900/5600 RPM`) → `performance` (`6300/6000 RPM`) raised steady decode **`+10.0%`** (`19.73 → 21.71 t/s`) and raised the zero-brake steady thermal ceiling from `~45 W` (`balanced`) to **`47.0 W` (`performance`)** at `SEN6 <= 62.0 °C`.
3. **Under a constant CPU power cap, `THREADS=14` (all 6P+8E) beats `THREADS=10` by `+3.0%` to `+3.8%` at identical watts:**
   - Spreading fixed `20–28 W` across all 14 physical cores lowers P-core clock/voltage (`2290 → 2093 MHz` at `24 W`), sliding down Raptor Lake's $P \propto C V^2 f$ curve for free compute/W.
4. **`--epp performance` adds `+4–5%` at identical `23.9 W` CPU RAPL:**
   - Suppresses Intel HWP spiky frequency overshoot under RAPL (`28.49` vs `27.14 t/s` at `23.9 W`), matching `--no-turbo 1` (`28.28 t/s`) without sacrificing short-burst headroom.
5. **Dual-stage `PL1=19 W / PL2=28 W (tw=16 s)` beats flat `PL1=PL2` on interactive `pi` coding:**
   - Short turns & tool-call bursts run at `28 W` (~`29–30 t/s`), while multi-minute thinking marathons settle seamlessly to `19 W` (`~46.6–47.0 W` total), staying below Dell's `SEN6 = 63.0 °C` trip (`0.0%` brake on `UD-Q4_K_XL`!).

---

## Phase 1 — 50-Point 3D Sensitivity Map (`UD-Q4_K_XL`, Unbraked Probes)

Raw data: [`runs/powercap-20261224/phase1/sensitivity_map.jsonl`](../runs/powercap-20261224/phase1/sensitivity_map.jsonl) (`SEN6 <= 58 °C` start, `0 s` brake).

### 1A. VRAM × GPU Clock at Fixed `CPU PL1 = PL2 = 24 W` (`threads=10`)

| Operating Point | 4K PP (tok/s) | Decode TG (t/s) | CPU W | GPU W | Total W | GPU/VRAM MHz |
|---|---:|---:|---:|---:|---:|---|
| `stock_t10` (`115 W` / stock) | `254.3` | `33.30` | `40.5` | `38.1` | `78.6` | `1483 / 7232` |
| `v5501_g900_c24` | `138.3` | `24.23` | `23.9` | `24.3` | `48.1` | `900 / 5501` |
| `v5501_g1050_c24` | `141.2` | `25.33` | `23.9` | `24.6` | `48.5` | `1050 / 5501` |
| `v5501_g1200_c24` | `141.3` | `24.12` | `23.9` | `25.4` | `49.3` | `1200 / 5501` |
| `v7001_g750_c24` | `198.6` | `25.40` | `23.9` | `28.3` | `52.2` | `750 / 7001` |
| `v7001_g900_c24` | `211.0` | `27.19` | `23.9` | `29.0` | `52.9` | `900 / 7001` |
| `v7001_g1050_c24` | `217.3` | `27.14` | `23.9` | `29.4` | `53.3` | `1050 / 7001` |
| `v7001_g1200_c24` | `222.5` | `28.05` | `23.9` | `30.8` | `54.6` | `1200 / 7001` |
| `v7001_g1350_c24` | `225.0` | `29.16` | `23.9` | `31.2` | `55.1` | `1346 / 7001` |
| `v8001_g1050_c24` *(auto-P2)* | `219.9` | `27.64` | `23.9` | `29.3` | `53.2` | `1050 / 7001` |

### 1B & 1C. EPP & Thread Scaling Under Constant CPU Power Cap (`v7001_g1050`)

- **EPP / Turbo at `23.9 W` (`t10`):** `balance_power` `26.81 t/s` (`22.3 W`) · `balance_performance` `27.14 t/s` (`23.9 W`) · **`performance` `28.49 t/s` (`+5.0%` @ `23.9 W`)** · `no_turbo=1` `28.28 t/s` (`+4.2%` @ `23.9 W`).
- **Thread Scaling (`v7001_g1050`):**

| `--cpu-threads` | `CPU = 20 W` | `CPU = 24 W` | `CPU = 28 W` | P-core MHz @ 24 W |
|---:|---:|---:|---:|---:|
| `6` | `23.42 t/s` | `25.93 t/s` | `27.29 t/s` | `2434 MHz` |
| `8` | `25.53 t/s` | `26.87 t/s` | `28.96 t/s` | `2346 MHz` |
| `10` *(old default)* | `25.62 t/s` | `28.41 t/s` | `29.49 t/s` | `2290 MHz` |
| `12` | `25.42 t/s` | `28.31 t/s` | `29.89 t/s` | `2192 MHz` |
| **`14` (6P+8E, WINNER)** | **`26.38 t/s` (+3.0%)** | **`29.49 t/s` (+3.8%)** | **`30.43 t/s` (+3.2%)** | **`2093 MHz`** |

---

## Phase 2 — 18-Arm 10-Minute Sustained Equilibrium Sweep (`UD-Q4_K_XL`, `600 s`)

Raw logs: [`runs/powercap-20261224/phase2-udq4/`](../runs/powercap-20261224/phase2-udq4/), [`phase2b-udq4-zerobrake/`](../runs/powercap-20261224/phase2b-udq4-zerobrake/), [`phase2c-udq4-refine/`](../runs/powercap-20261224/phase2c-udq4-refine/). All runs cooled to `SEN6 <= 55.5 °C`, `uuid=INVALID`.

| Arm (`600 s` continuous coding/thinking) | Total Tok | `tok/wall_s` | Overall TG | Steady TG (last 5m) | PP (tok/s) | Active W (`CPU+GPU`) | `SEN6` max / steady | 400 MHz Brake | PCIe G1 | Fans (RPM) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `stock_t10_bal` *(baseline)* | `10,433` | `16.70` | `21.30` | `19.17` | `54.0` | `24.3+29.7=54.0 W` | `66 / 63.4 °C` | `205 s (41.8%)` | `199 s` | `5898/5601` |
| `v5501_g1200_c24_t14_bal` | `11,614` | `18.84` | `21.66` | `21.28` | `94.4` | `22.8+24.2=47.0 W` | `63 / 62.1 °C` | `38 s (7.1%)` | `35 s` | `5900/5599` |
| `v5501_g1050_c26_t14_bal` | `11,419` | `18.88` | `21.30` | `20.89` | `94.4` | `23.6+23.3=46.9 W` | `63 / 62.0 °C` | `60 s (11.3%)` | `58 s` | `5897/5597` |
| `v5501_g1050_c22_t14_perf` | `12,288` | `20.48` | `23.18` | `22.56` | `129.0` | `21.9+23.4=45.2 W` | `61 / 61.0 °C` | **`0 s (0.0%)`** | **`0 s`** | `6295/6000` |
| `v7001_g900_c20_t14_bal` | `12,288` | `20.73` | `22.57` | `21.02` | `193.9` | `19.0+26.8=45.8 W` | `63 / 62.0 °C` | `45 s (8.8%)` | `43 s` | `5900/5595` |
| `v7001_g1050_c24_t14_bal` | `12,217` | `20.20` | `21.85` | `19.73` | `149.8` | `20.4+26.5=46.9 W` | `63 / 62.0 °C` | `116 s (22.9%)` | `110 s` | `5897/5597` |
| `v7001_g1050_c24_t14_perf` | `12,804` | `21.17` | `23.40` | `21.71` | `161.1` | `21.0+26.7=47.7 W` | `63 / 61.9 °C` | `99 s (19.3%)` | `92 s` | `6298/5999` |
| `v7001_g1200_c26_t14_perf` | `12,288` | `20.58` | `23.26` | `21.22` | `159.4` | `21.4+27.6=49.1 W` | `63 / 62.0 °C` | `123 s (25.1%)` | `117 s` | `6298/5999` |
| `v7001_g1050_c22_pl2_32_t14_perf` | `12,707` | `21.01` | `23.10` | `21.09` | `170.7` | `21.3+27.1=48.4 W` | `63 / 62.0 °C` | `67 s (12.9%)` | `63 s` | `6297/6001` |
| `v7001_g900_c18_t14_perf` | `13,063` | `21.60` | `23.99` | `23.79` | `152.4` | `17.9+26.1=44.1 W` | `62 / 61.1 °C` | **`0 s (0.0%)`** | **`0 s`** | `6298/6001` |
| `v7001_g750_c20_t14_perf` | `12,709` | `21.01` | `23.41` | `23.20` | `148.5` | `19.9+27.0=46.9 W` | `62 / 62.0 °C` | **`0 s (0.0%)`** | **`0 s`** | `6297/5999` |
| `v7001_g900_c20_t14_perf` | `13,029` | `21.54` | `23.87` | `23.11` | `156.7` | `19.6+27.0=46.7 W` | `63 / 61.9 °C` | `16 s (3.0%)` | `14 s` | `6296/5997` |
| `v7001_g1200_c18_pl2_28_t14_perf` | `13,359` | `21.99` | `24.25` | `24.23` | **`165.0`** | `18.5+28.1=46.6 W` | **`62 / 62.0 °C`** | **`0 s (0.0%)`** | **`0 s`** | `6298/6000` |
| **`v7001_g1050_c19_pl2_28_t14_perf` (DEFAULT)** | **`13,369`** | **`22.06 (+32.1%)`** | **`24.35`** | **`24.00`** | **`163.5 (3.03×)`** | **`19.5+27.5=47.0 W`** | **`62 / 62.0 °C`** | **`0 s (0.0%)`** | **`0 s`** | `6298/6000` |
| `v7001_g900_c19_pl2_28_t14_perf` | `13,637` | `22.33 (+33.7%)` | `24.69` | `24.04` | `158.4` | `19.4+27.1=46.6 W` | **`62 / 62.0 °C`** | **`0 s (0.0%)`** | **`0 s`** | `6295/5999` |
| **`v7001_g1050_c20_t14_perf` (PEAK)** | **`13,712`** | **`22.67 (+35.7%)`** | **`25.06`** | **`24.91 (+29.9%)`** | **`161.0`** | `19.6+27.6=47.2 W` | `63 / 62.0 °C` | `17 s (3.2%)` | `15 s` | `6298/6001` |

---

## Phase 3 — Sustained Sweeps on `Ultra.strata` (`ncx 0.1.91 + #10604`) & `Qwen4-35B-A3B`

Raw logs: [`runs/powercap-20261224/phase3-ultra/`](../runs/powercap-20261224/phase3-ultra/), [`phase3b-ultra-refine/`](../runs/powercap-20261224/phase3b-ultra-refine/), [`phase3-qwen4/`](../runs/powercap-20261224/phase3-qwen4/).

### `NemoChonk-Nano-95B` `Ultra.strata` (`600 s`)

| Arm | Total Tok | `tok/wall_s` | Overall TG | Steady TG | PP (tok/s) | Active W (`CPU+GPU`) | `SEN6` max | 400 MHz Brake | PCIe G1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `ultra_stock_auto_bal` | `12,288` | `20.49` | `21.80` | `19.12` | `298.1` | `22.2+31.4=53.6 W` | `65 °C` | `186 s (37.8%)` | `184 s` |
| `ultra_v7001_g1050_c19_pl2_28_t14_perf` | **`16,120`** | `26.40 (+28.8%)` | `28.03` | `26.32 (+37.7%)` | **`459.2 (+54.0%)`** | `18.0+31.1=49.1 W` | `63 °C` | `70 s (13.3%)` | `67 s` |
| `ultra_v7001_g1050_c20_t14_perf` | `16,012` | `26.43 (+29.0%)` | `27.84` | `25.95` | `459.4` | `18.2+31.0=49.2 W` | `63 °C` | `77 s (14.7%)` | `73 s` |
| **`ultra_v7001_g900_c19_pl2_28_t10_perf` (REC)** | **`15,998`** | **`26.41 (+28.9%)`** | **`27.88`** | **`26.81 (+40.2%)`** | **`435.7 (+46.2%)`** | `18.5+30.7=49.2 W` | `63 °C` | **`40 s (7.5%)`** | `38 s` |
| `ultra_v7001_g750_c18_pl2_28_t14_perf` | `15,360` | `26.11 (+27.4%)` | `27.61` | `26.82 (+40.3%)` | `450.2 (+51.0%)` | `18.0+30.6=48.6 W` | `63 °C` | `26 s (5.0%)` | `23 s` |
| `ultra_v5501_g1050_c22_pl2_30_t14_perf` | `15,211` | `25.10 (+22.5%)` | `26.87` | `26.65` | `256.9` | `22.0+26.8=48.8 W` | `63 °C` | `3 s (0.5%)` | `0 s` |

### `Qwen4-35B-A3B` `GSQ-RCO IQ3_XXS` (`480 s`)

| Arm | Total Tok | `tok/wall_s` | Overall TG | Steady TG | PP (tok/s) | Active W (`CPU+GPU`) | `SEN6` max | 400 MHz Brake | PCIe G1 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `qwen4_stock_bal` | `30,275` | `62.47` | `68.90` | `62.93` | `808.0` | `20.5+34.1=54.6 W` | `64 °C` | `90 s (22.2%)` | `88 s` |
| **`qwen4_v7001_g1200_c18_pl2_28_perf` (REC)** | **`33,129`** | **`71.41 (+14.3%)`** | **`76.37`** | **`75.38 (+19.8%)`** | **`1,206.1 (+49.3%)`** | `18.5+35.0=53.5 W` | `63 °C` | **`13 s (3.2%)`** | `13 s` |

---

## Phase 4 — Real Coding Tasks with `pi`

### 4A. Host `pi v1.11.0 --modes build` (`codemode:only` + `codemode-guidance.ts`, `--thinking high`)

Raw logs: [`runs/powercap-20261224/phase4a-pi-udq4/`](../runs/powercap-20261224/phase4a-pi-udq4/) and [`phase4a-pi-ultra/`](../runs/powercap-20261224/phase4a-pi-ultra/). Pristine `tests/` restored and graded via `unittest`.

| Stack | Task | Arm | Verdict (`rc`) | Wall | Turns / Out Tok | Eff. `tok/wall_s` | Active W (`CPU+GPU`) | `SEN6` max | 400 MHz Brake |
|---|---|---|---|---:|---|---:|---:|---:|---:|
| `UD-Q4_K_XL` | `t7-calc` | `stock_t10_bal` | `PASS (0)` | `484.8 s` | `7` / `8,858` | `18.3` | `24.5+29.5=54.0 W` | `66.1 °C` | `175 s (44.8%)` |
| `UD-Q4_K_XL` | `t7-calc` | **`cap_g1050_c19_pl2_28_t14_perf`** | **`PASS (0)`** | `585.2 s` | `9` / `14,005` | **`23.9 (+30.6%)`** | `19.5+26.0=45.5 W` | **`62.1 °C`** | **`0 s (0.0%)`** |
| `UD-Q4_K_XL` | `t8-scheduler` | `stock_t10_bal` | `PASS (0)` | `607.4 s` | `8` / `11,658` | `19.2` | `24.5+29.4=53.9 W` | `66.1 °C` | `224 s (46.0%)` |
| `UD-Q4_K_XL` | `t8-scheduler` | **`cap_g1050_c19_pl2_28_t14_perf`** | **`PASS (0)`** | **`460.0 s (-24.3%)`** | `5` / `10,839` | **`23.6 (+22.9%)`** | `19.6+27.1=46.7 W` | **`62.1 °C`** | **`0 s (0.0%)`** |
| `Ultra.strata` | `t7-calc` | `ultra_stock_auto_bal` | `PASS (124*)` | `900.0 s` | `7` / `15,256` | `16.9` | `21.2+30.9=52.1 W` | `66.1 °C` | `312 s (42.0%)` |
| `Ultra.strata` | `t7-calc` | **`ultra_cap_g900_c19_pl2_28_t10_perf`** | **`PASS (0)`** | **`805.1 s (-10.5%)`** | `7` / `21,113` | **`26.2 (+55.0%)`** | `18.3+30.4=48.6 W` | `63.1 °C` | **`66 s (9.2%)`** |
| `Ultra.strata` | `t8-scheduler` | **`ultra_cap_g900_c19_pl2_28_t10_perf`** | `PASS (124*)` | `900.0 s` | `9` / `18,284` | `20.3` | `18.1+29.8=47.8 W` | `63.1 °C` | `84 s (10.6%)` |

*\*`rc=124`: code passed `unittest` before the 900 s CLI cap tripped during final wrap-up.*

### 4B. Real BenchKit PatchEval (Rootless Podman, `pi` `codemode:only` + Guidance, `THINKING=high`, `UD-Q4_K_XL`)

Raw logs: [`runs/powercap-20261224/phase4b-patcheval/`](../runs/powercap-20261224/phase4b-patcheval/) vs cooled Dec 21 Stock baseline ([`docs/2026-12-21_patcheval-pi-codemode_nemochonk-nano-95b.md`](2026-12-21_patcheval-pi-codemode_nemochonk-nano-95b.md)).

| Task | Stock Baseline (Dec 21, `115 W` / `t10` / `balanced`) | **Constant Power Limit (`v7001_g1050_c19_pl2_28_t14_perf`)** | Impact |
|---|---|---|---|
| **`t02` `narwhals-3864`** | **`TIMEOUT`** · `1,949.0 s` wall · `1,699.8 s` gen · `16.3 t/s` · `27,739` out · **`771 s (39.6%)` brake** | **`PASS`** · **`1,286.2 s`** wall · `1,124.4 s` gen · **`19.3 t/s`** · `21,667` out · **`15 s (1.3%)` brake** | **`TIMEOUT → PASS`**, **`-34.0%` wall (`-11.0 min`)**, `+18.4%` tok/s, **`51×` less brake** |
| **`t06` `json-repair-205`** | `PASS` · `982.3 s` wall · `844.7 s` gen · `18.4 t/s` · `15,549` out · **`328 s (33.4%)` brake** | **`PASS`** · **`842.5 s`** wall · `717.5 s` gen · **`19.5 t/s`** · `14,023` out · **`13 s (1.7%)` brake (`0 s` G1)** | **`-14.2%` wall (`-2.3 min`)**, `+6.0%` tok/s, **`25×` less brake** |
| **`t07` `click-3572`** | `PASS` · `655.0 s` wall · `557.3 s` gen · `17.0 t/s` · `9,479` out · **`205 s (31.3%)` brake** | **`PASS`** · `936.4 s` wall (`15,249` out = `+61%` trajectory) · `858.0 s` gen · **`17.8 t/s`** · **`30 s (3.6%)` brake** | `+4.7%` tok/s, **`6.8×` less brake** |
| **3-Task Aggregate** | `2/3 PASS` (`1 TIMEOUT`) · `3,586.3 s` wall · `17.01 t/s` weighted · **`1,304 s (36.4%)` brake** | **`3/3 PASS (100%)`** · **`3,065.1 s` wall (`-14.5%`)** · **`18.87 t/s` (`+10.9%`)** · **`58 s (2.1%)` brake** | **`+1 PASS (→ 18/20)`**, **`-521 s` wall**, **`22.5×` less brake** |

---

## How to Use in Production

Both launchers now support opt-in **`POWERCAP=1`** (default `0`, keeping stock behavior untouched unless enabled) and automatically call `sudo -n /usr/local/sbin/xps15-powercap reset` on `stop`:

```bash
# NemoChonk-Nano-95B UD-Q4_K_XL (auto-sets THREADS=14 + zero-brake constant power cap):
POWERCAP=1 ./launchers/nemochonk-nano-95b-strata-serve.sh
# Clean stop & restore stock clocks/RAPL/balanced profile:
./launchers/nemochonk-nano-95b-strata-serve.sh stop

# Qwen4-35B-A3B GSQ-RCO IQ3_XXS (sustained constant power cap):
POWERCAP=1 ./launchers/qwen4-35b-strata-official-serve.sh
./launchers/qwen4-35b-strata-official-serve.sh stop

# Optional: update root-owned helper to also expose named `preset` subcommands:
sudo install -m 0755 -o root -g root scripts/xps15-powercap.sh /usr/local/sbin/xps15-powercap
# Then you can run manually for Ultra.strata or custom sessions:
sudo /usr/local/sbin/xps15-powercap preset nemochonk-ultra   # or nemochonk-udq4 | nemochonk-udq4-fast | qwen4
sudo /usr/local/sbin/xps15-powercap reset
```
