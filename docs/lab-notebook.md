# AI-Runtime

Local LLM inference on this machine: **i7-13700H + RTX 4070 Laptop 8 GB**,
125 GB RAM, Manjaro KDE. llama.cpp built from source against CUDA 13.3.

Current focus: running **Qwen3.8-Flash-Next** (`unsloth/Qwen3.8-Flash-Next-GGUF`,
UD-IQ4_XS, 93.7 GB) — a 125 B / 6 B-active hybrid MoE, llama.cpp arch `qwen4exp`.

## Start here

| file | what it covers |
|---|---|
| **[llama-compile-guide.md](llama-compile-guide.md)** | machine spec, cmake flags and why, toolchain gotchas, how to rebuild or build a PR worktree |
| **[llama-run-guide.md](llama-run-guide.md)** | the model's architecture, memory budget, every runtime flag, MTP, sampling |
| **[llama-benchmark-and-tuning-guide.md](llama-benchmark-and-tuning-guide.md)** | how to measure, what to vary, **running log of configs tried and their tok/s** |
| **[llama-qwen38-flash-next-unsloth.md](llama-qwen38-flash-next-unsloth.md)** | **this combo:** Unsloth Studio + UD-IQ4_XS + MTP patch, RAM modes, how to start |
| **[llama-qwen38-benchmark-run.md](llama-qwen38-benchmark-run.md)** | **fresh session:** how to run the scaled Group A/B/C bench (start here) |
| **[llama-todo.md](llama-todo.md)** | open work and known unknowns |
| **[strata-engine-evaluation.md](strata-engine-evaluation.md)** | the Strata engine + ISTA-DASLab GSQ-RCO quants for *this* model — 8 GB VRAM arithmetic, quality evidence, and the test order |
| **[PATCHEVAL-RUNBOOK.md](PATCHEVAL-RUNBOOK.md)** | **benchmark a model or agent on PatchEval** (local or hosted, pi or mcode) and update the comparison report in [reports/](../reports/) |
| **[handover-strata-evaluation.md](handover-strata-evaluation.md)** | **next session starts here (2026-10-29)**: Qwen3.8 on Strata: setup, probe results, overnight eval, next decisions |
| **[handover-bonsai2-ada-evaluation.md](handover-bonsai2-ada-evaluation.md)** | **next session starts here (2026-10-28)**: Bonsai 2 27B on the Ada-surgery runtime: setup, all results, gotchas, and how to resume the thinking-off PatchEval |
| **[handover-gsq-q2_0-evaluation.md](handover-gsq-q2_0-evaluation.md)** | (done 2026-10-27) — self-contained: download Q2_0, launch it, benchmark against the UD-IQ4_XS baseline |
| `llama.cpp-test.sh` | append-only raw log: commands actually run, numbers actually measured, going back to 2026-04 |
| `llama-bench-ctx-sweep.sh` | context **allocation** sweep — what context fits and what reserving it costs. **Do not** use on this 90 GB model (respawns a server per size) |
| `llama-bench-occupied-ctx.py` | context **occupancy** probe — speed once the window holds real tokens |
| `gguf_head.py` | read a **remote** GGUF's header + per-tensor quant types via HTTP range request — validate a 70 GB download for ~24 MB |
| `llama-bench-qwen38-unsloth-occupied.sh` | one-shot Qwen3.8 occupied probe: one reload to 16384 + MTP, then ~0.5k/2k/4k/8k |
| `llama-bench-ternary-bonsai2.sh` | Ternary-Bonsai-2 PTQ1_0 / PQ2_0 llama-bench + ctx + occupied (Prism fork) |

Guides are the distilled knowledge; `llama.cpp-test.sh` is the raw history.
When a measurement changes what we believe, update the guide *and* log the raw
output.

## Builds

