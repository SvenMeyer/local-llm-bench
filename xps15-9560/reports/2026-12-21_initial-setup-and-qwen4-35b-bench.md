# XPS 15 9560 Initial Setup & Qwen4-35B-A3B Strata Benchmarks (2026-12-21)

*Machine: Dell XPS 15 9560 · Intel i7-7700HQ (4c/8t AVX2) · 31 GiB DDR4 (0 swap) · NVIDIA GTX 1050 Mobile 4 GiB (`sm_61`, PCIe Gen 3 x16) · Samsung SSD 990 PRO 1TB NVMe · Manjaro Linux (kernel 7.3.9, KDE Plasma Wayland + SDDM, driver `580.196.11`).*

---

## 1. Intel-Only GUI Isolation & Idle VRAM Comparison

Before isolation, both SDDM's `/usr/lib/Xorg` and `kwin_wayland` were attached to the GTX 1050. Because NVIDIA enumerated as `/dev/dri/card0` and Intel HD 630 as `/dev/dri/card1` on `xps15-9560`, we installed:
- `/etc/udev/rules.d/99-intel-igpu.rules` → stable `/dev/dri/intel-igpu -> card1` symlink matching vendor `0x8086`.
- `/etc/X11/xorg.conf.d/20-intel-display-only.conf` → `AutoAddGPU false`, Intel `modesetting` on `PCI:0:2:0`.
- `~/.config/plasma-workspace/env/10-intel-graphics-only.sh` & `~/.zprofile` → `KWIN_DRM_DEVICES=/dev/dri/intel-igpu` (with `by-path/pci-0000:00:02.0-card` fallback), `DRI_PRIME=0`, `__NV_PRIME_RENDER_OFFLOAD=0`, `VK_LOADER_DRIVERS_DISABLE="*nvidia*"`.

**Post-isolation idle `FB Memory Usage` (`nvidia-smi -q -d MEMORY`):**
- **GTX 1050 (`xps15-9560`, Pascal, driver 580.196.11):** `Reserved 62 MiB` + `Used 10 MiB` (`kwin_wayland` 7 MiB) = `72 MiB` (`4,025 MiB` free). Xorg completely removed from GPU.
- **RTX 4070 (primary laptop, Ada, driver 620.85.02):** `Reserved 329 MiB` (Ada GSP RISC-V firmware) + `Used 38 MiB` (`kwin_wayland` 10 MiB) = `367 MiB`.

---

## 2. CUDA 13.5 Removal & Strata CUDA 12 Engine

Manjaro's `cuda 13.5.1-1` / `cudnn` packages were removed (`sudo pacman -Rns cuda cudnn`) and `/opt/cuda` exports cleaned from `~/.zshrc` because:
1. CUDA 13.x removed Pascal (`sm_61`) support in `nvcc` (`--list-gpu-arch` starts at `compute_75`).
2. Driver `580.196.11` caps at CUDA 13.0 runtime.

Deployed Strata's official prebuilt CUDA 12.9 `q4_lite` release (`strata-q4-lite-0.1.84-linux-x86_64-cuda-cuda12.tar.gz` from `v0.2.34`, compiled with `-DSTRATA_EXPERIMENTAL_SM60=ON`, bundled `libcudart.so.12` / `libcublas.so.12`) plus Strata Terminal `0.1.77`.

