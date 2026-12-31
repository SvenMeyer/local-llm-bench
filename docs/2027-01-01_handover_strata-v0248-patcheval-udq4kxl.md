# Strata v0.2.48 Upgrade, PR Audit & Overnight Full-20 PatchEval (`UD-Q4_K_XL`, 2027-01-01)

- **Host:** Dell XPS 15 9530 · i7-13700H (6P/12t + 8E, `avx_vnni`) · 125 GiB DDR5 · RTX 4070 Laptop **8 GB** (`sm_89`, 35 W steady TDP, `gpu_unlock` active on `0000:01:00.0`, `secure-agents-vm.service` inactive).
- **Ambient:** `26.4 °C`, ceiling fan on (overnight `01:16–05:26 AEDT`).
- **Release:** `Niko1221/Strata v0.2.48` (`0ad1f3d24`, Feed `seq 174`, `Control 0.1.100`, `q4_lite 0.1.100`, `nemochonk 0.1.100`; `flash_next` remains `0.1.97`). `277` commits over `v0.2.47` (`89` Qwen4/`q4_lite`, `79` NemoChonk/`ncx`).
- **Controls:** **8-bit (`q8_0`/`int8`) KV cache + Flash Attention ON**, `--kv-resident 16384`, `DMTP-5`, `NCX_CPU_INT8=1`, `POWERCAP=1` (`g1050/PL1=19/t14`), `pi 1.12.0` `codemode:only` + guidance, **`--pi-timeout 3000` (50 min/task)**, `SEN6 <= 56 °C / CPU <= 62 °C` cooldown before every task.

---

## 1. Upstream PR Status (`@SvenMeyer`) & Local Build

| PR | Status in `v0.2.48` | Action Taken |
|---|---|---|
| **`#11636`** (`ncx`: single-pass serve prefill + `pp_max=8192`) | **SHIPPED** (`895a65121`) | Closed by `@Niko1221` with full commit attribution. |
| **`#11608`** (`ncx`: async bit-exact CPU `W1_R4` repack + `NCX_CPUX_FLAG_IMMUTABLE_W1`) | **SHIPPED** (`7e204fe3b`) | Closed by `@Niko1221` with full commit attribution. |
| **`#11442`** (`ncx`: GPU W2 8-elem zero-lane skip for GGUF IQ) | **SHIPPED** (`7adacc417`) | Closed by `@Niko1221` with full commit attribution. |
| **`#12706`** (`ncx`: internal linkage for `iq_plain`/`iq_vnni` helpers) | **`OPEN`** (`MERGEABLE`, `Intake/check: SUCCESS`) | No rebase needed (file unchanged in `v0.2.48`; preserved `5cbe55d16` verified by `@MarrasFederico` on GCC 15.2 / Core Ultra 7 155H). Replied with `v0.2.48` receipt (`#issuecomment-8256336704`). |

- **Worktree:** `~/DEV/AI/engines/Strata-v0248-ncx-best/build-ncx/ncx` (`sm_89-real`, `v0.2.48` `0ad1f3d24` + `f37533af5` CPU IQ multi-row grouping + `11b48bdd9` `#12706`).
- **Official binaries:** `Control 0.1.100`, `q4_lite 0.1.100`, `~/DEV/AI/engines/strata-nemochonk-official-0.1.100/strata-nemochonk`.
- **Verification:** `nc_unit_test: PASS`, `ncx_cpu_expert_test --iq-test: PASS`, `check_no_ggml.py` (`--sources` & binary): `CLEAN`, `check_no_mmq.py`: `CLEAN`, `check_isa_guard.py`: `0` `iq_vnni` violations (`0` not allowed on `ncx_cpu_expert_test`; official `0.1.100` still has `40`).
- **Launchers updated & smoke-tested (`391` PASS):**
  - `launchers/nemochonk-nano-95b-strata-serve.sh` (`UD-Q4_K_XL`, `VRAM 7,591 MiB`, `269 MiB` free, `428` hot slots, `#12645` hybrid short-prefill ON)
  - `launchers/nemochonk-nano-95b-gsq-rco-serve.sh` (`IQ3_S`, `VRAM 7,413 MiB`, `447 MiB` free)
  - `launchers/qwen4-35b-strata-official-serve.sh` (`q4_lite 0.1.100`, `VRAM 7,483 MiB`)
  - `launchers/qwen38-flash-next-strata-serve.sh` (`Control 0.1.100`)

