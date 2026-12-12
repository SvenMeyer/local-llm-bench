# Qwen4-35B-A3B: official MTP update (Dec 7) on Strata - 2026-12-08

**Source:** Qwen updated the MTP weights (Qwen/Qwen4-35B-A3B commit e45bb95); Unsloth published a graft script
(`unsloth/Qwen4-35B-A3B-GGUF`, `MTP/graft_mtp.py`, discussion #66) that replaces only the MTP block `blk.40` in shard 1.
Unsloth's numbers (llama.cpp, B200, greedy, 3 drafts): acceptance per draft position 0.87/0.49/0.16 -> 0.85/0.68/0.54,
mean accepted length 2.51 -> 3.07, +15-20% t/s.

**Box:** XPS 15 9530, RTX 4070 Laptop 8 GB, balanced profile, room 23.5 C (27.5 C the day before), clean boot.
**Engine:** official Strata q4lite 0.1.74 + v0.2.27 server, UD-Q4_K_XL, 64k int8 KV, learned expert profile,
`--vram-reserve-mib 160 --pool-affinity p-cores --pool-workers 5`, thinking at the template default (high).


**GPU unlock:** every run on 2026-12-08 was on the "Manjaro (gpu-unlock)" boot, kernel 6.18.63-3-MANJARO (`gpu_unlock.targets=0000:01:00.0`, module loaded since the 12:05 boot). It raises FP16 tensor throughput (measured 26.5 -> 34.3 TFLOPS, +30%, on 2026-11-09; power-limited), but it gave no measurable Strata gain then (quantized model, experts on the CPU). Compare against runs on the same boot type.

## Install

1. Backup: `cp --reflink` of shard 1 to `...-00001-of-00002.gguf.pre-mtp-20261207` (btrfs, costs only the 0.59 GB that changed).
2. Graft: `/usr/bin/python -P -E qwen4-mtp-graft-20261208/graft_mtp.py <shard 1>` -> "MTP updated (0.59 GB written),
   sha256 df7f699d..." (script checks old file = previous release and result = current release, byte for byte).
   `-I` fails here: huggingface_hub is only in the user site-packages.
3. Strata does not read `blk.40` from the GGUF (the trunk view `trunk40.gguf` has no blk.40); it reads a drafter runtime
   folder, so two new ones were built from the grafted shard:
   - `packs/qwen4-35b-udq4kxl-mtp-rt-dec7`: same packer as before (`strata-src/terminal/tools/mtp_rt_q4.py`), experts re-quantized Q5_K -> Q2_0, 367 MiB VRAM
   - `packs/qwen4-35b-udq4kxl-mtp-rt-dec7-native`: Strata's own recipe (`strata-main/terminal/tools/qwen4_mtp_rt.py --experts native`
     + `terminal/data/draft_vocab.bin`), experts stay Q5_K, 679 MiB VRAM
   The old folder `packs/qwen4-35b-udq4kxl-mtp-rt` (pre-update, Q2_0) is kept.

## Speed A/B (`qwen4-mtp-dec7-ab.sh`, unattended)

3-prompt trace (code / prose / agent, 700 tokens each) x 2 rounds x 2 passes (second pass in reverse order), per-second
GPU/CPU samples, draft acceptance from the engine log. Requests with any CPU-400 MHz or GPU-brake second are excluded (none were).

**Round 2 (valid, `qwen4-mtp-dec7-ab-20261208-1310.txt`)**: discarded warm-up arm first, every arm started at SEN6 <= 58 C;
all arms at 34.2-34.8 W GPU, 100% GPU util, ~5.9 engine CPU cores.

| drafter | window | t/s mean | p1 / p2 | code | prose | agent | MTP accepted | vs old |
|---|---|---:|---|---:|---:|---:|---:|---:|
| old (pre-update, Q2_0) | 2 | 55.4 | 57.9 / 52.7 | 53.7 | 54.5 | 58.2 | 66.6% | - |
| new, native Q5_K | 2 | 60.3 | 58.3 / 60.8 | 57.1 | 57.1 | 66.6 | 69.4% | +9% |
| new, native Q5_K | 3 | 59.1 | 58.9 / 58.6 | 57.3 | 60.6 | 59.3 | 55.5% | +7% |
| new, native Q5_K | 4 | 57.8 | 57.8 / 57.2 | 54.4 | 58.6 | 60.5 | 47.4% | +4% |
| new, native Q5_K | 3 + min-p 0.5 | 61.0 | 62.9 / 58.6 | 58.6 | 61.1 | 63.2 | 69.9% | +10% |
| **new, native Q5_K** | **4 + min-p 0.5** | **62.1** | 60.2 / 63.4 | 60.4 | 60.3 | 65.6 | 64.8% | **+12%** |
| new, Q2_0 experts | 3 + min-p 0.5 | 56.1 | 56.2 / 55.8 | 53.1 | 56.2 | 59.1 | 71.5% | +1% |

