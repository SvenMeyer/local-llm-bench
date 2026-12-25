# Fresh-Session Handover — `xps15-9560` (Strata `v0.2.42` Upgrade & EC / Charging / Touchpad Diagnostics)

> **Startup context rule (lazy-load only):** Read **only this file** at session start when working on `xps15-9560`. Note: as of 2026-12-25 15:11 AEDT, `xps15-9560` is **powered off** pending physical battery/EC inspection.

## 1. Machine Baseline & Current Software State
- **Host:** Dell XPS 15 9560 (BIOS `1.13.0` — **do NOT update**, pre-1.18 allows undervolting) · Intel Core i7-7700HQ (4c/8t AVX2) · 31 GiB DDR4 (0 swap) · NVIDIA GeForce GTX 1050 Mobile **4 GiB** (`sm_61` Pascal, PCIe Gen 3 x16 @ `13.0–13.1 GB/s`) · Samsung SSD 990 PRO 1TB NVMe · Manjaro Linux (KDE Plasma Wayland + SDDM, LUKS manual passphrase, Secure Boot disabled).
- **Kernels installed:**
  - **`linux618` (`6.18.68-1` LTS)** + **`linux618-nvidia-580xx` (`580.196.11-2`)** — installed today via `sudo mhwd-kernel -i linux618` and verified booting cleanly with NVIDIA GTX 1050 (`4,023 MiB` free).
  - **`linux73` (`7.3.9-1`)** + `linux73-nvidia-580xx` (`580.196.11-2`) — still installed as GRUB top default (`GRUB_SAVEDEFAULT=false` not yet changed).
- **Strata `v0.2.42` installed & deployed as default:**
  - Engine: `~/DEV/AI/engines/strata-q4-lite-0.1.94-cuda12/` (`BUILD.json`: `archs 60;61;70;75;80;86;90;120;89`, CUDA 12.9, bundled `libcudart.so.12` / `libcublas.so.12`). Previous `0.1.84` kept alongside for rollback.
  - Control: `~/.local/share/strata/control/0.1.94/`.
  - Launcher updated in repo ([`xps15-9560/launchers/serve-qwen4.sh`](../launchers/serve-qwen4.sh)) and deployed to `xps15-9560:~/DEV/AI/serve-qwen4.sh`.
- **Touchpad PM/sleep rules installed on `xps15-9560`** (verified active on `6.18.68-1` boot: both `0000:00:15.1` and `i2c_designware.1` stay `power/control=on`, `runtime_status=active`):
  - `/etc/udev/rules.d/99-xps9560-touchpad-pm.rules`
  - `/usr/lib/systemd/system-sleep/99-xps9560-touchpad.sh` (`chmod +x`)
  - *(Not yet mirrored into `xps15-9560/config/` in repo.)*
- **Engines NOT suitable for `xps15-9560`:**
  - `jesdga95/basalt` — Blackwell (`sm_120`/`sm_121`) only.
  - `magnitudedev/magnitude` — CUDA floor is Ampere (`sm_80+`); Pascal Vulkan (no fp16) is explicitly unqualified/untested.
  - `NemoChonk-Nano-95B` — too large for 31 GiB RAM + 4 GiB VRAM.

---

## 2. Strata `v0.2.42` (`0.1.94`) Benchmark Summary (Qwen4-35B-A3B `GSQ-RCO-IQ3_XXS`)

Full report: [`2026-12-25_strata-v0242-qwen4-35b-bench.md`](2026-12-25_strata-v0242-qwen4-35b-bench.md). All 3 arms ran apples-to-apples on `16k int8` KV, DFlash-2 (`--spec 6`), `PLE_IO=direct`, cooled before every arm, `17*23 → 391` exact — **note: all 3 arms ran while EC had CPU clamped at `800 MHz` + GPU `P3` (`ac_online=0`)**:

| Arm | GPU Slots (Free) | Prefill Chunk | `p1` (52→160t) | `p2` (599→256t) | `p3` (85→256t, `T=0.7`) | Total Wall |
|---|---|---|---:|---:|---:|---:|
| `0.1.84-base` (`v0.2.34`) | `375` (`308 MiB`) | `512 → 256` | `12.2` PP · `11.4` TG (`60.8%` hit) | `51.5` PP · `13.3` TG (`65.3%` hit) | `30.2` PP · `11.4` TG (`67.9%` hit) | `74.59 s` |
| **`0.1.94-base` (`v0.2.42`, deployed)** | **`441` (+66)** (`292 MiB`) | **Full `512`** | **`14.5` PP · `12.6` TG** (`71.8%` hit) | **`118.9` PP (+131%) · `13.2` TG** (`79.2%` hit) | **`66.2` PP (+119%) · `12.2` TG** (`84.2%` hit) | **`62.85 s` (-15.7%)** |
| `0.1.94-tuned` (+ Ada `sm_89` flags) | `441` (`292 MiB`) | `auto: 512` | `14.2` PP · `13.6` TG (`72.5%` hit) | `116.1` PP · `12.0` TG (`78.0%` hit) | `60.9` PP · `11.2` TG (`83.2%` hit) | `66.19 s` |

- **Takeaways:** `0.1.94`'s automatic `--kv-resident 8192/16384` freed `0.08 GiB` VRAM (`+66` slots, `+11–16 pp` hit rate), kept full `512` prefill chunks (`2.2–2.3×` PP speedup), and self-calibrated `pcie_frac = 1.00`. Do **not** copy Ada `sm_89` env flags (`HC_SOA128`, `GDN_PIPE_T8`, `QSA_SPLIT_ATTN`, etc.) onto Pascal `sm_61`.

