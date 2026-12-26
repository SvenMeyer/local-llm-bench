# NemoChonk-Nano-95B speed ideas (lossless), prioritized

**Date:** 2026-12-25
**Scope:** read-only review of `local-llm-bench` and `_strata_ncx_src/` (Strata v0.2.42 `ncx`)
**Target:** Dell XPS 15 9530, RTX 4070 Laptop 8 GB, i7-13700H, 128 GB DDR5-5200, GSQ-RCO IQ3_XXS / IQ3_S + DMTP-5

Line numbers refer to `_strata_ncx_src/`. No file in the repo was changed.

**How to read the evidence labels**

| Label | Meaning |
|---|---|
| **[repo]** | Measured on this workstation, taken from the repo docs |
| **[code]** | Read directly in the source |
| **[micro]** | CPU microbenchmark I ran for this review (Appendix A). Same CPU model, but an 8-vCPU sandbox with no GPU, no power cap control, random weights and stand-in codebooks. Use the ratios, not the absolute times |
| **[est]** | My arithmetic. Not measured |

---

## 1. Summary

**Main conclusion:** the CPU-computed expert misses look like the critical path. They cost about 19–27 ms of a 41.5 ms cycle **[est]**, so the best ideas shrink that work. Confirm this first with Experiment 0 (section 3).

| # | Idea | Effort | Decode gain [est] | Evidence |
|---:|---|---|---:|---|
| 1 | Sparse 4-bit column layout for CPU W2, prebuilt | Medium | **+6 to +14%** | Prototype: W2 −46 to −48%, whole miss leg −25% [micro] |
| 2 | Stop doing promoted experts twice (CPU compute *and* upload) | Medium | **+3 to +11%** | Duplicate work confirmed [code] |
| 3 | Keep the trunk in native IQ, not 144-byte R4 (`NCX_R4_TRUNK=0`) | **Env only** | **0 to +8%** | Inflation confirmed [code]; size depends on the tensor mix |
| 4 | Group verify rows that share a cold expert (disabled today by `NCX_CPU_INT8=1`) | **Env only** | **−3 to +8%** | Bit-identical, −31% at 2 rows per expert [micro]; real sharing rate unknown |
| 5 | Start CPU misses sooner / turn on ShortcutMoE overlap | Env, then small patch | +1 to +5% | Off on Ada [code]; +5.1% on a 5080 (source comment) |
| 6 | Shrink the permanent prefill scratch (`NCX_TMAX=128`) | **Env only** | +0.4 to +1.2% | 141 MiB, about 65 slots [est] |
| 7 | Tune and repair the promotion policy | Env, then small patch | 0 to +4% | Knobs never swept; one swept knob is dead code [code] |
| 8 | Warm the L2 cache while the GPU waits for the CPU | Small patch | 0 to +5% | Mechanism exists but is limited to `T == 1` [code] |
| 9 | ReLU²-sparse GPU W2 for the trunk | Medium | +1 to +2.5% | Track A precedent [repo] |
| 10 | Fewer CPU watts: `tpause` waits, 2 MiB-aligned R4 arena | Small | 0 to +3% under `POWERCAP=1` | CPU supports WAITPKG |
| 11 | Prefill: stop uploading cold experts twice | Small, then medium | 4K prefill +20 to +30% | Chunk split confirmed [code] |
| 12 | Prefill: share small agent turns between CPU and PCIe | Medium | 100–400-token turns −25 to −45% prefill time | Prior-based model [est] |

**Gains do not add up.** Ideas 1, 2, 4 and 7 all shrink the same CPU leg, and the GPU floor (roughly 17 ms trunk plus drafting) caps the total. A realistic combined target is about 45–50 t/s stock, from 40.75 today **[est]**.

**Prefill has limited end-to-end weight.** In the IQ3_XXS `agent8` run, decode took about 947 of 1,032 s, so everything else (prefill, tools, overhead) is at most 8.3% of wall time.

**Do these first, in order:** Experiment 0, then the env-only A/Bs (ideas 3, 4, 5, 6), then build idea 1.

---

## 2. Where the time goes

### Measured baseline [repo]

| | IQ3_XXS | IQ3_S |
|---|---:|---:|
| Stock ABBA decode | 40.75 t/s | 39.29 t/s |
| Time per cycle | 41.46 ms (engine) | 48.45 ms (wall column) |
| Hot VRAM slots | 1,574 | 1,427 |
| `POWERCAP=1` g975 decode | 35.30 t/s | n/a (34.94 at g1050) |
| 1K / 4K prefill | 485.8 / 593.9 tok/s | 473.0 / 576.0 tok/s |

Also measured: VRAM hit rate 51.7–58.1%, about 1.64–1.76 tokens per cycle, GDDR6 about 170 GB/s at 35 W, PCIe 12.7 GB/s, DDR5 42.7 GB/s at 14 threads, CPU kernel 0.080 ms per (expert, row) at 10 threads.

