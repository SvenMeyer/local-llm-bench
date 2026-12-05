# Handover 2026-12-05: Qwen4-35B-A3B on the official Strata engine, PatchEval next

*Written 2026-12-05 16:45 Sydney for a fresh session. Goal of the next session: run the PatchEval suite (20 tasks, pi harness)
on the official Strata Qwen4 engine and compare with last night's PR #7790 run.*

## 1. Where things stand

- **Model:** Qwen4-35B-A3B, Unsloth UD-Q4_K_XL (`~/.cache/lm-studio/models/unsloth/Qwen4-35B-A3B-GGUF/`, 2 shards, 36 GB).
- **Engine: official Strata Qwen4 engine** `strata-q4-lite` 0.1.74 (release v0.2.26, Dec 4), CUDA 13 Linux package, its GGUF
  `strata` binary: `strata-official/q4lite-0.1.74/`. Server code: git worktree `strata-main/` (Niko1221/Strata v0.2.27,
  origin/main f73230dbd). The **installed Strata app is still 0.2.21** (not updated; `strata update` would also move the
  Qwen3.8 engine 0.1.67 -> 0.1.73).
- **User decision (2026-12-05): keep the official version.** The PR #7790 build (`strata-src/build-q4`) is no longer used;
  PR #7790 was closed as superseded, issue #7808 closed (duplicate of #7773, closed "supported since v0.2.26").
- **Model files for the official engine:** `~/.cache/lm-studio/packs/qwen4-35b-udq4kxl-official/` = `trunk40.gguf` (23 GB,
  `tools/qwen4_split_gguf.py`) + `pack/` (`iq_pack.py --compat-bf16`, learned expert profile copied in). MTP drafter:
  `~/.cache/lm-studio/packs/qwen4-35b-udq4kxl-mtp-rt` (from the GGUF's own blk.40; the official install would build a
  923 MiB Q8 drafter from a separate download instead - ours was as fast in the A/B, not switched).
- **Disk:** /home 96% used (83 GB free). The old PR pack `~/.cache/lm-studio/packs/qwen4-35b-udq4kxl` (782 MB) can be deleted
  once the user agrees.

## 2. Start / stop

```sh
./qwen4-35b-strata-official-serve.sh        # starts on :8099, waits for /health, smoke test 17*23 -> 391
./qwen4-35b-strata-official-serve.sh stop
```

Flags (tuned on the 8 GB RTX 4070 Laptop): `--expert-cache auto --prefill auto --max-context 65536 --kv int8 --ple-io ram
--spec 2 --mtp <rt> --vram-reserve-mib 160 --pool-affinity p-cores --pool-workers 5`, learned 40x256 expert profile.
VRAM ~7.6 GB. Model id `qwen4-35b-a3b-udq4kxl-strata`. Thinking effort: server default **high** (same as the PR run).

## 3. Results so far (3-prompt trace x 3 rounds, `strata-throttle-trace.py`)

| setup | t/s |
|---|---:|
| llama.cpp `b12966-mix` `--cpu-moe` (baseline, not tuned further by user decision) | 15.6 |
| PR #7790 build, tuned, long session (3 ext. screens + Chromium) | 56.7 |
| official 0.1.74, same flags, same session | 55.2 |
| official 0.1.74, official MTP default (spec 3, min-p 0.5) | 45.4 |
| **official 0.1.74, fresh boot, laptop screen only** | **66.7** (code 61-63, prose 64-66, agent 72-77; 0 s at 400 MHz) |

PatchEval on the PR #7790 build (2026-12-05 night): **17/20 in 4 h 41 m** (243 min agent time, 37.9 t/s), ties hosted
DeepSeek V4.1 Flash (17/20 after regrades, 1.5 h hosted); Qwen3.8 15/20 in ~9 h. Misses: narwhals-3864 (timeout),
typeguard-499, pygments-2816. Result dir `benchkit-src/BenchKit/results/2026-12-05_06-52-40`, arm `q4strata`.

Agent suite on the official engine: 7/7 PASS, stopped in t8 because the laptop was at CPU 100 C / GPU 210 MHz after four
back-to-back runs - timings not usable. (PR build: 8/8 in 8.5 min.)

## 4. Next session: PatchEval on the official engine

Preconditions (they made a 21% difference): **fresh boot, laptop screen only, no Chromium, no other heavy programs**,
CPU idle around 55-60 C. Expected duration ~4-5 h; set a ~30 min watchdog (see memory "Watchdog over timeout").

```sh
cd ~/Downloads/AI-Runtime
./qwen4-35b-official-patcheval.sh > qwen4-35b-official-patcheval-$(date +%Y%m%d).txt 2>&1
```

The script (new, syntax-checked, not run yet): starts the server via `qwen4-35b-strata-official-serve.sh`, runs a 1-task smoke
test and **only continues if the model produced output tokens** (a 0-token FAIL means the proxy/upstream is broken), then
the 20 tasks via `patcheval-qwen4-35b.sh`, then stops the server. Labels: `qwen4-35b-strata-official0174[-smoke]`; logs
`benchkit-patcheval-qwen4-35b-strata-official0174.log` (+ `.power`).

PatchEval plumbing (all in place, see memory "BenchKit on podman" and `PATCHEVAL-RUNBOOK.md` section 3):
- Docker is gone (2026-11-11); rootless **podman** via the local BenchKit patch (`benchkit-local-patches.diff`):
  `BENCHKIT_DOCKER=podman`, `BENCHKIT_UPSTREAM_HOST=169.254.1.2` (Strata answers 403 to `Host: host.docker.internal`).
- `socat` bridges the LAN IP (range=/32) to 127.0.0.1:8099 - started by `patcheval-qwen4-35b.sh`.
- Dataset `patcheval-dataset/pilot-20-local1`, pi 0.84.2, 1800 s per task, 16k output cap, 1 task at a time.
- Don't change the user's podman config.

After the run:
1. Add an arm to `reports/patcheval-arms.json` (copy `q4strata`, e.g. key `q4official`, runtime "local: official Strata
   strata-q4-lite 0.1.74, 64k ctx, podman sandbox", the new result dir), add its entries in `reports/make_patcheval_charts.py`
   (FAMILY / LABEL / OFFSETS, next to `q4strata`), rebuild report + charts (see `PATCHEVAL-RUNBOOK.md`).
2. Update `2026-12-05_benchmark_qwen4-35b-a3b.md`, `qwen4-35b-results.md`, the README status paragraph and the memory note
   `qwen4-35b-strata-pr7790-best-local.md`.
3. Report: score vs 17/20, wall time vs 4 h 41 m, t/s, CPU temps / 400 MHz time from the `.power` log.

## 5. User rules that apply

- KV cache stays 8-bit (int8 on Strata, q8_0 on llama.cpp); no q4_0 KV.
- No more llama.cpp tuning; tune Strata only.
- Podman, not Docker; no sudo / system-wide installs; don't commit unless asked.
- Show at least 2 lines of results plus a results table as they come in; watchdog wake-ups about every 30 min.

## 6. Open / optional

- Not committed: README.md, strata-throttle-trace.py (TRACE_MODEL env), the new scripts and reports (git status).
- Optional cleanup (ask first): old PR pack (782 MB), `strata-src/build-q4`, `strata-official/*.tar.gz` (613 MB, already extracted).
- Maybe later: `.strata` Compact tier (separate download, untested on 8 GB); `strata update` of the app to 0.2.27.
