# Fresh-Session Handover: Optimizing `NemoChonk-Nano-95B` & Strata on 8 GB VRAM (Track A Round 2+)

**Date:** 2026-12-20  
**Target Hardware:** Dell XPS 15 9530 — NVIDIA GeForce RTX 4070 Laptop GPU (`8,188 MiB` VRAM, `sm_89`, `35.0 W` sustained TDP, `170.1 GB/s` cold GDDR6 @ `P3 / 7001 MHz`, PCIe Gen4 x8 @ `12.7 GB/s` H2D, dedicated solely to inference) + Intel Core i7-13700H (`6P + 8E`, 20 threads, AVX-VNNI) + `125 GiB` DDR5 (`55.71 GB/s` @ 16t).  
**Primary Model:** `unsloth/NemoChonk-Nano-95B-A7B-Preview-GGUF` (`UD-Q4_K_XL`, `53.38 GB`, 100% native MXFP4 routed experts + `Q8_0` dense skeleton).

---

## 1. Long-Term Goal & Working Philosophy

### Goal
Maximize real-world inference speed of **`NemoChonk-Nano-95B` and Strata** on our **8 GB VRAM / 35 W laptop** (pushing toward **`50+ tok/s`** across general coding, tool-calling, and edits — while finding bugs and building clean, general improvements that benefit Strata upstream across all hardware) **with ZERO (or demonstrably negligible) loss in output quality**.

### Two-Stage Quality-Preservation Strategy
Work strictly in two stages so we never chase noisy speedups at the cost of hidden quality regressions:

1. **Stage 1 — Strictly Bit-Exact / Mathematical-Identity Optimizations (DO FIRST):**
   - Pursue optimizations that keep outputs **100% mathematically / bit-identical** to the unmodified baseline (e.g. expanding MXFP4 weights to FP32 during accumulation, skipping exact `0.0` `clamped_relu2` activations in column-major `w2`, eliminating CPU/PCIe stalls, fixing sampling/launch/sync bugs, and lossless speculative verification which samples from the exact target distribution by construction).
   - **Verification gate:** Confirm **exact SHA-256 greedy output parity** (`--promote 0`, `temp=0`, fixed prompt/seed, plus `STRATA_NC_MXFP4_VNNI=0` when auditing FP32 parity) against our untouched golden control, plus `nc_unit_test` (`cos = 1.0000000`) and `tools/check_isa_guard.py` (`0` violations).
2. **Stage 2 — Negligible-Rounding Optimizations (ONLY AFTER STAGE 1):**
   - Once bit-exact wins are exhausted (or clearly bounded by hardware physics), carefully test controlled low-risk rounding optimizations where negligible numerical drift is expected (e.g. FP16/BF16 intermediates instead of FP32, INT8 activation quantization like AVX-VNNI `vpdpbusd` vs FP32, quantizing `output.weight` / dense layers from `Q8_0` → `Q6_K`/`Q5_K`, or `Compact.strata`).
   - **Verification gate:** Never trust eyeballing. Every Stage 2 change MUST pass:
     1. Teacher-forced **KL divergence** check (`NC_KL_DUMP` vs `UD-Q4_K_XL` FP32 reference)
     2. Real agentic tool-calling (`bench/llama-agent-eval.py`, target `8/8 PASS`, `0` bad calls)
     3. PatchEval discriminator tasks (`t0..t9` incl. `narwhals-3864`; baseline is `9/10`, `5/6` discriminators)
     - Anything that degrades quality is rejected and documented in [`docs/evaluated-alternatives.md`](evaluated-alternatives.md).

### Iterative / Living Plan Rule
The backlog below is **not rigid** — treat it as a prioritized idea queue to work through **one hypothesis at a time**, always measuring with strict thermal controls (`SEN6 <= 56.0 °C`, `CPU <= 62.0 °C`), staying alert for new Strata bugs or profiler surprises, and freely adding, reordering, or dropping ideas based on what each experiment proves.

---

## 2. Exact Current Workspace & Upstream State (Zero-Context Catch-Up)

