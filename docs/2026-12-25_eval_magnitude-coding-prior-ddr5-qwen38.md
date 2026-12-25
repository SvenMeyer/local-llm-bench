# Evaluation Report — Magnitude `0.3.52`, NemoChonk Coding Prior (`NCX_PRIOR_FILE`), DDR5 `spd5118` Thermals & Qwen3.8 `vram-reserve` on `Strata v0.2.42`

- **Date:** 2026-12-25 (15:15–17:05 AEDT)
- **Hardware:** Dell XPS 15 9530 · Intel Core i7-13700H (6P/12t + 8E, `avx_vnni`) · 125 GiB DDR5 (`spd5118-i2c-17-{50,52}`) · NVIDIA RTX 4070 Laptop GPU **8 GB** (`sm_89`, 35 W steady TDP, PCIe Gen4 x8 `12.7 GB/s`)
- **Kernel GPU Unlock:** Verified active (`gpu_unlock` loaded, `/sys/module/gpu_unlock/parameters/targets` = `0000:01:00.0`)
- **Controls:** 8-bit (`int8`/`q8_0`) KV cache + Flash Attention ON; mandatory cooldown to `SEN6 <= 56 °C` and `CPU <= 62 °C` before every run; identical pre-warm across arms; per-run GPU W, `SEN6`, 400 MHz brake seconds, and DDR5 `spd5118` temps logged.

---

## Executive Summary

