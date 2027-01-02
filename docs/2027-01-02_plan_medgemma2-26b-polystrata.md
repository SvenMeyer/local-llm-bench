# Plan: Running MedGemma-2 26B-A4B on a Strata-Based Engine (`PolyStrata`)

*Created: 2027-01-02 · Scope: **MedGemma-2 26B-A4B only** (keep MedGemma-2 E4B on `llama.cpp`) · Hardware: Dell XPS 15 9530 — Intel i7-13700H (6P+8E, AVX-VNNI), NVIDIA RTX 4070 Laptop **8 GB** (`sm_89`, `gpu_unlock` active on `0000:01:00.0`, 35 W steady thermal cap), **125 GB RAM**, Manjaro Linux.*

---

## 1. Executive Summary & Scope

- **Goal:** Replace `llama.cpp` as the inference engine for **MedGemma-2 26B-A4B** (`arch=gemma4`, MoE: 30 layers, 128 routed experts / 8 active + 1 shared, 25 SWA-1024 + 5 global layers, 17.01 GB `UD-Q4_K_XL`) with a Strata-based engine to eliminate `llama.cpp`'s per-token CPU↔GPU hand-off bottleneck on 8 GB VRAM (~31–33 t/s decode, ~615 t/s PP512).
- **Chosen Engine Base:** **`simplexai-labs/PolyStrata`** (MIT license, `v0.2.20-poly.20`+, 3.4k stars, actively maintained), which already provides a Strata-derived multi-architecture engine (`strata-poly`) with a native `gemma4` MoE backend (`engine/src/poly/gemma4.cpp`, 1,077 LOC), dynamic per-expert VRAM caching, async CPU/GPU overlap, `q8_0`/`int8` KV + `--kv-resident`, native `gemma4-assistant` MTP speculative decoding, `logit_bias`, and `strata-vision` (`mmproj-F16.gguf`).
- **Explicitly Out of Scope (for now):** **MedGemma-2 E4B** (`dense`, 42L, PLE `embedding_length_per_layer_input=256`, `shared_kv_layers=18`). E4B is explicitly unsupported by `PolyStrata` (`gemma4.cpp` L93–96) and already runs 100% GPU-resident on `llama.cpp` at **65–74 t/s text** and **110–126 t/s PDF→Markdown vision** (`1120` image tokens, 5–8 s/page; see [`2026-12-08_benchmark_medgemma2-e4b.md`](2026-12-08_benchmark_medgemma2-e4b.md)). Keep E4B on `llama.cpp`.

---

## 2. Repository & Fork Strategy: Separate Fork (`SvenMeyer/PolyStrata`), NOT `SvenMeyer/Strata`

**Decision:** Fork `simplexai-labs/PolyStrata` into a **separate repository (`SvenMeyer/PolyStrata`)** and clone it outside `local-llm-bench` at **`~/DEV/AI/engines/PolyStrata`**. Do **not** add it to `SvenMeyer/Strata`.

### Why a Separate Repo Beats Merging Into `SvenMeyer/Strata`

| Criterion | Separate Fork (`SvenMeyer/PolyStrata`) | Adding to `SvenMeyer/Strata` |
|---|---|---|
| **Upstream PR hygiene** | Keeps `SvenMeyer/Strata` 100% clean for `Niko1221/Strata` PRs (`feat/ncx-*`, `fix/cpu-moe-pool-*`, etc.) | Pollutes PR fork; `Niko1221/Strata` explicitly closed Gemma 4 as out-of-scope (`#8406`, `#11497`) |
| **Cleanroom CI compatibility** | `PolyStrata` uses vendored `third_party/strata-ggml` + `engine/src/poly/` cleanly in its own repo | Breaks `Niko1221/Strata` strict zero-`ggml` / zero-`MMQ` checks (`check_no_ggml.py`, `check_no_mmq.py`) |
| **Rebase & maintenance cost** | Clean `origin` (`simplexai-labs/PolyStrata`) + `fork` (`SvenMeyer/PolyStrata`); trivial rebases and upstream PRs | Severe divergence (`PolyStrata` branched around Strata `v0.2.20` vs upstream `v0.2.48`/`v0.2.49`) — massive ongoing merge conflicts |
| **Repo conventions (`AGENTS.md`)** | Third-party engines stay in `~/DEV/AI/engines/PolyStrata`; launchers, profiles, benchmarks, and docs stay in `local-llm-bench` | Same, except breaks separation between upstream Strata and PolyStrata builds |

