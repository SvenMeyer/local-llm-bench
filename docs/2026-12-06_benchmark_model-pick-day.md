# 2026-12-06 model-pick day: Qwen4 thinking levels, Inkling-2-Mini, Claude Opus 5.5, hosted Qwen4

*Benchmarks run 2026-12-06 00:20 to the next morning on the Dell XPS 15 9530 (RTX 4070 Laptop 8 GB, i7-13700H, 125 GB RAM).
Plan: `2026-12-06_handover_model-pick-day.md`. Living reports: `reports/model-comparison.html`,
`reports/2026-11-02_PatchEval_Report_local-vs-hosted.{md,html}`, `reports/patcheval-charts.html`.*

## Results in short

- **Claude Opus 5.5 (Claude Code CLI, effort high): 18/20**, the best PatchEval score so far, in 43 min of agent time.
  Misses: `pygments-2816` (disputed, every run fails it) and `narwhals-3864` (fixed the workaround helper, not `nw.concat`; see below).
  No subscription-window freeze happened (5 h window 36% -> ~50%).
- **Qwen4-35B-A3B on Strata stays the local pick, at thinking level high.** xhigh scored the same **17/20** as high, but in 439 vs 243 min
  of agent time (~8 h wall), and 4 of its 17 passes landed at the 30-min deadline. All 3 xhigh misses were timeouts.
- **Thinking level on tasks 1-6 (Qwen4, pi 1.8): xhigh 5/6 (159 min), high 4/6 (74 min), low 5/6 (62 min), off 3/6 (102 min).**
  Off is clearly worse and not faster. Low and high are within noise (high scored 5/6 a day earlier) and the fastest.
- **Inkling-2-Mini SQ-10 (effort max, 64k): out.** Agent suite 7/8 and reasoning probe 9/10 passed the gate, but PatchEval tasks 1-6 gave
  **1/6** (two repetition loops killed, three timeouts) at ~10-11 tok/s.
- **Hosted Qwen4-35B-A3B (full weights, Vercel, xhigh): 17/20 for $1.32**, the same as the local Q4 quant (differs on four tasks in both
  directions). Wall time 11.5 h, mostly the free tier's 5 requests/min limit.
- **Qwen4 xhigh with 60 min per task: 19/20.** Rerunning its three timeouts at 3600 s turned two into passes (the third is the disputed
  `pygments-2816`). xhigh has the highest ceiling of any setup tested, if time does not matter.
- **Harness changes:** BenchKit's sandbox pi raised from 0.84.2 to **1.8.0** (scores before and after are not strictly comparable), and a new
  Claude Code agent (`BENCHKIT_AGENT=claude`). Details in *Setup changes*.

## PatchEval, all 20 tasks

✓ pass · ✗ fail · ⏱ timeout (30 min) · minutes per task. DeepSeek and Qwen4 high count `pygments-2828` after the hidden-test fix.

| Task | Claude Opus 5.5 | DeepSeek (11-01) | Qwen4 high (12-05) | Qwen4 xhigh (12-06) | Qwen4 hosted xhigh* |
|---|---|---|---|---|---|
| sqlit-246 | ✓ 2m | ✓ 2m | ✓ 4m | ✓ 29m | ✓ 12m |
| sqlit-260 | ✓ 1m | ✗ 3m | ✓ 8m | ✓ 25m | ✗ 45m |
| narwhals-3864 | ✗ 3m | ✓ 5m | ⏱ 30m | ✓ 30m | ✗ 51m |
| city2graph-121 | ✓ 6m | ✓ 3m | ✓ 8m | ⏱ 30m | ✓ 35m |
| json-repair-207 | ✓ 4m | ✓ 5m | ✓ 27m | ✓ 30m | ✓ 30m |
| json-repair-191 | ✓ 2m | ✓ 4m | ✓ 10m | ✓ 13m | ✓ 29m |
| json-repair-205 | ✓ 2m | ✓ 2m | ✓ 17m | ✓ 15m | ✓ 33m |
| click-3572 | ✓ 1m | ✓ 2m | ✓ 4m | ✓ 14m | ✓ 19m |
| click-3360 | ✓ 1m | ✓ 1m | ✓ 2m | ✓ 3m | ✓ 9m |
| click-2790 | ✓ 1m | ✓ 1m | ✓ 4m | ✓ 8m | ✓ 24m |
| pypdf-3982 | ✓ 3m | ✓ 6m | ✓ 22m | ⏱ 30m | ✓ 74m |
| pypdf-3878 | ✓ 5m | ✓ 2m | ✓ 19m | ✓ 26m | ✓ 90m |
| pypdf-3587 | ✓ 2m | ✓ 2m | ✓ 21m | ✓ 28m | ✓ 23m |
| attrs-1575 | ✓ 1m | ✓ 2m | ✓ 4m | ✓ 17m | ✓ 41m |
| typeguard-499 | ✓ 1m | ✗ 3m | ✗ 11m | ✓ 30m | ✓ 25m |
| structlog-710 | ✓ 2m | ✓ 5m | ✓ 11m | ✓ 30m | ✓ 42m |
| pygments-2816 | ✗ 2m | ✗ 4m | ✗ 19m | ⏱ 30m | L 36m |
| pygments-2828 | ✓ 1m | ✓ 2m | ✓ 4m | ✓ 18m | ✓ 17m |
| tomlkit-440 | ✓ 1m | ✓ 3m | ✓ 16m | ✓ 21m | ✓ 17m |
| tomlkit-542 | ✓ 1m | ✓ 1m | ✓ 4m | ✓ 10m | ✓ 8m |
| **total** | **18/20** · 43 min | **17/20** · 60 min | **17/20** · 243 min | **17/20** · 439 min | **17/20** · 661 min |

