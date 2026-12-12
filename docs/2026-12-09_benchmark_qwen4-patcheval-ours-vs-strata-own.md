# PatchEval overnight 2026-12-09: Qwen4-35B-A3B on Strata 0.1.77, our DFlash2 setup vs Strata's own setup

*Run unattended 00:30-07:02 by `overnight-20261209.sh` (handover: `2026-12-09_handover_overnight-patcheval.md`). PatchEval pilot-20 via the pi agent,
thinking high, 30 min per task limit, 64k context, int8 KV, same model files (unsloth Qwen4-35B-A3B UD-Q4_K_XL). Box: RTX 4070 Laptop 8 GB,
GPU-unlock module loaded (`gpu_unlock.targets=0000:01:00.0`), stock power profile.*

## Result

| setup | score | wall time | agent time | decode tok/s (PatchEval) | output tok | input tok | turns |
|---|---:|---:|---:|---:|---:|---:|---:|
| **A: ours** - engine 0.1.77, DFlash2 drafter, learned profile, tuned flags | **17/20** | **2 h 43 m** | 133 min | **52.6** | 316k | 15.3M | 744 |
| B: Strata's own setup (`strata launch`, `--tune quick`) | 16/20 | 3 h 41 m | 190 min | 40.5 | 376k | 18.6M | 823 |
| Dec 5 reference: PR #7790 build, old MTP drafter | 17/20 | 4 h 41 m | 243 min | 37.9 | 448k | 24.5M | 897 |

**Our setup ties the best local score (17/20) in 58% of the Dec-5 time** and is 1.36x faster than Strata's own setup on the same engine
and files; Strata's own setup scores one task less (click-3360). No refused requests in either run (no "cannot grow" / HTTP 400; no `--kv-grow`),
no errored tool calls, no timeouts tonight (Dec 5 had one).

One run per setup: a one-task difference is within sampling noise (sqlit-260 passed on Dec 5 and failed in both runs tonight). The speed
difference is not noise - it shows on 15 of 20 tasks and in the speed traces.

## Per task (result, seconds, decode tok/s)

| # | task | Dec 5 (PR #7790) | **A: ours (DFlash2)** | B: Strata's own |
|---|---|---|---|---|
| 1 | sqlit-246 | PASS 229 s / 53 | **PASS 115 s / 64** | PASS 148 s / 42 |
| 2 | sqlit-260 | PASS 457 s / 46 | **fail 186 s / 50** | fail 208 s / 44 |
| 3 | narwhals-3864 | TIMEOUT 1823 s / 34 | **fail 513 s / 54** | fail 653 s / 45 |
| 4 | city2graph-121 | PASS 504 s / 47 | **PASS 378 s / 50** | PASS 776 s / 41 |
| 5 | json-repair-207 | PASS 1617 s / 37 | **PASS 519 s / 48** | PASS 951 s / 41 |
| 6 | json-repair-191 | PASS 576 s / 37 | **PASS 292 s / 49** | PASS 312 s / 41 |
| 7 | json-repair-205 | PASS 1012 s / 39 | **PASS 159 s / 51** | PASS 653 s / 41 |
| 8 | click-3572 | PASS 248 s / 39 | **PASS 203 s / 55** | PASS 410 s / 39 |
| 9 | click-3360 | PASS 97 s / 48 | **PASS 72 s / 55** | fail 151 s / 40 |
| 10 | click-2790 | PASS 247 s / 45 | **PASS 145 s / 54** | PASS 139 s / 40 |
| 11 | pypdf-3982 | PASS 1297 s / 37 | **PASS 1556 s / 63** | PASS 1194 s / 38 |
| 12 | pypdf-3878 | PASS 1136 s / 38 | **PASS 758 s / 51** | PASS 1458 s / 43 |
| 13 | pypdf-3587 | PASS 1267 s / 40 | **PASS 359 s / 57** | PASS 626 s / 44 |
| 14 | attrs-1575 | PASS 256 s / 46 | **PASS 180 s / 52** | PASS 213 s / 43 |
| 15 | typeguard-499 | fail 646 s / 37 | **PASS 378 s / 51** | PASS 613 s / 41 |
| 16 | structlog-710 | PASS 654 s / 38 | **PASS 543 s / 47** | PASS 674 s / 38 |
| 17 | pygments-2816 | fail 1151 s / 34 | **fail 738 s / 49** | fail 1083 s / 38 |
| 18 | pygments-2828 | PASS 212 s / 46 | **PASS 137 s / 50** | PASS 180 s / 40 |
| 19 | tomlkit-440 | PASS 933 s / 37 | **PASS 575 s / 48** | PASS 636 s / 38 |
| 20 | tomlkit-542 | PASS 225 s / 42 | **PASS 154 s / 54** | PASS 334 s / 39 |

## The two setups

