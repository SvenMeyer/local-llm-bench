# Pi CLI v1.10.0 `codemode` Evaluation — NemoChonk-Nano-95B (2026-12-20)

## Verdict

**Yes — `pi` v1.10.0 `codemode` works cleanly with NemoChonk-Nano-95B** (with two important nuances).

Unlike Qwen4-35B-A3B, **NemoChonk-Nano-95B** (`UD-Q4_K_XL` + `NemoChonk-Nano-95B-A7B-DMTP5.strata` on `strata-nemochonk` `:8099`, `131k` `q8_0` KV, flash attention ON, `gpu_unlock` active on `0000:01:00.0`) handles `pi` v1.10.0's `codemode` QuickJS tool schema reliably with zero degradation — including raw JS emission (no markdown fences), `Promise.all` / `Promise.allSettled` batching, multi-file `tools.edit` escaping, `tools.bash` structured `{ output, exit_code }`, and `store()`/`load()`.

---

## Test Setup

- **Engine / Model:** `strata-nemochonk` (`track-a-opt` `ebc171b`) serving `NemoChonk-Nano-95B-A7B-Preview` `UD-Q4_K_XL` + `DMTP5.strata` (`--mtp 1 --mtp-depth 3 --mtp-adaptive 1 --lookup 3 --lookup-max-t 5 --cuda-graph 1 --cpu-threads 10`, `529/14848` VRAM experts)
- **Pi CLI:** `v1.10.0`, `--mode json --print --no-session --no-context-files --no-skills --no-prompt-templates --no-mcp --no-extensions -e ~/.pi/agent/extensions/strata-local-model.ts --thinking high` (plus `-e builtin:codemode --tools +codemode` for codemode arms)
- **Thermal Controls:** Mandatory cooldown to `SEN6 <= 56.0 °C` and `CPU <= 62.0 °C` before every run, 1 Hz `SEN6`/CPU/GPU/brake telemetry
- **Arms:**
  - `baseline`: default Pi tools (`read`, `bash`, `edit`, `write`)
  - `codemode:on`: `--tools +codemode` (`codemode.mode = "on"`, default — standard tools remain declared alongside `codemode`)
  - `codemode:only`: `--tools +codemode` + project `.pi/settings.json` `{"codemode": {"mode": "only"}}` (direct tools hidden; 100% of tool calls must go through `codemode` JS scripts)
- **Tasks:**
  - `t0_probe` *(explicit codemode)*: 2-turn primitives probe (`Promise.allSettled` + `tools.read`, `tools.bash` structured `{ output, exit_code }`, `store()`/`load()`, `tools.write`)
  - `t1_batch_audit`: 10-module Python package (`metrics_pkg/`) with 3 subtle bugs hidden among 7 clean modules
  - `t2_log_triage`: 400-line noisy JSONL execution log + 2 interacting bugs in a DAG validator/scheduler (`dag_runner/`)
  - `t3_api_refactor`: 4-file API signature refactor (threading optional `currency` filter) + `Decimal` refund sign bug (`ledger/`)

---

## Controlled 3-Arm × 3-Task Results

### Aggregate (`t1_batch_audit` + `t2_log_triage` + `t3_api_refactor`)

| Arm | Pass | Total Wall | Turns | Direct Calls | `codemode` OK/Total (Nested) | Output Tok | Uncached In Tok | Cache Read Tok | Brake (`400 MHz`) |
|---|---|---:|---:|---:|---|---:|---:|---:|---:|
| **`baseline`** (`read,bash,edit,write`) | **3/3** | 262.2 s | 17 | 43 | — | 6,343 | 17,496 | 64,154 | 1 s |
| **`codemode:on`** (`--tools +codemode`) | **3/3** | **222.9 s** | 17 | 45 | `0/0` (`0`) | **5,310** | 17,859 | 69,264 | 3 s |
| **`codemode:only`** (direct tools hidden) | **3/3** | 264.8 s | **14** | 0 | **`11/11` (41)** | 5,786 | 26,236 | 81,528 | 6 s |

### Per-Task Breakdown

| Task | `baseline` | `codemode:on` | `codemode:only` |
|---|---|---|---|
| `t0_probe` *(explicit codemode)* | — | **PASS** — 64.0 s, 5 turns, `2/4` cm ok (15 nested, self-corrected 2 schema slips) | — |
| `t1_batch_audit` *(10 modules, 3 bugs)* | **PASS** — 89.1 s, 5 turns, 19 direct | **PASS** — 64.1 s, 5 turns, 19 direct (`0` cm) | **PASS** — 77.6 s, 5 turns, **`4/4` cm** (19 nested, `0` errs) |
| `t2_log_triage` *(400-line log + 2 bugs)* | **PASS** — 97.9 s, 6 turns, 11 direct, 4/4 seqs | **PASS** — 82.0 s, 6 turns, 14 direct (`0` cm), 4/4 seqs | **PASS** — 107.7 s, **5 turns**, **`4/4` cm** (10 nested, `0` errs), 4/4 seqs |
| `t3_api_refactor` *(4-file refactor + bug)* | **PASS** — 75.2 s, 6 turns, 13 direct | **PASS** — 76.7 s, 6 turns, 12 direct (`0` cm) | **PASS** — 79.5 s, **4 turns**, **`3/3` cm** (12 nested, `0` errs) |

