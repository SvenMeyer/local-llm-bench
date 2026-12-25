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
| **Secondary 125B:** `Qwen3.8-Flash-Next` (`GSQ-RCO IQ3_XXS`, 256K `int8` KV) | [`launchers/qwen38-flash-next-strata-serve.sh`](../launchers/qwen38-flash-next-strata-serve.sh) (`engine 0.1.94` + Control `0.1.94`) | `33.6–35.9 t/s` steady (`1,031` slots; candidate `--vram-reserve-mib 208` unlocks layer-major prefill) |

*(Completed today & committed: evaluated **`jesdga95/basalt`** [Blackwell `sm_120`/`sm_121` only → skipped] and **`magnitudedev/magnitude`** [candidate on 9530] in [`docs/evaluated-alternatives.md`](evaluated-alternatives.md); transcribed & audited Alexey's 3 optimization slides in [`docs/ideas/Alexey_2026-12-24/alexey-optimization-playbook.md`](ideas/Alexey_2026-12-24/alexey-optimization-playbook.md).)*

---

## 3. Prioritized Next Tasks for XPS 15 9530 (Lazy-Load Per Task)

### Task 1 — Upstream `Niko1221/Strata` GitHub PR Housekeeping *(Confirm with user before posting/pushing)*
Full table & receipts in [`docs/2026-12-25_handover_strata-v0242-benchmarks-and-prs.md`](2026-12-25_handover_strata-v0242-benchmarks-and-prs.md):
- **Close `#11441`** (superseded by `v0.2.42` `1e4384073`'s native embedded `uint16` prior — verified `1,574/1,574` identical top slots).
- **Reply to `@Burntgogi` on `#11440`** with our `v0.2.42` `EXIT_CODE=7` repro + `min_full=64` 4-slot delta (`1,431→1,427` @ 8 GiB, `122→118` @ 4.2 GiB).
- **Push rebased `#11446`** from prepared worktree `~/DEV/AI/engines/Strata-v0242-pr11446` (`87b9b910d`, 5 files, `+500/-43` lines; adds `IQ1_S` VNNI, fixes upstream's `code >= 32` scalar-fallback bug in `avx2`/`avx512`, restores 32-line 2-row `M=1`, 0-diff bit-exact across all 10 formats).
- **Post short `v0.2.42` verification notes** on `#11442` (`IQ1_S` verified) and `#10604` (`Compact.strata` `+14.1%` plain / `+25.1%` `spec2`).

### Task 2 — Benchmark [`magnitudedev/magnitude`](https://github.com/magnitudedev/magnitude) CLI Head-to-Head vs Strata `v0.2.42`
- **Why worthwhile on `sm_89` 8 GB:** Ground-up Rust + Seismic auto-tuning engine (Apache 2.0), supports `sm_89` CUDA (no toolkit needed) + CPU-site execution for cold MoE misses + RAM/SSD tiering, reads existing local GGUFs in place, and natively catalogs **`Qwen4-35B-A3B` (`GSQ-RCO IQ3_XXS` + `DFlash2`)**, **`Mistral-5-Nano-95B / NemoChonk` (`IQ3_XXS` & `MXFP4` + embedded `MTP`)**, **`Qwen3.8-Flash-Next` (`IQ3_S`)**, **`DeepSeek-V4.1-Flash`**, and **`Muse-Glimmer-1.5-30B` (`IQ3_XXS QAT` + `DFlash2`)**.
- **Plan:** Install CLI only (`curl -fsSL https://magnitude.dev/install.sh | sh`, keeping engine/data tidy outside repo), run `magnitude hardware` + `magnitude models recommend`, point it at our existing local GGUFs, and run a cooled ABBA comparison vs Strata `v0.2.42` on **`Qwen4-35B-A3B IQ3_XXS`** and **`NemoChonk IQ3_XXS`** (and optionally probe **`Muse-Glimmer-1.5-30B IQ3_XXS QAT`**).
- **Key watch-items:** `Qwen4` catalog specifies a BF16 DFlash-2 drafter (~1.5 GB vs Strata's 399 MiB Q4_0), KV cache context cap / host-RAM KV streaming behavior on 8 GB VRAM (needs `>= 64–128K` for `pi`), and sustained `SEN6` thermals & `0%` brake behavior.

### Task 3 — A/B Test a Coding-Workload NemoChonk Routing Prior (`NCX_PRIOR_FILE`) *(From Alexey's Playbook)*
- **Why:** Alexey saw **`+16.7%` (`36 → 42 tok/s`)** replacing a stock hot-expert profile with a workload-specific profile. `v0.2.42` uses Strata's *stock* embedded prior (`ncx_gguf_prior.hpp`, `51.7–58.1%` hit rate).
- **Plan:** Instrument/dump real expert routing counts during `pi` / PatchEval coding sessions on NemoChonk `IQ3_XXS` / `IQ3_S`, generate a coding-specific `profiles/nemochonk-coding-prior.f32`, and run a cooled 2-pass ABBA via `NCX_PRIOR_FILE=...` vs `v0.2.42` stock embedded prior.

### Task 4 — Quick Housekeeping & Deferred Candidates
- **DDR5 DIMM temp check (`spd5118`):** Log `spd5118-i2c-17-{50,52}` temps (already `47.5–48.8 °C` idle, `high = 55 °C`) during a sustained 10-min NemoChonk run to verify whether DDR5 DIMM throttling ever coincides with `SEN6` braking.
- **Qwen3.8 launcher DMA prefill check:** Verify whether promoting `--vram-reserve-mib 128 → 208` in `launchers/qwen38-flash-next-strata-serve.sh` (layer-major prefill, `-3 °C SEN6`, `41.4–46.7 t/s` @ 42–159.5k) is clean on `v0.2.42` (`engine 0.1.94`).
- **Deferred from earlier:** Porting `ncx` `pp-pool` / grouped prefill speedups to `Strata-track-a` (`UD-Q4_K_XL`), and adding `--mmproj --mmproj-ram 1` Vision support to `launchers/nemochonk-nano-95b-strata-serve.sh`.