| | A: ours (`qwen4-35b-strata-official-serve.sh`) | B: Strata's own (`strata launch ... --tune quick`) |
|---|---|---|
| engine | q4-lite 0.1.77 (`strata-official/q4lite-0.1.77`) | q4-lite 0.1.77 (Strata's component) |
| model files | our pack (`qwen4-35b-udq4kxl-official`) | Strata's own trunk view + pack of the same shards |
| drafter | **DFlash2** (`--spec 6 --draft-conf 0.35 --draft-tap block-input --spec-min-p 0.5`), 399 MiB | **none** ("+0 MiB for the draft head"; only suffix/lookup drafts from the context, `--spec 2`) |
| expert profile | learned on this box | Strata's generic `expert-profile-40x256.bin` |
| KV | 64k int8, all in VRAM | 64k int8, **`--kv-resident 4096`**: 4,096 cells per layer in VRAM, the rest (0.64 GiB) in pinned RAM ("KV streaming") |
| expert cache | ~1,320 slots | **1,742 slots** (3.39 GiB) |
| other | `--prefill auto --vram-reserve-mib 160 --pool-affinity p-cores --pool-workers 5` | `--prefill 4096 --vram-reserve-mib 512 --conversation-cache-mib 32000` |
| tuner | - | `--tune quick`: "already fastest", nothing changed |
| speed trace (3 prompts x 2) | 69.4 t/s (2026-12-08, 35 W steady) | 47.9 t/s (45-52; tonight, CPU braked at 400 MHz during the trace) |

Notes:
- `strata launch --plan` listed "drafting: MTP sidecar (on)", but the engine ran without a draft head, matching the setup log's "[ok] MTP: off".
- `strata models inspect qwen4-35b-a3b/UD-Q4_K_XL` failed ("model ID must be a setup config name without a path"), so
  `strata-own-runconfig-20261209-0030.txt` holds only that error; the flags above come from the engine log
  (`~/.local/state/strata/launch/ud-q4_k_xl-64k.engine.log`).
- A's draft acceptance over the run: 180,659 of 320,295 drafts (56%, all draft kinds).

## Why PatchEval decode (52.6) is below the 69.4 t/s speed trace

Phase A's engine log split by prompt length (`strata serve:` lines of `strata-serve-qwen4-35b-official-20261209-0030.log.engine`):

| prompt | replies | decode t/s | DFlash2 drafts accepted |
|---|---:|---:|---:|
| < 4k | 78 | 62.6 | 52% |
| 4-16k | 251 | 59.2 | 58% |
| 16-32k | 279 | 55.6 | 55% |
| 32-48k | 130 | 52.6 | 57% |
| all | 751 | **56.3** | 56% |

1. **Context length (main cause):** the trace uses 0.1-4k-token prompts; agent sessions grow to 20-60k, and every decoded token reads the
   bigger K/V, so decode falls from ~63 to ~53 t/s as a task goes on.
2. **Agent replies:** short tool calls, diffs and reasoning (100-500 tokens per reply) - lower draft acceptance than the trace prompts and a
   fixed cost per reply.
3. **Counting:** BenchKit's 52.6 is client-side per-request streaming; the engine's own figure for the same run is 56.3.
4. **Thermals/CPU:** the trace waits for a cool box at steady 35 W; overnight the SEN6 400 MHz brake hit a few times, and container builds/pytest
   compete with the engine's 5 pool workers.

Strata's own setup shows the same ratio (47.9 trace -> 40.5 PatchEval), so the comparison between the setups holds.

## Thermals

The SEN6 400 MHz firmware brake hit briefly in both phases (seen ~02:31 in A and during B's speed trace); SEN6 otherwise 54-62 C. Phase A
started with ~4.5 min of Dynamic Boost (GPU ~45 W, 71-72 C), then 35 W at ~66 C; CPU ~80 C under load (normal for PatchEval here).

## Conclusions

1. **Keep our setup (engine 0.1.77 + DFlash2) as the default.** Same quality as the best local run, 1.7x faster than Dec 5 and 1.36x faster than
   Strata's stock configuration on this card.
2. Strata's stock setup on 8 GB turns the drafter off; DFlash2 is worth ~+45% decode here (69.4 vs 47.9 t/s trace, 52.6 vs 40.5 in PatchEval).
3. **New idea from B: `--kv-resident` (KV streaming).** It moves most of the KV to pinned RAM and gives the expert cache ~420 more slots,
   with 92% of KV block reads still hitting VRAM. It is the working form of what `--kv-grow` tried to do (see
   `2026-12-09_strata-kv-grow-investigation.md`). Not tested with our setup yet: next A/B candidate is ours + `--kv-resident 4096` (and 8192),
   with the 63k stress test, then a PatchEval slice if it wins.

## Files

- Logs: `benchkit-patcheval-qwen4-official0177-df2-high-pi18-t1-20-20261209-0030.log` (+ `.power`),
  `benchkit-patcheval-qwen4-strata-own-0177-high-pi18-t1-20-20261209-0030.log` (+ `.power`), `overnight-20261209-summary.txt`
- BenchKit results: `benchkit-src/BenchKit/results/2026-12-09_03-14-27` (A), `2026-12-09_07-01-45` (B)
- B: `strata-launch-own-20261209-0030.log`, speed trace `qwen4-strata-own-trace-20261209-0030.jsonl`
