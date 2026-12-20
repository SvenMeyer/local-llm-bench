# Repository Conventions & Upstream Issue Rules

## Upstream GitHub Issues (especially `Niko1221/Strata`)

Always confirm with the user before posting or editing a public GitHub issue/comment. When filing issues on `Niko1221/Strata`, follow [Strata's CONTRIBUTING.md](https://github.com/Niko1221/Strata/blob/main/.github/CONTRIBUTING.md) so the tracker bot accepts it on the first try:

- **Title prefix (required):** Start every issue/PR title with an area tag in square brackets:
  `[Engine]`, `[GUI]`, `[TUI]`, `[Benchmark]`, `[Docs]`, or `[Other]` (e.g. `[Benchmark] ...`).
- **Required fields in body:**
  - Observed problem / goal and exact reproduction command(s)
  - Environment (Strata version/commit, OS, GPU + VRAM, CPU/RAM, model + quant, relevant flags)
  - Expected vs actual behavior and sanitized log/evidence
  - Reproduction status (`reproduced locally` vs `unconfirmed static analysis`)
- Search existing issues/PRs first and link related issues.

## Local Benchmarking House Rules

- Keep **8-bit (`int8` / `q8_0`) KV cache** and **flash attention on** as default baselines unless explicitly testing an alternative.
- **Session-start GPU unlock check (added 2026-12-20):** At the start of every new session, verify that the RTX 40xx GPU-unlock Linux kernel boot entry is active (`lsmod | grep gpu_unlock` and `cat /sys/module/gpu_unlock/parameters/targets` → `0000:01:00.0`, unlocking 2× FP16-accum Tensor Core ops, ~30–40% real FP16 TC speedup before hitting the 35 W power cap). If `gpu_unlock` is not loaded, warn the user before running benchmarks so results remain apples-to-apples.
- **Evaluation reporting (added 2026-12-20):** Whenever starting a new benchmark/evaluation, state both the expected wall time to finish AND an absolute local-time ETA; once it completes, give a concise summary of the results and insights.
- Compare arms at steady GPU thermal/power state (after Dynamic Boost warm-up, watching Dell XPS 15 `SEN6` <= 58 °C start / 400 MHz brake samples).
- **Mandatory per-turn / per-task controls (added 2026-12-17):** Never run back-to-back long-context turns or PatchEval tasks without cooling down to identical start temperatures (`SEN6 <= 56 °C`, `CPU <= 62 °C`) between runs, pre-warming the adaptive expert cache identically before measurement, keeping prompt domain/length consistent across turns, and logging per-run GPU W, `SEN6` start→end, and brake seconds. Uncooled runs trigger Dell's `SEN6` hysteresis cycling and produce misleading non-monotonic PP/TG numbers.
- Keep third-party engines (`Strata/`, `llama.cpp/`, `BenchKit/`, etc.) outside this repo under `~/DEV/AI/engines/`.
- Record researched-and-skipped or tested-and-rejected engines, quants, and techniques (with reasons and revisit triggers) in `docs/evaluated-alternatives.md`.
