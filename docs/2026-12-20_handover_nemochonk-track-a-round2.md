# Fresh-Session Handover: Pushing `NemoChonk-Nano-95B` Toward `50+ tok/s` (Track A Round 2 & Track B)

**Date:** 2026-12-20  
**Target Hardware:** Dell XPS 15 9530 — RTX 4070 Laptop 8 GB (`sm_89`, `35 W` sustained TDP, `170.1 GB/s` cold GDDR6, `12.7 GB/s` PCIe 4.0 x8) + i7-13700H (6P+8E, AVX-VNNI) + 125 GB DDR5 (`55.7 GB/s`).  
**Current Daily Driver State (Verified & Live in Launcher):**
- Binary: `~/DEV/AI/engines/Strata-track-a/build/strata-nemochonk` (git worktree on branch `track-a-opt`, based on PR `#10138` `5f988b2`; golden control `~/DEV/AI/engines/Strata-nemochonk/` at `04693a0` untouched).
- Launcher: [`launchers/nemochonk-nano-95b-strata-serve.sh`](../launchers/nemochonk-nano-95b-strata-serve.sh) (`STRATA_NC_CPU_SIGNAL=1`, `THREADS=14`, `--ctx 131072 --kv q8_0 --elastic 1 --kv-init 4096 --vram-reserve-gb 0.35 --chunk 1024 --cuda-graph 1 --lookup 3 --lookup-max-t 5`).
- Verified Cooled Performance (`UD-Q4_K_XL`, `q8_0` KV):
  - Pure `T=1`: **`36.4–36.8 tok/s`** (`+15.3–24.4%` vs stock)
  - General coding (`--lookup 3`): **`37.7 tok/s`** greedy / **`36.7 tok/s`** PatchEval-sampled / **`33.9 tok/s`** `top_k=20`
  - Verbatim code edits (`--lookup 3`): **`80.0 tok/s`** greedy (`+37.6%`, exact SHA-256) / **`73.9 tok/s`** sampled (`+111.5%`) / **`40.5 tok/s`** line-numbered (`+15.7%`)
  - Real 4-task `llama-agent-eval` (`top_k=20, min_p=0.0`): **`27.54 tok/s`** (`4/4 PASS`, `0` bad calls, `2.09×` vs stock `04693a0`, `2.7%` brake)
- Upstream issues/comments already filed on `Niko1221/Strata`: `#10390` (comment), `#10406` (new issue), `#10391` (comment), `#10138` (PR comment).

---

## Why `T=1` Stopped at `36.8 tok/s` — The Exact Physics Budget to `50+ tok/s`

On `UD-Q4_K_XL` at `35.0 W` (`170.1 GB/s` sustained GDDR6):
- Every `T=1` token currently reads **`~4.42 GB` of GPU weights** after our GPU `Q8_0` `dense_w2`/`shared_w2` sparsity optimization (`4.92 GB` dense+routed minus `~0.50 GB` skipped zero columns in `dense_w2` + `shared_w2`) → **`~26.0 ms/tok` (`38.5 tok/s` GPU floor)**.
- Meanwhile, `80.0 tok/s` on `CODE_EDIT` proves that **whenever speculation amortizes the `4.42 GB` GPU weight read across `2–4` tokens (`T=3..5` verify), the hardware ALREADY runs at `65–80+ tok/s`!**

Therefore, crossing **`50+ tok/s` on general coding/prose** (not just code edits) requires pulling **BOTH** levers:
1. **Shrink per-token GPU bytes read (`4.42 GB → ~2.5–3.2 GB` = `45–55 tok/s` pure `T=1`!)** — lossless GPU sparsity + testing compact dense quantizations (`Compact.strata` / `Q4_K`/`IQ4_XS` dense weights).
2. **Raise non-edit speculative acceptance with `< 4 ms` draft cost** — unlocking `1.5–2.0×` amortization on general code & prose where `--lookup 3` has low hit rates!

---

## Prioritized Next-Session Roadmap (Ordered by Expected ROI)

