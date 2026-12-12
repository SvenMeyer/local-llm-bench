# Strata upgrade to engine 0.1.76 / Terminal 0.1.76 + settings review (Qwen4-35B-A3B) - 2026-12-08

**Box:** XPS 15 9530, RTX 4070 Laptop 8 GB, balanced, room 23.5 C. Model UD-Q4_K_XL (shard 1 with the Dec-7 MTP graft), 64k int8 KV,
learned expert profile, drafter `mtp-rt-dec7-native` (`--spec 4 --spec-min-p 0.5`, see 2026-12-08_benchmark_qwen4-mtp-dec7.md).


**GPU unlock:** every run on 2026-12-08 was on the "Manjaro (gpu-unlock)" boot, kernel 6.18.63-3-MANJARO (`gpu_unlock.targets=0000:01:00.0`, module loaded since the 12:05 boot). It raises FP16 tensor throughput (measured 26.5 -> 34.3 TFLOPS, +30%, on 2026-11-09; power-limited), but it gave no measurable Strata gain then (quantized model, experts on the CPU). Compare against runs on the same boot type.

## What "latest" means on Linux NVIDIA

- The v0.2.28 release notes (Dec 5) name only a Mac engine; Linux NVIDIA stayed on `strata-q4-lite` 0.1.74 there.
- Its assets were updated afterwards: Control/Terminal **0.1.76** (install-manifest, Dec 7 19:21) and Qwen4 engines **0.1.75.1** (Dec 5)
  and **0.1.76** (Dec 7 19:17, cuda12/cuda13). Release assets are mutable - check `gh release view vX --json assets`, not the notes.
- Installed: Terminal 0.1.76 via the release's `install.sh` (`strata --version` = 0.2.28, build 0.1.76; 0.1.52 kept),
  engine `strata-official/q4lite-0.1.76/` (cuda13, sha256 checked; 0.1.74 kept). No new pack needed: 0.1.76 runs our trunk view + pack.
- Strata's own route (`strata launch` / Unsloth Studio's managed Strata) refuses our local files ("not a model size Strata knows",
  also via `--gguf-dir`) and wants its own 40.8 GB copy - postponed (bandwidth: only after 01:30, capped at 40 Mbit/s).
  Its plan for this card: MTP sidecar on, `--tune skip`; Control writes `--spec 4 --spec-min-p 0.5` for UD builds, same as ours.

## Settings review (`qwen4-strata-ab.sh`, arms `qwen4-strata-ab-arms-20261208.txt`, `qwen4-strata-ab-20261208-1450.txt`)

Candidates from Strata's own tuner list (`strata_control/tune_knobs.py`, `tuning.py`) plus the 0.1.76 NVIDIA opt-in.
3-prompt trace x 2 rounds x 2 passes (second reversed), every arm started at SEN6 <= 58 C, all at ~34.5 W except the first arm of pass 1
(base74old p1: 41 W / 7.0 GHz memory - Dynamic Boost outlasted the one-arm warm-up; excluded). t/s = decode, per pass:

| arm | engine | change vs our config | t/s p1 / p2 | mean |
|---|---|---|---|---:|
| base74old | 0.1.74 + v0.2.27 server | - (production this morning) | (boost) / 62.7 | 62.7 |
| e74 | 0.1.74 + 0.1.76 server | - | 63.0 / 65.7 | 64.4 |
| e76 | 0.1.76 | - | 61.9 / 62.2 | 62.1 |
| e76-kvgrow | 0.1.76 | `--kv-grow` | 64.2 / 63.7 | 64.0 |
| e76-adapt09 | 0.1.76 | `--adapt-decay 0.9` | 61.8 / 63.2 | 62.5 |
| e76-r100 | 0.1.76 | `--vram-reserve-mib 100` (160) | 60.5 / 62.9 | 61.7 |
| e76-hostlast | 0.1.76 | `--host-core last` | 63.9 / 59.3 | 61.6 |
| e76-nv8211 | 0.1.76 | `STRATA_NV8211=1` | 59.9 / 63.1 | 61.5 |
| e76-w4 / w6 | 0.1.76 | `--pool-workers` 4 / 6 (5) | 62.2 / 60.4, 61.5 / 60.9 | 61.3, 61.2 |
| e76-s3 | 0.1.76 | `--spec 3` | 60.4 / 61.8 | 61.1 |
| e76-mp07 | 0.1.76 | `--spec-min-p 0.7` (0.5) | 61.2 / 60.8 | 61.0 |
| e76-pcie0 / pcie02 | 0.1.76 | `--pcie-frac` 0 / 0.2 (engine default) | 59.5 / 60.9, 58.9 / 58.8 | 60.2, 58.9 |

