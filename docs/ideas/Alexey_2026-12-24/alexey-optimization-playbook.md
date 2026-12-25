# Alexey (`@superalesha`) Local AI Inference Optimization Playbook — Transcription & Applicability Audit

- **Source images:**
  - [`Alexey-optimisation-idea-1.png`](Alexey-optimisation-idea-1.png) (*Cover · 1/4*)
  - [`Alexey-optimisation-idea-2.png`](Alexey-optimisation-idea-2.png) (*Mistake 1 of 3 · 2/4*)
  - [`Alexey-optimisation-idea-3.png`](Alexey-optimisation-idea-3.png) (*Mistake 2 of 3 · 3/4*)
  - *(Note: Slide `4/4` — "Mistake 3 of 3: You tune on 30-tok tests & wide drafts" — was not included in this folder.)*
- **Source hardware:** 1–4× RTX 3090 (24 GB VRAM each, 300 W, PCIe 3.0 x16 @ 13 GB/s per GPU, no NVLink) + AMD EPYC 7642 (48c, 503 GiB 8-channel DDR4 @ 82 GB/s).
- **Date reviewed:** 2026-12-25

---

## Part 1 — Markdown Transcription of the Slides

### Slide 1 / 4 (Cover): *148 Runs on RTX 3090s. Why Your Local LLM Is Still Slow*

**Pipeline summary:**
1. **Fit in VRAM?** (`Qwen4: 14 GB`) → 2. **PCIe Choke** (`13 vs 82 GB/s`) → 3. **Live Cache** (`94–98% hits`) → **Real Speed** (`1,004 tok/s`)
*Where token time actually goes on consumer GPUs without NVLink.*

**Overview:**
- **8** open models tested across **148 hypotheses** on 1–4× RTX 3090 (PCIe 3.0) + EPYC 7642 (503 GiB 8-ch DDR4).
- A trick that gave **+46%** on one MoE killed speed on the next. Most local rigs lose 50–80% of tok/s to 3 fixable traps.
- Every slide has raw rig numbers and a 3-step fix.

**Rig Baselines & Inside:**

