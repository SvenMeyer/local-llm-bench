# Handover: NemoChonk-Nano-95B & `strata-nemochonk` — Round 3 Roadmap (2026-12-20)

## 1. Current Verified State (Ready to Use Daily with `pi` v1.10.0)

- **Daily launcher (smoke-tested & pushed to `main` `bd352a5`):**
  [`launchers/nemochonk-nano-95b-strata-serve.sh`](../launchers/nemochonk-nano-95b-strata-serve.sh) (profile: [`profiles/nemochonk-nano-95b.json`](../profiles/nemochonk-nano-95b.json))
  - Model: `NemoChonk-Nano-95B-A7B-Preview` `UD-Q4_K_XL` (`53.38 GB`, lossless MXFP4 + Q8_0 dense) + official 1-layer **`NemoChonk-Nano-95B-A7B-DMTP5.strata`** (`1.08 GB`, `~/DEV/AI/models/nemochonk-strata/NemoChonk-Nano-95B-A7B-DMTP5.strata`).
  - Engine: `~/DEV/AI/engines/Strata-track-a/build/strata-nemochonk` (branch `track-a-opt` commit `ebc171b`, `0` ISA guard violations, `nc_unit_test` ALL PASS).
  - Defaults: `131k` elastic `q8_0` KV (`--kv-init 4096 --vram-reserve-gb 0.35`), **`529/14848` trunk VRAM slots** (`~225–253 MiB` free), `--mtp 1 --mtp-depth 3 --mtp-adaptive 1`, `--lookup 3 --lookup-max-t 5`, `--cuda-graph 1`, `--cpu-threads 10`, `STRATA_NC_CPU_SIGNAL=1`, `STRATA_NC_GPU_MXFP4_SPARSE_W2=1`, `STRATA_NC_MTP_VRAM_MIB=0`, `STRATA_NC_MTP_SHORT_VOCAB=65536`.
- **Verified Benchmarks (cooled `SEN6 <= 56 °C`, `gpu_unlock` active on `0000:01:00.0`, ambient ~25.5 °C):**
  - `CODE_NEW`: **`44.88 tok/s`** (`+51.3%` vs vanilla `29.66`) | `PROSE`: **`34.45 tok/s`** (`+25.0%`) | `CODE_EDIT`: **`70.13 tok/s`** (`+135.8%`, exact SHA `adffff8818be`) | PatchEval-sampled: **`38.84 tok/s`** (`+34.3%`)
  - Sustained 4.5k `reasoning_effort=high`: **`23.36 tok/s`** (`~1.9×` vs baseline, `96%` @ `7001 MHz` P3)
  - Full `8/8` `bench/llama-agent-eval.py`: **`8/8 PASS`**, `0` bad calls, `17.5 min` active wall (`3.09×` faster than `54.0 min` baseline), `42.2%` live draft acc (`6,790/16,105`)
  - Cooled BenchKit PatchEval (`pi` v1.10.0): **`4/4 PASS`** (`t8` `33.98 t/s`, `t9` `29.34 t/s` peak **`50.31 t/s`**, `t7` `23.59 t/s`, unseen `t10 pypdf-3982` `20.06 t/s`), **`145/145` clean `pi` tool calls (`0` errors)**; cumulative **`10/11` (`90.9%`)** on `t0..t10`
  - Teacher-forced KL (`NC_KL_DUMP`, 512 code+prose tok): **`0.00121` mean** (`0.000086` med), `100.0%` top-5, **`0/291` high-conf (>90%) flips**
  - `Compact.strata` (`35.53 GiB`, downloaded & SHA-256 verified): tested and **not adopted** (`~2×` slower on 8 GB AVX2 — `24.4` CODE / `31.8` EDIT / `11.7` sustained; documented in [`docs/evaluated-alternatives.md`](evaluated-alternatives.md)).
- **Full Round 2 Report:** [`docs/2026-12-20_track-a-round2_nemochonk-dmtp5-sparse-gpu.md`](2026-12-20_track-a-round2_nemochonk-dmtp5-sparse-gpu.md)

---

## 2. Upstream Status on `Niko1221/Strata` (All Green CI!)

Check comments & CI on these at the start of the next session (`~/DEV/AI/engines/Strata-upstream-prs` is the clean PR staging clone with `origin=Niko1221/Strata` and `fork=SvenMeyer/Strata`):

| PR / Issue | Target | Status / CI | Contents |
|---|---|---|---|
| **PR `#10407`** | `main` | `OPEN`, `MERGEABLE`, `check: SUCCESS` | Fix GPU sampling / `top_k` histogram & `step_mtp_impl` CPU-sampler fallback (`+38%` to `+111%` sampled decode) |
| **PR `#10408`** | `main` | `OPEN`, `MERGEABLE`, `check: SUCCESS` | Fix `--port` server losing `--expert-profile` on SIGTERM/SIGINT (`eng.unload()`) |
| **PR `#10436`** | `main` | `OPEN`, `MERGEABLE`, `check: SUCCESS` | Fix Gen4 x8 / laptop ASPM Gen1 cold-prefill probe (`+3.5×` PP), reclaim `57 MiB` unused KQ scratch on MXFP4, emit `draft_n`/`lookup_*` HTTP timings, add `STRATA_NC_MTP_SHORT_VOCAB` |
| **PR `#10438`** | `main` | `OPEN`, `MERGEABLE`, `check: SUCCESS` | Fused `85.6%`-sparse MXFP4 `w2_col` (CPU AVX2 pure-FP32 + runtime AVX-VNNI + GPU VRAM 0-VRAM) & `OPT_BUDGET` (+ remainder slots) |
| **PR `#10138`** | `main` | `OPEN` (`CONFLICTING`) | Commented with exact 3 `#10138`-only GGUF+`DMTP5.strata` / `DFlash2` bugfixes (stale `gpu_buckets` `0x91` crash, mixed-pool OOM + `126 MiB` scratch skip, `--port` DFlash2 dispatch) |
| **Issues `#10390`, `#10391`, `#10406`** | — | `OPEN` | Replied to `@satwareAG-ironMike` on `#10391` & cross-linked `#10436` on `#10390` |

