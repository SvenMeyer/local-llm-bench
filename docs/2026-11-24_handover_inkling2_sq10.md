# Handover: Inkling 2 Mini `SQ-10` Benchmark on Strata `0.2.21`

**Date:** 2026-11-24 (22:53 AEDT)  
**Workspace:** `/home/sum/Downloads/AI-Runtime`  
**Git branch:** `main` (clean at `6f30570` / tag `v1.0.0`, `origin/main` synced; previous XPS 15 thermal handover is [2026-11-24_handover_neon.md](2026-11-24_handover_neon.md))

---

## 1. Current State & Where We Left Off

- **Strata updated to `v0.2.21`** (`strata 0.2.21`, `engine 0.1.67`, `control 0.1.67`, `strata-inkling 0.1.67` installed). Strata is **stopped**.
- **System state:** 100% stock clean cold boot (`EC reg 0x32 = 0`, `INTC10A0:00/uuids/current_uuid = INVALID`, `thermald` disabled, `PL1_msr = PL1_mmio = 115 W`, stock GPU clocks, `balanced` profile, kernel `6.18.63-3-MANJARO`, NVIDIA `620.70.06`, `gpu_unlock` loaded).
- **Already benchmarked:** `unsloth/Inkling-2-Mini-UD-Q4_K_M.gguf` (`15.47 GiB`, `32k`, `--draft off`) → `21.43 t/s` unbraked R1, `14.81 t/s` braked R2 (`17.51 t/s` overall, hit XPS 15 `400 MHz + PCIe Gen 1` brake for `58 s`). Recorded in [2026-11-24_benchmark_inkling2_mini_strata_0221.md](2026-11-24_benchmark_inkling2_mini_strata_0221.md).
- **In progress (downloading at 40 Mbit/s = `5 MB/s`):**
  - Target folder: `/home/sum/.cache/lm-studio/models/strata-engine/Inkling-2-Mini-Strata/`
  - Companion files (`SHA256SUMS.txt`, `config.json`, `tokenizer.json`, `tokenizer_config.json`, `special_tokens_map.json`, `chat_template.jinja`) are **already downloaded**.
  - `Inkling-2-Mini-SQ-10.strata` (`10,471,526,400` bytes = `10.47 GB`, native Strata format with **DSpark Block-8 built in**, `92.35%` next-token match) started downloading at `22:50` (~35 min total at `5 MB/s`).

---

## 2. Exact Next Steps (Start Here in New Context)

### Step 1: Verify (or Resume) the `SQ-10` Download & Checksum
```bash
cd /home/sum/.cache/lm-studio/models/strata-engine/Inkling-2-Mini-Strata
ls -lh Inkling-2-Mini-SQ-10.strata   # expected: 10,471,526,400 bytes (9.8G)
# If incomplete or stopped, resume cleanly at 40 Mbit/s:
curl -fSL -C - --limit-rate 5M --progress-bar \
  -o Inkling-2-Mini-SQ-10.strata \
  "https://huggingface.co/strata-engine/Inkling-2-Mini-Strata/resolve/main/Inkling-2-Mini-SQ-10.strata"
# Verify SHA256:
grep 'Inkling-2-Mini-SQ-10.strata' SHA256SUMS.txt | sha256sum -c -
```

### Step 2: Launch `Inkling-2-Mini SQ-10` (No `sudo` Needed)
Check `--plan` first if desired, then launch (`--context 32k`; if VRAM is tight for DSpark, also test `--context 16k` or `--kv q4_0`!):
```bash
~/.local/bin/strata launch \
  --model-path /home/sum/.cache/lm-studio/models/strata-engine/Inkling-2-Mini-Strata/Inkling-2-Mini-SQ-10.strata \
  --model sq-10 \
  --family inkling-2-mini \
  --context 32k \
  --vision off \
  --tune skip \
  --access local \
  --port 8099 \
  --no-api-key \
  --yes \
  --no-tui \
  --restart
```
*(Note from `v0.2.21` release notes: first start of a new setup may take ~3 min longer for the DSpark drafter check. Inspect the engine log `/home/sum/.local/state/strata/launch/sq-10-32k.engine.log` to verify `DSpark` VRAM allocation, expert split GPU/CPU, and whether DSpark turned on!)*

### Step 3: Benchmark `SQ-10` (Standard Prompts + Thermal Telemetry)
1. **Run 1 (Stock clean boot, `balanced`, `EC reg 0x32 = 0`):**
   - Run at least **2–4 rounds** (or 8 rounds if checking sustained steady state) of the standard 3-prompt harness (`code`, `prose`, `agent` from [strata-throttle-trace.py](../scripts/strata-throttle-trace.py), `max_tokens=700`, `seed=7`), logging per-second `SEN6`, `SKIN`, `pmax`, `GPU W`, `GPU clocks`, `PCIe Gen`, and keeping a `SEN6 >= 68 °C` auto-stop guard active.
   - Check:
     - Did DSpark enable (`DSpark took >0 MiB` in engine log)? If not at `32k` `int8`, retry with `--kv q4_0` or `--context 16k` to free ~400–600 MiB VRAM for DSpark!
     - Does `SQ-10` achieve `30–40+ t/s` unbraked?
     - Does `SQ-10` run cooler than `UD-Q4_K_M`, or does it still hit the `SKIN 59 °C / SEN6 62–65 °C` EC brake?
2. **Run 2 (Optional — if `SQ-10` still hits the EC brake at stock power):**
   - Ask the user to start our validated safe clean-boot preset (requires `sudo`):
     ```bash
     sudo /home/sum/Downloads/AI-Runtime/sen6-test-gpu-cpu-cap.sh
     ```
     *(Defaults: `GPU <= 1200 MHz`, `VRAM <= 5501 MHz`, `CPU = 24 W` → `48.4 W` total, `0` EC brakes, `EC reg 0x32 = 0` untouched; `Ctrl-C` restores stock.)*
   - Re-run the sustained `SQ-10` trace to measure steady brake-free `t/s` and compare directly against `Qwen3.8-Flash-Next IQ3_S` (`20.35 t/s` steady).
3. **Record all results** in [2026-11-24_benchmark_inkling2_mini_strata_0221.md](2026-11-24_benchmark_inkling2_mini_strata_0221.md), and stop Strata cleanly (`~/.local/bin/strata launch --stop`).

---

## 3. Standing Constraints & Reminders
- **User runs all `sudo` commands:** Never run `sudo` directly; write commands to scripts or give exact commands with risk/undo.
- **Keep `EC reg 0x32 = 0`:** Do NOT run `thermald --adaptive` or enable `thermald.service`.
- **Hardware longevity:** Avoid long uncapped stress runs on out-of-warranty hardware; always keep the `SEN6 >= 68 °C` guard active during sustained traces.
- **Public repo hygiene:** Repo `origin` (`SvenMeyer/xps15-9530-inference`, `main`) is **PUBLIC** — commit/push only when the user asks, and never stage UUIDs, serial numbers, or raw debug logs.
