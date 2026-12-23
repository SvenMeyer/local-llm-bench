# Fresh-Session Handover (2026-12-24)

> **Startup context rule (lazy-load only):** Read **only this file** at session start (~800 tokens). Do **not** pre-read linked docs, reports, or engine sources until starting that specific task.

## 1. Workstation & Session-Start Check
- **Host:** Dell XPS 15 9530 · i7-13700H (6P/12t + 8E, `avx_vnni`, no AVX-512) · 125 GiB DDR5 · RTX 4070 Laptop 8 GB (`sm_89`, 35 W steady, PCIe Gen4 x8 `12.7 GB/s`).
- **Verify `gpu_unlock` first:** `lsmod | grep gpu_unlock && cat /sys/module/gpu_unlock/parameters/targets` → must show `0000:01:00.0`.
- **House rules (`AGENTS.md`):** 8-bit KV + FA ON; cool to `SEN6 <= 56 °C` & `CPU <= 62 °C` between runs/tasks; state expected wall time + local ETA before benchmarks; confirm with user before public GitHub posts/PRs.

## 2. Verified Production Stacks
| Role / Model | Launcher / Binary | Headline Speed & Quality |
|---|---|---|
| **Fast daily coding:** `Qwen4-35B-A3B` (`GSQ-RCO IQ3_XXS`) | `launchers/qwen4-35b-strata-official-serve.sh` (`v0.2.40` + `#10852`/`#11104` + `L3_PF=0`, `PREFILL=auto`, Control `0.1.92`) | **`87.4–87.6 t/s`** steady (`103.1` peak), `1,729–1,761` PP, `80.8 t/s @ 148K` (`4/4` recall), `2/2` `pi v1.11.0` |
| **#1 heavy coding agent (decode priority):** `NemoChonk-Nano-95B` (`UD-Q4_K_XL`) | `launchers/nemochonk-nano-95b-strata-serve.sh` (`Strata-track-a` `ff13203`, `DMTP5` + `--lookup 3` active on sampled!) | **`38.7–38.8 t/s`** PatchEval-sampled (`41–70 t/s` code/edit), `~355–400` 4K PP, **`17/20` PatchEval**, `8/8` agent, `2/2` `pi` |
| **Best official `.strata` tier (Vision / 42 GiB RAM):** `NemoChonk-Nano-95B` (`Ultra.strata`, `47.22 GiB`) | `~/DEV/AI/engines/Strata-v0240-ncx-pr10604/build-ncx/ncx` (`ncx 0.1.91 + #10604`, `NCX_CPU_INT8=1 NCX_GPU_SAMPLE=1`) | **`32.66 t/s`** sampled serve (`-3.5%` vs `Compact`), **`785`** 4K PP, `8/8` agent in **`23.3 min`** (`-31.9%` faster & `-28.6%` fewer tok than `Compact`), `2/2` `pi` |
| **`pi` CLI** | `pi v1.11.0` (`--modes build`, `codemode-guidance.ts` active; prefer `--thinking high`/`low` over `max` on routine tasks) | `6/6` PASS across all stacks |

## 3. Prioritized Next-Session Tasks (Lazy-Load Per Task)