### Local Directories (Keep Golden Controls Untouched!)
| Path | Branch / Commit | Purpose | Touch? |
|---|---|---|---|
| `~/DEV/AI/local-llm-bench` | `main` (`fd67b46` + this update) | Benchmarks, docs, launchers, profiles | Yes (commit & push here) |
| `~/DEV/AI/engines/Strata-track-a` | `track-a-opt` (`ecde6ef`, based on `5f988b2`) | Active Track A optimization worktree (`build/strata-nemochonk`, `build/nc_unit_test`) | Yes (local commits only — never push to `RubenTorney/Strata`) |
| `~/DEV/AI/engines/Strata-nemochonk` | `feat/nemochonk-nano-95b` (`04693a0`) | Golden PR `#10138` control binary (`build-nemochonk/strata-nemochonk`) | **NEVER MODIFY** |
| `~/DEV/AI/engines/Strata-0.2.35` | `v0.2.35` (`1503ce9f3`) | Golden official `Niko1221/Strata:main` control binary | **NEVER MODIFY** |
| `~/DEV/AI/engines/Strata` | `v0.2.34` (`eb6613fa6`) | Qwen4/Qwen3.8 Strata checkout | **NEVER MODIFY** |

- **Daily Driver Launcher (Live & Smoke-Verified):** [`launchers/nemochonk-nano-95b-strata-serve.sh`](../launchers/nemochonk-nano-95b-strata-serve.sh) — runs `Strata-track-a/build/strata-nemochonk` with `STRATA_NC_CPU_SIGNAL=1`, `THREADS=14`, `--ctx 131072 --kv q8_0 --elastic 1 --kv-init 4096 --vram-reserve-gb 0.35 --chunk 1024 --cuda-graph 1 --lookup 3 --lookup-max-t 5 --temp 1.0 --top-p 1.0 --min-p 0.005 --top-k 0`, learned `profiles/nemochonk-nano-95b-eprof.bin`.
- **GitHub Fork:** `SvenMeyer/Strata` (forked from `Niko1221/Strata`). Use temporary clones in `/tmp/strata-pr` when preparing clean upstream PRs against `Niko1221/Strata:main` so `~/DEV/AI/engines/` stays pristine.

### Verified Baseline vs Track A (`ecde6ef`) Performance (Cooled `SEN6 <= 56 °C`, 0 s Brake)

| Workload (`UD-Q4_K_XL`, `q8_0` KV, `thr=14`) | Golden `04693a0` | Track A `ecde6ef` (`+ CPU_SIGNAL=1`) | Gain | Notes |
|---|---:|---:|---:|---|
| **Pure `T=1` `CODE_NEW`** (`--promote 0`, no lookup, **FP32 mode**) | `31.89 tok/s` | **`36.77 tok/s`** | **`+15.3%`** | `STRATA_NC_MXFP4_VNNI=0` |
| **Pure `T=1` `PROSE`** (`--promote 0`, `90.6%` CPU, **FP32 mode**) | `29.24 tok/s` | **`36.36 tok/s`** | **`+24.4%`** | `STRATA_NC_MXFP4_VNNI=0` |
| **Pure `T=1` `CODE_EDIT`** (`--promote 0`, **FP32 parity**) | `29.03 tok/s` | **`31.31 tok/s`** | **`+7.9%`** | **Exact SHA-256 `adffff8818be`** |
| **`CODE_NEW`** (`--lookup 3`, greedy) | `32.03 tok/s` | **`37.74 tok/s`** | **`+17.8%`** | Cooled (`opt_all_t14_lk3`) |
| **Verbatim `CODE_EDIT`** (`--lookup 3`, greedy) | `58.17 tok/s` | **`80.02 tok/s`** | **`+37.6%`** | **Exact SHA-256 `946f83d9b3be`** |
| **Line-numbered `CODE_EDIT_LN`** (`--lookup 3` + `ShadowCodec`) | `34.98 tok/s` | **`40.47 tok/s`** | **`+15.7%`** | **Exact SHA-256 `2f830c67d73c`** |
| **Sampled `top_k=20, min_p=0.0, temp=0.7`** (`--lookup 3`) | `21.10 tok/s` | **`33.91 tok/s`** | **`+60.7%`** | Isolated PR `#10407` alone on `1503ce9f3`: `+38.1%` (`19.65→27.13`) |
| **Sampled PatchEval (`temp=1.0, min_p=0.005`)** (`--lookup 3`) | `28.91 tok/s` | **`36.71 tok/s`** | **`+27.0%`** | GPU Gumbel-Max active |
| **Sampled `CODE_EDIT`** (`temp=1.0, min_p=0.005`, `--lookup 3`) | `34.94 tok/s` | **`73.91 tok/s`** | **`+111.5%` (2.12×)** | Cooled |
| **4-task `llama-agent-eval`** (`t1,t3,t4,t5`, `top_k=20, min_p=0.0`) | `13.19 tok/s` (`262s`) | **`27.54 tok/s`** (`148s`, `2.7%` brake) | **`+108.8%` (2.09×)** | **`4/4 PASS`, `0` bad calls**, `345.8 t/s` 11.2k PP |
| **5-min nonstop thinking torture** (`7,168` consecutive tokens) | — | `21.48 tok/s` (`thr=8`, `40.8%` brk) / `21.33` (`thr=14`, `47.5%` brk) | — | Hits Dell `~48 W` `SEN6` wall at `~105 s` without pauses |

