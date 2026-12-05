# Handover 2026-12-06: model-pick day (10-11 h): Qwen4-35B-A3B vs Inkling-2-Mini, with Qwen4 thinking-level sweep

*Written 2026-12-05 23:50 for a fresh session. Goal: pick the daily local model with real PatchEval numbers and get more
insight into how speed, thinking level and score trade off. Time budget: 10-11 h. Read section 2 first.*

## 1. Where things stand (end of 2026-12-05)

| model | PatchEval (20 tasks, pi 0.84.2, 1800 s/task) | tasks 1-6 | speed | status |
|---|---|---|---|---|
| DeepSeek V4.1 Flash (hosted) | 17/20, 1.5 h, $0.97 | 5/6, 22 min | ~264 tok/s | reference, best overall |
| **Qwen4-35B-A3B UD-Q4_K_XL**, Strata PR #7790 build | **17/20, 4.7 h** | 5/6, 87 min | 66.7 t/s trace, 41 tok/s in PatchEval | best local; **official engine not yet PatchEval'd** |
| Qwen3.8-Flash-Next GSQ IQ3_XXS / IQ3_S | 15/20, ~9 h | 3/6, 2/6 | ~30 t/s | dominated by Qwen4 |
| **Inkling-2-Mini SQ-10** (`.strata`, 9.75 GiB, 32k) | **never run** | - | 30.6 t/s trace (21.7 on safe preset) | speed only, dropped 2026-11-24 without a quality run |

- Overview page: `reports/model-comparison.html` (generator `reports/make_model_comparison.py`), details in
  `2026-12-05_benchmark_qwen4-35b-a3b.md`, `2026-12-05_handover_qwen4-official-patcheval.md`, `2026-12-05_looped-qwen4-first-look.md`,
  `2026-11-24_benchmark_inkling2_mini_strata_0221.md`.