---

## 2. Full 20-Task PatchEval Overnight Results (`UD-Q4_K_XL`, `v0.2.48-best`)

Raw logs & per-task telemetry: `runs/patcheval-udq4kxl-v0248-codemode-full20-overnight/`.

- **Headline:** **`17/20 PASS (85.0%)`**, `3` FAIL (`t01 sqlit-260`, `t14 typeguard-499`, `t16 pygments-2816`), **`0` TIMEOUTS**.
- **Wall time:** **`4h 10m`** total elapsed (`01:16–05:26 AEDT`); **`224.5 m`** active BenchKit wall (`175.7 m` gen, `22.1 m` prefill/request overhead).
- **Throughput & tokens:** **`26.56 t/s`** weighted stream (`24.4–29.4 t/s` per task), **`20.79 t/s`** aggregate, **`280.1k` output tokens**, **`517` turns**, **`1,504` tool calls**.
- **Thermal & VRAM:** `27.6 W` avg active GPU power, `SEN6` max `63.0 °C` (`53–56 °C` start), **`111 s` brake (`0.79%`)**, **`253–259 MiB` min free VRAM** across all 20 tasks.
- **Engine highlights:** `v0.2.48` `#12645` `SHORT_PREFILL_HYBRID` fired **161 times** (`346,123` CPU experts offloaded); the new `3000 s` (50 min) timeout directly rescued **`t04 json-repair-207`** (`PASS` in `32.7 m`, which would have timed out under `1800 s`).

### Matched `t00..t14` Comparison (`n=15`, identical `pi 1.12.0` `codemode:only` + `POWERCAP=1`)

| Arm (`t00..t14`, `n=15`) | Pass | Active Wall | Gen Time | Out Tok | Turns / Tool Calls | Stream TG | Agg TG | GPU W / `SEN6` max | Brake |
|---|---:|---:|---:|---:|---:|---:|---:|---|---:|
| `GSQ-RCO IQ3_S` (`v0.2.46`) | `13/15` | `347.8 m` (`5.80 h`) | `296.2 m` | `504.7k` | `849` / `2,112` | `28.40 t/s` | `24.19 t/s` | `28.9 W` / `63.0 °C` | `594 s` (`2.82%`) |
| `UD-Q4_K_XL` (`Track-A` legacy) | `13/15` | `256.1 m` (`4.27 h`) | `212.7 m` | `241.5k` | `446` / `1,254` | `18.92 t/s` | `15.71 t/s` | `26.3 W` / `63.0 °C` | `213 s` (`1.34%`) |
| **`UD-Q4_K_XL` (`v0.2.48-best`)** | **`13/15`** | **`185.7 m` (`3.10 h`)** | **`144.6 m`** | **`231.8k`** | **`414` / `1,203`** | **`26.71 t/s`** | **`20.81 t/s`** | **`27.6 W` / `63.0 °C`** | **`101 s` (`0.88%`)** |

**Key takeaway:** `UD-Q4_K_XL` on `Strata v0.2.48-best` is **`1.87×` faster end-to-end (`-46.6%` wall time)** than `GSQ-RCO IQ3_S` (`185.7 m` vs `347.8 m`) at the same `13/15` pass rate because its higher quantization quality (`~99.2` Kindex T1) cuts output tokens **`-54.1%`** (`231.8k` vs `504.7k`) and turns **`-51.2%`** (`414` vs `849`), while `#10604` + `#11636` + `#12645` bring real-agent decode to `26.71 t/s` (`+41.2%` vs Track-A `18.92 t/s`, within `-5.9%` of `IQ3_S`).

### Per-Task Breakdown (`t00..t19`, `UD-Q4_K_XL` `v0.2.48-best`)