*(Note: A custom cleanroom zero-`ggml` Gemma 4 shape engine inside `Niko1221/Strata` would require writing ~8k–15k+ LOC of new C++/CUDA/CPU code from scratch with permanent private maintenance because upstream declined Gemma 4. Only revisit that if strict zero-`ggml` cleanroom is ever required.)*

---

## 3. Verified Baseline & Technical Compatibility

### Current Local Baseline (`llama.cpp`)
- **Model:** `~/.cache/huggingface/hub/models--unsloth--medgemma-2-26B-A4B-it-GGUF/snapshots/355d36e82e0e1758b3c956f283d9352ea75d6d15/medgemma-2-26B-A4B-it-UD-Q4_K_XL.gguf` (`17.01 GB`)
- **Drafter:** `~/.cache/huggingface/hub/models--unsloth--gemma-4-26B-A4B-it-GGUF/snapshots/c099eb48e663fd284577b04978a94ffccb261841/MTP/mtp-gemma-4-26B-A4B-it-Q8_0.gguf` (`0.46 GB`, `arch=gemma4-assistant`)
- **Profile:** [`profiles/medgemma2-26b-a4b.json`](../profiles/medgemma2-26b-a4b.json) (`llama-b13604-cuda13.5`, `-ngl 99 -ncmoe 24 -fa on -ctk q8_0 -ctv q8_0 -c 65536 -np 1 --spec-type draft-mtp --spec-draft-n-max 2 --logit-bias 1-10`)
- **Measured speed ([`2026-12-07_benchmark_medgemma2-26b-a4b.md`](2026-12-07_benchmark_medgemma2-26b-a4b.md)):**
  - `pp512`: **615 t/s** (`-ncmoe 22`)
  - Decode (`temp=0` greedy): **28.8 t/s** (no drafter) / **33.0 t/s** (MTP `n-max=4`, acc `0.52`)
  - Decode (Studio `temp=1.0`, thinking ON, unbraked): **27.0 t/s** (no drafter) / **31.0–33.4 t/s** (MTP `n-max=2`, acc `0.54–0.59`)
  - Bottleneck: 24/30 expert layers statically pinned on CPU; GPU ~37–45%, CPU ~16%.

### Verified Compatibility With `PolyStrata` (`strata-poly`)
Verified directly by inspecting the local GGUF headers/tensors against `simplexai-labs/PolyStrata` (`main` @ `2027-01-02`):

1. **Architecture & geometry match (`engine/src/poly/gemma4.cpp`):**
   - `general.architecture = "gemma4"`, `block_count = 30`, `embedding_length = 2816`, `feed_forward_length = 2112`, `head_count = 16`, `head_count_kv = [8,8,8,8,8,2,...]`, `key/value_length = 512` (full) / `256` (SWA-1024), `shared_kv_layers = 0`, `embedding_length_per_layer_input = 0`, `final_logit_softcapping = 30.0`, `expert_count = 128`, `expert_used_count = 8`, `expert_feed_forward_length = 704`.
2. **All 658 tensors & quant types match:**
   - Verified tensor names (`ffn_gate_inp.scale`, `ffn_down_exps.scale`, `post_ffw_norm_1/2`, `pre_ffw_norm_2`, `layer_output_scale.weight`, `rope_freqs.weight`, optional `attn_v` on K=V full layers).
   - Quant types in `UD-Q4_K_XL`: `F32` (392), `Q8_0` (207), `Q5_1` (29, `ffn_down_exps`), `Q4_K` (29, `ffn_gate_up_exps`), `Q5_K` (1) — all supported by `strata-poly` (`Q5_1` explicitly supported for Gemma 4).
3. **8-bit KV cache & long-context streaming:**
   - `--kv q8_0` and `--kv int8` pass `Gemma4::load_geometry()` alignment checks (`dim_swa=256`, `dim_full=512` both divisible by 32 and ≥ 128), alongside `--kv-resident N` for 64k–128k context on 8 GB VRAM.