**Queued follow-up PR (once `#10438` merges or if maintainers want it earlier):**
- **GPU in-place `Q8_0` ReLU²-sparse `w2` (`STRATA_NC_GPU_SPARSE_W2`)** from `Strata-track-a` (`nc_kquant_kernels.cu`, 0 extra VRAM, `2.99×` on `dense_w2` / `1.29×` on `shared_w2`).

---

## 3. Next-Session Optimization & Evaluation Plan (Round 3)

Once we check upstream PR review comments (and rebase onto a new official Strata release once `#10407`/`#10408`/`#10436`/`#10438`/`#10138` land), here are the highest-leverage ideas left to test:

1. **Thermal-Aware Pacing for Zero-Brake Marathon Runs (Highest Real-World Impact on Dell XPS 15!):**
   - On `t8-scheduler` (`agent-eval`) and `t10 pypdf-3982` (`PatchEval`), **31–39% of wall time** was spent in Dell's `400 MHz` EC CPU thermal brake (`SEN6 >= 65–66 °C`), dropping speed from `30–45 tok/s → 9–11 tok/s`.
   - **Ideas to test:**
     - Dynamic CPU thread stepping inside `CpuMxfp4Pool` (or env-driven `SEN6` monitor): drop active worker threads `10 → 6 → 4` when `SEN6 >= 63 °C` (or test static `--cpu-threads 6` vs `10` on the 4,500-tok sustained benchmark!).
     - Tiny adaptive inter-token sleep (`2–4 ms`) when `SEN6 >= 63.5 °C` to hold `SEN6` strictly below the `65 °C` EC hysteresis cliff (`0%` 400 MHz brake!) — measure whether steady `~26–30 tok/s` zero-brake beats `23.4 tok/s` sawtooth!
2. **Faster Zero-VRAM / Tiny-VRAM `Draft32K` MXFP4 Shortlist for GGUF Trunks (`+10–15%` Lossless on `CODE`/`PROSE`!):**
   - Right now `STRATA_NC_MTP_SHORT_VOCAB=65536` slices Tekken rows `0..65535` of `Q8_0` `output.weight` (`1.25 ms` per draft token, 0 extra VRAM), while `Compact.strata`'s frequency-sorted MXFP4 `Draft32K` runs in **`0.30 ms`**.
   - **Idea:** Build a **frequency-ordered 32k MXFP4 shortlist** at startup directly from `UD-Q4_K_XL`'s `output.weight` (using the exact 32k token IDs from `Compact.strata` or Tekken merge ranks — takes `0.15 s` and only `51 MiB`, or even `16k` = `25 MiB` = **`0.15 ms`**!), cutting `3×` draft `lm_head` from `3.75 ms → 0.45–0.90 ms` (`~+3–5 tok/s`, pushing `CODE_NEW` toward **`48–50+ tok/s` 100% lossless**!).
3. **`pi` v1.10.0 Interactive / Code-Mode Evaluation + Full `20/20` PatchEval Completion:**
   - Complete the remaining 9 unseen cooled PatchEval tasks (`t11..t13, t15..t19`) to get a full `20/20` score on `UD-Q4_K_XL + DMTP5.strata` (currently `10/11` on `t0..t10`, `0/1` on `t14`).
   - Test `pi` v1.10.0 directly in **code mode** (if enabled via extension/flag) against `NemoChonk-Nano-95B` to see how well it handles `pi`'s new code-mode tool schema without a harness adapter.
4. **Stage 2 Selective Quantization Experiment (Only If Targeting `50+ tok/s` Pure `T=1`):**
   - Test quantizing `UD-Q4_K_XL`'s `output.weight` (`816 MiB` `Q8_0` → `Q6_K` `620 MiB` or `Q4_K` `440 MiB`) in-memory at load time -> frees **`200–375 MiB` VRAM (`+60–115` extra trunk MXFP4 expert slots -> `590–645` slots!)** AND cuts target `lm_head` latency from `5.0 ms → 2.5–3.7 ms`, gated strictly on `NC_KL_DUMP` (`< 0.005` KL) + `8/8` agent eval + PatchEval discriminators!
5. **Re-baseline on Official Strata Release:**
   - Once `#10407`, `#10408`, `#10436`, `#10438`, and `#10138` merge into `Niko1221/Strata:main`, switch our launcher from `Strata-track-a` to a clean upstream build so we no longer carry local patches!

---

## 4. Session-Start Checklist (House Rules)

- Check RTX 40xx GPU-unlock kernel active: `lsmod | grep gpu_unlock` & `cat /sys/module/gpu_unlock/parameters/targets` → `0000:01:00.0`.
- Always state **expected wall time AND absolute local-time ETA** before starting any benchmark/evaluation, and **first report outcome, benchmark numbers, and insights** after each run completes before moving on.
- Enforce strict per-arm / per-task cooldowns (`SEN6 <= 56 °C`, `CPU <= 62 °C`), `q8_0` KV + flash attention ON, 1 Hz telemetry with `clocks.mem` & `pstate`.
- Golden directories (`Strata`, `Strata-0.2.35`, `Strata-nemochonk`) remain strictly read-only.
