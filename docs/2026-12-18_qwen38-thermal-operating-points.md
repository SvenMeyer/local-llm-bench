# Qwen3.8-Flash-Next (`v0.2.32`) Sustained Thermal Operating Points & PatchEval Validation (`2026-12-18`)

**System & Safety Invariant:** Dell XPS 15 9530 (i7-13700H 6P+8E, RTX 4070 Laptop 8 GB, 125 GB RAM, BIOS `1.34.0`, kernel `6.18.63-3-MANJARO`, NVIDIA `620.70.06`), **100% stock hardware thermal protection untouched** (`INTC10A0:00/uuids/current_uuid = INVALID`, `EC reg 0x32 = 0`, no `thermald` / `DPST(1)`).  
**Model & Baseline Config:** `Qwen3.8-Flash-Next-GSQ-RCO-IQ3_XXS` on native Strata `v0.2.32` (`build-fn-native/strata`), `256k` `int8` KV, `--kv-resident 16384`, **`--vram-reserve-mib 224`** (`972` resident slots, `438 MiB` post-load / `338–340 MiB` post-graph min free VRAM — eliminates `r208`'s occasional `288 < 290 MiB` `layer-major` VRAM dip with `0` `lm_off_vram` across all 13 traces + 5 PatchEval tasks!), DFlash2 (`--spec 6 --draft-conf 0.5`), learned snapshot profile (`expert-profile-learned-snap.bin`).

---

## 1. Executive Summary

1. **Overall Best Preset (Safe On-Demand Power Cap, `EC reg 0x32 = 0` untouched):**
   - `sudo ./scripts/sen6-test-gpu-cpu-cap.sh 1200 24 0 5501` (`GPU <= 1200 MHz`, `VRAM <= 5501 MHz`, `CPU PL1 = 24 W` → `~50.7 W` total [`23.3 W` CPU + `27.4 W` GPU], `-17.5 W` cooler than stock `~68 W`) paired with **`WORKERS=5`, auto `pcie_frac`, `balanced`, `r224` (`cap24-w5`)**.
   - **7-round sustained trace:** Steady decode (R4–R7) jumped **`20.46 → 27.41 t/s` (`+34.0%` vs evening stock; `+20.6%` vs cooler overnight stock `22.73 t/s`)**, cutting 400 MHz braking **4×** (`37.2% → 9.4%`) and PCIe Gen 1 **5.3×** (`206 s → 39 s`), with `SEN6` max `63.1 °C` (vs `65.1 °C`).
   - **PatchEval validation on the 2 previously timed-out tasks (`THINKING=high`, cooled `SEN6 <= 56 °C / CPU <= 62 °C`):**
     - **`json-repair-207` (`patcheval:4-5`):** **`TIMEOUT → PASS`!** Engine decode **`20.92 → 25.34 t/s` (`+21.1%`)**, stream **`19.0 → 23.0 t/s`**, `39,999` tokens across `29` turns (vs `33,982` / `19` turns), braking slashed **2.3×** (`51.2% → 22.3%`).
     - **`narwhals-3864` (`patcheval:2-3`):** Still **`TIMEOUT`** @ `1822.4 s`, but engine decode surged **`21.92 → 28.03 t/s` (`+27.9%`)**, stream **`19.8 → 25.2 t/s` (`+27.3%`)**, generating `42,831` tokens (vs `35,072`, `+22.1%`), braking slashed **2.6×** (`45.8% → 17.8%`).
   - **Bonus Track 0 tasks (`patcheval:7-8`, `8-9`, `9-10`) under `cap24-w5`:** **3/3 clean `PASS`es** (`click-3572` in `8m 47s` @ `29.30 t/s` eng / `11.0%` brake; `click-3360` in `6m 43s` @ `32.21 t/s` eng / `3.4%` brake; `click-2790` in `8m 35s` @ `31.40 t/s` eng / `7.3%` brake) — lifting the **10-task Track 0 checkpoint to 8/10 PASS (80%)**, with `0` KV overflows and `0` `lm_off_vram`!
2. **Best Zero-Sudo Lever (`100%` stock power, no `sudo`):**
   - **`--pool-workers 3` (`w3-bal`)** with auto `pcie_frac` (automatically shifts to `0.50` over PCIe Gen 4 `12.7 GB/s`, lifting expert hit rate `79.3% → 85.1%` while burning `1.9` fewer CPU cores!).
   - Same overnight ambient, warm `56.1 °C` start (`w3-bal-warm` vs `base-w5-bal-am`): **`24.51` vs `22.73 t/s` steady (`+7.8%`)**, braking cut **31%** (`19.2%` vs `27.7%`, `98 s` vs `150 s` PCIe Gen 1). From a cold `50.1 °C` start (`w3-bal`), it reached **`27.90 t/s` steady / `30.30 t/s` overall / `7.3%` brake** (first brake delayed to `+414 s`!).
3. **Why `cap24-w5` still saw `9–22%` light braking on `v0.2.32` (and next refinement):**
   - `v0.2.32` utilizes the RTX 4070 Laptop harder than Nov 24's `v0.2.20` (`27.4 W` vs `24.4 W` at `1200/5501 MHz`), pushing `cap24-w5` to `50.7 W` total (`23.3 W CPU + 27.4 W GPU`) — right on the `~48–50 W` `SKIN 59.1 °C / SEN6 63.1 °C` threshold. Trimming CPU PL1 by 2–3 W (`sudo ./scripts/sen6-test-gpu-cpu-cap.sh 1200 21 0 5501` or `1200 22 0 5501`, `~47–48 W` total) is the cleanest next step to push braking all the way to **`0.0%`**.

---

## 2. Complete 13-Arm Sustained Thermal Sweep (`strata-throttle-trace.py`, `7` Rounds / 21 Reqs, `r224`)

Raw log: [`runs/thermal-sweep-20261217-summary.jsonl`](../runs/thermal-sweep-20261217-summary.jsonl). All arms cooled to `SEN6 <= 56.05 °C` & `CPU <= 62 °C` and cleanly restarted Strata from `expert-profile-learned-snap.bin`.

| # | Arm | Power Cap (`PL1` / GPU) | Workers / `pcie_frac` | ACPI Profile | Pre `SEN6` | Max `SEN6`/`SKIN` | R1 Cold | **Steady (R4–R7)** | Overall | `<=600 MHz` % | PCIe G1 | Mean GPU W | Exp Hit |
|---:|---|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | `base-w5-bal` *(eve ~27.5 °C)* | Stock `115 W` / `8001` | `5` / auto (`0.30`) | `balanced` | `51.1 °C` | `65.1 / 61.1 °C` | `40.45` | **`20.46 t/s`** | `24.89` | `37.2%` | `206 s` | `33.2 W` | `79.3%` |
| 2 | `w4-bal` *(eve)* | Stock `115 W` / `8001` | `4` / auto (`0.40`) | `balanced` | `56.1 °C` | `65.1 / 61.1 °C` | `32.75` | `16.07 t/s` | `18.81` | `58.5%` | `423 s` | `30.6 W` | `81.3%` |
| **3** | **`cap24-w5` (CAP WINNER)** | **`24 W` / `1200/5501`** | **`5` / auto (`0.18`)** | **`balanced`** | `51.1 °C` | **`63.1 / 59.1 °C`** | `30.33` | **`27.41 t/s`** | **`28.79`** | **`9.4%`** | **`39 s`** | **`27.3 W`** | `76.5%` |
| 4 | `cap24-w5-perf` | `24 W` / `1200/5501` | `5` / auto (`0.15`) | `performance` | `56.1 °C` | `63.1 / 59.1 °C` | `30.84` | `26.44 t/s` | `27.57` | `13.9%` | `56 s` | `26.6 W` | `75.6%` |
| 5 | `cap24-w4-bal` | `24 W` / `1200/5501` | `4` / auto (`0.25`) | `balanced` | `56.1 °C` | `63.1 / 59.1 °C` | `29.37` | `24.24 t/s` | `25.69` | `17.6%` | `89 s` | `26.1 W` | `78.4%` |
| 6 | `cap24-w5-pf035-bal` | `24 W` / `1200/5501` | `5` / `0.35` (fixed) | `balanced` | `56.1 °C` | `63.1 / 59.1 °C` | `27.36` | `24.25 t/s` | `25.48` | `16.3%` | `82 s` | `25.7 W` | `81.0%` |
| 7 | `cap24-w3-bal` | `24 W` / `1200/5501` | `3` / auto (`0.30`) | `balanced` | `56.1 °C` | `63.1 / 59.1 °C` | `27.56` | `25.05 t/s` | `26.42` | `9.1%` | `44 s` | `26.3 W` | `79.2%` |
| 8 | `w3-bal` *(04:05 AM cold)* | Stock `115 W` / `8001` | `3` / auto (`0.50`) | `balanced` | `50.1 °C` | `64.1 / 60.1 °C` | `37.18` | **`27.90 t/s`** | **`30.30`** | **`7.3%`** | **`34 s`** | `35.6 W` | `85.2%` |
| 9 | `w5-pf050-bal` *(AM warm)* | Stock `115 W` / `8001` | `5` / `0.50` (fixed) | `balanced` | `56.1 °C` | `64.1 / 60.1 °C` | `32.03` | `22.24 t/s` | `25.37` | `29.1%` | `159 s` | `32.8 W` | `85.3%` |
| 10 | `w5-pf065-bal` *(AM warm)* | Stock `115 W` / `8001` | `5` / `0.65` (fixed) | `balanced` | `56.1 °C` | `64.1 / 60.1 °C` | `31.87` | `21.38 t/s` | `24.62` | `27.9%` | `156 s` | `32.6 W` | `87.4%` |
| 11 | `w5-quiet` *(AM warm)* | Stock `115 W` / `7001` | `5` / auto (`0.75`) | `quiet` | `56.1 °C` | `57.1 / 54.1 °C` | `14.60` | `12.27 t/s` | `12.51` | `64.1%` *(~10 W EC)* | `0 s` | `19.6 W` | `89.4%` |
| 12 | `base-w5-bal-am` *(AM ctrl)* | Stock `115 W` / `8001` | `5` / auto (`0.30`) | `balanced` | `54.1 °C` | `64.1 / 60.1 °C` | `33.50` | `22.73 t/s` | `26.02` | `27.7%` | `150 s` | `32.6 W` | `79.3%` |
| **13** | **`w3-bal-warm` (NON-SUDO WINNER)** | **Stock `115 W` / `8001`** | **`3` / auto (`0.50`)** | **`balanced`** | `56.1 °C` | `64.1 / 60.1 °C` | `32.58` | **`24.51 t/s`** | **`27.23`** | **`19.2%`** | **`98 s`** | `33.1 W` | `85.1%` |

---

## 3. PatchEval Validation (`pi 1.10.0`, `THINKING=high`, `256k / KV_RES=16384 / r224`, `cap24-w5`)

Raw logs: [`runs/patcheval-q38-256k-r224-cap24-20261218-summary.jsonl`](../runs/patcheval-q38-256k-r224-cap24-20261218-summary.jsonl) vs baseline [`runs/patcheval-q38-256k-r208-20261217-summary.jsonl`](../runs/patcheval-q38-256k-r208-20261217-summary.jsonl).

| Task | Config | Verdict | Wall | Stream t/s | Engine Decode t/s | Turns / Gen Tok | Peak Ctx | `SEN6` Max | Active GPU W | Brake % | KV Ov / `lm_off_vram` |
|---|---|---|---:|---:|---:|---|---:|---:|---:|---:|---|
| **`narwhals-3864`** (`t2`) | Baseline `r208`, stock `115 W` | `TIMEOUT` | `1822.5 s` | `19.8` | `21.92` | `55` / `35,072` | `75,589` | `65.1 °C` | `31.0 W` | `45.8%` | `0 / 0` |
| **`narwhals-3864`** (`t2`) | **`cap24-w5`, `r224`** | `TIMEOUT` | `1822.4 s` | **`25.2` (`+27.3%`)** | **`28.03` (`+27.9%`)** | `53` / **`42,831`** | `66,315` | **`63.1 °C`** | **`25.1 W`** | **`17.8%`** | `0 / 0` |
| **`json-repair-207`** (`t4`) | Baseline `r208`, stock `115 W` | `TIMEOUT` | `1822.4 s` | `19.0` | `20.92` | `19` / `33,982` | `65,244` | `65.1 °C` | `31.5 W` | `51.2%` | `0 / 0` |
| **`json-repair-207`** (`t4`) | **`cap24-w5`, `r224`** | **`PASS`** | `1822.3 s` | **`23.0` (`+21.1%`)** | **`25.34` (`+21.1%`)** | `29` / **`39,999`** | `54,549` | **`63.1 °C`** | **`26.0 W`** | **`22.3%`** | `0 / 0` (`lm_on=3`) |
| **`click-3572`** (`t7`) | **`cap24-w5`, `r224`** | **`PASS`** | `527.4 s` | `24.6` | **`29.30`** | `27` / `11,927` | `28,734` | `63.1 °C` | `25.2 W` | **`11.0%`** | `0 / 0` |
| **`click-3360`** (`t8`) | **`cap24-w5`, `r224`** | **`PASS`** | `403.2 s` | `24.0` | **`32.21`** | `27` / `8,714` | `27,726` | `63.1 °C` | `25.8 W` | **`3.4%`** | `0 / 0` (`lm_on=1`) |
| **`click-2790`** (`t9`) | **`cap24-w5`, `r224`** | **`PASS`** | `514.5 s` | `27.2` | **`31.40`** | `22` / `12,822` | `24,069` | `63.1 °C` | `25.6 W` | **`7.3%`** | `0 / 0` |

---

## 4. Actionable Recommendations

1. **Promote `--vram-reserve-mib 224` on Qwen3.8 `256k / KV_RES=16384`:** `972` slots (`-11` vs `r208`), `438 MiB` post-load / `338–340 MiB` post-graph free VRAM, **`0` `lm_off_vram`** and **`0` KV overflows** across every trace and PatchEval run.
2. **Long agent sessions (best sustained preset, `EC reg 0x32 = 0` untouched):** Start `sudo ./scripts/sen6-test-gpu-cpu-cap.sh 1200 22 0 5501` (or `24 W` as validated above; `21–22 W` should eliminate the last `9–22%` brake seen at `50.7 W` on `v0.2.32`) and run Strata with `WORKERS=5` + auto `pcie_frac` + `balanced` + `r224`.
3. **Zero-sudo alternative:** Run Strata with **`WORKERS=3`** (`--pool-workers 3`, auto `pcie_frac=0.50`, `balanced`, `r224`) for `+7.8%` steady warm-start speed and `-31%` brake time without `sudo`.
4. **Next optional micro-test:** Compare `sudo ./scripts/sen6-test-gpu-cpu-cap.sh 1200 21 900 5501` (target `~47–48 W` → `0.0%` brake) vs `sudo ./scripts/sen6-test-gpu-cpu-cap.sh 1200 20 900 7001` (testing `7001 MHz` VRAM P-state!).