\* hosted run: 5400 s limit and throttled to 5 requests/min, so its minutes are mostly waiting (L = reply hit the 32k output cap).

Qwen4 xhigh "✓ 30m" cells (narwhals-3864, json-repair-207, typeguard-499, structlog-710) are passes graded from the workspace at the
deadline: the fix was in place when the agent was stopped.

## Tasks 1-6: thinking levels and models

The six tasks that separated the models best in earlier runs (`SLICE=patcheval:6`). ↻ = BenchKit killed a repetition loop.

| Task | Claude Opus 5.5 | DeepSeek V4.1 Flash | Qwen4 high (12-05) | Qwen4 xhigh | Qwen4 high | Qwen4 low | Qwen4 off | Qwen4 hosted xhigh* | Inkling max |
|---|---|---|---|---|---|---|---|---|---|
| sqlit-246 | ✓ 2m | ✓ 2m | ✓ 4m | ✓ 29m | ✓ 3m | ✓ 2m | ✓ 9m | ✓ 12m | ✓ 30m |
| sqlit-260 | ✓ 1m | ✗ 3m | ✓ 8m | ✓ 25m | ✗ 12m | ✗ 11m | ✗ 4m | ✗ 45m | ↻ 23m |
| narwhals-3864 | ✗ 3m | ✓ 5m | ⏱ 30m | ✓ 30m | ✗ 16m | ✓ 8m | ⏱ 30m | ✗ 51m | ↻ 8m |
| city2graph-121 | ✓ 6m | ✓ 3m | ✓ 8m | ⏱ 30m | ✓ 10m | ✓ 8m | ⏱ 30m | ✓ 35m | ⏱ 30m |
| json-repair-207 | ✓ 4m | ✓ 5m | ✓ 27m | ✓ 30m | ✓ 27m | ✓ 29m | ✓ 25m | ✓ 30m | ⏱ 30m |
| json-repair-191 | ✓ 2m | ✓ 4m | ✓ 10m | ✓ 13m | ✓ 6m | ✓ 4m | ✓ 2m | ✓ 29m | ⏱ 30m |
| **total** | **5/6** · 17 min | **5/6** · 22 min | **5/6** · 87 min | **5/6** · 159 min | **4/6** · 74 min | **5/6** · 62 min | **3/6** · 102 min | **4/6** · 202 min | **1/6** · 152 min |

Noise: one task is 17 points here; Qwen4 high gave 5/6 (Dec 5, pi 0.84.2, PR build) and 4/6 (Dec 6, pi 1.8.0, official engine).
`sqlit-260` decided most of the difference: it needs keeping `;` where PL/SQL requires it, and only Claude, Qwen4 xhigh and Qwen4 high
(Dec 5) got that right.

## Inkling-2-Mini SQ-10 gates (effort max, 64k context)

