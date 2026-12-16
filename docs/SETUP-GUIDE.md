# Setup Guide — Qwen4-35B-A3B at ~75 tok/s on an 8 GB NVIDIA GPU

A concise, command-first guide to reproduce (or reinstall) our exact local setup:
**ISTA-DASLab `Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS`** on a natively compiled **Strata** engine with **DFlash2**, **128k `int8` KV** (`--kv-resident 16384`), and **`pi`** / **Unsloth Studio** connected on `http://127.0.0.1:8099/v1`.

Reference machine: Intel i7-13700H (6P+8E, AVX-VNNI), NVIDIA RTX 4070 Laptop **8 GB** (`sm_89`), 125 GB RAM, Arch/Manjaro Linux, CUDA 13.x.

---

## 0. Hardware & Prerequisites

**Minimum recommended:** 8 GB NVIDIA GPU (Turing `sm_75`+ or Ada `sm_89`), **≥ 32 GB system RAM** (48+ GB comfortable: ~11.3 GB experts + 11 GB PLE table + 1.3 GB pinned KV + OS), ~35 GB free disk for the `IQ3_XXS` setup, CUDA toolkit (`nvcc`), `cmake`, `ninja`, `git`, `python3`, and `hf` (`huggingface_hub[cli]`).

> **Why keep the desktop on the iGPU (if on a laptop):** Every ~300–600 MiB of desktop compositor VRAM directly steals GPU expert cache slots on an 8 GB card. Keeping the NVIDIA GPU compute-only lets Strata fill **3,183 expert slots** (`~7.5 GiB` used).

---

## 1. Directory Layout

Keep tracked scripts, third-party engines, and large weights in three separate trees so nothing ever mixes into `~/Downloads` or bloats git:

```text
~/DEV/AI/local-llm-bench/    # this repo (launchers, profiles, benchmarks, reports)
~/DEV/AI/engines/            # third-party source trees & builds (Strata, llama.cpp, BenchKit)
~/.cache/huggingface/        # all model weights, Strata packs, and DFlash2 drafters
```

```bash
mkdir -p ~/DEV/AI/engines ~/.cache/huggingface/{models,packs,dflash2}
cd ~/DEV/AI
git clone git@github.com:SvenMeyer/local-llm-bench.git
```

---

## 2. Install Strata Terminal (HTTP Server) & Build Native Strata Engine

Strata has two pieces:
1. **Strata Terminal** (`~/.local/share/strata/terminal/<ver>`): the OpenAI/Anthropic-compatible HTTP wrapper (`serve/server.py`) and bundled Python 3.12 runtime.
2. **Strata C++/CUDA Engine** (`strata`): the inference binary. Building it locally with `-DSTRATA_PORTABLE=OFF` and `-march=native` enables your CPU's AVX-VNNI / AVX2 expert kernels and targets your exact GPU architecture (`sm_89` for RTX 40-series), beating the portable release binary by ~1–2 tok/s.

### 2a. Install Strata Terminal (release binary + server wrapper)

```bash
curl -fsSL https://github.com/Niko1221/Strata/releases/latest/download/install.sh | bash
```

Check which Terminal version was installed (our launcher defaults to `0.1.77`; override with `SRV=` / `TPY=` if newer):

```bash
ls ~/.local/share/strata/terminal/
```

### 2b. Clone & build native `strata` (`q4_lite` geometry)

Adjust `-DCMAKE_CUDA_ARCHITECTURES` for your GPU (`89` = RTX 40xx Ada, `86` = RTX 30xx Ampere, `120` = RTX 50xx Blackwell):

```bash
cd ~/DEV/AI/engines
git clone https://github.com/Niko1221/Strata.git
cd Strata

cmake -S engine -B build-q4-native -G Ninja \
  -DCMAKE_BUILD_TYPE=Release \
  -DSTRATA_ENABLE_CUDA=ON \
  -DSTRATA_BUILD_TESTS=OFF \
  -DSTRATA_GEOMETRY=q4_lite \
  -DCMAKE_CUDA_ARCHITECTURES=89 \
  -DSTRATA_PORTABLE=OFF \
  -DCMAKE_CXX_FLAGS_RELEASE="-O3 -DNDEBUG -march=native"

cmake --build build-q4-native --target strata -j"$(nproc)"
```

