# Handover 2027-01-02: MedGemma-2 26B-A4B on PolyStrata — Next Speed Optimization Steps

*Designed for a fresh session to pick up immediately without re-discovering code paths or baselines. Read this doc first; lazy-load only the linked files needed for the track you execute.*

- **Host:** Dell XPS 15 9530 · Intel i7-13700H (6P/12t + 8E, `avx_vnni`) · 125 GiB DDR5 · RTX 4070 Laptop **8 GB** (`sm_89`, 35 W steady TDP, PCIe 4.0 x8 `12.7 GB/s`, **`gpu_unlock` must be active on `0000:01:00.0`** — verify at session start per [`AGENTS.md`](../AGENTS.md)).
- **Scope:** **MedGemma-2 26B-A4B (`arch=gemma4`, MoE) only.** Keep **MedGemma-2 E4B** (dense + PLE + 18 shared KV layers) on `llama.cpp` ([`profiles/medgemma2-e4b.json`](../profiles/medgemma2-e4b.json), 65–126 t/s all-GPU).
- **Mandatory Controls (`AGENTS.md`):** 8-bit KV (`--kv int8` on `strata-poly`) + FA ON; cool down to **`SEN6 <= 56 °C` & `CPU <= 62 °C`** before every benchmark arm; identical warmup; reversed **ABBA** passes; log per-run GPU W, `SEN6`, VRAM, and 400 MHz brake seconds; state expected wall time + local-time ETA before starting every benchmark; confirm with user before opening any public GitHub PR/issue.

---

## 1. Current Verified State & Quick-Load Index

### Repositories & Binaries
- **`local-llm-bench` (`SvenMeyer/local-llm-bench`, `main` @ `27ed2a3`):**
  - Benchmark report: [`docs/2027-01-02_benchmark_medgemma2-26b-polystrata.md`](2027-01-02_benchmark_medgemma2-26b-polystrata.md)
  - Original plan: [`docs/2027-01-02_plan_medgemma2-26b-polystrata.md`](2027-01-02_plan_medgemma2-26b-polystrata.md)
  - Launcher (deployed default): [`launchers/medgemma2-26b-polystrata-serve.sh`](../launchers/medgemma2-26b-polystrata-serve.sh) (`./serve.sh medgemma2-26b-a4b [stop]`, port `8097`)
  - Cooled ABBA harness: [`bench/medgemma2-polystrata-ab.py`](../bench/medgemma2-polystrata-ab.py)
  - Profiles: [`profiles/medgemma2-26b-a4b.json`](../profiles/medgemma2-26b-a4b.json) (PolyStrata default) · [`profiles/medgemma2-26b-a4b-llamacpp.json`](../profiles/medgemma2-26b-a4b-llamacpp.json) (legacy `llama.cpp b13604` fallback)
  - Rejected flags/engines log: [`docs/evaluated-alternatives.md`](evaluated-alternatives.md)
- **`PolyStrata` fork (`~/DEV/AI/engines/PolyStrata`, `origin` = `simplexai-labs/PolyStrata`, `fork` = `SvenMeyer/PolyStrata`):**
  - Active branch: **`feat/medgemma2-default-logit-bias`** (`37cb87b`, 1 commit ahead of upstream `c9b2837`) — adds `sampling.logit_bias` default support to `terminal/serve/server_parts/http_api.py`, `terminal/serve/server.py`, and `terminal/serve/test_logit_bias.py` (53/53 unit tests passing, eliminates `<eos>` empty follow-ups `0/12`).
  - Built native binaries (`sm_89-real`, `STRATA_PORTABLE=OFF`, `STRATA_POLY_MINIMAL_UPSTREAM=ON`, **zero `ggml`**):
    - `~/DEV/AI/engines/PolyStrata/build-poly-native/strata-poly` (`98 MB`)
    - `~/DEV/AI/engines/PolyStrata/build-vision-native/bin/strata-vision` (`2.3 MB`)
  - Python runtime for `serve/server.py`: `~/.local/share/strata/components/control/0.1.100/python/bin/python3.12` (has `regex` + `jinja2`).
