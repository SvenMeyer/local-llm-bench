# Qwen4-35B-A3B (Unsloth UD-Q4_K_XL) on this laptop: llama.cpp vs Strata PR #7790

**Date:** 2026-12-05 (night run, ~00:43–06:53)
**Box:** XPS 15 9530, i7-13700H, RTX 4070 Laptop 8 GB, 125 GB RAM, stock `balanced` power (no 48.4 W preset; firmware SEN6 brake active)
**Model:** `unsloth/Qwen4-35B-A3B-GGUF` UD-Q4_K_XL, 36.2 GB (2 shards, sha256-verified), arch `qwen4exp`, 35 B / 3 B active, 20 B n-gram table, MTP head in-file

## Verdict

**Strata (PR #7790 build) is the engine for this model: ~3x llama.cpp on decode, 2.5x on the agent suite, same pass rate.**
On PatchEval (pi, 20 real bug fixes) Qwen4-35B on Strata scored **17/20 in 4 h 41 min** - tying hosted DeepSeek V4.1 Flash (17/20)
and beating both Qwen3.8-Flash-Next quants (15/20, ~9 h) at about **half their time per task**. It is the strongest local result so far.

Caveat: Strata support is an **unmerged draft PR** (#7790, branch `pr-7790` @ `5d363a6ed`), built locally; official support is pending (issue #7808).

## Results

### Agent suite (`llama-agent-eval.py`, 8 tasks, seed 1, 64k, no pi)

| engine / arm | pass | tokens | TG | wall | per task |
|---|---:|---:|---:|---:|---:|
| **Strata PR #7790**, MTP window 2, neutral profile | **8/8** | 16,107 | **35.6 t/s** (54-66 on t1-t6) | **8.5 min** | **1.0 min** |
| llama.cpp Unsloth `b12966-mix`, `--cpu-moe`, MTP n3 | 8/8 | 22,013 | 18.6 t/s | 21.4 min | 2.7 min |
| *Qwen3.8 IQ3_XXS, Strata 0.1.5x (Oct 30, seed 1)* | 8/8 | 30,384 | 27.3 t/s | 21 min | 2.7 min |
| *Qwen3.8 IQ3_S, Strata 0.2.11 (Nov 7, seed 1)* | 8/8 | 31,781 | 24.7 t/s | 24 min | 3.0 min |
| *Qwen3.8 IQ3_XXS, llama.cpp mix-pr220 (Oct 27, seed 1)* | 8/8 | 24,300 | 9.9 t/s | 45 min | 5.6 min |

MTP draft acceptance: Strata 67-80 %, llama.cpp 48-61 %. Qwen4 needs ~half Qwen3.8's tokens for the same tasks.

### 3-prompt trace (`strata-throttle-trace.py`, code / prose / long agent prompt, 700 tok, 3 rounds)

| engine / arm | R1 | R1-R2 (unbraked) | R1-R3 overall | braked s |
|---|---:|---:|---:|---:|
| llama.cpp `--cpu-moe`, MTP n3 | 17.1 | 16.8 | 15.6 | 37 |
| Strata baseline (reserve 480, neutral profile) | 54.4 | 54.0 | 46.0 | 24 |
| Strata T1 `--vram-reserve-mib 160` | 55.1 | 53.7 | 37.3 | 70 |
| Strata T2 T1 + `--kv-resident 20480` (hit rate 73 %) | 55.8 | 51.7 | 36.8 | 77 |
| Strata T3 T1 + learned expert profile | 53.7 | 54.6 | 39.9 | 56 |
| Strata T4 T1 + MTP window 3 | 49.9 | 49.3 | 33.6 | 84 |
| **Strata T5 T1 + `--pool-affinity p-cores --pool-workers 5`** | **56.0** | **56.0** | **47.9** | **27** |
| *Qwen3.8 IQ3_S, Strata 0.2.20 (Nov 24 clean boot, stock)* | 30.5 | - | 24.1 | - |

Unbraked decode sits near the GPU's ceiling (~54-56 t/s); knobs move it ±2 %. The firmware SEN6 brake (400 MHz, PCIe Gen 1)
engages after ~5 min of full load and costs 50-60 % while active. **P-core-only expert workers** lower CPU power and delay it - the one
no-root lever that helped. Each arm's comparison is on R1-R2 because later arms inherited more heat.

### Occupied-context probe, llama.cpp (`llama-bench-occupied-ctx.py`, 64k alloc)

| arm | 0.6k PP / TG | 16k PP / TG | 64k PP / TG |
|---|---|---|---|
| MTP n3 | 296 / 23.6 | 548 / 26.4 | 516 / 16.3 |
| no MTP | 329 / 22.5 | 581 / 21.9 | 554 / 18.6 |
| *Qwen3.6-35B UD-Q4_K_XL, Sep 17, no MTP* | - | 286 / 24.5 | 230 / 20.2 |

MTP: +5 % at 0.6k, +21 % at 16k, -12 % at 64k. Prefill ~2x Qwen3.6-35B.

### PatchEval (BenchKit pilot-20-local1, pi 0.84.2, 30 min/task, 16k output cap, podman sandbox)

Strata settings: T5 + learned profile (`--vram-reserve-mib 160 --pool-affinity p-cores --pool-workers 5`, MTP window 2, 64k int8 KV).
Result folder `benchkit-src/BenchKit/results/2026-12-05_06-52-40`; log `benchkit-patcheval-qwen4-35b-strata-pr7790.log`.

| arm | score | agent time | wall | decode |
|---|---:|---:|---:|---:|
| **Qwen4-35B UD-Q4_K_XL, Strata PR #7790** | **17/20** | **243 min** (12.2 min/task) | 4 h 41 m | 37.9 t/s |
| DeepSeek V4.1 Flash (hosted, OpenRouter) | 17/20 | 60 min | 1.5 h | - |
| Qwen3.8 GSQ IQ3_S, Strata | 15/20 | 489 min | ~9 h | ~20 t/s |
| Qwen3.8 GSQ IQ3_XXS, Strata | 15/20 | 512 min | ~9 h | ~20 t/s |

| # | task | **Qwen4-35B Strata** | Qwen3.8 IQ3_S | Qwen3.8 IQ3_XXS | DeepSeek V4.1 Flash |
|---|---|---|---|---|---|
| 1 | sqlit-246 | **PASS 3.8m · 53 t/s** | PASS 17m | PASS 30m | PASS 2m |
| 2 | sqlit-260 | **PASS 7.6m · 46 t/s** | FAIL 24m | PASS 30m | FAIL 3m |
| 3 | narwhals-3864 | **TIMEOUT 30.4m · 34 t/s** | LENGTH_EXCEEDED 30m | TIMEOUT 30m | PASS 5m |
| 4 | city2graph-121 | **PASS 8.4m · 47 t/s** | PASS 30m | FAIL 1m | PASS 3m |
| 5 | json-repair-207 | **PASS 26.9m · 37 t/s** | LENGTH_EXCEEDED 30m | LENGTH_EXCEEDED 30m | PASS 5m |
| 6 | json-repair-191 | **PASS 9.6m · 37 t/s** | TIMEOUT 30m | PASS 30m | PASS 4m |
| 7 | json-repair-205 | **PASS 16.9m · 39 t/s** | PASS 30m | PASS 30m | PASS 2m |
| 8 | click-3572 | **PASS 4.1m · 39 t/s** | PASS 19m | PASS 30m | PASS 2m |
| 9 | click-3360 | **PASS 1.6m · 48 t/s** | PASS 5m | PASS 5m | PASS 1m |
| 10 | click-2790 | **PASS 4.1m · 45 t/s** | PASS 8m | PASS 10m | PASS 1m |
| 11 | pypdf-3982 | **PASS 21.6m · 37 t/s** | PASS 30m | PASS 30m | PASS 6m |
| 12 | pypdf-3878 | **PASS 18.9m · 38 t/s** | PASS 30m | TIMEOUT 30m | PASS 2m |
| 13 | pypdf-3587 | **PASS 21.1m · 40 t/s** | PASS 23m | PASS 24m | PASS 2m |
| 14 | attrs-1575 | **PASS 4.3m · 46 t/s** | PASS 23m | PASS 30m | PASS 2m |
| 15 | typeguard-499 | **FAIL 10.8m · 37 t/s** | PASS 30m | PASS 30m | FAIL 3m |
| 16 | structlog-710 | **PASS 10.9m · 38 t/s** | PASS 30m | PASS 30m | PASS 5m |
| 17 | pygments-2816 | **FAIL 19.2m · 34 t/s** | TIMEOUT 30m | LENGTH_EXCEEDED 30m | FAIL 4m |
| 18 | pygments-2828 | **PASS 3.5m · 46 t/s** | PASS 18m | PASS 22m | PASS 2m |
| 19 | tomlkit-440 | **PASS 15.5m · 37 t/s** | PASS 30m | PASS 30m | PASS 3m |
| 20 | tomlkit-542 | **PASS 3.8m · 42 t/s** | PASS 21m | PASS 30m | PASS 1m |

Misses: `narwhals-3864` (timeout; Qwen3.8 also failed), `typeguard-499` (fail; DeepSeek also failed, Qwen3.8 passed),
`pygments-2816` (fail; every model failed). Solved where both Qwen3.8 quants failed: `json-repair-207`.
0 length stops, 0 harness errors. Output 447,672 tokens in total.

## How to run the winning setup

```bash
# server (64k, Strata PR #7790 build, tuned): STAGES=Start leaves it running on 127.0.0.1:8099
cd ~/Downloads/AI-Runtime
ARM=pe EXTRA="--vram-reserve-mib 160 --pool-affinity p-cores --pool-workers 5" SPEC=2 \
  PROFILE=/home/sum/.cache/lm-studio/packs/qwen4-35b-udq4kxl/expert-profile-learned-snap.bin \
  STAGES=Start ./qwen4-35b-strata-serve-lib.sh
```

Pieces: engine `strata-src/build-q4/strata` (geometry `q4_35b` from `q4geo_synth.py --from-gguf`), trunk pack
`~/.cache/lm-studio/packs/qwen4-35b-udq4kxl` (`iq_pack.py --compat-bf16`), MTP drafter `...-mtp-rt` (`mtp_rt_q4.py`),
40x256 expert profile (neutral, then `--expert-profile-save` learned). Served by the PR's `terminal/serve/server.py`
with the installed Terminal's Python. The installed Strata 0.2.21 is untouched.

## What failed and how it was fixed (all on record in the logs)

| problem | cause | fix |
|---|---|---|
| Strata refused to start (with MTP) | the MTP verify path needs a profile-filled VRAM expert tier; the shipped profile is Flash-Next's 48x512 | wrote a neutral 40x256 profile (`setup_config.py`'s helper uses block_count 41, includes the MTP block) |
| Strata "no MTP" fallback failed | native packs need `--spec >= 2` | no fallback; MTP is required |
| llama.cpp stage A (no MTP) skipped | `pipefail` + empty grep in the pipeline's start check | re-run as `qwen4-35b-nomtp-probe.sh` |
| llama.cpp `--fit` arm OOM | `--fit` aborts when `--n-gpu-layers` is given | launcher fixed; arm dropped (user: no llama.cpp tuning) |
| Strata trace found no engine | the engine renames itself `strata-host` | `qwen4-35b-strata-v2.sh` |
| Strata trace HTTP 404 | trace sent the Qwen3.8 model name | `TRACE_MODEL` env in `strata-throttle-trace.py` (default unchanged) |
| PatchEval: no Docker | Docker removed 2026-11-11, podman installed | BenchKit podman mode (below) |
| PatchEval smoke: 0 tokens, HTTP 403 | Strata's DNS-rebinding guard refuses `Host: host.docker.internal` | `BENCHKIT_UPSTREAM_HOST=169.254.1.2` (pasta host-gateway literal) |

### BenchKit on rootless podman (local patch, in `benchkit-local-patches.diff`)

`BENCHKIT_DOCKER=podman`: images build with `podman build` (no Buildx builder; buildah keeps cache mounts), the proxy joins
podman's default network instead of `bridge`. `BENCHKIT_UPSTREAM_HOST` sets the host name/IP the proxy uses. Unset, BenchKit
behaves as before. Host bridge: rootless podman's host-gateway (169.254.1.2) reaches the host's LAN address, not loopback, so
`patcheval-qwen4-35b.sh` runs `socat` on the LAN IP with `range=<IP>/32` (only this machine may connect). Verified: agent
container has no internet and no host access; limits (2 GiB, 2 CPUs, pids) enforced; podman config unchanged.

## Files

| file | what |
|---|---|
| `qwen4-35b-results.md` | auto-built results table; same table in `llama-speed-table.md` (Qwen4 section) |
| `llama-serve-qwen4-35b.sh` | llama.cpp launcher (`CPU_MOE`, `MTP`, `CTX`) |
| `qwen4-35b-pipeline.sh`, `qwen4-35b-nomtp-probe.sh` | llama.cpp probes + agent suite |
| `qwen4-35b-strata*.sh`, `qwen4-35b-strata-tune*.sh` | Strata prep / trace / agent suite / tuning arms |
| `qwen4-35b-patcheval.sh`, `patcheval-qwen4-35b.sh` | PatchEval chain (podman) |
| `qwen4-35b-trace-*.jsonl`, `llama-agent-eval-qwen4-35b-*.jsonl` | raw traces / agent runs |
| `reports/patcheval-arms.json` (+ rebuilt report and charts) | new arm `q4strata`; report prose not rewritten |

## Next steps

- Watch PR #7790 / issue #7808: switch to official Strata support when released (re-pack, re-run the agent suite).
- The thermal brake is now the main limit: unbraked 54-56 t/s, braked ~22 t/s. A clean-boot run with the 48.4 W preset (sudo) would show
  whether Qwen4's GPU-heavy decode loses more peak than it gains sustained.
- The PatchEval report prose (`reports/make_patcheval_report.py` TAKEAWAYS etc.) still describes the November ranking.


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