### Time model [est]

- Each token row uses 28 layers × 10 experts = 280 experts.
- At a 53.6% hit rate, that leaves about 130 misses per row, or 260–390 per cycle for windows of 2–3 rows.
- At 0.080 ms each, the CPU leg is **about 21–31 ms per cycle** (about 19–27 ms for 2–2.5 rows across the measured hit range).
- My sandbox run gave about 0.09 ms per job on 8 threads **[micro]**, which supports the per-job figure.
- The GPU trunk reads 2.66 GiB per window: about 17 ms at 170 GB/s.

CPU and GPU work partly overlap, so these do not simply add to 41.5 ms.

**Value of a saved millisecond on the critical path:** 1 ms = +2.5%, 3 ms = +7.8%, 5 ms = +13.7%.

**Value of hit rate:** one percentage point removes about 7 CPU jobs per cycle, or up to 0.56 ms. The repo's own prior experiment implies less, about 0.4–0.8% throughput per point. I use the range 0.4–1.35%.

---

## 3. Experiment 0: profile first

The repo has no per-phase profile of `ncx` with GSQ. Every estimate here depends on which leg is critical.

**Run**
1. Print the GGUF tensor types of the non-expert tensors with `bench/gguf_head.py`. This decides idea 3.
2. `NCX_PROF=1 ncx tprof --T 1`, then `--T 3` and `--T 5`. The `[prof] windows … % shared` line (`ncx_main.cu:815`) decides idea 4. Profiling disables overlap and graphs, so use it for shares, not for speed.
3. `NCX_HT=1` for the per-layer host clock and `NCX_FWD_TIME=1` for forward time (both `T == 1`).
4. Add three counters to a scratch build: time blocked in `cpool->wait()` (phase 2 of `run_moe_pool`), promotions per cycle, and jobs per layer.

**Decision rule**
- `cpool->wait()` blocks for more than 8 ms per cycle: do ideas 1, 2 and 4 first.
- It blocks for less than 3 ms: the GPU is critical. Do ideas 3, 8 and 9 first and lower the estimates for 1, 2 and 4.

### Common protocol for every A/B below

Follow `AGENTS.md`:
- `q8_0` KV and flash attention on.
- `gpu_unlock` checked at session start.
- Cooled 2-pass reversed ABBA, starting at `SEN6 <= 56 °C` and `CPU <= 62 °C`, with identical cache warm-up.
- Log GPU W, SEN6 start and end, brake seconds, hit rate, tokens per cycle and **ms per cycle**.
- Announce expected wall time and a local ETA. The 4-prompt set is 1,280 tokens per arm and pass, so two arms × two passes is about 2 minutes of generation, plus loads (11.5 s each) and cooldowns. Take the cooldown time from your latest run.

**Judge by ms per cycle at matched window size, not t/s.** Tokens per cycle varied from 1.643 to 1.755 between equivalent arms, which hides gains under about 5%.

**Check that the variable reaches the engine.** The launcher writes only eight named `NCX_*` variables (plus the prior) into its config. New variables in this report are not in that list, so add them or confirm them in the engine log.

---

## 4. Decode ideas

### Idea 1. Sparse 4-bit column layout for CPU W2

**1. Mechanism and bottleneck**
- W2 receives a ReLU² activation that is 85.61% exact zeros **[repo]**. Only 6.95% of 32-wide blocks are fully zero, so the row-major kernel can skip almost nothing.
- `rows_iq_std_m_avx2` (`ncx_cpu_expert_iq_avx2.cpp:257`) therefore still reads and decodes about 93% of W2.
- `NCX_IQ_W1_R4=1` accelerates W1 only. W2 still runs on raw IQ with codebook lookups.
- Storing W2 by column means only the 14.4% live columns are touched: about 0.37 MB read instead of about 1.06 MB **[est]**.

**2. Why it is lossless**
- It stores the same 4-bit codes and the same scales as `CpuR4Blk`. There is no INT8 re-rounding.
- Accumulation stays in integers within each 256-weight block. Only the order of the final float additions changes.
- Prototype versus today's kernel: relative L2 difference **1.1e-7** **[micro]**. So it is numerically equivalent but not bit-identical.

**3. Estimated gain**

| 12 experts × 1 row, 8 threads [micro] | Run 1 | Run 2 |
|---|---:|---:|
| W1 (R4, today) | 0.444 ms | 0.446 ms |
| W2 raw IQ (today, mean of two arms) | 0.520 ms | 0.568 ms |
| **W2 nibble-column prototype** | **0.280 ms** | **0.294 ms** |
| W1 + W2 change | −25% | −27% |

A 25% cut of a 21–26 ms leg is 5–6.5 ms. If 50–80% of that is on the critical path, the gain is 2.5–5 ms, or **+6 to +14%**.