Pass-to-pass noise is about +-2 t/s. Findings: the 0.1.76 engine is not faster than 0.1.74 on this card (sm_89; its NVIDIA work targets
sm_120 / Blackwell and V100, and `STRATA_NV8211` gives nothing here); our 2026-12-05 tuning (reserve 160, 5 P-core workers) still holds;
a lower `--pcie-frac` costs 3-5%; only `--kv-grow` looked like a gain (+3%), so the final round tests it on both engines.

## Final round (`qwen4-strata-ab-arms-20261208-final.txt`, `qwen4-strata-ab-20261208-1554.txt`)

Two discarded warm-up arms, 3 passes x 2 rounds, all arms at 34.1-34.7 W, no braked requests:

| arm | t/s p1 / p2 / p3 | mean | MTP accepted |
|---|---|---:|---:|
| 0.1.74 | 57.9 / 61.5 / 61.7 | 60.7 | 63.1% |
| 0.1.76 | 61.0 / 60.5 / 60.4 | 61.1 | 63.0% |
| 0.1.74 + `--kv-grow` | 64.1 / 62.6 / 62.3 | 63.4 | 65.4% |
| **0.1.76 + `--kv-grow`** | 64.1 / 63.2 / 62.4 | **63.7** | 66.1% |

Engines tie; `--kv-grow` is +4% on both, in every pass. It hands the KV memory the requests do not reach yet to the expert cache
(the trace prompts are 0.1-4k tokens of a 64k context), so the gain shrinks as a conversation grows; Strata's tuner lists it as
"exact" (same answers).

Agent suite (8 tasks, seed 1), all 8/8:

| config | agent time | avg tg | tokens | brake samples |
|---|---:|---:|---:|---:|
| 0.1.74 (16:35) | 5.2 min | 62.3 | 13.2k | 8/49 |
| 0.1.74 + kv-grow (16:26) | 6.8 min | 60.9 | 22.4k | 14/88 |
| 0.1.76 + kv-grow (16:40) | 6.6 min | ~62 | 20.5k | 16/75 |

Per-task decode is the same within noise (t1-t6 72-85 t/s in all three); the time differences come from t8 taking different paths
(5 / 10 / 7 turns, 4.9k / 12.3k / 10.5k tokens) under sampling, not from the settings.

## `--kv-grow` rejected: it breaks long contexts on 8 GB (found 18:19)

*Full investigation and handover: [2026-12-09_strata-kv-grow-investigation.md](2026-12-09_strata-kv-grow-investigation.md).*

A stress test (one conversation growing in ~10k-token steps, `kvgrow_stress.py`) with `--kv-grow`: fine at 10k/21k/31k, then HTTP 400 at
~42k - engine log: "the elastic K/V could not map 4 chunks (the driver has no VRAM left)" / "native ERR the K/V cannot grow to this prompt:
no VRAM is left". The expert cache is at its floor, so the KV cannot grow past ~32k cells. Without `--kv-grow` (the whole 64k KV reserved at
start) the same test runs to 63,125 prompt tokens. The PatchEval run below hit the same refusal (17:24:54, ~32k tokens) in json-repair-207.
Related upstream reports (different builds, same elastic-KV area): #8135, #8666.

## Now the default

`qwen4-35b-strata-official-serve.sh` / `./serve.sh qwen4-35b-a3b`: engine **0.1.76**, Terminal **0.1.76** server, drafter
`mtp-rt-dec7-native`, `--spec 4 --spec-min-p 0.5` (no `--kv-grow`), tuned flags unchanged (`--vram-reserve-mib 160 --pool-affinity p-cores
--pool-workers 5`), 64k int8 KV. Stress-tested to 63k tokens. Back to this morning's setup:
`EXE=strata-official/q4lite-0.1.74/strata SRV=strata-main/terminal TPY=~/.local/share/strata/terminal/0.1.52/python/bin/python3.12 EXTRA="--spec-min-p 0.5"`.
Overrides for tests: `EXE SRV TPY MTPRT SPEC EXTRA ENGINE_ENV SPEC_COST LOG`; a flag in EXTRA replaces its tuned default.

Speed summary for the day (steady 35 W GPU state, short-prompt trace): old drafter on 0.1.74 55.4 t/s -> new native drafter 62.1 (+12%)
-> 0.1.76 61.1 (ties; 63.7 with kv-grow on short prompts only, rejected). Cool-box / Dynamic Boost starts read ~70-78 t/s for the first ~4 min.

