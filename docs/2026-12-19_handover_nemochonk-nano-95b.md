# Handover — Overnight `NemoChonk-Nano-95B-A7B` (`strata-nemochonk`) Benchmark & Optimization (`2026-12-19`)

*Start a fresh session in **`~/DEV/AI/local-llm-bench/`** (`main`). The laptop will be **unattended for ~10 hours overnight** (user checks results around **11:00 AM on 2026-12-20**). Run **autonomously end-to-end** — wait for the in-flight model download, tune for our 8 GB / 35 W Dell XPS 15 9530, run the agent gate and cooled per-task PatchEval, write a clean morning report, and leave the GPU idle/cool.*

---

## 1. Current State (Already Done)

- **Model download in progress (started 23:22, ETA ~01:45):**
  - Repo/quant: **`unsloth/NemoChonk-Nano-95B-A7B-Preview-GGUF` → `UD-Q4_K_XL`** (`53.38 GB`, 2 shards: `49.5 GB` + `3.9 GB`).
  - Why this quant: Mistral trained the 90.2B routed experts natively in **MXFP4 QAT** (`4.25 bpw`). `UD-Q4_K_XL` keeps **100% lossless native MXFP4 experts** (zero requant loss + fastest AVX2 MXFP4 CPU & `sm_89` WMMA TC kernels) while quantizing the ~5B dense/shared skeleton from BF16 (`~8.1 GiB`, OOM on 8 GB) down to `Q8_0` (`~4.6–5.3 GiB` under `--elastic 1`, leaving `~2.2–2.8 GiB` for hot GPU expert slots).
  - Process: detached `PID 362522` (`hf download unsloth/NemoChonk-Nano-95B-A7B-Preview-GGUF --include "UD-Q4_K_XL/*"`), pulling at ~6.2–6.5 MB/s (~6.7 GB pulled by 23:40).
  - Cache dir: `~/.cache/huggingface/hub/models--unsloth--NemoChonk-Nano-95B-A7B-Preview-GGUF/`
  - Download log: `runs/download-nemochonk-ud-q4kxl.log`
  - Disk headroom: `/home` had `374 GB` free (`~320 GB` free after download completes).