4. **MTP speculative decoding:**
   - `--draft-model` natively loads `gemma4-assistant` (`mtp-gemma-4-26B-A4B-it-Q8_0.gguf`).
5. **`<eos>` empty follow-up fix (`logit_bias`):**
   - `PolyStrata` already implements `logit_bias` end-to-end (`engine/include/strata/core/logit_bias.hpp` + `terminal/serve/logit_bias.py`). Only a small **server-wide default logit bias** option (e.g., `--default-logit-bias 1:-10`) is needed in `SvenMeyer/PolyStrata` so clients like Unsloth Studio automatically avoid the 27% empty follow-up rate without per-request overrides.
6. **Expected speed target on our 8 GB RTX 4070 Laptop:**
   - `PolyStrata` reports **85 t/s** (`UD-Q4_K_M`), **92–93 t/s** (`UD-Q3_K_M`), and **2,150–2,240 t/s PP** (2,130 t/s at 10k prompt) on an 8 GB RTX 4070 Laptop (`i7-14700HX`, 32 GB RAM) for base Gemma 4 26B-A4B.
   - Accounting for our XPS 15 **35 W steady cap** and base-drafter acceptance on MedGemma-2 (~0.52–0.59), realistic target is **~55–80 t/s decode** and **~1,500–2,000 t/s PP** (**~2–2.5× decode / ~3× PP** over `llama.cpp`).

---

## 4. Mandatory Benchmarking & Engineering Controls (from `AGENTS.md`)

Every benchmark run in this plan must follow our house rules:
1. **GPU unlock active:** Verify `lsmod | grep gpu_unlock` and `/sys/module/gpu_unlock/parameters/targets` → `0000:01:00.0` before runs.
2. **Baseline invariants:** **8-bit (`q8_0` / `int8`) KV cache** and **flash attention ON**; no lossy routing shortcuts unless explicitly ablated with quality checks.
3. **Thermal & power discipline:**
   - Cool down to **`SEN6 <= 56 °C` and `CPU <= 62 °C`** between arms/turns.
   - Discard Dynamic Boost warmup (first ~2 min at ~42 W) so all comparisons happen at **steady ~35 W** (or identical thermal envelopes).
   - Use **ABBA** reversed pass ordering, identical expert-cache pre-warm, consistent prompt lengths/domains, and log **per-run GPU W, `SEN6` start→end, and 400 MHz brake seconds**.
4. **Evaluation reporting:** State expected wall time + local-time ETA before starting each benchmark run, and summarize insights on completion.
5. **Rejections recorded:** Record any rejected engine/quant/flag in [`docs/evaluated-alternatives.md`](evaluated-alternatives.md) with measurements and revisit triggers.

---

## 5. Phased Implementation Plan

### Phase 1 — Fork, Clone & Native Build (`~/DEV/AI/engines/PolyStrata`)
- [ ] **1.1 Fork & clone:** Create fork `SvenMeyer/PolyStrata` from `simplexai-labs/PolyStrata` (via `gh repo fork simplexai-labs/PolyStrata --clone=false` or GitHub), clone into `~/DEV/AI/engines/PolyStrata` with `origin` = `simplexai-labs/PolyStrata` and `fork` = `SvenMeyer/PolyStrata`.
- [ ] **1.2 Native build (`sm_89` + AVX-VNNI):** Configure and build `strata-poly` (and `strata-vision` if needed later) in `~/DEV/AI/engines/PolyStrata/build-poly-native` targeting `CMAKE_CUDA_ARCHITECTURES=89` and native x86-64 AVX-VNNI.
- [ ] **1.3 CLI smoke test:** Run `strata-poly` directly against local `medgemma-2-26B-A4B-it-UD-Q4_K_XL.gguf` + `mtp-gemma-4-26B-A4B-it-Q8_0.gguf` with `--kv q8_0 --max-context 65536`:
  - Verify clean load (no `Q5_1`/tensor/metadata errors).
  - Log VRAM breakdown: pre-expert base footprint, KV cache footprint, GPU expert slot count (target ~900–1,200 slots out of 3,840), and initial cache hit rate.

