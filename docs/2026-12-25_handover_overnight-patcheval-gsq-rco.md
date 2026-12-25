# Overnight Handover — Full 20-Task PatchEval Quality Validation (`NemoChonk-Nano-95B GSQ-RCO`)

- **Prepared:** 2026-12-25 23:00 AEDT
- **Goal:** Run the full **20-task BenchKit PatchEval (`pilot-20-local1`, hidden-test grading, `pi` harness, `THINKING=high`, `1800 s` timeout/task)** on our verified `NemoChonk-Nano-95B` GSQ-RCO stack (`Strata v0.2.42` `ncx-best` + `POWERCAP=1` zero-brake `g975/PL1=19/t14`) to verify end-to-end agentic coding pass rate and total wall time against our previous baselines.
- **Recommended invocation:** Use `/goal` in a fresh session (or run the batch script directly in `tmux`) so all 20 cooled tasks complete unattended overnight and generate a final MD report + summary table.

---

## 1. Mandatory Pre-Flight Checks (Before Starting)

1. **Kernel GPU unlock (mandatory):**
   ```bash
   lsmod | grep gpu_unlock && cat /sys/module/gpu_unlock/parameters/targets
   ```
   Must show `0000:01:00.0`. Do **not** run if unloaded.
2. **Sudo-less powercap helper (`POWERCAP=1`):**
   ```bash
   sudo -n /usr/local/sbin/xps15-powercap status || sudo -n /usr/local/sbin/xps15-powercap reset
   ```
   Verify `POWERCAP=1` works without a password prompt (`g975 / PL1=19 / PL2=28 / vram=7001 / performance`).
3. **Podman + BenchKit + Dataset sanity check:**
   ```bash
   podman info >/dev/null && ls -d ~/DEV/AI/engines/datasets/patcheval-dataset/pilot-20-local1 ~/DEV/AI/engines/BenchKit
   ```
4. **Idle GPU check:**
   ```bash
   nvidia-smi --query-gpu=memory.used,memory.free,temperature.gpu --format=csv,noheader
   ```
   Should show ~`38 MiB` used / `7823 MiB` free.

---

## 2. Exact Run Commands & Expected Wall Time

### Primary Run — `GSQ-RCO-IQ3_XXS` (`37.01 GB`, `1,574` VRAM slots, our daily speed champion)
```bash
python3 bench/nemochonk-gsq-patcheval-batch.py \
  --quant iq3xxs \
  --tasks 0-19 \
  --powercap 1 \
  --gpu-clk 975 \
  --pi-timeout 1800 \
  --skip-done
```
- **Expected wall time:** **~1.5–2.5 hours** (`20 tasks × ~4–7 min/task` including `~30–60 s` cooldown to `SEN6 <= 56 °C / CPU <= 62 °C` between tasks).
- **Resume-safe:** Re-running with `--skip-done` and `--out-dir <existing_dir>` cleanly resumes from any interrupted task.
- **Per-task controls enforced automatically by `bench/nemochonk-gsq-patcheval-batch.py`:**
  - Fresh server start/stop per task via [`launchers/nemochonk-nano-95b-gsq-rco-serve.sh`](../launchers/nemochonk-nano-95b-gsq-rco-serve.sh) (`128K q8_0` KV, Flash Attention ON, `DMTP-5`, `NCX_SPEC_SAMPLED=1`, `NCX_IQ_W1_R4=1`, `v0.2.42` native embedded prior).
  - Strict cooldown to **`SEN6 <= 56.0 °C` AND `CPU <= 62.0 °C`** before every task.
  - 1 Hz telemetry logged per task (`SEN6`, `CPU`, `pmax` 400 MHz brake seconds, `GPU W`, `VRAM free`, `spd5118` DIMM max).
  - Automatic `xps15-powercap reset` on every task exit / failure.

### Optional Second Run (if overnight time permits) — `GSQ-RCO-IQ3_S` (`39.97 GB`, `99.9%` recovery, tightest token budget)
```bash
python3 bench/nemochonk-gsq-patcheval-batch.py \
  --quant iq3s \
  --tasks 0-19 \
  --powercap 1 \
  --gpu-clk 975 \
  --pi-timeout 1800 \
  --skip-done
```
- **Expected wall time:** **~1.5–2.5 hours** (`IQ3_S` burned `-11%` fewer tokens than `IQ3_XXS` on `agent8`, finishing slightly faster overall despite `-2.5 t/s` raw decode).

---

## 3. Reference Baselines & Decision Criteria

| Model / Stack (Same `pilot-20-local1`, `THINKING=high`, `1800 s` cap) | PatchEval Score | Typical Speed | Brake % | Notes |
|---|---:|---:|---:|---|
| **`NemoChonk-Nano-95B` `UD-Q4_K_XL` (`Strata-track-a` + `POWERCAP=1`)** | **`18/20`** *(17/20 stock)* | `22–24 tok/wall_s` | `0.0%` | Current PatchEval quality champion (`53.4 GB`, `529` slots) |
| **`Qwen4-35B-A3B` `GSQ-RCO IQ3_XXS` (Strata `q4_lite`)** | **`16/20`** | `~70–88 t/s` | `<11%` | Daily fast coding driver |
| *Hosted DeepSeek-V4.1-Flash (cloud ref)* | *`17/20`* | *`264 t/s`* | *—* | Reference ceiling |

**Promotion criteria:**
- **`>= 18/20` PASS on `IQ3_XXS`** (with `<= 1%` brake and faster wall time than `UD-Q4_K_XL`) → **`IQ3_XXS` officially supersedes `UD-Q4_K_XL` on both speed AND PatchEval quality**; can archive/retire `Strata-track-a` as fallback only.
- **`16–17/20` on `IQ3_XXS`** → run `IQ3_S` (`99.9%` recovery, `DeepSWE 69.91` vs `69.03`) to see if `IQ3_S` hits `>= 18/20`.
- **Inspect any `FAIL` / `TIMEOUT` task logs** (`runs/benchkit-patcheval-nemochonk-95b-gsq-*.log` + `t*-result.json`) to distinguish genuine reasoning errors vs token-budget / tool-call / container flakiness.

---

## 4. Deliverables Expected After Completion

1. Save a concise report in `docs/2026-12-26_benchmark_nemochonk-gsq-patcheval20.md` comparing `IQ3_XXS` (and `IQ3_S` if run) vs `UD-Q4_K_XL` (`18/20`) and `Qwen4` (`16/20`) — including per-task `PASS/FAIL/TIMEOUT`, wall time, weighted `eng_tg`, VRAM free min, `SEN6 max`, and `brake %`.
2. Update `docs/2026-12-25_handover_fresh-session.md` (or create a fresh `2026-12-26` handover) and `MODELS-HOW-TO-START.md` with the verified PatchEval score.
3. Confirm the server is stopped (`./launchers/nemochonk-nano-95b-gsq-rco-serve.sh stop`) and GPU is idle (`38 MiB`) + `xps15-powercap` reset when finished.
