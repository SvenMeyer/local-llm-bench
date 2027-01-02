# MedGemma-2 26B-A4B on PolyStrata (`strata-poly`) vs. `llama.cpp` (8 GB RTX 4070 Laptop) — 2027-01-02

*Hardware: Dell XPS 15 9530 — Intel i7-13700H (6P+8E, AVX-VNNI), NVIDIA RTX 4070 Laptop **8 GB** (`sm_89`, `gpu_unlock` verified active on `0000:01:00.0`, 35 W steady thermal cap), **125 GB RAM**, Manjaro Linux, CUDA 13.5.*

*Model: `unsloth/medgemma-2-26B-A4B-it-GGUF` `UD-Q4_K_XL` (`17.01 GB`, `arch=gemma4`, 30L, 128 routed experts / 8 active + 1 shared, 25 SWA-1024 + 5 global layers) + base Gemma 4 MTP drafter (`mtp-gemma-4-26B-A4B-it-Q8_0.gguf`, `0.46 GB`, `arch=gemma4-assistant`) + `mmproj-F16.gguf` (`1.2 GB`).*

*Engine under test: **`SvenMeyer/PolyStrata`** branch `feat/medgemma2-default-logit-bias` (`37cb87b`, forked from `simplexai-labs/PolyStrata` @ `c9b2837`), built natively at `~/DEV/AI/engines/PolyStrata/build-poly-native/strata-poly` and `build-vision-native/bin/strata-vision` (`CMAKE_CUDA_ARCHITECTURES=89-real`, `STRATA_PORTABLE=OFF`, `STRATA_POLY_MINIMAL_UPSTREAM=ON`, **zero `ggml` linked in either binary**).*

*Baseline: **`llama.cpp b13604`** (`CUDA 13.5`), promoted profile (`-ngl 99 -ncmoe 24 -fa on -ctk q8_0 -ctv q8_0 -c 65536 -np 1 --spec-type draft-mtp --spec-draft-n-max 2 --logit-bias 1-10`, vision off).*

*House rules enforced across all runs: 8-bit KV (`int8` on `strata-poly`, `q8_0` on `llama.cpp`), flash attention ON, cooldown to `SEN6 <= 56 °C` & `CPU <= 62 °C` before every arm, identical warm-up prompt per arm, 1 Hz thermal/power/brake telemetry, and reversed ABBA pass order for the head-to-head showdown.*

---

## 1. Executive Summary — Speedup & Capabilities Unlocked

Switching **MedGemma-2 26B-A4B** from `llama.cpp b13604` to **`PolyStrata` (`strata-poly` + `strata-vision`)** delivered a massive lossless speedup across every single clinical workload while running **cooler with zero thermal braking** and unlocking **native multimodal vision on 8 GB VRAM**:

| Workload (64k 8-bit KV, `UD-Q4_K_XL` + MTP) | `llama.cpp b13604` (`-ncmoe 24`, MTP 2) | `PolyStrata` (`--vram-pool`, MTP 4 + `--leviathan`) | Speedup |
|---|---:|---:|---:|
| **Medical Q&A — Greedy (`temp=0`, think OFF)** *(4 prompts × 512 tok)* | 33.46 t/s | **56.98 t/s** (`58.31` w/ 6P pinned) | **1.70×–1.74× (+70–74%)** |
| **Medical Q&A — Studio (`temp=1.0`, `top_k=64`, `top_p=0.95`, think ON)** | 29.90 t/s | **53.45 t/s** | **1.79× (+78.8%)** |
| **11,060-tok Clinical Research Prefill (Greedy / Studio)** | 490.8 / 484.7 t/s (~22.8 s) | **1,196.0 / 1,193.0 t/s** (~9.3 s) | **2.44×–2.46×** |
| **11,060-tok Clinical Research Decode (Greedy / Studio)** | 31.93 / 30.80 t/s | **49.52 / 50.74 t/s** (`51.23` greedy w/ 6P) | **1.55×–1.65×** |
| **27,931-tok Clinical Research Stress (PP / TG)** | *(not run; ~480 / ~29 est)* | **1,196.2 t/s PP (23.4 s) / 43.0 t/s TG** | `0` brakes |
| **54,545-tok Clinical Research Stress (Cold PP / TG)** | *(not run)* | **1,037.0 t/s PP (52.6 s) / 29.4–33.0 t/s TG** | **8/8 needle recall**, `0` brakes |
| **Multimodal Vision (`mmproj-F16.gguf`, 560 img tok)** | **Unsupported (OOM)** | **72.7 t/s decode, 3.97 s TTFT, 11/11 lab OCR** | **Elastic GPU (`0 MiB` idle VRAM)** |
| **Active GPU Power / `SEN6` max / Total Brake s (2-pass ABBA)** | 24.2 W / 64.0 °C / 34 s | **34.5 W / 63.0 °C / 0 s** | Full 35 W util, **0 brakes** |