- **Weights & Pack Artifacts:**
  - Model (`UD-Q4_K_XL`, 17.01 GB): `~/.cache/huggingface/hub/models--unsloth--medgemma-2-26B-A4B-it-GGUF/snapshots/355d36e82e0e1758b3c956f283d9352ea75d6d15/medgemma-2-26B-A4B-it-UD-Q4_K_XL.gguf`
  - Vision projector (1.19 GB): `.../mmproj-F16.gguf` (same snapshot dir)
  - MTP drafter (0.46 GB, base Gemma 4): `~/.cache/huggingface/hub/models--unsloth--gemma-4-26B-A4B-it-GGUF/snapshots/c099eb48e663fd284577b04978a94ffccb261841/MTP/mtp-gemma-4-26B-A4B-it-Q8_0.gguf`
  - Extracted tokenizer + Jinja chat template: `~/.cache/huggingface/packs/medgemma2-26b-a4b-polystrata/tokenizer/`
  - Learned medical expert profile (`38.6 KB`): `~/.cache/huggingface/packs/medgemma2-26b-a4b-polystrata/expert-profile.bin`

### Current Promoted Baseline (Beat This!)
- **Config:** `--kv int8 --max-context 65536 --vram-reserve-mib 256 --vram-pool --draft-model <mtp> --mtp-window 4 --leviathan --expert-profile <eprof>`, `CUDA_MODULE_LOADING=LAZY`, server `sampling.logit_bias: {"1": -10}`, elastic GPU vision (`max_tokens=560`, `0 MiB` idle VRAM).
- **2-pass cooled ABBA (`UD-Q4_K_XL`, steady `34.5 W`, `0 s` brake):**
  - Short Medical Q&A (Greedy): **`56.98 t/s`** (`58.31` w/ 6 P-cores) vs `llama.cpp` `33.46 t/s` (**1.70–1.74×**)
  - Short Medical Q&A (Studio `temp=1.0`, think ON): **`53.45 t/s`** vs `llama.cpp` `29.90 t/s` (**1.79×**)
  - 11,060-tok Clinical Research PP / TG: **`1,196 t/s` PP** (**2.44×**) · **`50.74 t/s` Studio TG** (**1.65×**)
  - 28k / 55k Stress: **`1,196 / 1,037 t/s` PP** · **`43.0 / 29.4–33.0 t/s` TG** (`8/8` needle recall @ 55k, `0 s` brake)
  - Elastic GPU Vision: **`72.7 t/s` decode**, `3.97 s` TTFT, `11/11` lab OCR recall, `0 MiB` idle VRAM.
- **Per-token bottleneck profile (warm, `UD-Q4_K_XL`, `1,037 / 3,840` VRAM experts):**
  - With MTP (`T=4`, burst `67.75 t/s` = `14.76 ms/tok`): **`82.0%` VRAM hit**, **GPU `router wait = 6.41 ms/tok`**, **CPU experts `= 4.58 ms/tok`**, draft+LM-head+sampling `~3.77 ms/tok`.
  - Plain `T=1` (`45.29 t/s` = `22.08 ms/tok`): **`85.9%` VRAM hit**, **GPU `router wait = 12.24 ms/tok`**, **CPU experts `= 4.91 ms/tok`**.

---

## 2. Why We Stay on `PolyStrata` (and Don't Rebuild on `Niko1221/Strata v0.2.49`)

- `PolyStrata`'s `strata-poly` engine is **actively updated daily** (pushed `2027-01-02`, 1,865+ PRs) and compiled with **zero `ggml`** in both `strata-poly` and `strata-vision` (`gemma4v`). Only one llama.cpp-derived prompt FA header (`src/poly/fattn_mma_d256.cuh`) remains.
- Recent `Niko1221/Strata` (`v0.2.40–v0.2.49`) wins are predominantly model-specific to **Qwen4** (3-bit `UD-IQ3_S`/`IQ3_XXS`, DFlash2 parallel drafter, GDN/QSA/HC/PLE) and **NemoChonk** (85.6% `ReLU²` sparsity, `MXFP4`, `DMTP-5`) — none of which exist in Gemma 4 (SWA-1024 + global K=V, dense GELU, sequential 4-layer MTP).
- Upstream `Niko1221/Strata` explicitly closed Gemma 4 scope (`#8406`, `#11497`). Extending `SvenMeyer/PolyStrata` directly captures the exact missing 8 GB Ada (`sm_89`) and `Q5_1` optimizations in days instead of months.

---

## 3. Prioritized Next-Step Tracks (Implementation Roadmap)

### Track 1 (Start Here — Highest ROI, 100% Lossless on `UD-Q4_K_XL`): Build & Tune an `sm89-8g-linux` Autotune Tier in `SvenMeyer/PolyStrata`

