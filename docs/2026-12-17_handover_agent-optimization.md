# Handover — Sustained Coding-Agent Optimization on 8 GB VRAM (`2026-12-17`)

*Start fresh sessions in **`~/DEV/AI/local-llm-bench/`** (`main` @ `705cb37`+). North Star: **optimize for sustained, warm, long-context coding-agent runs** (`pi` / PatchEval / multi-turn tool calling), where avoiding Dell XPS 15 `SEN6` braking, maintaining high 30k–179k throughput, and zero KV overflows matter far more than ±1–2% cold short-prompt noise.*

---

## 1. Environment & Repository Map

- **Hardware:** Dell XPS 15 9530 — Intel i7-13700H (6P+8E, AVX-VNNI), NVIDIA RTX 4070 Laptop **8 GB** (`sm_89`, driver `620.70.06`, CUDA `13.4.92` / UMD `13.5`, PCIe 4.0 x8 @ `12.7 GB/s`, steady `34.3–35.0 W` TDP), **125 GB RAM**, Manjaro Linux (Btrfs `/home`, THP `[always]`, `vm.nr_hugepages = 0`, `platform_profile = balanced`). Desktop runs on Intel iGPU (`~26 MiB` used on NVIDIA GPU when idle).
- **Primary repo:** `~/DEV/AI/local-llm-bench/` (launchers, profiles, benchmarks, reports, patches).
- **Third-party engines (outside repo):** `~/DEV/AI/engines/`:
  - **`Strata/`** @ tag `v0.2.32` (`5b5df5c20`, engine `0.1.81`) + local patch [`patches/strata-v0232-cuda-serve-ubtree-t8.patch`](../patches/strata-v0232-cuda-serve-ubtree-t8.patch) applied to `engine/src/core/verify.cpp` (reported upstream as [`Niko1221/Strata#9985`](https://github.com/Niko1221/Strata/issues/9985)):
    - `build-q4-native/strata`: native `q4_lite` (`sm_89`, `-march=native`) for **Qwen4-35B-A3B**.
    - `build-fn-native/strata`: native `flash_next` (`sm_89`, `-march=native`) for **Qwen3.8-Flash-Next (125B)**.
    - Server wrapper: `/home/sum/.local/share/strata/terminal/0.1.77/python/bin/python3.12 serve/server.py`.
  - **`BenchKit/`** (`xps15-local-patches` branch): rootless Podman + `pi 1.10.0` (`PI_PACKAGE` and `PI_VERSION` both now aligned to `1.10.0` in `src/benchkit/sandbox.py`).
- **Models, packs & profiles:** `~/.cache/huggingface/` (all verified, 0 broken symlinks).
- **Key reports from the completed 2026-12-17 sweep:**
  - Interactive HTML report with 6 charts: [`reports/2026-12-17_lossless-speed-sweep-report.html`](../reports/2026-12-17_lossless-speed-sweep-report.html) ([GitHub Pages](https://svenmeyer.github.io/local-llm-bench/reports/2026-12-17_lossless-speed-sweep-report.html))
  - Full Markdown report: [`docs/2026-12-17_benchmark_lossless-speed-sweep.md`](2026-12-17_benchmark_lossless-speed-sweep.md)
  - Reject / revisit decision log: [`docs/evaluated-alternatives.md`](evaluated-alternatives.md)

---

## 2. Current Promoted Baselines & Best Agent Speeds

| Model | Start Command | Promoted Config (`int8` KV + Flash Attn) | GPU Slots / Free VRAM | 5.3k Agent Prompt | Real Agent Suite (`llama-agent-eval.py`) | Long-Context Coding (63k / 159k) |
|---|---|---|---|---:|---:|---:|
| **Qwen4-35B-A3B** (`GSQ-RCO IQ3_XXS`) | `./serve.sh qwen4-35b-a3b` | `256k` KV, `--kv-resident 16384 --prefill 4096 --vram-reserve-mib 160 --pool-affinity p-cores --pool-workers 5`, DFlash2 (`--spec 6 --draft-conf 0.35`), **7 env flags** (`NATIVE_DENSE_ARENA=1 CUDA_STACK_BYTES=256 HC_SOA128=1 GDN_PIPE_T8=1 KV_STREAM_FAST=1 QSA_SPLIT_ATTN=2 PROMPT_ATTN_P2=3`), `ADAPT_FETCH=2` (default) | **3,532** / `316+ MiB` (`267 MiB` under Podman+60k) | **82.2–84.9 t/s** *(peak 91.1)* | **16/16 PASS · 69.15 t/s mean** *(peak **90.79 t/s** `t7-calc`, 88.24 `t6-lru`; 10.6% brake)* | **80.1 t/s @ 63k** (`76.7` mean, `1,429` PP) · **70.0 t/s @ 159k** (4/4 recall, 0 ov) |
| **Qwen3.8-Flash-Next** (`125B GSQ-RCO IQ3_XXS`) | `./serve.sh qwen38-flash-next` | **`256k` KV**, learned profile (`expert-profile-learned-snap.bin` + `--expert-profile-save`), `--kv-resident 16384 --vram-reserve-mib 128 --prefill auto --pool-affinity p-cores --pool-workers 5`, DFlash2 (`--spec 6 --draft-conf 0.5`), 5 env flags + `STRATA_ROUTE_PRIOR=1.5` *(override `CTX=131072` for 1,172 slots / 80.3% hit)* | **1,031** / `342 MiB` post-load (`3.09 GiB` pinned RAM) | **35.9–39.4 t/s** *(within 0.3 t/s of 64k!)* | **8/8 PASS · 28.59 t/s mean** *(0 bad calls, 83% accept; peak **45.91 t/s** `t1`)* | **39.8–47.2 t/s** @ 42–121k (**0 KV overflows @ 159.2k**, 4/4 recall, 94.4% KV VRAM hit) |

### Critical House Rules & Lessons Learned (Do NOT Repeat Mistakes)
1. **Never trust 2-minute cooled ABBA runs alone for agent workloads:**
   - `STRATA_ADAPT_FETCH=0 STRATA_VERIFY_DEVICE_HITS=1` won short cooled Qwen4 ABBA by `+2.3%` (`81.73 t/s`), but forces `pcie_frac = 0.00` and drops 60k expert hit rate from `94% → 84%` (~3.5× CPU miss work), worsening Dell `SEN6` heat-soak on long runs.
   - `--vram-reserve-mib 128` on 256k Qwen4 left `300 MiB` idle free, which shrank to `251 MiB` (`<256 MiB` paging cliff) under active Podman + 60k cache. Keep `160 MiB` on Qwen4 (`267 MiB` free under load); `128 MiB` is safe on 64k Qwen3.8 (`342 / 308+ MiB` free).
2. **Dell XPS 15 `SEN6` firmware cliff (`SEN6 >= 60 °C`) & Mandatory Controlled-Run Rules:**
   - Trips `clocks_event_reasons = 0x24` (`18–19.8 W` GPU cap + `400 MHz` CPU brake), collapsing Qwen4 from `80 t/s → 17–22 t/s` and Qwen3.8 from `42 t/s → 11.8 t/s`.
   - **Never run multi-turn long-context stress or PatchEval comparisons without cooling down to identical start temps (`SEN6 <= 56 °C`, `CPU <= 62 °C`) between turns/tasks**, pre-warming the adaptive expert cache identically before Turn 0, keeping prompt domain consistent across turns (avoid mixing Python code in Turn 0 with Markdown docs in Turn 3), and logging per-turn `mean W`, `SEN6` start→end, and brake seconds.
   - **Key `r208` vs `r128` finding on Qwen3.8 `256k/kv16k`:** Raising `--vram-reserve-mib 128 → 208` (`1,031 → 983` slots, `342 → 422 MiB` free) unlocked Strata's `layer-major` 4096-token super-chunk prefill, ran **`3 °C` cooler on `SEN6` (`61–62 °C` vs `64–65 °C`)**, and decoded **`+12–17%` faster on ALL 4 turns** (`41.4 / 41.2 / 46.7 / 44.3 t/s` vs `35.4 / 35.8 / 41.7 / 41.8 t/s`), including identical Python-only Turn 0 & Turn 1!
3. **Do NOT re-test already-rejected candidates** (see [`docs/evaluated-alternatives.md`](evaluated-alternatives.md) for full numbers):
   - Qwen4: `STRATA_UBTREE=1`, `STRATA_QSA_SPLIT_ATTN=1`, `STRATA_GR_DOWN_NOSPILL=1`, `STRATA_VERIFY_ASYNC_LAUNCH=1`, `STRATA_FUSE_WAIT=1/2`, `STRATA_HC_Q8_UP_FAST=2`, `STRATA_GDN_W64_PIPE=9/10`, `STRATA_DENSE_I8_TC_MIN_T=2`, `STRATA_DENSE_I8_TC_{K512,FUSE,CPASYNC,L2ACT}=1`, `STRATA_ADAPT_FETCH=0`, `STRATA_Q4_ARCH=1`, `DF2_KV_FUSE`, `DF2_ATTN_SPLIT`, `IQ3_SH9`, `HC_Q8_Q4`, `PCIE_FAST_LINK`.
   - Qwen3.8: `--pool-workers 6`, `STRATA_ADAPT_FETCH=0 STRATA_VERIFY_DEVICE_HITS=1`, `--prefill 2048/4096`, `QSA_SPLIT_ATTN=1 + PROMPT_ATTN_P2=2` (`G=12`).

---

## 3. Prioritized Next Research Tracks (Start Here in a Fresh Session)

### Track 1 (Highest Immediate ROI) — Sustained Thermal Optimization: `--pool-workers 4` vs `5` (and `3`) on Long Agent Runs
- **Hypothesis:** In `M3.1` and `M3.4`, `WORKERS=4` on Qwen3.8 matched `WORKERS=5` in decode speed (`33.2` vs `33.2 t/s`, `85.4%` hit rate) while burning **1.0 full CPU core less** (`4.97` vs `5.97` cores). Yet during sustained 20-minute `llama-agent-eval.py`, `WORKERS=5` still suffered **35% Dell brake samples (`71/201`)**. Reducing P-core workers from `5 → 4` (or `3`) lowers CPU package heat, potentially keeping `SEN6 < 60 °C` much longer and **increasing real-world sustained agent tok/s** on both **Qwen3.8-Flash-Next** and **Qwen4-35B-A3B**!
- **Exact experiment:**
  1. Run paired `SEEDS=1,2` `bench/llama-agent-eval.py` (with `bench/llama-gpu-power-log.sh` + `SEN6` logging) on **Qwen3.8-Flash-Next** comparing `WORKERS=5` vs `WORKERS=4` (and `WORKERS=3` if `4` wins).
  2. Repeat `WORKERS=5` vs `WORKERS=4` on **Qwen4-35B-A3B** (`SEEDS=1,2` agent eval, comparing mean agent TG and brake %).

### Track 2 — Cool-Ambient Overnight Full 20-Task PatchEval on Promoted Qwen4 (and Qwen3.8)
- **Why:** Our 2026-12-17 daytime PatchEval hit `SEN6 = 61 °C` ambient heat-soak after 9 h of continuous benchmarking. Run from a cool evening start (`SEN6 <= 55 °C`) to get an apples-to-apples 20-task benchmark vs Dec 12 (`16/20`, `3h 14m`, `69.8 t/s` engine / `58.9 t/s` stream):
  ```bash
  ./serve.sh qwen4-35b-a3b
  LABEL=qwen4-35b-v0232-t1win-night SLICE=patcheval THINKING=high ./bench/patcheval-qwen4-35b.sh
  ./serve.sh qwen4-35b-a3b stop
  ```
- Optional follow-up: run a 6-task or 20-task PatchEval on promoted **Qwen3.8-Flash-Next** (`1,303` slots) to measure real improvement over historical `0.2.7`'s `15/20 · 9.1 h · 24 t/s`.

### Track 3 — Combining Safe Thermal Power Cap (`sen6-test-gpu-cpu-cap.sh`) with Promoted `v0.2.32` Stack
- **Why:** Historical Nov 24 research ([`docs/2026-11-24_handover_neon.md`](2026-11-24_handover_neon.md)) proved that gently capping CPU PL1 + GPU clocks prevents `SEN6` from crossing `60 °C` into Dell's harsh `19 W / 400 MHz` cliff (`17–22 t/s`).
- **Research goal:** Find the optimal sustained "warm-daytime agent preset" (e.g., `CPU PL1 = 22–28 W` + `GPU <= 1350–1500 MHz` + `WORKERS=4`) that holds **~55–68 t/s steady indefinitely** on Qwen4 (and **~28–33 t/s** on Qwen3.8) during multi-hour daytime PatchEval sessions instead of collapsing to `17–22 t/s`. *(Requires `sudo` for RAPL/clock cap, or test non-sudo `WORKERS=4` + `--pcie-frac` tuning first!)*

### Track 4 — Non-Sudo `--pcie-frac` Tuning for Sustained Agent Thermals
- **New idea:** Strata's default PCIe miss share is `0.35` (35% of misses over PCIe, 65% on CPU). Since `pcie_frac = 0.00` (`VERIFY_DEVICE_HITS=1`) overheated the CPU, what about **raising `--pcie-frac`** (e.g. `0.50` or `0.65`) on Qwen4 / Qwen3.8? Shifting more misses off the CPU P-cores onto PCIe DMA could reduce CPU package heat and delay Dell's `SEN6` brake during sustained agent runs — worth a paired sustained `llama-agent-eval.py` test!

### Track 5 — Manual `sudo` Static 2 MiB `MAP_HUGETLB` Hugepages (`L1`)
- **Why:** Skipped due to no `sudo` in the overnight session. Test manually with:
  ```bash
  sudo sysctl -w vm.nr_hugepages=8500   # Qwen4 (~16.6 GB); use 21500 for Qwen3.8 (~42 GB)
  # run 2-pass ABBA, then reset:
  sudo sysctl -w vm.nr_hugepages=0
  ```

### Track 6 — Qwen3.8-Flash-Next `128k` / `256k` Context & Dynamic KV Evaluation
- **Verified facts from 2026-12-17 live probes + Strata `v0.2.32` source (`generate.cpp:8750`, `kv_grow_rules.hpp`):**
  1. **`--kv-grow` (elastic all-in-VRAM KV) CANNOT reach `128k` or `256k` on 8 GB Qwen3.8-Flash-Next:**
     - `--kv-grow` and `--kv-resident` are mutually exclusive (`generate.cpp:8750`: `o.kv_resident <= 0`).
     - Full VRAM `int8` KV on 12 QSA layers needs `1.55 GiB` at `128k` (~940 expert slots) and `3.09 GiB` at `256k` (~1,880 slots — larger than the entire `1,303`-slot expert cache!), and `--kv-grow` can only reclaim slots *below* the prompt-path loan (`989` of `1,222` slots under `--prefill auto`), so it will OOM around ~40–48k (same limit we proved on Qwen4 in [`2026-12-09_strata-kv-grow-investigation.md`](2026-12-09_strata-kv-grow-investigation.md)).
  2. **`--kv-resident 16384` at `128k` & `256k` VERIFIED AND PROMOTED (`CTX=262144 KV_RES=16384` is now the Qwen3.8 default!):**
     - **3-arm steady-34.6 W ABBA (`bench/arms/qwen38-strata-ab-arms-20261217-ctx.txt`, 0 braked):**
       - `64k / kv8k` (`1,303` slots): `33.9 t/s` steady mean (`35.4` agent, `593.4` PP, `81.9%` hit)
       - `128k / kv16k` (`1,172` slots): `33.4 t/s` steady mean (`-0.5 t/s`, **`36.5` agent**, **`597.5` PP**, `80.3%` hit)
       - **`256k / kv16k` (`1,031` slots):** **`33.6 t/s` steady mean (`-0.3 t/s`!)**, **`35.9` agent**, `560.8` PP (`-5.5%`), `76.9%` hit, `342 MiB` free VRAM
     - **4-turn `42k → 159.2k` needle-recall stress on `256k / kv16k`:** **`0` KV overflows** (KV VRAM hit `94.35–95.00%`, cutting RAM streaming >2.2× vs `kv8k`'s overflows!), **4/4 exact needle recall**, `39.8 → 41.2 → 47.2 t/s` decode @ 42–121k (`11.8 t/s` on turn 3 due to Dell thermal brake after 10 min continuous prefill).
- **Remaining Track 6 follow-ups:**
  1. Check sustained 8-task `llama-agent-eval.py` thermal brake rate at `256k/kv16k` (`76.9%` hit) vs `128k/kv16k` (`80.3%` hit) alongside `WORKERS=4` (Track 1) — if `256k`'s `-3.4 pp` lower hit rate noticeably increases Dell braking on warm runs, consider `CTX=131072` as the sweeter warm-chassis balance.
  2. *(Upstream feature idea to evaluate/request on `Niko1221/Strata` after confirming with user):* **Elastic `--kv-resident` + lazy QSA indexer VMM growth** — start at `8,192` resident cells (keeping all `1,303` expert slots while context `<= 64k`), and dynamically grow the resident VRAM KV pool to `16,384` (and indexer pages past 64k) only when an agent session actually exceeds `64k`.

### Track 7 — Upstream Strata Tracking & Future Engine/Model Wins
- **Watch [`Niko1221/Strata#9985`](https://github.com/Niko1221/Strata/issues/9985)** (`STRATA_UBTREE=1` CUDA `--serve` fix) and any upstream `v0.2.33+` releases:
  - Check for `G=12` (`flash_next`) ports of `decode_attn_i8_split_p2t_kernel` (`QSA_SPLIT_ATTN=2`) and `launch_i8_v4` (`PROMPT_ATTN_P2=3`) — currently `G=8`-only (`q4_lite`), which gave Qwen4 `+6.4%` at 10–63k and `+16.4%` at 63k!
  - Check for upstream `STRATA_ADAPT_FETCH` + `VERIFY_DEVICE_HITS` hybrid support or sampled (`temp > 0`) tree verification.
- **Refresh Qwen3.8 learned profile:** after real coding sessions, copy `~/.cache/huggingface/packs/iq3_xxs/expert-profile-learned.bin` → `expert-profile-learned-snap.bin`.

---

## 4. Quick Kickoff Prompt for Next Session

```text
cd ~/DEV/AI/local-llm-bench
Read docs/2026-12-17_handover_agent-optimization.md and docs/evaluated-alternatives.md.
Let's execute Track 1 (--pool-workers 4 vs 5 sustained agent eval on Qwen3.8-Flash-Next and Qwen4-35B-A3B) and Track 4 (--pcie-frac 0.35 vs 0.50/0.65 sustained thermal check), optimizing strictly for warm sustained coding-agent throughput and Dell SEN6 brake reduction.
```
