# Local vs hosted models: PatchEval and agent suite

*PatchEval 2026-12-06 · BenchKit PatchEval (20 real Python bug fixes) through the pi, mcode and Claude Code agents; agent-suite update below*

## PatchEval overview

- **Claude Opus 5.5 through Claude Code (effort high) leads: 18/20**, 43 min of agent time for all 20 tasks (1.2 h wall with image builds), on the Claude subscription (no window freeze). Misses: `pygments-2816` (disputed, every run fails it) and `narwhals-3864`, where it fixed `maybe_set_index` (the issue's question 3) instead of `nw.concat` itself (see *Why some tasks fail*). It runs a different agent (Claude Code, not pi), so this ranks model + harness together.
- **Best local: Qwen4-35B-A3B UD-Q4_K_XL on Strata, 17/20** at both **high** (2026-12-05, PR #7790 build, pi 0.84.2, 4.7 h) and **xhigh** (2026-12-06, official engine 0.1.74, pi 1.8.0, ~8 h): the same score as hosted DeepSeek V4.1 Flash. xhigh nearly doubles the agent time (439 vs 243 min); 4 of its 17 passes were fixes already in place at the 30-min deadline, and all 3 misses were timeouts (`city2graph-121`, `pypdf-3982`, `pygments-2816`).
- **Thinking level on tasks 1-6 (Qwen4, pi 1.8.0): xhigh 5/6 in 159 min, high 4/6 in 74 min, low 5/6 in 62 min, off 3/6 in 102 min.** Off is clearly worse and not even faster (many tiny tool rounds, 0 reasoning tokens). xhigh costs about 2x the time for no visible gain. Low vs high is within noise (high scored 5/6 on 2026-12-05).
- **Inkling-2-Mini SQ-10 (effort max, 64k ctx): 1/6 on tasks 1-6**, although it passed the quick gates (agent suite 7/8, reasoning probe 9/10): two loop kills and three timeouts at ~10-11 tok/s. The 2026-11-24 drop now has numbers.
- **DeepSeek V4.1 Flash through pi: 17/20 in 1.5 h for about $1** (2026-11-01, pi 0.84.2): still the fastest and cheapest per pass. The OpenRouter key on this box has since expired, so it was not re-run on pi 1.8.0.
- **Hosted Qwen4-35B-A3B (full weights on Alibaba via Vercel, xhigh, pi 1.8.0): 17/20 for $1.32**, the same score as the local UD-Q4_K_XL quant: the quant costs no score here. The two differ on four tasks in both directions (hosted lost `sqlit-260` and `narwhals-3864`, won `city2graph-121` and `pypdf-3982`). Its 11.5 h wall time is 61% waiting on the free tier's 5 requests/min limit (1,732 calls at ~350 tok/s; 5400 s per task).
- **Qwen3.8-Flash-Next** (GSQ IQ3_XXS / IQ3_S 15/20 in ~9 h) is dominated by Qwen4. Unsloth Dynamic v3.1 UD-IQ4_XS: 12/20. Ornith-1.5 122B and Bonsai 2 27B: 10/20. MiniMax M3.1 Flash was dropped after 6 tasks (3/6, $5 Vercel credit).
- **Scores include one re-graded task**: `pygments-2828`'s hidden test was flawed (BenchKit issue #89); every saved patch passes the fixed test, so each earlier full run gains one pass (original scores shown as "orig."; re-graded cells marked *). Runs from 2026-11-08 on use the fixed dataset, so their pass is live.

| # | Harness | Model | Think level | Output cap | Runs on | Score | Total wall | Median task | Avg stream tok/s | Cost |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | claude-code 2.1.337 | Claude Opus 5.5 (Anthropic) | high (Claude Code --effort high) | CLI default | hosted: Anthropic via Claude Code CLI in the podman sandbox (subscription login through claude-auth-proxy.py), no web tools | 18/20 (90%) | 1.2 h | 1.7 min | 7 | Claude Pro subscription, no per-token bill (5 h window 36% -> ~50%, no freeze) |
| 2 | pi 0.84.2 | DeepSeek V4.1 Flash (1017) | max (OpenRouter reasoning.effort=max) | 64k | hosted: OpenRouter | 17/20 (85%, orig. 16) | 1.5 h | 2.5 min | 264 | $0.97 measured, OpenRouter (≈ $0.05/task) |
| 3 | pi 0.84.2 | Qwen4-35B-A3B UD-Q4_K_XL (Unsloth) | server default: Strata (Qwen4 template high) | 16k | local: Strata PR #7790 build (engine 0.1.73, q4_35b), 64k ctx, podman sandbox | 17/20 (85%) | 4.7 h | 10.2 min | 41 | no API cost; ~9-10 h of the laptop at full load |
| 4 | pi 1.8.0 | Qwen4-35B-A3B UD-Q4_K_XL (Unsloth) | xhigh (per request via pi --thinking xhigh) | 32k | local: official Strata strata-q4-lite 0.1.74, 64k ctx, podman sandbox (agent tools pinned to E-cores 00:28-16:12) | 17/20 (85%) | 8.0 h | 25.5 min | 41 | no API cost; ~9-10 h of the laptop at full load |
| 5 | pi 1.8.0 | Qwen4-35B-A3B (full weights, Alibaba) | xhigh (per request via pi --thinking xhigh) | 32k | hosted: Vercel AI Gateway free tier (alibaba), 5 requests/min, proxy waits on 429; 5400 s per task, 64k context window in pi | 17/20 (85%) | 11.5 h | 29.4 min | 331 | $1.32 measured, Vercel AI Gateway (≈ $0.07/task) |
| 6 | pi 0.84.2 | Qwen3.8-Flash-Next GSQ-RCO IQ3_XXS | server default: Strata high (template xhigh) | 16k | local: Strata 0.2.7, 64k ctx | 15/20 (75%, orig. 14) | 9.1 h | 30.0 min | 24 | no API cost; ~9-10 h of the laptop at full load |
| 7 | pi 0.84.2 | Qwen3.8-Flash-Next GSQ-RCO IQ3_S | server default: Strata high (template xhigh) | 16k | local: Strata 0.2.7, 64k ctx | 15/20 (75%, orig. 14) | 8.8 h | 30.0 min | 18 | no API cost; ~9-10 h of the laptop at full load |
| 8 | pi 0.84.2 | Qwen3.8-Flash-Next Unsloth UD-IQ4_XS | server default: Strata high (template xhigh) | 16k | local: Strata 0.2.7 (unsloth family), 64k ctx | 14/20 (70%, orig. 13) | 9.5 h | 30.0 min | 17 | no API cost; ~9-10 h of the laptop at full load |
| 9 | pi 0.84.2 | Qwen3.8-Flash-Next Unsloth Dynamic v3.1 UD-IQ4_XS | server default: Strata high (template xhigh) | 16k | local: Strata 0.2.11 (engine 0.1.57, DFlash2), 64k ctx | 12/20 (60%) | 9.0 h | 30.0 min | 15 | no API cost; ~9-10 h of the laptop at full load |
| 10 | pi 0.84.2 | Ornith-1.5-122B UD-Q4_K_XL | server default: thinking on (chat template) | 16k | local: llama.cpp b11170 (Unsloth), 32k ctx | 10/20 (50%, orig. 9) | 8.9 h | 30.0 min | 7 | no API cost; ~9-10 h of the laptop at full load |
| 11 | pi 0.84.2 | Bonsai 2 27B (Ada runtime) | medium, 20k thinking budget (runtime default) | 16k | local: Prism llama.cpp Ada build, 262k ctx | 10/20 (50%, orig. 9) | 9.7 h | 30.0 min | 25 | no API cost; ~9-10 h of the laptop at full load |
| – | pi 1.8.0 | Qwen4-35B-A3B UD-Q4_K_XL (Unsloth) | high (per request) | 32k | local: official Strata strata-q4-lite 0.1.74, 64k ctx, podman sandbox | 4/6 (67%) * | 1.6 h (6 tasks) | 10.8 min | 46 | no API cost; ~9-10 h of the laptop at full load |
| – | pi 1.8.0 | Qwen4-35B-A3B UD-Q4_K_XL (Unsloth) | low (per request) | 32k | local: official Strata strata-q4-lite 0.1.74, 64k ctx, podman sandbox | 5/6 (83%) * | 1.4 h (6 tasks) | 7.9 min | 45 | no API cost; ~9-10 h of the laptop at full load |
| – | pi 1.8.0 | Qwen4-35B-A3B UD-Q4_K_XL (Unsloth) | off (per request; 0 reasoning tokens) | 32k | local: official Strata strata-q4-lite 0.1.74, 64k ctx, podman sandbox (no E-core pinning) | 3/6 (50%) * | 2.0 h (6 tasks) | 17.3 min | 49 | no API cost; ~9-10 h of the laptop at full load |
| – | pi 1.8.0 | Inkling-2-Mini SQ-10 (.strata, 9.75 GiB) | max (server STRATA_INKLING_EFFORT=max + per request) | 32k | local: Strata 0.2.21 strata-inkling 0.1.73, 64k ctx, KV int8 | 1/6 (17%) * | 2.8 h (6 tasks) | 30.4 min | 11 | no API cost; ~9-10 h of the laptop at full load |
| – | pi 0.84.2 | MiniMax M3.1 Flash | max (thinkingLevelMap max) | 64k | hosted: Vercel AI Gateway | 3/6 (50%) * | 3.0 h (6 tasks) | 30.0 min | 182 | ≈ $0.33/task (measured $5.00 over ~15 MiniMax task runs) |
| – | mcode 0.7.2 (fork) | MiniMax M3.1 Flash | max (--effort max) | 64k | hosted: Vercel AI Gateway | 3/6 (50%) * | 2.9 h (6 tasks) | 30.0 min | 145 | ≈ $0.33/task (same $5.00 pool) |

\* stopped after 6 of 20 tasks, or run on tasks 1-6 only (thinking sweep, Inkling); not ranked. Cost of local runs: electricity only.

### Same 6 tasks, all arms

| Harness | Model | Think level | Tasks 1-6 |
|---|---|---|---|
| claude-code 2.1.337 | Claude Opus 5.5 (Anthropic) | high (Claude Code --effort high) | 5/6 |
| pi 0.84.2 | DeepSeek V4.1 Flash (1017) | max (OpenRouter reasoning.effort=max) | 5/6 |
| pi 0.84.2 | Qwen4-35B-A3B UD-Q4_K_XL (Unsloth) | server default: Strata (Qwen4 template high) | 5/6 |
| pi 1.8.0 | Qwen4-35B-A3B UD-Q4_K_XL (Unsloth) | xhigh (per request via pi --thinking xhigh) | 5/6 |
| pi 1.8.0 | Qwen4-35B-A3B (full weights, Alibaba) | xhigh (per request via pi --thinking xhigh) | 4/6 |
| pi 0.84.2 | Qwen3.8-Flash-Next GSQ-RCO IQ3_XXS | server default: Strata high (template xhigh) | 3/6 |
| pi 0.84.2 | Qwen3.8-Flash-Next GSQ-RCO IQ3_S | server default: Strata high (template xhigh) | 2/6 |
| pi 0.84.2 | Qwen3.8-Flash-Next Unsloth UD-IQ4_XS | server default: Strata high (template xhigh) | 3/6 |
| pi 0.84.2 | Qwen3.8-Flash-Next Unsloth Dynamic v3.1 UD-IQ4_XS | server default: Strata high (template xhigh) | 3/6 |
| pi 0.84.2 | Ornith-1.5-122B UD-Q4_K_XL | server default: thinking on (chat template) | 2/6 |
| pi 0.84.2 | Bonsai 2 27B (Ada runtime) | medium, 20k thinking budget (runtime default) | 1/6 |
| pi 1.8.0 | Qwen4-35B-A3B UD-Q4_K_XL (Unsloth) | high (per request) | 4/6 |
| pi 1.8.0 | Qwen4-35B-A3B UD-Q4_K_XL (Unsloth) | low (per request) | 5/6 |
| pi 1.8.0 | Qwen4-35B-A3B UD-Q4_K_XL (Unsloth) | off (per request; 0 reasoning tokens) | 3/6 |
| pi 1.8.0 | Inkling-2-Mini SQ-10 (.strata, 9.75 GiB) | max (server STRATA_INKLING_EFFORT=max + per request) | 1/6 |
| pi 0.84.2 | MiniMax M3.1 Flash | max (thinkingLevelMap max) | 3/6 |
| mcode 0.7.2 (fork) | MiniMax M3.1 Flash | max (--effort max) | 3/6 |

### Read this before comparing

- **Two pi versions**: runs up to 2026-12-05 used pi **0.84.2** (BenchKit's pin); the 2026-12-06 runs use pi **1.8.0** (pin raised locally). pi 1.8 sends the thinking level with every request, so the 2026-12-06 local runs set it explicitly (xhigh / high / low / off; Inkling max); older local runs used the server default.
- **Claude Opus 5.5 runs a different agent**: the Claude Code CLI 2.1.337 inside the same podman sandbox with the same grading and limits, web tools disabled, login added by a host proxy (`claude-auth-proxy.py`). Its score is model + harness, not a like-for-like model comparison with the pi runs.
- The **output cap differs**: local runs up to 2026-12-05 used pi's default 16,384 tokens per reply, the 2026-12-06 local runs 32,768 (xhigh thinks longer), hosted pi runs 64k, Claude Code its own default.
- **Passing at the deadline**: PatchEval grades the workspace even when the agent is stopped at 30 min, so many local passes are fixes that were already in place when time ran out (Qwen4 xhigh: 4 of 17).
- **2026-12-06 local runs were not on a fresh boot** (CPU 64-100 C during runs), and from 00:28 to 16:12 the agent sandboxes (tools, test runs, graders) were pinned to the E-cores 12-19. That slowed test-heavy tasks for the xhigh, Inkling, high and low runs (not the off run), and may have cost some of the deadline timeouts.
- **Speed is not hardware-equal**: hosted tok/s depends on the provider the gateway picked; local tok/s is one laptop (RTX 4070 Laptop 8 GB, i7-13700H, 125 GB RAM).
- **6-task subsets are noisy**: one task is 17 points, and the same setting (Qwen4 high) scored 5/6 and 4/6 a day apart. Read the tasks 1-6 table for large gaps (off, Inkling) and for time, not for one-task differences.

## Update 2026-12-06: tool-calling agent suite

*8 small Python coding tasks through 5 OpenAI-style tools (list/read/grep/write/run_tests), graded by the task's own tests; 3 seeds = 24 runs per setup unless noted (Qwen4 and Inkling: seed 1 only). Laptop: RTX 4070 Laptop 8 GB (35 W cap), i7-13700H, 125 GB RAM.*

- **This suite is too easy to rank the strong models**: Qwen4-35B-A3B (8/8) and every Qwen3.8 setup (24/24) pass everything. PatchEval decides between them (Qwen4 17/20 vs Qwen3.8 15/20).
- **Inkling-2-Mini SQ-10 at effort max passed 7/8** (t7-calc timed out after 47 min with 37.6k tokens) and 9/10 on the reasoning probe, so it passed the gate to PatchEval, where it then solved only 1 of the 6 hard tasks (two loop kills, three timeouts at ~10-11 tok/s).
- **Unsloth's v3.1 UD-IQ3_XXS ties but does not win.** 24/24 in 1.3 h; decode 24.6 t/s against 28.9 for GSQ IQ3_XXS on the same engine, with an 84 GB file against 76 GB. It wrote 5% fewer tokens per run (4,298 vs 4,526), far from the claimed 30%. This suite is too easy to show a quality difference (every Qwen3.8 setup scores 24/24); only a PatchEval run could test the accuracy claim.
- **TwIL-8B is fast on short work but not good enough for agent tasks.** It passed 5 of 8 (seed 1) where every Qwen3.8 setup passed 8 of 8, failing the LRU cache, calculator and scheduler tasks after 25-48 min each (Qwen3.8: 3-8 min). It fits fully in 7.1 GB of VRAM and needs no RAM, which is its one real advantage.
- **TwIL keeps its old reasoning in the prompt by default** (its chat template preserves reasoning traces), so agent contexts reach 30k+ tokens and decode drops to 9-13 t/s. `--no-reasoning-preserve` cut the 8-task time from 2.3 h to 1.7 h (13.5 -> 19.8 t/s) but passed the same 5 tasks.
- **Strata 0.2.11 is neither faster nor slower here.** Same-quant speeds match the October 0.1.52 runs (IQ3_XXS 28.9 vs 28.0 t/s, IQ3_S 23.3 vs 24.2). Its new default drafter (DFlash2) accepts 84-85% of guesses against MTP's 69-71%, but the net decode speed is the same. The prompt-speed changes in the release target larger cards.

| Model | Engine / setup | Memory | Pass (all runs) | Seed 1 | Avg tokens/run | Avg min/run | Total h | Decode t/s (agent) |
|---|---|---|---|---|---|---|---|---|
| Qwen4-35B-A3B UD-Q4_K_XL | Strata PR #7790 build (q4_35b), effort high, seed 1 only, 2026-12-05 | 36 GB GGUF, RAM + 8 GB GPU | 8/8 | 8/8 | 2,013 | 1.0 | 0.1 | 35.6 |
| Inkling-2-Mini SQ-10 | Strata 0.2.21 strata-inkling 0.1.73, effort max, 64k, seed 1 only, 2026-12-06 | 9.75 GiB .strata, RAM + 8 GB GPU | 7/8 | 7/8 | 7,833 | 9.9 | 1.3 | 14.1 |
| Qwen3.8-Flash-Next GSQ IQ3_XXS | Strata 0.2.11 (engine 0.1.57) | 76 GB file, RAM + 8 GB GPU | 24/24 | 8/8 | 4,526 | 3.0 | 1.2 | 28.9 |
| Qwen3.8-Flash-Next Unsloth v3.1 UD-IQ3_XXS | Strata 0.2.11 (engine 0.1.57) | 84 GB file, RAM + 8 GB GPU | 24/24 | 8/8 | 4,298 | 3.2 | 1.3 | 24.6 |
| Qwen3.8-Flash-Next GSQ IQ3_S | Strata 0.2.11 (engine 0.1.57) | 84 GB file, RAM + 8 GB GPU | 24/24 | 8/8 | 3,958 | 3.2 | 1.3 | 23.3 |
| Qwen3.8-Flash-Next GSQ IQ3_XXS | Strata 0.2.7 (engine 0.1.52), 2026-10-29 | 76 GB file, RAM + 8 GB GPU | 24/24 | 8/8 | 3,767 | 2.7 | 1.1 | 28.0 |
| Qwen3.8-Flash-Next GSQ IQ3_S | Strata 0.2.7 (engine 0.1.52), 2026-10-29 | 84 GB file, RAM + 8 GB GPU | 24/24 | 8/8 | 3,992 | 3.2 | 1.3 | 24.2 |
| Qwen3.8-Flash-Next GSQ IQ3_XXS | llama.cpp (Unsloth b11027 mix), 2026-10-27 | 76 GB file, RAM + 8 GB GPU | 24/24 | 8/8 | 3,116 | 5.8 | 2.3 | 9.8 |
| TwIL-8B i1-Q4_K_M (Granite dense 8.8B) | llama.cpp b12169, --no-reasoning-preserve, seed 1 only | 5.4 GB, all on GPU (7.1 GB used) | 5/8 | 5/8 | 15,244 | 12.9 | 1.7 | 19.8 |
| TwIL-8B i1-Q4_K_M (Granite dense 8.8B) | llama.cpp b12169, reasoning kept in history, seed 1 only | 5.4 GB, all on GPU (7.1 GB used) | 5/8 | 5/8 | 13,444 | 17.0 | 2.3 | 13.5 |
| Ternary-Bonsai-2 27B PTQ1_0 | llama.cpp Ada-surgery runtime, 2026-10-28 | ~7 GB, all on GPU | 21/24 | 7/8 | 3,781 | 2.1 | 0.8 | 35.7 |

Decode t/s = completion tokens / generation seconds over the whole suite. TwIL ran seed 1 only (8 runs): compare it with the **Seed 1** column. All Strata runs: `--set STRATA_ROUTE_TAIL_SKIP=0 --set STRATA_ROUTE_PRIOR=1.5`, 64k context, max 21,846 tokens per reply; Strata 0.2.11 used its default DFlash2 drafter, the October runs MTP. Qwen4 (PR #7790 build) and Inkling: seed 1 only, server-side thinking level (Qwen4 high, Inkling max).

### Per task (passed/runs · mean minutes)

| Task | Qwen4-35B · Strata (high) | Inkling-2-Mini · max | GSQ IQ3_XXS · Strata 0.2.11 | Unsloth v3.1 UD-IQ3_XXS · Strata 0.2.11 | GSQ IQ3_S · Strata 0.2.11 | GSQ IQ3_XXS · Strata 0.2.7 | GSQ IQ3_S · Strata 0.2.7 | GSQ IQ3_XXS · llama.cpp | TwIL-8B · no-preserve | TwIL-8B · reasoning kept | Bonsai 2 27B |
|---|---|---|---|---|---|---|---|---|---|---|---|
| t1-bugfix-stats | 1/1 · 0.2 | 1/1 · 1.1 | 3/3 · 0.5 | 3/3 · 0.7 | 3/3 · 0.7 | 3/3 · 0.5 | 3/3 · 1.0 | 3/3 · 1.8 | 1/1 · 1.5 | 1/1 · 1.1 | 3/3 · 0.6 |
| t2-slugify | 1/1 · 0.4 | 1/1 · 3.3 | 3/3 · 2.1 | 3/3 · 3.8 | 3/3 · 2.2 | 3/3 · 2.1 | 3/3 · 2.4 | 3/3 · 5.5 | 1/1 · 5.5 | 1/1 · 9.1 | 3/3 · 1.8 |
| t3-refactor | 1/1 · 0.3 | 1/1 · 2.5 | 3/3 · 0.9 | 3/3 · 1.1 | 3/3 · 1.0 | 3/3 · 0.8 | 3/3 · 0.9 | 3/3 · 1.8 | 1/1 · 1.8 | 1/1 · 1.5 | 3/3 · 0.6 |
| t4-logparse | 1/1 · 0.5 | 1/1 · 1.4 | 3/3 · 1.8 | 3/3 · 1.4 | 3/3 · 2.6 | 3/3 · 2.9 | 3/3 · 4.2 | 3/3 · 4.9 | 1/1 · 1.6 | 1/1 · 1.7 | 2/3 · 1.8 |
| t5-config | 1/1 · 0.2 | 1/1 · 0.5 | 3/3 · 0.6 | 3/3 · 0.3 | 3/3 · 0.5 | 3/3 · 0.5 | 3/3 · 0.6 | 3/3 · 1.1 | 1/1 · 0.3 | 1/1 · 0.3 | 3/3 · 0.3 |
| t6-lru | 1/1 · 0.5 | 1/1 · 3.6 | 3/3 · 3.2 | 3/3 · 3.1 | 3/3 · 3.0 | 3/3 · 3.6 | 3/3 · 2.8 | 3/3 · 6.1 | 0/1 · 25.2 | 0/1 · 37.5 | 2/3 · 1.1 |
| t7-calc | 1/1 · 2.3 | 0/1 · 47.2 | 3/3 · 6.9 | 3/3 · 8.1 | 3/3 · 7.9 | 3/3 · 4.8 | 3/3 · 5.7 | 3/3 · 10.4 | 0/1 · 26.1 | 0/1 · 48.4 | 3/3 · 4.6 |
| t8-scheduler | 1/1 · 3.9 | 1/1 · 20.0 | 3/3 · 7.7 | 3/3 · 7.4 | 3/3 · 7.8 | 3/3 · 6.4 | 3/3 · 7.8 | 3/3 · 14.9 | 0/1 · 41.1 | 0/1 · 36.6 | 2/3 · 5.9 |

### Notes

- **Unsloth v3.1 download trick:** the 28.8 GB IQ4_NL engram table (shard 4 of UD-IQ3_XXS) is byte-identical to shard 2 of our GSQ files apart from its split header. A btrfs reflink copy plus Unsloth's `set_split.py` header patch reproduced Unsloth's sha256 exactly, so only 55 of 84 GB were downloaded and the table costs no extra disk.
- **TwIL-8B setup:** stock llama.cpp b12169 (no patches), mradermacher i1-Q4_K_M, KV q4_0 at 40k context, all 41 layers on the GPU. KV q8_0 only fits 24k; KV type does not change speed.
- **Bonsai 2 27B** is the earlier all-GPU comparison point: 21/24, 35.7 t/s, dropped on 2026-10-28.
- **Power:** GPU at its 35 W cap (~1.0-1.4 GHz) in every run; CPU 87-90 °C during Strata runs. The download was paused during the IQ3_S arm so it could not disturb RAM-resident experts.
- Logs: `overnight-strata0211-v31-20261107-0108.txt`, `llama-agent-eval-<label>.{log,jsonl,log.power}`, `llama-serve-<label>.engine.log`. Pipeline script: `overnight-strata0211-v31.sh`.

---


## Details

### Setup (all runs)

|  |  |
|---|---|
| Benchmark | BenchKit v0.2.0 PatchEval, frozen release pilot-20 (fixed copy pilot-20-local1 from 2026-11-08): 20 real bug fixes from 12 Python projects, graded by hidden tests |
| Agent sandbox | fresh container per task (Docker until 2026-11-11, rootless podman since), /workspace only, no network except a restricted inference proxy |
| Limits | 30 min (1800 s) per task, one task at a time, no repair attempts |
| pi | stock pi coding agent, 0.84.2 up to 2026-12-05 and 1.8.0 from 2026-12-06; tools read / bash / edit / write |
| Claude Code | CLI 2.1.337 (`BENCHKIT_AGENT=claude`, local addition), `-p --effort high --model claude-opus-5-5`, WebSearch/WebFetch disabled, run inside the same sandbox |
| mcode | MiniMax Code 0.7.2 (our OpenRouter fork), `mcode exec --effort max`, run inside the same sandbox |

### Per task

✓ pass · ✗ fail · ⏱ timeout (30 min) · L reply hit the output cap · — not run. Number = minutes. * re-graded with the fixed `pygments-2828` test (see *Why some tasks fail*).

| Task | Claude Opus 5.5 (claude-code) | DeepSeek V4.1 Flash (pi) | Qwen4-35B UD-Q4_K_XL (pi) | Qwen4-35B xhigh (pi) | Qwen4-35B hosted xhigh (pi) | Qwen3.8 IQ3_XXS (pi) | Qwen3.8 IQ3_S (pi) | Qwen3.8 UD-IQ4_XS (pi) | Qwen3.8 UD-IQ4_XS v3.1 (pi) | Ornith-1.5 122B (pi) | Bonsai 2 27B (pi) | Qwen4-35B high (t1-6) (pi) | Qwen4-35B low (t1-6) (pi) | Qwen4-35B off (t1-6) (pi) | Inkling-2-Mini (t1-6) (pi) | MiniMax M3.1 Flash (pi) | MiniMax M3.1 Flash (mcode) |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| sqlit-246 | ✓ 2m | ✓ 2m | ✓ 4m | ✓ 29m | ✓ 12m | ✓ 30m | ✓ 17m | ✓ 30m | ✓ 21m | ✓ 17m | ✓ 16m | ✓ 3m | ✓ 2m | ✓ 9m | ✓ 30m | ✓ 30m | ✓ 30m |
| sqlit-260 | ✓ 1m | ✗ 3m | ✓ 8m | ✓ 25m | ✗ 45m | ✓ 30m | ✗ 24m | ✓ 30m | ⏱ 30m | ✗ 16m | ✗ 22m | ✗ 12m | ✗ 11m | ✗ 4m | ↻ 23m | ⏱ 30m | ✓ 30m |
| narwhals-3864 | ✗ 3m | ✓ 5m | ⏱ 30m | ✓ 30m | ✗ 51m | ⏱ 30m | L 30m | ⏱ 30m | ⏱ 30m | L 30m | ⏱ 30m | ✗ 16m | ✓ 8m | ⏱ 30m | ↻ 8m | ⏱ 30m | ⏱ 30m |
| city2graph-121 | ✓ 6m | ✓ 3m | ✓ 8m | ⏱ 30m | ✓ 35m | ✗ 1m | ✓ 30m | ✓ 30m | ✓ 30m | ✓ 30m | ⏱ 30m | ✓ 10m | ✓ 8m | ⏱ 30m | ⏱ 30m | ✓ 30m | ✗ 17m |
| json-repair-207 | ✓ 4m | ✓ 5m | ✓ 27m | ✓ 30m | ✓ 30m | L 30m | L 30m | ⏱ 30m | ⏱ 30m | L 30m | ⏱ 30m | ✓ 27m | ✓ 29m | ✓ 25m | ⏱ 30m | ✓ 30m | ✓ 30m |
| json-repair-191 | ✓ 2m | ✓ 4m | ✓ 10m | ✓ 13m | ✓ 29m | ✓ 30m | ⏱ 30m | ⏱ 30m | ✓ 30m | ⏱ 30m | ⏱ 30m | ✓ 6m | ✓ 4m | ✓ 2m | ⏱ 30m | ✗ 7m | ✗ 8m |
| json-repair-205 | ✓ 2m | ✓ 2m | ✓ 17m | ✓ 15m | ✓ 33m | ✓ 30m | ✓ 30m | ✓ 30m | ⏱ 30m | ✓ 30m | ✓ 30m | — | — | — | — | — | — |
| click-3572 | ✓ 1m | ✓ 2m | ✓ 4m | ✓ 14m | ✓ 19m | ✓ 30m | ✓ 19m | ✓ 19m | ✓ 30m | ✓ 30m | ✓ 30m | — | — | — | — | — | — |
| click-3360 | ✓ 1m | ✓ 1m | ✓ 2m | ✓ 3m | ✓ 9m | ✓ 5m | ✓ 5m | ✓ 6m | ✓ 6m | ✓ 9m | ✓ 19m | — | — | — | — | — | — |
| click-2790 | ✓ 1m | ✓ 1m | ✓ 4m | ✓ 8m | ✓ 24m | ✓ 10m | ✓ 8m | ✓ 15m | ✓ 11m | ✓ 8m | ✓ 23m | — | — | — | — | — | — |
| pypdf-3982 | ✓ 3m | ✓ 6m | ✓ 22m | ⏱ 30m | ✓ 74m | ✓ 30m | ✓ 30m | ✓ 30m | ✓ 30m | ⏱ 30m | ⏱ 30m | — | — | — | — | — | — |
| pypdf-3878 | ✓ 5m | ✓ 2m | ✓ 19m | ✓ 26m | ✓ 90m | ⏱ 30m | ✓ 30m | ⏱ 30m | ⏱ 30m | L 30m | ✓ 30m | — | — | — | — | — | — |
| pypdf-3587 | ✓ 2m | ✓ 2m | ✓ 21m | ✓ 28m | ✓ 23m | ✓ 24m | ✓ 23m | ✓ 30m | ✓ 30m | ✓ 30m | ✓ 30m | — | — | — | — | — | — |
| attrs-1575 | ✓ 1m | ✓ 2m | ✓ 4m | ✓ 17m | ✓ 41m | ✓ 30m | ✓ 23m | ✓ 23m | ✓ 23m | ✓ 30m | ⏱ 30m | — | — | — | — | — | — |
| typeguard-499 | ✓ 1m | ✗ 3m | ✗ 11m | ✓ 30m | ✓ 25m | ✓ 30m | ✓ 30m | ⏱ 30m | ✓ 30m | ⏱ 30m | ⏱ 30m | — | — | — | — | — | — |
| structlog-710 | ✓ 2m | ✓ 5m | ✓ 11m | ✓ 30m | ✓ 42m | ✓ 30m | ✓ 30m | ✓ 30m | ⏱ 30m | L 30m | ✓ 30m | — | — | — | — | — | — |
| pygments-2816 | ✗ 2m | ✗ 4m | ✗ 19m | ⏱ 30m | L 36m | L 30m | ⏱ 30m | ⏱ 30m | ⏱ 30m | L 30m | ⏱ 30m | — | — | — | — | — | — |
| pygments-2828 | ✓ 1m | ✓* 2m | ✓ 4m | ✓ 18m | ✓ 17m | ✓* 22m | ✓* 18m | ✓* 19m | ✓ 19m | ✓* 12m | ✓* 19m | — | — | — | — | — | — |
| tomlkit-440 | ✓ 1m | ✓ 3m | ✓ 16m | ✓ 21m | ✓ 17m | ✓ 30m | ✓ 30m | ✓ 30m | ✓ 27m | ⏱ 30m | ⏱ 30m | — | — | — | — | — | — |
| tomlkit-542 | ✓ 1m | ✓ 1m | ✓ 4m | ✓ 10m | ✓ 8m | ✓ 30m | ✓ 21m | ✓ 30m | ✗ 4m | ✓ 19m | ✓ 26m | — | — | — | — | — | — |
| **passed** | **18/20** | **17/20** | **17/20** | **17/20** | **17/20** | **15/20** | **15/20** | **14/20** | **12/20** | **10/20** | **10/20** | **4/6** | **5/6** | **3/6** | **1/6** | **3/6** | **3/6** |

### claude-code + Claude Opus 5.5 (Anthropic) · think high

|  |  |
|---|---|
| Harness | claude-code 2.1.337 |
| Model | Claude Opus 5.5 (Anthropic) |
| Think level | high (Claude Code --effort high) |
| Output cap per reply | CLI default tokens |
| Runs on | hosted: Anthropic via Claude Code CLI in the podman sandbox (subscription login through claude-auth-proxy.py), no web tools |
| Score | 18/20 (90%) |
| Outcomes | 18 pass, 2 fail |
| Passes reached at the 30-min deadline | 0 |
| Total wall clock | 1.23 h for 20 tasks |
| Per task (median / mean) | 1.7 / 2.1 min |
| Avg stream tok/s | 7 |
| Output tokens | 0.01 M total, 355 per task |
| Input tokens (incl. cache) | 7.5 M total, 0.38 M per task |
| Assistant replies | 258 (largest per-task average 97 tokens/reply) |
| Replies cut by the output cap | 0 |
| Cost | Claude Pro subscription, no per-token bill (5 h window 36% -> ~50%, no freeze) |
| Largest single reply | 765 output tokens (0 replies over 16k; 20 tasks with per-reply data) |
| Score if capped at 16k per reply | 18/20 (a pass with any reply over 16,384 tokens counts as fail) |
| Upstream providers (requests) | ? 266 |
| Measured API cost (from the gateway) | $0.000 over 266 requests (20 tasks) |
| Median time to first token / decode speed | n/a / n/a |
| Raw results | results/2026-12-06_00-21-32, results/2026-12-06_19-10-31 |

### pi + DeepSeek V4.1 Flash (1017) · think max

|  |  |
|---|---|
| Harness | pi 0.84.2 |
| Model | DeepSeek V4.1 Flash (1017) |
| Think level | max (OpenRouter reasoning.effort=max) |
| Output cap per reply | 64k tokens |
| Runs on | hosted: OpenRouter |
| Score | 17/20 (85%, orig. 16) |
| Outcomes | 17 pass, 3 fail |
| Passes reached at the 30-min deadline | 0 |
| Total wall clock | 1.54 h for 20 tasks |
| Per task (median / mean) | 2.5 / 3.0 min |
| Avg stream tok/s | 264 |
| Output tokens | 0.48 M total, 23,963 per task |
| Input tokens (incl. cache) | 39.8 M total, 1.99 M per task |
| Assistant replies | 824 (largest per-task average 928 tokens/reply) |
| Replies cut by the output cap | 0 |
| Cost | $0.97 measured, OpenRouter (≈ $0.05/task) |
| Raw results | results/2026-11-01_16-54-55 |

### pi + Qwen4-35B-A3B UD-Q4_K_XL (Unsloth) · think server

|  |  |
|---|---|
| Harness | pi 0.84.2 |
| Model | Qwen4-35B-A3B UD-Q4_K_XL (Unsloth) |
| Think level | server default: Strata (Qwen4 template high) |
| Output cap per reply | 16k tokens |
| Runs on | local: Strata PR #7790 build (engine 0.1.73, q4_35b), 64k ctx, podman sandbox |
| Score | 17/20 (85%) |
| Outcomes | 17 pass, 2 fail, 1 timeout |
| Passes reached at the 30-min deadline | 0 |
| Total wall clock | 4.69 h for 20 tasks |
| Per task (median / mean) | 10.2 / 12.2 min |
| Avg stream tok/s | 41 |
| Output tokens | 0.45 M total, 22,384 per task |
| Input tokens (incl. cache) | 24.5 M total, 1.23 M per task |
| Assistant replies | 897 (largest per-task average 994 tokens/reply) |
| Replies cut by the output cap | 0 |
| Cost | no API cost; ~9-10 h of the laptop at full load |
| Largest single reply | 10,017 output tokens (0 replies over 16k; 20 tasks with per-reply data) |
| Score if capped at 16k per reply | 17/20 (a pass with any reply over 16,384 tokens counts as fail) |
| Upstream providers (requests) | ? 907 |
| Measured API cost (from the gateway) | $0.000 over 907 requests (20 tasks) |
| Median time to first token / decode speed | 0.8 s / 54 tok/s |
| Raw results | results/2026-12-05_06-52-40 |

### pi + Qwen4-35B-A3B UD-Q4_K_XL (Unsloth) · think xhigh

|  |  |
|---|---|
| Harness | pi 1.8.0 |
| Model | Qwen4-35B-A3B UD-Q4_K_XL (Unsloth) |
| Think level | xhigh (per request via pi --thinking xhigh) |
| Output cap per reply | 32k tokens |
| Runs on | local: official Strata strata-q4-lite 0.1.74, 64k ctx, podman sandbox (agent tools pinned to E-cores 00:28-16:12) |
| Score | 17/20 (85%) |
| Outcomes | 17 pass, 3 timeout |
| Passes reached at the 30-min deadline | 4 |
| Total wall clock | 7.96 h for 20 tasks |
| Per task (median / mean) | 25.5 / 22.0 min |
| Avg stream tok/s | 41 |
| Output tokens | 0.76 M total, 38,204 per task |
| Input tokens (incl. cache) | 37.0 M total, 1.85 M per task |
| Assistant replies | 1,238 (largest per-task average 1,720 tokens/reply) |
| Replies cut by the output cap | 0 |
| Cost | no API cost; ~9-10 h of the laptop at full load |
| Largest single reply | 12,021 output tokens (0 replies over 16k; 20 tasks with per-reply data) |
| Score if capped at 16k per reply | 17/20 (a pass with any reply over 16,384 tokens counts as fail) |
| Upstream providers (requests) | ? 1270 |
| Measured API cost (from the gateway) | $0.000 over 1270 requests (20 tasks) |
| Median time to first token / decode speed | 1.0 s / 56 tok/s |
| Raw results | results/2026-12-06_00-58-16, results/2026-12-06_08-21-23 |

### pi + Qwen4-35B-A3B (full weights, Alibaba) · think xhigh

|  |  |
|---|---|
| Harness | pi 1.8.0 |
| Model | Qwen4-35B-A3B (full weights, Alibaba) |
| Think level | xhigh (per request via pi --thinking xhigh) |
| Output cap per reply | 32k tokens |
| Runs on | hosted: Vercel AI Gateway free tier (alibaba), 5 requests/min, proxy waits on 429; 5400 s per task, 64k context window in pi |
| Score | 17/20 (85%) |
| Outcomes | 17 pass, 2 fail, 1 length limit |
| Passes reached at the 30-min deadline | 7 |
| Total wall clock | 11.51 h for 20 tasks |
| Per task (median / mean) | 29.4 / 33.0 min |
| Avg stream tok/s | 331 |
| Output tokens | 2.04 M total, 101,842 per task |
| Input tokens (incl. cache) | 53.9 M total, 2.69 M per task |
| Assistant replies | 1,649 (largest per-task average 4,733 tokens/reply) |
| Replies cut by the output cap | 1 |
| Cost | $1.32 measured, Vercel AI Gateway (≈ $0.07/task) |
| Largest single reply | 26,179 output tokens (6 replies over 16k; 20 tasks with per-reply data) |
| Score if capped at 16k per reply | 17/20 (a pass with any reply over 16,384 tokens counts as fail) |
| Upstream providers (requests) | alibaba 1732 |
| Measured API cost (from the gateway) | $1.318 over 1732 requests (20 tasks) |
| Median time to first token / decode speed | 1.3 s / 293 tok/s |
| Raw results | results/2026-12-07_06-03-44 |

### pi + Qwen3.8-Flash-Next GSQ-RCO IQ3_XXS · think server

|  |  |
|---|---|
| Harness | pi 0.84.2 |
| Model | Qwen3.8-Flash-Next GSQ-RCO IQ3_XXS |
| Think level | server default: Strata high (template xhigh) |
| Output cap per reply | 16k tokens |
| Runs on | local: Strata 0.2.7, 64k ctx |
| Score | 15/20 (75%, orig. 14) |
| Outcomes | 15 pass, 2 timeout, 2 length limit, 1 fail |
| Passes reached at the 30-min deadline | 10 |
| Total wall clock | 9.14 h for 20 tasks |
| Per task (median / mean) | 30.0 / 25.6 min |
| Avg stream tok/s | 24 |
| Output tokens | 0.62 M total, 30,967 per task |
| Input tokens (incl. cache) | 29.7 M total, 1.48 M per task |
| Assistant replies | 951 (largest per-task average 1,181 tokens/reply) |
| Replies cut by the output cap | 2 |
| Cost | no API cost; ~9-10 h of the laptop at full load |
| Raw results | results/2026-10-30_09-31-39 |

### pi + Qwen3.8-Flash-Next GSQ-RCO IQ3_S · think server

|  |  |
|---|---|
| Harness | pi 0.84.2 |
| Model | Qwen3.8-Flash-Next GSQ-RCO IQ3_S |
| Think level | server default: Strata high (template xhigh) |
| Output cap per reply | 16k tokens |
| Runs on | local: Strata 0.2.7, 64k ctx |
| Score | 15/20 (75%, orig. 14) |
| Outcomes | 15 pass, 2 length limit, 2 timeout, 1 fail |
| Passes reached at the 30-min deadline | 7 |
| Total wall clock | 8.78 h for 20 tasks |
| Per task (median / mean) | 30.0 / 24.5 min |
| Avg stream tok/s | 18 |
| Output tokens | 0.46 M total, 23,162 per task |
| Input tokens (incl. cache) | 21.7 M total, 1.08 M per task |
| Assistant replies | 765 (largest per-task average 1,332 tokens/reply) |
| Replies cut by the output cap | 4 |
| Cost | no API cost; ~9-10 h of the laptop at full load |
| Raw results | results/2026-10-30_18-19-26 |

### pi + Qwen3.8-Flash-Next Unsloth UD-IQ4_XS · think server

|  |  |
|---|---|
| Harness | pi 0.84.2 |
| Model | Qwen3.8-Flash-Next Unsloth UD-IQ4_XS |
| Think level | server default: Strata high (template xhigh) |
| Output cap per reply | 16k tokens |
| Runs on | local: Strata 0.2.7 (unsloth family), 64k ctx |
| Score | 14/20 (70%, orig. 13) |
| Outcomes | 14 pass, 6 timeout |
| Passes reached at the 30-min deadline | 9 |
| Total wall clock | 9.50 h for 20 tasks |
| Per task (median / mean) | 30.0 / 26.6 min |
| Avg stream tok/s | 17 |
| Output tokens | 0.49 M total, 24,720 per task |
| Input tokens (incl. cache) | 22.8 M total, 1.14 M per task |
| Assistant replies | 822 (largest per-task average 1,211 tokens/reply) |
| Replies cut by the output cap | 2 |
| Cost | no API cost; ~9-10 h of the laptop at full load |
| Raw results | results/2026-10-31_09-58-47 |

### pi + Qwen3.8-Flash-Next Unsloth Dynamic v3.1 UD-IQ4_XS · think server

|  |  |
|---|---|
| Harness | pi 0.84.2 |
| Model | Qwen3.8-Flash-Next Unsloth Dynamic v3.1 UD-IQ4_XS |
| Think level | server default: Strata high (template xhigh) |
| Output cap per reply | 16k tokens |
| Runs on | local: Strata 0.2.11 (engine 0.1.57, DFlash2), 64k ctx |
| Score | 12/20 (60%) |
| Outcomes | 12 pass, 7 timeout, 1 fail |
| Passes reached at the 30-min deadline | 6 |
| Total wall clock | 8.95 h for 20 tasks |
| Per task (median / mean) | 30.0 / 25.1 min |
| Avg stream tok/s | 15 |
| Output tokens | 0.42 M total, 20,861 per task |
| Input tokens (incl. cache) | 18.6 M total, 0.93 M per task |
| Assistant replies | 706 (largest per-task average 1,671 tokens/reply) |
| Replies cut by the output cap | 0 |
| Cost | no API cost; ~9-10 h of the laptop at full load |
| Largest single reply | 6,141 output tokens (0 replies over 16k; 20 tasks with per-reply data) |
| Score if capped at 16k per reply | 12/20 (a pass with any reply over 16,384 tokens counts as fail) |
| Upstream providers (requests) | ? 718 |
| Measured API cost (from the gateway) | $0.000 over 718 requests (20 tasks) |
| Median time to first token / decode speed | 2.8 s / 29 tok/s |
| Raw results | results/2026-11-08_09-49-31 |

### pi + Ornith-1.5-122B UD-Q4_K_XL · think server

|  |  |
|---|---|
| Harness | pi 0.84.2 |
| Model | Ornith-1.5-122B UD-Q4_K_XL |
| Think level | server default: thinking on (chat template) |
| Output cap per reply | 16k tokens |
| Runs on | local: llama.cpp b11170 (Unsloth), 32k ctx |
| Score | 10/20 (50%, orig. 9) |
| Outcomes | 10 pass, 5 length limit, 4 timeout, 1 fail |
| Passes reached at the 30-min deadline | 5 |
| Total wall clock | 8.94 h for 20 tasks |
| Per task (median / mean) | 30.0 / 25.0 min |
| Avg stream tok/s | 7 |
| Output tokens | 0.20 M total, 10,058 per task |
| Input tokens (incl. cache) | 6.7 M total, 0.34 M per task |
| Assistant replies | 493 (largest per-task average 1,021 tokens/reply) |
| Replies cut by the output cap | 7 |
| Cost | no API cost; ~9-10 h of the laptop at full load |
| Raw results | results/2026-11-01_10-55-28 |

### pi + Bonsai 2 27B (Ada runtime) · think medium

|  |  |
|---|---|
| Harness | pi 0.84.2 |
| Model | Bonsai 2 27B (Ada runtime) |
| Think level | medium, 20k thinking budget (runtime default) |
| Output cap per reply | 16k tokens |
| Runs on | local: Prism llama.cpp Ada build, 262k ctx |
| Score | 10/20 (50%, orig. 9) |
| Outcomes | 10 pass, 9 timeout, 1 fail |
| Passes reached at the 30-min deadline | 5 |
| Total wall clock | 9.66 h for 20 tasks |
| Per task (median / mean) | 30.0 / 27.3 min |
| Avg stream tok/s | 25 |
| Output tokens | 0.79 M total, 39,655 per task |
| Input tokens (incl. cache) | 35.0 M total, 1.75 M per task |
| Assistant replies | 965 (largest per-task average 1,853 tokens/reply) |
| Replies cut by the output cap | 0 |
| Cost | no API cost; ~9-10 h of the laptop at full load |
| Raw results | results/2026-10-28_13-27-34 |

### pi + Qwen4-35B-A3B UD-Q4_K_XL (Unsloth) · think high

|  |  |
|---|---|
| Harness | pi 1.8.0 |
| Model | Qwen4-35B-A3B UD-Q4_K_XL (Unsloth) |
| Think level | high (per request) |
| Output cap per reply | 32k tokens |
| Runs on | local: official Strata strata-q4-lite 0.1.74, 64k ctx, podman sandbox |
| Score | 4/6 (67%) — tasks 1-6 only (thinking-level sweep) |
| Outcomes | 4 pass, 2 fail |
| Passes reached at the 30-min deadline | 0 |
| Total wall clock | 1.56 h for 6 tasks |
| Per task (median / mean) | 10.8 / 12.3 min |
| Avg stream tok/s | 46 |
| Output tokens | 0.13 M total, 21,769 per task |
| Input tokens (incl. cache) | 7.2 M total, 1.20 M per task |
| Assistant replies | 269 (largest per-task average 654 tokens/reply) |
| Replies cut by the output cap | 0 |
| Cost | no API cost; ~9-10 h of the laptop at full load |
| Largest single reply | 5,837 output tokens (0 replies over 16k; 6 tasks with per-reply data) |
| Score if capped at 16k per reply | 4/6 (a pass with any reply over 16,384 tokens counts as fail) |
| Upstream providers (requests) | ? 273 |
| Measured API cost (from the gateway) | $0.000 over 273 requests (6 tasks) |
| Median time to first token / decode speed | 0.8 s / 59 tok/s |
| Raw results | results/2026-12-06_14-41-08 |

### pi + Qwen4-35B-A3B UD-Q4_K_XL (Unsloth) · think low

|  |  |
|---|---|
| Harness | pi 1.8.0 |
| Model | Qwen4-35B-A3B UD-Q4_K_XL (Unsloth) |
| Think level | low (per request) |
| Output cap per reply | 32k tokens |
| Runs on | local: official Strata strata-q4-lite 0.1.74, 64k ctx, podman sandbox |
| Score | 5/6 (83%) — tasks 1-6 only (thinking-level sweep) |
| Outcomes | 5 pass, 1 fail |
| Passes reached at the 30-min deadline | 0 |
| Total wall clock | 1.36 h for 6 tasks |
| Per task (median / mean) | 7.9 / 10.3 min |
| Avg stream tok/s | 45 |
| Output tokens | 0.10 M total, 16,580 per task |
| Input tokens (incl. cache) | 6.0 M total, 1.00 M per task |
| Assistant replies | 254 (largest per-task average 595 tokens/reply) |
| Replies cut by the output cap | 0 |
| Cost | no API cost; ~9-10 h of the laptop at full load |
| Largest single reply | 7,167 output tokens (0 replies over 16k; 6 tasks with per-reply data) |
| Score if capped at 16k per reply | 5/6 (a pass with any reply over 16,384 tokens counts as fail) |
| Upstream providers (requests) | ? 256 |
| Measured API cost (from the gateway) | $0.000 over 256 requests (6 tasks) |
| Median time to first token / decode speed | 0.8 s / 61 tok/s |
| Raw results | results/2026-12-06_16-02-55 |

### pi + Qwen4-35B-A3B UD-Q4_K_XL (Unsloth) · think off

|  |  |
|---|---|
| Harness | pi 1.8.0 |
| Model | Qwen4-35B-A3B UD-Q4_K_XL (Unsloth) |
| Think level | off (per request; 0 reasoning tokens) |
| Output cap per reply | 32k tokens |
| Runs on | local: official Strata strata-q4-lite 0.1.74, 64k ctx, podman sandbox (no E-core pinning) |
| Score | 3/6 (50%) — tasks 1-6 only (thinking-level sweep) |
| Outcomes | 3 pass, 2 timeout, 1 fail |
| Passes reached at the 30-min deadline | 0 |
| Total wall clock | 1.97 h for 6 tasks |
| Per task (median / mean) | 17.3 / 16.9 min |
| Avg stream tok/s | 49 |
| Output tokens | 0.18 M total, 29,522 per task |
| Input tokens (incl. cache) | 29.3 M total, 4.88 M per task |
| Assistant replies | 850 (largest per-task average 420 tokens/reply) |
| Replies cut by the output cap | 0 |
| Cost | no API cost; ~9-10 h of the laptop at full load |
| Largest single reply | 2,082 output tokens (0 replies over 16k; 6 tasks with per-reply data) |
| Score if capped at 16k per reply | 3/6 (a pass with any reply over 16,384 tokens counts as fail) |
| Upstream providers (requests) | ? 867 |
| Measured API cost (from the gateway) | $0.000 over 867 requests (6 tasks) |
| Median time to first token / decode speed | 0.6 s / 115 tok/s |
| Raw results | results/2026-12-06_18-01-19 |

### pi + Inkling-2-Mini SQ-10 (.strata, 9.75 GiB) · think max

|  |  |
|---|---|
| Harness | pi 1.8.0 |
| Model | Inkling-2-Mini SQ-10 (.strata, 9.75 GiB) |
| Think level | max (server STRATA_INKLING_EFFORT=max + per request) |
| Output cap per reply | 32k tokens |
| Runs on | local: Strata 0.2.21 strata-inkling 0.1.73, 64k ctx, KV int8 |
| Score | 1/6 (17%) — tasks 1-6 only (gate passed: agent 7/8, probe 9/10) |
| Outcomes | 3 timeout, 2 loop killed, 1 pass |
| Passes reached at the 30-min deadline | 1 |
| Total wall clock | 2.81 h for 6 tasks |
| Per task (median / mean) | 30.4 / 25.4 min |
| Avg stream tok/s | 11 |
| Output tokens | 0.06 M total, 9,936 per task |
| Input tokens (incl. cache) | 3.5 M total, 0.59 M per task |
| Assistant replies | 134 (largest per-task average 1,927 tokens/reply) |
| Replies cut by the output cap | 0 |
| Cost | no API cost; ~9-10 h of the laptop at full load |
| Largest single reply | 16,502 output tokens (1 replies over 16k; 4 tasks with per-reply data) |
| Upstream providers (requests) | ? 137 |
| Measured API cost (from the gateway) | $0.000 over 137 requests (4 tasks) |
| Median time to first token / decode speed | 4.0 s / 13 tok/s |
| Raw results | results/2026-12-06_13-07-22 |

### pi + MiniMax M3.1 Flash · think max

|  |  |
|---|---|
| Harness | pi 0.84.2 |
| Model | MiniMax M3.1 Flash |
| Think level | max (thinkingLevelMap max) |
| Output cap per reply | 64k tokens |
| Runs on | hosted: Vercel AI Gateway |
| Score | 3/6 (50%) — stopped after 6/20: Vercel credit ($5) used up |
| Outcomes | 3 pass, 2 timeout, 1 fail |
| Passes reached at the 30-min deadline | 3 |
| Total wall clock | 3.01 h for 6 tasks |
| Per task (median / mean) | 30.0 / 26.2 min |
| Avg stream tok/s | 182 |
| Output tokens | 1.37 M total, 228,234 per task |
| Input tokens (incl. cache) | 43.0 M total, 7.17 M per task |
| Assistant replies | 395 (largest per-task average 4,392 tokens/reply) |
| Replies cut by the output cap | 0 |
| Cost | ≈ $0.33/task (measured $5.00 over ~15 MiniMax task runs) |
| Largest single reply | 21,864 output tokens (1 replies over 16k; 1 tasks with per-reply data) |
| Raw results | results/2026-11-01_18-01-14, results/2026-11-01_18-11-11 |
| Note | task 6: 17 replies, the largest 21,864 output tokens (above a 16k cap). |

### mcode + MiniMax M3.1 Flash · think max

|  |  |
|---|---|
| Harness | mcode 0.7.2 (fork) |
| Model | MiniMax M3.1 Flash |
| Think level | max (--effort max) |
| Output cap per reply | 64k tokens |
| Runs on | hosted: Vercel AI Gateway |
| Score | 3/6 (50%) — stopped after 6/20: Vercel credit ($5) used up |
| Outcomes | 3 pass, 2 fail, 1 timeout |
| Passes reached at the 30-min deadline | 3 |
| Total wall clock | 2.87 h for 6 tasks |
| Per task (median / mean) | 30.0 / 24.2 min |
| Avg stream tok/s | 145 |
| Output tokens | 0.37 M total, 60,869 per task |
| Input tokens (incl. cache) | 9.6 M total, 1.59 M per task |
| Assistant replies | 350 (largest per-task average 6,418 tokens/reply) |
| Replies cut by the output cap | 0 |
| Cost | ≈ $0.33/task (same $5.00 pool) |
| Largest single reply | 16,238 output tokens (0 replies over 16k; 2 tasks with per-reply data) |
| Raw results | results/2026-11-01_17-59-48, results/2026-11-01_18-11-20, results/2026-11-01_18-11-44 |
| Note | mcode reports usage only at the end of a run, so the 3 tasks it was still working on at the 30-min limit have no token counts; totals here are a lower bound. Complete counts vs pi: json-repair-207 225k vs 245k output, json-repair-191 48k vs 61k. |

### Why some tasks fail

| Task | What happened |
|---|---|
| pygments-2828 (re-graded): benchmark flaw | The hidden test is a golden file of exact token types and expects each slice `:` in `numbers[1::2]` as `Operator`. But the task's own `jsonnet.py` marks every `:` as `Punctuation` (lines 98, 155) and its operator rule has no `:`; the upstream fix added it. Reported upstream: https://github.com/DogukanUrker/BenchKit/issues/89. Fixed locally in dataset `pilot-20-local1` (accepts `Operator` or `Punctuation`); earlier saved patches pass the fixed test and are re-graded (`reports/patcheval-regrades.json`). |
| pygments-2816 (nobody passed, Claude included) | Disputed (checked against upstream 2026-12-05). Models lex JSX element text as plain `Text`, which removes the `Error` token and changes two existing golden files; DeepSeek and Qwen4 regenerated them on purpose and said so, but PatchEval discards test-file edits. Upstream's fix (pygments PR #3214) is a 2-line fallback that keeps the old tokens, and the hidden test is that exact output. Kept as a fail. Reported: https://github.com/DogukanUrker/BenchKit/issues/93. |
| narwhals-3864 (Claude Opus 5.5 failed in 2.7 min) | The issue is a question ("`nw.concat(how='horizontal')` on pandas aligns by index labels - how would you approach this?") with three sub-questions. Upstream changed `nw.concat`: pandas frames now align positionally and keep the left frame's index; the hidden test calls `nw.concat` and checks index `[10, 20, 30]`. Claude answered question 3 instead: it made `maybe_set_index` accept `maybe_get_index`'s output (a pandas `Index` was read as column names), with tests, so the reporter's workaround becomes a one-liner, and left `nw.concat` unchanged (fail-to-pass exit 1, regression exit 0). A fair fail: a scope choice on a question-style issue, not broken code. DeepSeek and Qwen4 at low and xhigh changed `concat` and passed. |
| sqlit-260 | The issue asks to drop the trailing `;` that breaks `ALTER SESSION`. The hidden tests also require keeping `;` where PL/SQL needs it (`BEGIN … END;`, `DECLARE`, `CREATE … PROCEDURE`, comments). Failing runs stripped `;` everywhere. 2026-12-06: Claude and Qwen4 xhigh passed; Qwen4 high, low and off failed. |
| typeguard-499 | The hidden test uses a class that only sets `self.foo` in `__init__`, with no annotation; fixing just the reported repro (annotated members) fails it. DeepSeek and Qwen4 high failed; Qwen3.8 IQ3_XXS / IQ3_S, Qwen4 xhigh (at the deadline) and Claude Opus 5.5 (1.5 min) passed. |
| Pattern | Fast agents (DeepSeek, Claude) fail fast and narrow: they stop once the reported example works. Local models use the full 30 min and sometimes generalise further; more often the time runs out. |

### Other runs (not in the tables)

- **Inkling-2-Mini SQ-10 gates (2026-12-06, effort max, 64k)**: agent suite 7/8 (t7-calc timeout after 47 min), reasoning probe 9/10 (23.9k tokens, 27.5 min), trace 11-23 t/s. Two plain prompts returned Strata's "[No answer: …]" instead of a number.
- **Qwen4 xhigh ceiling (2026-12-07, 3600 s per task)**: the three tasks the 20-task xhigh run lost to the 30-min limit, rerun with 60 min and no E-core pinning: `city2graph-121` **PASS** (29.9 min, so it would have fit without the pinning), `pypdf-3982` **PASS** (52 min), `pygments-2816` FAIL (disputed; every model fails it). With enough time Qwen4 at xhigh reaches **19/20**, one more than Claude Opus 5.5 and the best possible short of the disputed task.
- **pygments-2828 re-run on the fixed test** (2026-11-02, DeepSeek V4.1 Flash): pi PASS; mcode FAIL for a disclosed, deliberate improvement (multi-digit fractions) that changed an expected-output file. The score rewards minimal fixes.
- Bonsai 2 27B with thinking **off**: stopped after 3 tasks (1/3), same per-task results as thinking on.
- Two MiniMax runs were stopped and resumed at task boundaries (no task run twice).

### Sources

- Per-task data: `reports/patcheval-data.json` (merged from the BenchKit `results.json` files listed per run); regenerate with `python3 reports/make_patcheval_report.py`.
- Costs: OpenRouter key usage on 2026-11-01 ($0.971, the DeepSeek run only); Vercel AI Gateway credits (total used $5.00).
- Earlier write-ups: `2026-10-30_18-20_Benchmark_Summary_Qwen3.8-flash-next-Strata.md`, `2026-11-01_11-00_Benchmark_Summary_Ornith-1.5-122B.md`, `handover-bonsai2-ada-evaluation.md`.
