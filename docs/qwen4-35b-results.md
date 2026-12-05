# Qwen4-35B-A3B UD-Q4_K_XL — results (2026-12-05)

Seed 1, 64k, stock balanced power. Baselines are seed-1 slices of earlier runs. Full write-up: [2026-12-05_benchmark_qwen4-35b-a3b.md](2026-12-05_benchmark_qwen4-35b-a3b.md).

| engine / arm | test | result |
|---|---|---|
| llama.cpp b12966-mix, MTP n3 | occupied probe (64k alloc) | 0.6k: PP 296 / TG **23.63** (draft 76/150) · 16.1k: PP 548 / TG **26.42** (draft 82/132) · 65.4k: PP 516 / TG **16.34** (draft 65/182) |
| llama.cpp b12966-mix, no MTP | occupied probe (64k alloc) | 0.6k: PP 329 / TG **22.45** · 16.1k: PP 581 / TG **21.89** · 65.4k: PP 554 / TG **18.59** |
| llama.cpp b12966-mix, MTP n3 | agent suite seed 1 | 8/8 done of 8 · 22013 tok · TG 18.6 t/s · 21 min (2.7/task) · ✓t1 ✓t2 ✓t3 ✓t4 ✓t5 ✓t6 ✓t7 ✓t8 |
| Strata PR #7790 | agent suite seed 1 | 8/8 done of 8 · 16107 tok · TG 35.6 t/s · 8 min (1.0/task) · ✓t1 ✓t2 ✓t3 ✓t4 ✓t5 ✓t6 ✓t7 ✓t8 |
| 20261204-2257-llamacpp-mtp1 | 3-prompt trace, t/s | code 14.1 / prose 17.3 / agent 16.4 · R1 17.1 · R1–R3 15.6 t/s (9 req) |
| 20261205-0134-strata-pr7790-mtp1 | 3-prompt trace, t/s | code 49.0 / prose 52.9 / agent 47.2 · R1 54.4 · R1–R3 46.0 t/s (9 req) |
| 20261205-0137-strata-pr7790-t1-res160 | 3-prompt trace, t/s | code 44.2 / prose 41.3 / agent 45.8 · R1 55.1 · R1–R3 37.3 t/s (9 req) |
| 20261205-0141-strata-pr7790-t2-res160-kvres20k | 3-prompt trace, t/s | code 42.2 / prose 42.6 / agent 42.2 · R1 55.8 · R1–R3 36.8 t/s (9 req) |
| 20261205-0145-strata-pr7790-t3-learned | 3-prompt trace, t/s | code 49.2 / prose 41.8 / agent 47.3 · R1 53.7 · R1–R3 39.9 t/s (9 req) |
| 20261205-0148-strata-pr7790-t4-spec3 | 3-prompt trace, t/s | code 38.6 / prose 39.3 / agent 41.3 · R1 49.9 · R1–R3 33.6 t/s (9 req) |
| 20261205-0153-strata-pr7790-t5-p5 | 3-prompt trace, t/s | code 55.1 / prose 50.9 / agent 48.0 · R1 56.0 · R1–R3 47.9 t/s (9 req) |
| **Strata PR #7790, tuned (T5 + learned profile)** | **PatchEval (pi, 20 tasks, podman)** | **17/20 · 4 h 41 m wall · 243 min agent · 37.9 t/s** (Qwen3.8 IQ3_S/IQ3_XXS 15/20 ~9 h; DeepSeek V4.1 Flash 17/20) |
| **baselines (earlier runs)** | | |
| Qwen3.8 GSQ IQ3_S · Strata 0.2.20 (Nov 24, clean boot, stock power) | 3-prompt trace, t/s | code 25.7 / prose 23.0 / agent 32.3 · R1 30.5 · R1–R3 24.1 t/s (9 req) |
| Qwen3.8 GSQ IQ3_XXS · llama.cpp mix-pr220 (Oct 27) | agent suite seed 1 | 8/8 · 24300 tok · TG 9.9 t/s · 45 min (5.6/task) |
| Qwen3.8 GSQ IQ3_S · Strata 0.2.11 (Nov 7) | agent suite seed 1 | 8/8 · 31781 tok · TG 24.7 t/s · 24 min (3.0/task) |
| Qwen3.8 GSQ IQ3_XXS · Strata 0.1.5x (Oct 30) | agent suite seed 1 | 8/8 · 30384 tok · TG 27.3 t/s · 21 min (2.7/task) |
| Qwen3.6-35B-A3B UD-Q4_K_XL · llama.cpp b11007-mix (Sep 17) | occupied probe, `--cpu-moe` | occ 16k: PP 286 / TG 24.53 · occ 65k: PP 230 / TG 20.20 |


## Update 2026-12-05 11:00: official Strata 0.2.26 / 0.2.27

Strata 0.2.26 (Dec 4) ships Qwen4-35B-A3B officially as a separate engine package `strata-q4-lite` 0.1.74 (its `strata`
binary runs the Unsloth UD GGUFs). 0.2.27 has no engine changes (app/installer fixes). PR #7790 was closed as superseded,
issue #7808 closed as a duplicate of #7773 (closed: "supported since v0.2.26").

A/B on this box, same learned profile, same MTP drafter, same tuned flags (`--vram-reserve-mib 160 --pool-affinity p-cores
--pool-workers 5`, 64k int8 KV), 3-prompt trace x 3 rounds (`qwen4-35b-official-ab2-20261205.txt`):

| engine | pack | MTP | t/s |
|---|---|---|---:|
| PR #7790 local build | PR pack (fused tensors) | spec 2 | 56.7 |
| official 0.1.74 (strata-q4-lite package) | official recipe: `qwen4_split_gguf.py` trunk view + `iq_pack --compat-bf16` | spec 2 | 55.2 |
| official 0.1.74 | same | spec 3 + spec-min-p 0.5 (official default) | 45.4 (throttle in round 3; ~52 before) |

The official engine refuses the PR pack ("this pack holds the tensor only in its GGUF form") - it needs the trunk view.
Speed is the same within noise. Agent suite on the official engine: 7/7 PASS before the run was stopped in t8 with the
laptop at CPU 100 C / GPU 210 MHz (4th back-to-back run) - its timings are not usable.
Files: engine `strata-official/q4lite-0.1.74/`, pack `~/.cache/lm-studio/packs/qwen4-35b-udq4kxl-official/` (trunk40.gguf 23 GB + pack),
tools from the `strata-main` worktree (origin/main = v0.2.27). The installed Strata (0.2.21) was not changed.


### How to run (official engine, from 2026-12-05)

`./qwen4-35b-strata-official-serve.sh` starts the official engine + v0.2.27 server on :8099 (tuned flags, 64k int8 KV,
MTP spec 2, learned profile) and leaves it running; `./qwen4-35b-strata-official-serve.sh stop` stops it. Model id
`qwen4-35b-a3b-udq4kxl-strata`. The PR #7790 build (`strata-src/build-q4`) and its pack are no longer used.


### Clean boot 2026-12-05 16:36 (after a crash/reboot; laptop screen only, no Chromium, no external monitors)

Official engine, same flags (`qwen4-35b-strata-official-serve.sh`), 3-prompt trace x 3 rounds: **66.7 t/s** (code 61-63,
prose 64-66, agent 72-77), 0 s at 400 MHz, CPU 79 C after the run. Same engine/flags earlier today after a long session with
3 external screens + Chromium: 55.2 t/s. Raw: `qwen4-35b-trace-20261205-cleanboot-official.jsonl`.