| path | version | purpose |
|---|---|---|
| `llama.cpp/` | `11011 (aa39d7a3e)` | canonical mainline. `/usr/local/bin/llama-server` symlinks here |
| `llama.cpp-mtp/` | `10802 (d1a92352c)` | git worktree of PR #28243 — **only** build that supports MTP for this model |
| `llama.cpp-prism/` | `10706 (1a07bfa5f)` | git worktree of `prism/prism` (PrismML-Eng/llama.cpp). **Required** for Ternary-Bonsai-2 `PTQ1_0` / `PQ2_0`. Do not install over `/usr/local/bin` |
| `llama.cpp-bin-backup-b10016/` | — | previous build's binaries, delete once the new one is trusted |
| `~/.unsloth/llama.cpp/` | `b11027-mix-pr220` `11166 (10921f3f1)` | Unsloth Studio engine. Official MTP pin `#144@ca1426903` (PR #220). Source `~/.unsloth/llama.cpp-mix-pr220/`. Published `b11027-mix-3e83366` still has the broken pin. See [setup](llama-qwen38-flash-next-unsloth.md) |

One canonical clone plus worktrees — do not add fresh clones.

## Launchers

All take env-var overrides, e.g. `LLAMA_ARG_CTX_SIZE=131072 ./llama-serve-…sh`.

| script | model |
|---|---|
| `llama-serve-qwen38-flash-next.sh` | Qwen3.8-Flash-Next (mainline build, **no MTP**) |
| `llama-serve-qwen38-flash-next-mtp.sh` | Qwen3.8-Flash-Next + MTP (`llama.cpp-mtp` / PR #28243) |
| `llama-serve-qwen38-flash-next-unsloth.sh` | Qwen3.8-Flash-Next via **Unsloth Studio** (tools off, full-RAM flags) |
| `llama-serve.sh` | Ornith 1.0 35B |
| `llama-serve-mtp.sh` | Qwen3.6-35B-A3B-MTP |
| `llama-serve-ornith-mtp.sh` | Ornith 35B + community MTP graft |
| `llama-serve-bonsai.sh` | Bonsai 27B Q1_0 (mainline) |
| `llama-serve-ternary-bonsai2.sh` | Ternary-Bonsai-2-27B PTQ1_0 / PQ2_0 (Prism fork) |

## Three things that will bite you

1. **Never pass `--no-mmap` or `--mlock`** to Qwen3.8-Flash-Next. 28.8 GB of it
   is an n-gram table loaded lazily row-by-row; either flag turns that into a
   real allocation. [Details](llama-run-guide.md#3-the-single-most-important-fact)
2. **MTP is not one binary.** Mainline **silently ignores** `-md`. Published
   Unsloth `*-mix-3e83366` **crashes** then pretends it loaded. Live engine is
   the PR #220 mix (`#144@ca1426903`) in `~/.unsloth/llama.cpp`.
   [Details](llama-qwen38-flash-next-unsloth.md#4-mtp-on-unsloths-engine)
3. **This model's sampling differs** from the other Qwen models here: temp
   **1.0**, min-p **0.0** (not 0.6 / 0.05).
   [Details](llama-run-guide.md#6-sampling--different-from-the-other-qwen-models-here)
4. **Allocated context ≠ usable context.** Reserving 180k costs ~12% TG, but
   *filling* 65k cost 23% and 129k cost 83% (Qwen3.6-35B-A3B, 2026-09-17). Always
   run both benchmark scripts; quoting only the allocation number overstates what
   you can actually use. Also: don't swap Unsloth Studio onto a local build — its
   `b11007-mix` fork measured **9% faster** than our `-march=native` b11011, because
   it already targets `sm_89` natively *and* carries modified quant/flash-attention
   kernels. Keep the local build for `llama-bench`/`llama-perplexity`, which Unsloth
   does not ship. [Details](llama-benchmark-and-tuning-guide.md#5-results-log)

---

*Status 2026-09-27: Qwen3.8-Flash-Next now runs the **GSQ-RCO Q2_0** quant by
default. Same engine, 16384 + MTP: **21.2 t/s TG at 8k occupied vs 9.8 t/s**
for UD-IQ4_XS (PP 180 vs 117), with 4.8 GB VRAM and 61 GiB RAM. Quality cost:
wikitext PPL 3.36 vs 2.74. The house Solidity prompt is correct at temp 1.0;
do not run it greedy. The engine is mix-pr220 plus an x86 Q2_0 AVX-VNNI kernel
(`11170 / a2fa025fb`, `llama-unsloth-mix-pr220-q2_0-build.sh`). The newer
b11160 mix was tested and rejected: no faster, and its CUDA fusion corrupts
greedy output. `QUANT=iq4xs` on the launcher restores UD-IQ4_XS. How to start:

**2026-10-27 quant shoot-out** (speed table, group H): GSQ IQ3_XXS (`QUANT=gsq-iq3xxs`) is the
quality pick at 11.3 t/s (KLD 0.29 vs IQ4_XS), Q2_0 stays the speed pick at ~21 t/s (KLD 0.50), and the
GSQ Coder (`QUANT=coder`) loses on both (5.4 t/s, KLD 0.94). All three passed 24/24 of the tool-calling
agent eval (`llama-agent-eval.py`).

**2026-10-26:** an `unsloth` update (2026.10.5) silently replaced the engine
with stock `b11541`, which has no x86 Q2_0 kernel (**3.5 t/s**). 11170 was
restored into `~/.unsloth/llama.cpp/build/bin` (stock kept in
`bin-b11541-stock`): 20–21 t/s TG and, from Studio's new `--ubatch-size 2048`,
PP ~300 t/s at 8k. **After every `unsloth` update, check
`~/.unsloth/llama.cpp/BUILD_INFO.txt`** and re-copy if it is not
`+q2_0-avxvnni`. UD-IQ4_XS needs ub 1024 with MTP (the launcher sets it). Group G.

[llama-qwen38-flash-next-unsloth.md](llama-qwen38-flash-next-unsloth.md).

Results: [llama-benchmark-and-tuning-guide.md](llama-benchmark-and-tuning-guide.md) §5 Groups E/F/G. One-row-per-config summary: [llama-speed-table.md](llama-speed-table.md).
How to bench: [llama-qwen38-benchmark-run.md](llama-qwen38-benchmark-run.md).
Do **not** use `llama-bench-ctx-sweep.sh` on this model.*

***Next step (optional):** only if Q2_0's quality cost shows in real work, try
GSQ `IQ3_XXS` (shard 1 only, +47.04 GB; shard 2 is byte-identical, so symlink it).
Free disk first: `/home` has ~20 G. Strata stays out of scope until then; see
[strata-engine-evaluation.md](strata-engine-evaluation.md).*

*Status 2026-10-28: Bonsai 2 27B on the Ada-surgery runtime (`llama-serve-bonsai2-ada.sh`): 1.5-2x stock Prism decode,
~30 t/s at 8k, PatchEval 9/20 with thinking on. Next step: resume the thinking-off PatchEval, see
[handover-bonsai2-ada-evaluation.md](handover-bonsai2-ada-evaluation.md) §7.*

*Status 2026-10-28 evening: **Bonsai 2 dropped** (not capable enough). Qwen3.8-Flash-Next on the **Strata engine** runs IQ3_XXS at ~38 t/s decode (llama.cpp ~9-10). Overnight result (2026-10-29): **Strata + ISTA IQ3_XXS + `--set STRATA_ROUTE_TAIL_SKIP=0` = 24/24 in 64.5 min vs llama.cpp 24/24 in 140 min**; pi agent 24/24 on it. Details and next steps: [handover-strata-evaluation.md](handover-strata-evaluation.md).*

*Status 2026-10-30: **PatchEval through pi (20 real bug fixes, 30 min each) on Strata: IQ3_XXS 14/20 and IQ3_S 14/20** (Bonsai 2: 9/20). IQ3_XXS decodes 24 t/s vs 17, IQ3_S needs 25% fewer tokens, so time per task is equal. UD-IQ4_XS 13/20 at 16 t/s (2026-10-31): no gain. **Daily pick: IQ3_XXS.** Details: [handover-strata-evaluation.md](handover-strata-evaluation.md).*

*Status 2026-11-01: **Ornith-1.5-122B UD-Q4_K_XL: PatchEval 9/20** (llama.cpp, 32k, 7 t/s: Strata refuses its IQ4_XS/Q6_K experts). 2.5x fewer tokens than Qwen3.8 but 3x slower decode, so 9 tasks hit the 30-min limit. **Strata updated to 0.2.9 (engine 0.1.55): it turns residency-biased routing OFF by default** (IQ3_S suite 24/24 but 16.3 t/s vs 24.2); add `--set STRATA_ROUTE_PRIOR=1.5` to keep the old setup. **Daily pick stays IQ3_XXS.** Details: [2026-11-01_11-00_Benchmark_Summary_Ornith-1.5-122B.md](2026-11-01_11-00_Benchmark_Summary_Ornith-1.5-122B.md).*

*Status 2026-11-02: **hosted DeepSeek V4.1 Flash (pi, think max) PatchEval 16/20 in 1.5 h for ~$0.81-0.97**, ahead of the best local model (Qwen3.8 IQ3_XXS/IQ3_S, 14/20, ~9 h). MiniMax M3.1 Flash dropped (3/6, ~$0.33/task). Report: [reports/2026-11-02_PatchEval_Report_local-vs-hosted.md](../reports/2026-11-02_PatchEval_Report_local-vs-hosted.md). Next runs: follow [PATCHEVAL-RUNBOOK.md](PATCHEVAL-RUNBOOK.md).*

*Status 2026-11-03: **Strata 0.2.9 speed restored**: `STRATA_ROUTE_PRIOR=1.5` is now in the saved launch configs and `patcheval-strata-quants.sh`. PatchEval IQ3_S tasks 1-6 (60 min/task, 64k cap) on engine 0.1.55: 3/6, 20.7 t/s decode, the same as 0.1.52 (19.8 t/s). Upstream issue: [Niko1221/Strata#5000](https://github.com/Niko1221/Strata/issues/5000). Log: `benchkit-patcheval-strata-iq3s-noskip-prior15-64k-t3600-first6.log`, results `benchkit-src/BenchKit/results/2026-11-03_06-21-42`.*

*Status 2026-11-06: **TwIL-8B (webAI, Granite 4.2 dense 8.8B reasoning model) runs on stock llama.cpp, no patches.** The canonical clone was updated b11011 -> **b12169** (old binaries in `llama.cpp-bin-backup-b11011`; the Unsloth engine for Qwen3.8 is untouched, since our Q2_0 kernel PR ggml-org#26348 is still open). Quant: `mradermacher/TwIL-8B-i1-GGUF` **i1-Q4_K_M** (balanced variant, 5.35 GB). Launcher `llama-serve-twil8b.sh`: all layers on the GPU, **KV q4_0 at 40k** (q8_0 fits only 24k; KV type does not change speed). Speed at the 35 W GPU cap: TG ~30 t/s on an empty context, 19 at 16k, 15 at 24k; real answers 26-27 t/s. Math and code smoke tests correct. Rows: [llama-speed-table.md](llama-speed-table.md) "TwIL-8B". Next step (optional): PatchEval or the agent eval on it.*

*Status 2026-11-07 (overnight, agent suite 24 runs each): **Strata updated 0.2.10 -> 0.2.11 (engine 0.1.57); no speed change on this card** (same-quant decode matches October). On 0.2.11, all with `STRATA_ROUTE_TAIL_SKIP=0 STRATA_ROUTE_PRIOR=1.5`: **GSQ IQ3_XXS 24/24, 1.2 h, 28.9 t/s (daily pick stays)**; Unsloth **v3.1 UD-IQ3_XXS** 24/24, 1.3 h, 24.6 t/s (84 GB, ties but slower; its 28.8 GB engram shard is a reflink of our GSQ shard 2); GSQ IQ3_S 24/24, 1.3 h, 23.3 t/s. **TwIL-8B: 5/8** (seed 1; fails t6-t8 at 25-48 min each; `--no-reasoning-preserve` is faster, same score) - not an agent model for us. Deleted to free disk: old Unsloth UD-IQ4_XS and Ornith-1.5. Report: [reports/2026-11-02_PatchEval_Report_local-vs-hosted.md](../reports/2026-11-02_PatchEval_Report_local-vs-hosted.md) (new top section). Next (optional): PatchEval UD-IQ3_XXS vs GSQ IQ3_XXS to test Unsloth's accuracy claim (~9 h each).*

*Status 2026-11-07 (afternoon): Unsloth v3.1 **UD-IQ4_XS** (94 GB, Strata name `ud-iq4_xs-v31`) downloaded for a later PatchEval run (shard 4 reflinked from UD-IQ3_XXS). Plan and commands: [handover-unsloth-v31-patcheval.md](handover-unsloth-v31-patcheval.md); arms `ud31iq3xxs` / `ud31iq4xs` added to `patcheval-strata-quants.sh`.*

*Status 2026-11-08: **PatchEval on Unsloth Dynamic v3.1 UD-IQ4_XS: 12/20** (Strata 0.2.11, DFlash2, 15 t/s, 9.0 h; 7 timeouts). That's below GSQ IQ3_XXS / IQ3_S (15/20 re-graded) and the old UD-IQ4_XS (14/20), so Unsloth's accuracy claim does not hold here. Slow decode puts 13 of 20 tasks at the 30-min limit. **Daily pick stays GSQ IQ3_XXS.** The v3.1 UD-IQ3_XXS PatchEval was not run (stopped at task 1 on request). VRAM peaked at 7.78 of 8.19 GB, so Strata's fit margin may be too conservative (see [llama-speed-table.md](llama-speed-table.md)). Report: [reports/2026-11-02_PatchEval_Report_local-vs-hosted.md](../reports/2026-11-02_PatchEval_Report_local-vs-hosted.md); charts: [reports/patcheval-charts.html](../reports/patcheval-charts.html).*

*Status 2026-11-08 (later): **GitHub repo [SvenMeyer/local-llm-bench](https://github.com/SvenMeyer/local-llm-bench)** (private until reviewed) holds the shareable part of this folder in a structured layout (docs/, scripts/, reports/, patches/, data/). This folder stays the working area; after new results run `./export-to-repo.sh`, then commit in `~/Downloads/local-llm-bench`. Charts recolored: Unsloth quants in Unsloth's logo green (#14b789), GSQ blue.*

*Status 2026-11-09: **Routing A/B on one engine** (Strata 0.2.11 / 0.1.57, GSQ IQ3_S, DFlash2, GPU unlock on, PatchEval tasks 1-6, 50 min/task, 64k cap): `STRATA_ROUTE_PRIOR` **0: 4/6, 18.7 t/s; 0.5: 4/6, 19.7 t/s; 1.5: 6/6, 19.3 t/s**. No quality cost from 1.5 on these tasks (the +2 is within noise: both extra passes were decided near the time limit). Expert-cache hit rate 21.5% / 32.6% / 53.2%, but with DFlash2 decode barely moves (MTP on 0.1.55 was 16.3 vs 24.2). Keep 1.5. GPU unlock: no Strata speed change (warm prefill 450 vs 446 t/s). VRAM: 114 MiB free at peak (used+free = 7,892 MiB, so the Nov 8 "400 MB spare" was wrong). Memory check (`strata-mem-check.sh`): `--kv k8v4` and `--set kv-resident=20480` add 44-103 expert slots, short-prompt decode +1-4% (noise level), lowest free VRAM -46..-66 MiB: not adopted. Qwen keeps polishing 7-30 min after its own tests pass (DeepSeek stops in 1-2 min): `patcheval-after-fix.py`, table `patcheval-after-fix-20261109.tsv`. Logs: `patcheval-strata-prior-ab-20261109-0153.{txt,vram}`, results `benchkit-src/BenchKit/results/2026-11-09_{05-50-23,10-01-36,14-28-23}`. Next (optional): replay the fix at the first green test run through the hidden grader, to see whether the polishing helps.*

*Status 2026-11-09 (evening): **Replay test** (`patcheval-replay.py`, BenchKit's own grader, all 18 A/B tasks, every replay reproduced the original patch and grade): the version at the agent's **first green test run** already passed in 12 of the 14 final passes. In the other 2 (both prior 1.5) the deciding source edit came 0.2-2 min after that run, from a quick check against the issue's own example. The long polishing tail never changed a result, yet it takes 12.5 of 38.4 min per task and 29% of output tokens. **Prompt cache misses** are pi compacting the conversation at our 64k limit (~2 min per compaction, 1-2 per long task); next GPU test: `--context 128k`. Next prompt test: a Qwen system-prompt variant ("verify against the issue's example, then stop"). Table: `patcheval-replay-20261109.tsv`. Community post draft: `reports/2026-11-09_strata-8gb-post-draft.md` (not posted).*

*Status 2026-11-09 (night): **Context check** (`strata-ctx-check.sh`): 64k / 96k / 128k cost nothing up to 88K-token prompts (decode 26-30 t/s, prefill 460-600 t/s, low point ~110 MiB free). Above 64k, Strata keeps 20,480 KV positions on the card instead of 32,768 and fits 481-510 experts. Not yet tested in a full PatchEval run. Repo [SvenMeyer/local-llm-bench](https://github.com/SvenMeyer/local-llm-bench) is **public** (gitleaks + pattern scan clean; session summaries and post drafts are no longer exported). Posted the A/B and 8 GB numbers as a comment on [Niko1221/Strata#5000](https://github.com/Niko1221/Strata/issues/5000#issuecomment-6733974221).*

*Status 2026-11-23: **Strata 0.2.20 / engine 0.1.66 installed; it ties 0.2.11 on IQ3_S** (28.5 vs 29.1 t/s unthrottled). The main speed loss is a **firmware-level brake on this XPS 15 9530**: when board sensor SEN6 reaches its 65 C hot limit, all cores drop to 400 MHz and the GPU link to PCIe Gen 1 until SEN6 is back at 61 C, costing up to half of generation time. BIOS 1.34.0 did not change it. Evidence: [2026-11-23-xps15-sen6-throttle-evidence.md](2026-11-23-xps15-sen6-throttle-evidence.md). Research prompt: [2026-11-23-xps15-sen6-research-prompt.md](2026-11-23-xps15-sen6-research-prompt.md).*

*Status 2026-11-24 (**v1.0.0**): **XPS 15 9530 400 MHz brake root-caused and mitigated safely on clean boot.** ACPI `SSDT4`, live MSRs, and `turbostat` proved `SEN6` is Dell's `"Charger Temperature Sensor(QE10)"` (VRM `SEN9` is healthy at 67–75 C) and the brake is a hidden PL1 power limit (not `BD PROCHOT`). Clean-boot verification (kernel `6.18.63-3-MANJARO`, `EC reg 0x32 = 0`) uncovered Dell's 2-step legacy EC fallback (`12 W` → `9.3 W / 400 MHz + PCIe Gen 1`) triggered at `SKIN >= 59.05 C` + `SEN6 >= 62–65 C` (releasing at `SEN6 = 61.05 C`). **Best safe clean-boot preset (`sen6-test-gpu-cpu-cap.sh` defaults):** `GPU <= 1200 MHz`, `VRAM <= 5501 MHz`, `CPU PL1 = 24 W` (`48.4 W` total, −29% heat) → **`20.35 t/s` steady (`+26.7%` over `16.06 t/s` stock), `0` full EC brakes, `0 s` PCIe Gen 1**, with stock EC hardware protection untouched and zero persistent `/etc` changes. Full HTML write-up: [docs/xps15-9530-sen6-investigation.html](docs/xps15-9530-sen6-investigation.html); pickup handover (incl. future active-cooling & Windows-style `DPST(1)` options): [2026-11-24_handover_neon.md](2026-11-24_handover_neon.md).*

*Status 2026-11-24 (night): **Evaluated `Inkling-2-Mini` on Strata `0.2.21` (`strata-inkling 0.1.67`) — staying with `Qwen3.8-Flash-Next`.** `UD-Q4_K_M` (`15.47 GiB`, `--draft off`) ran slower (`21.43 t/s` R1, `14.81 t/s` braked) and hit the EC brake. Native `SQ-10.strata` (`9.75 GiB`, `32k`, DSpark `78 MiB` auto-enabled, `1,215` GPU experts) jumped to `30.62 t/s` unbraked (`35.0 t/s` code peak), still hit the XPS 15 EC brake under stock power (`33.9%` at `<=500 MHz`, `20.75 t/s` R2–R4), and held a flat **`21.74 t/s` steady (`0 s` PCIe Gen 1, `SEN6` max `62.05 C`)** across 6 rounds under the `48.4 W` safe preset (`sen6-test-gpu-cpu-cap.sh`). Because `+6.8%` sustained speed over `Qwen3.8-Flash-Next IQ3_S` (`20.35 t/s`, `64k`) does not outweigh Qwen's much stronger quality and context, **daily pick remains `Qwen3.8-Flash-Next`**. Final report: [2026-11-24_benchmark_inkling2_mini_strata_0221.md](2026-11-24_benchmark_inkling2_mini_strata_0221.md).*

*Status 2026-12-05: **Qwen4-35B-A3B (Unsloth UD-Q4_K_XL) on Strata PR #7790 is the new best local setup.** Built the unmerged PR (`strata-src/`, geometry `q4_35b`), packed the GGUF, and tuned on the 8 GB card (`--vram-reserve-mib 160 --pool-affinity p-cores --pool-workers 5`, learned 40x256 expert profile, MTP window 2, 64k int8 KV): agent suite 8/8 in 8.5 min (llama.cpp `b12966-mix` 21.4 min), 3-prompt trace 47.9 t/s (llama.cpp 15.6, Qwen3.8 IQ3_S 24.1), **PatchEval 17/20 in 4 h 41 m** (ties hosted DeepSeek V4.1 Flash; Qwen3.8 15/20 in ~9 h). PatchEval now runs on rootless **podman** (Docker was removed 2026-11-11; local BenchKit patch `BENCHKIT_DOCKER=podman` + `BENCHKIT_UPSTREAM_HOST=169.254.1.2`). Report: [2026-12-05_benchmark_qwen4-35b-a3b.md](2026-12-05_benchmark_qwen4-35b-a3b.md). **Update:** Strata 0.2.26 ships Qwen4 officially (`strata-q4-lite` 0.1.74); same speed as the PR build in an A/B (55.2 vs 56.7 t/s), so we now run the official engine: `./qwen4-35b-strata-official-serve.sh` (stop with `... stop`). Next: PatchEval on the official engine on a fresh boot - see [2026-12-05_handover_qwen4-official-patcheval.md](2026-12-05_handover_qwen4-official-patcheval.md).*

*Status 2026-12-05 (evening): **Looped Qwen4-35B-A3B: no gain on this box.** The tweet's adapter (Jason Titus, `alesha-v3`) does not load on Strata (missing `core_steps.0.mixer.delta_kappa`). Strata's own loop file (`Qwen4-35B-A3B-Loop.safetensors`, 147 MB) runs: 2 passes = 40 t/s vs 66 stock; reasoning probe 10/10 and agent suite 8/8 for both, 10-19% fewer tokens but longer wall time. Stock stays. Report: [2026-12-05_looped-qwen4-first-look.md](2026-12-05_looped-qwen4-first-look.md).*

*Status 2026-12-05 (late): **Next session: model-pick day (10-11 h).** Qwen4 official-engine PatchEval (20 tasks), Inkling-2-Mini's first quality runs (agent suite, probe, PatchEval tasks 1-6), and a Qwen4 thinking-level sweep (off / low / high) on tasks 1-6. Plan and commands: [2026-12-06_handover_model-pick-day.md](2026-12-06_handover_model-pick-day.md).*
# xps15-9530-inference

*Status 2026-12-07: **Model-pick day done.** PatchEval (20 tasks): **Claude Opus 5.5 through Claude Code 18/20** (43 min agent time; new `BENCHKIT_AGENT=claude` harness with a host auth proxy), **Qwen4-35B-A3B local 17/20 at both high (4.7 h) and xhigh (~8 h)**, hosted Qwen4-35B (full weights, Vercel free tier, xhigh) also **17/20** for $1.32, so the UD-Q4_K_XL quant costs no score. With 60 min per task, Qwen4 xhigh reaches **19/20** (two of its three timeouts pass; the third is the disputed `pygments-2816`). Thinking level on tasks 1-6: off 3/6, low 5/6 (62 min), high 4/6 (74 min), xhigh 5/6 (159 min). **Inkling-2-Mini SQ-10 is out** (agent suite 7/8, but PatchEval tasks 1-6 only 1/6). **Daily pick: Qwen4-35B-A3B on Strata at high.** BenchKit's sandbox pi is now **1.8.0** (was 0.84.2). Report: [2026-12-06_benchmark_model-pick-day.md](2026-12-06_benchmark_model-pick-day.md); pages: [reports/model-comparison.html](../reports/model-comparison.html), [reports/2026-11-02_PatchEval_Report_local-vs-hosted.md](../reports/2026-11-02_PatchEval_Report_local-vs-hosted.md). Next (optional): Qwen4 low on all 20 tasks; new models via the "How to pick this up" section of the report.*

*Status 2026-12-07 (afternoon): **MedGemma-2 26B-A4B on llama.cpp b13029 ~33 t/s** (gemma4 MoE, -ncmoe 24 + base Gemma-4 MTP drafter; no Strata support). New: per-model profiles + ./serve.sh + ./studio-sync.py (same config standalone and in Unsloth Studio). How to start every model: [MODELS-HOW-TO-START.md](MODELS-HOW-TO-START.md); report: [2026-12-07_benchmark_medgemma2-26b-a4b.md](2026-12-07_benchmark_medgemma2-26b-a4b.md).*

*Status 2026-12-07 (evening): Unsloth Studio runs MedGemma-2 with the profile settings; empty follow-up replies traced to `<eos>` as first token (fix `--logit-bias 1-10`, now in the profile); Studio's model folder is `~/.cache/lm-studio/models/hub`. **Next:** apply the new Extra Arguments in Studio, then a cool-box drafter A/B at temp 1.0. Handover: [2026-12-07_handover_medgemma2-profiles.md](2026-12-07_handover_medgemma2-profiles.md).*

*Status 2026-12-08: MedGemma-2 26B-A4B drafter tuned for Studio sampling (thinking on, temp 1.0): **MTP n-max 2 = 31 t/s vs 27 without drafter; n-max 4 only ties** (acceptance drops fast per draft position at temp 1). Profile and Studio switched to n-max 2; Studio confirmed **33.4 t/s** (was 27.4) on a cold laptop. The XPS GPU brake (210 MHz) starts within ~5 min of load even from cool, so compare unbraked runs only. Downloaded **MedGemma-2 E4B UD-Q6_K_XL + mmproj-F16** into Studio's hub (~5.1 GB of the 7.4 GB file sits on the GPU; per-layer embeddings stay in RAM). Report: [2026-12-07_benchmark_medgemma2-26b-a4b.md](2026-12-07_benchmark_medgemma2-26b-a4b.md).*

*Status 2026-12-08 (later): **MedGemma-2 E4B Q6_K_XL fully on the GPU**: text 65-74 t/s with its own MTP drafter (n-max 4), PDF page -> Markdown via vision in **5-8 s per page** (110-126 t/s, 1120 image tokens; the default 280 misreads small text). Profile `medgemma2-e4b`; `serve.sh` now passes `--mmproj`, studio-sync pins all layers on the GPU. Unsloth v0.1.930-beta released (MoE hot-expert caching, Q8_0-KV decode speedups); waiting for the AUR package, then a before/after rerun. `pdf2md-vision.sh` (E4B vision, page by page, number check vs text layer) built; Studio runs E4B at 113 t/s on a real PDF once its stored settings load (eject, reselect, load). Engine now b13042-mix (AUR v0.1.929), no speed change. **Next:** Unsloth v0.1.930 from AUR -> before/after rerun (handover "Open / next"). Report: [2026-12-08_benchmark_medgemma2-e4b.md](2026-12-08_benchmark_medgemma2-e4b.md).*

*Status 2026-12-08 (afternoon): **Qwen4-35B-A3B official MTP update installed** (Qwen e45bb95 via Unsloth's `graft_mtp.py`, sha256-verified; old shard kept as a reflink copy). Strata needs its own drafter folder: packed with native Q5_K experts (`qwen4_mtp_rt.py --experts native`) the new MTP gives **+12% decode (62.1 vs 55.4 t/s at the steady 35 W GPU state) with `--spec 4 --spec-min-p 0.5`**; re-quantized to Q2_0 like our old pack it gives nothing (+1%). Agent suite 8/8. Now the default in `qwen4-35b-strata-official-serve.sh`. Watch-outs: Dynamic Boost (44 W for the first ~4.5 min) and the SEN6 brake skew A/Bs; the script handles both. Report: [2026-12-08_benchmark_qwen4-mtp-dec7.md](2026-12-08_benchmark_qwen4-mtp-dec7.md). **Next (optional):** PatchEval at high with the new drafter (17/20 with the old one).*

*Status 2026-12-08 (evening): **Strata upgraded**: Terminal/Control 0.1.76 (`strata` = 0.2.28) and the Qwen4 engine **0.1.76** (both were added silently to the v0.2.28 release assets on Dec 7; the notes still say 0.1.74 for Linux). On this card 0.1.76 ties 0.1.74 (61.1 vs 60.7 t/s); a review of Strata's own tuner options (pool workers, VRAM reserve, PCIe share, adapt decay, host core, spec window/min-p, NV8211) found our Dec-5 settings still best, and `--kv-grow` (+4% on short prompts) is **rejected**: past ~32k tokens it refuses requests ("K/V cannot grow: no VRAM is left"). Agent suite 8/8. Default now: engine 0.1.76 + new drafter + `--spec 4 --spec-min-p 0.5` (stress-tested to 63k tokens). Strata's managed route (and Unsloth Studio's) refuses our local files and needs its own 40.8 GB copy - postponed (download only after 01:30, max 40 Mbit/s). Report: [2026-12-08_benchmark_strata-0176-upgrade.md](2026-12-08_benchmark_strata-0176-upgrade.md). PatchEval tasks 1-6 at high with `--kv-grow`: 3/6 in 42 min (54 tok/s; Dec 7 4/6 in 93 min), but json-repair-207 failed on a kv-grow refusal, so it is not a clean score. **Next:** all 20 PatchEval tasks at high on the new default (17/20 before; ~2.5-3 h now).*

*Status 2026-12-08 (night prep): `--kv-grow` is out of the default (refuses requests past ~32k tokens; it also caused one of today's PatchEval fails). Strata's own UD-Q4_K_XL set is byte-identical to our original Unsloth shards, so hard links in `~/.cache/lm-studio/models/qwen4-35b-a3b/` replace its 40 GB download; engine 0.1.76 installed into Strata offline; only its 1 GB draft layer (pre-update MTP from Qwen's pinned revision) is still missing. **Next (after 01:30):** [2026-12-09_handover_overnight-patcheval.md](2026-12-09_handover_overnight-patcheval.md) - `./overnight-20261209.sh`: PatchEval 20 at high on our default, then on Strata's own setup. Issue drafts for Strata (not posted): `strata-issue-drafts-20261208.md`.*

*Status 2026-12-08 (20:35): **Strata 0.2.29 installed (engine 0.1.77) and DFlash2 is the new Qwen4 default: 69.4 t/s** vs 62.3 with our MTP drafter and 47.1 without a drafter (= Strata's stock setup on this card, which turns MTP off); 63k stress + agent suite 8/8. Strata issues filed: #8748, #8749, #8750 (+ comment with the kv-grow root cause and the `--prefill 4096` workaround). **Next:** `./overnight-20261209.sh` (PatchEval 20 at high on DFlash2, then on Strata's stock setup), see [2026-12-09_handover_overnight-patcheval.md](2026-12-09_handover_overnight-patcheval.md).*

*Status 2026-12-09 (07:02): **PatchEval overnight done.** Our default (engine 0.1.77 + DFlash2) **17/20 at high in 2 h 43 m** (52.6 tok/s) - ties the best local score in 58% of the Dec-5 time (4 h 41 m). Strata's own stock setup on the same engine and files: 16/20 in 3 h 41 m (40.5 tok/s; no drafter, `--kv-resident 4096` KV streaming, 1,742 expert slots). No refused requests. Report: [2026-12-09_benchmark_qwen4-patcheval-ours-vs-strata-own.md](2026-12-09_benchmark_qwen4-patcheval-ours-vs-strata-own.md). **Next (tonight):** [2026-12-09_handover_kv-resident-ab-and-8gb-issue.md](2026-12-09_handover_kv-resident-ab-and-8gb-issue.md) - A/B our setup + `--kv-resident 4096/8192` (Strata's working answer to what `--kv-grow` tried) with the 63k stress test, then draft an "8 GB NVIDIA" summary issue for Strata (post only with OK). #5000 stays closed.*

*Status 2026-12-12: **ISTA-DASLab `Qwen4-35B-A3B-GSQ-RCO-IQ3_XXS` (15.5 GB, 3.25 bpw) + native Strata `main` (`sm_89` + AVX-VNNI) + `--kv-resident 16384 --prefill 4096` is the new daily pick — faster (+18% trace, +24% real PatchEval engine decode), equal coding quality (better Python PPL), and 128k `int8` context on 8 GB VRAM.** (1) **`--kv-resident` A/B on Unsloth `UD-Q4_K_XL`**: `4096` + `--prefill 4096` won short prompts (68.6 vs 63.8 med) but overflowed at 63k (39 s spike); **`--kv-resident 8192 --prefill 4096`** had 0 overflows at 63k (+10–11% decode at 42k–63k, 68.4 vs 63.1 med in 3-pass showdown). (2) **All ~565 GB of models & Strata packs migrated cleanly from `~/.cache/lm-studio` into `~/.cache/huggingface/`** (instant on Btrfs, 0 broken symlinks; Strata config, Unsloth Studio `studio.db`, profiles, and 64 scripts updated). (3) **Native `strata-next` build (`origin/main` `7db50583b`, `sm_89` + `-march=native` / AVX-VNNI)**: beats portable `0.1.77` by ~1–2 t/s; tested `STRATA_Q4_ARCH=1` live on `sm_89` (`QFUSE`/`SMALL_UNR=3` regressed ~5%, left off). (4) **`GSQ-RCO IQ3_XXS` results**: fits **3,183–3,348 VRAM expert slots** (vs 1,319 Dec 9; **92.53%** real-world hit rate), **75.3 t/s** mean steady 35 W at **128k `int8` KV** (`--kv-resident 16384`: **70.1 t/s at 63k**, 0 overflows), agent suite **8/8 @ 73.16 t/s in 4m 35s** (vs Dec 9's 50.55 t/s / 8m 40s; thermal brake samples cut **47% → 3.8%**), **PatchEval 16/20 at 69.8 tok/s engine (+24.0% overall, +28.1% at 32–48k) / 58.9 stream tok/s** (vs Unsloth 17/20 @ 56.3 / 52.6; faster on 19/20 tasks), teacher-forced **Python PPL 3.3039 vs Unsloth 3.3998 (-2.82%, 93.7% Top-1, 100% Top-5, KL 0.034)** and Wikitext-2 PPL 4.095 vs 3.825 (KL 0.183). Default in `./serve.sh qwen4-35b-a3b` (`QUANT=ud-q4kxl` selects optimized Unsloth). Report: [2026-12-12_benchmark_qwen4-gsq-iq3xxs-and-kvres-tuning.md](2026-12-12_benchmark_qwen4-gsq-iq3xxs-and-kvres-tuning.md) (HTML: [reports/2026-12-12_qwen4-gsq-iq3xxs-report.html](../reports/2026-12-12_qwen4-gsq-iq3xxs-report.html)); Strata 8 GB issue filed: [Niko1221/Strata#9431](https://github.com/Niko1221/Strata/issues/9431).*


*Status 2026-12-14: **Strata `v0.2.31` check, `chenwainuo/qwen4_fast` A/B on 8 GB, and upgrade of our Strata daily default to `256k` `int8` KV.** (1) **Strata `v0.2.31`**: only a 1-line `engine/CMakeLists.txt` version bump changed under `engine/` since our native `7db50583b` build, so no rebuild needed. Updated [Niko1221/Strata#9431](https://github.com/Niko1221/Strata/issues/9431) title with `[Benchmark]` prefix and replied to `@MarrasFederico` (pinpointing `setup` reporting `0 GB` VRAM in Step 2) and `@Senavi` (sharing our Dec-7 MTP baseline numbers). (2) **`chenwainuo/qwen4_fast` (`qwen4_fast_iq` built natively for `sm_89` + `-march=native`, direct GGUF load of our exact `ISTA-DASLab GSQ-RCO IQ3_XXS` + `IQ4_NL` PLE + 159 MiB `dflash2_q4.q4iq`)**: fits **3,532** GPU expert slots at `64k` `int8` KV and **2,905** at `128k` `int8` KV (no host-RAM KV streaming yet, `#32`); steady 35 W 3-prompt trace (default 10 threads): `code` **63.3**, `prose` **63.7**, `agent` **82.8–85.1 t/s** (`accept=3.31x`, `SamLookup` burst edits shine; mean **69.9 t/s** vs Strata's **75.1 t/s**), prefill **~1,020 t/s** (vs Strata's ~1,400); **8/8** on the tool-calling agent suite (`0` bad calls, `3.95x` avg / `8.00x` max accept), but busy-spin CPU doorbell threads + laptop thermals triggered Dell's 19 W GPU / 400 MHz CPU brake on sustained multi-turn runs (and `taskset` pinning 6 threads starved the CUDA host thread). Keeping Strata as daily driver (filed [chenwainuo/qwen4_fast#39](https://github.com/chenwainuo/qwen4_fast/issues/39) with the 8 GB laptop measurements and active-session KV streaming + P-core asks). (3) **Strata `256k` (`262,144`) `int8` KV (`--kv-resident 16384 --prefill 4096`)**: fits **3,002 GPU expert slots** (`2.58 GiB` pinned RAM, 422 MiB VRAM free; `--kv-resident 24576` fits 2,926 slots), runs **74.4 med / 74.9 mean t/s** at steady 35 W (`0/71` brake samples, `SEN6` max 61 °C — virtually zero speed loss vs 128k's 74.2 / 75.3), and passed a **30k → 179k multi-turn stress test with 0 KV overflows** (92.5–93.1% KV VRAM hit rate, accurate recall at every step: **69.3 / 69.3 / 77.5 / 63.5 / 29.3 [braked] / 73.2 t/s** decode at 30.6k / 62.3k / 91.9k / 121.0k / 149.6k / 178.5k tokens). Promoted **`CTX=262144` (256k)** to the default in [`launchers/qwen4-35b-strata-official-serve.sh`](../launchers/qwen4-35b-strata-official-serve.sh), [`profiles/qwen4-35b-a3b.json`](../profiles/qwen4-35b-a3b.json), and [`MODELS-HOW-TO-START.md`](../MODELS-HOW-TO-START.md) so `pi` avoids ~100k auto-compaction.*

*Status 2026-12-16: **Promoted Strata `v0.2.32` (`5b5df5c20`, engine `0.1.81`) + 5 winning 0-ULP env flags to daily default (+530 GPU expert slots, +6.3% decode, +10.9% on 5.3k coding agent).** Benchmarked `v0.2.32` natively (`sm_89` + `-march=native`) against `0.1.78` (`7db50583b`) at steady 34.4 W with 256k `int8` KV (`--kv-resident 16384 --prefill 4096`): enabling `STRATA_NATIVE_DENSE_ARENA=1 STRATA_CUDA_STACK_BYTES=256 STRATA_HC_SOA128=1 STRATA_GDN_PIPE_T8=1 STRATA_KV_STREAM_FAST=1` lifted GPU expert slots **3,002 → 3,532 (+17.7%)**, pooled 4-pass decode **74.7 → 79.4 t/s mean** (**74.3 → 77.1 med**; 5.3k `agent` **76.2 → 84.5 t/s**), 63k stress prefill **+2.3%** (`1,388.9 vs 1,357.5 t/s`) and 63k decode **69.8 vs 67.0 t/s** (0 KV overflows, 91.8% expert hit rate), and passed the 8-task tool-calling agent suite **8/8** (0 bad calls, peaking at 88.21 t/s). Rejected regressive/no-op flags (`DF2_KV_FUSE`, `DF2_ATTN_SPLIT`, `IQ3_SH9`, `HC_Q8_Q4`, `PCIE_FAST_LINK`) and K-quants in [`evaluated-alternatives.md`](evaluated-alternatives.md). Promoted `v0.2.32` into `~/DEV/AI/engines/Strata`, wired the 5 flags into [`launchers/qwen4-35b-strata-official-serve.sh`](../launchers/qwen4-35b-strata-official-serve.sh) and [`profiles/qwen4-35b-a3b.json`](../profiles/qwen4-35b-a3b.json) (plus fixed `serve.sh` env quoting), and removed the temporary `Strata-v0232` worktree. Report: [2026-12-16_benchmark_strata-v0232.md](2026-12-16_benchmark_strata-v0232.md). Also compiled native `flash_next` (`build-fn-native/strata`) and benchmarked `Qwen3.8-Flash-Next GSQ-RCO-IQ3_XXS`: 4 of the 5 0-ULP flags apply (`NATIVE_DENSE_ARENA` + `CUDA_STACK_BYTES` + `GDN_PIPE_T8` + `KV_STREAM_FAST`, `HC_SOA128` is `q4_lite`-only), and adding our 8 GB recipe (`--kv-resident 16384 --vram-reserve-mib 160 --pool-affinity p-cores --pool-workers 5`) expanded GPU expert slots **781 → 1,222 (+56.5%)**, raised hit rate **77.2% → 82.0%**, lifted 5.3k `agent` decode **34.59 → 38.45 t/s (+11.2%)** & prefill **520.6 → 602.8 t/s (+15.8%)**, and cut Dell 400 MHz brake samples **18% → 1.8%** (`10/56 → 1/55`); promoted to [`launchers/qwen38-flash-next-strata-serve.sh`](../launchers/qwen38-flash-next-strata-serve.sh) and [`profiles/qwen38-flash-next.json`](../profiles/qwen38-flash-next.json).*