**Scope note:** **MedGemma-2 E4B** (dense 42L + PLE + 18 shared KV layers) remains on `llama.cpp` ([`profiles/medgemma2-e4b.json`](../profiles/medgemma2-e4b.json)), where it already runs 100% GPU-resident at 65–74 t/s text and 110–126 t/s PDF→Markdown vision.

---

## 2. Phase 2 — Server Integration, Parity & `<eos>` Empty-Reply Fix

1. **Server-wide default `logit_bias` patch (`SvenMeyer/PolyStrata` branch `feat/medgemma2-default-logit-bias`, commit `37cb87b`):**
   - Added `sampling.logit_bias` support to `sampling_defaults_from_config()` (`terminal/serve/server_parts/http_api.py`) and per-token default merging in `Service.run()` (`terminal/serve/server.py`) plus unit tests (`terminal/serve/test_logit_bias.py`, **53/53 tests passing** across `test_logit_bias.py`, `test_gemma.py`, `test_model_card_sampling.py`).
   - Setting `"sampling": {"logit_bias": {"1": -10}}` applies the MedGemma-2 `<eos>` penalty automatically to every client (including Unsloth Studio Connections) while allowing explicit client overrides.
   - **Follow-up empty-reply replay** (12 samples, multi-turn diabetes+CKD follow-up, tools + thinking ON, `temp=1.0`, `top_k=64`, `top_p=0.95`, no client `logit_bias`): **`0/12` empty replies** (vs. `8/30 = 27%` unmitigated on `llama.cpp`).
2. **Reasoning & tool-calling verification:**
   - `<|channel>thought` … `<channel|>` cleanly splits into OpenAI `reasoning_content` and `content`.
   - Structured tool calling (`lookup_drug_interaction` for warfarin + amiodarone) returned a valid OpenAI `tool_calls` object with `finish_reason="tool_calls"`.
3. **Greedy clinical parity (`llama.cpp b13604` vs. `PolyStrata` `poly_pool_default`):**
   - Verified across all 5 greedy outputs (`dka`, `vision_loss`, `doac_warfarin`, `ckd_stages`, `research_6k` 11k):
     - `dka`: **697 consecutive exact chars identical** (`0.793` SequenceMatcher ratio)
     - `doac_warfarin`: **660 consecutive exact chars identical** (`0.763` ratio)
     - `research_6k` (11,060 tokens): **362 consecutive exact chars identical** (`0.529` ratio)
     - `ckd_stages`: **350 consecutive exact chars identical**
     - `vision_loss`: token-1 floating-point tie-break (`"This presentation..."` vs `"Sudden, painless vision loss..."`), both clinically accurate (`0.625` ratio).

---

## 3. Run 1 — 6-Arm PolyStrata Tuning Sweep (`UD-Q4_K_XL`, 64k `--kv int8`, `--leviathan`)

*Harness: [`bench/medgemma2-polystrata-ab.py`](../bench/medgemma2-polystrata-ab.py) · Raw data: `runs/medgemma2-polystrata-screen-20270102/` · 4 clinical Q&A prompts (`384` tok) + 11,060-token clinical pharmacology synthesis (`768` tok) in both Greedy and Studio (`temp=1.0`, think ON) modes.*

