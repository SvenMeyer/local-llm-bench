# Handover (2026-12-09, for tonight's fresh session): `--kv-resident` A/B on our DFlash2 default, then the "8 GB NVIDIA" issue for Strata

Read first: README.md status 2026-12-09 (07:02), `2026-12-09_benchmark_qwen4-patcheval-ours-vs-strata-own.md` (last night's result + why PatchEval
decode is below the speed trace), `2026-12-09_strata-kv-grow-investigation.md` (why `--kv-grow` is out), `strata-issue-drafts-20261208.md` (#8748-#8750).

## Where we are

- **Default** (`./qwen4-35b-strata-official-serve.sh`, `./serve.sh qwen4-35b-a3b`): Strata 0.2.29, engine q4-lite 0.1.77, Terminal 0.1.77 server,
  DFlash2 drafter (`--spec 6 --draft-conf 0.35 --draft-tap block-input --spec-min-p 0.5`), learned expert profile, `--vram-reserve-mib 160
  --pool-affinity p-cores --pool-workers 5`, 64k int8 KV all in VRAM. Speed trace 69.4 t/s; **PatchEval 17/20 at high in 2 h 43 m** (52.6 tok/s).
- **Strata's own stock setup** (same engine and files): 16/20 in 3 h 41 m (40.5 tok/s). It runs **no drafter**, its generic expert profile,
  `--prefill 4096 --vram-reserve-mib 512`, and **`--kv-resident 4096`**: only 4,096 KV cells per layer in VRAM, the rest (0.64 GiB) in pinned RAM,
  which gives the expert cache **1,742 slots** vs our ~1,320; 92% of KV block reads still hit VRAM.
- `--kv-resident` was not in our 2026-12-08 option sweep. It is the working way to do what `--kv-grow` tried (more experts in VRAM at low context).

## Step 1: A/B `--kv-resident` with DFlash2 (~40-50 min, unattended)

Arms file: `qwen4-strata-ab-arms-20261209-kvres.txt` (df2 = base, df2-kvres4096, df2-kvres8192, df2-kvres4096-pf = also `--prefill 4096`).
```bash
cd ~/Downloads/AI-Runtime
ARMS_FILE=qwen4-strata-ab-arms-20261209-kvres.txt WARMUP=1 PASSES=3 AGENT=1 ./qwen4-strata-ab.sh > /dev/null 2>&1 &
# result: qwen4-strata-ab-<ts>.txt (summary table at the end: t/s, MTP/sfx acceptance, GPU W, memMHz, greedy hash)
```
- Check the start lines of each arm's engine log for the expert-cache slot count and "KV streaming" (`qwen4-strata-ab-<ts>.d/serve-*.log.engine`).
- **The greedy hash will differ** from the base if KV streaming changes numerics; that alone is not a fail (sampling differs anyway), but note it.
- **Speed traces use short prompts.** The arm that wins must also be checked at long context, where KV streaming costs most:
  start that arm by hand and run the 63k stress test:
  ```bash
  EXTRA="--spec-min-p 0.5 --draft dflash2 --draft-model $HOME/.cache/lm-studio/dflash2/qwen4-35b-a3b-dflash2.q4_0-selq4.pack --draft-fallback none --mtp-draft-vocab $HOME/.cache/lm-studio/dflash2/draft_vocab.bin --draft-conf 0.35 --draft-tap block-input --kv-resident 4096" ./qwen4-35b-strata-official-serve.sh     # winner's flags
  timeout 1800 python3 -I kvgrow_stress.py     # needs the server on :8099; prints per step prompt tokens and seconds, "STRESS OK" at the end
  ./qwen4-35b-strata-official-serve.sh stop
  ```
  Compare per-step seconds with the base (run the same test on the default). Real agent sessions sit at 16-48k (see the report's table).
- **Adopt only if** it wins short-prompt decode by more than noise (> ~2%, 3 passes) **and** is not slower at 30-60k. Then: put the flag in the serve
  script's tuned-defaults loop (`for kv in "--vram-reserve-mib 160" ...`), update `profiles/qwen4-35b-a3b.json` "measured", README,
  and run PatchEval tasks 1-6 at high as a spot check (~50 min; Phase A reference t1-6: 4/6 in 49 min).

## Step 2: draft the "8 GB NVIDIA" summary issue for Strata (do NOT post without the user's OK)

Title idea: "[Engine] Qwen4-35B on 8 GB NVIDIA: the stock setup turns the drafter off; DFlash2 + learned profile is 1.36x faster on agent work".
Write it to `strata-issue-draft-8gb-20261209.md` and show the user. Content:
- Box + versions (RTX 4070 Laptop 8 GB, i7-13700H, 125 GB RAM, Linux 6.18, Strata 0.2.29 / engine 0.1.77, UD-Q4_K_XL, 64k int8 KV).
- Last night's PatchEval table (ours 17/20 2 h 43 m 52.6 tok/s vs stock 16/20 3 h 41 m 40.5 tok/s) and the trace (69.4 vs 47.9 t/s).
- Asks: (1) DFlash2 (RadixArk/Qwen4-35B-A3B-Dflash2) as the default drafter for Qwen4 on small cards; (2) `strata launch --plan` said
  "drafting: MTP sidecar (on)" while the engine ran without a draft head (setup log: "[ok] MTP: off") - make the plan say what runs;
  (3) `strata models inspect qwen4-35b-a3b/UD-Q4_K_XL` fails ("model ID must be a setup config name without a path") - minor.
- Our exact flags, and step 1's `--kv-resident` result (credit: Strata's own pick).
- Link, don't repeat: #8748 (--model-path), #8749 (Dec-7 MTP / native drafter), #8750 (--kv-grow + root cause).
- Optional one line: the routing prior is still not logged at startup when off (from #5000).
- Raw data: the public repo https://github.com/SvenMeyer/xps15-9530-inference (reports, logs, scripts).

## Decided

- **#5000** (STRATA_ROUTE_PRIOR on 8 GB, Qwen3.8) was closed as stale on 2026-12-08: **leave it closed**, no new issue. We no longer run Qwen3.8; the prior
  is still off by default by owner decision (#4402, source at v0.2.27); with DFlash2 it changed speed only ~3% in our Nov 9 data.
- `--kv-grow` stays out (#8750). KV stays int8.

## Rules (user)

- No downloads without asking (max 40 Mbit/s; big ones only after 01:30). Nothing in this plan needs one.
- Check long runs at least every 50 min, never more than 1 h apart; one or two lines per new result.
  A Monitor watching the result file (re-armed every 30 min) works well; grep patterns must allow several spaces: `(✓|✗|!) +[0-9]+/20`.
- `timeout 60` on quick lookups; never `pkill -f` patterns that match your own shell.
- Posting to GitHub (issues, comments) and commits/pushes only when the user asks. The repo is public: no secrets, no server logs.
- Boot entry "Manjaro (gpu-unlock)"; check `lsmod | grep gpu_unlock` and note it.
- Thermals: Dynamic Boost (~45 W) for the first ~4.5 min -> use WARMUP=1; SEN6 >= 65 C triggers the 400 MHz brake -> the A/B waits for SEN6 <= 58 C.