**4. Implementation, complexity, risk**
- Layout: tiles of 64 rows × 256 columns, 8,960 bytes each. 1.72 MB per W2.
- The kernel is about 30 lines (Appendix A). ReLU² output is non-negative, so `vpdpbusd` applies directly.
- Hook in where `u_w2_col` is used today (`ncx_cpu_expert.cpp:738`).
- **Why this avoids the earlier failure:** `NCX_IQ_W2_COL=1` was rejected for its 3.19 MiB per expert, runtime build contention and INT8 rounding. This is about half the size, has no re-rounding, and is **built once into a sidecar file** and loaded at start, so no build runs during decode.
- RAM: up to 23 GiB for all 14,336 experts, on top of 30.5 GiB pinned and up to about 24 GiB of W1 R4. That fits in 125 GiB. Restricting it to frequently missed experts would shrink it.
- Risk: medium-low. IQ4_XS, Q4_K and Q8_0 experts keep the raw path.

**5. Falsifiable experiment**
- First, extend `ncx_cpu_expert_test --iq-test` with real slabs at 10 and 14 threads. **Drop the idea if the W1 + W2 time falls by less than 12%.**
- Then ABBA in `serve`, stock and `POWERCAP=1`. **Adopt at ≥ 3% lower ms per cycle** with a passing golden/KL check and 8/8 on `agent8`.

---

### Idea 2. Use promoted experts in the same layer

**1. Mechanism and bottleneck**
- In production every miss goes to the CPU, up to 20 per layer at 10 threads (`cpu_max_pinned`, slow-link policy at `ncx_main.cu:3068–3074`).
- After the CPU batch is submitted (`:4226`), `enqueue_async_promos(l, cpu_list, …)` picks up to 3 of **those same experts** and uploads them (`:3953`).
- So a promoted expert is read from DDR5 twice: once by the CPU kernels and once by the PCIe copy. The upload also competes for DDR5 during the CPU leg.
- Fix: choose promotions **before** building `cpu_list`. Any that can arrive in time go to the existing `missing` path, which uploads and computes on the GPU.

**2. Why it is lossless**
- Same weights and formula. Which device computes a given expert already changes from cycle to cycle.
- CPU and GPU kernels round slightly differently, so greedy text can diverge, as it can today whenever the cache state differs.

**3. Estimated gain**
- One upload takes 0.18 ms and one CPU job takes 0.080 ms per row, running in parallel.

| Promotions used per layer | CPU leg at 11.6 jobs per layer | Saved per cycle |
|---:|---:|---:|
| 0 | 0.93 ms | n/a |
| 1 | 0.85 ms | 2.2 ms |
| 2 | 0.77 ms | 4.5 ms |

- That is an upper bound of **+5 to +12%** if the CPU leg is fully critical. I use **+3 to +11%** because the real promotion rate is not recorded anywhere in the repo.

**4. Implementation, complexity, risk**
- Split `enqueue_async_promos` (`:3921`) into "select" and "issue". Call "select" before the loop at `:4113–4124`.
- Rule: send expert *k* to the GPU only if `k × 0.18 ms + GPU time < remaining CPU jobs × measured job time`. Otherwise keep today's behaviour.
- **Why this differs from the rejected `DECODE_PCIE_SPLIT=2`:** that flag added two uploads per layer and lost bandwidth to the drafter. This uses only uploads that already happen, so PCIe bytes do not increase.
- Risk: medium. Phase 2 now waits on `ev_copy` for those experts, so a mis-tuned rule can stall the GPU.

**5. Falsifiable experiment**
- Count promotions per cycle first. **Below about 15 per cycle, drop the idea.**
- Then ABBA. **Adopt at ≥ 3% lower ms per cycle** with total `tier.fetch_bytes` within 5% of baseline.

---

### Idea 3. Keep the trunk in native IQ on this card

**1. Mechanism and bottleneck**
- On NVIDIA, `up_q()` repacks every IQ1–IQ3 trunk tensor to R4 at load (`ncx_main.cu:1009–1019`). `NCX_R4_TRUNK` defaults to on.
- R4 uses 144 bytes per 256 weights, against 98 for IQ3_XXS and 110 for IQ3_S.
- This costs expert slots **and** GDDR reads in every window, on a card limited by both.
- The source's own AMD note says native IQ beat R4 for bandwidth-bound decode (`:985–986`). The NVIDIA results favouring R4 come from 72–96 GB cards.
- I found no test of this flag in the docs, benches or launchers.

**2. Why it is lossless**
- The weights are identical in both formats. The GPU kernel supports both (`k_gemv_iq_q8`, `ncx_iq_trunk.cuh:63`).
- Lanes group elements differently, so the last float bits can differ. It needs a golden check, not a quality evaluation.