### Priority 1 — GPU VRAM Routed MXFP4 `w2` `85.6%`-Sparse Column-Major Kernel (100% Lossless, `0` Extra VRAM)
- **Why:** We already proved routed MXFP4 `w2` activations are **`85.61%` exact zeros** (`blk32_allzero = 6.95%`), and our CPU `w2_col` kernel gave a `1.85×` CPU win. On GPU, the `~0.33 GB/tok` of VRAM-resident routed experts (`532–616` slots) STILL reads `100%` of `w2` (`~0.165 GB/tok`) densely!
- **Plan:** Repack VRAM-resident MXFP4 `w2` slots into column-major block-32 layout on promotion (or store `w2_col` directly in the VRAM slot pool — identical byte size, `0` extra VRAM!) and skip zero intermediate activations in the GPU routed-expert `w2` kernel (`nc_mxfp4_moe_w2` for `T=1` and union-zero for `T=2..6`).
- **Expected gain:** `-0.8 to -1.1 ms/tok` pure GPU savings (`+1.5 to +2.0 tok/s` on `T=1` and `+3–5 tok/s` on verify), **100% lossless**.

### Priority 2 — Evaluate `NemoChonk-Nano-95B-Compact.strata` (`35.5 GiB` `.strata`) Quality & Speed (**Biggest Single `T=1` Leap Toward `45–50 tok/s`!**)
- **Why:** `UD-Q4_K_XL` keeps `4.59 GB` of GPU dense weights in `Q8_0` (`816 MiB` `output.weight` alone takes `5.03 ms` every single token!). A `.strata` compact build (`~35.5 GiB` total, mixed `S4_K`/`S3_K`/`S2_E8P` + tighter dense codecs, KL `~0.067`) cuts **BOTH**:
  1. Dense GPU bytes read per token (`4.59 GB → ~2.6–3.0 GB` → GPU floor jumps from `38.5` → **`52–58 tok/s`**!)
  2. Expert footprint in VRAM → **`+40–80%` more VRAM expert slots** on 8 GB (`560 → ~900–1,000+` slots, raising VRAM hit rate from `38% → 55–65%` and drastically cutting CPU heat!).
- **Plan:**
  1. Check if `Compact.strata` is available on HuggingFace (check `Strata#10329` / `#10358` / `#10138` links) and whether our Track A kernels (`GPU sparse w2`, `step_mtp_impl` GPU sampling, `CPU_SIGNAL=1`) apply cleanly to `.strata` tensors.
  2. Run cooled speed + **exact quality gate**: full `8/8` `llama-agent-eval` AND the `6` PatchEval discriminator tasks (`t0..t9` incl. `narwhals-3864`) to verify **zero quality regression** vs `UD-Q4_K_XL`'s `9/10` (`5/6` discriminators)! If quality drops, reject and log in `docs/evaluated-alternatives.md`; if quality holds, this could hit **`45–52+ tok/s` pure `T=1`** and **`90+ tok/s`** code edits!
  - *Alternative lossless-adjacent option if `.strata` hurts quality:* Custom hybrid GGUF keeping 100% lossless native MXFP4 experts + `Q8_0` attention/router, while quantizing ONLY `output.weight` (`816 MiB` → `Q6_K`/`Q5_K`/`Q4_K_M`, saving `2–2.5 ms/tok` = `+3.5 tok/s`!) and `dense`/`shared` projections (`Q6_K`, saving another `~2–3 ms/tok`!). Verify KL & PatchEval quality strictly!

### Priority 3 — Make Speculative Drafting Fast on General Coding/Prose (`draft32k` Shortlist for `DFlash2-Q4` or MTP Head)
- **Why:** Why did `DFlash2-Q4 + host-zc` (`0.55 GiB`) lose on 8 GB? Two exact numbers from Round 2:
  1. Draft latency was **`~15 ms`** because every draft step multiplied the full `816 MiB` `Q8_0` `output.weight` (`5.0 ms`!) + 5 BF16/Q4 layers.
  2. Wiring Strata's existing **`draft32k` vocabulary shortlist** (already implemented in `nc_engine.cu` for MTP!) into DFlash2 cuts `output.weight` draft cost from `5.0 ms → ~0.6 ms` (`-4.4 ms/draft`), dropping total draft latency from `15 ms → ~8–9 ms` (or `< 5 ms` with depth 3).
  3. Also monitor HuggingFace / `Niko1221/Strata#10138` for any official or community **1-layer MTP head** or distilled **1–2 layer DFlash2** for `NemoChonk-Nano-95B` (which would take `< 250 MiB` VRAM and `< 3 ms` draft time → **`50–60+ tok/s`** on general code!).

