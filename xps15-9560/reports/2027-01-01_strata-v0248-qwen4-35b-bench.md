# XPS 15 9560 — Strata `v0.2.48` (`q4_lite 0.1.100`) vs `v0.2.47` (`0.1.99`) Benchmark (2027-01-01)

- **Machine:** Dell XPS 15 9560 (BIOS `1.13.0`, **AC-only**, faulty `5XJ28` main battery removed) · Intel Core i7-7700HQ (4c/8t AVX2) · 31.2 GiB DDR4 (0 swap) · NVIDIA GeForce GTX 1050 Mobile **4 GiB** (`sm_61`, Pascal, PCIe Gen 3 x16 @ `13.1 GB/s`) · Samsung SSD 990 PRO 1TB NVMe · Manjaro Linux (`linux618` `6.18.68-1` LTS, `nvidia-580xx` `580.196.11`).
- **Build Verification (`v0.2.48` / `0.1.100`):** Official `strata-q4-lite-0.1.100-linux-x86_64-cuda-cuda12.tar.gz` (`BUILD.json`: `version: "0.1.100"`, `archs: "60;61;70;75;80;86;120;89"`, `cuda: "12.9"` — dropped `sm_90`, shrinking `strata` binary from `1.5 GB → 1.3 GB`) + `strata-control-0.1.100-linux-x86_64.tar.gz`. Installed cleanly at `~/DEV/AI/engines/strata-q4-lite-0.1.100-cuda12/` and `~/.local/share/strata/control/0.1.100/` (`0.1.99` and `0.1.94` kept alongside for rollback).
- **Model & Controls:** Default Hermes model **`Unsloth Dynamic v3.5 UD-IQ3_S`** (`qwen4-35b-ud-iq3s-v35-official`), `CUDA_MODULE_LOADING=LAZY`, `--vram-reserve-mib 48`, DFlash-2 (`--spec 6`, `--draft-conf 0.35`), `int8` KV (auto KV-spill), `PLE_IO=direct` (NVMe), `--pool-workers 3`, `EFFORT=off`, cooled to `CPU <= 52 °C / GPU <= 46 °C / SEN2 <= 52 °C` before every arm, identical `smoke` (`17*23 → 391`) + `warmup` (96t) priming.
- **Note:** **No local workstation tests were run** (another benchmark was active on the main machine). All 4 arms ran on `xps15-9560` via [`scripts/bench-qwen4-compare.py`](../scripts/bench-qwen4-compare.py) `--v0248`.
- **Raw Artifacts:** `xps15-9560/runs/v0248-bench/summary.json` (+ engine logs and 1 Hz telemetry CSVs).

---

## 1. 4-Arm Head-to-Head (`0.1.99` vs `0.1.100`, `16K` and `64K` `int8` KV)

| Arm (`v3.5 UD-IQ3_S`, `LAZY`, `r=48`) | Slots (Free VRAM) | RAM Min Free | Boot | `p1_short_code` (79→160t) | `p2_med_code` (595→256t) | `p3_sampled` (101→256t, `T=0.7`) | Total Wall (`p1+p2+p3`) | Peak GPU / CPU / `SEN2` |
|---|---|---:|---:|---|---|---|---:|---|
| `v35-0.1.99-16k` | `473` (`174 MiB`) | `12.6 GiB` | `13.1 s` | `75.8` PP · `20.9` TG (`201.3 ms/st`, `76.7%` acc) | `150.7` PP · **`19.6` TG** (`181.5 ms/st`, `80.0%` acc) | `94.2` PP · `15.7` TG (`138.9 ms/st`, `57.9%` acc) | **`43.08 s`** | `77 / 92 / 64 °C` |
| `v35-0.1.100-16k` | `473` (`174 MiB`) | `12.5 GiB` | `14.0 s` | `72.4` PP · **`21.1` TG** (`205.3 ms/st`, `79.9%` acc) | `148.5` PP · `18.3` TG (**`176.6 ms/st`**, `72.8%` acc) | `91.4` PP · `15.7` TG (**`135.2 ms/st`**, `56.2%` acc) | `44.16 s` (`+2.5%`) | `77 / 99 / 67 °C` |
| `v35-0.1.99-64k` | `367` (`174 MiB`) | `12.0 GiB` | `13.0 s` | `76.2` PP · **`21.8` TG** (`203.7 ms/st`, `84.4%` acc) | `150.9` PP · **`20.3` TG** (`188.0 ms/st`, `83.6%` acc) | `93.7` PP · **`14.9` TG** (`135.3 ms/st`, `51.2%` acc) | **`43.22 s`** | `78 / 96 / 68 °C` |
| **`v35-0.1.100-64k` (deployed)** | `367` (`174 MiB`) | `12.0 GiB` | `13.0 s` | `73.2` PP · `20.5` TG (`210.8 ms/st`, `78.8%` acc) | **`151.5` PP** · `19.7` TG (`188.2 ms/st`, `78.9%` acc) | `90.7` PP · `14.3` TG (`144.2 ms/st`, `48.0%` acc) | `44.85 s` (`+3.8%`) | `78 / 97 / 69 °C` |

