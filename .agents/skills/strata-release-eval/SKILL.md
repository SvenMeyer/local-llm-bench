---
name: strata-release-eval
description: >-
  End-to-end release evaluation playbook for new Niko1221/Strata releases on this
  RTX 4070 Laptop 8 GB + i7-13700H + 128 GB RAM workstation. Activate whenever
  the user says "new Strata release", posts a Niko1221/Strata release/tag URL,
  or asks to check PRs, update Strata, and benchmark Qwen4-35B-A3B and
  NemoChonk-Nano-95B on a new Strata version.
---

# Strata Release Evaluation Playbook

Run this workflow when a new `Niko1221/Strata` release ships. Focus strictly on **Qwen4-35B-A3B (`q4_lite`)** and **NemoChonk-Nano-95B (`ncx`)** — skip DeepSeek-V4.1 and Meta Muse-Glimmer 1.5 (hardware-mismatched on 8 GB VRAM; see `docs/evaluated-alternatives.md`).

Always follow repository house rules in `AGENTS.md`:
- Verify `gpu_unlock` is active (`0000:01:00.0`) before benchmarking.
- Keep **8-bit (`int8` / `q8_0`) KV cache** and **flash attention ON**.
- Before starting any benchmark suite, state **expected wall time AND absolute local-time ETA**; after it completes, report a concise summary of results and insights.
- Enforce **`SEN6 <= 56 °C` and `CPU <= 62 °C`** cooldowns before every run and log GPU W, `SEN6` start→max, and brake seconds.

## Step 1 — Preflight & PR Audit (~15 s)

Run the automated preflight script:
```bash
python3 bench/strata-release-preflight.py --target <vX.Y.Z>
```

Check:
1. `gpu_unlock` loaded for `0000:01:00.0` (warn user if missing).
2. Read latest `docs/*handover*strata*.md` for active PR numbers and previous baselines.
3. For each open `@SvenMeyer` PR on `Niko1221/Strata`:
   - Check if it was merged or fixed by another commit in `vPREV..vNEW` — if superseded, close it cleanly referencing the upstream commit.
   - Check for maintainer comments or review requests and address them.
4. Check `strata-feed.json`: confirm whether `shape_engines` for `q4_lite` and `nemochonk` were actually bumped or left on an older version (like `#11057`).
5. **Early-exit gate:** If `git log vPREV..vNEW` has **zero** commits under `engine/src/{core,kernels,program,q4lite,nemochonk}`, report that clearly to the user and skip redundant builds/benchmarks unless they ask otherwise.

## Step 2 — Free GPU, Update Official Binaries & Build Patched Source

1. Stop any running LLM servers (`./serve.sh <name> stop` / `./launchers/qwen4-35b-strata-official-serve.sh stop`) so VRAM is free (~40 MiB used).
2. Update Strata CLI & official engines:
   ```bash
   strata update --yes && strata --version
   ```
   If `nemochonk` engine version bumped, download `strata-nemochonk-<VER>-linux-x86_64-cuda-cuda13.tar.gz` into `~/DEV/AI/engines/strata-nemochonk-official-<VER>/`.
3. Fast-forward `~/DEV/AI/engines/Strata` to `origin/main` (`vNEW`), create clean detached worktrees for any still-open Qwen4 and NemoChonk PRs, and cherry-pick them cleanly:
   - **`ncx` (`sm_89-real`):**
     ```bash
     cmake -S engine/src/nemochonk -B build-ncx -DCMAKE_BUILD_TYPE=Release -DCMAKE_CUDA_ARCHITECTURES=89-real
     cmake --build build-ncx -j16 --target ncx ncx_cpu_expert_test
     ./build-ncx/ncx_cpu_expert_test ~/DEV/AI/models/nemochonk-strata/NemoChonk-Nano-95B-A7B-Compact.strata --n-acc 36 --n-bench 120 --threads 1,8,14 --iters 3 --gpu
     ```
   - **`q4_lite` (`sm_89`):**
     ```bash
     cmake -G Ninja -S engine -B build-q4 -DCMAKE_BUILD_TYPE=Release -DSTRATA_ENABLE_CUDA=ON \
       -DSTRATA_GEOMETRY=q4_lite -DSTRATA_NATIVE_EXPERTS=ON -DSTRATA_Q6K_EXPERTS=ON \
       -DSTRATA_PORTABLE=OFF -DSTRATA_BUILD_TESTS=OFF -DSTRATA_BUILD_NEMOCHONK=OFF \
       -DSTRATA_BUILD_GLIMMER=OFF -DSTRATA_BUILD_HY4=OFF -DSTRATA_BUILD_HY4_FLASH=OFF \
       -DSTRATA_BUILD_INKLING2=OFF -DSTRATA_BUILD_LING32=OFF -DCMAKE_CUDA_ARCHITECTURES=89
     cmake --build build-q4 --target strata -j12
     ```
     Build the companion unpatched `strata-stock` quickly by checking out the 1–2 PR-touched files at `vNEW`, rebuilding `strata`, copying to `build-q4/strata-stock`, and restoring `HEAD`.
