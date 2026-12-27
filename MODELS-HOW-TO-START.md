# How to start each model (tuned defaults from our benchmarks)

As of 2026-12-27. Box: RTX 4070 Laptop 8 GB + 125 GB RAM. House rules in every config: **8-bit KV**, flash attention on.
Stop any running server before starting another (one model fits on the GPU at a time).

| Model | Engine | Start | Stop | Port | Speed (decode) | Use |
|---|---|---|---|---|---|---|
| **NemoChonk-Nano-95B** GSQ-RCO `IQ2_S` / `IQ3_XXS` / `IQ3_S` | Strata `ncx` **`v0.2.44`** (`Control 0.1.96`, `#11440` shipped) + PRs `#10604`/`#11442`/`#11446`/`#11608`/`#11636` + CPU IQ grouping + `NCX_TMAX=64` + `NCX_PP_CHUNK=8192` + `DMTP-5` | `./serve.sh nemochonk-gsq-iq2s` or `nemochonk-gsq-iq3xxs` (or `POWERCAP=1 QUANT=iq2s ./launchers/nemochonk-nano-95b-gsq-rco-serve.sh`; `iq3s` for `IQ3_S`) | `./serve.sh nemochonk-gsq-iq2s stop` | 8099 | **`IQ2_S`: `44.95 t/s`** `POWERCAP=1` (`+8.0%` vs `IQ3_XXS` `41.62`, `+13.1%` vs `IQ3_S` `39.75`, `0 s` brake; **`48.67 t/s`** stock / `52.4` peak); **`IQ3_XXS`:** `44.8 t/s` steady 34 W (`29.43 t/s` 20-task PatchEval stream) | **95B coding champion** (`128k q8_0` KV; **`IQ2_S`:** `1,838` VRAM slots, `27.86 GiB` RAM; **`IQ3_XXS`:** `1,658` slots, **PatchEval 17/20 = 85%, 0 TO**; **`IQ3_S`:** `1,499` slots, matched `7/8` with `-10.9%` tokens) |
| **Qwen4-35B-A3B** GSQ-RCO IQ3_XXS | Strata official `v0.2.44` (`q4_lite 0.1.94` + Control `0.1.96`, includes `#10852`/`#11104`/`#11117`) | `./serve.sh qwen4-35b-a3b` (add `POWERCAP=1` for sustained coding) | `./serve.sh qwen4-35b-a3b stop` | 8099 | **88.5 t/s** ABBA mean (**103.7 t/s** peak agent, `1,554–1,698` 5.3K PP, **80.8 t/s at 148k**) | **Daily pick** (256k int8 KV, `3,522` GPU slots, `0 s` brake; `QUANT=ud-q4kxl` for Unsloth) |
| **MedGemma-2 26B-A4B** UD-Q4_K_XL | llama.cpp `b13604` (CUDA 13.5) | `./serve.sh medgemma2-26b-a4b` | `./serve.sh medgemma2-26b-a4b stop` | 8097 | ~33 t/s | Medical Q&A |
| **MedGemma-2 E4B** UD-Q6_K_XL | llama.cpp `b13604` (CUDA 13.5) | `./serve.sh medgemma2-e4b` | `./serve.sh medgemma2-e4b stop` | 8096 | 65-74 t/s text, 110-126 t/s page copy | PDF page -> Markdown (vision) |
| **Qwen3.8-Flash-Next** GSQ-RCO IQ3_XXS | Strata official `v0.2.42` (`engine 0.1.94` + Control `0.1.94`) | `./serve.sh qwen38-flash-next` | `./serve.sh qwen38-flash-next stop` | 8099 | **36.4–42.1 t/s** (`42.1 t/s` 5.3K agent / `598` PP, `37.3 t/s` @ 38K, `0 s` brake) | Secondary 125B pick (**256k int8 KV**, `1,026` GPU slots, `layer-major` auto-ON at `--vram-reserve-mib 128`) |
| TwIL-8B i1-Q4_K_M | llama.cpp (stock build) | `./launchers/llama-serve-twil8b.sh` | Ctrl-C / kill PID | 8080 | ~30 t/s empty ctx | Chat only (agent suite 5/8) |