**Round 1 (`qwen4-mtp-dec7-ab-20261208-1219.txt`)**: its "winner" (old drafter, window 2, 62.6) is an artefact. The first two arms
ran in Dynamic Boost's start-up window (44 W, memory clock 7.0 GHz); from minute ~4.5 on the GPU sat at ~34.5 W / 5.6-5.9 GHz.
At equal power: old w2 57.0 (pass 2), new Q2_0 w2 56.3, new Q2_0 w3 54.8, new Q2_0 w4 52.9, new Q2_0 w3+min-p 57.2,
new Q2_0 w4+min-p 54.6, new Q2_0 w3 + STRATA_SPEC_COST=1 56.3, new native w3 59.7, old w3 51.0.

Findings:
- **The update pays only with native experts.** Re-quantizing the drafter's experts to Q2_0 (our Dec-5 packer) cancels it: +0-1%.
  With native Q5_K experts: +7-12%, despite 312 MiB more drafter VRAM (taken from the expert cache).
- **`--spec-min-p 0.5` matters for windows >= 3**: without it acceptance drops to 47-56% and the gain shrinks.
  Window 3 and window 4 with min-p 0.5 tie within noise (61.0 vs 62.1, passes overlap); window 4 won both median and mean.
- `STRATA_SPEC_COST=1` gave nothing on this card (56.3 vs 57.2 without).
- Gain is smaller than Unsloth's +15-20%: sampled decoding (template default temperature, not greedy) and a CPU-bound
  MoE path at a 35 W GPU leave less to win per accepted draft.
- Temp-0 output is not bit-stable on this engine across starts even with the same settings (old w2: two different hashes),
  so the text-hash probe says nothing about the drafter; quality is checked with the agent suite.

## Agent suite (8 tasks, seed 1)

| config | pass | time | avg tg | drafts accepted | brake signature in power log |
|---|---|---:|---:|---:|---:|
| old drafter, window 2 (13:00) | 8/8 | 6.0 min | 54.5 | 77% | 6/63 samples |
| new native, window 4 + min-p 0.5 (13:51) | 8/8 | 6.5 min | 53.7 | 74% | 27/80 samples (16/40 in t7/t8) |

Both pass everything. On t1-t6 (mostly unbraked) the new drafter decodes 69-82 t/s vs 60-71; t7/t8 ran with the SEN6
firmware brake (CPU at 400 MHz) for ~40% of their samples vs ~13% for the baseline, so the whole-suite average reflects the brake, not the drafter.
t8 took a longer path (13 turns, 10.5k tokens vs 10 turns, 7.7k) - sampling, not a failure.

## Thermal notes

- Dynamic Boost: GPU starts at ~44 W / 7.0 GHz memory clock and falls to ~34.5 W / 5.6-6.2 GHz after ~4.5 min of load,
  even in a 23.5 C room. Compare arms only after that (the script's `WARMUP=1`).
- The SEN6 firmware brake (all cores 400 MHz, starts at 65 C, ends at 61 C) did not fire during the trace arms (SEN6 peaked
  at 59-62 C with short pauses between arms) but did during the 6-min agent suites and an un-paused warm-up.
  The A/B script now waits for SEN6 <= 58 C before every arm.

## Now the default

`qwen4-35b-strata-official-serve.sh` (and `./serve.sh qwen4-35b-a3b`) starts with
`--mtp packs/qwen4-35b-udq4kxl-mtp-rt-dec7-native --spec 4 --spec-min-p 0.5` (checked: smoke 391, "MTP windows up to 4 tokens").
Overrides: `MTPRT=<dir>`, `SPEC=<n>`, `EXTRA="<engine flags>"` (`EXTRA=""` drops the min-p), `SPEC_COST=1`.
Old setup: `MTPRT=~/.cache/lm-studio/packs/qwen4-35b-udq4kxl-mtp-rt SPEC=2 EXTRA="" ./qwen4-35b-strata-official-serve.sh`.

The grafted shard also gives llama.cpp / Unsloth Studio the new built-in MTP (Unsloth suggests `--spec-draft-n-max` 2-3);
not measured here (Strata is the arm we tune).

## Open

- PatchEval (20 tasks, ~4.7 h at high) with the new drafter: speed and score on long agent contexts (17/20 with the old drafter).
- Newer Strata engine packages (0.1.75/0.1.76) exist; not tested here.

## Files

`qwen4-mtp-dec7-ab.sh` (A/B), `qwen4-mtp-dec7-ab-20261208-1219.{txt,d}` (round 1), `qwen4-mtp-dec7-ab-20261208-1310.{txt,d}` (round 2),
`llama-agent-eval-qwen4-35b-official0174-mtpdec7-*` (agent suites), `qwen4-mtp-graft-20261208/` (graft script + log),
`qwen4-35b-udq4kxl-strata-mtp-dec7*.log` (pack logs).