## PatchEval tasks 1-6 at high (0.1.76 + new drafter + --kv-grow, 16:49-17:31, `benchkit-patcheval-qwen4-official0176-kvgrow-mtpdec7-high-pi18-t1-6.log`)

| task | today (0.1.76 + new drafter + kv-grow) | Dec 7 (0.1.74, old drafter) |
|---|---|---|
| sqlit-246 | PASS 127 s, 58 tok/s | PASS 160 s, 52 tok/s |
| sqlit-260 | FAIL 158 s | FAIL 690 s |
| narwhals-3864 | FAIL 238 s | FAIL 935 s |
| city2graph-121 | PASS 414 s, 58 tok/s | PASS 607 s, 50 tok/s |
| json-repair-207 | FAIL 370 s (request refused: K/V cannot grow) | PASS 1639 s (near the 1800 s limit) |
| json-repair-191 | PASS 269 s | PASS 385 s |
| **total** | **3/6, 42 min, 54.1 tok/s** | 4/6, 93 min, 44.3 tok/s (Dec 5: 5/6, 74 min) |

Stream speed +22% and wall time -55%. **The json-repair-207 FAIL is not a model result:** at 17:24:54 the engine refused the request with
"the K/V cannot grow: no VRAM is left" (`--kv-grow`, ~32k tokens). Without that the slice reads 3/5 decided + 1 broken; the full 20-task
run tonight (without `--kv-grow`) is the real check.

## Strata 0.2.29 (engine 0.1.77, Control 0.1.77) and DFlash2 - 2026-12-08 evening

Released 2026-12-08 07:29 (UTC+11): Qwen's new MTP for all builds, opt-in DFlash2 drafting for Qwen4 (RadixArk/Qwen4-35B-A3B-Dflash2), app/terminal fixes.
Installed (engine + Terminal, 0.8 GB), DFlash2 drafter fetched (0.79 GB -> 0.22 GB pack), Strata's own UD-Q4_K_XL setup prepared on our hard-linked
shards (+ mmproj 0.9 GB) - all downloads done by 19:53. Strata's setup chose **MTP off** on this card. A/B (`qwen4-strata-ab-arms-20261208-e77.txt`,
`qwen4-strata-ab-20261208-1955.txt`, 2 discarded warm-ups, 2 passes, all at ~34.5 W, no braked requests):

| arm | t/s p1 / p2 | mean | drafts accepted |
|---|---|---:|---:|
| **0.1.77 + DFlash2** (`--spec 6 --draft-conf 0.35 --draft-tap block-input`, 399 MiB, 1321 expert slots) | 69.3 / 68.4 | **69.4** | 66% |
| 0.1.77 + our MTP drafter (`--spec 4 --spec-min-p 0.5`, 679 MiB, 1173 slots) | 63.8 / 59.9 | 62.3 | 65% |
| 0.1.76 + our MTP drafter | 61.6 / 63.3 | 63.0 | 66% |
| 0.1.77, no drafter (= Strata's stock setup on this card) | 47.5 / 46.1 | 47.1 | (lookup only) 57% |

DFlash2: +11% over our MTP drafter, +47% over no drafter; 63k stress test passes; agent suite 8/8 (t5/t6 ran under the SEN6 brake).
**DFlash2 is the new default** (engine/server 0.1.77). Overnight: PatchEval 20 at high on it, then on Strata's stock setup
(`2026-12-09_handover_overnight-patcheval.md`, `overnight-20261209.sh`).

The `--kv-grow` fix found today: with `--prefill 4096` the loan shrinks (754 vs 1281 slots), the K/V reaches 64k (stress passes) and prompt reading
is unchanged, but short-prompt decode ties the default (62.8 vs 62.9), so it is not adopted; root cause and fixes posted on #8750.

## Open

- PatchEval (20 tasks, ~4.7 h at high) on the new default: the real test for long contexts (17/20 with this morning's 0.1.74 + old drafter).
- Strata's own managed setup (its own 40.8 GB copy + draft layer, `strata launch` / `strata tune auto`) as a reference arm:
  download only after 01:30 and capped at 40 Mbit/s (e.g. `trickle`/`--limit-rate 5M`), then compare with ours.

## Files

`qwen4-strata-ab.sh` (table-driven A/B: engine, drafter, window, flags, env; WARMUP=N, SEN6 guard, agent suite), arms tables
`qwen4-strata-ab-arms-20261208*.txt`, results `qwen4-strata-ab-20261208-1450.{txt,d}` and `-1554.{txt,d}`, agent logs
`llama-agent-eval-qwen4-strata-ab-*`, installer copy `strata-0.2.28-install/`, engine `strata-official/q4lite-0.1.76/`.
