# Looped Qwen4-35B-A3B on Strata: first look (2026-12-05)

*Box: RTX 4070 Laptop 8 GB + 125 GB RAM, warm session (not a fresh boot), ambient 27 C. Engine: official Strata Qwen4 engine
strata-q4-lite 0.1.74 (`strata` GGUF binary), Unsloth UD-Q4_K_XL, 64k context, KV int8, thinking effort high (server default).
This is a first look (one sample per test), not a PatchEval run.*

## 1. Summary

- **The tweet's adapter does not run here.** Jason Titus's `ckpt_best_alesha_v3.safetensors` stops the engine at load:
  `loop_adapter: missing tensor 'core_steps.0.mixer.delta_kappa'`. The author's runtimes are sushi (Apple Silicon), MLX and vLLM
  (benchmarks: vLLM FP8 base on one 80 GB H100); none of them fits an 8 GB card.
- **Strata has its own Qwen4 loop adapter, and it runs.** `Qwen4-35B-A3B-Loop.safetensors` (147 MB) is a different adapter from
  the tweet's, with the same idea (recurrent passes over layers 12..27).
- **It costs speed and shows no gain on our easy tests:** 2 passes = 40 t/s vs 66 t/s; reasoning probe 10/10 and agent suite 8/8 for both.
  The loop used 10-19% fewer tokens, but every run still took longer.
- **Verdict: keep the stock setup.** Only PatchEval (17/20 on the stock engine) is hard enough to show a gain; with the loop it would take
  an estimated 6-7 h instead of ~4.7 h.

## 2. The two adapters

| | Tweet / blog (Jason Titus) | Strata's own |
|---|---|---|
| file | `ckpt_best_alesha_v3.safetensors` 104.6 MB (bundles `loop/`, `sushi/`, `mlx/` ~23 MB) | `Qwen4-35B-A3B-Loop.safetensors` 147.4 MB, sha256 `072faae7...10b7f2` |
| source | HF `sliderforthewin/Looped-Qwen4-35B-A3B`, GitHub `jasontitus/loopedqwen` (MIT) | HF `strata-engine/Qwen4-35B-A3B-Strata` |
| format | `alesha-v3`, mode `gated_workspace`, 730 tensors (F32), T_max 3 | `strata_dual_coda_loop_v1`, 289 tensors (BF16), source `Qwen/Qwen4-35B-A3B-1202` |
| looped core | layers 12..27, workspace entry + 4 cross-pass mixers (L15/19/23/27); the LoRAs are zero at the chosen step 40 | layers 12..27, 16 mixers, per-pass core LoRAs (r 128), two coda LoRA sets (universal / compact) |
| passes | T=2 or 3 (headline numbers at T=3) | T=2 (Strata app default), engine allows 2..3 |
| LoopCD | off at T=3 headline (omega 0), 0.15 variant | on during thinking (`cd_omega=1.0 cd_thinking=1`), bypassed when Effort is Off |
| claimed result | LiveCodeBench v6 48.3 -> 66.7%, AIME24 86.7 -> 93.3%, 8-suite macro +5.7 pp (vLLM, n = 30-164) | app text: "slower, but higher quality with much less thinking"; no numbers |
| here | **does not load** (missing `core_steps.0.mixer.delta_kappa`) | **runs**, VRAM 7.69 GB (T=2) / 7.72 GB (T=3) vs 7.62 GB |

The engine's `gated_workspace` loader is the Qwen3.8 alesha format (Looped Qwen3.8-Flash-Next); it does not read the Qwen4 v3 checkpoint.
Strata's app marks the loop "opt-in", turns MTP off with it for the UD-Q4_K_XL build, and runs one request at a time while it is on.

## 3. Speed (3-prompt trace)

`strata-throttle-trace.py` (code / prose / long agent prompt, 700 tokens, seed 7, 3 rounds). Only samples with 0 s at 400 MHz count; later
arms ran warm (CPU ~64-65 C idle between arms) and some samples hit the firmware throttle.

| setup | t/s (clean samples) | samples hit by 400 MHz |
|---|---:|---:|
| baseline (MTP, spec 2) | **66** (60.5-73.3) | 0/9 |
| loop T=2 + MTP | **40** (36.5-45.0) | 0/9 |
| loop T=2, no MTP | 32 (30.6-36.3) | 2/9 |
| loop T=3 + MTP | 33 (31.0-34.1) | 5/9 |
| loop T=3, no MTP | 26 (24.0-28.6) | 4/9 |

The engine clamps the lookup window to 8 under the loop (`--lookup-max-t 12 is clamped to 8`). MTP still pays off with the loop on
(+25% at T=2), unlike Strata's app default (MTP off with Loop).

