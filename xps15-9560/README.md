# Dell XPS 15 9560 (`xps15-9560`) — Settings & Benchmarks

Dedicated configuration, launchers, telemetry scripts, and benchmark reports for the secondary remote machine `xps15-9560`.

## Hardware & OS

| Component | Spec |
|---|---|
| **Model** | Dell XPS 15 9560 (BIOS 1.13.0) |
| **CPU** | Intel Core i7-7700HQ (4c/8t, AVX2 + FMA + F16C, no AVX-VNNI/AVX-512) |
| **RAM** | 31 GiB DDR4 (0 swap) |
| **iGPU (Display)** | Intel HD Graphics 630 (`00:02.0`, `0x8086:0x591b`) |
| **dGPU (Inference)** | NVIDIA GeForce GTX 1050 Mobile **4 GiB** (`01:00.0`, Pascal `sm_61`, PCIe Gen 3 x16 @ **13.1 GB/s** H2D) |
| **Storage** | Samsung SSD 990 PRO 1TB NVMe (`~125,676 rows/s` PLE direct read) |
| **OS / Driver** | Manjaro Linux (kernel 7.3.9), KDE Plasma Wayland + SDDM, `nvidia-580xx` **`580.196.11`** (CUDA UMD 13.0 max) |

## Directory Layout

- `config/` — Exact system & user configuration files deployed on `xps15-9560`:
  - `99-intel-igpu.rules` → `/etc/udev/rules.d/99-intel-igpu.rules` (stable `/dev/dri/intel-igpu` symlink; Intel enumerates as `card1`, NVIDIA as `card0`)
  - `20-intel-display-only.conf` → `/etc/X11/xorg.conf.d/20-intel-display-only.conf` (keeps SDDM Xorg off GTX 1050)
  - `10-intel-graphics-only.sh` → `~/.config/plasma-workspace/env/10-intel-graphics-only.sh` & `~/.zprofile` (pins KWin/Vulkan/OpenGL desktop apps to Intel iGPU)
  - `10-crash-sync.conf` → `/etc/systemd/journald.conf.d/10-crash-sync.conf` (persistent journald, 5 s disk flush for sudden power-off diagnostics)
  - `99-strata-memlock.conf` → `/etc/security/limits.d/99-strata-memlock.conf` (`ulimit -l unlimited` so Strata can optionally pin PLE in RAM)