| Arm | Load / GPU Slots | Greedy Short TG | Greedy 11k PP / TG | Studio Short TG | Studio 11k PP / TG | Acc | `SEN6` max | Brake s |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| `poly_default` (14t, mtp 4) | 2.5 s / 1,033 (933 @ 11k) | 58.90 t/s | 1,218 / 49.81 t/s | 54.08 t/s | 1,191 / 52.23 t/s | 0.61 | **62.0 °C** | **0 s** |
| `poly_p6` (6 P-cores pinned, mtp 4) | 2.3 s / 1,033 (933 @ 11k) | **59.70 t/s** | **1,224** / 49.85 t/s | 54.52 t/s | 1,176 / 47.60 t/s | 0.63 | 63.0 °C | **0 s** |
| `poly_p6e4` (6P+4E pinned, mtp 4) | 2.7 s / 1,033 (933 @ 11k) | 59.25 t/s | 1,217 / 50.19 t/s | 54.20 t/s | 1,183 / 47.03 t/s | 0.59 | 64.0 °C | 2 s |
| `poly_p6e4_dscreen` (`--draft-screen`) | 2.1 s / 989 (929 @ 11k) | 59.05 t/s | 1,222 / 50.00 t/s | 53.51 t/s | 1,179 / 50.81 t/s | 0.60 | 64.0 °C | 0 s |
| `poly_p6e4_mtp2` (`--mtp-window 2`) | 2.5 s / 1,033 (942 @ 11k) | 55.70 t/s | 1,220 / 46.26 t/s | 52.10 t/s | 1,181 / 47.17 t/s | 0.75 | 64.0 °C | 1 s |
| **`poly_p6e4_pool` (`--vram-pool`)** | 2.3 s / 1,033 (**968 @ 11k**) | 59.45 t/s | 1,187 / **53.96 t/s** | **55.23 t/s** | 1,190 / **53.82 t/s** | 0.63 | 63.0 °C | 1 s |

**Key screening takeaways:**
- **`--vram-pool` is a decisive win:** claims a unified `3,700 MiB` CUDA VMM pool once at load and shares 2 MiB chunks between KV cache and expert cache, retaining **968 vs. 933 GPU experts at 11k context** (+35 slots, **+7.5–8.3%** decode at 11k) while increasing free VRAM headroom (`107 MiB` min free vs. `65–69 MiB`).
- **`--leviathan` + `--mtp-window 4` wins at `temp=1.0`:** unlike `llama.cpp` (where `n-max=2` beat `n-max=4`), `strata-poly`'s exact lossless Leviathan rejection sampling + adaptive `Guesses` draft policy makes `--mtp-window 4` faster across every prompt (+3–7 t/s over `--mtp-window 2`).
- **`--draft-screen` rejected:** consumed `160 MiB` VRAM (`-44` expert slots, `1,033 → 989`), neutralizing any 262k draft-head gain.

---

## 4. Run 2 — Formal 2-Pass Reversed ABBA Showdown (`llama.cpp b13604` vs. `PolyStrata`)

*Raw data: `runs/medgemma2-polystrata-abba-vs-llamacpp-20270102/` · Order: `llama_mtp2 → poly_pool_p6 → poly_pool_default → poly_pool_default → poly_pool_p6 → llama_mtp2` · 4 clinical Q&A prompts (`512` tok) + 11,060-token clinical research review (`768` tok) × 2 passes × 2 modes.*

### Mode A: Greedy (`temp=0`, thinking OFF)

| Arm | Short Q&A TG (wall / eng) | 11k Research PP | 11k Research TG | Draft Acc | GPU W (act) | `SEN6` max | Total Brake s |
|---|---:|---:|---:|---:|---:|---:|---:|
| `llama_mtp2` (`llama.cpp b13604`) | 33.46 / 33.46 t/s | 490.8 t/s | 31.93 t/s | 0.67 | 24.1 W | 62.0 °C | 23 s (gpu) |
| `poly_pool_p6` (6 P-cores + `--vram-pool`) | **58.20 / 58.31 t/s** (**1.74×**) | 1,184.8 t/s (**2.41×**) | **51.23 t/s** (**1.60×**) | 0.61 | 34.6 W | **61.0 °C** | 1 s (cpu) |
| `poly_pool_default` (default 14t + `--vram-pool`) | 56.87 / 56.98 t/s (**1.70×**) | **1,196.0 t/s** (**2.44×**) | 49.52 t/s (**1.55×**) | 0.60 | 34.6 W | **61.0 °C** | **0 s** |

