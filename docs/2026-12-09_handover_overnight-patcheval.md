*Done 2026-12-09 07:02: ours 17/20 in 2 h 43 m, Strata own 16/20 in 3 h 41 m - see `2026-12-09_benchmark_qwen4-patcheval-ours-vs-strata-own.md`.*

# Handover: overnight PatchEval, Qwen4-35B-A3B on Strata 0.1.77 - ours (DFlash2) vs Strata's own setup

*Updated 2026-12-09. Start when the user says go; there is no 01:30 wait any more, because nothing needs downloading.*

Read first: README.md status 2026-12-08 (20:35), `2026-12-08_benchmark_strata-0176-upgrade.md` (incl. the 0.2.29/DFlash2 section),
`2026-12-08_benchmark_qwen4-mtp-dec7.md`, `2026-12-09_strata-kv-grow-investigation.md`.

## Rules (user)

- **No downloads.** Everything is on disk: the DFlash2 drafter (0.79 GB), the mmproj (0.9 GB) and the 0.1.77 packages, all fetched 2026-12-08.
  Strata's own plan says "Nothing to download" (re-checked 2026-12-09). Fetch nothing else without asking the user.
  The general rule still applies: max 40 Mbit/s, big downloads only after 01:30, and Strata's downloader has no rate limit.
  The script stops Phase B if the plan ever wants a download.
- Check the run at least every 50 min (never more than 1 h apart), and post one or two lines per finished PatchEval task.
- Quick lookups always get `timeout 60`; never `pkill -f` patterns that match your own shell.
- KV stays int8. Do **not** use `--kv-grow`: it refuses requests past ~32k tokens on this card. See `2026-12-09_strata-kv-grow-investigation.md`.
- Boot with "Manjaro (gpu-unlock)"; all 2026-12-08 numbers were on it. The script logs the module state. If
  `lsmod | grep gpu_unlock` is empty, say so in the report.
- The user may need the machine in the morning. When they check in, report where it stands and stop cleanly if asked
  (`./qwen4-35b-strata-official-serve.sh stop`, `timeout 120 strata launch --stop`).

## State (2026-12-09)

**Strata 0.2.29** installed: Terminal/Control 0.1.77, engine q4-lite **0.1.77**. The engine is in `strata-official/q4lite-0.1.77` and is
also installed as Strata's component (`strata components install-file`, offline).

**Ours (Phase A):** `./qwen4-35b-strata-official-serve.sh` (also `./serve.sh qwen4-35b-a3b`). Defaults:
- engine 0.1.77, Terminal 0.1.77 server, our pack `~/.cache/lm-studio/packs/qwen4-35b-udq4kxl-official`
- DFlash2 drafter: `--draft dflash2 --draft-model ~/.cache/lm-studio/dflash2/qwen4-35b-a3b-dflash2.q4_0-selq4.pack
  --draft-fallback none --mtp-draft-vocab ~/.cache/lm-studio/dflash2/draft_vocab.bin --spec 6 --draft-conf 0.35 --draft-tap block-input --spec-min-p 0.5`
- `--expert-cache auto --vram-reserve-mib 160 --pool-affinity p-cores --pool-workers 5`, 64k int8 KV
- measured: **69.4 t/s** (vs 62.3 with our Dec-7 MTP drafter, 47.1 with none; 2 passes at 35 W steady); 63k stress passes; agent suite 8/8
- reference: PatchEval 17/20 at high (Dec 5-7, older setup, ~4.7 h)

**Strata's own setup (Phase B):**
- Strata's catalog pins the original (pre-MTP-update) Unsloth shards: sha256 `c70ce391...` / `419b9385...`, revision 85a51187.
  `~/.cache/lm-studio/models/qwen4-35b-a3b/` holds hard links to exactly those files, plus Strata's own trunk view and pack, written by its
  setup on 2026-12-08 (`strata-own-setup-20261208.log`).
- `--model-path` does not work for these files (#8748), so the hard links are how it works. Do not delete that folder: it frees nothing
  (same inodes) and breaks Strata's setup.
- **Drafter: check, don't assume.** The setup log says "[ok] MTP: off", but `strata launch --plan` on 2026-12-09 lists
  "drafting MTP sidecar (on; --mtp off turns it off)". Record what the launch actually ran (launch log, `strata-own-runconfig-<ts>.txt`,
  engine log) and put it in the report. Either way it is Strata's stock choice, which is the point of Phase B.

## Run

```bash
cd ~/Downloads/AI-Runtime
./overnight-20261209.sh > overnight-20261209.log 2>&1 &      # PHASES=A or PHASES=B to run one phase; TUNE=skip to skip Strata's tuner
```

- **A** (~2.5-3 h): PatchEval 20 tasks at high on our default. Label `qwen4-official0177-df2-high-pi18-t1-20-<ts>`.
- **B** (~20 min `--tune quick`, then ~3-5 h): runs only if the plan says "Nothing to download".
  - Launch: `strata launch --family qwen4-35b-a3b --model ud-q4_k_xl --context 64k --kv int8 --vision off --effort high --tune quick
    --access local --port 8099 --no-tui --yes`.
  - Then: a health check, `strata models inspect` -> `strata-own-runconfig-<ts>.txt`, a 3-prompt speed trace
    (`qwen4-strata-own-trace-<ts>.jsonl`), and PatchEval 20 at high. Label `qwen4-strata-own-0177-high-pi18-t1-20-<ts>`.
- Progress: `overnight-20261209-summary.txt` (one line per task). Full logs: `benchkit-patcheval-<label>.log`, `strata-launch-own-<ts>.log`.
  Per-task lines: `grep -aE '(✓|✗|!) +[0-9]+/20' benchkit-patcheval-<label>.log`.

## Things that may need you

- **API key:** Phase B's server must answer `/v1/models` without an API key (the PatchEval bridge sends none). If launch made a key, restart it
  with `--no-api-key` (still `--access local`) and re-run only B: `PHASES=B ./overnight-20261209.sh`.
- **Tuner:** if `--tune quick` hangs or fails, re-run B with `TUNE=skip` and note it in the report.
- **Very short FAIL:** check the engine log for refused requests ("cannot grow", HTTP 400) before calling it a model fail.
- **Stall** (no new task line for > 35 min = 30 min task limit + build): look at the benchkit log tail and `nvidia-smi`; don't restart blindly.
- **Thermals:** CPU at 400 MHz is the SEN6 firmware brake (65 C on, 61 C off). Note it with the times; it slows tasks but does not invalidate them.

## After

**Report:** `2026-12-09_benchmark_qwen4-patcheval-ours-vs-strata-own.md`, with:
- a per-task table for A, B and the Dec 5-7 17/20 runs (pass, time, tok/s)
- Strata's chosen flags and drafter vs ours
- the trace t/s
- the gpu-unlock state

**Then update:** README status, `profiles/qwen4-35b-a3b.json` if a setup wins, and memory (`qwen4-dflash2-default`).

**Strata issues** filed 2026-12-08: #8748 (--model-path refusal), #8749 (MTP update / native blk.40 drafter), #8750 (--kv-grow refusals, plus a
comment with the root cause). Check for replies; ask the user before posting anything.
