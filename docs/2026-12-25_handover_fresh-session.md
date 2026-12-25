# Fresh-Session Handover — XPS 15 9530 / RTX 4070 Laptop (2026-12-25)

> **Startup context rule (lazy-load only):** Read **only this file** at session start (~900 tokens). Do **not** pre-read linked docs, reports, or engine sources until starting that specific task.
> *(For the secondary `xps15-9560` machine, see [`xps15-9560/reports/2026-12-25_handover_v0242-and-ec-diagnostics.md`](../xps15-9560/reports/2026-12-25_handover_v0242-and-ec-diagnostics.md) — currently powered off pending battery/EC inspection.)*

## 1. Workstation & Session-Start Rules (`AGENTS.md`)
- **Host:** Dell XPS 15 9530 · Intel i7-13700H (6P/12t + 8E, `avx_vnni`, no AVX-512) · 125 GiB DDR5 (live `spd5118` DIMM sensors: `47.5–48.8 °C` idle, `high = 55 °C`) · RTX 4070 Laptop **8 GB** (`sm_89`, 35 W steady TDP, PCIe Gen 4 x8 `12.7 GB/s`).
- **Session-start check (mandatory):** `lsmod | grep gpu_unlock && cat /sys/module/gpu_unlock/parameters/targets` → must show `0000:01:00.0`.
- **Benchmarking rules:** 8-bit (`int8`/`q8_0`) KV + Flash Attention ON; cool to **`SEN6 <= 56 °C` & `CPU <= 62 °C`** between runs; pre-warm adaptive cache identically; state **expected wall time + absolute local-time ETA** before starting any benchmark; **confirm with user before posting/editing public GitHub issues/PRs**.

## 2. Verified Production Stacks (`Strata v0.2.42` / `engine 0.1.94` / Control `0.1.94`)

| Role / Model | Launcher / Binary | Headline Speed & Quality |
|---|---|---|
| **Fast daily coding:** `Qwen4-35B-A3B` (`GSQ-RCO IQ3_XXS`, 256K `int8` KV, DFlash-2) | [`launchers/qwen4-35b-strata-official-serve.sh`](../launchers/qwen4-35b-strata-official-serve.sh) (official `q4_lite 0.1.94` + Control `0.1.94`, `POWERCAP=1` supported) | **`88.5 t/s`** ABBA mean (`103.7` peak agent), `1,554` 5.3K PP, `3,520–3,522` VRAM slots (`319 MiB` free), `0/12` brake |
| **#1 heavy coding agent (GSQ-RCO):** `NemoChonk-Nano-95B` (`GSQ-RCO IQ3_XXS` / `IQ3_S`, 128K `q8_0` KV) | [`launchers/nemochonk-nano-95b-gsq-rco-serve.sh`](../launchers/nemochonk-nano-95b-gsq-rco-serve.sh) (`~/DEV/AI/engines/Strata-v0242-ncx-best/build-ncx/ncx` — `v0.2.42` + 4 PRs + 2-row `M=1` + async `W1_R4`, native embedded prior) | **`40.75 t/s`** (`IQ3_XXS`, `1,574` slots) · **`39.29 t/s`** (`IQ3_S`, `1,427` slots, `-4.9%` ms/cyc vs official spec), `8/8` agent8, `2/2` `pi v1.11.0` (`0.0%` brake w/ `POWERCAP=1`) |
| **Alternative lossless heavy agent:** `NemoChonk-Nano-95B` (`UD-Q4_K_XL` + `DMTP5`) | [`launchers/nemochonk-nano-95b-strata-serve.sh`](../launchers/nemochonk-nano-95b-strata-serve.sh) (`Strata-track-a` + Control `0.1.94`, `POWERCAP=1` supported) | **`38.7–38.8 t/s`** PatchEval-sampled, **`18/20` PatchEval** w/ `POWERCAP=1` (`0.0%` brake on `pi`) |
| **Secondary 125B:** `Qwen3.8-Flash-Next` (`GSQ-RCO IQ3_XXS`, 256K `int8` KV) | [`launchers/qwen38-flash-next-strata-serve.sh`](../launchers/qwen38-flash-next-strata-serve.sh) (`engine 0.1.94` + Control `0.1.94`) | `36.4 t/s` code / `42.1 t/s` 5.3K agent (`598` PP) / `37.3 t/s` @ 38K (`1,026` slots, `layer-major` auto-ON at `--vram-reserve-mib 128`, `0 s` brake) |

