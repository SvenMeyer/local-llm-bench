# Handover — Next Steps for `NemoChonk-Nano-95B-A7B` Optimization, Strata Upstream Contributions, & `TensorFold v1.4.7` Evaluation (`2026-12-20`)

*Start a fresh session in **`~/DEV/AI/local-llm-bench/`** (`main`) for either **Track A** (contributing C++/CUDA optimizations to `Niko1221/Strata` + pushing 8 GB decode past `30–58 tok/s`) or **Track B** (separate session to audit & benchmark `ashhart/TensorFold v1.4.7+`).*

---

## 1. Current State & Proven Baseline (Keep As-Is)

- **Winning heavy local coding stack (verified, committed, pushed):**
  - **Model:** `unsloth/NemoChonk-Nano-95B-A7B-Preview-GGUF` → `UD-Q4_K_XL` (`53.38 GB`, 100% lossless native MXFP4 experts + `Q8_0` dense), cached in `~/.cache/huggingface/hub/models--unsloth--NemoChonk-Nano-95B-A7B-Preview-GGUF/`.
  - **Engine:** `~/DEV/AI/engines/Strata-nemochonk/build-nemochonk/strata-nemochonk` (`RubenTorney/Strata`, PR `#10138`, commit `04693a0`, native `sm_89`, 0 PTX spills, `ALL UNIT TESTS: PASS`). *(Keep `~/DEV/AI/engines/Strata/` untouched; `~/DEV/AI/engines/Strata-0.2.35/` is also built for reference.)*
  - **Launcher & Profile:** [`launchers/nemochonk-nano-95b-strata-serve.sh`](../launchers/nemochonk-nano-95b-strata-serve.sh), [`profiles/nemochonk-nano-95b.json`](../profiles/nemochonk-nano-95b.json), [`profiles/nemochonk-nano-95b-eprof.bin`](../profiles/nemochonk-nano-95b-eprof.bin).
  - **Baseline to beat:** `30.3–31.6 tok/s` cooled burst decode (`56.8–58.1 tok/s` lossless verbatim code edits via `--lookup 3`), `24.35 tok/s` 5-min sustained, `17.2–30.0 tok/s` (`20.9` mean) on real PatchEval, `355–404 tok/s` PP flat through `121.6k` (`501.9` at `chunk=2048`), **`8/8` agent suite (0 bad calls)**, **`9/10` (`90%`) PatchEval on `t0..t9` (`5/6` discriminators incl. `narwhals-3864`)**.
- **Full report:** [`docs/2026-12-20_benchmark_nemochonk-nano-95b.md`](2026-12-20_benchmark_nemochonk-nano-95b.md) & [`docs/2026-12-20_benchmark_nemochonk-nano-95b.html`](2026-12-20_benchmark_nemochonk-nano-95b.html).
- **Upstream posts already filed (check for replies before starting Track A!):**
  - PR `#10138` comment (2 DFlash2 bugs + 8 GB numbers): https://github.com/Niko1221/Strata/pull/10138#issuecomment-7877749451
  - Issue `#10390` (`[Engine]` PCIe x8 `22 GB/s` cold-prefill gate + `top_k>0/min_p=0` CPU sampler fallback): https://github.com/Niko1221/Strata/issues/10390
  - Issue `#10391` (`[Benchmark]` 8 GB VRAM + 125 GB RAM optimization guide): https://github.com/Niko1221/Strata/issues/10391

---

## 2. Track A — Contributing Upstream to `Niko1221/Strata` & Pushing 8 GB Speed Further

Remember the key physics finding from our `2026-12-20` Lossless Lab: **`-march=native` was flat (`30.31` vs `30.30 tok/s`), proving cold-expert CPU decode is strictly DDR5 memory-bandwidth bound (~60% of routed experts miss our 532–616 VRAM slots).** Every future speedup must therefore do one of four things: **(1) cut DDR5 bytes read per token**, **(2) add PCIe bandwidth alongside DDR5**, **(3) keep VRAM hit rate higher at zero extra VRAM**, or **(4) eliminate Dell `SEN6=65 °C` 400 MHz braking**.

### Step A1 — Clean Upstream Bugfix & Usability PRs (Fastest First Contributions!)
Check replies on `#10138` and `#10390` first, then work on a clean fork/branch from `Strata-nemochonk` (`04693a0` or merged `main`):
1. **PR 1 — Auto PCIe cold-prefill on Gen4 x8 (`#10390`):**
   - File: `engine/src/nemochonk/nc_engine.cu:3821-3865`
   - Lower the `22.0 GB/s` threshold for `Tmax >= 512` on `sm_80+` when host experts are pinned (`STRATA_NC_PIN_COLD`) — e.g. `gbps >= 10.0 && Tmax >= 512` (verified `3.5–5.0×` PP win on `12.6 GB/s` PCIe 4.0 x8).
   - Add a unit/guard test in `nc_unit_test.cpp`.
