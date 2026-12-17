# Handover — Sustained Coding-Agent Optimization on 8 GB VRAM (`2026-12-17`)

*Start fresh sessions in **`~/DEV/AI/local-llm-bench/`** (`main` @ latest). North Star: **optimize for sustained, warm, long-context coding-agent runs** (`pi 1.10.0` + PatchEval on real codebases), where avoiding Dell XPS 15 `SEN6` braking, maintaining high 30k–179k throughput, and zero KV overflows matter far more than ±1–2% cold short-prompt noise.*

---

## 1. Environment & Repository Map

- **Hardware:** Dell XPS 15 9530 — Intel i7-13700H (6P+8E, AVX-VNNI), NVIDIA RTX 4070 Laptop **8 GB** (`sm_89`, driver `620.70.06`, CUDA `13.4.92` / UMD `13.5`, PCIe 4.0 x8 @ `12.7 GB/s`, steady `34.3–35.0 W` TDP), **125 GB RAM**, Manjaro Linux (Btrfs `/home`, THP `[always]`, `vm.nr_hugepages = 0`, `platform_profile = balanced`). Desktop runs on Intel iGPU (`~26 MiB` used on NVIDIA GPU when idle).
- **Primary repo:** `~/DEV/AI/local-llm-bench/` (launchers, profiles, benchmarks, reports, patches, structured data).
- **Third-party engines (outside repo):** `~/DEV/AI/engines/`:
  - **`Strata/`** @ tag `v0.2.32` (`5b5df5c20`, engine `0.1.81`) + local patch [`patches/strata-v0232-cuda-serve-ubtree-t8.patch`](../patches/strata-v0232-cuda-serve-ubtree-t8.patch) applied to `engine/src/core/verify.cpp` (reported upstream as [`Niko1221/Strata#9985`](https://github.com/Niko1221/Strata/issues/9985)):
    - `build-q4-native/strata`: native `q4_lite` (`sm_89`, `-march=native`) for **Qwen4-35B-A3B**.
    - `build-fn-native/strata`: native `flash_next` (`sm_89`, `-march=native`) for **Qwen3.8-Flash-Next (125B)**.
    - Server wrapper: `/home/sum/.local/share/strata/terminal/0.1.77/python/bin/python3.12 serve/server.py`.
  - **`BenchKit/`** (`xps15-local-patches` branch): rootless Podman + `pi 1.10.0` (`PI_PACKAGE` and `PI_VERSION` both aligned to `1.10.0` in `src/benchkit/sandbox.py`; verified containers boot & run cleanly).
  - **`datasets/patcheval-dataset/pilot-20-local1`**: 20 real Python bug-fix tasks across 12 repos (with `pygments-2828` hidden-test fix applied).
- **Models, packs & profiles:** `~/.cache/huggingface/` (all verified, 0 broken symlinks).
- **Key reports & archived data from 2026-12-17:**
  - Interactive HTML report with 7 charts: [`reports/2026-12-17_lossless-speed-sweep-report.html`](../reports/2026-12-17_lossless-speed-sweep-report.html) ([GitHub Pages](https://svenmeyer.github.io/local-llm-bench/reports/2026-12-17_lossless-speed-sweep-report.html))
  - Full Markdown report (incl. afternoon 256k & controlled `r128` vs `r208` addendum): [`docs/2026-12-17_benchmark_lossless-speed-sweep.md`](2026-12-17_benchmark_lossless-speed-sweep.md)
  - Reject / revisit decision log: [`docs/evaluated-alternatives.md`](evaluated-alternatives.md)
  - Archived controlled run data: [`data/runs/qwen38-256k-r128-vs-r208-controlled-20261217.json`](../data/runs/qwen38-256k-r128-vs-r208-controlled-20261217.json) and [`data/runs/qwen38-strata-ab-ctx-20261217.txt`](../data/runs/qwen38-strata-ab-ctx-20261217.txt)
  - Benchmarking & upstream issue rules: [`AGENTS.md`](../AGENTS.md)

---

## 2. Current Promoted Baselines & Best Agent Speeds

| Model | Start Command | Promoted Config (`int8` KV + Flash Attn) | GPU Slots / Free VRAM | 5.3k Agent Prompt | Real Agent Suite (`llama-agent-eval.py`) | Long-Context Coding (42k–159k) |
|---|---|---|---|---:|---:|---:|
| **Qwen4-35B-A3B** (`GSQ-RCO IQ3_XXS`) | `./serve.sh qwen4-35b-a3b` | `256k` KV, `--kv-resident 16384 --prefill 4096 --vram-reserve-mib 160 --pool-affinity p-cores --pool-workers 5`, DFlash2 (`--spec 6 --draft-conf 0.35`), **7 env flags** (`NATIVE_DENSE_ARENA=1 CUDA_STACK_BYTES=256 HC_SOA128=1 GDN_PIPE_T8=1 KV_STREAM_FAST=1 QSA_SPLIT_ATTN=2 PROMPT_ATTN_P2=3`), `ADAPT_FETCH=2` (default) | **3,532** / `316+ MiB` (`267 MiB` under Podman+60k) | **82.2–84.9 t/s** *(peak 91.1)* | **16/16 PASS · 69.15 t/s mean** *(peak **90.79 t/s** `t7-calc`, 88.24 `t6-lru`; 10.6% brake)* | **80.1 t/s @ 63k** (`76.7` mean, `1,429` PP) · **70.0 t/s @ 159k** (4/4 recall, 0 ov) |
| **Qwen3.8-Flash-Next** (`125B GSQ-RCO IQ3_XXS`) | `./serve.sh qwen38-flash-next` | **`256k` KV**, learned profile (`expert-profile-learned-snap.bin` + `--expert-profile-save`), `--kv-resident 16384 --vram-reserve-mib 128 --prefill auto --pool-affinity p-cores --pool-workers 5`, DFlash2 (`--spec 6 --draft-conf 0.5`), 5 env flags + `STRATA_ROUTE_PRIOR=1.5` *(candidate upgrade: **`--vram-reserve-mib 208`**, see below!)* | **1,031** / `342 MiB` post-load (`228 MiB` post-graph); **`r208`:** **983** / **`422 MiB`** (`306 MiB` post-graph) | **35.9–39.4 t/s** *(within 0.3 t/s of 64k!)* | **8/8 PASS · 28.59 t/s mean** *(0 bad calls, 83% accept; peak **45.91 t/s** `t1`)* | **0 KV overflows @ 159.5k** (`94–96%` KV VRAM hit) · `r128`: `35.4–41.8 t/s` · **`r208`: `41.4 / 41.2 / 46.7 / 44.3 t/s`** (`-3 °C SEN6`) |

---

## 3. Critical House Rules & Lessons Learned (Do NOT Repeat Mistakes)

1. **Mandatory Per-Turn / Per-Task Cooldown & Cache Controls (permanently recorded in [`AGENTS.md`](../AGENTS.md)):**
   - **Never** run back-to-back long-context turns or PatchEval tasks without cooling down to identical start temps (**`SEN6 <= 56 °C` AND `CPU <= 62 °C`**) between runs.
   - Start every benchmark comparison with **identical initial expert cache state** (restart the Strata server cleanly from `expert-profile-learned-snap.bin` between tasks/arms — takes only ~22 s and guarantees clean VRAM + zero leftover conversation-cache fragmentation).
   - Keep prompt domain/length consistent across multi-turn probes (don't mix Python code in T0–T1 with Markdown docs in T2–T3).
   - Always log per-run: `SEN6` start→end, CPU start→end, mean GPU W, braked samples (`< 21 W` or `400 MHz`), expert hit %, KV VRAM hit %, and KV overflows.
   - *Why:* An uncooled 4-turn `256k` run triggered Dell's `SEN6 >= 60 °C` hysteresis brake (`clocks_event_reasons = 0x24`, `18–19.8 W` GPU cap + `400 MHz` CPU brake) asynchronously across turns, producing completely misleading non-monotonic PP (`549 → 286 → 178 → 239`) and TG (`39.8 → 41.2 → 47.2 → 11.8`). Once controlled, prefill became cleanly monotonic (`576.6 → 534.3 → 513.1 → 490.9` on `r128`; `541.5 → 523.9 → 494.7 → 467.7` on `r208`).

2. **Key `r208` vs `r128` Discovery on Qwen3.8-Flash-Next `256k / KV_RES=16384`:**
   - **No, `r208` was NOT faster just because of Markdown files in T2–T3!** Under tightly controlled per-turn cooldowns (`SEN6 = 56 °C` start every turn, identical 5k pre-warm), `r208` (`--vram-reserve-mib 208`) beat `r128` on **ALL 4 turns**, including **identical Python-only Turn 0 (`41.4` vs `35.4 t/s`, `+16.9%`)** and **Turn 1 (`41.2` vs `35.8 t/s`, `+15.1%`)**:
     - `r128` (`1,031` slots) left only **`228–230 MiB`** post-graph free VRAM (`< 290 MiB` needed), so Strata disabled `layer-major` prefill (`layer-major off for this prompt`). That heated `SEN6` to **`64–65 °C`** during prefill, tripping Dell's CPU PL1 step-down right as decode started.
     - `r208` (`983` slots) left **`422 MiB` post-load / `306–338 MiB` post-graph free VRAM**, unlocking Strata's **`layer-major` 4,096-token super-chunk prefill**. That ran **`3 °C` cooler on `SEN6` (`61–62 °C`)** on every turn so decode ran unthrottled (`41.4 / 41.2 / 46.7 / 44.3 t/s` vs `35.4 / 35.8 / 41.7 / 41.8 t/s`), AND gives `+80 MiB` extra VRAM headroom for Podman + `pi` + 256k conversation cache!
     - Markdown docs in T2–T3 only explained the slight uptick *within* each arm (higher DFlash2 acceptance `86–89%` vs `81–82%` on Python code), not the `r208` win across every turn.
   - **Action for next session:** Test **`r208`** directly on real PatchEval (`pi 1.10.0`) — and if it performs strongly with low braking and `>= 15/20` score, promote `--vram-reserve-mib 208` as the new Qwen3.8 `256k` default!

3. **Never trust 2-minute cooled ABBA runs alone for agent workloads:**
   - `STRATA_ADAPT_FETCH=0 STRATA_VERIFY_DEVICE_HITS=1` won 2-min cooled Qwen4 ABBA by `+2.3%` (`81.73 t/s`), but forces `pcie_frac = 0.00` and drops 60k expert hit rate `94% → 84%` (~3.5× CPU miss work), worsening Dell `SEN6` heat-soak.
   - `--vram-reserve-mib 128` on 256k Qwen4 shrank from `300 MiB` idle to `251 MiB` (`<256 MiB` paging cliff) under active Podman + 60k cache; keep `160 MiB` on Qwen4 (`267 MiB` free under load).

4. **Do NOT re-test already-rejected candidates** (full table in [`docs/evaluated-alternatives.md`](evaluated-alternatives.md)):
   - Qwen4: `STRATA_UBTREE=1`, `STRATA_QSA_SPLIT_ATTN=1`, `STRATA_GR_DOWN_NOSPILL=1`, `STRATA_VERIFY_ASYNC_LAUNCH=1`, `STRATA_FUSE_WAIT=1/2`, `STRATA_HC_Q8_UP_FAST=2`, `STRATA_GDN_W64_PIPE=9/10`, `STRATA_DENSE_I8_TC_MIN_T=2`, `STRATA_DENSE_I8_TC_{K512,FUSE,CPASYNC,L2ACT}=1`, `STRATA_ADAPT_FETCH=0`, `STRATA_Q4_ARCH=1`, `DF2_KV_FUSE`, `DF2_ATTN_SPLIT`, `IQ3_SH9`, `HC_Q8_Q4`, `PCIE_FAST_LINK`.
   - Qwen3.8: `--kv-grow` (mutually exclusive with `--kv-resident` per `generate.cpp:8750`, OOMs ~40–48k), `KV_RES=8192` at `256k` (overflows past 64k), `--pool-workers 6`, `STRATA_ADAPT_FETCH=0 STRATA_VERIFY_DEVICE_HITS=1`, `--prefill 2048/4096`, `QSA_SPLIT_ATTN=1 + PROMPT_ATTN_P2=2` (`G=12`).

---

## 4. Prioritized Next Research Tracks (Start Here in a Fresh Session)

### Track 0 (IMMEDIATE FIRST ACTION — Requested by User) — Cooled Per-Task PatchEval (`pi 1.10.0`, Real Codebases) on Qwen3.8-Flash-Next (`256k / KV_RES=16384 / r208`)
- **Goal:** Benchmark the exact real coding-agent setup we want to optimize (**real codebases + `pi 1.10.0` harness + hidden-test grading** via `bench/patcheval-qwen4-35b.sh` against **Qwen3.8-Flash-Next `256k / KV_RES=16384`** with **`--vram-reserve-mib 208`** so `layer-major` prefill stays ON and `422 MiB` VRAM stays free), comparing against historical `0.2.7`'s `15/20 · 9.1 h · 24 t/s` and verifying whether `r208` should be promoted over `r128`.
- **Mandatory Per-Task Execution Protocol (1 task at a time, print result after EACH task!):**
  - `BenchKit`'s `parse_slice` accepts `SLICE="patcheval:${i}-$((i+1))"` for `i = 0..19` (0-indexed, end exclusive; 20 tasks total).
  - For each task `i` (`0-1`, `1-2`, ..., `19-20`):
    1. **Cool down before starting:** wait until **`SEN6 <= 56 °C` AND `CPU Package <= 62 °C`** (read `SEN6` via `/sys/class/hwmon/*/temp*_label` matching `SEN6` or `sensors`, and `Package id 0` via `sensors`).
    2. **Start a clean server** (restarting fresh takes ~22 s and guarantees identical initial expert cache fill from `expert-profile-learned-snap.bin` + zero leftover VRAM/conversation-cache fragmentation):
       ```bash
       DF2=/home/sum/.cache/huggingface/dflash2
       EXTRA="--draft dflash2 --draft-model $DF2/qwen3.8-flash-next-dflash2.q4_0-selq4.pack --draft-fallback none --mtp-draft-vocab $DF2/draft_vocab.bin --spec 6 --draft-conf 0.5 --kv-resident 16384 --vram-reserve-mib 208" \
         LOG="runs/patcheval-q38-256k-r208-t${i}-serve.log" \
         ./launchers/qwen38-flash-next-strata-serve.sh
       ```
       *(Note: verify `r208` shows `983 resident experts` and `422 MiB of VRAM free` in `LOG.engine`, and note that `--expert-profile-save` will save learned profile updates only if we want them — to keep all 20 tasks strictly identical from the same initial cache fill, keep `PROF=$PACK/expert-profile-learned-snap.bin`, which is already the launcher default!)*
    3. **Run 1 PatchEval task:**
       ```bash
       LABEL="qwen38-256k-r208-t${i}-20261217" SLICE="patcheval:${i}-$((i+1))" THINKING=high ./bench/patcheval-qwen4-35b.sh
       ```
    4. **Stop the server immediately after the task finishes** (`./launchers/qwen38-flash-next-strata-serve.sh stop`) so the laptop cools fast while reporting.
    5. **Print out a concise per-task result card to the user right away** before moving to task `i+1`:
       - Task index & name (e.g., `1/20 sqlit-246`), **`PASS` / `FAIL` / `TIMEOUT`**, wall time, stream tok/s, engine decode tok/s, peak context tokens, expert hit %, KV VRAM hit %, KV overflows, `layer-major` ON/OFF count, `SEN6` start→max→end, mean GPU W, braked samples (`< 21 W` or `400 MHz`), and **running score (`X / N`)**.
  - **After finishing (or stopping at user's checkpoint):**
    - If `r208` delivers clean thermals + strong score (`>= 15/20`), promote `--vram-reserve-mib 208` into `launchers/qwen38-flash-next-strata-serve.sh`, `profiles/qwen38-flash-next.json`, `MODELS-HOW-TO-START.md`, and `README.md`.
    - Optionally run a short 4–6 task paired comparison of **`r208` vs `r128`** or **`WORKERS=4` vs `WORKERS=5`** on the same cooled PatchEval tasks to see real-world coding-agent deltas!

### Track 1 — Sustained Thermal Optimization: `--pool-workers 4` vs `5` (and `3`) on Long Agent Runs
- **Hypothesis:** In `M3.1` and `M3.4`, `WORKERS=4` on Qwen3.8 matched `WORKERS=5` in decode speed (`33.2` vs `33.2 t/s`, `85.4%` hit rate) while burning **1.0 full CPU core less** (`4.97` vs `5.97` cores). Yet during sustained 20-minute `llama-agent-eval.py`, `WORKERS=5` still suffered **35% Dell brake samples (`71/201`)**. Lowering P-core workers from `5 → 4` (or `3`) reduces CPU package heat, potentially keeping `SEN6 < 60 °C` much longer and **increasing real-world sustained agent tok/s** on both **Qwen3.8-Flash-Next** and **Qwen4-35B-A3B**!
- **Exact experiment:** Paired cooled `SEEDS=1,2` `bench/llama-agent-eval.py` (or cooled PatchEval subset) with `SEN6` + power logging comparing `WORKERS=5` vs `WORKERS=4` (and `3` if `4` wins) on Qwen3.8 and Qwen4.

### Track 2 — Cooled Full 20-Task PatchEval on Promoted Qwen4-35B-A3B (`t1-win`)
- **Why:** Our 2026-12-17 daytime PatchEval hit `SEN6 = 61 °C` ambient heat-soak after 9 h of continuous benchmarking. Run from a cool evening start (`SEN6 <= 55 °C`) or 1-task-at-a-time cooled to get a clean apples-to-apples benchmark vs Dec 12 (`16/20`, `3h 14m`, `69.8 t/s` engine / `58.9 t/s` stream):
  ```bash
  ./serve.sh qwen4-35b-a3b
  LABEL=qwen4-35b-v0232-t1win-night SLICE=patcheval THINKING=high ./bench/patcheval-qwen4-35b.sh
  ./serve.sh qwen4-35b-a3b stop
  ```

### Track 3 — Combining Safe Thermal Power Cap (`sen6-test-gpu-cpu-cap.sh`) with Promoted `v0.2.32` Stack
- **Why:** Historical Nov 24 research ([`docs/2026-11-24_handover_neon.md`](2026-11-24_handover_neon.md)) proved that gently capping CPU PL1 + GPU clocks prevents `SEN6` from crossing `60 °C` into Dell's harsh `19 W / 400 MHz` cliff (`17–22 t/s`).
- **Research goal:** Find the optimal sustained "warm-daytime agent preset" (e.g., `CPU PL1 = 22–28 W` + `GPU <= 1350–1500 MHz` + `WORKERS=4`) that holds **~55–68 t/s steady indefinitely** on Qwen4 (and **~30–36 t/s** on Qwen3.8) during multi-hour daytime PatchEval sessions. *(Requires `sudo` for RAPL/clock cap; test non-sudo `WORKERS=4` + `--pcie-frac` first!)*

### Track 4 — Non-Sudo `--pcie-frac` Tuning for Sustained Agent Thermals
- **Idea:** Strata's default PCIe miss share is `0.35`. Since `pcie_frac = 0.00` (`VERIFY_DEVICE_HITS=1`) overheated the CPU, test **raising `--pcie-frac`** (e.g. `0.50` or `0.65`) on Qwen4 / Qwen3.8 to shift more misses off CPU P-cores onto PCIe DMA and delay Dell's `SEN6` brake during sustained agent runs.

### Track 5 — Manual `sudo` Static 2 MiB `MAP_HUGETLB` Hugepages (`L1`)
- **How to test manually (with `sudo`):**
  ```bash
  sudo sysctl -w vm.nr_hugepages=8500   # Qwen4 (~16.6 GB); use 21500 for Qwen3.8 (~42 GB)
  # run cooled 2-pass ABBA, then reset:
  sudo sysctl -w vm.nr_hugepages=0
  ```

### Track 6 — Qwen3.8-Flash-Next `256k` vs `128k` Sustained Thermal Check & Upstream Elastic `--kv-resident` Idea
- **Already proved & promoted (`2026-12-17`):** `256k / KV_RES=16384` (`1,031` slots on `r128`, `983` on `r208`) runs within `-0.3 t/s` of `64k/kv8k` at steady `34.6 W` with `0` KV overflows through `159.5k`. `--kv-grow` cannot reach `128k/256k` on 8 GB (`generate.cpp:8750`, OOMs ~40–48k).
- **Follow-ups:**
  1. Compare sustained thermal brake rate of `256k/kv16k` vs `128k/kv16k` (`1,172` slots, `+3.4 pp` hit rate) if Track 0 shows high CPU braking on warm PatchEval runs.
  2. *(Upstream feature idea to discuss with user before posting to `Niko1221/Strata`):* **Elastic `--kv-resident` + lazy QSA indexer VMM growth** — start at `8,192` resident cells (keeping `1,303` expert slots while context `<= 64k`) and grow to `16,384` only when a session exceeds `64k`.

### Track 7 — Upstream Strata Tracking & Profile Maintenance
- **Watch [`Niko1221/Strata#9985`](https://github.com/Niko1221/Strata/issues/9985)** (`STRATA_UBTREE=1` CUDA `--serve` fix) and `v0.2.33+` releases for `G=12` (`flash_next`) ports of `QSA_SPLIT_ATTN=2` (`p2t`) and `PROMPT_ATTN_P2=3` (`i8_v4`), or hybrid `ADAPT_FETCH + VERIFY_DEVICE_HITS`.
- **Refresh Qwen3.8 learned profile:** after real PatchEval / coding sessions, copy `~/.cache/huggingface/packs/iq3_xxs/expert-profile-learned.bin` → `expert-profile-learned-snap.bin`.

---

## 5. Quick Kickoff Prompt for Next Session

```text
cd ~/DEV/AI/local-llm-bench
Read AGENTS.md, docs/2026-12-17_handover_agent-optimization.md, and docs/evaluated-alternatives.md.
Let's run Track 0: cooled, 1-task-at-a-time PatchEval (pi 1.10.0, real codebases) on Qwen3.8-Flash-Next (256k / KV_RES=16384 / --vram-reserve-mib 208 with layer-major prefill ON).
Restart the server cleanly and wait for SEN6 <= 56 °C & CPU <= 62 °C between every task, and print the per-task result summary after each task completes!
```