**Root Cause Found:** At startup, our RTX 4070 Laptop prints:
```
CUDA topology: NVIDIA GeForce RTX 4070 Laptop GPU (sm_89, 36 SMs, VRAM=7.7 GiB, RAM=125.5 GiB, linux, cuda=13050/13050, all_cached=no, autotune=on, profile=baseline)
```
`engine/src/poly/cuda_hw_topo.hpp` only defines profiles for `sm89-24g-linux`, `sm89-16g-wddm`, `sm120-8g-wddm`, `sm120-96g-linux`, and `sm121-gb10`. Because there is **no `sm89-8g-linux` tier**, 40+ already-compiled `sm_89` optimizations are **default OFF**.

**Early Signal Already Observed (23 s CLI probe, 4,297-tok prompt):** Enabling a subset of `sm89-24g-linux-partial` env flags cut **GPU `router wait` by `-6.5%` (`6.15 → 5.75 ms/tok`)** and lifted 4K PP (`1,325.8 → 1,342.2 t/s`), while `STRATA_POLY_BELL_SPIN_BACKOFF=1` + `STRATA_POLY_VMM_BIG_POOL=1` hurt CPU latency (`6.91 → 8.24 ms/tok`) and triggered a VRAM guard release (`-24 MiB`). **Do NOT blindly enable the 24G bundle — isolate each lever cleanly!**

**Lazy-Load Targets (Exact Paths & Lines):**
- Tier detection & defaults: `~/DEV/AI/engines/PolyStrata/engine/src/poly/cuda_hw_topo.hpp` (`L190–275` predicates, `L293–445` `CudaTierDefaults` fields, `L1305–1370` `sm89-24g-linux-partial` reference, `L1764+` `cuda_tier_profile_name()`, `L2000–2135` env specs)
- Tier tests: `~/DEV/AI/engines/PolyStrata/engine/src/poly/cuda_hw_topo_test.cpp`
- Hybrid CPU + GPU-PCIe cold-expert split (`#1863`): `~/DEV/AI/engines/PolyStrata/engine/src/poly/cuda_hybrid_cold_policy.hpp` (note: gated ONLY via `STRATA_CUDA_TIER_BOOL("cuda_hybrid_cold")`, no standalone env var yet — must be tested via tier or adding an env override!)
- `STRATA_POLY_DENSE_TC_KEEP` gate: `~/DEV/AI/engines/PolyStrata/engine/src/poly/engine.cpp:14941–14945` (currently limited to `qwen4exp`/`nemochonk`, excluding `gemma4`)
- Wide MMVQ / Ada64 prefill: `~/DEV/AI/engines/PolyStrata/engine/src/poly/wide_mmvq.cu:2036` (`wide_mmvq_cg_smemx`), `engine/src/poly/prefill_q8_pipe_ada64.cu:552` (`cuda_q8_ldsm_pipe64`)