## 4. Quality, initial (one sample each)

### Reasoning probe (`qwen4-reason-probe.py`: 10 exact-answer math / code-reading problems, answers computed in Python, 24k max tokens)

| # | problem | base tok | base s | loop T=2 tok | loop s |
|---|---|---:|---:|---:|---:|
| 1 | 1..10000 divisible by 3 or 5, not 7 | 935 | 14 | 827 | 18 |
| 2 | 3^2026 + 5^2026 mod 1000 | 1,577 | 24 | 2,185 | 50 |
| 3 | lattice paths to (8,8) with y <= x+2 | 1,010 | 17 | 2,244 | 103 |
| 4 | n^2 - 19n + 99 a square | 893 | 14 | 1,155 | 31 |
| 5 | 7-digit strings with digit sum 20 | 1,277 | 22 | 1,048 | 26 |
| 6 | smallest n with >= 2026 trailing zeros of n! | 1,533 | 58 | 1,120 | 43 |
| 7 | 10 balls in 4 boxes, max 4 each | 727 | 29 | 1,720 | 82 |
| 8 | coprime pairs <= 100 with 7 \| a+b | 19,047 | 435 | 19,148 | 645 |
| 9 | digit sum of 2^100 | 6,933 | 193 | 1,050 | 50 |
| 10 | trace a Python lambda loop | 664 | 11 | 712 | 16 |
| | **total** | **34,596 (10/10)** | **13.6 min** | **31,209 (10/10)** | **17.7 min** |

### Agent suite (`llama-agent-eval.py`, 8 tasks, seed 1, tool calls)

| task | base tok | base s | loop T=2 tok | loop s |
|---|---:|---:|---:|---:|
| t1-bugfix-stats | 724 | 15 | 656 | 18 |
| t2-slugify | 2,039 | 38 | 1,298 | 36 |
| t3-refactor | 730 | 15 | 749 | 43 |
| t4-logparse | 702 | 75 | 654 | 66 |
| t5-config | 384 | 9 | 301 | 11 |
| t6-lru | 1,830 | 35 | 1,773 | 83 |
| t7-calc | 4,287 | 155 | 5,142 | 185 |
| t8-scheduler | 8,454 | 220 | 5,010 | 181 |
| **total** | **19,150 (8/8)** | **9.4 min** | **15,583 (8/8)** | **10.4 min** |

Reading: both tests are at the ceiling, so they cannot show an accuracy gain. Token savings are uneven: large on some
items (p9 -85%, t8 -41%), but p1-p7 together use 30% more. Times in the quality runs are partly affected by heat (both arms).

## 5. How to run it

```sh
L=~/.cache/lm-studio/packs/qwen4-loop
LOOP=$L/strata/Qwen4-35B-A3B-Loop.safetensors LOOP_PASSES=2 ./qwen4-35b-strata-official-serve.sh   # Strata loop, T=2, MTP on
NOMTP=1 ...                       # drafter off (keeps --spec 2: the IQ pack needs it)
LOOP_CODA=none LOOP_CD_OMEGA=F    # for non-Strata files / LoopCD weight
./qwen4-35b-strata-official-serve.sh                                                                # stock (unchanged default)
ARMS="base loop2" ./qwen4-loop-speed-ab.sh      # speed A/B;  ./qwen4-loop-quality-ab.sh  # probe + agent suite per arm
```

## 6. Files

- Scripts: `qwen4-loop-speed-ab.sh`, `qwen4-loop-quality-ab.sh`, `qwen4-reason-probe.py`; serve script changed (backup `.pre-loop.bak`).
- Logs: `qwen4-loop-speed-ab-20261205-2048.txt`, `qwen4-loop-speed-ab-loop3mtp-20261205-2106.txt`, `qwen4-loop-quality-ab-20261205-2112.txt`,
  traces `qwen4-loop-trace-*.jsonl`, probe `qwen4-reason-probe-{base,loop2}.jsonl`, agent `llama-agent-eval-qwen4-loopab-{base,loop2}.{log,jsonl}`,
  author load failure `strata-serve-qwen4-35b-official-loop3-20261205-2205.log`.
- Adapters: `~/.cache/lm-studio/packs/qwen4-loop/{strata,author}/` (250 MB).

## 7. Open

- Optional: PatchEval with the loop at T=2 (~6-7 h, more 1800 s timeouts expected), only after the planned stock-engine PatchEval.
- Re-check the tweet's adapter when Strata reads `alesha-v3` Qwen4 checkpoints (watch for `Looped-Qwen4` in Strata release notes).