2. **PR 2 — GPU-side `top_k` sampling + `default_top_p = 1.0f` (`#10390`):**
   - Files: `engine/src/nemochonk/nc_http_server.hpp:57`, `nc_engine.cu:6599`, `nc_kernels.cu`
   - Change `NcHttpServerConfig::default_top_p` from `0.95f` → `1.0f`.
   - Implement a GPU-side `top_k` filter (or fuse `top_k` into the existing GPU compact candidate kernel) so OpenAI clients sending `top_k=20..40, min_p=0.0` stop dropping `-33%` (`30.7 → 20.6 tok/s`) into 262k D2H CPU sorting.
   - Add exact statistical/deterministic parity tests in `nc_unit_test.cpp`.
3. **PR 3 — Fix DFlash2 `--port` dispatch & `k_df2_bilinear_select` crash (`#10138`):**
   - Files: `nc_http_server.hpp` (add `!opts.dflash2_dir.empty()` alongside `pl.mtp_loaded`), `nc_dflash2.cuh` + `nc_engine.cu:7188-7210` (root-cause the illegal memory access in `k_df2_bilinear_select`, likely tensor shape/size mismatch on `sel_pred` / `sel_succ` when loaded with `expected_elems = 0`).
4. **PR 4 — Clean `eprof` save on `SIGINT`/`SIGTERM` in `--port` mode:**
   - File: `nc_main.cpp` / `nc_http_server.hpp`
   - Currently `--expert-profile` only saves on clean `NcEngine::unload()`, so `--port` users lose learned expert counts on `SIGTERM`. Installing a clean shutdown flag that breaks the accept loop and calls `eng.unload()` makes profiles self-improving automatically.

### Step A2 — High-Impact Algorithmic Speedups (100% Lossless, Targeting `35–42+ tok/s` Base Decode on 8 GB!)
Benchmark every idea strictly cooled (`SEN6 <= 56 °C / CPU <= 62 °C`) with SHA-256 greedy parity (`0` token diff):
1. **Non-Uniform Per-Layer VRAM Expert Slot Allocation (Highest ROI, Zero Extra VRAM!):**
   - Today `strata-nemochonk` allocates the exact same `22` slots/layer across all 28 MoE layers (`616` total).
   - **Hypothesis:** Routing entropy varies sharply across layers (some layers concentrate 60–75% of traffic in top-25 experts; others are near-uniform).
   - **Experiment:** Dump per-layer cumulative hit curves from a rich multi-repo coding `eprof` (trained across `sqlit`, `narwhals`, `json-repair`, `click`, `pypdf`!), compute the optimal marginal-gain greedy slot allocation across the 28 MoE layers summing to the exact same `616` slots, implement per-layer `max_slots[layer]` in `nc_engine.cu`, and measure global VRAM hit% (`38% → 48–55%?`) and decode speed!
2. **Decode-Time Dual-Path Bandwidth Aggregation (DDR5 CPU + PCIe H2D Streaming in Parallel):**
   - During `T=1` decode, ~6 of 10 active experts per layer miss VRAM (`~19 MB` total read from DDR5 on CPU) while our `12.6 GB/s` PCIe 4.0 x8 link sits **mostly idle**!
   - **Hypothesis:** Streaming 1–2 of those missed cold experts over PCIe to a small `2-slot` GPU staging ring concurrently with CPU AVX2 computing the remaining 4–5 cold experts adds up to `+12.6 GB/s` of aggregate bandwidth (+15–20% lossless decode!).
   - **Prototype:** Test in `nc_engine.cu` on a single `STRATA_NC_DECODE_PCIE_SPLIT=1` opt-in flag, verify `cos=1.000000` in `nc_unit_test`, and ABBA-benchmark cooled!
3. **CPU Cold-Expert Memory & Prefetch Micro-Optimization (`nc_cpu_mxfp4_avx2.cpp`):**
   - Apply `madvise(MADV_HUGEPAGE)` explicitly on the `44.62 GiB` host expert slabs (check TLB misses with `perf stat -e dTLB-load-misses,L1-dcache-load-misses`), tune `_mm_prefetch` lookahead distance, and test whether `Q8_0` activation × `MXFP4` weight **AVX-VNNI (`vpdpbusd`)** reduces instruction pressure / CPU watts (lowering `SEN6` heat even if peak BW is fixed!).
4. **Thermal-Aware Pacing for Zero-Brake Sustained PatchEval (Dell XPS 15 `SEN6`):**
   - In PatchEval, tasks spent `22–39%` of time braked at `400 MHz` (`11 tok/s`) once `SEN6` hit `65 °C`.
   - Test dynamic CPU thread stepping (`14 → 8 → 6` when `SEN6 >= 63 °C`, or tiny `3–5 ms` inter-step pacing when `SEN6 >= 64 °C`) to see if holding `SEN6 <= 63.5 °C` (`0%` 400 MHz brake!) beats `20.9 tok/s` sustained PatchEval mean!