**Step-by-Step Execution (Track 1):**
1. **Env-var isolation sweep (no recompile yet, ~15 min cooled):** Test individual env-toggleable levers on `UD-Q4_K_XL` (greedy + Studio `temp=1.0`, 4 short + 11k research) via `bench/medgemma2-polystrata-ab.py`:
   - `gpu_topk`: `STRATA_POLY_GPU_TOPK=1 STRATA_POLY_FAST_TOPP=1` *(expected biggest Studio `temp=1.0` win: eliminates 1 MiB D2H logit copy + CPU 262k sort every step!)*
   - `draft_graph`: `STRATA_POLY_CUDA_DRAFT_GRAPH=1 STRATA_POLY_DRAFT_GRAPH=1` *(CUDA Graph capture for MTP drafter)*
   - `dense_opt`: `STRATA_POLY_DENSE_Q8_REQUANT=1 STRATA_POLY_DENSE_TC_SKIP_OUTPUT_NOTE=1 STRATA_POLY_GR_NORM_Q8_FUSED=1 STRATA_POLY_GR_Q8_DOWN_INJECT_PAIR=1`
   - `prefill_opt`: `STRATA_POLY_CUDA_PREFILL_FUSE_Q8P=1 STRATA_POLY_CUDA_PREFILL_BF16_ACT=1 STRATA_POLY_Q8P_WIDE_TC=1 STRATA_POLY_CUDA_GR_PLANES_MMA=1 STRATA_POLY_CUDA_GR_PREFILL_OPT=1`
   - `swap_opt`: `STRATA_POLY_LAZY_KV_COMPACT=1 STRATA_POLY_CUDA_CANON_WKEY=1 STRATA_POLY_STAGE_REST_COALESCE=1 STRATA_POLY_CUDA_VMM_INPLACE_RESIZE=1`
   - `draft_vocab`: test `--draft-vocab 131072` vs `0` (262k) on `mtp-gemma-4-26B-A4B-it-Q8_0.gguf` (verify acceptance doesn't drop on medical terminology!).
   - *(Keep OFF: `STRATA_POLY_BELL_SPIN_BACKOFF=0`, `STRATA_POLY_VMM_BIG_POOL=0`, `--draft-screen`.)*
2. **Tier-gated C++ levers (branch `feat/sm89-8g-linux-tier` in `SvenMeyer/PolyStrata`):**
   - Wire env-override or prototype `is_cuda_sm89_8g_linux_partial_tier()` in `cuda_hw_topo.hpp` to A/B test the 4 tier-only Ada levers individually:
     1. **`cuda_hybrid_cold`** (`#1863` hybrid CPU + GPU-PCIe cold-expert split — check if `12.7 GB/s` PCIe 4.0 x8 helps at `T=4`!)
     2. **`wide_mmvq_cg_smemx`** (Ada shared-memory wide MMVQ)
     3. **`cuda_q8_ldsm_pipe64`** (Ada 64-byte `ldmatrix` Q8 prefill pipe)
     4. **`cuda_f32_small_tf32`** + **`STRATA_POLY_DENSE_TC_KEEP`** enabled for `gemma4` (`engine.cpp:14944`) + **`direct_bulk_swap`** / **`bulk_pin_mirror`** (verify zero VRAM regression on 8 GB!).
3. **Graduate only proven winners** into `is_cuda_sm89_8g_linux_partial_tier()` with full 2-pass cooled ABBA + greedy parity proof + `cuda_hw_topo_test`.

---

### Track 2 (Highest Raw Speed Upside — Quant Lever): Benchmark `UD-Q3_K_M` (`12.73 GB`) / `UD-Q3_K_XL` (`12.91 GB`) vs `UD-Q4_K_XL`

**Why This Could Jump Decode to `~68–80 t/s`:**
- In `UD-Q4_K_XL` (`17.01 GB`), **`29/30` layers of `ffn_down_exps` are `Q5_1`**, which has **NO GPU grouped kernel (`moe_grouped.cu`) and NO GPU Tensor Core kernel (`moe_kquant_tc.cu`)**, AND its `Q8_0` dense/attention/LM-head weights consume `2.53 GiB` (`32%` of 8 GB VRAM) before a single expert loads → only `1,037` GPU expert slots (`70–82%` hit rate).
- `unsloth/medgemma-2-26B-A4B-it-GGUF` also ships **`UD-Q3_K_M` (`12.73 GB`)** and **`UD-Q3_K_XL` (`12.91 GB`)** (and `UD-IQ3_S` `11.42 GB`). Pure K-quant experts (`Q3_K` / `Q4_K` / `Q5_K`) unlock **`moe_grouped.cu` + `moe_kquant_tc.cu`**, free VRAM for **`~1,400–1,600` GPU expert slots (~88–92% hit rate)**, and cut CPU miss DDR5 bytes by ~25% (remember `PolyStrata` docs note K-quants beat i-quants on CPU experts!).
- **Steps:**
  1. First do a **header-only HTTP range inspection** of `UD-Q3_K_M` and `UD-Q3_K_XL` on HuggingFace to confirm exact tensor types (confirm 0 `Q5_1` expert tensors and check dense/LM-head quant types) before downloading.
  2. Download the best candidate (~12.7 GB) into `~/.cache/huggingface/hub/` (note: use `hf-ratelimit.py` if needed).
  3. Run cooled 2-pass ABBA against `UD-Q4_K_XL` (with `STRATA_POLY_CUDA_MOE_KQUANT_TC=1` & `STRATA_POLY_CUDA_MOE_AGG=1` enabled!).
  4. **Mandatory clinical quality gate:** Compare medical Q&A accuracy, drug-dosing/contraindication fidelity, 55k clinical needle recall, lab OCR precision, and teacher-forced PPL/KLD vs `UD-Q4_K_XL` before considering promotion (medical domain requires high numerical accuracy — do NOT trade away clinical fidelity for speed!).

---

### Track 3 (Lossless Kernel Engineering for `UD-Q4_K_XL`): Native `Q5_1` GPU Grouped MoE + 4-Row AVX-VNNI CPU Kernel

If we want **full `UD-Q4_K_XL` clinical fidelity** AND maximum speed without downgrading to Q3:
- **Lazy-Load Targets:**
  - GPU grouped MoE: `~/DEV/AI/engines/PolyStrata/engine/src/poly/moe_grouped.cu` (`L475–570`, `L760–1030`), `moe_grouped_kquant.cu`, `moe_grouped_kernels.cuh`
  - CPU expert dispatch: `~/DEV/AI/engines/PolyStrata/engine/src/poly/cpu_experts.cpp`, `cpu_iq_avxvnni_8row.cpp` (reference pattern for 4/8-row AVX-VNNI batching!)
  - Existing `Q5_1` scalar/1-row x86 dot: `~/DEV/AI/engines/PolyStrata/engine/src/quant/x86/dot_avxvnni.cpp:31`, `x86_dots.inc:288–365`, `dot_avx2.cpp:729–735`
- **Goal:**
  1. Verify exact fallback path `strata-poly` currently takes for `blk.*.ffn_down_exps.weight` (`kTypeQ5_1 = 7`) on GPU (`engine.cpp` / `moe_grouped.cu`) and measure isolated GPU layer time on `Q5_1` vs `Q5_K`.
  2. Add native `Q5_1` (`d_type == 7`) dispatch in `moe_grouped.cu` (and/or 4-row batched `Q5_1`/`Q4_K` AVX-VNNI in `cpu_experts.cpp` across the `T=4` verify tokens, mirroring our `Strata ncx` `W1_R4` multi-row grouping).
  3. Verify bit-sensible parity (`moe_grouped_test`, `cpu_x4_test`, greedy parity vs `llama.cpp`) and cooled 2-pass ABBA speedup.

---

### Track 4 (Optional, Post-Optimization): Upstream Contributions
- **To `simplexai-labs/PolyStrata`** (confirm with user first):
  1. PR #1: `feat/medgemma2-default-logit-bias` (`37cb87b`, 44 lines + unit tests).
  2. PR #2: `sm89-8g-linux` autotune tier (once Track 1 is ABBA-proven) + MedGemma-2 26B-A4B community benchmark/docs.
  3. PR #3: Native `Q5_1` GPU grouped / CPU multi-row kernels (if Track 3 proves worthwhile).
- **To `Niko1221/Strata`:** Postponed until/unless upstream opens Gemma 4 roadmap scope (see Section 7 of [`2027-01-02_benchmark_medgemma2-26b-polystrata.md`](2027-01-02_benchmark_medgemma2-26b-polystrata.md)).

---

## 4. Rebuild, Test & Benchmark Cheat-Sheet

```bash
# 1. Session-start GPU unlock check (mandatory)
lsmod | grep gpu_unlock && cat /sys/module/gpu_unlock/parameters/targets   # expect 0000:01:00.0

# 2. Incremental native rebuild of PolyStrata after C++/CUDA edits (~15-60s incremental)
cmake --build ~/DEV/AI/engines/PolyStrata/build-poly-native --target strata-poly -j "$(nproc)"

# 3. PolyStrata Python server unit tests (logit_bias + gemma4 + sampling)
(cd ~/DEV/AI/engines/PolyStrata/terminal && \
 ~/.local/share/strata/components/control/0.1.100/python/bin/python3.12 -m unittest \
   serve/test_logit_bias.py serve/test_gemma.py serve/test_model_card_sampling.py -v)

# 4. Run cooled ABBA medical benchmark (custom arms JSON)
python3 -u bench/medgemma2-polystrata-ab.py \
  --tag <run-tag> --arms-json <arms.json> --arms <arm1,arm2,...> \
  --passes 2 --mode both --max-tokens 512 --include-research --research-words 4000 --warmup 1

# 5. Start / stop deployed MedGemma-2 26B-A4B daily server (port 8097, OpenAI API /v1)
./serve.sh medgemma2-26b-a4b
./serve.sh medgemma2-26b-a4b stop
```

*Note on git hygiene in `local-llm-bench`: there are pre-existing unstaged/untracked files from earlier NemoChonk/Qwen4 sessions in the working tree — always `git add` only the specific files you created/edited rather than `git add -A`.*