- Exact `17*23 → 391` parity, identical auto switches (`STRATA_ADAPT_LAG=2,STRATA_SIDE_MIXER=2,...,STRATA_PASCAL_DP4A=1,STRATA_DQ_FAST=1,STRATA_EXPERT_I8_KQUANTS=2`), identical auto KV-spill (`8,192/16,384` and `16,384/65,536`), identical `pcie_frac` self-calibration (`0.60 ↔ 0.65`), and **`0` EC / touchpad errors** across all 4 arms on AC-only power.

---

## 2. Key Insights

1. **No net speed gain on Pascal `sm_61` (`GTX 1050 4 GB`):** `v0.2.48`'s headline Qwen4 speedups target Blackwell `sm_120`, dual-GPU `TP=2`, AMD `RDNA`, Intel Arc `B70`, and Apple Metal — not single-GPU Pascal `sm_61`.
2. **Why `0.1.100` was `+2.5%` / `+3.8%` slower in wall time:**
   - **Short prefill (`p1` & `p3`)** was consistently `~3–4%` slower (`1,092 vs 1,043 ms` and `1,105 vs 1,072 ms` at 16K; `1,080 vs 1,037 ms` and `1,113 vs 1,078 ms` at 64K), while 595-tok prefill (`p2`) was flat (`151.5 vs 150.9 tok/s` at 64K).
   - **Draft / cache trajectory shift from `#12408`:** Upstream `#12408` (*Restore bitwise `IQ4_XS` parity in multi-column MMVQ*) directly affects `32 / 40` layers of `v3.5 UD-IQ3_S` (`16× IQ3_S/IQ4_XS` + `16× IQ4_XS/Q4_K`). Per-verify-step latency at 16K was actually **`-2.7%` faster** on `p2_med` (`176.6 vs 181.5 ms/step`) and `p3_samp` (`135.2 vs 138.9 ms/step`), and tied on `p2_med` at 64K (`188.2 vs 188.0 ms/step`), while DFlash-2 draft acceptance happened to land 3–7 pp lower on those prompts.
   - Dropping `sm_90` shrank the on-disk `strata` binary by `~200 MB` (`1.5 → 1.3 GB`), though with `CUDA_MODULE_LOADING=LAZY` GPU expert slots stayed identical (`473` @ 16K, `367` @ 64K).
3. **`16K → 64K` context is nearly free with auto KV-spill:** Raising `--max-context` `4×` (`16K → 64K`, `473 → 367` slots) cost only **`0.14 s`** total wall on `0.1.99` (`43.08 → 43.22 s`) and **`0.69 s`** on `0.1.100` (`44.16 → 44.85 s`).
4. **Deployment decision:** Promoted **`0.1.100` (`v0.2.48`)** to `serve-qwen4.sh` (keeping `0.1.99` alongside for instant rollback) because of the `#12408` `IQ4_XS` bitwise parity fix (valuable for unattended Hermes tool-calling reliability), `v0.2.48` serve/conversation-cache fixes, and `-200 MB` smaller binary, while honestly noting speed is essentially flat (`+2.5–3.8%` wall variance).