| check | result | Qwen4-35B (high) for comparison |
|---|---|---|
| effort check | max took effect: 1143 vs 642 tokens at low on the same prompt; both replies came back as Strata's "[No answer: …]" | - |
| speed trace (2 rounds, hot box after 8 h of runs) | 11-23 t/s, mean 16.6 (Nov 24, 32k, cool: 30.6) | 66.7 t/s |
| agent suite (8 tasks, seed 1) | **7/8**, t7-calc timed out after 47 min (37.6k tokens), 79 min total | 8/8 in 8.5 min |
| reasoning probe (10 exact answers) | **9/10**, 23.9k tokens, 27.5 min | 10/10, 34.6k tokens, 13.6 min |
| PatchEval tasks 1-6 | **1/6**: sqlit-246 pass at the deadline, sqlit-260 and narwhals-3864 loop-killed, 3 timeouts | 5/6 |

The quick gates do not predict long agent sessions: Inkling handles 5-turn tasks but falls apart as the context fills toward 64k.

## Why Claude failed narwhals-3864

The issue asks a question: `nw.concat(how="horizontal")` on pandas aligns by index labels (6 rows with NaN instead of 3), how should one
handle that, and why are `maybe_get_index` / `maybe_set_index` not symmetric? Upstream changed `nw.concat`: pandas frames now align
positionally and keep the left frame's index; the hidden test calls `nw.concat` and checks the index `[10, 20, 30]`.

Claude (2.7 min, 24 tool calls) treated question 3 as the bug: `maybe_set_index` now accepts `maybe_get_index`'s output (a pandas
`Index` used to be read as column names, and `index=None` raised on non-pandas backends), with new tests for `Index`, `MultiIndex`,
length mismatch and a polars round trip; 1,152 tests passed. The reporter's workaround becomes a one-liner, but `nw.concat` itself was
left unchanged, so the hidden test still fails (fail-to-pass exit 1, regression exit 0). A fair fail: a scope choice on a question-style
issue, not broken code. DeepSeek and Qwen4 at low and xhigh changed `concat` and passed.

## Hosted Qwen4-35B-A3B (Vercel, full weights)

Same model as the local run but unquantised, served by Alibaba through the Vercel AI Gateway free tier; same pi 1.8.0, thinking xhigh,
32k output cap and 64k context window in pi. **17/20 for $1.32** (`results/2026-12-07_06-03-44`).

| | hosted (full weights) | local UD-Q4_K_XL |
|---|---|---|
| PatchEval 20 | **17/20** | 17/20 (xhigh), 17/20 (high) |
| tasks 1-6 | 4/6 | 5/6 (xhigh) |
| differs on | lost sqlit-260, narwhals-3864; won city2graph-121, pypdf-3982 | |
| stream speed | ~350 tok/s | ~41 tok/s |
| wall time | 11.5 h, of which 6.7 h rate-limit wait | 8 h (xhigh) |
| cost | $1.32 | electricity |

**Rate limit:** the free tier allows 5 requests/min for this model (`X-Ratelimit-Limit-Requests: 5`, plus 1M tokens/min). The agent
naturally makes ~22 requests/min (one every ~2.8 s: ~2 s model time per call, tools nearly instant), so 86% of a task's time was waiting
for `Retry-After: 60`. Without the limit the run would take roughly 1.5-2 h. To avoid the brake it needs ~25-30 requests/min (60 for
bursts) and ~2M tokens/min. Task limit raised to 5400 s for this run because of the throttle; `pypdf-3878` passed at that deadline.

Two fixes were needed before the run worked: the sandbox proxy could not resolve `ai-gateway.vercel.sh` under rootless podman (first try:
0 tokens), and the proxy now waits and resends on 429 instead of failing the agent.

## Qwen4 xhigh ceiling check (3600 s, 2026-12-07)

The three tasks the 20-task xhigh run lost to the 30-min limit, rerun one at a time with a 60-min limit (same engine, pi 1.8.0, xhigh,
32k cap; no E-core pinning):

| task | 1800 s run (pinned) | 3600 s rerun |
|---|---|---|
| city2graph-121 | ⏱ timeout | **✓ pass, 29.9 min** (would have fit in 30 min without the pinning) |
| pypdf-3982 | ⏱ timeout | **✓ pass, 52 min** |
| pygments-2816 | ⏱ timeout | ✗ fail, 30 min (disputed task, every model fails it) |

**With enough time Qwen4-35B at xhigh reaches 19/20**, one more than Claude Opus 5.5 (18/20) and the best possible score short of the
disputed task. The trade-off: the full xhigh run already took ~8 h, and these two tasks add another 1.4 h. At high, the same model gets
17/20 in 4.7 h. Results: `results/2026-12-07_{06-37-41,07-31-15,08-02-32}`.