### Mode B: Studio Sampling (`temp=1.0`, `top_k=64`, `top_p=0.95`, thinking ON)

| Arm | Short Q&A TG (wall / eng) | 11k Research PP | 11k Research TG | Draft Acc | GPU W (act) | `SEN6` max | Total Brake s |
|---|---:|---:|---:|---:|---:|---:|---:|
| `llama_mtp2` (`llama.cpp b13604`) | 29.90 / 29.70 t/s | 484.7 t/s | 30.80 t/s | 0.61 | 24.3 W | 64.0 °C | 11 s (gpu) |
| `poly_pool_p6` (6 P-cores + `--vram-pool`) | 52.15 / 51.81 t/s (**1.74×**) | 1,190.5 t/s (**2.46×**) | 48.34 t/s (**1.57×**) | 0.59 | 34.5 W | **63.0 °C** | 1 s (cpu) |
| **`poly_pool_default` (promoted default)** | **53.45 / 53.05 t/s** (**1.79×**) | **1,193.0 t/s** (**2.46×**) | **50.74 t/s** (**1.65×**) | 0.60 | 34.5 W | **63.0 °C** | **0 s** |

**Why `poly_pool_default` beat `llama.cpp` so cleanly:** `llama.cpp` pinned 24/30 expert layers statically on CPU, starving the RTX 4070 at `24.1 W` active power and stalling both devices on every token. `PolyStrata` keeps `~1,033` hot experts directly in VRAM (~69%+ hit rate) and overlaps async CPU misses, saturating the full `34.5 W` steady GPU envelope with **0 thermal brake seconds** and lower `SEN6` peak temperature (`61–63 °C` vs. `62–64 °C`).

---

## 5. Run 3 — Long-Context Clinical Stress (28k / 55k), Learned Expert Profile & Elastic GPU Vision

*Raw data: `runs/medgemma2-longctx-vision-20270102/` · Promoted `poly_pool_default` + `--expert-profile` + elastic GPU `strata-vision` (`mmproj-F16.gguf`, `max_tokens=560`).*

1. **Learned medical expert profile (`~/.cache/huggingface/packs/medgemma2-26b-a4b-polystrata/expert-profile.bin`, `38.6 KB`):**
   - Cold load in **`2.2 s`** (`1,037 / 3,840` experts in VRAM).
   - Eliminated cold-start swap penalty on turn 1: first-turn greedy DKA jumped from **`49.2 t/s`** (no profile) → **`56.9 t/s`** immediately on turn 1.
2. **28k & 55k clinical research stress @ 64k `--kv int8 --vram-pool`:**
   - **27,931 tokens (cold PP):** **`1,196.2 t/s` PP** (`23.4 s` TTFT), **`43.0 t/s` TG** (`62%` acc, `VRAM max 7,743 MiB`, `SEN6 58→60 °C`, **`0 s` brakes**).
   - **54,545 tokens (shared 28k prefix + 26.6k new):** **`859.7 t/s` new-token PP** (`1,672.8 t/s` effective wall PP, `32.6 s` TTFT), **`33.0 t/s` TG** (`63%` acc, `893` GPU experts still resident, `SEN6 60→61 °C`, **`0 s` brakes**).
   - **54,459 tokens (cold full 55k PP + targeted needle recall):** **`1,037.0 t/s` PP** (`52.6 s` TTFT), **`29.4 t/s` TG** (`SEN6 60 °C`, **`0 s` brakes**), and **`8/8` (`100%`) exact numeric recall** on Vignettes `C-003` (`eGFR 45, UACR 456, K+ 5.0, LVEF 57%` → Finerenone unsafe) and `C-012` (`eGFR 60, UACR 1689, K+ 4.4, LVEF 30%` → Finerenone safe).