Startup probes confirmed:
- **Free VRAM after CUDA context (`STRATA_CUDA_STACK_BYTES=256`):** `3,920.8 MiB` (only ~175 MiB CUDA context overhead).
- **PCIe H2D bandwidth:** **`13.1 GB/s`** (Gen 3 x16 — nearly 4× faster than the primary XPS 15 9530's throttled 3.4 GB/s link).
- **CPU miss pool (3 workers + host thread, AVX2):** **`21.3 GB/s`** (`98 µs` per missed expert on `UD-Q4_K_XL`).
- **NVMe PLE direct read probe (Samsung 990 PRO):** **`125,676 rows/s`** (~8 µs/row).

---

## 3. Benchmark Results (`Qwen4-35B-A3B`, 16k `int8` KV, `--prefill 512`, `--vram-reserve-mib 160`, `--pool-workers 3`, `STRATA_NATIVE_DENSE_ARENA=1`, `STRATA_HC_Q8=0`)

Test prompts: (1) `17*23` exact check (`→ 391`, passed on all arms); (2) 160-token greedy (`temperature=0`, `EFFORT=off`) Python `merge_sorted_lists` + complexity explanation.

| Run | Quant | Drafter | PLE I/O | Decode (160 tok) | Prompt (43 tok) | Draft Acc | VRAM Used / Free | GPU Slots (Hit + PCIe) | RAM Avail |
|---|---|---|---|---:|---:|---:|---|---|---:|
| 1 | `UD-Q4_K_XL` | None (`--spec 2`) | `direct` | **15.4 tok/s** | 29.6 tok/s | 2/13 (suffix) | 3,800 / 234 MiB | 266 (32.2% + 17.8%) | 7.5 GiB |
| 2 | `GSQ-RCO-IQ3_XXS` | DFlash2 (`--spec 6`) | `ram` (unlocked) | **19.1 tok/s** | 26.9 tok/s | 122/161 (75.8%) | 3,728 / 306 MiB | 377 (41.7% + 42.2%) | ~15 GiB* |
| 3 | `GSQ-RCO-IQ3_XXS` | DFlash2 (`--spec 6`) | `ram` (`mlock`) | **19.8 tok/s** | 27.1 tok/s | 122/162 (75.3%) | 3,728 / 306 MiB | 377 (41.1% + 41.7%) | 4.9 GiB |
| 4 | **`GSQ-RCO-IQ3_XXS`** | **DFlash2 (`--spec 6`)** | **`direct` (NVMe)** | **21.9 tok/s** | **26.5 tok/s** | **125/144 (86.8%)** | **3,728 / 306 MiB** | **377 (39.5% + 40.4%)** | **15.0 GiB** |

### Key Takeaways
1. **`GSQ-RCO-IQ3_XXS` + DFlash2 fits comfortably inside 4 GB VRAM** (`306 MiB` free headroom) because its dense weights take `1,712 MiB` (`812 MiB` pack + `900 MiB` native dense) vs `UD-Q4_K_XL`'s `2,196 MiB` (`772 + 1,424 MiB`), leaving room for both DFlash2 (`409 MiB`) and 377 GPU expert slots (`1.35 MB/slot`).
2. **80–84% of routed experts execute on the GTX 1050** (~40% resident cache hits + ~41% streamed over PCIe Gen 3 x16 at 13.1 GB/s), keeping the 4-core i7-7700HQ lightly loaded.
3. **`PLE_IO=direct` is the clear default on this machine:** zero speed penalty vs `PLE_IO=ram` (21.9 vs 19.8 tok/s, faster 23 s startup, read-only so zero SSD wear) while freeing **+10 GiB RAM** (`15.0 GiB` available vs `4.9 GiB`).

---

## 4. Crash & Thermal Telemetry

Because XPS 15 9560 units are prone to VRM overheating / sudden power-off under sustained combined load:
- `systemd-journald` configured with `Storage=persistent` and `SyncIntervalSec=5s` (`/etc/systemd/journald.conf.d/10-crash-sync.conf`).
- `telemetry-logger.py` auto-starts with `serve-qwen4.sh` and `os.fsync()`s a 1 Hz CSV (`runs/telemetry-*.csv`) tracking GPU temp/clock/pstate/VRAM, CPU avg/min MHz, `fan1/2` RPM, `AC` online, `BAT0` voltage/current/watts, `ram_avail_mib`, thermal zones (`x86_pkg_temp`, `B0D4`, `pch_skylake`, `SEN2/3/4`, `TMEM`, `GEN1/2`), and `dell_t1..t9`.
- Observed peak during short 160-tok inference: GPU `58 °C` @ `1721–1733 MHz` (`P0`, 100% util), CPU `71 °C` @ `3.4 GHz`, VRM/ambient `SEN2–4` `36–40 °C`, fans `2500 RPM`, AC online with battery charging (`+11 W`).
