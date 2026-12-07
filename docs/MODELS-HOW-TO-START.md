# How to start each model (tuned defaults from our benchmarks)

As of 2026-12-07. Box: RTX 4070 Laptop 8 GB + 125 GB RAM. House rules in every config: **8-bit KV**, flash attention on.
Stop any running server before starting another (one model fits on the GPU at a time).

| Model | Engine | Start | Stop | Port | Speed (decode) | Use |
|---|---|---|---|---|---|---|
| **Qwen4-35B-A3B** UD-Q4_K_XL | Strata 0.2.26 official engine | `./serve.sh qwen4-35b-a3b` | `./serve.sh qwen4-35b-a3b stop` | 8099 | 55-67 t/s | **Daily pick** (PatchEval 17/20 at high) |
| **MedGemma-2 26B-A4B** UD-Q4_K_XL | llama.cpp (Unsloth b13029-mix) | `./serve.sh medgemma2-26b-a4b` | `./serve.sh medgemma2-26b-a4b stop` | 8097 | ~33 t/s | Medical Q&A |
| **MedGemma-2 E4B** UD-Q6_K_XL | llama.cpp (Unsloth b13029-mix) | `./serve.sh medgemma2-e4b` | `./serve.sh medgemma2-e4b stop` | 8096 | 65-74 t/s text, 110-126 t/s page copy | PDF page -> Markdown (vision) |
| Qwen3.8-Flash-Next GSQ IQ3_S | Strata (`strata launch`) | see below | `strata launch --stop` | 8099 | ~20-29 t/s | Previous daily pick |
| TwIL-8B i1-Q4_K_M | llama.cpp (stock build) | `./llama-serve-twil8b.sh` | Ctrl-C / kill PID | 8080 | ~30 t/s empty ctx | Chat only (agent suite 5/8) |

Retired (tested, not worth running): Inkling-2-Mini (PatchEval 1/6), Ornith-1.5-122B (9/20, 7 t/s), Bonsai 2.

## What each start uses

**Qwen4-35B-A3B** (`qwen4-35b-strata-official-serve.sh`, called by serve.sh with `EFFORT=high`)
- 64k context, int8 KV, built-in MTP drafter with `--spec 2`, learned expert profile
- `--vram-reserve-mib 160 --pool-affinity p-cores --pool-workers 5`, `STRATA_ROUTE_TAIL_SKIP=0`
- Thinking level: `EFFORT=off|low|high` (high = default; xhigh only per request). Report: `2026-12-06_benchmark_model-pick-day.md`

**MedGemma-2 26B-A4B** (`profiles/medgemma2-26b-a4b.json`)
- 64k context, q8_0 KV, `-np 1` (the default 4 slots runs out of VRAM), all layers on GPU, **24 of 30 expert layers on CPU**
- MTP drafter from base Gemma 4 (`mtp-gemma-4-26B-A4B-it-Q8_0.gguf`), **2 tokens per step**: +15% at Studio sampling (temp 1.0, 31 vs 27 t/s; n-max 4 only ties). In Studio itself: 27.4 (n-max 4) -> 33.4 t/s (n-max 2)
- `--logit-bias 1-10` (penalise `<eos>`): stops empty replies on follow-up turns with thinking on (Studio default).
- Vision off. Without the drafter: `-ncmoe 22`, ~29 t/s. MoE cache gave nothing. Report: `2026-12-07_benchmark_medgemma2-26b-a4b.md`

**MedGemma-2 E4B** (`profiles/medgemma2-e4b.json`)
- All on GPU (7.4 GB): 32k context, q8_0 KV, vision on with **1120 image tokens per page** (default 280 misreads small text)
- E4B MTP drafter (`mtp-gemma-4-E4B-it-Q8_0.gguf`), **4 tokens per step** (on an all-GPU model 4 beats 2); 5-8 s per PDF page
- Report: `2026-12-08_benchmark_medgemma2-e4b.md`. PDF folder -> Markdown: `~/Scripts/pdf2md-vision.sh [DIR]` (starts/stops this server itself, flags pages whose numbers differ from the PDF text layer)

**Qwen3.8-Flash-Next IQ3_S** (Strata saved config `~/.local/state/strata/launch/iq3_s-64k.json`)
```bash
strata launch --model iq3_s --context 64k --vision off --access local --port 8099 --no-api-key --yes --no-tui --restart \
  --set STRATA_ROUTE_TAIL_SKIP=0 --set STRATA_ROUTE_PRIOR=1.5
```
- int8 KV, MTP `--spec 4`, SSD conversation cache off (`conversation-spill-mib 0`). Tail skip off is required for quality.

**TwIL-8B**: everything on the GPU, KV q8_0 fits 24k context.

## Unsloth Studio

- llama.cpp models: `./studio-sync.py <name>` (Studio closed) writes the same profile into Studio's per-model settings.
  Done for MedGemma-2. Then load the model in Studio as usual.
- Strata models (Qwen4, Qwen3.8): start with the commands above, then add `http://127.0.0.1:8099/v1` in
  Studio under Settings > Connections.
- Details and field mapping: `profiles/README.md`. After a new benchmark wins, update the profile and re-run studio-sync.