- **Why `q4_lite`:** The Qwen4-35B-A3B (`qwen4exp`) architecture is compiled under Strata's `q4_lite` geometry target.
- **Why `-march=native` + `STRATA_PORTABLE=OFF`:** Activates AVX-VNNI / native SIMD instructions for CPU-side routed-expert cache misses.
- **Fallback:** If you don't want to compile, drop the prebuilt `strata` binary from GitHub Releases (`strata-q4-lite-*`) into `~/DEV/AI/engines/strata-official-0.1.77/strata` — the launcher falls back to it automatically if `build-q4-native/strata` is absent.

---

## 3. Download Model Weights & DFlash2 Drafter

We use **three small downloads (~28 GB total)** instead of a single 40 GB download:
1. **ISTA-DASLab `GSQ-RCO IQ3_XXS` shard 1 (~15.5 GB):** 3.25 bpw routed experts with BF16 token embeddings and code/reasoning-calibrated RCO quantization. Cuts each expert blob from ~2.30 MB (`UD-Q4_K_XL`) to **1.35 MB**, more than doubling GPU expert cache capacity (`1,319 → 3,183` slots) while actually improving Python code perplexity (`3.30` vs `3.40`).
2. **Unsloth `UD-Q4_K_XL` shard 2 (~11.5 GB):** Holds the 20B Per-Layer Embedding (PLE) table at `IQ4_NL` in RAM. Reusing this shard gives a higher-precision PLE table than `IQ3_XXS` shard 2 with zero VRAM cost (PLE lives in RAM).
3. **RadixArk `Qwen4-35B-A3B-Dflash2` (~0.8 GB source → 222 MB packed):** Speculative block drafter (~399 MiB VRAM) that adds **+47% decode speed** over running without a drafter.

```bash
# 1. ISTA-DASLab GSQ-RCO IQ3_XXS shard 1 (15.5 GB)
hf download ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF \
  Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS-00001-of-00002.gguf \
  --local-dir ~/.cache/huggingface/models/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF

# 2. Unsloth UD-Q4_K_XL shard 2 (11.5 GB IQ4_NL PLE table in RAM)
hf download unsloth/Qwen4-35B-A3B-GGUF \
  Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf \
  --local-dir ~/.cache/huggingface/models/unsloth/Qwen4-35B-A3B-GGUF

# 3. Tokenizer files (for Strata's HTTP server)
hf download Qwen/Qwen4-35B-A3B \
  tokenizer.json tokenizer_config.json vocab.json merges.txt chat_template.jinja \
  --local-dir ~/.cache/huggingface/packs/qwen4-35b-gsq-iq3xxs-official/pack/tokenizer

# 4. RadixArk DFlash2 drafter source (0.8 GB)
hf download RadixArk/Qwen4-35B-A3B-Dflash2 \
  --local-dir ~/.cache/huggingface/dflash2/src-qwen4
```

*(Optional: if you also want the `QUANT=ud-q4kxl` arm, download `Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf` (~24.7 GB) into `~/.cache/huggingface/models/unsloth/Qwen4-35B-A3B-GGUF`.)*

---

## 4. Pack the Model, Drafter, and Initial Expert Profile

Strata reads experts from an indexed pack directory (`pack/` + `trunk40.gguf`) rather than directly from a raw GGUF, and uses a Q4_0-packed DFlash2 drafter + `draft_vocab.bin`.

```bash
TPY=~/.local/share/strata/terminal/0.1.77/python/bin/python3.12
TOOLS=~/DEV/AI/engines/Strata/terminal/tools
PACK=~/.cache/huggingface/packs/qwen4-35b-gsq-iq3xxs-official
SHARD1=~/.cache/huggingface/models/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF/Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS-00001-of-00002.gguf

mkdir -p "$PACK/pack"

# 1. Split off the 40-layer trunk GGUF (strips block-40 MTP/extra view cleanly)
"$TPY" "$TOOLS/qwen4_split_gguf.py" \
  --gguf "$SHARD1" \
  --out "$PACK/trunk40.gguf"

# 2. Pack routed experts + dense weights (--compat-bf16 preserves BF16 embeddings/norms)
"$TPY" "$TOOLS/iq_pack.py" \
  --gguf "$PACK/trunk40.gguf" \
  --out "$PACK/pack" \
  --compat-bf16

# 3. Pack DFlash2 drafter into 222 MB Q4_0 + Q4_0-selector runtime pack
"$TPY" "$TOOLS/dflash2_pack.py" \
  ~/.cache/huggingface/dflash2/src-qwen4/model.safetensors \
  ~/.cache/huggingface/dflash2/src-qwen4/config.json \
  ~/.cache/huggingface/dflash2/qwen4-35b-a3b-dflash2.q4_0-selq4.pack \
  --q4_0 --q4_0-selector

# 4. Copy shipped draft_vocab.bin (English + code token subset for fast draft logits)
cp ~/DEV/AI/engines/Strata/terminal/data/draft_vocab.bin ~/.cache/huggingface/dflash2/draft_vocab.bin
```