**3. Estimated gain, per 1 billion trunk weights stored as R4**

| Native format | VRAM freed | Extra slots | GDDR time saved per window |
|---|---:|---:|---:|
| IQ2_S | 231 MiB | 106 | 1.42 ms |
| IQ3_XXS | 171 MiB | 79 | 1.06 ms |
| IQ3_S | 127 MiB | 58 | 0.78 ms |

- The trunk holds roughly 4 billion quantized weights. **I could not determine how many are IQ1–IQ3**: Q4_K also uses 144 bytes, and the allocation file on Hugging Face was not reachable from here.
- If none are, the gain is zero. If 2 billion are IQ3_XXS, it is about 158 slots (+2 points of hit rate) plus up to 2.1 ms.

**4. Implementation, complexity, risk**
- Zero code to test: `NCX_R4_TRUNK=0`.
- Known cost: the single-launch fused GDP input needs all four matrices in R4 (`all_r4`, `ncx_iq_trunk.cuh:386`). Native IQ falls back to five launches per GDP layer.
- Follow-up if results are mixed: choose per tensor. Keep GDP inputs in R4 and leave the shared and dense experts native, or write a fused native variant.
- Prefill may slow slightly, because decoding uses codebook lookups.

**5. Falsifiable experiment**
- Read the tensor types first (Experiment 0). **If under 0.5 billion weights are IQ1–IQ3, skip it.**
- ABBA with `NCX_R4_TRUNK=0`. Confirm a smaller "trunk uploaded" figure and more slots in the log. **Adopt at ≥ 2% lower ms per cycle and ≤ 3% prefill loss.**

---

### Idea 4. Group verify rows that share a cold expert

**1. Mechanism and bottleneck**
- The CPU pool can run several rows through one pass over an expert's weights. It is on by default, but the guard is `if (I.group && !I.use_q && n > 1)` (`ncx_cpu_expert.cpp:646`).
- The launcher sets `NCX_CPU_INT8=1`, which makes `use_q` true on this CPU (`:606–628`). **Grouping is therefore off in production**, and in the published GSQ benchmarks that set the same flag.
- For IQ experts the INT8 flag brings nothing: the IQ kernels already use quantized activations. It also runs `q2.quant` (`:376`) and `q1.quant` (`:776`), whose results IQ codes never use.
- The drafter never uses the CPU pool, so it is unaffected.

**2. Why it is lossless**
- Output files from both modes were **byte-identical** across all tested job mixes **[micro]**.

**3. Estimated gain [micro, 8 threads, ABBA means]**

| Job mix | `INT8=1` (today) | `INT8=0` (grouped) | Change |
|---|---:|---:|---:|
| 12 experts × 1 row | 1.059 ms | 1.129 ms | **+7%** (slower) |
| 11 jobs, 1 shared pair | 0.995 ms | 0.966 ms | −3% |
| 6 experts × 2 rows | 1.046 ms | 0.719 ms | **−31%** |
| 4 experts × 3 rows | 0.912 ms | 0.538 ms | **−41%** |

- Break-even is at roughly 6–8% shared jobs.
- If rows were independent, sharing among cold experts would be only 1–3% (from the embedded prior). Neighbouring tokens are usually correlated, but **I have no measurement for this model**.
- At 20% sharing the gain would be about +5%. With almost none, it is a small loss. The +7% cost with no sharing is not explained and its spread overlaps the baseline.

**4. Implementation, complexity, risk**
- Test: `NCX_CPU_INT8=0`.
- Better fix (about 10 lines): in `submit()`, disable `use_q` for a batch when all jobs are IQ, and group only slabs that actually repeat. That should keep the gain and avoid the loss.
- Risk: very low.

**5. Falsifiable experiment**
- Read `% shared` at `T = 2–5` from `NCX_PROF`. That counts all experts, so it overstates sharing among cold ones.
- ABBA `NCX_CPU_INT8=0` against `1`. **Keep 1 if ms per cycle does not improve by at least 1%.**

---

### Idea 5. Start CPU misses sooner

**1. Mechanism and bottleneck**
- Routed experts read the residual from *before* the mixer, so their ids are known early.
- Ada uses the `defer_pool` path (`ncx_main.cu:4762`). The host queues the id copy, then launches the mixer and shared expert, and only then waits for the ids. CPU work cannot start until those launches are issued.
- The two-stream overlap path is on for Blackwell but never set for Ada (`ncx_arch.hpp:103`, `209–228`). The source records 120.6 → 126.7 t/s (+5.1%) on a 5080.

**2. Why it is lossless:** same operations, different order and stream.

**3. Estimated gain**
- Early dispatch: 20–50 µs per layer × 28 = 0.6–1.4 ms, or **+1.5 to +3.5%**.
- Overlap: up to +5%, probably less here because both streams share 170 GB/s.
- **Overlap has a VRAM cost.** It turns off buffer aliasing (`alias_mix_exp`), costing about 68 MiB or 31 slots at `Tmax=512`.