| Model (#1 first) | Rig Peak |
|---|---:|
| **1. Qwen4-35B-A3B** (1× 3090) | **1,004 tok/s** |
| Ling-3.2-air 32K prefill | 5,439 tok/s |
| DeepSeek V4.1 32K prefill | 2,199 tok/s |

**The 3 Mistakes:**
- **01** You copy cold MoE experts over PCIe
- **02** You max out CPU threads & 1 profile
- **03** You tune on 30-tok tests & wide drafts *(Slide 4/4 not present)*

**The Core Equation:**
> $$\text{Decode time} = \text{constant GPU step} + (\text{misses/token} \times \text{cost of 1 miss})$$

---

### Slide 2 / 4 (Mistake 1 of 3): *You Copy Cold Experts Over PCIe*

> *"My MoE doesn't fit in 24 GB VRAM, so offload crawls at 8 tok/s."*

**Bandwidth Comparison:**
- **PCIe 3.0 x16 COPY (SLOW):** `13 GB/s per GPU` — *Stalls every decode token on the bus*
- **8-CH DDR4 CPU LANE + DMA:** `82 GB/s` — *CPU computes decode · DMA streams prefill*
- *Decode and prefill need opposite paths for cold experts in RAM.*

**The mistake:**
- You stream cold MoE weights over PCIe during 1-token decode, then load the same weights over and over per tiny prefill chunk.
- Or you run a 23 GB quant that spills to RAM when a 14 GB non-uniform quant fits 100% on one 24 GB card.

**The data (RTX 3090 rig):**

| Model & Path | Measured |
|---|---:|
| **Qwen4-35B** (14 GB GSQ, 1 card) | `0 misses · 1,004 t/s` |
| **Qwen4-35B** 8K prefill (IQ kernels) | `2,248 → 5,021 t/s` |
| DeepSeek V4.1 CPU lane vs PCIe | `+17% decode` |
| Ling-3.2-air 32K prefill (DMA) | `248 → 3,119 t/s` |

- **Hy4 Flash:** 1 expert load per 57.6K block jumped prefill **`420 → 1,510 tok/s`**.

**The Fix — *Keep 35B in VRAM. Serve MoE decode on CPU, prefill via DMA.***
1. Fit Qwen4-35B-A3B (14 GB GSQ) 100% on one 24 GB card for zero bus misses.
2. On 100B–600B MoEs, compute cold decode misses on the CPU in RAM, not over PCIe.
3. Batch prefill loads (up to 57K tokens per weight DMA) and tile attention at 2,048.

---

### Slide 3 / 4 (Mistake 2 of 3): *You Max Out Threads & Static Profiles*

> *"I set `--threads 46` and a stock hot-expert list. Decode tanked."*

**Routing hit rate in VRAM:**
- **GLM-5.3 / MiniMax static list:** `~64%` (`≈ random 61%`)
- **Static + Live Decaying Cache:** **`94–98% hits`**
- *Strong-skew MoEs (DeepSeek, Qwen) love profiles; weak-skew MoEs need a live cache.*

**The mistake:**
- You spawn 46+ CPU threads across CCX/NUMA boundaries, choking memory controllers and L3 caches.
- Then you pin a static "hot expert" profile onto weak-skew models where the cold half still gets 41% of picks.

**The data (RTX 3090 rig):**

| Setup Tested | Result |
|---|---:|
| **Qwen4-35B** (`10,240/10,240` in VRAM) | `100% resident` |
| Qwen3.8-Flash at 46 CPU threads | `fell to 20–60 t/s` |
| 8 DDR4 channels vs 4 (DeepSeek) | `+20% decode` |
| Own load profile vs stock profile | `36 → 42 tok/s` |

- **DIMM heat trap:** uncooled DDR4 throttled GLM from **`22.7 → 6.6 tok/s`** in minutes!

**The Fix — *Sweep thread counts. Interleave RAM. Add a live expert cache.***
1. Test 8, 16, 24 threads (never blind all-core) and interleave across all RAM channels.
2. Measure router skew first: top-100 cover 70% on DeepSeek, but cold half = 41% on GLM.
3. Enable a live decaying VRAM expert cache: it hits 94–98% within 1–2 agent turns.

---

## Part 2 — Applicability Audit for Our Systems

Our two laptops have **radically different hardware ratios** from Alexey's 4× RTX 3090 + 8-ch EPYC server:

| Ratio / Constraint | Alexey's Rig (EPYC + 3090) | Primary: **XPS 15 9530** (RTX 4070 8 GB) | Secondary: **XPS 15 9560** (GTX 1050 4 GB) |
|---|---|---|---|
| **VRAM vs Qwen4 GSQ (15.5 GB)** | 24 GB (100% fits!) | 8 GB (~34.5% expert slots: `3,522/10,240`) | 4 GB (~3.7% expert slots: `377/10,240`) |
| **PCIe H2D Bandwidth** | `13.0 GB/s` (Gen3 x16) | `12.7 GB/s` (Gen4 x8) | `13.0 GB/s` (Gen3 x16) |
| **CPU Miss-Pool Bandwidth** | **`82 GB/s`** (8-ch DDR4, 48c) | **`26.1 GB/s`** (2-ch DDR5, 6P+8E AVX-VNNI) | **`5.8–21 GB/s`** (2-ch DDR4, 4c/8t AVX2) |
| **CPU / PCIe Ratio** | **6.3× CPU > PCIe** | **2.1× CPU > PCIe** | **0.45–1.6× (PCIe often faster than CPU!)** |
| **Thermal Ceiling** | 300 W/GPU desktop | `~47 W` shared chassis (`SEN6` 400 MHz brake) | VRM-sensitive chassis (`~45–55 W` total) |

### Idea-by-Idea Verdict

| # | Alexey's Idea | Status on **XPS 15 9530** (RTX 4070 8 GB) | Status on **XPS 15 9560** (GTX 1050 4 GB) | Actionable Opportunity? |
|---|---|---|---|---|
| **1** | **Non-uniform GSQ quant over 23 GB quant** (*14–15 GB GSQ vs 24 GB Q4*) | **Already adopted!** We replaced `UD-Q4_K_XL` (24 GB, 1,612 slots) with `GSQ-RCO IQ3_XXS` (15.5 GB, `3,522` slots, `88.5 t/s` vs `68.4 t/s`) — and for NemoChonk adopted `GSQ-RCO IQ3_XXS`/`IQ3_S` (`40.75 / 39.29 t/s`). | **Already adopted!** `GSQ-RCO IQ3_XXS` unlocked DFlash2 + 377 slots (`21.9+ t/s`) vs `UD-Q4_K_XL` (`15.4 t/s`, no DFlash2). | **Done.** (Cannot fit 100% in 8 GB or 4 GB VRAM; already at the sweet spot.) |
| **2** | **Serve cold decode misses on CPU, NOT PCIe** (*because 82 GB/s ≫ 13 GB/s*) | **Careful — inverted/hybrid on laptop!** On our 8 GB laptop, CPU (`26.1 GB/s`) + PCIe (`12.7 GB/s`) **together** give `38.8 GB/s` (`pcie_frac ~0.35`). We already tested forcing CPU-only (`ADAPT_FETCH=0`, `pcie_frac=0`) — it dumped 3.5× more miss compute onto CPU and hurt sustained `SEN6` thermals & 63K TG (`74.1` vs `76.7 t/s`). On NemoChonk (`ncx`), cold decode IS already CPU-computed (our PRs `#10604` & `#11446` directly speed up that CPU lane!). | **Opposite of Alexey's rig!** On `xps15-9560`, PCIe Gen3 x16 (`13.0 GB/s`) is **faster** than the 4-core i7-7700HQ AVX2 miss pool (`5.8–10 GB/s` on IQ3_XXS), so Strata's `pcie_frac = 0.75` is a huge win here! Disabling PCIe would crush speed. | **None to copy blindly** — Strata's auto `pcie_frac` split + our CPU AVX-VNNI PRs (`#11446`, `#10604`) already exploit the exact right balance for both boxes. |
| **3** | **Batch prefill via DMA (layer-major / large prefill chunks) + tile attention** | **Already mostly adopted — one check worth watching!** On Qwen4 we already use `--prefill auto` (`1,554–1,698 tok/s` 5.3K PP). On **Qwen3.8-Flash-Next**, remember `--vram-reserve-mib 208` unlocked `layer-major` prefill (`41.4–46.7 t/s` @ 42–159.5k, `-3 °C SEN6`)! On **NemoChonk `ncx`**, `chunk=1024` / `STRATA_PCIE_COLD_PREFILL=1` already uses DMA prefill. | Worth verifying `--prefill auto` vs `--prefill 512` (which shrank to `256` in `0.1.84`) in today's `0.1.94` benchmark! | **Low-hanging check:** verify `Qwen3.8` launcher already uses `--vram-reserve-mib 208` (layer-major prefill) and test `--prefill auto` on `xps15-9560`. |
| **4** | **Sweep CPU thread counts (never blind all-core)** | **Already adopted & proven!** We swept threads on every model: Qwen4 `10w` (6P+4E, fixed in PR `#11117`), Qwen3.8 `WORKERS=3` or `5` (6 workers triggered 37 s CPU brake), NemoChonk `THREADS=14` under `POWERCAP=1` vs default `10` stock. | **Already adopted** (`--pool-workers 3` = 3 workers + 1 host = 4 physical cores, avoiding HT thrash). | **Done** (and we already found that our Raptor Lake 6P+8E benefits from E-cores when unpinned, unlike EPYC NUMA/CCX). |
| **5** | **Own workload expert profile (`36 → 42 tok/s`) + live decaying VRAM cache** | **HIGH-VALUE IDEA TO CHECK!** For Qwen4 & Qwen3.8 we already use both a **learned profile** (`expert-profile-learned-snap.bin`, `92.8–94.7%` hit rate) AND Strata's live adaptive cache. **HOWEVER, on NemoChonk GSQ-RCO (`ncx`)**: `v0.2.42` just embedded Strata's *stock* static prior (`ncx_gguf_prior.hpp`, 28×512), giving `51.7–58.1%` hit rate on our prompts — **we haven't yet tested recording our OWN coding/agent workload routing profile (`NCX_PRIOR_FILE`)** from `pi` / PatchEval sessions vs the stock `STRP` prior! | Uses the learned Qwen4 profile copied from the primary laptop (`39.5%` hits across 377 slots). Could refresh `expert-profile-learned-snap.bin` from newer agent sessions if workload drifted, though with only 377 slots (~3.7%) live adaptation dominates. | **ACTIONABLE WIN TO TEST on XPS 15 9530:** Capture our own coding/agent routing histogram on NemoChonk (`IQ3_XXS` / `IQ3_S`) and A/B test a workload-specific `NCX_PRIOR_FILE` vs stock `ncx_gguf_prior.hpp` (Alexey saw `+16.7%`, `36 → 42 tok/s` from own vs stock profile!). |
| **6** | **DIMM / Chassis Heat Trap (`22.7 → 6.6 tok/s` in minutes)** | **Already painfully known & solved!** On Dell XPS 15 9530, `SEN6` chassis/VRM/RAM proximity triggers the 400 MHz CPU brake; we already built `POWERCAP=1` (`xps15-powercap`), `0.0%` brake profiles, and mandatory cooldown rules. **One extra check:** we log `SEN6` and CPU/GPU temps, and could also inspect DDR5 SPD5118 RAM temperatures (`sensors` / `spd5118`) during long NemoChonk runs just in case RAM itself throttles! | **Already tracked!** `telemetry-logger.py` logs `TMEM` and `SEN2/3/4` VRM sensors at 1 Hz specifically because XPS 15 9560 suffers VRM overheat shutdowns. | **Quick sanity check:** verify whether `spd5118` / `TMEM` rises during long NemoChonk runs on XPS 15 9530. |
| **7** | **Mistake 3 (cover tease): *Don't tune on 30-tok tests & wide drafts*** | **Already our house rule!** Every benchmark uses multi-prompt cooled 2-pass ABBA + 512–4.5k sustained turns + 8-task real coding agent (`pi v1.11.0`) + PatchEval; we already rejected wide `--spec 7/8` & `UBTREE` (`T16`) because wider drafts triggered extra cold CPU misses on 8 GB VRAM. | Today's `0.1.94` benchmark expands beyond Dec 21's single 160-tok prompt to include a 480-tok prefill + 256-tok greedy + 256-tok sampled suite. | **Done** (would still be nice to see Slide 4/4 if saved later, to confirm if there are any extra draft-width heuristics). |

---

## Summary: What Actually Helps Us From Alexey's Slides?

1. **Most of Alexey's headline fixes are already implemented in our stack** (GSQ-RCO non-uniform quants, hybrid CPU+PCIe miss routing, swept thread counts, adaptive live expert cache, thermal/power-cap controls, long-prompt/real-agent testing instead of 30-tok micro-tests).
2. **Do NOT blindly apply "CPU-only decode / no PCIe" on either laptop:** that advice depends on EPYC's `82 GB/s` 8-channel DDR4 being `6.3×` faster than PCIe 3.0 (`13 GB/s`). On our 2-channel laptops (`26.1 GB/s` on 9530, `5.8–10 GB/s` on 9560), Strata's hybrid PCIe + CPU split is strictly better.
3. **#1 Concrete Actionable Experiment to Try Next:** Build a **coding/agent-specific NemoChonk routing prior** (`NCX_PRIOR_FILE`) from real `pi` / PatchEval coding sessions and A/B test it against `v0.2.42`'s embedded stock prior (`ncx_gguf_prior.hpp`) — Alexey saw **`+16.7%` (`36 → 42 tok/s`)** swapping stock for workload-specific profiles on a larger MoE.
4. **#2 Quick Housekeeping Checks:** Confirm `launchers/qwen38-flash-next-strata-serve.sh` uses `--vram-reserve-mib 208` (layer-major DMA prefill) and check DDR5 `spd5118` temps during sustained NemoChonk runs.