| Task | Status | Active Wall | Gen Time | Out Tok | Turns | Stream TG | Agg TG | GPU W | `SEN6` max | Brake |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `t00 sqlit-246` | **PASS** | `11.4 m` | `7.0 m` | `11.3k` | `12` | `27.1 t/s` | `16.5 t/s` | `28.5 W` | `61.0 °C` | `2 s` |
| `t01 sqlit-260` | FAIL | `7.9 m` | `3.7 m` | `5.7k` | `12` | `25.6 t/s` | `12.0 t/s` | `27.2 W` | `61.0 °C` | `3 s` |
| `t02 narwhals-3864` | **PASS** | `24.5 m` | `21.7 m` | `34.9k` | `63` | `26.9 t/s` | `23.8 t/s` | `28.2 W` | `63.0 °C` | `27 s` |
| `t03 city2graph-121` | **PASS** | `19.7 m` | `12.9 m` | `21.9k` | `33` | `28.2 t/s` | `18.5 t/s` | `27.8 W` | `62.0 °C` | `6 s` |
| `t04 json-repair-207` | **PASS** | `32.7 m` | `29.2 m` | `46.3k` | `61` | `26.4 t/s` | `23.5 t/s` | `27.9 W` | `63.0 °C` | `43 s` |
| `t05 json-repair-191` | **PASS** | `11.1 m` | `8.6 m` | `14.2k` | `23` | `27.7 t/s` | `21.3 t/s` | `27.5 W` | `61.0 °C` | `6 s` |
| `t06 json-repair-205` | **PASS** | `15.4 m` | `12.2 m` | `19.7k` | `42` | `26.9 t/s` | `21.3 t/s` | `27.9 W` | `62.0 °C` | `4 s` |
| `t07 click-3572` | **PASS** | `7.6 m` | `6.4 m` | `10.0k` | `25` | `25.8 t/s` | `21.7 t/s` | `27.4 W` | `62.0 °C` | `2 s` |
| `t08 click-3360` | **PASS** | `2.7 m` | `1.6 m` | `2.4k` | `8` | `25.9 t/s` | `15.0 t/s` | `25.9 W` | `59.0 °C` | `1 s` |
| `t09 click-2790` | **PASS** | `5.9 m` | `4.8 m` | `8.4k` | `15` | `29.4 t/s` | `23.7 t/s` | `27.2 W` | `61.0 °C` | `1 s` |
| `t10 pypdf-3982` | **PASS** | `13.8 m` | `10.8 m` | `15.9k` | `34` | `24.7 t/s` | `19.2 t/s` | `27.7 W` | `62.0 °C` | `3 s` |
| `t11 pypdf-3878` | **PASS** | `13.9 m` | `11.5 m` | `18.2k` | `41` | `26.3 t/s` | `21.8 t/s` | `27.9 W` | `62.0 °C` | `1 s` |
| `t12 pypdf-3587` | **PASS** | `6.6 m` | `4.8 m` | `7.5k` | `13` | `26.4 t/s` | `18.9 t/s` | `27.5 W` | `61.0 °C` | `1 s` |
| `t13 attrs-1575` | **PASS** | `5.5 m` | `4.1 m` | `6.4k` | `15` | `26.3 t/s` | `19.3 t/s` | `27.1 W` | `60.0 °C` | `1 s` |
| `t14 typeguard-499` | FAIL | `6.9 m` | `5.6 m` | `9.0k` | `17` | `26.8 t/s` | `21.7 t/s` | `28.1 W` | `61.0 °C` | `0 s` |
| `t15 structlog-710` | **PASS** | `10.3 m` | `9.1 m` | `13.6k` | `32` | `24.9 t/s` | `22.1 t/s` | `27.7 W` | `62.0 °C` | `1 s` |
| `t16 pygments-2816` | FAIL | `9.8 m` | `7.4 m` | `12.1k` | `21` | `27.2 t/s` | `20.6 t/s` | `28.2 W` | `62.0 °C` | `2 s` |
| `t17 pygments-2828` | **PASS** | `6.2 m` | `4.1 m` | `6.5k` | `14` | `26.1 t/s` | `17.5 t/s` | `27.5 W` | `61.0 °C` | `2 s` |
| `t18 tomlkit-440` | **PASS** | `7.8 m` | `6.8 m` | `10.7k` | `23` | `26.4 t/s` | `22.7 t/s` | `27.3 W` | `61.0 °C` | `4 s` |
| `t19 tomlkit-542` | **PASS** | `4.7 m` | `3.7 m` | `5.4k` | `13` | `24.4 t/s` | `19.0 t/s` | `26.7 W` | `60.0 °C` | `1 s` |