4. Run cleanroom checks on every built binary:
   ```bash
   python3 tools/check_no_ggml.py --sources
   python3 tools/check_no_ggml.py <binary>
   python3 tools/check_no_mmq.py <binary>
   python3 tools/check_isa_guard.py <ncx_binary>
   ```

## Step 3 — Run Cooled 2-Pass Reversed ABBA Benchmarks

Keep CPU/GPU completely idle while each suite runs. State expected wall time + local ETA before launching each suite, and summarize results afterward:

1. **Suite 1 — Qwen4-35B-A3B (`GSQ-RCO IQ3_XXS`, 256K `int8` KV, DFlash-2, ~20–28 min):**
   ```bash
   python3 -u bench/strata-release-qwen4-abba.py --tag <vNEW> \
     --bin-official <official_q4_lite_strata> \
     --bin-stock    <worktree>/build-q4/strata-stock \
     --bin-patched  <worktree>/build-q4/strata-patched
   ```
   Check logs for PCIe probe (`12.6–12.7 GB/s`), `CpuMoeMissPool` calibration (`pcie_frac`, `us/expert`, `GB/s`), VRAM slot count, greedy hash, 5.3K prefill, and `0` braked requests.
2. **Suite 2 — NemoChonk-Nano-95B (`Compact.strata` + `DMTP5.strata`, 128K `--kv q8_0`, ~18–24 min):**
   ```bash
   python3 -u bench/strata-release-ncx-abba.py --tag <vNEW> \
     --bin-official ~/DEV/AI/engines/strata-nemochonk-official-<VER>/strata-nemochonk \
     --bin-patched  <ncx_worktree>/build-ncx/ncx
   ```
   Verify `bench` (1K/4K PP + 128t TG) and `spec2` (plain vs spec + `T1..T4` window latency ms) across `official-fp32`, `fp32`, `avx2q`, and `vnni`.

## Step 4 — Upstream Bug Fixes & PR/Issue Hygiene

If any regression or bug is observed during testing:
1. Search existing `Niko1221/Strata` issues/PRs first to avoid duplicates.
2. Isolate root cause, implement a minimal single-area fix (`<= 15` files, `<= 600` lines, zero new env-var soup), add a unit test, verify with cleanroom checks + cooled 2-pass ABBA.
3. File the issue (matching `.github/ISSUE_TEMPLATE/bug_report.yml`) and open a PR from `fork` (`SvenMeyer/Strata`) matching `.github/pull_request_template.md` verbatim — verify `check: SUCCESS` after posting.
4. Post updated `vNEW` validation receipts on any still-open PRs (never rebase/force-push after review begins).

*Note:* If the user did not explicitly pre-authorize unattended GitHub posting in the current session, confirm with them before posting/editing public GitHub issues or PRs per `AGENTS.md`.

## Step 5 — Update Local Configs & Handover

1. Update `launchers/qwen4-35b-strata-official-serve.sh`, `launchers/nemochonk-nano-95b-strata-serve.sh`, and `launchers/qwen38-flash-next-strata-serve.sh` to the winning binaries, Control version, and flags.
2. Smoke-test the updated Qwen4 launcher (verify `391` answer and VRAM headroom), then stop it so the GPU is left clean.
3. Write `docs/YYYY-MM-DD_handover_strata-<vNEW>-benchmarks-and-prs.md` summarizing PR status, ABBA tables, winning configs, and active worktrees.
