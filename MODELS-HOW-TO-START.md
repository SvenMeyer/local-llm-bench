# How to start each model (tuned defaults from our benchmarks)

As of 2026-12-27. Box: RTX 4070 Laptop 8 GB + 125 GB RAM. House rules in every config: **8-bit KV**, flash attention on.
Stop any running server before starting another (one model fits on the GPU at a time).

| Model | Engine | Start | Stop | Port | Speed (decode) | Use |
|---|---|---|---|---|---|---|
| **NemoChonk-Nano-95B** GSQ-RCO **`IQ3_S` (default)** / `IQ3_XXS` / `IQ2_S` | Strata `ncx` **`v0.2.44`** (`Control 0.1.96`, `#11440` shipped) + PRs `#10604`/`#11442`/`#11446`/`#11608`/`#11636` + CPU IQ grouping + `NCX_TMAX=64` + `NCX_PP_CHUNK=8192` + `DMTP-5` | `./serve.sh nemochonk-gsq-iq3s` (default) or `POWERCAP=1 ./launchers/nemochonk-nano-95b-gsq-rco-serve.sh` (`QUANT=iq3xxs` or `iq2s` for faster raw tok/s) | `./serve.sh nemochonk-gsq-iq3s stop` | 8099 | **`IQ3_S`: `39.75 t/s`** `POWERCAP=1` (`47.0` stock, `-10.9%` tokens vs `XXS`); **`IQ3_XXS`: `41.62 t/s`** (`29.43 t/s` 20-task PatchEval); **`IQ2_S`: `44.95 t/s`** (`48.67` stock / `52.4` peak) | **95B coding champion** (`128k q8_0` KV; **`IQ3_S` default:** OpenEvals `74.6` / TB 2.1 `86.4`, ISTA `99.9%`, `1,499` VRAM slots; **`IQ3_XXS`:** `1,658` slots, PatchEval `17/20 = 85%`; **`IQ2_S`:** `1,838` slots, `27.86 GiB` RAM) |
| **Qwen4-35B-A3B** Unsloth v3.5 **`UD-IQ3_S`** | Strata official `v0.2.44` (`q4_lite 0.1.94` + Control `0.1.96`, `CUDA_MODULE_LOADING=LAZY`, `--vram-reserve-mib 256`) | `./serve.sh qwen4-35b-a3b` (add `POWERCAP=1` for sustained coding) | `./serve.sh qwen4-35b-a3b stop` | 8099 | **90.9 t/s** ABBA mean (**131.5 t/s** peak agent, `1,826` 5.3K PP, **77.1 t/s @ 96–136k** PatchEval) | **Daily pick** (256k int8 KV, `2,828` GPU slots, `305 MiB` `vfree_min`, `96.1%` 5-bench recovery / `0.0181` KLD, `0 s` brake) |
| **MedGemma-2 26B-A4B** UD-Q4_K_XL | PolyStrata `strata-poly` (`SvenMeyer/PolyStrata`, `sm_89` native, `--vram-pool`, `--leviathan`, elastic GPU `strata-vision`) | `./serve.sh medgemma2-26b-a4b` | `./serve.sh medgemma2-26b-a4b stop` | 8097 | **53.5 t/s** Studio `temp=1.0` (**57.0–58.3 t/s** greedy, **1,196 t/s** 11k PP, **72.7 t/s** vision) | Medical Q&A, 64k clinical research & multimodal lab/image analysis (`1.70–1.79×` decode & `2.45×` PP vs `llama.cpp`, `0 s` brake; `llama.cpp` fallback: `./serve.sh medgemma2-26b-a4b-llamacpp`) |
| **MedGemma-2 E4B** UD-Q6_K_XL | llama.cpp `b13604` (CUDA 13.5) | `./serve.sh medgemma2-e4b` | `./serve.sh medgemma2-e4b stop` | 8096 | 65-74 t/s text, 110-126 t/s page copy | PDF page -> Markdown (vision) |
| **Qwen3.8-Flash-Next** GSQ-RCO IQ3_XXS | Strata official `v0.2.42` (`engine 0.1.94` + Control `0.1.94`) | `./serve.sh qwen38-flash-next` | `./serve.sh qwen38-flash-next stop` | 8099 | **36.4–42.1 t/s** (`42.1 t/s` 5.3K agent / `598` PP, `37.3 t/s` @ 38K, `0 s` brake) | Secondary 125B pick (**256k int8 KV**, `1,026` GPU slots, `layer-major` auto-ON at `--vram-reserve-mib 128`) |
| TwIL-8B i1-Q4_K_M | llama.cpp (stock build) | `./launchers/llama-serve-twil8b.sh` | Ctrl-C / kill PID | 8080 | ~30 t/s empty ctx | Chat only (agent suite 5/8) |