*(Completed 2026-12-25 & verified in [`docs/2026-12-25_eval_magnitude-coding-prior-ddr5-qwen38.md`](2026-12-25_eval_magnitude-coding-prior-ddr5-qwen38.md) and [`docs/evaluated-alternatives.md`](evaluated-alternatives.md):*
- *Task 1 PR housekeeping verified complete (`#11441` closed, `#11440`/`#11442`/`#10604` updated, `#11446` rebased `87b9b910d` pushed & `MERGEABLE`).*
- *Task 2: Benchmarked **`magnitudedev/magnitude` `0.3.52`** vs Strata `v0.2.42` on `Qwen4 IQ3_XXS` (256K+DFlash2 ABBA): **rejected** (`26.5` overall / `30.0` unbraked, `119 s` brake vs Strata **`88.4 t/s`**, `0 s` brake; `NemoChonk` GSQ-RCO/Unsloth & `Muse-Glimmer` unsupported on 8 GB `sm_89`).*
- *Task 3: Harvested `12.32M` coding routing hits (`8/8 PASS` `agent8`) + PatchEval `eprof` and ABBA-tested **`NCX_PRIOR_FILE`** vs `v0.2.42` embedded `Strata 28x512`: **flat/not needed** (`53.26%`/`53.19%` vs `53.61%` hit, `41.03` vs `40.84 ms/cyc`; `ncx`'s live decaying cache adapts within ~50–100 tokens).*
- *Task 4: Confirmed **no DDR5 `spd5118` DIMM heat trap** up to `68.25 °C` (`44.00 t/s` @ `68.0 °C` = Turn 1 @ `60.5 °C`, JEDEC crit `85 °C`; 100% of braking is Dell `SEN6 >= 63–65 °C`); confirmed **keep `--vram-reserve-mib 128`** on `Qwen3.8` (`engine 0.1.94` auto-enables `layer-major` at `128`; `208` regresses `-10.7%` code / `-14.2%` 38K TG); wired optional `MMPROJ` + `MMPROJ_RAM=1` Vision support into [`launchers/nemochonk-nano-95b-strata-serve.sh`](../launchers/nemochonk-nano-95b-strata-serve.sh) and optional `POWERCAP=1` into [`launchers/qwen38-flash-next-strata-serve.sh`](../launchers/qwen38-flash-next-strata-serve.sh).*
- *Task 5 (2026-12-25 evening): Evaluated **[`basecompute/superfluid`](https://github.com/basecompute/superfluid) `v0.2.12` + `baseRT v0.6.2`** → **skipped & logged** in [`docs/evaluated-alternatives.md`](evaluated-alternatives.md) (`BaseRT` has zero `linux-x64-cuda` builds; `llamacpp` adapter lacks `--cpu-moe`/`-ncmoe`, DFlash-2/MTP, host-RAM KV streaming, and vision). Prototyped & tested **DMTP-5 speculative rejection sampling** (`NCX_SPEC_REJSAMP=1`) vs Target Direct Sample Match at `temp=1.0, min_p=0.005` → **reverted & logged** (ABBA `+0.48 t/s`, exact permutation `p=0.570`, 95% CI `[-0.98, +1.73]`; zero-variance 1,271-step analytical probe proved global acceptance ceiling is only **`+1.49 pp`** at optimum `T_draft=0.70`, `65.13% → 66.62%`, since target `oracle_top1 = 86.63%`). Refreshed [`MODELS-HOW-TO-START.md`](../MODELS-HOW-TO-START.md) for `v0.2.42`.*)

---

## 3. Next Open Watch-Items (Lazy-Load When Ready)

- **Overnight PatchEval 20-task quality validation (`NemoChonk GSQ-RCO IQ3_XXS` / `IQ3_S`):** Ready to run via [`docs/2026-12-25_handover_overnight-patcheval-gsq-rco.md`](2026-12-25_handover_overnight-patcheval-gsq-rco.md) and [`bench/nemochonk-gsq-patcheval-batch.py`](../bench/nemochonk-gsq-patcheval-batch.py) (`POWERCAP=1`, `0%` brake, cooled per task).
- **Monitor open `Niko1221/Strata` PRs (`#11440`, `#11442`, `#11446`, `#10604`, `#11608` async `W1_R4`)** and re-evaluate on next upstream Strata release (`v0.2.43+`) using the `strata-release-eval` skill.
- **Secondary `xps15-9560` machine:** Pending battery/EC inspection before re-running `v0.2.42` tests (see [`xps15-9560/reports/2026-12-25_handover_v0242-and-ec-diagnostics.md`](../xps15-9560/reports/2026-12-25_handover_v0242-and-ec-diagnostics.md)).