---

## 3. Hardware EC / Charging / Touchpad Fault Diagnostics (CRITICAL)

### Symptoms Observed Across BOTH Kernels (`7.3.9` AND `6.18.68-1` LTS)
1. **Dell Embedded Controller hangs repeatedly:**
   ```
   ACPI Error: AE_TIME, Returned by Handler for [EmbeddedControl]
   ACPI Error: Timeout from EC hardware or EC device driver
   ACPI Error: Aborting method \_SB.PCI0.LPCB.ECDV._Q66 due to previous error (AE_TIME)
   ```
   - Occurred on `7.3.9` (`14:23:19`) AND again on `6.18.68-1` (`15:01:21`) — **rules out a Linux kernel regression**.
2. **AC / Charging anomaly (both 130W barrel brick AND 180W Dell WD22TB4 Thunderbolt dock):**
   - BIOS (`F2`) showed `AC Adapter = 130W` and `AC - charging` after reseating the barrel cable.
   - In Linux (`6.18.68-1`), `AC/online = 1`, `BAT0/status = Charging`, `capacity = 94.0%` health (battery was replaced not long ago), **YET `upower -d` reported `energy-rate: 0 W`, `curr1: N/A`, `voltage: 11.812 V`**, and charge actually **dropped `72% → 71%`** over 10 minutes at idle.
   - Plugging in the **Dell WD22TB4 Thunderbolt dock** also showed `AC/online = 1`, `BAT0 = Discharging (79%)`, and fired `dell_wmi: Unknown key with type 0x0012 and code 0x0000` every 2–4 s.
3. **Permanent `800 MHz` CPU clamp (`BD_PROCHOT`) & fault-safe fans:**
   - Linux `intel_pstate` (`max_perf_pct=100`, `no_turbo=0`, `scaling_max=3.8 GHz`) and RAPL (`PL1=45 W, PL2=56 W`) are completely unlocked, yet all 8 threads stay pinned at **`800 MHz`** under load.
   - Both fans run at **`2,509 / 2,490 RPM`** despite CPU idling at `38 °C`.
4. **Touchpad freezes + phantom `Power key` event:**
   - Mechanically, left & right touchpad corners click solidly (no obvious physical bulge felt from top; battery was replaced fairly recently).
   - However, touchpad **did not work inside BIOS (`F2`)**, and in Linux at `15:01`:
     - `15:01:17` `DLL07BE:01 Touchpad: Touch jump detected`
     - `15:01:21` `ACPI Error: AE_TIME` (`_Q66`)
     - `15:01:24` `systemd-logind: Power key pressed short` (phantom EC event popped up the KDE Logout screen) → touchpad froze, keyboard still worked.
5. **Secondary minor boot annoyance (easy software fix):**
   - `tpm_tis MSFT0101:00: probe failed with error -1` → `systemd 262` waits **90 seconds** for `/dev/tpm0` & `/dev/tpmrm0` on every boot (`bootctl status`: `Secure Boot: disabled`, `TPM2 Support: firmware only, driver unavailable`, `Measured OS: no`).

---

## 4. Prioritized Next Steps for `xps15-9560`

1. **Physical bottom-cover inspection & AC-only isolation test (Torx T5):**
   - Open bottom cover while powered off & unplugged.
   - Inspect the replacement battery (`BAT0`), battery connector, touchpad ribbon cable, and DC-in jack cable for any swelling, loose seating, or heat discoloration.
   - **Key isolation test:** Unplug the **battery connector** from the motherboard, plug in the **130W barrel charger**, and boot **AC-only (no battery)**.
     - Check: (a) does touchpad work inside BIOS `F2` & Linux? (b) does CPU boost to `3.0–3.8 GHz` instead of `800 MHz`? (c) do `AE_TIME` EC errors disappear?
     - **If YES:** the replacement battery (or its BMS/cable) is faulty and hanging the Dell SMBus/EC!
     - **If NO (still `800 MHz` + `AE_TIME` + dead BIOS touchpad even with battery disconnected):** fault is on the motherboard EC / charging IC (`BQ24780S`) or DC-in jack.
2. **Eliminate the 90 s TPM boot wait & make `linux618` LTS sticky in GRUB** (once stable):
   ```bash
   ssh -t xps15-9560 'sudo bash -c '\''
   grep -q "systemd.tpm2_wait=0" /etc/default/grub || sed -i "s/tpm_tis.interrupts=0/tpm_tis.interrupts=0 systemd.tpm2_wait=0/" /etc/default/grub
   sed -i "s/^GRUB_SAVEDEFAULT=false/GRUB_SAVEDEFAULT=true/" /etc/default/grub
   update-grub
   '\'''
   ```
   *(Keep Secure Boot disabled — required for `nvidia-580xx` without custom signing keys.)*
3. **Once hardware EC / charging is healthy (no `AE_TIME`):**
   - Run an AC-powered `P0` / full-CPU-clock `0.1.94-base` spot benchmark (`Qwen4-35B-A3B GSQ-RCO-IQ3_XXS`, expected `~24–26+ tok/s` decode vs Dec 21's `21.9 tok/s`).
   - If CPU is still clamped at `800 MHz` *without* `AE_TIME` errors, inspect MSR `0x19C` / `0x1FC` (`BD_PROCHOT`) and sweep safe sustained RAPL limits (`PL1 = 20–25 W`, `PL2 = 30 W`) with 1 Hz VRM telemetry.
   - Mirror `/etc/udev/rules.d/99-xps9560-touchpad-pm.rules` and `/usr/lib/systemd/system-sleep/99-xps9560-touchpad.sh` into `xps15-9560/config/`.