5. **Complete Full `20/20` PatchEval + Test Official `.strata v3.1` `Compact` (`35.53 GiB`) Pack:**
   - Run the remaining 9 cooled PatchEval tasks (`t10..t13, t15..t19`) on our baseline (`t0..t9` is `9/10`, `t14` is `0/1`) for a complete 20-task comparison table.
   - Optionally evaluate `NemoChonk-Nano-95B-A7B-Compact.strata` (`35.53 GiB`, `ncx`) — smaller experts mean both more VRAM slots AND ~25% fewer DDR5 bytes per cold expert (`~38–42 tok/s` projected!), checking whether its `KL 0.067` hurts PatchEval discriminators (`t0..t5`).

---

## 3. Track B — Separate Fresh Session: Evaluate `ashhart/TensorFold v1.4.7+` for NemoChonk

`ashhart/TensorFold` just shipped **`v1.4.7` (`2026-12-19 23:14 UTC`)** advertising:
- *Mistral 5 NemoChonk across Metal 4 (Nano-95B & Flash-422B), CUDA SM12.1, and standalone Vulkan (`engines/vulkan_tf`), 100% bit-exact*
- *Myelin universal Day-0 auto-onboarding & live 0-ULP self-tuning across Metal, CUDA/NVRTC, and Vulkan 1.3*

### Strict Fast-Fail Plan (Do NOT Download 50+ GB Models Before Step 1!)
1. **Step B1 — 10-Minute Source Audit (Gate):**
   - Clone `https://github.com/ashhart/TensorFold` (tag `v1.4.7` or latest) into `~/DEV/AI/engines/TensorFold` (outside this repo, per `AGENTS.md`).
   - Check directly in code:
     - Does `engines/vulkan_tf` or Myelin CUDA (`sm_89`, **not** just `sm_121a`!) support **8 GB discrete VRAM + 125 GB host RAM hybrid MoE offload** for `NemoChonk-Nano-95B` (using our ALREADY downloaded `UD-Q4_K_XL` GGUF or safetensors)?
     - Check whether `hybrid_offload.zig` / host-RAM expert tiering + x86_64 AVX2 CPU MoE kernels actually exist and execute on Linux x86_64 + Ada `sm_89` (previously unwired as of `2026-12-17`).
   - **Go / No-Go Gate:** If `v1.4.7` still requires all-in-VRAM / unified memory / `sm_121a` (no 8 GB + RAM hybrid offload on `sm_89`), record the exact code evidence + revisit trigger in `docs/evaluated-alternatives.md` and stop cleanly!
2. **Step B2 — Build & Cooled Head-to-Head Benchmark (Only If Gate Passes):**
   - Compile natively for our RTX 4070 `sm_89` + i7-13700H.
   - Run exact cooled (`SEN6 <= 56 °C / CPU <= 62 °C`) head-to-head against our `strata-nemochonk` (`04693a0`) baseline:
     - `pp 512 / 2048 / 4096 / 16384`, `tg 256`
     - `32k / 64k / 121.6k` needle-in-a-haystack + VRAM headroom
     - 5-min sustained thermal check (`SEN6`, GPU W, CPU 400 MHz brake %)
     - 8-task agent suite (`bench/llama-agent-eval.py`) & `t0..t5` PatchEval discriminators if speed is competitive (`>= 25 tok/s` decode and `>= 250 tok/s` PP).
   - Write report `docs/2026-12-XX_benchmark_tensorfold-nemochonk.md` (+ HTML).

---

## 4. Suggested Prompts to Kick Off Next Sessions

### For Track A (Strata Upstream Contributions & 8 GB Speed Engineering):
> Read `AGENTS.md` and `docs/2026-12-20_handover_nemochonk-next-steps.md` and execute Track A: first check replies on `Niko1221/Strata#10138`, `#10390`, and `#10391`, then prototype and cooled-benchmark our highest-ROI lossless speedups (non-uniform per-layer VRAM expert budgets, GPU `top_k` sampler, PCIe x8 auto cold-prefill fix, and decode-time DDR5+PCIe cold-expert overlap) on `~/DEV/AI/engines/Strata-nemochonk/` without touching `~/DEV/AI/engines/Strata/`. Always confirm before opening public PRs.

### For Track B (Separate `TensorFold v1.4.7` Evaluation Session):
> Read `AGENTS.md` and `docs/2026-12-20_handover_nemochonk-next-steps.md` (Track B) and audit `https://github.com/ashhart/TensorFold` (`v1.4.7`+) in `~/DEV/AI/engines/TensorFold` for real 8 GB `sm_89` VRAM + 125 GB RAM hybrid offload support on `NemoChonk-Nano-95B-A7B`. If supported, build and run a strictly cooled head-to-head benchmark against our `strata-nemochonk` (`04693a0`) baseline; if not supported on 8 GB discrete `sm_89`, document the code evidence and revisit trigger in `docs/evaluated-alternatives.md`.