Retired (tested, not worth running): Inkling-2-Mini (PatchEval 1/6), Ornith-1.5-122B (9/20, 7 t/s), Bonsai 2.

## What each start uses

**Qwen4-35B-A3B** (`launchers/qwen4-35b-strata-official-serve.sh`, called by `serve.sh` with `QUANT=ud-iq3s EFFORT=high`, `CUDA_MODULE_LOADING=LAZY`, and 8 winning env flags)
- **Default (`QUANT=ud-iq3s`)**: Unsloth Dynamic v3.5 **`UD-IQ3_S`** (`18.4 GB` Shard 1 + shared `11.5 GB` `IQ4_NL` PLE Shard 2) on official `Strata v0.2.44` (`q4_lite 0.1.94` + Control `0.1.96`), **256k context**, `int8` KV with **`--kv-resident 16384 --prefill auto`**, **`CUDA_MODULE_LOADING=LAZY` + `--vram-reserve-mib 256`**, default hybrid `10w` (6P+4E) dynamic pool (`#11117`), learned expert profile (**2,828 GPU expert slots**, `305 MiB` `vfree_min`, `9.0 s` cold boot), **DFlash2 drafter** (`--spec 6 --draft-conf 0.35`): **90.9 t/s** ABBA mean (`84.2 t/s` steady `32 W`, **131.5 t/s** peak agent), `1,826 tok/s` 5.3K PP, 63K stress `46.2 s` (`1,874→1,652` PP, `81.0→73.5` TG, `0` overflows, `0 s` brake), PatchEval `t04` PASS in `25.2m` (`73.7 t/s` stream / `77.5` eng, **`77.1 t/s` @ 96–136k ctx**), Unsloth 5-bench recovery **`96.1%`** / `0.0181` KLD (`+2.9 pp` & `2×` lower KLD vs `GSQ-RCO IQ3_XXS`). Reports: [`docs/2026-12-29_benchmark_qwen4-unsloth-v35-udq4kxl-udiq3s.md`](docs/2026-12-29_benchmark_qwen4-unsloth-v35-udq4kxl-udiq3s.md) · [`docs/2026-12-25_handover_strata-v0242-benchmarks-and-prs.md`](docs/2026-12-25_handover_strata-v0242-benchmarks-and-prs.md)
- `CUDA_MODULE_LOADING=LAZY`, `--vram-reserve-mib 256`, `STRATA_ROUTE_TAIL_SKIP=0`, `STRATA_NATIVE_DENSE_ARENA=1`, `STRATA_CUDA_STACK_BYTES=256`, `STRATA_HC_SOA128=1`, `STRATA_GDN_PIPE_T8=1`, `STRATA_KV_STREAM_FAST=1`, `STRATA_QSA_SPLIT_ATTN=2`, `STRATA_PROMPT_ATTN_P2=3`
- Thinking level: `EFFORT=off|low|high` (high = default; xhigh only per request). Report: [`docs/2026-12-06_benchmark_model-pick-day.md`](docs/2026-12-06_benchmark_model-pick-day.md)