- **Engine already cloned, compiled, and unit-tested (completely isolated from `~/DEV/AI/engines/Strata` `v0.2.34`):**
  - Source: `~/DEV/AI/engines/Strata-nemochonk/` (`RubenTorney/Strata`, branch `feat/nemochonk-nano-95b`, commit `2215db7`, PR [`Niko1221/Strata#10138`](https://github.com/Niko1221/Strata/pull/10138)).
  - Binary: **`~/DEV/AI/engines/Strata-nemochonk/build-nemochonk/strata-nemochonk`** (`0.1.84`, native `sm_89`, CUDA `13.5.79`, `NEMOCHONK_SAMPLING_AVX2=ON`, **0 PTX register spills**).
  - Unit tests: **`~/DEV/AI/engines/Strata-nemochonk/build-nemochonk/nc_unit_test` → `ALL UNIT TESTS: PASS`** on our RTX 4070 Laptop 8 GB (`MXFP4 Grouped WMMA TC 6.91×`, `MQA Tiled MMA TC 2.79–3.78×`, `DSA Indexer WMMA TC 2.83×`, `Elastic CUDA VMM 2 MiB OK`, `DSA q8_0 KV cos=0.999990`, `Tekken v15 [AVAILABLE_TOOLS] byte-for-byte OK`).
  - **Do NOT touch `~/DEV/AI/engines/Strata/` (`v0.2.34`)** — another session updated it separately.
- **Baselines to beat / compare against (same laptop, RTX 4070 Laptop 8 GB, 35 W steady, `int8` KV):**
  - **Daily 35B MoE (`Qwen4-35B-A3B`, `GSQ-RCO IQ3_XXS`, Strata):** `70–82 t/s` decode, `~1,400 t/s` PP, **16/20 PatchEval** (`3.7 h`), **16/16** agent suite (`69.15 t/s`), AA Index `24.7`, Terminal-Bench 4.1 `21.2`.
  - **Secondary 125B MoE (`Qwen3.8-Flash-Next`, `GSQ-RCO IQ3_XXS`, Strata):** `27–36 t/s` steady (`41–46 t/s` cooled `r208`), `500–600 t/s` PP, **15/20 PatchEval** (`9.1 h`), **8/8** agent suite (`28.6 t/s`), AA Index `28.2`, Terminal-Bench 4.1 `24.2`.
  - **NemoChonk-Nano-95B-A7B (Mistral 5 Nano, `6.7B` active, on paper):** AA Index **`35.7`**, Terminal-Bench 4.1 **`32.8`**, FrontierCode 2.0 **`28.2`**, Non-hallucination **`82.4`** (vs Qwen3.8's `53.2`). Goal: see if native MXFP4 quality + Strata speed makes it our new #1 heavy local coding model!

---

## 2. Mandatory House Rules (from `AGENTS.md`)

1. **8-bit KV cache (`--kv q8_0`)** and flash/DSA attention ON as baseline.
2. **Mandatory cooldown before EVERY benchmark arm and EVERY PatchEval task:**
   - Wait until **`SEN6 <= 56 °C` AND `CPU Package <= 62 °C`** (read `SEN6` via `/sys/class/hwmon/*/temp*_label` matching `SEN6`, and `Package id 0` via `sensors` or hwmon `coretemp`).
3. **Identical initial cache state:** start every comparison arm / PatchEval task from the same clean startup / saved `--expert-profile` file so LRU warm-up doesn't bias results.
4. **Always log telemetry per run:** `SEN6` start→max→end, CPU start→max, mean GPU W, braked samples (`< 21 W` GPU or `400 MHz` CPU), expert VRAM slots & hit %, PP tok/s, TG tok/s. Use `bench/llama-gpu-power-log.sh` where applicable.
5. **Unattended / zero-sudo:** do not invoke `sudo` (system stays in `platform_profile = balanced`, ~35 W steady GPU).
6. **Check `nvidia-smi` before starting** in case anything else is using VRAM; stop `strata-nemochonk` cleanly when done.

---

## 3. Autonomous Overnight Plan

### Phase 0 — Wait for Download & Verify Integrity (~0–2 h)
1. Check whether `PID 362522` is still running (`ps -p 362522` / `pgrep -af "hf download unsloth/NemoChonk"`).
2. If still running, wait cleanly using `schedule` (e.g. check every 15–20 min — **never** spin in a bash sleep loop!) until the download completes.
3. If it exited early / failed before both files landed in `~/.cache/huggingface/hub/models--unsloth--NemoChonk-Nano-95B-A7B-Preview-GGUF/snapshots/*/UD-Q4_K_XL/`, resume cleanly with:
   ```bash
   /home/sum/.local/bin/hf download unsloth/NemoChonk-Nano-95B-A7B-Preview-GGUF --include "UD-Q4_K_XL/*"
   ```
4. Locate shard 1:
   ```bash
   MODEL=$(ls ~/.cache/huggingface/hub/models--unsloth--NemoChonk-Nano-95B-A7B-Preview-GGUF/snapshots/*/UD-Q4_K_XL/*-00001-of-00002.gguf | head -n 1)
   ls -lh "$(dirname "$MODEL")"
   ```

### Phase 0.5 — Check Strata PR `#10138` / `main` & Rebuild if Updated (~1–2 min)
Before starting benchmarks, check whether [`Niko1221/Strata#10138`](https://github.com/Niko1221/Strata/pull/10138) was merged into `Niko1221/Strata` `main` (or a new release tag dropped) OR whether `RubenTorney/Strata:feat/nemochonk-nano-95b` received new commits/fixes past `2215db7`:
1. Check PR status and upstream `main` / latest commits:
   ```bash
   curl -sL https://api.github.com/repos/Niko1221/Strata/pulls/10138 | python3 -c "import sys,json; d=json.load(sys.stdin); print('state:', d.get('state'), 'merged:', d.get('merged'), 'head_sha:', d.get('head',{}).get('sha'), 'updated:', d.get('updated_at'))"
   curl -sL https://api.github.com/repos/Niko1221/Strata/releases/latest | python3 -c "import sys,json; d=json.load(sys.stdin); print('latest release:', d.get('tag_name'), d.get('published_at'))"
   ```
   Also scan the newest comments on PR `#10138` for any newly flagged low-VRAM (`8–16 GB`) bugs, flags, or perf tips.
2. **If PR `#10138` was merged into `Niko1221/Strata` `main`:** still leave `~/DEV/AI/engines/Strata/` untouched (do not risk disrupting the other session's `v0.2.34` build); instead update/switch `~/DEV/AI/engines/Strata-nemochonk/` to `Niko1221/Strata` `main` (or the new release tag) so we test against the clean official merged commit.
3. **If still open on `RubenTorney/Strata:feat/nemochonk-nano-95b` with new commits past `2215db7`:** pull (`git -C ~/DEV/AI/engines/Strata-nemochonk fetch --depth 1 origin feat/nemochonk-nano-95b && git -C ~/DEV/AI/engines/Strata-nemochonk reset --hard FETCH_HEAD`).
4. **If updated in step 2 or 3:** rebuild `strata-nemochonk` + re-run `nc_unit_test` (~35 s) and record the exact commit/tag in the report:
   ```bash
   cmake --build ~/DEV/AI/engines/Strata-nemochonk/build-nemochonk -j 8 && \
     ~/DEV/AI/engines/Strata-nemochonk/build-nemochonk/nc_unit_test
   ```
   *(If `nc_unit_test` fails on a brand-new commit, revert `Strata-nemochonk` back to verified `2215db7` and rebuild.)*

### Phase 1 — 8 GB VRAM Fit, Placement & OpenAI Server Smoke Test (~20 min)
1. Run a quick `--info` / `--bench` smoke load to inspect exact 8 GB placement (`dense GiB`, `experts slots / 14336`, `host RAM`, free VRAM):
   ```bash
   NC=~/DEV/AI/engines/Strata-nemochonk/build-nemochonk/strata-nemochonk
   $NC --model "$MODEL" --ctx 131072 --kv q8_0 --elastic 1 --kv-init 4096 \
       --vram-reserve-gb 0.25 --cpu-threads 6 --bench --pp 512,2048 --tg 128 --repeats 2
   ```
   - Also check `--ctx 262144 --kv q8_0 --elastic 1 --kv-init 4096` to see whether 256k fits cleanly on 8 GB without sacrificing expert slots.
   - If `0.25` leaves too little headroom under Podman/compute buffers (keep `>= 260 MiB` free VRAM to stay off the NVIDIA driver paging cliff!), try `--vram-reserve-gb 0.30` / `0.35`.
2. **Verify OpenAI HTTP server compatibility (`--port 8099`):**
   - Start `$NC --model "$MODEL" --port 8099 --host 127.0.0.1 ...` and test:
     - `curl -s http://127.0.0.1:8099/health` — verify it contains `"ok"` (required by `bench/patcheval-qwen4-35b.sh` line 36!). If `/health` format differs, note it and use a tiny wrapper or check `nc_http_server.hpp`.
     - `curl -s http://127.0.0.1:8099/v1/models` — verify `data[0].id` parses cleanly.
     - 1 streaming chat completion with `reasoning_effort: "high"` + 1 tool-call completion (`tools: [...]`) — verify `reasoning_content` and `tool_calls` are clean, valid JSON/UTF-8, no garbled tokens.
   - **Important note from PR `#10138`:** `--expert-profile` only saves on clean `NcEngine::unload()` (not on `SIGTERM` in `--port` mode). To build a reusable learned expert profile (`profiles/nemochonk-nano-95b-eprof.bin`), run a short CLI `--chat` / `--bench` coding prompt with `--expert-profile profiles/nemochonk-nano-95b-eprof.bin` so it exits cleanly and writes the file, then load it in `--port` mode!

### Phase 2 — Controlled Cooled Optimization Sweep (~1.5–2 h)
Cool down to **`SEN6 <= 56 °C` & `CPU <= 62 °C`** before every arm, and log `SEN6` + GPU W + CPU 400 MHz brake % + expert hit % + PP/TG (`--pp 512,2048,4096,16384 --tg 128 --repeats 3` or sustained 512-token decode):
1. **CPU thread sweep (`--cpu-threads 3, 4, 5, 6, 8, 10`):** Critical on Dell XPS 15 — find the sweet spot that maximizes sustained decode without tripping the `SEN6` 400 MHz brake (just like `WORKERS=3` vs `5` did on Qwen3.8).
2. **Cold prefill path:** compare default (auto OFF at our `12.7 GB/s` PCIe x8) vs `STRATA_PCIE_COLD_PREFILL=1` vs `STRATA_PCIE_COLD_PREFILL=1 STRATA_NC_PIN_COLD=1` (PR `#10138` saw +37–300% on K-quants but -13% on native MXFP4 on 12 GB — measure directly on our `sm_89` `UD-Q4_K_XL`!).
3. **Chunk size & VRAM reserve:** `--chunk 256 / 512 / 1024 / 2048` and `--vram-reserve-gb 0.20 / 0.30 / 0.40` (watch both PP and `SEN6` peak!).
4. **Acceleration knobs:** `--lookup 0` vs `--lookup 3` (free suffix drafter; measure on both prose and code edit prompts) and `--cuda-graph 0` vs `--cuda-graph 1`.
5. **Sustained thermal check (5–10 min steady decode/agent-like loop):** verify the winning config doesn't collapse under Dell's `SEN6` hysteresis wall once warm, and test long-context scaling (`32k`, `64k`, `128k` prompt fill + needle recall + decode + VRAM headroom).

### Phase 3 — Quality Gate: 8-Task Tool-Calling Agent Suite (`bench/llama-agent-eval.py`, ~30–45 min)
- Start `strata-nemochonk --port 8099` with the Phase 2 winning config + saved `--expert-profile`.
- Run `bench/llama-agent-eval.py` (all 8 tasks `t1`–`t8`, seed 1, `reasoning_effort=high`, logging power/thermals).
- **Go/No-Go gate for PatchEval:**
  - If `>= 7/8` pass with `0` malformed tool calls / repetition loops → proceed to Phase 4.
  - If tool-calling or chat template fails, diagnose root cause (e.g., `reasoning_effort` field, `[TOOL_CALLS]` parsing, sampling params `temp=1.0, top_p=1.0, min_p=0.005`), fix or note upstream issue (do NOT file public GitHub issues without user confirmation!), and re-gate.

### Phase 4 — Cooled Per-Task PatchEval (`pi 1.10.0`, Real Codebases, ~4–6 h)
- Use `bench/patcheval-qwen4-35b.sh` against `strata-nemochonk --port 8099` (`THINKING=high`, `PI_TIMEOUT=1800`).
- **Start with the 6 discriminator tasks (`SLICE="patcheval:${i}-$((i+1))"` for `i = 0..5`):**
  1. Cool down until `SEN6 <= 56 °C` and `CPU <= 62 °C`.
  2. Start a fresh `strata-nemochonk --port 8099` from the fixed learned `--expert-profile`.
  3. Run `LABEL="nemochonk-95b-udq4kxl-t${i}-20261220" SLICE="patcheval:${i}-$((i+1))" THINKING=high ./bench/patcheval-qwen4-35b.sh`.
  4. Stop server immediately after task ends so the laptop cools fast.
  5. Log task result (`PASS/FAIL/TIMEOUT`, wall time, stream/engine tok/s, peak ctx, hit %, `SEN6` start→max, mean W, brake %).
- **Continue to `i = 6..19`** if `0..5` scores `>= 4/6` and time remains before **~10:20 AM** (stop early with plenty of margin so Phase 5 finishes cleanly before 11:00 AM!).

### Phase 5 — Morning Report & Cleanup (Target finish: ~10:45 AM)
1. **Write full report:** `docs/2026-12-20_benchmark_nemochonk-nano-95b.md` containing:
   - Executive verdict: should NemoChonk-Nano-95B replace `Qwen3.8-Flash-Next` as our heavy local model (or complement `Qwen4-35B-A3B`)?
   - Full Phase 2 tuning tables (threads, `STRATA_PCIE_COLD_PREFILL`, `--chunk`, `--lookup 3`, `--cuda-graph`, `--vram-reserve-gb`, `32k/64k/128k` long-context).
   - 8-task Agent Suite & PatchEval per-task breakdown side-by-side with `Qwen4-35B-A3B` (`16/20 · 70 t/s`) and `Qwen3.8-Flash-Next` (`15/20 · 24–36 t/s`).
   - Full thermal/power/brake telemetry (`SEN6`, GPU W, CPU 400 MHz brake %).
2. **If NemoChonk passes and earns a slot:** add a clean launcher (`launchers/nemochonk-nano-95b-strata-serve.sh`) and profile (`profiles/nemochonk-nano-95b.json`), and note any upstream bugs/observations (without posting publicly). If it disappoints, record the exact measured result and revisit trigger in `docs/evaluated-alternatives.md`.
3. **Leave the laptop clean:** stop any running `strata-nemochonk` server and verify `nvidia-smi` shows idle GPU (`< 50 MiB`).

---

## 4. Suggested Prompt to Kick Off the Fresh Session

> Read `AGENTS.md` and `docs/2026-12-19_handover_nemochonk-nano-95b.md` and execute the overnight autonomous plan end-to-end (Phases 0–5). Follow all cooldown (`SEN6 <= 56 °C`, `CPU <= 62 °C`) and telemetry rules strictly, do not use `sudo`, do not touch `~/DEV/AI/engines/Strata/`, and have the final report ready in `docs/2026-12-20_benchmark_nemochonk-nano-95b.md` with the GPU stopped cleanly before 11:00 AM.
