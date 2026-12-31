/**
 * Concise codemode best-practices guidance injected into Pi's system prompt
 * whenever the `codemode` tool is active.
 *
 * Install: copy to ~/.pi/agent/extensions/codemode-guidance.ts
 * Works with Pi >= 1.10.0 (verified on Pi 1.12.0) + {"defaultTools": ["+codemode"], "codemode": {"mode": "only"}}.
 */

import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

const CODEMODE_GUIDANCE = [
	"When calling `codemode`, write tight JavaScript that keeps returned context small:",
	"- Never return raw logs, large files, or unfiltered directory/command dumps. Parse, filter, slice, and aggregate inside JavaScript first, returning only compact extracted facts or relevant lines.",
	"- Start read-heavy or exploratory scripts with `// @options: {\"max_output_tokens\": 2000}` unless you specifically need more.",
	"- Return compact plain text (e.g. `lines.join(\"\\n\")`) or small summary objects—never verbose per-line `{line, text}` JSON arrays.",
	"- Batch independent reads, checks, or edits into a single script with `Promise.allSettled([...])` instead of issuing serial turns; for read-only questions, aim to gather what you need in 1–2 scripts and answer.",
	"- Remember tool shapes: `tools.read({ path, offset?, limit? })` takes an object and returns a string; `tools.bash({ command, timeout? })` returns `{ output, exit_code, truncated }` (use `.output`, never `.stdout`); use `store(k, v)` / `load(k)` to keep small state across scripts.",
].join("\n");

export default function (pi: ExtensionAPI) {
	pi.on("before_agent_start", (event) => {
		const active = new Set(pi.getActiveTools());
		if (active.has("codemode")) {
			event.systemPromptOptions.sections.codemode_guidance = CODEMODE_GUIDANCE;
		} else {
			delete event.systemPromptOptions.sections.codemode_guidance;
		}
	});
}
