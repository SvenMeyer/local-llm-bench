#!/usr/bin/env python3
"""Crash-safe 1 Hz thermal/power/clock telemetry logger for xps15-9560 (fsync every row)."""
import glob, os, signal, subprocess, sys, time
from datetime import datetime

OUT = sys.argv[1]
INTERVAL = float(sys.argv[2]) if len(sys.argv) > 2 else 1.0
RUNNING = True

def _stop(*_):
    global RUNNING
    RUNNING = False

signal.signal(signal.SIGTERM, _stop)
signal.signal(signal.SIGINT, _stop)

def read_txt(path):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return ""

# Discover thermal zones by type
tz_map = {}
for p in sorted(glob.glob("/sys/class/thermal/thermal_zone*")):
    t = read_txt(f"{p}/type")
    if t:
        tz_map[t] = f"{p}/temp"

# Discover hwmon for dell_smm and BAT0
hw_dell = ""
hw_bat = ""
for p in sorted(glob.glob("/sys/class/hwmon/hwmon*")):
    name = read_txt(f"{p}/name")
    if name == "dell_smm":
        hw_dell = p
    elif name == "BAT0":
        hw_bat = p

ac_path = next(iter(glob.glob("/sys/class/power_supply/AC*/online")), "")
bat_status_path = next(iter(glob.glob("/sys/class/power_supply/BAT*/status")), "")

TZ_COLS = ["x86_pkg_temp", "B0D4", "pch_skylake", "SEN2", "SEN3", "SEN4", "TMEM", "GEN1", "GEN2"]
HEADER = [
    "ts", "gpu_temp_c", "gpu_clk_mhz", "gpu_pstate", "gpu_util_pct", "vram_mib",
    "cpu_mhz_avg", "cpu_mhz_min", "fan1_rpm", "fan2_rpm",
    "ac_online", "bat_status", "bat_v", "bat_a", "bat_w", "ram_avail_mib",
] + [f"tz_{k}" for k in TZ_COLS] + [f"dell_t{i}" for i in range(1, 10)]

def sample_gpu():
    try:
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=temperature.gpu,clocks.gr,pstate,utilization.gpu,memory.used",
             "--format=csv,noheader,nounits"],
            timeout=2, text=True
        ).strip()
        parts = [x.strip() for x in out.split(",")]
        return parts if len(parts) == 5 else ["", "", "", "", ""]
    except Exception:
        return ["", "", "", "", ""]

def sample_cpu_mhz():
    vals = []
    for p in glob.glob("/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq"):
        v = read_txt(p)
        if v.isdigit():
            vals.append(int(v) / 1000.0)
    if not vals:
        return "", ""
    return f"{sum(vals)/len(vals):.0f}", f"{min(vals):.0f}"

def sample_ram_avail():
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return str(int(line.split()[1]) // 1024)
    except OSError:
        pass
    return ""

def mc_to_c(v):
    try:
        return f"{int(v)/1000.0:.1f}"
    except ValueError:
        return ""

with open(OUT, "a", buffering=1) as fh:
    if fh.tell() == 0:
        fh.write(",".join(HEADER) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
    while RUNNING:
        t0 = time.monotonic()
        ts = datetime.now().astimezone().isoformat(timespec="seconds")
        gpu = sample_gpu()
        c_avg, c_min = sample_cpu_mhz()
        fan1 = read_txt(f"{hw_dell}/fan1_input") if hw_dell else ""
        fan2 = read_txt(f"{hw_dell}/fan2_input") if hw_dell else ""
        ac = read_txt(ac_path) if ac_path else ""
        bstat = read_txt(bat_status_path) if bat_status_path else ""
        bv_raw = read_txt(f"{hw_bat}/in0_input") if hw_bat else ""
        ba_raw = read_txt(f"{hw_bat}/curr1_input") if hw_bat else ""
        bv = f"{int(bv_raw)/1000.0:.2f}" if bv_raw.lstrip("-").isdigit() else ""
        ba = f"{int(ba_raw)/1000.0:.2f}" if ba_raw.lstrip("-").isdigit() else ""
        bw = f"{(int(bv_raw)/1000.0)*(int(ba_raw)/1000.0):.1f}" if bv and ba else ""
        ram = sample_ram_avail()
        tzs = [mc_to_c(read_txt(tz_map[k])) if k in tz_map else "" for k in TZ_COLS]
        dells = [mc_to_c(read_txt(f"{hw_dell}/temp{i}_input")) if hw_dell else "" for i in range(1, 10)]
        row = [ts] + gpu + [c_avg, c_min, fan1, fan2, ac, bstat, bv, ba, bw, ram] + tzs + dells
        fh.write(",".join(row) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
        dt = time.monotonic() - t0
        if dt < INTERVAL and RUNNING:
            time.sleep(INTERVAL - dt)