### Upstream PRs & Issues Already Submitted on `Niko1221/Strata` (Check First in Next Session!)
- **PR [#10407](https://github.com/Niko1221/Strata/pull/10407)** (`OPEN`, CI `check: SUCCESS`): `[Engine] Fix severe sampling bug in strata-nemochonk (+38% isolated / +60% to +111% verified sampled decode)` — fixes `step_mtp_impl` GPU sampling bypass + 0-VRAM GPU 256-bin `top_k` histogram + `test_gpu_topk_histogram_filter`.
- **PR [#10408](https://github.com/Niko1221/Strata/pull/10408)** (`OPEN`, CI `check: SUCCESS`): `[Engine] Fix strata-nemochonk --port server losing --expert-profile on SIGTERM/SIGINT (call eng.unload())`.
- **Issue [#10390](https://github.com/Niko1221/Strata/issues/10390)** (`OPEN`): PCIe Gen4 x8 (`12.7 GB/s`) auto cold-prefill threshold (`22.0 → 10.0 GB/s`) + sampling root cause (replied to `@MarrasFederico`).
- **Issue [#10406](https://github.com/Niko1221/Strata/issues/10406)** (`OPEN`): `--port` `SIGTERM` `eng.unload()` (PR `#10408`) + `--port` DFlash2 dispatch omitting `!opts.dflash2_dir.empty()` (on `#10138` branch).
- **Issue [#10391](https://github.com/Niko1221/Strata/issues/10391)** (`OPEN`): Full 8 GB benchmark & Track A `ReLU²`-sparsity findings.
- **PR [#10138](https://github.com/Niko1221/Strata/pull/10138)** (`OPEN`, `CONFLICTING`): Ruben's main NemoChonk feature PR (`5f988b2`); cross-linked our bugs & Track A findings.
- **Issue [#9985](https://github.com/Niko1221/Strata/issues/9985)** (`OPEN`): Qwen4 `STRATA_UBTREE=1` CUDA `--serve` fix (check if `main`'s new `STRATA_KQP_CUDA=1` path already resolved or still needs a small PR).

---

## 3. Hardware Physics Ceiling (Why `T=1` Currently Sits at `36.8 tok/s`)

Knowing the exact byte/time budget keeps every next experiment laser-focused:
- **RTX 4070 Laptop @ 35.0 W sustained (`P3`, `mclk 7001 MHz`):** Sustained GDDR6 bandwidth = **`170.1 GB/s`** (`output.weight` `816 MiB` `Q8_0` alone takes `5.03 ms/tok` — already at the 35 W DRAM wall; split `LDG.128` microbench was `5.029 ms` vs `5.038 ms`).
- **Current GPU reads per `T=1` token on `UD-Q4_K_XL`:** `~4.42 GB` (`4.92 GB` dense+VRAM routed minus `~0.50 GB` skipped exact zeros in `dense_w2` `73.2%` & `shared_w2` `51.9%`) → **`~26.0 ms/tok` (`38.5 tok/s` pure GPU floor)**.
- **CPU expert pool (`55.7 GB/s` DDR5):** Already cut from `556 → 299–312 us/layer` (`1.85×`) via fused `w1 + clamped_relu2 + 85.6%-sparse w2_col`, pushing `gpu busy at cpu done` from `50% → 89%`.
- **Implication:**
  - Reaching **`40–42+ tok/s` pure `T=1`** bit-exactly requires trimming the remaining GPU weight reads (routed VRAM MXFP4 `w2` `85.6%` sparsity!), eliminating remaining CPU/GPU sync/launch bubbles (`NC_PROF_HOST=1` deep dive on Track A!), and overlapping PCIe during verify/long-context.
  - Reaching **`50+ tok/s` across ALL workloads** (not just `80 tok/s` code edits!) requires **either** (a) **Stage 1 lossless speculative drafting** with `< 4 ms` draft cost (amortizing `4.42 GB` across `2+` tokens — 100% lossless!), **or** (b) **Stage 2 negligible-rounding dense/output weight compression** (`4.42 GB → ~2.6–3.0 GB` = `52–58 tok/s` pure `T=1` floor), **or both together**!

---

## 4. Living Idea Backlog (Work Through One by One, Adjust Dynamically)

### Stage 1 — Strictly Bit-Exact / Zero-Quality-Risk Ideas (Start Here!)

1. **Audit & Optimize Pure-FP32 CPU MXFP4 Path (`STRATA_NC_MXFP4_VNNI=0` vs `=1`) [Quick First Check — ~20 min]:**
   - In Round 4A, `STRATA_NC_MXFP4_VNNI=0` (exact FP32 de-interleaved `w1` + bit-exact `85.6%`-sparse `w2_col`) ALREADY hit **`36.77 tok/s`** `CODE_NEW` and **`36.36 tok/s`** `PROSE` (`+24.4%`!), with **exact SHA-256 parity** (`adffff8818be`) on `CODE_EDIT`!
   - **Test:** Run a clean cooled A/B comparing `STRATA_NC_MXFP4_VNNI=0` (100% bit-exact FP32) vs `STRATA_NC_MXFP4_VNNI=1` (INT8 VNNI) on `CODE_NEW`, `PROSE`, `CODE_EDIT`, `llama-agent-eval`, AND `NC_PROF_HOST=1` per-layer `w1` vs `w2` timing.
   - **Follow-up if FP32 `w1` still trails VNNI:** Optimize the pure-FP32 AVX2 `w1` kernel (multi-row unrolling, nibble LUT / `vpermps` / `vpshufb` + FMA interleaving, `E8M0` exponent fold) so even 100% bit-exact FP32 stays GPU-bound (`gpu busy at cpu done >= 90%`)!
   - **Also check why `CODE_NEW` / `PROSE` differed in SHA-256 on `opt_p0_fp32_par` in Round 4A:** Was it only `5f988b2` vs `04693a0` (different upstream base commits!) or floating-point reduction order in `GPU sparse w2` / `CPU w2_col`? Compare `Strata-track-a` against **vanilla `5f988b2`** (`STRATA_NC_SPARSE_W2=0 STRATA_NC_GPU_SPARSE_W2=0 STRATA_NC_MXFP4_VNNI=0`) to prove **100% bit-exact greedy parity** across ALL 3 prompts!

2. **GPU VRAM Routed MXFP4 `w2` `85.6%`-Sparse Column-Major Kernel (`0` Extra VRAM, Bit-Exact):**
   - Routed MXFP4 `w2` activations are **`85.61%` exact zeros** (`blk32_allzero = 6.95%`), yet VRAM-resident routed experts (`~0.33 GB/tok`, `532–616` slots) still read 100% of `w2` densely on GPU!
   - **Idea:** Store VRAM routed `w2` slots in column-major block-32 layout (repacked once during promotion — identical byte size, `0` extra VRAM!) and skip exact zero intermediate channels in `nc_mxfp4_moe_w2` (`T=1` single-zero & `T=2..6` union-zero).
   - **Expected gain:** `-0.8 to -1.1 ms/tok` pure GPU savings (`+1.5 to +2.0 tok/s` on `T=1`, `+3–5 tok/s` on verify), **100% lossless**!

3. **Fresh `NC_PROF_HOST=1` / Nsight / Kernel-Level Bottleneck & Bug Hunt on Track A:**
   - Profile our *current* Track A build (`36.8 tok/s` `T=1`) layer-by-layer to find the **new** #1 bottleneck now that CPU dropped from `556 → 300 us/layer`:
     - Measure router wait, GPU wait, CUDA graph coverage (can `--cuda-graph 1` be extended beyond GDP segments to cover DSA / router / dense MoE launches, cutting remaining per-token host launch overhead?), and `output.weight` / attention / norm timing.
     - **Immediate small observability bug to inspect & fix:** In Round 4B Part 3 (`llama-agent-eval`), `timings` reported `draft 0/0` even with `--lookup 3` active because `nc_http_server.hpp` did not populate `draft_n` / `draft_n_accepted` in the OpenAI JSON `timings` object! Fixing that lets us measure exact `--lookup 3` draft acceptance across real agent tool-calling turns (and file another clean upstream bugfix PR!).
     - Inspect `nc_http_server.hpp` / `nc_engine.cu` for any other silent slow paths (e.g., prefix-cache invalidation misses on multi-turn tool calls, unnecessary `cudaStreamSynchronize`, host allocations inside decode loops, or `--port` DFlash2 dispatch `#10406` Bug 2 on `RubenTorney/Strata`).

4. **Decode/Verify-Time DDR5 + PCIe Cold-Expert Overlap (`STRATA_NC_DECODE_PCIE_SPLIT=1`, Bit-Exact):**
   - During `T=2..6` verify and 64k–128k long-context decode (when `--elastic 1` shrinks VRAM slots), the `12.7 GB/s` PCIe 4.0 x8 link sits idle while CPU computes 4–6 cold experts/layer over `55.7 GB/s` DDR5.
   - **Idea:** Stream 1–2 cold experts/layer from already-pinned host RAM (`STRATA_NC_PIN_COLD`) over PCIe H2D to GPU Tensor Cores in parallel with CPU computing the rest (`+22%` aggregate bandwidth + shifts thermal load off the CPU).

5. **Lossless Speculative Drafting Upgrades (100% Exact Target Distribution by Construction!):**
   - **`SuffixDrafter` (`--lookup`) improvements:** Measure live hit rate on `llama-agent-eval` (once `draft_n` telemetry is wired!), test multi-turn tool-history suffix retention, code-identifier / indentation shadow normalization, and optimal `--lookup-max-t` (`5` vs `6..8`) now that CPU verify is `1.85×` faster.
   - **`DFlash2` + `draft32k` shortlist:** Wire Strata's existing `draft32k` vocabulary shortlist into `DFlash2` to slash draft `output.weight` latency from `5.0 ms → ~0.6 ms` (`-4.4 ms/draft`) while target verification stays 100% lossless! Re-test on 8 GB to see if `DFlash2-Q4 + host-zc + draft32k` finally beats `--lookup 3` on general coding/prose.
   - **Upstream watch:** Check HuggingFace & `Niko1221/Strata#10138` for any official/community **1-layer MTP head** or tiny **1–2L DFlash2** for `NemoChonk-Nano-95B` (`< 250 MiB` VRAM, `< 3 ms` draft → instant `50–60+ tok/s` lossless!).

6. **Sustained Laptop Thermal Optimization (Bit-Exact, Zero-Quality-Impact):**
   - Interactive agentic runs (`llama-agent-eval`) already ran at `27.54 tok/s` with only `2.7%` brake, whereas 5-min zero-pause thinking torture tripped Dell's `48 W` `SEN6` brake (`40.8%` @ `thr=8`, `47.5%` @ `thr=14`).
   - **Test:** Zero-sudo `THREADS=6` / `8` / `10` × `STRATA_NC_CPU_SIGNAL=0/1` matrix on the 5-min nonstop benchmark, plus test whether our proven Qwen3.8 **`24 W` GPU power cap** (`1200/5501 MHz`) eliminates 400 MHz CPU braking on marathon runs (raising 5-min nonstop sustained from `21.5 → 26–28+ tok/s`).

7. **Upstream PR Follow-Ups & Splitting Track A Wins:**
   - Monitor feedback on **PR `#10407`**, **PR `#10408`**, **`#10390`**, **`#10406`**, **`#10391`**, and **`#10138`**.
   - Respond promptly to any reviewer comments on `#10407` / `#10408`.
   - Once `#10138` merges (or if Ruben asks for PRs on `RubenTorney/Strata:feat/nemochonk-nano-95b`), split our verified bit-exact Track A wins into clean single-purpose PRs (CPU sparse `w2_col`, GPU sparse `Q8_0` `w2`, non-uniform `eprof` budgets, `ShadowCodec` wiring, `#10406` Bug 2 DFlash2 `--port` dispatch).

---

### Stage 2 — Negligible-Rounding Optimizations (Explore After Stage 1, Strict KL + Quality Gates!)

8. **Quantify Exact Rounding Cost of FP16/BF16 & INT8 Activation Paths (`NC_KL_DUMP`):**
   - Measure teacher-forced KL divergence of `STRATA_NC_MXFP4_VNNI=1` (INT8 `w1` activations) vs `STRATA_NC_MXFP4_VNNI=0` (FP32 exact).
   - Identify any remaining FP32-stored intermediate buffers or bandwidth-bound FP32 ops in `nc_engine.cu` / `nc_kernels.cu` where FP16/BF16 saves VRAM or GDDR6 bandwidth with negligible KL (`< 0.002`) — verify with `NC_KL_DUMP` + `8/8` agent eval + PatchEval discriminators!

9. **Selective Dense / `output.weight` Quantization (`UD-Q4_K_XL` Hybrid Experiment):**
   - Keep **100% lossless native MXFP4 routed experts + `Q8_0` attention/router**, and test quantizing *only* the `816 MiB` `output.weight` (`Q8_0 → Q6_K / Q5_K`, saving `~2.0–2.5 ms/tok` = `+3.5 tok/s`!) and optionally `dense`/`shared` projections (`Q6_K`, saving another `~2–3 ms/tok`).
   - Strict gate: KL divergence + `8/8` agent eval + `5/6` PatchEval discriminators (`narwhals-3864`!).

10. **Evaluate `NemoChonk-Nano-95B-Compact.strata` (`35.5 GiB` `.strata`) — Biggest Pure `T=1` Jump Toward `50+ tok/s`:**
    - Cuts GPU dense bytes (`4.59 GB → ~2.6–3.0 GB` → GPU floor **`52–58 tok/s`**!) AND expands 8 GB VRAM expert cache (`560 → ~900–1,000+` slots, VRAM hit `38% → 55–65%`, drastically cooler CPU!).
    - Strict gate: Check KL (`~0.067` published) + full `8/8` `llama-agent-eval` + all `6` PatchEval discriminator tasks (`t0..t9` incl. `narwhals-3864`). Only adopt if coding quality holds with zero meaningful regression; otherwise log in `docs/evaluated-alternatives.md`.

11. **Full `20/20` Cooled PatchEval Benchmark:**
    - Once Stage 1 (and any passing Stage 2) optimizations are locked in, run a full cooled `20/20` PatchEval suite (`t0..t19`) for an apples-to-apples quality & wall-time comparison against `Qwen4-35B-A3B` (`16/20` @ 3.7 h) and hosted `DeepSeek-V4.1-Flash` (`17/20`).

---

## 5. Non-Negotiable Benchmarking House Rules (`AGENTS.md`)

- **KV & Attention baselines:** Always keep `q8_0` (`int8`) KV cache and flash attention ON unless explicitly testing an alternative.
- **Strict per-arm cooldowns:** NEVER run back-to-back benchmark arms or PatchEval tasks without cooling down to identical start temperatures (**`SEN6 <= 56.0 °C`** AND **`CPU <= 62.0 °C`**), starting from a fresh copy of `profiles/nemochonk-nano-95b-eprof.bin`, and logging per-run GPU W, `SEN6` start→end, and 400 MHz CPU brake seconds (`pmax <= 650 MHz`).
- **Upstream GitHub rules:** Always follow Strata's `CONTRIBUTING.md` (`[Engine]`/`[Benchmark]` title prefix, exact repro commands, isolated before/after evidence, `reproduced locally` vs `unconfirmed static analysis`, `check_isa_guard.py` 0 violations). Confirm with the user before posting/editing public GitHub issues/PRs unless explicitly waived in that session.
- **Decision log:** Record every researched-and-skipped or tested-and-rejected idea (with exact numbers & revisit triggers) in [`docs/evaluated-alternatives.md`](evaluated-alternatives.md).

---

## 6. First-5-Minutes Orientation Commands for the Fresh Session

```bash
# 1. Check replies / CI status on our upstream PRs & issues
gh pr view 10407 10408 --repo Niko1221/Strata --json number,state,statusCheckRollup,comments
gh issue view 10390 10391 10406 --repo Niko1221/Strata --json number,state,comments
gh pr view 10138 --repo Niko1221/Strata --json state,headRefOid,mergeable

# 2. Verify local Track A worktree, unit tests, and ISA guard
git -C ~/DEV/AI/engines/Strata-track-a log -n 3 --oneline
~/DEV/AI/engines/Strata-track-a/build/nc_unit_test
python3 ~/DEV/AI/engines/Strata-track-a/tools/check_isa_guard.py ~/DEV/AI/engines/Strata-track-a/build/strata-nemochonk

# 3. Smoke-test daily launcher (start + stop)
./launchers/nemochonk-nano-95b-strata-serve.sh
./launchers/nemochonk-nano-95b-strata-serve.sh stop

# 4. Read full Track A engineering report for deep context
#    docs/2026-12-20_track-a_nemochonk-optimizations.md
```