### Task 1 (Start Here) — Constant Power-Cap Workaround for Zero-Brake Sustained NemoChonk
- **Goal:** Eliminate Dell XPS 15's `SEN6 >= 65 °C` → `400 MHz` CPU brake (which consumed `35–45%` of wall time on >5K-token thinking tasks) **without** overriding firmware (`EC reg 0x32 = 0` untouched).
- **Key physics:** `SEN6 ≈ 46.2 + 0.19·CPU_W + 0.41·GPU_W` (GPU watts heat `SEN6` >2× more than CPU watts). Because NemoChonk is CPU/DDR5-bound, capping GPU power (`~20–25 W`, `1100–1200 MHz` / `5501` or `7001 MHz` VRAM) + CPU `PL1` (`20–24 W`) should hold `SEN6 <= 63 °C` (`0 s` brake) at near-zero decode cost.
- **Test plan:** Run cooled A/B on `UD-Q4_K_XL` (`Strata-track-a`) and `Ultra.strata` (`ncx`) using `t7-calc` / `t8-scheduler` (or 4.5K sustained thinking) with `sudo ./scripts/sen6-test-gpu-cpu-cap.sh <gpu_mhz> <cpu_pl1_w> <dur> <mem_mhz>`.
- **Lazy-load ONLY for Task 1:** `scripts/sen6-test-gpu-cpu-cap.sh`, `docs/2026-12-18_qwen38-thermal-operating-points.md`, `docs/2026-12-23_benchmark_nemochonk-ultra-vs-compact.md` (HTML: `reports/2026-12-23_nemochonk-ultra-vs-compact-report.html`).

### Task 2 (After Task 1) — Port `.strata`/`ncx` Prefill Speedups to `Strata-track-a` (`UD-Q4_K_XL`)
- **Goal:** Lift `UD-Q4_K_XL` 4K prefill from `~355–400 tok/s` toward `ncx`'s `785–919 tok/s` without losing any of its `38.8 t/s` sampled decode or `529` VRAM slots.
- **Root-cause levers to investigate:**
  1. **Elastic hot-pool borrowing (`pp-pool`) + double-buffered staging ring:** `ncx` temporarily evicts `80–130` hot slots during prefill to expand staging (`~103` slots in 2 halves), hitting `11.6–12.0 GB/s` PCIe H2D, then restores in `0–1 ms`.
  2. **Fused INT8/MXFP4 grouped prefill Tensor Core kernels** (`ncx` `grouped prefill experts (INT8 mma fused)` on `sm_89`).
- **Lazy-load ONLY for Task 2:** `~/DEV/AI/engines/Strata/engine/src/nemochonk/ncx/ncx_main.cu` (`pp-pool` / grouped prefill) and `~/DEV/AI/engines/Strata-track-a/engine/src/nemochonk/nc_engine.cu` (`STRATA_PCIE_COLD_PREFILL`).

### Task 3 (Quick Add-On) — Add Pixtral Vision (`--mmproj`) to `UD-Q4_K_XL`
- **Already supported in `Strata-track-a`!** (`nc_mmproj.hpp`, `nc_main.cpp:143,166`, `nc_http_server.hpp`, `nc_image_ids.hpp`).
- **Recipe (0 MiB permanent VRAM cost):**
  1. Download `mmproj-q8_0.gguf` or `mmproj-F16.gguf` from `unsloth/NemoChonk-Nano-95B-A7B-Preview-GGUF`.
  2. Wire optional `MMPROJ` env var into `launchers/nemochonk-nano-95b-strata-serve.sh` passing `--mmproj "$MMPROJ" --mmproj-ram 1` (keeps BF16 projector in host RAM; `529` VRAM trunk slots stay intact).
  3. Smoke-test with an OpenAI `image_url` request via Control `0.1.92` (`:8099/v1/chat/completions`).

### Watchlist (Check Only When Relevant)
- **Upstream `Niko1221/Strata` PRs (all `OPEN`, `MERGEABLE`, `check:SUCCESS`):** `#10604` (ready to post `Ultra.strata` receipts on user OK), `#10852`, `#11104`, `#11117`; fork branch `SvenMeyer:ncx-iq-avxvnni` (`+15–45.6%` on IQ/K, awaiting PR decision).
- **New Strata release (`v0.2.41+`):** Load `.agents/skills/strata-release-eval/SKILL.md` only when a new tag drops.
- **ISTA-DASLab NemoChonk GSQ-RCO GGUF:** Still unreleased (`gsqrco_released: false` as of 2026-12-23 23:57 AEDT); benchmark on `fork/ncx-iq-avxvnni` once published.