- `launchers/serve-qwen4.sh` — Deployed at `xps15-9560:~/DEV/AI/serve-qwen4.sh` (`start` / `stop` / `status`)
- `launchers/serve-lfm3.sh` — Deployed at `xps15-9560:~/DEV/AI/serve-lfm3.sh` (`start` / `stop` / `status`, `llama.cpp` `b13565` CUDA 12.8 on port `8098`)
- `scripts/telemetry-logger.py` — Deployed at `xps15-9560:~/DEV/AI/telemetry-logger.py` (1 Hz `fsync`'d CSV thermal/power/clock logger)
- `reports/` — Benchmark & tuning reports for this machine
- `runs/` — Raw engine logs and telemetry CSVs pulled from `xps15-9560:~/DEV/AI/runs/` (gitignored)

## Engine & CUDA Notes (Pascal `sm_61`)

- **Do not install Arch/Manjaro's `cuda 13.5` package** on `xps15-9560`: CUDA 13 dropped `sm_61` compilation, and driver `580.196.11` caps at CUDA 13.0 runtime.
- **Strata (Qwen4-35B-A3B):** Official prebuilt **CUDA 12.9 `q4_lite` Linux release** (`strata-q4-lite-0.1.100-linux-x86_64-cuda-cuda12.tar.gz` from `v0.2.48`, built for `sm_60;sm_61;sm_70;sm_75;sm_80;sm_86;sm_120;sm_89` with bundled `libcudart.so.12` / `libcublas.so.12`, `~200 MB` smaller than `0.1.99` after dropping `sm_90`), installed at `~/DEV/AI/engines/strata-q4-lite-0.1.100-cuda12/` alongside Strata Control `0.1.100` at `~/.local/share/strata/control/0.1.100/` (previous `0.1.99`, `0.1.94` & `0.1.84` kept alongside for rollback).
- **`llama.cpp` (LFM3-1.7B):** Official prebuilt **`b13565` CUDA 12.8 Linux release** at `~/DEV/AI/engines/llama-b13565-cuda12.8/` (reusing Strata's bundled CUDA 12.9 runtime `.so` libs via `LD_LIBRARY_PATH`; Vulkan fallback also installed at `~/DEV/AI/engines/llama-b13565-vulkan/`).

## Quick Usage (on `xps15-9560`)

```bash
# Qwen4-35B-A3B (Strata 0.1.100, port 8099): Unsloth v3.5 UD-IQ3_S (default) + DFlash2 + 64k int8 KV + LAZY + PLE_IO=direct + 1Hz telemetry
~/DEV/AI/serve-qwen4.sh start
~/DEV/AI/serve-qwen4.sh status
~/DEV/AI/serve-qwen4.sh stop

# Hermes Agent v1.1.2 (wired to Strata http://127.0.0.1:8099/v1, 64K ctx)
hermes                                         # interactive REPL/TUI
hermes chat -q "Your background task"          # single-shot agent run

# LFM3-1.7B / LFM3-VL-2B (llama.cpp CUDA 12.8, port 8098): QAD-Q4_0 + 32K Q8_0 KV + FA on + Jinja tool calling
~/DEV/AI/serve-lfm3.sh start
VISION=1 ~/DEV/AI/serve-lfm3.sh start          # LFM3-VL-2B + Q8_0 mmproj (fits up to CTX=262144 in 3,568 MiB!)
CTX=131072 ~/DEV/AI/serve-lfm3.sh start        # text-only fits up to CTX=262144 in 3,016 MiB
~/DEV/AI/serve-lfm3.sh status
~/DEV/AI/serve-lfm3.sh stop

# Qwen4 alternatives / overrides
QUANT=gsq-iq3xxs ~/DEV/AI/serve-qwen4.sh start # Fastest (665 slots, pcie_frac=0.62, 17.2–23.4 tok/s)
QUANT=ud-q4kxl ~/DEV/AI/serve-qwen4.sh start   # Legacy Dec 8 UD-Q4_K_XL
PLE_IO=ram ~/DEV/AI/serve-qwen4.sh start
EFFORT=off CTX=32768 ~/DEV/AI/serve-qwen4.sh start
```

## Summary of Measured Results (`Qwen4-35B-A3B`, 16k `int8` KV, AC `P0`, Strata `v0.2.47` / `0.1.99`)

| Quant / Config | Drafter | `LAZY` / `pcie_frac` | Short Code / Med Code / Sampled TG | 595-tok PP | GPU Slots (Free VRAM) | RAM Free |
|---|---|---|---:|---:|---|---:|
| **`v3.5 UD-IQ3_S` (default, 96.1% rec)** | **DFlash2** | **`LAZY` / `auto (0.55)`** | **`23.9` / `19.5` / `16.1` tok/s** | **`159.1` tok/s** | **`473` slots (`174 MiB`)** | **`13.0 GiB`** |
| `GSQ-RCO-IQ3_XXS` (`93.2%` rec) | DFlash2 | `LAZY` / `0.62` | `23.4` / `21.0` / `17.2` tok/s | `151.8` tok/s | `665` slots (`176 MiB`) | `15.5 GiB` |
| *`GSQ-RCO-IQ3_XXS` (stock `0.1.99`)* | *DFlash2* | *`EAGER` / `1.00`* | *`19.8` / `16.9` / `12.8` tok/s* | *`156.6` tok/s* | *`408` slots (`292 MiB`)* | *`14.7 GiB`* |
| *`UD-Q4_K_XL` (Dec 21, `0.1.84`)* | *None* | *`EAGER` / auto* | *`15.4` tok/s* | *—* | *`266` slots (`234 MiB`)* | *`7.5 GiB`* |

See [`reports/2026-12-21_initial-setup-and-qwen4-35b-bench.md`](reports/2026-12-21_initial-setup-and-qwen4-35b-bench.md) for the initial AC-powered baseline, [`reports/2026-12-25_strata-v0242-qwen4-35b-bench.md`](reports/2026-12-25_strata-v0242-qwen4-35b-bench.md) for the `v0.2.42` (`0.1.94` vs `0.1.84`, EC-clamped) benchmark, [`reports/2026-12-31_strata-v0247-ac-qwen4-35b-bench.md`](reports/2026-12-31_strata-v0247-ac-qwen4-35b-bench.md) for the unthrottled AC `P0` `v0.2.47` (`0.1.99`) tuning & `LAZY` + `v3.5 UD-IQ3_S` head-to-head benchmark, and [`reports/2027-01-01_strata-v0248-qwen4-35b-bench.md`](reports/2027-01-01_strata-v0248-qwen4-35b-bench.md) for the AC-only `v0.2.48` (`0.1.100` vs `0.1.99`, `16K` & `64K`) check (`IQ4_XS` `#12408` parity fix, flat Pascal speed, `0` EC errors).

## Summary of Measured Results (`LFM3-1.7B` `QAD-Q4_0`, `llama.cpp` `b13565`, `Q8_0` KV, FA on)

| Backend / Depth | `pp512` | `pp2048` | `tg128` | Server VRAM (`-c`) |
|---|---:|---:|---:|---|
| **CUDA 12.8 (`d=0`)** | **1,103.5 tok/s** | **1,036.1 tok/s** | **60.2 tok/s** | 1,364 MiB @ 32K · 2,072 MiB @ 128K · **3,016 MiB @ 256K** |
| CUDA 12.8 (`d=4,096`) | 823.3 tok/s | — | 54.9 tok/s | 2,671 MiB free @ 32K |
| CUDA 12.8 (`d=16,384`) | 489.9 tok/s | — | 44.5 tok/s | 1,963 MiB free @ 128K |
| CUDA 12.8 (`d=32,768`) | 315.2 tok/s | — | 35.5 tok/s | 1,019 MiB free @ 256K |
| Vulkan (`d=0`) | 450.1 tok/s | 438.4 tok/s | 56.9 tok/s | — |

See [`reports/2026-12-21_lfm3-1.7b-bench.md`](reports/2026-12-21_lfm3-1.7b-bench.md) for full details and tool-calling smoke tests.

## Hermes Agent Setup (on `xps15-9560`)

- **Version:** Hermes Agent `v1.1.2` (`stable`, `~/.hermes/hermes-agent`, `~/.local/bin/hermes`), installed `--skip-browser --skip-computer-use --no-gateway-service`.
- **Config (`~/.hermes/config.yaml` + `~/.hermes/.env`):**
  - `model.provider: custom`
  - `model.base_url: http://127.0.0.1:8099/v1`
  - `model.default: qwen4-35b-a3b-ud-iq3s-v35-strata`
  - `model.context_length: 65536` *(Hermes enforces a `>= 64,000`-token minimum context window; `serve-qwen4.sh` defaults to `CTX=65536` with Strata auto KV-spill to pinned RAM).*
  - `OPENAI_API_KEY=strata-local` in `~/.hermes/.env` (Strata serves `--no-api-key`).
- **Verified live (2027-01-01, AC-only):** Cold 10,787-token Hermes prompt prefilled at **`155.8 tok/s`**, executed terminal tool calls cleanly, and reused `10,856 / 10,903` prompt tokens (`99.6%` prefix hit) on turn 2 at **`21.6 tok/s`** decode (`60/68` DFlash-2 draft acceptance), `0` EC errors.

## Open Tasks (`xps15-9560`)

*(Full handover & diagnostic timeline: [`reports/2026-12-25_handover_v0242-and-ec-diagnostics.md`](reports/2026-12-25_handover_v0242-and-ec-diagnostics.md).)*

- **Hardware resolved (2027-01-01):** Faulty replacement `DELL 5XJ28` main battery (which tripped BMS to `0 W` / `10.75 V`, fired phantom `Power key` events, and caused hard power-offs under load) has been **physically removed**. Running **AC-only** restored full `3.80 GHz` CPU turbo, `0` EC errors, and stable sustained 10.8K-token Hermes + Strata execution. Remaining hardware maintenance: swap the dead `ML1220` 2-pin CMOS coin cell when convenient.
- **Software follow-ups:** GRUB fix (`systemd.tpm2_wait=0` + `GRUB_SAVEDEFAULT=true`) applied on 2026-12-31. Remaining optional cleanups: disable KDE AC idle auto-suspend if running unattended Hermes jobs; mirror `/etc/udev/rules.d/99-xps9560-touchpad-pm.rules` & `/usr/lib/systemd/system-sleep/99-xps9560-touchpad.sh` into `xps15-9560/config/`; optional RAPL `PL1` cap (`25 W`) sweep to keep sustained CPU temps below `90 °C`.