- "Inkling 4 Mini" does not exist (not on Hugging Face or in Strata's catalog); the user confirmed **Inkling-2-Mini**.
- PatchEval tasks 1-6 (`SLICE=patcheval:6`, BenchKit slices are contiguous): sqlit-246, sqlit-260, narwhals-3864, city2graph-121,
  json-repair-207, json-repair-191. They separate the models well (DeepSeek/Qwen4 5/6, Qwen3.8 2-3/6) and already have data for
  every model, so all subset runs today use them.
- Disputed tasks (see memory "PatchEval disputed tasks"): pygments-2828 re-graded, pygments-2816 kept as fail (BenchKit issue #93).

## 2. Plan (about 10.5 h, in this order)

Start from a **fresh boot, laptop screen only, no Chromium**, CPU idle 55-60 C (ambient was 27 C on Dec 5: the SEN6 firmware brake
cut later runs to 400 MHz). Stock power profile, as for the 17/20 run. Arm a **watchdog every ~30 min** (memory "Watchdog over
timeout"); show at least 2 result lines plus a table as results come in.

| block | what | time | why |
|---|---|---|---|
| A | prep and checks | 0:15 | |
| B | **Qwen4 official engine, full PatchEval 20** | ~4:45 | the decisive local number on the engine we use daily |
| C | **Inkling-2-Mini quick gates**: trace, agent suite, reasoning probe | ~1:15 | first quality data ever for Inkling |
| D | if gate passes: **Inkling PatchEval tasks 1-6**; else Qwen4 + Loop T=2 tasks 1-6 | ~2:00-3:00 | Inkling on the hard subset / or the loop question |
| E | **Qwen4 thinking sweep, tasks 1-6**: EFFORT=low, EFFORT=off | ~1:30 | Artificial-Analysis-style line (off/low/high) |
| F | update reports, comparison page, memory | 0:30 | |

If time runs short, drop E's `off` point first, then shorten D. Never run two GPU jobs at once.

### A. Prep (15 min)

```sh
cd ~/Downloads/AI-Runtime
git pull --ff-only; git status --short | head          # serve script has uncommitted EFFORT support (section 4)
df -h /home | tail -1                                   # ~85 GB free on Dec 5; PatchEval needs a few GB
podman ps; nvidia-smi --query-gpu=memory.used --format=csv   # GPU should be ~0 MiB with nothing running
sensors | grep Package                                  # idle 55-60 C before starting
```

### B. Qwen4 official engine, PatchEval 20 tasks (~4 h 45 min)

The script exists and was prepared on Dec 5 (smoke test first, stops if the model produced no tokens):

```sh
./qwen4-35b-official-patcheval.sh > qwen4-35b-official-patcheval-$(date +%Y%m%d).txt 2>&1
```

Watch `benchkit-patcheval-qwen4-35b-strata-official0174.log` (task lines) and `.power` (CPU temp, 400 MHz). Compare with the PR build:
17/20, 4 h 41 m, 37.9 t/s, misses narwhals-3864 (timeout), typeguard-499, pygments-2816. Its first 6 tasks are the **high** point
of block E's sweep.

### C. Inkling-2-Mini quick gates (~1 h 15 min)

1. Start it on :8099 (stop Qwen4 first: `./qwen4-35b-strata-official-serve.sh stop`). Same command as the Nov 24 handover, but try
   **64k** context first (`--plan` shows whether it fits; fall back to 32k and note that pi will compact more often):

   ```sh
   STRATA_INKLING_EFFORT=high ~/.local/bin/strata launch \
     --model-path ~/.cache/lm-studio/models/strata-engine/Inkling-2-Mini-Strata/Inkling-2-Mini-SQ-10.strata \
     --model sq-10 --family inkling-2-mini --context 64k --kv int8 --vision off --tune skip \
     --access local --port 8099 --no-api-key --yes --no-tui --restart
   ```

   **Thinking level:** Strata's Inkling default is **low** (`serve/inkling_dialect.py`, `STRATA_INKLING_EFFORT`). Run it at **high**
   so it is compared like Qwen4. Check it took: a request without `reasoning_effort` should think about as long as one with
   `"reasoning_effort":"high"` and clearly longer than with `"low"`; send the same hard prompt (e.g. probe problem 8) a few times each way.
   If the env var does not reach the server, put `"reasoning_effort": "high"` into the run config JSON the launcher writes.
   KV stays int8 (user rule). Check the engine log for DSpark on and the expert split.
2. Speed: `TRACE_MODEL=<id from /v1/models> TRACE_ROUNDS=2 python3 -I strata-throttle-trace.py inkling-sq10 <engine pid> inkling-trace-$(date +%Y%m%d).jsonl`
3. Agent suite (8 tasks): `LABEL=inkling2-sq10-high SEEDS=1 python3 llama-agent-eval.py > llama-agent-eval-inkling2-sq10-high.log 2>&1`
   (Qwen4: 8/8 in 9.4 min, 19.2k tokens).
4. Reasoning probe (10 exact answers): `LABEL=inkling2-sq10-high python3 -I qwen4-reason-probe.py` (Qwen4: 10/10, 34.6k tokens, 13.6 min).

**Gate:** agent suite >= 7/8 **and** probe >= 8/10 -> block D runs Inkling's PatchEval subset. Otherwise Inkling is out (record the
numbers) and block D runs the Qwen4 loop subset instead.

### D. PatchEval tasks 1-6 (2-3 h)

Inkling (if the gate passed), server from step C still running:

```sh
LABEL=inkling2-sq10-high-t1-6 SLICE=patcheval:6 ./patcheval-qwen4-35b.sh     # the script works for any server on :8099
```

Otherwise Qwen4 with Strata's loop adapter (MTP stays on; 40 t/s vs 66):

```sh
LOOP=~/.cache/lm-studio/packs/qwen4-loop/strata/Qwen4-35B-A3B-Loop.safetensors LOOP_PASSES=2 ./qwen4-35b-strata-official-serve.sh
LABEL=qwen4-35b-official0174-loop2-t1-6 SLICE=patcheval:6 ./patcheval-qwen4-35b.sh
```

### E. Qwen4 thinking-level sweep, tasks 1-6 (~1 h 30 min)

Qwen4 supports `reasoning_effort` xhigh / high / low / off (model card "Thinking Control"; default high). pi sends no level, so the
server default decides. `EFFORT` in the serve script sets it (verified Dec 5: `EFFORT=off` -> 0 reasoning characters):

```sh
EFFORT=low ./qwen4-35b-strata-official-serve.sh && LABEL=qwen4-35b-official0174-low-t1-6 SLICE=patcheval:6 ./patcheval-qwen4-35b.sh
EFFORT=off ./qwen4-35b-strata-official-serve.sh && LABEL=qwen4-35b-official0174-off-t1-6 SLICE=patcheval:6 ./patcheval-qwen4-35b.sh
./qwen4-35b-strata-official-serve.sh          # back to the default (high)
```

- The server config only takes none/low/medium/high, so **xhigh cannot be set this way**; it would need a small proxy that adds
  `"reasoning_effort":"xhigh"` to each request (only if time is left).
- Check each run's `upstream_calls[].reasoning_tokens` in `results.json`: ~0 for off, lower than high for low.
- The Qwen4 model card warns that lower effort can make agent tasks slower overall (more retries). That is what this measures.

### F. Reports (30 min)

1. `reports/patcheval-arms.json`: add `q4official` (dirs: the block B result folder; runtime "local: official Strata strata-q4-lite
   0.1.74, 64k ctx, podman sandbox"), and the subset arms; add them to `FAMILY`/`LABEL`/`OFFSETS` in `make_patcheval_charts.py`; rebuild
   with `python3 reports/build_patcheval_data.py && python3 reports/make_patcheval_report.py && python3 reports/make_patcheval_charts.py`.
2. `reports/make_model_comparison.py`: switch Qwen4 to the official run, add Inkling to the table with its first quality numbers,
   and add a **tasks 1-6 panel at 1800 s** with the Qwen4 off/low/high line (and loop, if run), plus DeepSeek, Qwen3.8 and Inkling
   points from the same 6 tasks. Re-render and look at a screenshot before calling it done.
3. Update `2026-12-05_benchmark_qwen4-35b-a3b.md` (or a new dated report), the README status line, and memory notes
   `qwen4-35b-strata-pr7790-best-local` / a new Inkling note.
4. Commit/push and `./export-to-repo.sh` only when the user asks (the exporter now skips the never-public files).

## 3. How to decide "best model"

- **Daily local pick:** highest PatchEval score at an acceptable wall time. Qwen4 official >= 16/20 in <= ~5 h keeps it the pick.
- Inkling-2-Mini replaces it only if it reaches >= 5/6 on tasks 1-6 **and** is faster there than Qwen4's 87 min; anything less means
  the Nov 24 decision ("not capable enough") now has numbers behind it.
- A Qwen4 thinking level other than high becomes the default only if it scores the same on tasks 1-6 in clearly less time.
- Remember the noise: one run, 6 or 20 tasks; a 1-task difference on 6 tasks is not a result.

## 4. State and rules

- **Uncommitted:** `qwen4-35b-strata-official-serve.sh` gained `EFFORT=off|low|medium|high` (Dec 5, after the last push); this handover.
- Serve script options: `EFFORT`, `LOOP` / `LOOP_PASSES` / `LOOP_CODA=none` / `LOOP_CD_OMEGA`, `NOMTP=1` (keeps `--spec 2`).
- User rules: KV cache 8-bit (int8 / q8_0); Strata tests of Qwen3.8 use IQ3_S; no llama.cpp tuning; podman, no sudo; commit / push
  / sync only when asked; watchdog every ~30 min; laptop GPU is inference-only (desktop on the Intel card).
- PatchEval plumbing: `patcheval-qwen4-35b.sh` (podman, socat bridge on the LAN IP /32, upstream 169.254.1.2), dataset
  `patcheval-dataset/pilot-20-local1`, pi 0.84.2 pinned by BenchKit, 16k output cap, 1800 s per task, one task at a time.
- Repos: `xps15-9530-inference` (this folder, public) and `local-llm-bench` (public, via `export-to-repo.sh`).