**Gate 1:** `strata-poly` loads `medgemma-2-26B-A4B-it-UD-Q4_K_XL.gguf` + MTP drafter at 64k `q8_0`/`int8` KV on 8 GB VRAM with 0 OOMs and generates coherent medical answers.

---

### Phase 2 — Parity, Parsing & MedGemma-2 Server Hardening
- [ ] **2.1 Greedy & medical parity check:** Run the 3 medical prompts from [`2026-12-07_benchmark_medgemma2-26b-a4b.md`](2026-12-07_benchmark_medgemma2-26b-a4b.md) at `temp=0` on both `strata-poly` (plain + MTP) and `llama.cpp b13604`. Verify matching/coherent outputs, token agreement, and no degeneration or loop bugs with MTP sliding-window verification.
- [ ] **2.2 Chat template, thinking & tool-call verification:** Start PolyStrata's OpenAI server (`terminal/serve/server.py`) with MedGemma-2 26B-A4B and verify:
  - Reasoning split (`<|channel>thought` … `<channel|>`) works with thinking ON and OFF.
  - Tool-call parsing (`<|tool_call>call:NAME{...}<tool_call|>`) works cleanly.
- [ ] **2.3 Server-wide default `logit_bias` (`1:-10`) patch (on branch in `SvenMeyer/PolyStrata`):**
  - Inspect `terminal/serve/server.py` and `terminal/serve/logit_bias.py`.
  - Add a minimal, opt-in CLI/config option (e.g. `--default-logit-bias 1:-10`) that merges default biases into requests that do not explicitly override those token IDs.
  - Replay the 30-sample follow-up check (tools + thinking ON, `temp=1.0`, `top_k=64`, `top_p=0.95`) to confirm empty-reply rate drops to **0/30** while normal `<turn|>` stops and tool calls remain intact.

**Gate 2:** Parity verified, reasoning/tool calls clean, and **0/30** empty follow-up replies on Studio-style requests.

---

### Phase 3 — Controlled Cooled ABBA Tuning & Benchmark
- [ ] **3.1 Create benchmark harness (`bench/medgemma2-polystrata-ab.sh`):**
  - Reuses the 3–4 medical prompts (512–1024 output tokens) + 10k / 32k / 60k long-context prefill/decode probes.
  - Enforces `SEN6 <= 56 °C` & `CPU <= 62 °C` cooldown between arms, identical expert-cache warm-up, ABBA ordering, and 1 Hz power/thermal/brake telemetry (`GPU W`, `SEN6`, CPU 400 MHz brake samples).
- [ ] **3.2 Parameter sweep on existing `UD-Q4_K_XL` (17.01 GB):**
  - **KV format & residency:** `--kv q8_0` vs `--kv int8`, with `--kv-resident` sweep (e.g. `8192`, `16384`, `whole`/default) and `--vram-reserve-mib` (`256`, `384`, `512`) to maximize GPU expert slots at 64k and 128k context without OOMs or KV overflow.
  - **CPU threads:** Sweep `--threads` (`6` P-cores vs `8`/`10` hybrid vs default; remember `12` hurt in `llama.cpp`).
  - **MTP draft length (`--mtp-window` / cap):** Sweep `off` vs `2` vs `3` vs `4` at both `temp=0` and Studio `temp=1.0` (remember `n-max=2` beat `n-max=4` in `llama.cpp` at `temp=1.0` due to acceptance falloff!).
- [ ] **3.3 Head-to-head ABBA vs `llama.cpp b13604`:**
  - Compare best `strata-poly` config against current promoted `llama.cpp` baseline (`-ncmoe 24`, MTP `n-max=2`, 64k `q8_0` KV) at `temp=0` and `temp=1.0`, short + long context (10k / 32k / 60k).
- [ ] **3.4 Optional K-quant comparison (`UD-Q3_K_M`, ~13 GB):**
  - If `UD-Q4_K_XL` (17 GB) is heavily RAM-bound on 8 GB VRAM, test `unsloth/medgemma-2-26B-A4B-it-GGUF:medgemma-2-26B-A4B-it-UD-Q3_K_M.gguf` (note: `PolyStrata` documents K-quants outrunning i-quants on CPU experts).
  - Gate any quant downgrade on strict quality/perplexity & clinical Q&A parity against `UD-Q4_K_XL`.

