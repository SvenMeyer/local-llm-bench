# Enabling Pi Code Mode (`codemode:only`) + System Prompt Guidance for NemoChonk-Nano-95B

Models like **Mistral 5 Nano (`NemoChonk-Nano-95B`)** are not post-trained specifically for [Pi](https://github.com/earendil-works/pi)'s QuickJS `codemode` tool:
- Under Pi's default `codemode:on` (where `read`/`bash`/`edit`/`write` remain declared alongside `codemode`), NemoChonk issues **0 `codemode` calls** and falls back to standard tools.
- Under **`codemode:only`** (hiding direct tools) **without guidance**, NemoChonk writes clean JS (`100%` valid scripts) but tends to return raw unfiltered files/logs, inflating prefill context.
- Under **`codemode:only` + the ~150-token guidance prompt below**, NemoChonk filters and aggregates inside QuickJS before returning (`95.1%` clean scripts, `-26.7%` uncached input across 12 paired PatchEval tasks, up to `-49.2%` peak context, **`17/20` PatchEval**, and `-15.7%` faster wall time / `-16.6%` fewer tokens than `oppi` on `t07` under `Strata-v0247-ncx-best`).

Tested with **Pi `v1.10.0` – `v1.12.0`**.

---

## 1. Enable `codemode:only` in Pi

Add to **`~/.pi/agent/settings.json`** (or per-project `.pi/settings.json`):

```json
{
  "defaultTools": ["+codemode"],
  "codemode": {
    "mode": "only"
  }
}
```

Or enable it per CLI invocation with `--tools +codemode` (while `codemode.mode` is set to `"only"` in `settings.json`).

> **Note (`pi-agent-modes`):** If you use `npm:pi-agent-modes`, `"ask"` mode blocks `codemode` by default unless `"codemode"` is added to `allowTools` in `modes.config.json`.

---

## 2. Add the Guidance System Prompt

### Option A — Drop-in Pi Extension (Recommended for Interactive Use)

Copy [`bench/extensions/codemode-guidance.ts`](../bench/extensions/codemode-guidance.ts) into `~/.pi/agent/extensions/codemode-guidance.ts`. It automatically injects the guidance section **only when `codemode` is an active tool**.

### Option B — CLI Flag (`--append-system-prompt`)

Pass the exact guidance text below via `--append-system-prompt <file-or-text>`:

```text
When calling `codemode`, write tight JavaScript that keeps returned context small:
- Never return raw logs, large files, or unfiltered directory/command dumps. Parse, filter, slice, and aggregate inside JavaScript first, returning only compact extracted facts or relevant lines.
- Start read-heavy or exploratory scripts with `// @options: {"max_output_tokens": 2000}` unless you specifically need more.
- Return compact plain text (e.g. `lines.join("\n")`) or small summary objects—never verbose per-line `{line, text}` JSON arrays.
- Batch independent reads, checks, or edits into a single script with `Promise.allSettled([...])` instead of issuing serial turns; for read-only questions, aim to gather what you need in 1–2 scripts and answer.
- Remember tool shapes: `tools.read({ path, offset?, limit? })` takes an object and returns a string; `tools.bash({ command, timeout? })` returns `{ output, exit_code, truncated }` (use `.output`, never `.stdout`); use `store(k, v)` / `load(k)` to keep small state across scripts.
```

---

## 3. Reproducing in BenchKit PatchEval

Our benchmark scripts ([`bench/patcheval-qwen4-35b.sh`](../bench/patcheval-qwen4-35b.sh) and [`bench/nemochonk-q4-vs-q3-codemode-canary.py`](../bench/nemochonk-q4-vs-q3-codemode-canary.py)) pass the exact same configuration into the BenchKit Pi container via environment variables:

```bash
export BENCHKIT_PI_TOOLS="+codemode"
export BENCHKIT_PI_SETTINGS='{"codemode":{"mode":"only"}}'
export BENCHKIT_PI_APPEND_PROMPT="$(cat <<'EOF'
When calling `codemode`, write tight JavaScript that keeps returned context small:
- Never return raw logs, large files, or unfiltered directory/command dumps. Parse, filter, slice, and aggregate inside JavaScript first, returning only compact extracted facts or relevant lines.
- Start read-heavy or exploratory scripts with `// @options: {"max_output_tokens": 2000}` unless you specifically need more.
- Return compact plain text (e.g. `lines.join("\n")`) or small summary objects—never verbose per-line `{line, text}` JSON arrays.
- Batch independent reads, checks, or edits into a single script with `Promise.allSettled([...])` instead of issuing serial turns; for read-only questions, aim to gather what you need in 1–2 scripts and answer.
- Remember tool shapes: `tools.read({ path, offset?, limit? })` takes an object and returns a string; `tools.bash({ command, timeout? })` returns `{ output, exit_code, truncated }` (use `.output`, never `.stdout`); use `store(k, v)` / `load(k)` to keep small state across scripts.
EOF
)"
```

---

## Related Reports

- [Interactive PatchEval `codemode:only` Report (2026-12-21)](https://svenmeyer.github.io/local-llm-bench/reports/2026-12-21_patcheval-pi-codemode-report.html)
- [Mistral 5 Nano vs. Qwen3.8-Flash-Next Report (2026-12-31)](https://svenmeyer.github.io/local-llm-bench/reports/2026-12-31_nemochonk-vs-qwen38-flash-next-report.html)
- [Controlled 3-Arm `codemode` Evaluation (`docs/pi-codemode-NemoChonk-Nano-95B.md`)](pi-codemode-NemoChonk-Nano-95B.md)