**MedGemma-2 26B-A4B** (`launchers/medgemma2-26b-polystrata-serve.sh`, called by `./serve.sh medgemma2-26b-a4b`)
- Native `SvenMeyer/PolyStrata` (`feat/medgemma2-default-logit-bias`, `sm_89` + AVX-VNNI, zero `ggml`), **64k `int8` KV**, `--vram-reserve-mib 256 --vram-pool`, learned medical `--expert-profile` (~1,037 GPU expert slots, `2.2 s` load), base Gemma 4 MTP drafter (`--mtp-window 4 --leviathan`), server default `sampling.logit_bias: {"1": -10}` (`0/12` empty follow-ups), and **elastic GPU vision** (`VISION=1`, `VISION_TOKENS=560`, `0 MiB` idle VRAM; `VISION=0` disables).
- Verified 2-pass cooled ABBA vs `llama.cpp b13604`: **57.0–58.3 t/s** greedy (**1.74×**), **53.5 t/s** Studio `temp=1.0` thinking ON (**1.79×**), **1,196 t/s** 11k PP (**2.44×**), **43.0 t/s @ 28k** & **29.4–33.0 t/s @ 55k** (`8/8` recall, `0 s` brake), **72.7 t/s** vision (`11/11` lab OCR). Report: [`docs/2027-01-02_benchmark_medgemma2-26b-polystrata.md`](docs/2027-01-02_benchmark_medgemma2-26b-polystrata.md).
- Connect Unsloth Studio via *Settings → Connections → `http://127.0.0.1:8097/v1`*. Legacy `llama.cpp` fallback preserved as `./serve.sh medgemma2-26b-a4b-llamacpp` (`profiles/medgemma2-26b-a4b-llamacpp.json`).

**MedGemma-2 E4B** (`profiles/medgemma2-e4b.json`)
- All on GPU (7.4 GB): 32k context, q8_0 KV, vision on with **1120 image tokens per page** (default 280 misreads small text)
- E4B MTP drafter (`mtp-gemma-4-E4B-it-Q8_0.gguf`), **4 tokens per step** (on an all-GPU model 4 beats 2); 5-8 s per PDF page
- Report: `2026-12-08_benchmark_medgemma2-e4b.md`. PDF folder -> Markdown: `~/Scripts/pdf2md-vision.sh [DIR]` (starts/stops this server itself, flags pages whose numbers differ from the PDF text layer)

**Qwen3.8-Flash-Next GSQ-RCO IQ3_XXS** (`launchers/qwen38-flash-next-strata-serve.sh`, called by `./serve.sh qwen38-flash-next`)
- Native Strata `v0.2.32` (`flash_next`, `~/DEV/AI/engines/Strata/build-fn-native/strata`), **256k `int8` KV**, workload-learned expert profile (`expert-profile-learned-snap.bin` + `--expert-profile-save`), DFlash2 (`--spec 6 --draft-conf 0.5`), `--kv-resident 16384 --vram-reserve-mib 128 --pool-affinity p-cores --pool-workers 5`, `STRATA_ROUTE_TAIL_SKIP=0 STRATA_ROUTE_PRIOR=1.5` + the 5 winning 0-ULP env flags (**1,031 GPU expert slots**, 342 MiB post-load free, 3.09 GiB pinned RAM, **33.6 t/s** steady mean / **35.9 t/s** 5.3k agent — within `0.3 t/s` of 64k — **0 KV overflows through 159.5k** with 4/4 needle recall and 94.0–96.2% KV VRAM hit, **8/8** agent suite with 0 bad calls). Override `CTX=131072` (`1,172` slots, `80.3%` hit, `597.5` PP), `CTX=65536 KV_RES=8192` (`1,303` slots, `84.0%` hit, `608.7` PP), or test `--vram-reserve-mib 208` (`983` slots, `422 MiB` free, unlocks `layer-major` 4k super-chunk prefill: `-3 °C SEN6`, **`41.4–46.7 t/s`** decode @ 42–159.5k — next PatchEval promotion candidate). Report: [`docs/2026-12-17_benchmark_lossless-speed-sweep.md`](docs/2026-12-17_benchmark_lossless-speed-sweep.md).

**TwIL-8B**: everything on the GPU, KV q8_0 fits 24k context.

## Unsloth Studio

- llama.cpp models: `./studio-sync.py <name>` (Studio closed) writes the same profile into Studio's per-model settings.
  Done for MedGemma-2. Then load the model in Studio as usual.
- Strata models (Qwen4, Qwen3.8): start with the commands above, then add `http://127.0.0.1:8099/v1` in
  Studio under Settings > Connections.
- Details and field mapping: `profiles/README.md`. After a new benchmark wins, update the profile and re-run studio-sync.