**Gate 3:** Sustained, unbraked ABBA speedup (target ≥ 1.8× decode and ≥ 2.5× prefill over `llama.cpp`), 0 KV overflows at 64k+, and equal or better thermal stability.

---

### Phase 4 — Optional Vision Evaluation on MedGemma-2 26B-A4B
- [ ] **4.1 Fetch `mmproj-F16.gguf`:** Download `unsloth/medgemma-2-26B-A4B-it-GGUF:mmproj-F16.gguf` (~1.2 GB).
- [ ] **4.2 Test `strata-vision` modes:** Compare CPU vision vs elastic GPU vision (`--vision-tokens 560` and `1120`, overriding the `300`-token CPU default) on radiology / clinical PDF pages.
- [ ] **4.3 Decision:** Enable vision in the 26B profile only if elastic GPU (or fast CPU) vision preserves ≥ 95% of text-only decode speed and fits cleanly at 64k context on 8 GB VRAM; otherwise keep 26B text-only and continue using MedGemma-2 E4B (`llama.cpp`) for vision/PDF tasks.

---

### Phase 5 — Productionize in `local-llm-bench`
- [ ] **5.1 Add launcher & wire `serve.sh`:**
  - Add `launchers/medgemma2-26b-polystrata-serve.sh` (following the pattern of `launchers/qwen4-35b-strata-official-serve.sh` and `launchers/nemochonk-nano-95b-gsq-rco-serve.sh`).
  - Update [`serve.sh`](../serve.sh) so `./serve.sh medgemma2-26b-a4b` uses `strata-poly` (with fallback option to `llama.cpp` if desired) on port `8097` (OpenAI-compatible endpoint for Unsloth Studio Connections).
- [ ] **5.2 Update profiles & docs:**
  - Update [`profiles/medgemma2-26b-a4b.json`](../profiles/medgemma2-26b-a4b.json) and [`MODELS-HOW-TO-START.md`](../MODELS-HOW-TO-START.md).
  - Publish full cooled benchmark report under `docs/2027-01-XX_benchmark_medgemma2-26b-polystrata.md`.
  - Document any rejected flags/quants in [`docs/evaluated-alternatives.md`](evaluated-alternatives.md).
- [ ] **5.3 Optional upstream PR to `simplexai-labs/PolyStrata`:**
  - After user confirmation, consider contributing `--default-logit-bias` and/or MedGemma-2 26B-A4B docs/benchmarks upstream to `simplexai-labs/PolyStrata`.

---

## 6. Key Risks & Mitigations

| Risk | Likelihood | Mitigation |
|---|---|---|
| **6 GB pre-expert VRAM footprint leaves tight headroom at 64k+ ctx** | Medium | Use `--kv q8_0` / `--kv int8` + `--kv-resident 8192..16384` and tune `--vram-reserve-mib` so ≥ 800–1,000 expert slots remain on GPU. |
| **Base Gemma 4 MTP drafter has lower acceptance on MedGemma-2 (~0.52–0.59)** | High (known) | Sweep `--mtp-window` (`off`, `2`, `3`, `4`) at `temp=1.0` instead of assuming default draft length wins. |
| **`Q5_1` `ffn_down_exps` in `UD-Q4_K_XL` slower on CPU/GPU than `Q4_K`/`Q3_K`** | Medium | Measure `UD-Q4_K_XL` first; if bottlenecked by `Q5_1` dequant, benchmark `UD-Q3_K_M` (pure K-quant experts) with quality gating. |
| **Empty follow-up replies (`<eos>` id=1) under Studio sampling** | High (known) | Implement `--default-logit-bias 1:-10` in Phase 2.3 and gate on 0/30 empty replay before promotion. |
| **XPS 15 `SEN6` hysteresis braking during long sweeps** | High (known) | Enforce `SEN6 <= 56 °C` cooldown, `POWERCAP` check if needed, and ABBA pass ordering. |