**4. Implementation, complexity, risk**
- Test first: `NCX_OVERLAP=1`. Add `NCX_TMAX=128` in both arms so the slot cost is only about 8 slots.
- Patch: poll `cudaEventQuery(ev_ids)` between the mixer and shared launches in `defer_pool`, and submit the CPU jobs as soon as it completes. About 30 lines, no VRAM cost.
- Risk: low.

**5. Falsifiable experiment**
- Three arms: baseline, `NCX_OVERLAP=1`, early-dispatch patch, all at the same `NCX_TMAX`. **Adopt whichever saves at least 1 ms per cycle.** Drop overlap if it does not.

---

### Idea 6. Shrink the permanent prefill scratch

**1. Mechanism and bottleneck**
- Row scratch is allocated permanently for `Tmax` rows. The default on cards under 10 GiB is 512 (`ncx_main.cu:5385`), but decode uses at most 8.
- Larger prefills already borrow their scratch from the hot pool (`pp_begin`, `:3261`), so the permanent copy only serves prefills of 512 tokens or fewer.

**2. Why it is lossless:** only buffer sizes change. Different chunk sizes can alter the last float bits in prefill.

**3. Estimated gain:** about 385 KB per row.

| `NCX_TMAX` | VRAM freed | Slots | Hit rate (prior slope) |
|---:|---:|---:|---:|
| 128 | 141 MiB | about 65 | +0.9 points |
| 64 | 164 MiB | about 75 | +1.1 points |

That is **+0.4 to +1.2%** decode.

**4. Implementation, complexity, risk**
- Zero code: `NCX_TMAX=128`.
- Prefills of 129–512 tokens will now borrow and restore slots, adding roughly 10–20 ms each.
- Confirm that the slot count rises and free VRAM stays near 203 MiB.

**5. Falsifiable experiment**
- Compare `NCX_TMAX` 512, 128 and 64 on slots, ms per cycle, and prefill time at 200, 500 and 1,181 tokens. **Reject if short-turn prefill grows by more than 50 ms.** The decode gain is near the noise floor, so accept on slot count and hit rate if ms per cycle is not worse.

---

### Idea 7. Tune and repair the promotion policy

**1. Mechanism and bottleneck: four findings [code]**
- **`NCX_CPU_ADMIT` does nothing in the default configuration.** It is read only in the non-async branch (`ncx_main.cu:4130`), while production takes the branch at `:4103`. If 0.1.91 had the same code, the Dec-23 sweep of this knob measured noise.
- The live knobs, `NCX_PROMO_BUDGET` (3) and `NCX_ADMIT_MARGIN` (1.00), do not appear in any doc or bench.
- `reset()` overwrites learned heat with the static prior (`:4443–4452`) while cached experts stay resident. After a reset, the policy may evict useful experts.
- Rows from **rejected** drafts add heat too (`:4100`), and heat decays per row fed, not per token accepted.

**2. Why it is lossless:** it only changes where an expert is computed.

**3. Estimated gain:** 0 to +4%. A margin above 1.0 should reduce churn: each avoided upload frees 2.28 MB of DDR5 and PCIe traffic. The flat coding-prior result suggests the cache already adapts well, so expect the low end.

**4. Implementation, complexity, risk**
- Sweep first: budget 0, 1, 2, 3, 6 and margin 1.0, 1.25, 1.5.
- Then two small patches: keep heat across `reset()` within a conversation, and apply heat after acceptance using accepted rows only.
- Do this after idea 2, which changes what a promotion costs.

**5. Falsifiable experiment**
- Use `sustained_512` plus a multi-turn replay, and log hit rate and `fetch_bytes`. **Reject if no setting beats the default by 1.5% in ms per cycle.**
- Correct the `NCX_CPU_ADMIT` entry in `docs/evaluated-alternatives.md` either way.

---

### Idea 8. Warm the L2 cache while the GPU waits