### Initial expert profile (learned automatically over time)

Generate a neutral starter profile once; every time you use Strata, `--expert-profile-save` records which experts are hot for your workload into `expert-profile-learned.bin`. Copy it over `expert-profile-learned-snap.bin` after a coding session to lock in ~92%+ GPU expert hit rate:

```bash
"$TPY" "$TOOLS/qwen4_neutral_profile.py" "$PACK/pack/expert-profile-learned-snap.bin"
```

*(Note: our launcher passes `--mtp` as a legacy fallback flag path; with `--draft dflash2 --draft-fallback none` only the DFlash2 drafter is used, so if you don't have an MTP pack you can pass `NOMTP=1` or leave `EXTRA` as-is.)*

---

## 5. Start & Smoke-Test the Server

```bash
cd ~/DEV/AI/local-llm-bench
./serve.sh qwen4-35b-a3b
```

Expected output (~10 s warm load):

```text
listening on http://127.0.0.1:8099/v1 (port 8099, model qwen4-35b-a3b-gsq-iq3xxs-strata, quant gsq-iq3xxs, ctx 131072, PID ..., log runs/strata-serve-qwen4-35b-gsq-iq3xxs-....log), VRAM 7538 MiB, smoke: 391 17
```

Stop the server anytime with:

```bash
./serve.sh qwen4-35b-a3b stop
```

### Why each tuned flag in [`launchers/qwen4-35b-strata-official-serve.sh`](../launchers/qwen4-35b-strata-official-serve.sh) matters

| Flag | Value | Why |
|---|---|---|
| `--kv int8` | 8-bit KV | Preserves long-context coding accuracy (no 4-bit KV degradation). |
| `--max-context 262144` | 256k ctx | Prevents mid-session context compaction on large repos (`pi` avoids ~100k auto-compaction). |
| `--kv-resident 16384` | 16k VRAM KV | Keeps the hottest 16k KV cells in VRAM and streams the rest in pinned RAM (`2.58 GiB` at 256k). Reclaims VRAM for **3,532 expert slots** (with `v0.2.32` VRAM reclaim flags) with **zero KV overflows** through 179k. |
| `--prefill 4096` | 4k chunk | Prevents prefill scratch from evicting half the GPU expert cache on every turn. |
| `--draft dflash2 --spec 6 --draft-conf 0.35` | DFlash2 | +47% decode speed at 399 MiB VRAM; lower confidence thresholds hurt acceptance. |
| `--vram-reserve-mib 160` | 160 MiB | Safe headroom on a compute-only 8 GB GPU (tighter `64 MiB` gave no hit-rate gain). |
| `--pool-affinity p-cores --pool-workers 5` | 5 P-cores | Runs CPU expert misses on fast P-cores while leaving 1 P-core free for OS/containers and reducing laptop thermal braking. |
| `STRATA_ROUTE_TAIL_SKIP=0` | Exact routing | Required for coding quality — never skip tail experts. |
| `STRATA_NATIVE_DENSE_ARENA=1` | VRAM slab | Packs 490 dense tensors into one contiguous VRAM slab (~545 MiB reclaimed, part of the +530 expert slots in `v0.2.32`). |
| `STRATA_CUDA_STACK_BYTES=256` | Stack trim | Lowers CUDA device stack `1024 → 256 B` (+40 MiB reclaimed, part of the +530 expert slots). |
| `STRATA_HC_SOA128=1` | 0-ULP SoA | In-place 16-byte warp-coalesced `Q8_0` repack (+0 MiB VRAM) for faster GPU memory reads. |
| `STRATA_GDN_PIPE_T8=1` | 0-ULP pipe | Double-buffered `cp.async.cg` pipelined GDN verification kernel during speculative decoding. |
| `STRATA_KV_STREAM_FAST=1` | 0-ULP KV | Faster bit-exact host-RAM ↔ VRAM KV streaming path for `--kv-resident 16384`. |
| `STRATA_QSA_SPLIT_ATTN=2` | Split-K QSA | Transposed `p2t` INT8 KV split-K decode attention + fused output gate & `Q8_1` quant (`G=8`, `sm_80+`): **+6.4%** mean 10–63k decode (**80.1 t/s** at 63k, **70.0 t/s** at 159k), **+6.0%** real agent TG (`16/16` PASS). |
| `STRATA_PROMPT_ATTN_P2=3` | IMMA Prefill | 4-warp `cp.async.ca` transposed IMMA INT8 KV prefill attention + fused gate (`G=8`, `sm_80+`): **+1.65%** faster prefill on 6/6 steps (10k–63k) with zero VRAM overhead. |
| `STRATA_Q4_ARCH` *(unset)* | Off | Measured -4–5% regression on `sm_89` 8 GB when enabled. |

---

## 6. Connect `pi` Coding Agent & Unsloth Studio

### `pi` coding agent

1. Install or update [`pi`](https://github.com/earendil-works/pi) (`>= 1.10.0`) and verify:
   ```bash
   pi --version
   ```
2. Add a local `strata` provider to `~/.pi/agent/models.json` under `"providers"`:
   ```json
   "strata": {
     "name": "Strata Local (127.0.0.1:8099)",
     "baseUrl": "http://127.0.0.1:8099/v1",
     "api": "openai-completions",
     "apiKey": "none",
     "compat": {
       "supportsDeveloperRole": false,
       "supportsReasoningEffort": true
     },
     "models": [
       {
         "id": "qwen4-35b-a3b-gsq-iq3xxs-strata",
         "name": "Strata Local (:8099 — Qwen4-35B 128k)",
         "reasoning": true,
         "input": ["text"],
         "contextWindow": 131072,
         "maxTokens": 16384,
         "thinkingLevelMap": {
           "off": "off", "minimal": null, "low": "low",
           "medium": null, "high": "high", "xhigh": "xhigh", "max": null
         },
         "cost": { "input": 0, "output": 0, "cacheRead": 0, "cacheWrite": 0 }
       }
     ]
   }
   ```
3. Add `"strata/qwen4-35b-a3b-gsq-iq3xxs-strata"` to `"enabledModels"` in `~/.pi/agent/settings.json`. Because Strata serves whatever model is currently running on `:8099`, selecting this provider in `pi` connects directly to your local server.

### Unsloth Studio

Start the server (`./serve.sh qwen4-35b-a3b`), then in Unsloth Studio go to **Settings → Connections** and add `http://127.0.0.1:8099/v1` (no API key needed).

---

## 7. Optional Extras

### Optional A: Build `llama.cpp` (for MedGemma-2, TwIL-8B, or PPL checks)

```bash
cd ~/DEV/AI/engines
git clone https://github.com/ggml-org/llama.cpp.git
cd llama.cpp
cmake -B build -G Ninja -DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=89 -DGGML_NATIVE=ON
cmake --build build --target llama-server llama-bench llama-perplexity -j"$(nproc)"
sudo ln -sfn ~/DEV/AI/engines/llama.cpp/build/bin/llama-server /usr/local/bin/llama-server
```

Then `./serve.sh medgemma2-26b-a4b` or `./serve.sh medgemma2-e4b` (and `./studio-sync.py <name>` with Studio closed to sync settings into Unsloth Studio).

### Optional B: Reproduce PatchEval Benchmarks (BenchKit)

```bash
cd ~/DEV/AI/engines
git clone https://github.com/DogukanUrker/BenchKit.git
cd BenchKit && git checkout v0.2.0
git apply ~/DEV/AI/local-llm-bench/patches/benchkit-v0.2.0-local.diff
cp ~/DEV/AI/local-llm-bench/patches/benchkit-mcode_agent.py src/benchkit/mcode_agent.py
```

See [`docs/PATCHEVAL-RUNBOOK.md`](PATCHEVAL-RUNBOOK.md) for dataset setup (`pilot-20` + `patches/patcheval-pygments-2828-hidden-test.patch`) and running [`bench/patcheval-qwen4-35b.sh`](../bench/patcheval-qwen4-35b.sh).

### Optional C: Laptop GPU Power / FP16 Unlock (Dell XPS / RTX 4070 Mobile)

On laptops where NVIDIA drivers cap FP16 tensor throughput or power aggressively, see [`docs/`](./) for our `SEN6` thermal/power notes; keeping `balanced` profile + `--pool-affinity p-cores --pool-workers 5` + `IQ3_XXS` (92.5% GPU hit rate) already cuts 400 MHz firmware throttling from 47% down to **3.8%** without root tweaks.