### Priority 4 — Decode/Verify-Time DDR5 + PCIe Cold-Expert Overlap (`STRATA_NC_DECODE_PCIE_SPLIT=1`)
- **Why:** During `T=2..6` speculative verify (and 64k–128k long-context decode when VRAM slots shrink via `--elastic 1`), CPU handles 4–6 cold experts/layer over `55.7 GB/s` DDR5 while the `12.7 GB/s` PCIe 4.0 x8 link sits completely idle!
- **Plan:** Stream 1–2 cold experts/layer over pinned PCIe H2D (`STRATA_NC_PIN_COLD` is already pinned!) to GPU Tensor Cores in parallel with CPU AVX-VNNI computing the remaining cold experts. Adds `+22%` effective memory bandwidth (`55.7 + 12.7 = 68.4 GB/s`) during verify and long-context decode, AND offloads heat from CPU to GPU.

### Priority 5 — Sustained Thermal Tuning for Marathon Nonstop Reasoning + Full `20/20` PatchEval
- **Why:** On interactive `llama-agent-eval` (`t1, t3, t4, t5`), Track A ran at **`27.54 tok/s`** (`2.09×` vs stock) with only `2.7%` brake. On 5-min zero-pause nonstop reasoning (`7,168` consecutive tokens), `GPU 31.4 W + AVX-VNNI` crossed Dell XPS 15's `~48 W` `QE10` steady wall after `~105 s` (`40.8–47.5%` brake).
- **Plan:**
  1. Test a **zero-sudo** `THREADS=6` (6 P-cores only or 4P+4E) & `STRATA_NC_CPU_SIGNAL=0` vs `=1` matrix on the 5-min nonstop test, plus check if our proven Qwen3.8 **`24 W` GPU power cap** (`1200/5501 MHz`) eliminates 400 MHz CPU braking on marathon PatchEval runs (bringing 5-min nonstop sustained from `21.5 → 26–28+ tok/s`!).
  2. Run the remaining `t10..t19` PatchEval tasks (or a fresh full `20/20` cooled PatchEval run) on our Track A binary so we have a complete `20/20` apples-to-apples score + wall-time comparison against `Qwen4-35B-A3B` (`16/20`).

### Priority 6 — Clean Upstream PR Submission After `Niko1221/Strata#10138` Merges
- **Wait trigger:** Monitor `gh pr view 10138 --repo Niko1221/Strata` (plus replies on `#10390`, `#10406`, `#10391`).
- **Split `track-a-opt` into 4–5 clean, single-purpose PRs** (all passing `nc_unit_test` + `check_isa_guard.py`):
  1. **PR A (`[Engine]` Bug Fixes):** `step_mtp_impl` GPU `forward_and_sample` fallback + GPU 256-bin `top_k` histogram in `nc_filter_logits_f32` + `default_top_p = 1.0f` (`#10390`).
  2. **PR B (`[Engine]` Server & PCIe):** `--port` `SIGTERM` `eng.unload()` (`--expert-profile` persistence) + `--port` `!opts.dflash2_dir.empty()` (`#10406`) + PCIe 4.0 x8 auto cold-prefill (`gbps >= 10.0`).
  3. **PR C (`[Engine]` CPU Sparsity + AVX-VNNI):** Fused single-phase `w1 + clamped_relu2 + sparse w2_col` + isolated AVX-VNNI TU (`STRATA_NC_SPARSE_W2`, `STRATA_NC_MXFP4_VNNI`).
  4. **PR D (`[Engine]` GPU Sparsity + Non-Uniform Budget):** In-place GPU `Q8_0` `ReLU²`-sparse `w2` (`STRATA_NC_GPU_SPARSE_W2`) + greedy `eprof` non-uniform VRAM budgets (`STRATA_NC_OPT_BUDGET`).
  5. **PR E (`[Engine]` `SuffixDrafter` `ShadowCodec`):** Tekken tokenizer callback wiring for line-numbered & JSON-escaped edits.

---

## Quick Orientation Commands for Next Session
```bash
# 1. Check current upstream PR/issue status
gh pr view 10138 --repo Niko1221/Strata --json state,headRefOid
gh issue view 10390 10391 10406 --repo Niko1221/Strata --json number,state,comments

# 2. Inspect our Track A worktree & commit history (never modify Strata-nemochonk 04693a0!)
git -C ~/DEV/AI/engines/Strata-track-a log -n 3 --oneline
~/DEV/AI/engines/Strata-track-a/build/nc_unit_test
python3 ~/DEV/AI/engines/Strata-track-a/tools/check_isa_guard.py ~/DEV/AI/engines/Strata-track-a/build/strata-nemochonk

# 3. Start/stop daily driver server
./launchers/nemochonk-nano-95b-strata-serve.sh
./launchers/nemochonk-nano-95b-strata-serve.sh stop
```