| Task | Experiment | Verdict | Headline Data |
|---|---|---|---|
| **1** | Upstream `Niko1221/Strata` PR housekeeping (`#11441`, `#11440`, `#11442`, `#11446`, `#10604`) | **Already done** | Verified live on GitHub (completed 13:14 AEDT): `#11441` closed, `#11440`/`#11442`/`#10604` `v0.2.42` notes posted, `#11446` rebased `87b9b910d` pushed & `MERGEABLE`. |
| **2** | **[`magnitudedev/magnitude`](https://github.com/magnitudedev/magnitude) `0.3.52`** vs **`Strata v0.2.42`** | **Rejected** (`Strata` wins by **3.34×**) | Qwen4 `IQ3_XXS` 256K+DFlash2 ABBA: **`26.5 t/s`** (`30.0` unbraked, `119 s` brake) vs Strata **`88.4 t/s`** (`0 s` brake); `1,098` vs `1,734 tok/s` 5.3K PP; `55.1 s` vs `11.5 s` load. NemoChonk GSQ-RCO/Unsloth & Muse-Glimmer unsupported on 8 GB `sm_89`. |
| **3** | **NemoChonk coding routing prior (`NCX_PRIOR_FILE`)** vs `v0.2.42` embedded `Strata 28x512` | **Not needed** (live cache ties) | Harvested `12.32M` hits (`8/8 PASS` `agent8`) + PatchEval `eprof` (`+0.576` cross-coding corr; static hit mass `42%→51%`), but ABBA on 6 held-out prompts converged to identical realized hit rate (`53.26%`/`53.19%` vs `53.61%` stock) & latency (`41.03`/`42.17` vs `40.84 ms/cyc`). Keep zero-config embedded prior. |
| **4A** | **DDR5 `spd5118` DIMM thermal check** (20-min `POWERCAP=1` + 10-min stock NemoChonk) | **No DDR5 heat trap** | DIMMs peaked at `65.0 / 68.25 °C` (`17 °C` below JEDEC `85 °C` crit); Turn 24 @ `68.0 °C` matched Turn 1 @ `60.5 °C` (`44.00 t/s`, `40.71` vs `43.43 ms/cyc`). 100% of braking is Dell's `SEN6 >= 63–65 °C` EC hysteresis. |
| **4B** | **Qwen3.8 `--vram-reserve-mib 128` vs `208`** on `v0.2.42` (`engine 0.1.94`) | **Keep `128`** (`208` regresses) | `engine 0.1.94` already enables `layer-major` prefill at `128` (`1,026` slots, `0 s` brake). `208` loses `-49` slots (`977`) and regresses `code` `-10.7%`, `5.3K` PP `-11.2%`, `38K` TG `-14.2%`. |
| **4C** | Deferred Track-A (`UD-Q4_K_XL`) & Vision launcher | **Vision wired; `pp-pool` superseded** | Added optional `MMPROJ` + `MMPROJ_RAM=1` to [`launchers/nemochonk-nano-95b-strata-serve.sh`](../launchers/nemochonk-nano-95b-strata-serve.sh). `pp-pool` backport superseded by `ncx` GSQ-RCO (`40.75 t/s`, `486–594 tok/s` PP). |

---

## 1. Task 2 — Magnitude `0.3.52` vs Strata `v0.2.42` (`Qwen4-35B-A3B GSQ-RCO IQ3_XXS`)

- **Script & Raw Data:** [`bench/magnitude-vs-strata-qwen4-abba.py`](../bench/magnitude-vs-strata-qwen4-abba.py) · [`runs/magnitude-vs-strata-qwen4-abba/summary.json`](../runs/magnitude-vs-strata-qwen4-abba/summary.json)
- **Setup:** Installed Magnitude CLI `0.3.52` cleanly in `~/.magnitude/`, added local GGUF folders (including symlinked 2-shard `Qwen4-35B-A3B GSQ-RCO IQ3_XXS`), downloaded Magnitude's recommended `790 MB` BF16 DFlash2 drafter, and ran a cooled 2-pass reversed ABBA (2 rounds × `{code, prose, 5.3K BenchKit agent}`, `256K` context) against official Strata `v0.2.42` (`q4_lite 0.1.94` + Control `0.1.94`, `256K int8 KV`, `399 MiB` Q4_0 DFlash2).

### A. Head-to-Head Cooled 2-Pass ABBA (`Qwen4-35B-A3B GSQ-RCO IQ3_XXS`, `256K + DFlash2`)

| Metric | **Strata `v0.2.42` (`q4_lite 0.1.94`)** | **Magnitude `0.3.52` (Seismic CUDA)** | Delta (Strata vs Magnitude) |
|---|---:|---:|---:|
| **Overall Decode Mean (`stream` / `eng`)** | **`88.4 / 88.2 t/s`** | `26.5 / 26.5 t/s` *(30.0 unbraked)* | **`3.34×` overall (`2.95×` unbraked)** |
| **5.3K `agent` Decode (`r1` / `r2` mean)** | **`96.4 t/s`** *(87.8–101.4)* | `19.3 t/s` *(29.7 r1 → **9.0 r2 braked**)* | **`5.0×`** |
| **Cold 5.3K `agent` Prefill (`r1`)** | **`1,733.6 tok/s`** *(TTFT `3.13 s`)* | `1,097.6 tok/s` *(TTFT `4.60–5.37 s`)* | **`1.58×` faster** |
| **Greedy Probe (`temp=0`, 400t)** | **`116.7 t/s`** | `42.7 t/s` | **`2.73×` faster** |
| **DFlash2 Acceptance** | **`63.3%`** | `43.1%` *(auto-disabled on `r2 prose`)* | **`+20.2 pp`** |
| **VRAM Expert Residency** | **`3,520–3,522` slots (34.4%)** | `622–1,862` dynamic (`4%` floor @ 256K) | **`~2–5×` more resident slots** |
| **Model Load Time** | **`11.5 s`** *(10.0–13.0 s)* | `55.1 s` *(53.6–56.6 s)* | **`4.8×` faster** |
| **Dell 400 MHz CPU Brake** | **`0 s`** *(0/12 requests)* | **`119 s`** *(57 s p1 + 62 s p2)* | **Zero braking vs severe braking** |
| **Peak Thermals (`SEN6` / `CPU` / `DIMM`)** | **`61.0 °C` / `89–96 °C` / `56.25 °C`** | `67.0 °C` / **`100.0 °C`** / `65.0 °C` | **`-6.0 °C SEN6`, `-8.8 °C DIMM`** |

### B. Magnitude Long-Context Scaling Probe (`256K` Configured) & Other Models on 8 GB `sm_89`

- **Magnitude `16K` probe (`15,882` ptok):** `1,317.2 tok/s` PP (`12.1 s` TTFT), `29.8 t/s` TG, `7,538 MiB` VRAM (`323 MiB` free), `0 s` brake.
- **Magnitude `48K` probe (`47,514` ptok):** `921.3 tok/s` PP (`38.3 s` TTFT), `27.6 t/s` TG, `7,474 MiB` VRAM (`387 MiB` free), `3 s` brake (`pkgc 100 °C`). Magnitude's elastic bank avoided OOM gracefully, but trails Strata's `76.7–80.1 t/s` @ 63K by ~2.8×.
- **Other local models in Magnitude `0.3.52` on 8 GB `sm_89`:**
  - `NemoChonk-Nano-95B GSQ-RCO` (`IQ2_XXS..IQ3_S`): **Unsupported** (`"Its format or layer sizes aren't supported on this GPU"`).
  - `NemoChonk-Nano-95B unsloth UD-Q4_K_XL`: **Unsupported** (`"Its chat template can't be read"`). *(Catalog `ggml-org MXFP4` 53.4 GB estimates only `~16 tok/s` vs Strata's `40.75 t/s`.)*
  - `Muse-Glimmer-1.5-30B` (all quants): **`Doesn't fit`** on 8 GB VRAM.
  - `Qwen3.8-Flash-Next GSQ-RCO IQ3_XXS`: Capped at **`32K`** (`0%` VRAM experts, drafter off, `~13 tok/s` est vs Strata's `36–42 t/s` @ `256K`).

---

## 2. Task 3 — Coding-Workload NemoChonk Routing Prior (`NCX_PRIOR_FILE`)

- **Scripts & Raw Data:** [`bench/nemochonk-harvest-coding-prior.py`](../bench/nemochonk-harvest-coding-prior.py) · [`bench/nemochonk-coding-prior-abba.py`](../bench/nemochonk-coding-prior-abba.py) · [`runs/nemochonk-coding-prior-abba/summary.json`](../runs/nemochonk-coding-prior-abba/summary.json)
- **Harvest & Cross-Generalization:** Added opt-in `NCX_PRIOR_FILE` + `NCX_ROUTE_DUMP` to `Strata-v0242-ncx-best` (0 overhead when unset) and harvested **`12,315,520` token-expert decode hits** across an **`8/8 PASS` (`0` bad calls, `36,557` tokens)** run of `bench/llama-agent-eval.py` (`POWERCAP=1`, `19.79 min`). Cross-comparing against Dec 20 PatchEval `profiles/nemochonk-nano-95b-eprof.bin` (`684,040` hits) and stock `STRP` showed strong cross-coding correlation (`+0.576`, `45.8%` top-1,574 overlap vs `25.6–26.6%` against stock `STRP`), lifting static expected top-1,574 hit mass by `+12.4` to `+15.6 pp` on unseen coding distributions (`42% → 51%` in `ncx`).
- **Cooled 2-Pass ABBA on 6 Held-Out Prompts (`IQ3_XXS`, `128K q8_0 KV`, `--spec 1`, `NCX_SPEC_SAMPLED=1`):**

| Arm | Startup Expected Hit Mass | Overall Mean TG | Det-Code Mean TG (4 prompts) | Det-Code `ms/cyc` | Det-Code Realized Hit Rate | Turn-1 Cold Hit (`code_lru`) | Raft Reasoning TG / Hit | Brake |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| **`stock-embedded`** (`v0.2.42` native `Strata 28x512`) | `42%` | `41.46 t/s` | `42.55 t/s` | **`40.84 ms`** | **`53.61%`** | `56.65 / 58.09%` | `38.30 t/s` / `53.84%` | `0 s` |
| **`coding-prior`** (`50% agent8 / 50% PatchEval`) | `51%` | `41.73 t/s` | `42.76 t/s` | `41.03 ms` | `53.26%` | `56.58 / 58.03%` | `38.20 t/s` / `53.84%` | `0 s` |
| **`coding-blend`** (`70% coding / 30% stock STRP`) | `43%` | `42.48 t/s`* | `43.66 t/s`* | `42.17 ms` | `53.19%` | `56.15 / 56.67%` | `39.50 t/s` / `53.96%` | `1 s` |

*\*Higher raw `t/s` on `coding-blend` came purely from a stochastic `tau=2.174` outlier on Pass 1 `code_edit_256`; realized hit rate (`53.19%`) and per-cycle latency (`42.17 ms/cyc`) were no better than stock.*

**Insight:** Unlike static expert placement (where Alexey saw `+16.7%`), `Strata v0.2.42` `ncx` pairs its embedded non-uniform prior with a **fast live decaying heat cache** (`heat *= 0.75` every 64 tokens + promotion after 2 misses) that adapts to the active prompt's coding experts within the first ~50–100 tokens. Keep `v0.2.42`'s zero-config embedded prior as default.

---

## 3. Task 4A — DDR5 `spd5118` DIMM Thermal Check

- **Script & Raw Data:** [`bench/ddr5-dimm-thermal-check.py`](../bench/ddr5-dimm-thermal-check.py) · [`runs/ddr5-dimm-10m-nemochonk/summary.json`](../runs/ddr5-dimm-10m-nemochonk/summary.json) · [`runs/nemochonk-coding-prior/agent8_powercap_telemetry.jsonl`](../runs/nemochonk-coding-prior/agent8_powercap_telemetry.jsonl)
- **Hardware limits verified via sysfs:** `spd5118-i2c-17-{50,52}` both report `temp1_max = 55.0 °C` (informational hwmon threshold) and JEDEC **`temp1_crit = 85.0 °C`**.
- **20-min `POWERCAP=1` `agent8` run (`1,176 s`):** `D50` peaked at `62.75 °C` and `D52` at **`66.25 °C`** (above `55 °C` for 95–98% of the run), yet Minutes 17–19 ran at peak `65.75–66.25 °C` DIMM with **`0 s` brake** (`SEN6 <= 62–63 °C`). All `118 s` (10.0%) of braking occurred strictly when `SEN6` hit `63.0 °C`.
- **10-min uncapped stock-power NemoChonk `IQ3_XXS` run (26 × 768-tok turns):**
  - `D50 / D52` climbed from `57.25 / 60.50 °C` (Turn 1) to **`65.00 / 68.25 °C`** (Turn 25) — still **`16.8 °C` below JEDEC `85 °C` crit**.
  - **Zero DDR5 bandwidth throttling:** Turn 24 at **`68.00 °C` DIMM** (`SEN6 = 64.05 °C`, `0 s` brake) ran at **`44.00 t/s` (`40.71 ms/cyc`, `58.52%` hit)** — identical to Turn 1 at `60.50 °C` (`44.00 t/s`, `43.43 ms/cyc`). All 15 unbraked turns averaged **`44.09 t/s`** (`40.80–49.00 t/s`) across `60.5–68.0 °C` DIMM.
  - All 11 slow turns (`15.3–29.4 t/s`) coincided 1:1 with Dell's EC `SEN6` 400 MHz CPU brake tripping at `SEN6 = 65.05 °C` (and releasing at `63.05 °C`).

---

## 4. Task 4B — Qwen3.8-Flash-Next `--vram-reserve-mib 128` vs `208` on `v0.2.42` (`engine 0.1.94`)

- **Script & Raw Data:** [`bench/qwen38-vram-reserve-v0242-abba.py`](../bench/qwen38-vram-reserve-v0242-abba.py) · [`runs/qwen38-vram-reserve-v0242-abba/summary.json`](../runs/qwen38-vram-reserve-v0242-abba/summary.json)
- **Finding:** Engine logs confirm **`engine 0.1.94` already auto-enables `layer-major` prefill (`chunk 2048`) at `--vram-reserve-mib 128`** (`strata serve: small expert cache: ... layer-major walk`).

| Arm (`Qwen3.8 IQ3_XXS`, `256K int8 KV`, `DFlash2`) | VRAM Slots | `code` PP / TG | `5.3K agent` PP / TG | `38K long` PP / TG | Min Free VRAM | Brake / `SEN6 max` |
|---|---:|---:|---:|---:|---:|---:|
| **`--vram-reserve-mib 128`** *(kept default)* | **`1,026`** | `107 /` **`36.4 t/s`** | **`598`** `/ 42.1 t/s` | `609 /` **`37.3 t/s`** | **`211 MiB`** | **`0 s`** `/ 63.0 °C` |
| `--vram-reserve-mib 208` *(rejected)* | `977` (`-49`) | `106 / 32.5 t/s` (`-10.7%`) | `531` (`-11.2%`) `/ 49.2*` | `618` (`+1.5%`) `/ 32.0` (`-14.2%`) | `93 MiB` | `1 s` `/ 63.0 °C` |

*\*`res208` `agent_5k` TG had a single-pass spike (`59.31` p1 vs `39.18` p2) while `code` and `38K` TG regressed consistently on both passes (`32.80/32.19` vs `35.81/36.99`; `32.22/31.71` vs `41.13/33.53`).*

**Decision:** Keep `--vram-reserve-mib 128` in [`launchers/qwen38-flash-next-strata-serve.sh`](../launchers/qwen38-flash-next-strata-serve.sh) and updated its header comment for `v0.2.42`.