---

## Key Insights

1. **`codemode:only` is rock-solid (`11/11` = `100%` script success, `41` nested calls, `0` errors):**
   - When `codemode.mode: "only"` hides `read`/`bash`/`edit`/`write` and puts their TypeScript signatures into the `<codemode>` system prompt section, NemoChonk never tripped on JSON-in-JS escaping, markdown fences, or argument schemas.
   - On `t3_api_refactor`, it batched `unittest` + all 5 file reads in Script 1 (`6` nested calls), applied all 4 multi-file `tools.edit` patches (including multi-block edits and f-strings) in a single `Promise.allSettled` Script 2 (`4` nested calls, all succeeded first try), and verified in Script 3 — finishing in **4 turns vs 6 baseline**.
2. **`codemode:on` (Pi's default `--tools +codemode`) is NOT chosen spontaneously:**
   - When standard tools remained declared alongside `codemode`, NemoChonk issued **`0` `codemode` calls** across all 3 tasks (it already batches native parallel tool calls cleanly, and having `codemode` declared caused zero degradation).
   - When explicitly instructed to use `codemode` in `t0_probe` (where `codemode:on` omits inline declarations), it hit two minor schema guesses on Scripts 1–2 (`tools.read(path)` instead of `{ path }`, and `verification.stdout` instead of `.output`), self-corrected cleanly on Script 3, and nailed `store('probe', ...)` → `load('probe')` → `tools.write` on Script 4.
3. **Good at JS batching, NOT yet disciplined at JS payload filtering:**
   - On `t2_log_triage` under `codemode:only`, Script 1 read the full 400-line `data/run_log.jsonl` and returned `{ log, validator, scheduler, listing }` raw (`15,240` tokens → QuickJS truncated it, causing uncached input tokens to jump to `16,402` vs `8,891` baseline and adding `+10 s` wall time + `5 s` brake), then filtered it via `python3` in `tools.bash` on Turn 2. So `codemode:only` saves turns (`14` vs `17`) and output tokens (`-8.8%`), but doesn't automatically save input/prefill tokens unless prompted to filter in JS before returning.
4. **Local `pi` config gotcha (`pi-agent-modes`):**
   - With `npm:pi-agent-modes` installed, `"ask"` mode blocks `codemode` by default (`unknown tool "codemode" is blocked because blockUnknownTools is enabled`). To use `--tools +codemode` interactively alongside `pi-agent-modes`, switch out of `"ask"` mode or add `"codemode"` to `allowTools` in `modes.config.json`.

---

## Recommendation

NemoChonk-Nano-95B is fully capable of running `pi` v1.10.0 `codemode` (especially useful when connecting MCP servers with `codemode` exposure, or if you want `codemode.mode: "only"`). For regular local coding without MCP, standard tools (`baseline` or `codemode:on`) remain slightly faster on prefill/context because NemoChonk already batches direct tool calls and does not spontaneously filter large reads inside QuickJS.

---

## Follow-Up (2026-12-21): Guided `codemode:only` + Full 20/20 PatchEval (`17/20 PASS`)

Adding a compact ~150-token JS filtering guidance section (`~/.pi/agent/extensions/codemode-guidance.ts`) flipped `codemode:only` to the leanest context arm across our 3-task suite (`-39.4%` uncached input), cut real-repo status context by `-75.5%` (`51k → 12.5k`, turning a 360 s timeout into a `131.3 s` pass), and scored **`17/20` (`85.0%`) PASS** across the full cooled 20-task PatchEval benchmark (`485/510` = `95.1%` clean scripts, `-26.7%` uncached input on 12 paired tasks, `-49.2%` peak ctx & `1.81×` faster on `pypdf-3982`). See the full follow-up reports:
- Markdown: [`docs/2026-12-21_patcheval-pi-codemode_nemochonk-nano-95b.md`](2026-12-21_patcheval-pi-codemode_nemochonk-nano-95b.md)
- Interactive HTML: [`reports/2026-12-21_patcheval-pi-codemode-report.html`](../reports/2026-12-21_patcheval-pi-codemode-report.html)