## Setup changes made today

| change | where | why |
|---|---|---|
| pi 0.84.2 -> **1.8.0** in the sandbox | `benchkit-src/BenchKit/src/benchkit/sandbox.py` (PI_PACKAGE/PI_VERSION), `pi_package/` lock regenerated; old copy `benchkit-pi_package-0.84.2.bak` | user request; pi 1.8 sends `reasoning_effort` per request (checked with an echo server) |
| `THINKING=` option | `patcheval-qwen4-35b.sh` | sets `reasoning=true`, `supportsReasoningEffort` and `--thinking <level>` for local runs; Qwen4 xhigh needs no proxy |
| **Claude Code agent** | `claude_agent.py` (`BENCHKIT_AGENT=claude`), `_pi_proxy.py` Anthropic mode, `patcheval-claude.sh`, `claude-auth-proxy.py` | the CLI runs in the sandbox; the host proxy adds the user's login per request (no credential in the sandbox), holds requests while the 5 h window is used up and logs freezes; the task timeout excludes freezes |
| hosted-upstream DNS fix | `sandbox.py`: `--add-host <upstream>:<ip>` on the proxy container | rootless podman: the proxy joins the internal network first, whose DNS cannot resolve outside names, so every hosted pi run got 0 tokens ("Name or service not known") |
| 429 wait-and-retry | `_pi_proxy.py` (OpenAI mode), logs `throttle_wait_s` | Vercel free tier: 5 requests/min for qwen4-35b-a3b |
| `PI_TIMEOUT=`, podman, local1 dataset, built-in providers | `patcheval-hosted.sh` | Docker was gone; hosted runs used the unfixed dataset; Vercel models are pi built-ins (key in auth.json) |
| E-core pinning (used 00:28-16:12, then stopped) | `pin-sandboxes-ecores.sh` | only useful when remote sandboxes overlap local inference; it slowed the local agents' own test runs |
| queue scripts | `run-model-day.sh`, `run-remote-after-local.sh`, `run-xhigh-timeout-reruns.sh`, `model-day-monitor.sh`, `model-day-status.sh` | unattended day; remote runs after local ones (user rule) |

All BenchKit edits are local (uncommitted in the BenchKit clone); `benchkit-local-patches.diff` in this repo holds the full diff.

## Caveats

- One run per setup. 20 tasks resolve about ±3 tasks; 6 tasks only large gaps.
- Not a fresh boot: CPU 64-100 °C during the local runs, desktop session running.
- From 00:28 to 16:12 the sandboxes (agent tools, tests, graders) were pinned to E-cores 12-19: slower test runs for Qwen4 xhigh, Inkling,
  Qwen4 high and low (not off). This may have cost some deadline timeouts.
- Output cap 32,768 per reply for the Dec 6 local runs (16,384 before).
- Claude ran a different agent; its tok/s and TTFT are not comparable (Claude Code compresses responses, the proxy log has no token timing).

## How to pick this up another day

- New local model on Strata: start it on :8099, then `LABEL=<name> SLICE=patcheval:6 THINKING=<level> MAX_TOKENS=32768 ./patcheval-qwen4-35b.sh`
  (tasks 1-6 first; all 20 with `SLICE=patcheval`). Agent suite: `LABEL=<name> SEEDS=1 python3 llama-agent-eval.py`; probe:
  `LABEL=<name> python3 -I qwen4-reason-probe.py`.
- Hosted model through pi: `PROVIDER=<pi provider> MODEL=<id> THINKING=<level> LABEL=<name> ./patcheval-hosted.sh` (needs the model in
  `~/.pi/agent/models.json`, or `PI_ENTRY='<json>'` for a pi built-in provider with its key in `auth.json`).
- Claude Code: start `claude-auth-proxy.py <LAN IP> 8098 claude-opus-5-5 claude-bench/freeze.jsonl claude-bench/auth-proxy.jsonl`, then
  `LABEL=<name> SLICE=patcheval ./patcheval-claude.sh` (`MODEL=`, `EFFORT=`).
- Reports: add the run to `reports/patcheval-arms.json`, then `python3 reports/build_patcheval_data.py && python3 reports/make_patcheval_report.py
  && python3 reports/make_patcheval_charts.py && python3 -I reports/make_model_comparison.py`.
- Open questions: is low as good as high on all 20 tasks (about 4-5 h)? Does a fresh-boot, unpinned xhigh run lose fewer tasks to the deadline?
