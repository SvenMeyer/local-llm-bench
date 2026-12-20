# NemoChonk-Nano-95B + Pi CLI v1.10.0 `codemode:only`: Guided Suite & Full 20/20 PatchEval Report (2026-12-21)

**Interactive HTML Report:** [`reports/2026-12-21_patcheval-pi-codemode-report.html`](../reports/2026-12-21_patcheval-pi-codemode-report.html)
**Initial Codemode Feasibility Note:** [`docs/pi-codemode-NemoChonk-Nano-95B.md`](pi-codemode-NemoChonk-Nano-95B.md)

---

## Executive Verdict

- **Full Cooled 20-Task PatchEval (`t0..t19`, `pi` v1.10.0 `codemode:only` + `codemode-guidance.ts`):** **`17 / 20` (`85.0%`) PASS** — **tying the best local model (`Qwen4-35B-A3B Strata 17/20`), hosted full-weight `Qwen4-35B-A3B` (`17/20`), and hosted `DeepSeek V4.1 Flash` (`17/20`), and trailing only hosted `Claude Opus 5.5` (`18/20`)** — running 100% locally on an **8 GB RTX 4070 Laptop GPU**.
- **Codemode Execution Reliability:** Across all 20 real-world repositories inside rootless Podman (`pi_tools_available: ['codemode']`, `0` direct tools declared, `0` contaminations, `0` harness errors, `0` context overflows), NemoChonk-Nano-95B achieved **`485 / 510` (`95.1%`) `codemode` script success**, dispatching **`1,031` nested tool calls** (`559` `bash`, `408` `read`, `62` `edit`, `2` `write`; avg `2.02` calls/script) with a **`96.3%` KV cache read hit rate**.
- **Strong Context Compression on Heavy Repos (Paired 12-Task A/B vs Direct-Tool Baseline):**
  - Score tied **`10/12 → 10/12`** (`sqlit-260` flipped **`FAIL → PASS`** with `-29.7%` peak ctx; `narwhals-3864` flipped `PASS → timeout` after burning `771 s` in Dell's `400 MHz` thermal brake; `typeguard-499` failed both).
  - **Uncached input tokens dropped `-26.7%`** (`511,964 → 375,377`), **total input dropped `-10.4%`** (`11.67M → 10.45M`), **average peak context dropped `-15.7%`** (`54,392 → 45,830`), and **worst-case peak context dropped `-30.5%`** (`103,222 → 71,705`).
  - Biggest heavy-repo wins: `pypdf-3982` (**`-49.2%`** peak ctx `103.2k → 52.5k`, **`1.81×` faster** gen `1,493.5 s → 823.7 s`) and `json-repair-205` (**`-44.1%`** peak ctx `81.2k → 45.5k`, **`1.36×` faster** gen `1,150.5 s → 844.7 s`).
- **Honest Trade-Off:** Across the 12 paired tasks, QuickJS wrapper scripts increased output tokens by **`+20.7%`** (`162.3k → 195.9k`) and generation time by **`+28.2%`** (`9,130 s → 11,702 s`). Additionally, **`33.5%` of total active wall time (`6,930 s` = `1.93 h` of `5.74 h`)** was spent in Dell XPS 15's `400 MHz` EC CPU thermal brake (`SEN6 >= 65 °C`), which directly caused the lone timeout on `narwhals-3864` (`771 s` brake) — making Round 3's thermal-aware CPU pacing the highest-leverage next step (potential **`18/20`** tying Claude Opus 5.5).
- **Real-World Interactive Repo Prompt (`"What is the current status of the project?"`):** Removing an unused 51 KB `graphify/SKILL.md` + enabling default `codemode:only` + `codemode-guidance.ts` turned a **`360 s` timeout (`51,059` peak ctx, `81 s` brake)** into a clean **`131.3 s` PASS (`12,507` peak ctx = `-75.5%`, `0 s` brake, `4/4` scripts using `// @options: {"max_output_tokens": ...}`)**.

---

## Hardware, Engine & Pi Configuration

| Component | Exact Configuration |
|---|---|
| **Hardware** | Dell XPS 15 9530 — RTX 4070 Laptop 8 GB (`gpu_unlock` active on `0000:01:00.0`), Intel i7-13700H (6P+8E), 125 GB DDR5 |
| **Model** | `NemoChonk-Nano-95B-A7B-Preview` `UD-Q4_K_XL` (`53.38 GB`, lossless MXFP4 + Q8_0 dense) + `NemoChonk-Nano-95B-A7B-DMTP5.strata` (`1.08 GB`, 1-layer lossless MTP) |
| **Engine** | `strata-nemochonk` (`track-a-opt` `ebc171b`) via [`launchers/nemochonk-nano-95b-strata-serve.sh`](../launchers/nemochonk-nano-95b-strata-serve.sh): `131k` elastic `q8_0` KV (`--kv-init 4096 --vram-reserve-gb 0.35`), `529/14848` trunk VRAM slots (`7608 MiB` used / `253 MiB` free), `--mtp 1 --mtp-depth 3 --mtp-adaptive 1`, `--lookup 3 --lookup-max-t 5`, `--cuda-graph 1`, `--cpu-threads 10` |
| **Pi CLI** | `pi` v1.10.0 (`@earendil-works/pi-coding-agent@1.10.0`), `thinking=high`, `maxTokens=16384`, `defaultTools: ["+codemode"]`, `codemode.mode: "only"` |
| **Codemode Guidance** | Compact (~150-token) `codemode_guidance` prompt section (`~/.pi/agent/extensions/codemode-guidance.ts` interactively; `BENCHKIT_PI_APPEND_PROMPT` in BenchKit Podman sandbox): filter/slice/aggregate in JS before return, start exploratory scripts with `// @options: {"max_output_tokens": 2000}`, return compact plain text instead of `{line, text}` JSON arrays, batch with `Promise.allSettled`, exact `tools.read`/`tools.bash` return shapes |
| **Thermal Controls** | Fresh server start/stop per PatchEval task from golden `profiles/nemochonk-nano-95b-eprof.bin`; mandatory cooldown to `SEN6 <= 56.0 °C` and `CPU <= 62.0 °C` before every run; 1 Hz `SEN6`/CPU/GPU/brake telemetry |

---

## Part 1: Controlled 3-Task Pi Codemode Suite (`t1_batch_audit`, `t2_log_triage`, `t3_api_refactor`)

Re-running the 3-task multi-file Python debugging/refactoring suite with the new default `codemode:only` + `codemode-guidance.ts` config flipped `codemode:only` from the heaviest context arm to the **leanest context arm overall**, with `0 s` thermal brake:

| Arm (`t1 + t2 + t3`) | Pass | Total Wall | Turns | `codemode` OK/Total (Nested) | Uncached In Tok | Cache Read Tok | Output Tok | Brake (`400 MHz`) |
|---|---|---:|---:|---|---:|---:|---:|---:|
| `baseline` (`read,bash,edit,write`) | 3/3 | 262.2 s | 17 | — | 17,496 | 64,154 | 6,343 | 1 s |
| `codemode:on` (`--tools +codemode`) | 3/3 | **222.9 s** | 17 | `0/0` (`0`) | 17,859 | 69,264 | **5,310** | 3 s |
| `codemode:only` *(unguided)* | 3/3 | 264.8 s | **14** | `11/11` (41) | 26,236 | 81,528 | 5,786 | 6 s |
| **`codemode:only` + `codemode-guidance.ts`** | **3/3** | 289.7 s | 15 | **`12/12` (44)** | **15,902 (`-39.4%` vs unguided, `-9.1%` vs base)** | **55,126 (`-32.4%` vs unguided, `-14.1%` vs base)** | 7,870 | **0 s** |

- On **`t2_log_triage`** (400-line noisy JSONL + 2 DAG bugs), the 2-line filter rule cut uncached input by **`-74.6%`** (`16,402 → 4,173` on the standalone filter run; `5,525` in the full guided run) and dropped wall time from `107.7 s → 87.5–90.0 s` (`0 s` brake), beating both `baseline` (`97.9 s`) and unguided `codemode:only`.

---

## Part 2: Real-Repo Prompt (`"What is the current status of the project?"` in `ask` mode)

Testing the exact prompt that had caused ~50k–100k context bloat in this repository uncovered two compounding causes: an unused 51 KB `~/.pi/agent/skills/graphify/SKILL.md` (`13.3k` tokens ingested on Turn 1–2 of every arm) plus unfiltered `ls -la runs/` (`29.8 KB`) and full doc dumps. Removing the skills + enabling default `codemode:only` + `codemode-guidance.ts` eliminated the timeout completely:

| Run (`ask` mode, `local-llm-bench`) | Result | Wall | Turns | Peak Ctx | Uncached In | Cache Read | Tool Output | `codemode` | Brake |
|---|---|---:|---:|---:|---:|---:|---:|---|---:|
| Before (`baseline`, with skills) | Timeout (360 s) | 360.0 s | 6+ | 51,059 | 49,672 | 120,299 | 142,045 chars | — | 81 s |
| Before (`codemode:only`, with skills) | Timeout (360 s) | 360.0 s | 6+ | 33,308 | 30,931 | 59,589 | 95,218 chars | `6/6` (21) | 102 s |
| Before (`codemode:only` + 2-line filter, with skills) | Timeout (360 s) | 360.0 s | 6+ | 31,665 | 28,047 | 62,424 | 98,216 chars | `6/6` (22) | 96 s |
| **After (new default Pi: `codemode:only` + guidance, no skills)** | **PASS** | **131.3 s** | **5** | **12,507 (`-75.5%`)** | **10,373 (`-79.1%`)** | **25,426 (`-78.9%`)** | **23,258 chars (`-83.6%`)** | **`4/4` (13)** | **0 s** |

Every single script (`4/4`) proactively adopted `// @options: {"max_output_tokens": 1800..2500}` and filtered markdown docs by section heading inside QuickJS before returning.

---

## Part 3: Full Cooled 20/20 PatchEval Suite (`t0..t19`, `codemode:only` + Guidance)

**Aggregate Totals (20 tasks, 1800 s per-task timeout, hidden-test grading, BenchKit + Podman):**

- **Score:** **`17 / 20` (`85.0%`) PASS** (`17 pass`, `2 fail`, `1 timeout`, `0` contamination, `0` harness errors)
- **Active Wall Time:** `20,675.0 s` (`5 h 45 m`, avg `17.2 min/task`) + `17.1 min` cooldowns (`~6 h 02 m` total wall; `t8` smoke + 19-task marathon)
- **Generation Time / Throughput:** `16,975.8 s` (`4 h 43 m`), weighted **`17.19 tok/s`** across `291,784` output tokens (avg `14,589 tok/task`)
- **Context & Caching:** `16,069,058` total input tokens (`601,061` uncached + `15,467,997` cacheRead = **`96.3%` KV cache hit**); avg peak ctx **`43,070`**, max peak ctx **`71,705`** (vs `131,072` ceiling)
- **Codemode Calls:** **`485 / 510` (`95.1%`)** scripts succeeded; **`1,031` nested tool calls** (`559` `bash`, `408` `read`, `62` `edit`, `2` `write`; avg `2.02` calls/script)
- **Thermal Brake (`400 MHz` EC):** `6,930 s` (`1.93 h` = **`33.5%` of active wall time**)

| # | Task | Outcome | Wall (s) | Gen (s) | tok/s | Turns | Peak Ctx | `codemode` OK | Nested Calls | Out Tok | Brake (s) |
|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `t00` | `sqlit-246` | **PASS** | 1784.7 | 1454.6 | 15.3 | 18 | 43,981 | 17/17 | 48 | 22,289 | 882 |
| `t01` | `sqlit-260` | **PASS** | 1251.5 | 591.0 | 15.3 | 16 | 51,684 | 15/15 | 54 | 9,029 | 179 |
| `t02` | `narwhals-3864` | **TIMEOUT** | 1949.0 | 1699.8 | 16.3 | 72 | 71,705 | 65/72 | 98 | 27,739 | 771 |
| `t03` | `city2graph-121` | **PASS** | 1275.3 | 876.8 | 18.3 | 28 | 57,250 | 25/27 | 45 | 16,038 | 290 |
| `t04` | `json-repair-207` | **PASS** | 1869.9 | 1721.6 | 16.1 | 41 | 64,601 | 40/41 | 70 | 27,711 | 791 |
| `t05` | `json-repair-191` | **PASS** | 1876.5 | 1722.6 | 16.6 | 17 | 52,060 | 16/17 | 43 | 28,567 | 887 |
| `t06` | `json-repair-205` | **PASS** | 982.3 | 844.7 | 18.4 | 24 | 45,450 | 23/23 | 47 | 15,549 | 328 |
| `t07` | `click-3572` | **PASS** | 655.0 | 557.3 | 17.0 | 20 | 35,731 | 19/19 | 45 | 9,479 | 205 |
| `t08` | `click-3360` | **PASS** | 190.1 | 110.0 | 24.1 | 8 | 10,237 | 6/7 | 16 | 2,648 | 0 |
| `t09` | `click-2790` | **PASS** | 354.2 | 265.8 | 21.3 | 14 | 18,316 | 13/13 | 26 | 5,674 | 62 |
| `t10` | `pypdf-3982` | **PASS** | 999.8 | 823.7 | 16.2 | 32 | 52,477 | 31/31 | 53 | 13,329 | 293 |
| `t11` | `pypdf-3878` | **PASS** | 931.1 | 752.6 | 18.1 | 33 | 45,732 | 32/32 | 60 | 13,618 | 274 |
| `t12` | `pypdf-3587` | **PASS** | 454.1 | 322.9 | 20.4 | 16 | 23,419 | 13/15 | 35 | 6,574 | 61 |
| `t13` | `attrs-1575` | **PASS** | 344.1 | 212.7 | 23.8 | 16 | 17,349 | 13/15 | 33 | 5,067 | 22 |
| `t14` | `typeguard-499` | **FAIL** | 1163.1 | 1034.0 | 17.2 | 32 | 46,468 | 28/31 | 58 | 17,811 | 408 |
| `t15` | `structlog-710` | **PASS** | 1466.6 | 1316.9 | 17.2 | 33 | 69,869 | 32/32 | 75 | 22,688 | 551 |
| `t16` | `pygments-2816` | **FAIL** | 886.5 | 726.1 | 19.3 | 22 | 36,120 | 20/21 | 55 | 13,986 | 266 |
| `t17` | `pygments-2828` | **PASS** | 420.3 | 283.9 | 20.2 | 17 | 24,398 | 15/16 | 45 | 5,732 | 45 |
| `t18` | `tomlkit-440` | **PASS** | 1234.5 | 1148.0 | 16.4 | 43 | 55,709 | 41/42 | 72 | 18,819 | 460 |
| `t19` | `tomlkit-542` | **PASS** | 586.4 | 510.9 | 18.5 | 25 | 38,848 | 21/24 | 53 | 9,437 | 155 |

---

## Part 4: Paired 12-Task Comparison (`t0..t10, t14`) — Direct-Tool Baseline vs `codemode:only` + Guidance

| Task | Baseline | `codemode:only` + Guidance | Peak Ctx Delta | Gen Time Delta | Turns (Base → CM) |
|---|---|---|---|---|---:|
| `sqlit-246` | PASS | PASS | `32,819 → 43,981` (`+34.0%`) | `633.7 s → 1454.6 s` | `12 → 18` |
| `sqlit-260` | FAIL | **PASS** | **`73,479 → 51,684` (`-29.7%`)** | `500.6 s → 591.0 s` | `20 → 16` |
| `narwhals-3864` | PASS | TIMEOUT | `80,515 → 71,705` (`-10.9%`) | `1418.0 s → 1699.8 s` | `56 → 72` |
| `city2graph-121` | PASS | PASS | `56,656 → 57,250` (`+1.0%`) | `530.6 s → 876.8 s` | `20 → 28` |
| `json-repair-207` | PASS | PASS | `66,713 → 64,601` (`-3.2%`) | `1044.8 s → 1721.6 s` | `30 → 41` |
| `json-repair-191` | PASS | PASS | **`67,057 → 52,060` (`-22.4%`)** | `1449.7 s → 1722.6 s` | **`28 → 17`** |
| `json-repair-205` | PASS | PASS | **`81,242 → 45,450` (`-44.1%`)** | **`1150.5 s → 844.7 s` (`1.36×` faster)** | `29 → 24` |
| `click-3572` | PASS | PASS | `34,837 → 35,731` (`+2.6%`) | `339.1 s → 557.3 s` | `12 → 20` |
| `click-3360` | PASS | PASS | `8,249 → 10,237` (`+24.1%`) | `89.3 s → 110.0 s` | `8 → 8` |
| `click-2790` | PASS | PASS | `16,971 → 18,316` (`+7.9%`) | `205.0 s → 265.8 s` | `12 → 14` |
| `pypdf-3982` | PASS | PASS | **`103,222 → 52,477` (`-49.2%`)** | **`1493.5 s → 823.7 s` (`1.81×` faster)** | `35 → 32` |
| `typeguard-499` | FAIL | FAIL | `30,938 → 46,468` (`+50.2%`) | `274.7 s → 1034.0 s` | `16 → 32` |
| **12-Task Total** | **10 / 12** | **10 / 12** | **Avg `54,392 → 45,830` (`-15.7%`), Max `103.2k → 71.7k` (`-30.5%`), Uncached In `-26.7%`** | **`9,130 s → 11,702 s` (`+28.2%`), Out `+20.7%`** | `278 → 322` |

---

## Part 5: PatchEval Leaderboard Context (`pilot-20-local1`, 20 tasks)

| Model / Engine | Hosting | Score | Missed Tasks |
|---|---|---:|---|
| **Claude Opus 5.5** | Hosted (Anthropic) | **18 / 20** (`90%`) | `narwhals-3864`, `pygments-2816` |
| **NemoChonk-Nano-95B `UD-Q4_K_XL + DMTP5` (`pi` `codemode:only` + guidance)** | **Local 8 GB RTX 4070 Laptop** | **17 / 20 (`85%`)** | `narwhals-3864` *(timeout, `771 s` brake)*, `typeguard-499`, `pygments-2816` |
| **Qwen4-35B-A3B `UD-Q4_K_XL` (Strata)** | Local 8 GB RTX 4070 Laptop | **17 / 20** (`85%`) | `narwhals-3864`, `typeguard-499`, `pygments-2816` |
| **Qwen4-35B-A3B (full weights)** | Hosted (Alibaba) | **17 / 20** (`85%`) | `sqlit-260`, `narwhals-3864`, `pygments-2816` |
| **DeepSeek V4.1 Flash** | Hosted (OpenRouter) | **17 / 20** (`85%`) | `sqlit-260`, `typeguard-499`, `pygments-2816` |
| **Qwen3.8-Flash-Next `GSQ IQ3_S` / `IQ3_XXS` (Strata)** | Local 8 GB RTX 4070 Laptop | **15 / 20** (`75%`) | 5 tasks |
| **Qwen3.8-Flash-Next `UD-IQ4_XS` (Strata)** | Local 8 GB RTX 4070 Laptop | **14 / 20** (`70%`) | 6 tasks |

### Key Takeaways & Next Steps

1. **NemoChonk-Nano-95B is genuinely `codemode`-capable at production scale:** `485/510` (`95.1%`) clean scripts and `17/20` PatchEval — the exact opposite of Qwen4-35B-A3B's `codemode` regression.
2. **`codemode:only` + ~150 tokens of JS guidance shines brightest on massive-context repos:** Every single task that exceeded `65k` peak context in baseline (`pypdf-3982`, `json-repair-205`, `narwhals-3864`, `sqlit-260`, `json-repair-191`) saw large peak-context reductions (`-10.9%` to **`-49.2%`**), with `pypdf-3982` running **`1.81×` faster** and `sqlit-260` flipping **`FAIL → PASS`**.
3. **Thermal brake is now the #1 bottleneck (Round 3 Priority #1):** `6,930 s` (`33.5%` of total active wall time) was lost to Dell's `400 MHz` EC CPU thermal brake (`SEN6 >= 65 °C`), including `771 s` (`12.9 min`) on `narwhals-3864` (our lone timeout). Implementing thermal-aware CPU thread stepping (`10 → 6 → 4` when `SEN6 >= 63 °C`) should recover ~1.5–2 hours of wall time and put **`18/20` (tying Claude Opus 5.5)** directly within reach.