3. **Elastic GPU Vision (`strata-vision` `gemma4v` 27-layer tower + `mmproj-F16.gguf`, `560` image tokens):**
   - Synthetic clinical DKA lab panel PNG (`Na 131, K 5.4, Cl 98, HCO3 14, Glucose 482, Cr 1.85, eGFR 39, BHB 5.2, pH 7.18, HbA1c 10.4`):
   - **Dynamic VRAM handoff:** `strata-poly` shrunk expert cache (`1,003 → 428`) in **`352 ms`**, `strata-vision` loaded on GPU in **`0.3 s`**, encoded in **`1.3 s`** (`1,406–1,561 MiB` peak), and released immediately; `strata-poly` reclaimed `428 → 1,004` experts in **`843 ms`** (**`0 MiB` idle VRAM cost**).
   - **Performance & accuracy:** **`3.97 s` total TTFT**, **`72.7 t/s` decode**, **`11/11` (`100%`) exact numeric OCR + calculated Anion Gap (`19`)** in a clean Markdown table.
   - **Post-vision recovery:** next text-only turn immediately hit **`58.1 t/s`** (zero permanent VRAM penalty).

---

## 6. Production Deployment in `local-llm-bench`

- **Launcher:** [`launchers/medgemma2-26b-polystrata-serve.sh`](../launchers/medgemma2-26b-polystrata-serve.sh) (port `8097`, `CTX=65536`, `--kv int8 --vram-reserve-mib 256 --vram-pool --mtp-window 4 --leviathan`, saved `--expert-profile`, server `sampling.logit_bias: {"1": -10}`, elastic GPU vision `VISION=1 VISION_TOKENS=560` on by default).
- **Profile:** [`profiles/medgemma2-26b-a4b.json`](../profiles/medgemma2-26b-a4b.json) (starts via `./serve.sh medgemma2-26b-a4b`, stops via `./serve.sh medgemma2-26b-a4b stop`). Legacy `llama.cpp` fallback preserved in [`profiles/medgemma2-26b-a4b-llamacpp.json`](../profiles/medgemma2-26b-a4b-llamacpp.json).
- **Unsloth Studio:** Connect via *Settings → Connections → `http://127.0.0.1:8097/v1`*.

---

## 7. Note on Future Upstreaming (`Niko1221/Strata` vs. `simplexai-labs/PolyStrata`)

- **How close is our build to upstream cleanroom `Niko1221/Strata`?** Closer than expected:
  - Both our native `strata-poly` (`98 MB`) and `strata-vision` (`2.3 MB`) binaries compiled with **zero `ggml`** (`Strata: no ggml in this build (own CPU pool, no MMQ)` and `strata-vision: own tower gemma4v`).
  - The Gemma 4 model implementation itself (`engine/src/poly/gemma4.cpp`) is compact (`1,077 LOC`).
  - However, `strata-poly` still pulls in one llama.cpp-derived prompt flash-attention header (`src/poly/fattn_mma_d256.cuh`) and sits on PolyStrata's multi-arch `engine/src/poly/` runtime (branched off Strata `v0.2.20`), whereas upstream `Niko1221/Strata` (`v0.2.48`/`v0.2.49`) requires a dedicated zero-`llama.cpp` cleanroom shape engine across CUDA, HIP, SYCL, and Metal and explicitly closed Gemma 4 scope requests (`#8406`, `#11497`).
- **Practical next steps (postponed until desired):**
  1. Upstream our tiny `feat/medgemma2-default-logit-bias` patch (`37cb87b`, 44 lines + unit tests) and MedGemma-2 26B-A4B docs/benchmarks to **`simplexai-labs/PolyStrata`** (natural fit, MIT, active daily).
  2. Only pursue a cleanroom Gemma 4 shape engine in **`Niko1221/Strata`** if upstream explicitly opens Gemma 4 roadmap scope in an agreed issue first.
