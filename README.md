# local-llm-bench

Can a laptop with an **8 GB GPU** run frontier open-weight MoE coding models fast enough to fix real bugs?
This repository holds our measurements, launchers, profiles, and reproducible benchmarks on a **Dell XPS 15 9530**
(Intel i7-13700H AVX-VNNI, NVIDIA RTX 4070 Laptop **8 GB**, 125 GB RAM, Manjaro Linux) across **Qwen4-35B-A3B**,
**Qwen3.8-Flash-Next (125B)**, **MedGemma-2**, and hosted baselines on real coding-agent work.

Everything is open source: the models, the engines ([Strata](https://github.com/Niko1221/Strata),
[llama.cpp](https://github.com/ggml-org/llama.cpp), Unsloth's llama.cpp fork), the coding agent
([pi](https://github.com/earendil-works/pi)), and the benchmark ([BenchKit](https://github.com/DogukanUrker/BenchKit)
PatchEval).

## Latest Highlight (2026-12-17): Overnight Lossless Sweep — 80.1 tok/s at 63k / 70.0 tok/s at 159k (Qwen4) & 256k Context / `r208` Discovery (Qwen3.8-125B) on 8 GB VRAM

- **2026-12-17 Interactive HTML Report (GitHub Pages):**
  [Overnight Lossless Speed Sweep — Qwen4-35B & Qwen3.8-125B (2026-12-17)](https://svenmeyer.github.io/local-llm-bench/reports/2026-12-17_lossless-speed-sweep-report.html)
  · [Markdown Report](docs/2026-12-17_benchmark_lossless-speed-sweep.md) · [Next-Session Handover](docs/2026-12-17_handover_agent-optimization.md) · [All Reports Index](https://svenmeyer.github.io/local-llm-bench/)
- **2026-12-17 Summary:** promoted **`STRATA_QSA_SPLIT_ATTN=2` + `STRATA_PROMPT_ATTN_P2=3`** on Qwen4-35B-A3B (`+6.4%` 10–63k decode → **`80.1 tok/s` at 63k**, **`70.0 tok/s` at 159k** with 4/4 recall & 0 KV overflows, **16/16** 2-seed agent suite @ **69.15 tok/s** [+6.0%], brake rate cut `16% → 10.6%`), and promoted **learned expert profile + 256k `int8` KV (`--kv-resident 16384 --draft-conf 0.5`)** on Qwen3.8-Flash-Next 125B (**1,031 GPU slots** at 256k / **1,303** at 64k, within `0.3 t/s` of 64k at steady 34.6 W, **0 KV overflows through 159.5k**, **8/8** agent suite with 0 bad calls). Tightly controlled per-turn cooldown runs further showed `--vram-reserve-mib 208` (`983` slots, `422 MiB` free) unlocks Strata's `layer-major` 4k super-chunk prefill (`-3 °C` `SEN6`, **`41.4–46.7 t/s`** decode @ 42–159.5k, `+6–17%` over `r128`) — ready for cooled PatchEval verification. Filed & posted a verified CUDA `--serve` `STRATA_UBTREE=1` fix on [Niko1221/Strata#9985](https://github.com/Niko1221/Strata/issues/9985).
- **Strata `v0.2.32` (`0.1.81`) Upgrade Report:** [`docs/2026-12-16_benchmark_strata-v0232.md`](docs/2026-12-16_benchmark_strata-v0232.md) — adding the 5 winning 0-ULP flags (`STRATA_NATIVE_DENSE_ARENA=1 STRATA_CUDA_STACK_BYTES=256 STRATA_HC_SOA128=1 STRATA_GDN_PIPE_T8=1 STRATA_KV_STREAM_FAST=1`) reclaims **+530 GPU expert slots** (`3,002 → 3,532`) at **256k `int8` KV**.
- **Interactive HTML Report (GitHub Pages):**
  [Qwen4-35B-A3B GSQ-RCO IQ3_XXS + Strata 8 GB Tuning](https://svenmeyer.github.io/local-llm-bench/reports/2026-12-12_qwen4-gsq-iq3xxs-report.html)
  · [All Reports Index](https://svenmeyer.github.io/local-llm-bench/)
- **Dec 12 Full Markdown Report:** [`docs/2026-12-12_benchmark_qwen4-gsq-iq3xxs-and-kvres-tuning.md`](docs/2026-12-12_benchmark_qwen4-gsq-iq3xxs-and-kvres-tuning.md)
- **Upstream Strata Issue:** [Niko1221/Strata#9431](https://github.com/Niko1221/Strata/issues/9431)
- **Key numbers (RTX 4070 Laptop 8 GB, 35 W steady, 128k `int8` KV):**
  - **75.3 tok/s** mean (74.2 med) on `ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS` (15.5 GB, 3.25 bpw) with native Strata `main` (`sm_89` + AVX-VNNI), DFlash2 (`--spec 6 --draft-conf 0.35`), and `--kv-resident 16384 --prefill 4096` (**3,183 GPU expert slots**, 92.5% hit rate).
  - **70.1 tok/s at 63k context** with **0 KV overflows**.
  - **PatchEval 16/20** at **69.8 tok/s** engine decode (+24.0% overall, +28.1% at 32–48k vs Unsloth `UD-Q4_K_XL`), 0 errors, 0 invalid tool calls.
  - **8/8 tool-calling agent suite** at **73.16 tok/s** in 4m 35s (thermal braking cut from 47% → 3.8%).
  - **Teacher-forced Python PPL 3.3039 vs Unsloth 3.3998 (-2.82%)**, 93.7% Top-1 / 100% Top-5 agreement (KL 0.034).

## Quick Start

- **Full setup / reinstall guide (from scratch):** [`docs/SETUP-GUIDE.md`](docs/SETUP-GUIDE.md)
- **Daily model start/stop cheatsheet:** [`MODELS-HOW-TO-START.md`](MODELS-HOW-TO-START.md)

```bash
./serve.sh qwen4-35b-a3b        # starts daily driver on http://127.0.0.1:8099/v1
./serve.sh qwen4-35b-a3b stop
```

## PatchEval Results

20 real bug fixes from 12 Python projects, graded by hidden tests; one task at a time, 30 min limit per
task, `pi` coding agent (`mcode` for one MiniMax run).

**Interactive PatchEval charts:** [`reports/patcheval-charts.html`](https://svenmeyer.github.io/local-llm-bench/reports/patcheval-charts.html)
· full local-vs-hosted report: [`reports/2026-11-02_PatchEval_Report_local-vs-hosted.md`](reports/2026-11-02_PatchEval_Report_local-vs-hosted.md)

![PatchEval pass rate vs mean time per task](reports/charts/score-vs-time.svg)

| Setup | Runs on | Score | Total time | Decode tok/s |
|---|---|---:|---:|---:|
| DeepSeek V4.1 Flash (think max) | hosted, OpenRouter (~$1 for all 20) | **17/20** | 1.5 h | 264 |
| **Qwen4-35B-A3B GSQ-RCO IQ3_XXS** (`--kv-resident 16384`, DFlash2) | laptop, Strata native `main` (128k `int8` KV) | **16/20** | 3.7 h | **69.8** (58.9 stream) |
| Qwen4-35B-A3B Unsloth UD-Q4_K_XL (DFlash2) | laptop, Strata 0.1.77 (64k `int8` KV) | **16/20** | 3.5 h | 56.3 |
| Qwen3.8-Flash-Next GSQ-RCO IQ3_XXS | laptop, Strata 0.2.7 | **15/20** | 9.1 h | 24 |
| Qwen3.8-Flash-Next GSQ-RCO IQ3_S | laptop, Strata 0.2.7 | 15/20 | 8.8 h | 18 |
| Qwen3.8-Flash-Next Unsloth UD-IQ4_XS (Oct) | laptop, Strata 0.2.7 | 14/20 | 9.5 h | 17 |
| Qwen3.8-Flash-Next Unsloth Dynamic v3.1 UD-IQ4_XS | laptop, Strata 0.2.11 | 12/20 | 9.0 h | 15 |
| Ornith-1.5 122B Unsloth UD-Q4_K_XL | laptop, llama.cpp | 10/20 | 8.9 h | 7 |
| Bonsai 2 27B (ternary) | laptop, Prism llama.cpp | 10/20 | 9.7 h | 25 |
| MiniMax M3.1 Flash (pi / mcode) | hosted, Vercel AI Gateway | 3/6 each, stopped | — | 145–182 |

Scores count one re-graded task (`pygments-2828`, flawed hidden test,
[BenchKit #89](https://github.com/DogukanUrker/BenchKit/issues/89)) as a pass for runs before the fix.

## What We Learned

- **8 GB VRAM is plenty for 35B MoE coding agents with Strata + `--kv-resident`**: keeping `int8` KV capped at 16k resident tokens on GPU frees VRAM for **3,183 expert slots** (92.5% hit rate) while still serving 128k context with zero KV overflows at 63k and 70+ tok/s.
- **GSQ-RCO `IQ3_XXS` beats Unsloth `UD-Q4_K_XL` in speed and matches quality**: +24% faster engine decode on PatchEval (69.8 vs 56.3 tok/s, +28.1% at 32–48k), lower Python perplexity (3.30 vs 3.40), and 16/20 PatchEval parity in half the VRAM footprint.
- **Locally, speed is score** for larger 125B models (7–25 tok/s hit the 30-min limit), whereas Qwen4-35B-A3B at 60–75 tok/s finishes 20 PatchEval tasks in ~3.5 hours and closes to within 1 task of hosted DeepSeek V4.1 Flash (16/20 vs 17/20).
- **Thermal braking is dominated by CPU expert misses**: pushing GPU expert hit rate from 84% → 92.5% cut laptop CPU 400 MHz firmware throttling from 47% of decode time down to 3.8%.
- **Strata's routing prior** (`STRATA_ROUTE_PRIOR` 0 / 0.5 / 1.5, DFlash2, tasks 1–6): 4/6, 4/6, 6/6 with no quality cost seen ([run data](data/runs/)).
- **Qwen keeps polishing after the fix works**: replaying 18 agent transcripts through hidden tests showed the code at the agent's first green test run already passed in 12 of 14 passes ([`archive/scripts/patcheval-replay.py`](archive/scripts/patcheval-replay.py)).

## Hardware

Laptop: Intel i7-13700H, NVIDIA RTX 4070 Laptop **8 GB** (`sm_89`, 35 W steady cap in most runs), **125 GB RAM**,
Manjaro Linux, CUDA 13.3. The NVIDIA GPU only runs inference (desktop runs on the Intel iGPU). Model weights live in
`~/.cache/huggingface/`; third-party engines (`Strata/`, `llama.cpp/`, `BenchKit/`, `datasets/`) live outside this repo
in `~/DEV/AI/engines/` (override via `ENGINES=...`).

## Repository Layout

| Path | What |
|---|---|
| [`serve.sh`](serve.sh), [`studio-sync.py`](studio-sync.py), [`MODELS-HOW-TO-START.md`](MODELS-HOW-TO-START.md) | Daily entrypoints for starting tuned local models and syncing Unsloth Studio profiles |
| [`profiles/`](profiles/) | Per-model JSON profiles (`qwen4-35b-a3b.json`, `medgemma2-*.json`) |
| [`launchers/`](launchers/) | Active server launcher scripts (`qwen4-35b-strata-official-serve.sh`, `llama-serve-*.sh`) |
| [`bench/`](bench/) | Active benchmark harnesses (`qwen4-strata-ab.sh`, `patcheval-qwen4-35b.sh`, `kvgrow_stress.py`, `strata-throttle-trace.py`, `llama-agent-eval.py`, `arms/`) |
| [`reports/`](reports/) | Interactive HTML reports (published via GitHub Pages), PatchEval report, chart generators, merged `patcheval-data.json` |
| [`docs/`](docs/) | Benchmark reports, chronological lab notebook, PatchEval runbook, engine/quant guides, [`evaluated-alternatives.md`](docs/evaluated-alternatives.md), handovers |
| [`patches/`](patches/) | BenchKit v0.2.0 diff (pi 1.10.0 / mcode harness, telemetry), llama.cpp patches, `pygments-2828` hidden-test fix |
| [`data/`](data/) | Structured benchmark outputs (`benchkit-results/`, `agent-eval/`, `runs/`, `logs/`) — raw server logs stay in gitignored `runs/` |
| [`archive/scripts/`](archive/scripts/) | Historical experiment drivers, build scripts, and one-off benchmarks preserved via `git mv` |

## Reproduce

1. Install engines outside this repo under `~/DEV/AI/engines/` (or set `ENGINES=/path/to/engines`):
   - `Strata` built natively for your GPU (`cmake -S engine -B build-q4-native`)
   - `BenchKit` v0.2.0 + [`patches/benchkit-v0.2.0-local.diff`](patches/benchkit-v0.2.0-local.diff) (includes `pi` 1.10.0 + `mcode` harness)
   - `datasets/patcheval-dataset` (`pilot-20` with [`patches/patcheval-pygments-2828-hidden-test.patch`](patches/patcheval-pygments-2828-hidden-test.patch))
2. Follow [`docs/PATCHEVAL-RUNBOOK.md`](docs/PATCHEVAL-RUNBOOK.md). Active Qwen4 runs use
   [`bench/patcheval-qwen4-35b.sh`](bench/patcheval-qwen4-35b.sh) and [`bench/qwen4-strata-ab.sh`](bench/qwen4-strata-ab.sh).
3. Regenerate PatchEval charts:
   `python3 reports/build_patcheval_data.py && python3 reports/make_patcheval_report.py && python3 reports/make_patcheval_charts.py`.

## License

Our scripts, reports, and data: MIT ([LICENSE](LICENSE)). `patches/benchkit-*` modify BenchKit (Apache-2.0); the
llama.cpp patches modify llama.cpp (MIT). Models, engines, and benchmark tasks belong to their authors.