Retired (tested, not worth running): Inkling-2-Mini (PatchEval 1/6), Ornith-1.5-122B (9/20, 7 t/s), Bonsai 2.

## What each start uses

**Qwen4-35B-A3B** (`launchers/qwen4-35b-strata-official-serve.sh`, called by `serve.sh` with `QUANT=gsq-iq3xxs EFFORT=high` and 8 winning env flags)
- **Default (`QUANT=gsq-iq3xxs`)**: ISTA-DASLab `GSQ-RCO IQ3_XXS` (15.5 GB, 3.25 bpw, reusing `IQ4_NL` PLE shard 2) on official `Strata v0.2.42` (`q4_lite 0.1.94` + Control `0.1.94`), **256k context**, `int8` KV with **`--kv-resident 16384 --prefill auto`** (2.58 GiB pinned RAM), default hybrid `10w` (6P+4E) dynamic pool (`#11117` auto-disables static `L3_PF` slices), learned expert profile (**3,522 GPU expert slots**, `319 MiB` free), **DFlash2 drafter** (`--spec 6 --draft-conf 0.35`): **88.5 t/s** ABBA mean (**103.7 t/s** peak agent), `1,554–1,698 tok/s` 5.3K PP, **80.8 t/s at 148k** (`1,625 tok/s` PP, 4/4 needle recall, 0 KV overflows), `0 s` brake; PatchEval 16/20; Python PPL 3.30 vs Unsloth 3.40. Reports: [`docs/2026-12-25_handover_strata-v0242-benchmarks-and-prs.md`](docs/2026-12-25_handover_strata-v0242-benchmarks-and-prs.md) · [`docs/2026-12-23_optimization-tracks-report.md`](docs/2026-12-23_optimization-tracks-report.md) · [`docs/2026-12-17_benchmark_lossless-speed-sweep.md`](docs/2026-12-17_benchmark_lossless-speed-sweep.md)
- **Unsloth option (`QUANT=ud-q4kxl`)**: `UD-Q4_K_XL` (24 GB), 64k `int8` KV with `--kv-resident 8192 --prefill 4096` (1,612 slots, 68.4 t/s med vs 63.1 without `--kv-resident`).
- `--vram-reserve-mib 160`, `STRATA_ROUTE_TAIL_SKIP=0`, `STRATA_NATIVE_DENSE_ARENA=1`, `STRATA_CUDA_STACK_BYTES=256`, `STRATA_HC_SOA128=1`, `STRATA_GDN_PIPE_T8=1`, `STRATA_KV_STREAM_FAST=1`, `STRATA_QSA_SPLIT_ATTN=2`, `STRATA_PROMPT_ATTN_P2=3`
- Thinking level: `EFFORT=off|low|high` (high = default; xhigh only per request). Report: [`docs/2026-12-06_benchmark_model-pick-day.md`](docs/2026-12-06_benchmark_model-pick-day.md)

**MedGemma-2 26B-A4B** (`profiles/medgemma2-26b-a4b.json`)
- 64k context, q8_0 KV, `-np 1` (the default 4 slots runs out of VRAM), all layers on GPU, **24 of 30 expert layers on CPU**
- MTP drafter from base Gemma 4 (`mtp-gemma-4-26B-A4B-it-Q8_0.gguf`), **2 tokens per step**: +15% at Studio sampling (temp 1.0, 31 vs 27 t/s; n-max 4 only ties). In Studio itself: 27.4 (n-max 4) -> 33.4 t/s (n-max 2)
- `--logit-bias 1-10` (penalise `<eos>`): stops empty replies on follow-up turns with thinking on (Studio default).
- Vision off. Without the drafter: `-ncmoe 22`, ~29 t/s. MoE cache gave nothing. Report: `2026-12-07_benchmark_medgemma2-26b-a4b.md`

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
