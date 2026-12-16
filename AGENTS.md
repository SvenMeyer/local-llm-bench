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
- Compare arms at steady GPU thermal/power state (after Dynamic Boost warm-up, watching Dell XPS 15 `SEN6` <= 58 °C start / 400 MHz brake samples).
- Keep third-party engines (`Strata/`, `llama.cpp/`, `BenchKit/`, etc.) outside this repo under `~/DEV/AI/engines/`.
- Record researched-and-skipped or tested-and-rejected engines, quants, and techniques (with reasons and revisit triggers) in `docs/evaluated-alternatives.md`.