**1. Mechanism and bottleneck**
- While the GPU waits for CPU experts, its memory bus is idle.
- `ncx` can already read the next layer's weights into L2 on a side stream (`launch_l2_prefetch`). The source reports 198 → 218–222 t/s on a PRO 6000.
- It is off for Ada and limited to `T == 1` (`pfw`, `ncx_main.cu:4766`), so speculative windows never use it.
- The 4070 Laptop is listed with 32 MB of L2 ([TechPowerUp](https://www.techpowerup.com/gpu-specs/geforce-rtx-4070-mobile.c3944)).

**2. Why it is lossless:** it only reads memory.

**3. Estimated gain:** warming about 16 MB saves up to 0.09 ms per layer, so at most about 2 ms per cycle (**0 to +5%**). It is zero if the GPU never idles and negative if the reads compete with live work.

**4. Implementation, complexity, risk**
- Allow `T <= 8`, and trigger only after this layer's GPU work is queued and CPU jobs are still pending.
- Warm the next layer's router gate, down projection and first part of `w_in`, capped at 12–16 MB.
- Risk: medium. The source shows this is sensitive to the block count.

**5. Falsifiable experiment**
- Quick check without code: `--spec 0`, `NCX_PF=1`, `NCX_PF_MODE=2`, sweeping `NCX_PF_BLOCKS` 8, 16, 24. **If no setting gains at least 2% at `T = 1`, do not write the patch.**

---

### Idea 9. ReLU²-sparse GPU W2 for the trunk

**1. Mechanism and bottleneck**
- `k_gemv_iq_q8` (`ncx_iq_trunk.cuh:63`) has no zero check. It reads all of `shared_w2` and `dense_w2`, whose inputs are 51.88% and 73.20% zeros **[repo]**.
- The zero-lane skip in `ncx_iq_experts.cuh:148` covers routed experts only.

**2. Why it is lossless:** skipped terms are exact zeros. Column order changes float summation order only.

**3. Estimated gain**
- Track A measured 2.99× on `dense_w2` and 1.29× on `shared_w2` with this approach on Q8_0.
- On the smaller 4.5-bit trunk the saving is about 1.5 ms at `T = 1`, falling to roughly 0.5–1 ms for wider windows, because a column is skippable only if it is zero in every row. **+1 to +2.5%.**

**4. Implementation, complexity, risk:** column-major nibble repack at load with the same 144 bytes per block, plus one kernel. Start with `dense_w2`: it is sparser, and dense layers have no CPU leg to hide behind. Medium effort, and it conflicts with idea 3 for the tensors involved.

**5. Falsifiable experiment:** kernel microbenchmark at `T = 1, 2, 3` with captured activations. **Drop if `dense_w2` is under 1.5× at `T = 2`.** Then ABBA.

---

### Idea 10. Spend fewer CPU watts

This targets `POWERCAP=1`, where the CPU is held to 19 W and any saved watt becomes clock speed.

**1. Mechanism and bottleneck**
- Idle workers spin on `_mm_pause` for 200 µs before sleeping (`spin_us`, `ncx_cpu_expert.cpp:232`, `505`). With a batch every layer, they may spin through most gaps.
- R4 buffers are allocated separately with 64-byte alignment (`ncx_cpu_expert_iq_fast_avx2.cpp:613`). At 1.77 MB, a single buffer cannot contain a full 2 MiB huge page of its own.

**2. Why it is lossless:** waiting and memory placement only.

**3. Estimated gain:** 0 to +3% under the cap, about zero at stock. I found no published power figures for these CPUs.

**4. Implementation, complexity, risk**
- Replace the spin with `tpause`. The CPU reports the `waitpkg` flag. Linux limits each wait to 100,000 TSC cycles by default ([kernel patch series](https://lore.kernel.org/all/1560994438-235698-4-git-send-email-fenghua.yu@intel.com/t/)), which is long enough.
- Allocate the R4 cache as one 2 MiB-aligned arena with `madvise(MADV_HUGEPAGE)` ([kernel docs](https://docs.kernel.org/6.19/admin-guide/mm/transhuge.html)). This needs no `sudo`, unlike the rejected explicit huge pages.
- Risk: low. Wake-up latency could rise slightly.

**5. Falsifiable experiment**
- Zero-code probe first: `NCX_CPU_SPIN_US` 0, 50, 200, 1000 under `POWERCAP=1`, logging package watts. **If watts move by less than 0.5 W, skip `tpause`.**
- For the arena, compare DTLB misses and kernel time in the CPU test. **Drop below a 3% gain.**

---

## 5. Prefill ideas

**Benchmark warning:** `ncx bench` and the CLI use the layer-major path (`prefill_prompt` → `prefill_super`). Production `serve` calls `forward()` per chunk (`ncx_serve.inc`, prefill loop near line 811). **CLI prefill results do not predict `serve`.**

### Idea 11. Stop uploading cold experts twice

**1. Mechanism and bottleneck**
- Each `serve` chunk uploads every cold expert it touches, then forgets it. At 1,000+ tokens that is nearly all of them: up to about 27 GB, or 2.2 s at 12 GB/s **[est from prior, upper bound]**.
- The measured 1K prefill takes about 2.4–2.5 s in total, so it looks almost entirely PCIe-bound.
- `next_serve_prefill_chunk` (`ncx_prefill_clamp.hpp`) also cuts chunks at every multiple of 4,096 (`to4k`). The 5,051-token benchmark therefore runs as 4,096 + 955 tokens and **uploads the cold set twice**: up to 4.5 s of its 8.57 s.
- Agent turns pay this too, whenever a turn crosses a 4,096 boundary. A 1,000-token turn does so about 24% of the time.

**2. Why it is lossless:** same computation in larger chunks. Chunk size already varies between requests.

**3. Estimated gain**
- One pass instead of two saves up to 2.1 s: 8.57 → about 6.5–7 s, or **+20 to +30%** (roughly 710–780 tok/s).
- A 16K prompt drops from four passes to two, or one with layer-major.

**4. Implementation, complexity, risk**
- **Step A (small):** cut at a multiple of 4,096 only if the remaining tokens would not fit in the chunk, and set `NCX_PP_CHUNK=8192`. Scratch is about 245 KB per row and borrowing is capped at 78% of the hot pool, so roughly 11,000 rows fit. Cost: fewer checkpoints inside long prompts.
- **Step B (medium):** use `prefill_super` in `serve`. It must also save GDP state at checkpoints and keep final hidden states for DMTP-5, neither of which it does today.
- Risk: low for A, medium for B. Larger chunks evict more hot slots, which must be restored (up to about 0.2 s).

**5. Falsifiable experiment**
- No code needed for the premise: the engine already logs `[pp-pool] PCIe during the prefill: … GiB … GB/s`. **If the 5,051-token prompt uploads less than 1.5× the 4,096-token one, the idea is wrong.**
- Then test step A at 1,181, 5,051 and 16K tokens. **Adopt at ≥ 15% better 5K prefill** and unchanged behaviour on multi-turn prefix reuse.

---

### Idea 12. Share small agent turns between CPU and PCIe

**1. Mechanism and bottleneck**
- CPU experts are only used for windows of 8 rows or fewer (`decode_like`, `run_moe_pool`). During prefill the CPU is idle while PCIe is the limit.
- In small turns, many uploaded experts serve only one or two rows. One upload costs 0.18 ms, the same as about 2.25 CPU rows.

**2. Why it is lossless:** same weights. Decode already mixes CPU and GPU experts. Prefill's CPU/GPU rounding would now differ slightly, so run a KL check.

**3. Estimated gain [prior-based, assumes independent rows]**

| Turn size | Cold experts touched | Used by ≤ 2 rows | Upload today | With CPU share |
|---:|---:|---:|---:|---:|
| 200 | 9,300 | 45% | 1.8 s | about 1.0 s |
| 400 | 10,700 | 26% | 2.0 s | about 1.5 s |
| 1,181 | 11,800 | 11% | 2.2 s | about 2.0 s |

Real text touches fewer distinct experts, so absolute times will be lower.

**4. Implementation, complexity, risk:** in the prefill branch of `run_moe_pool`, sort misses by row count, give the lowest to the CPU until both sides should finish together, and enlarge the `h_lat` and `h_ycpu` buffers. Use grouping (idea 4). Medium effort. Under `POWERCAP=1`, the extra CPU load needs a thermal check.

**5. Falsifiable experiment:** replay recorded `pi` turn sizes and compare prefill time per turn. **Adopt at ≥ 20% lower time for 100–400-token turns** with no added brake time.

---

## 6. Smaller or conditional ideas

| Idea | Why it might help | Do it only if |
|---|---|---|
| Miss-aware draft length: price each extra row by expected cold experts | `cost(t)` (`ncx_spec2.inc:335`) averages by window size only. One extra row costs about 10 ms of CPU work here | Experiment 0 shows wide variation in cycle time at equal window size |
| Move promotions into the drafting phase | CPU and PCIe are mostly idle while drafting | Idea 2 is rejected, or promotions remain after it |
| Fused wide read/write for GGUF | `use_wstep` is disabled for GGUF (`ncx_main.cu:4677`), costing extra launches per layer | GPU launch gaps show up in the profile. Needs GGUF-exact arithmetic |
| CUDA graphs for segments between host syncs | Pool mode launches everything eagerly | Launch overhead exceeds about 2 ms per cycle |
| Prebuilt W1 R4 sidecar | Removes runtime builds. Shares its loader with idea 1 | Idea 1 is adopted |

---

## 7. Rejected ideas I did not re-propose

These stay rejected, with no new angle found: coding prior file, speculative rejection sampling, DFlash2 on 8 GB, `--cpu-experts 6/8`, MTP hot experts 32/96, `KEEP_HOMELESS`, P-core pinning, `-march=native`, LDG.128 `lm_head`, `nvidia-smi -pl`, 5501 MHz VRAM, balanced fans, THREADS=10 under the cap, PL1 ≥ 22 W, and IQ2 quants.

**Rejected before, with a specific new angle here**

| Earlier rejection | Prior failure | What is different |
|---|---|---|
| `NCX_IQ_W2_COL=1` | 3.19 MiB per expert, build contention, rounding | Idea 1: 1.64 MiB, prebuilt, original 4-bit codes |
| `DECODE_PCIE_SPLIT=2` with DMTP-5 | Extra PCIe traffic | Idea 2: reuses uploads that already happen |
| Explicit huge pages | Needed `sudo` | Idea 10: aligned arena with `madvise` |
| `NCX_CPU_ADMIT=1/3` | Regressed in a single sweep | Idea 7: the knob is inactive in this code path |

**Checked and dropped during this review**
- *"Prefill uploads all experts even if unused."* True for the CLI path only. `serve` uploads just the experts it needs.
- *Certified pruning of `lm_head` rows using `min_p`.* A provably safe bound looks too loose at 3,072 dimensions to skip much.

---

## 8. Suggested order

1. **Experiment 0**, including the tensor-type dump.
2. **Env-only A/Bs**, one at a time: `NCX_R4_TRUNK=0`, `NCX_CPU_INT8=0`, `NCX_TMAX=128`, `NCX_OVERLAP=1` (with `NCX_TMAX=128` in both arms).
3. **Idea 1**, starting with real slabs in the CPU test.
4. **Idea 2**, then the idea 7 sweep.
5. **Idea 11 step A** for prefill.
6. Ideas 8, 9, 10 and 12 as the profile suggests.

Record failures in `docs/evaluated-alternatives.md`. Ideas 1, 2, 4 and 11 may interest upstream, but confirm with the user before posting anything to `Niko1221/Strata`.

---

## 9. Limits of this review

- **No GPU or full-engine run was possible.** All t/s gains are estimates.
- The claim that the CPU leg is critical is a model, not a measurement.
- The trunk tensor mix is unknown, which leaves idea 3 with a wide range.
- Expert-sharing and prefill figures use the embedded routing prior and assume independent tokens.
- I read the main decode, prefill, CPU, drafting and trunk paths. I did not fully read the DSA/GDP prefill kernels, pack loader, KV arena or vision code.

---

## Appendix A. CPU microbenchmark

**Setup**
- i7-13700H (`avx_vnni`) in an 8-vCPU sandbox, GCC 14.2, 8 threads, 128 synthetic IQ3_XXS experts. The working set is larger than the L3 cache.
- The repo snapshot lacks `strata-quant-common.h`, so I used stand-in codebooks with valid IQ3 values. This affects weight values, not the work done.
- W2 activations: 14.2% non-zero, 92.3% of 32-wide blocks live (the repo's measurements: 14.4% and 93%).
- Temperatures and clocks were not controlled. Arms were interleaved (W2) or run in ABBA order (grouping).

**W2 results (median and interquartile range, 12 experts × 1 row, 400 iterations)**

| Kernel | Run 1 | Run 2 |
|---|---|---|
| W2 raw IQ, first arm | 0.535 (0.437–0.855) | 0.571 (0.506–0.717) |
| W2 raw IQ, second arm | 0.505 (0.418–0.831) | 0.565 (0.499–0.663) |
| W2 nibble-column | 0.280 (0.252–0.359) | 0.294 (0.266–0.327) |
| W1 R4 | 0.444 (0.415–0.541) | 0.446 (0.421–0.499) |
| W1 raw IQ | 0.553 (0.455–0.878) | 0.612 (0.534–0.727) |

**Core of the prototype kernel** (one 64-row tile; not yet tuned)

```cpp
struct Blk {                       // 64 rows x 256 cols, 8,960 bytes
  float d[64];                     // exact super-scale per row
  struct { uint8_t sc[64];         // exact scale (2s+1) per row
           uint8_t c[32][32]; } ib[8];  // 32 columns x 64 nibble codes
};
// for each 256-column block s with q[s].nz32 != 0:
//   S[8] = 0                                  (int32, 64 rows)
//   for each live 32-column sub-block ib:
//     live = mask of non-zero activations
//     D[8] = 0
//     take live columns four at a time:
//       nibbles -> signed int8 via vpshufb, interleave the 4 columns,
//       D = vpdpbusd(D, broadcast(x0..x3), weights)   // x >= 0 after ReLU^2
//     S += D * sc[ib]                         (exact integer)
//   F += (d * q[s].d) * float(S)
```

The rows inside each tile are stored in the order the unpack instructions produce, so no permutation is needed in the inner loop.

## Appendix B. Formulas used

- Average expert: 30.49 GiB / 14,336 = 2.28 MB. Upload time at 12.7 GB/s: 0.18 ms.
- Decode rate: 1.755 tokens / 41.46 ms = 42.3 t/s, against the reported 40.75 t/s mean of per-prompt rates.
- Static coverage from the prior: 42.6% at 1,574 slots, 43.7% at 1,650, 45.9% at 1,800.
- Permanent scratch: 384,572 bytes per row aliased, 523,196 without aliasing. Borrowed prefill scratch: 245,436 bytes per row.
