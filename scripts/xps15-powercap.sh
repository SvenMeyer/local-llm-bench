#!/usr/bin/env bash
# Safe, bounded power/clock tuning helper for Dell XPS 15 9530 (RTX 4070 Laptop + i7-13700H).
# Keeps EC reg 0x32 = 0 and 100% stock hardware thermal protection untouched.
# Intended to be installed as root-owned /usr/local/sbin/xps15-powercap (0755)
# with optional sudoers NOPASSWD entry for automated benchmarking.
set -euo pipefail

RAPL_MSR="/sys/class/powercap/intel-rapl:0"
RAPL_MMIO="/sys/class/powercap/intel-rapl-mmio:0"
PROF_PATH="/sys/firmware/acpi/platform_profile"
NO_TURBO_PATH="/sys/devices/system/cpu/intel_pstate/no_turbo"

die() { echo "ERROR: $*" >&2; exit 1; }
is_int() { [[ "${1:-}" =~ ^[0-9]+$ ]]; }

require_root() {
  [[ ${EUID:-$(id -u)} -eq 0 ]] || die "Must run as root"
}

cmd_reset() {
  require_root
  nvidia-smi -rgc >/dev/null 2>&1 || true
  nvidia-smi -rmc >/dev/null 2>&1 || true
  nvidia-smi -pl 35 >/dev/null 2>&1 || true
  [[ -w "$RAPL_MSR/constraint_0_power_limit_uw" ]] && echo 115000000 > "$RAPL_MSR/constraint_0_power_limit_uw"
  [[ -w "$RAPL_MMIO/constraint_0_power_limit_uw" ]] && echo 115000000 > "$RAPL_MMIO/constraint_0_power_limit_uw"
  [[ -w "$RAPL_MSR/constraint_1_power_limit_uw" ]] && echo 115000000 > "$RAPL_MSR/constraint_1_power_limit_uw"
  [[ -w "$RAPL_MMIO/constraint_1_power_limit_uw" ]] && echo 115000000 > "$RAPL_MMIO/constraint_1_power_limit_uw"
  [[ -w "$RAPL_MSR/constraint_0_time_window_us" ]] && echo 55967744 > "$RAPL_MSR/constraint_0_time_window_us"
  [[ -w "$RAPL_MMIO/constraint_0_time_window_us" ]] && echo 55967744 > "$RAPL_MMIO/constraint_0_time_window_us"
  [[ -w "$NO_TURBO_PATH" ]] && echo 0 > "$NO_TURBO_PATH"
  for cpu in /sys/devices/system/cpu/cpu[0-9]*/cpufreq; do
    [[ -r "$cpu/cpuinfo_max_freq" && -w "$cpu/scaling_max_freq" ]] && cat "$cpu/cpuinfo_max_freq" > "$cpu/scaling_max_freq"
    [[ -w "$cpu/energy_performance_preference" ]] && echo balance_performance > "$cpu/energy_performance_preference"
  done
  [[ -w "$PROF_PATH" ]] && echo balanced > "$PROF_PATH"
  echo "RESET OK"
}

cmd_apply() {
  require_root
  while (( $# > 0 )); do
    case "$1" in
      --gpu-pl)
        shift; v="${1:-}"
        if [[ "$v" == "reset" || "$v" == "0" ]]; then
          nvidia-smi -pl 35
        else
          is_int "$v" && (( v >= 10 && v <= 35 )) || die "--gpu-pl must be 10..35 (or 0/reset)"
          nvidia-smi -pl "$v"
        fi
        ;;
      --gpu-clk)
        shift; v="${1:-}"
        if [[ "$v" == "reset" || "$v" == "0" ]]; then
          nvidia-smi -rgc
        else
          is_int "$v" && (( v >= 600 && v <= 3105 )) || die "--gpu-clk must be 600..3105 (or 0/reset)"
          nvidia-smi -lgc "210,${v}"
        fi
        ;;
      --vram-clk)
        shift; v="${1:-}"
        if [[ "$v" == "reset" || "$v" == "0" ]]; then
          nvidia-smi -rmc
        else
          is_int "$v" && (( v >= 405 && v <= 8001 )) || die "--vram-clk must be 405..8001 (or 0/reset)"
          nvidia-smi -lmc "405,${v}"
        fi
        ;;
      --cpu-pl1)
        shift; v="${1:-}"
        is_int "$v" && (( v >= 10 && v <= 115 )) || die "--cpu-pl1 must be 10..115"
        uw=$(( v * 1000000 ))
        echo "$uw" > "$RAPL_MSR/constraint_0_power_limit_uw"
        echo "$uw" > "$RAPL_MMIO/constraint_0_power_limit_uw"
        ;;
      --cpu-pl2)
        shift; v="${1:-}"
        is_int "$v" && (( v >= 10 && v <= 115 )) || die "--cpu-pl2 must be 10..115"
        uw=$(( v * 1000000 ))
        echo "$uw" > "$RAPL_MSR/constraint_1_power_limit_uw"
        echo "$uw" > "$RAPL_MMIO/constraint_1_power_limit_uw"
        ;;
      --cpu-tw)
        shift; v="${1:-}"
        is_int "$v" && (( v >= 1 && v <= 56 )) || die "--cpu-tw must be 1..56 seconds"
        us=$(( v * 1000000 ))
        echo "$us" > "$RAPL_MSR/constraint_0_time_window_us"
        echo "$us" > "$RAPL_MMIO/constraint_0_time_window_us"
        ;;
      --cpu-max-mhz)
        shift; v="${1:-}"
        if [[ "$v" == "reset" || "$v" == "0" ]]; then
          for cpu in /sys/devices/system/cpu/cpu[0-9]*/cpufreq; do
            [[ -r "$cpu/cpuinfo_max_freq" && -w "$cpu/scaling_max_freq" ]] && cat "$cpu/cpuinfo_max_freq" > "$cpu/scaling_max_freq"
          done
        else
          is_int "$v" && (( v >= 800 && v <= 5000 )) || die "--cpu-max-mhz must be 800..5000 (or 0/reset)"
          khz=$(( v * 1000 ))
          for cpu in /sys/devices/system/cpu/cpu[0-9]*/cpufreq; do
            maxf=$(cat "$cpu/cpuinfo_max_freq")
            t=$khz; (( t > maxf )) && t=$maxf
            echo "$t" > "$cpu/scaling_max_freq"
          done
        fi
        ;;
      --no-turbo)
        shift; v="${1:-}"
        [[ "$v" == "0" || "$v" == "1" ]] || die "--no-turbo must be 0 or 1"
        echo "$v" > "$NO_TURBO_PATH"
        ;;
      --epp)
        shift; v="${1:-}"
        case "$v" in
          default|performance|balance_performance|balance_power|power)
            for cpu in /sys/devices/system/cpu/cpu[0-9]*/cpufreq/energy_performance_preference; do
              [[ -w "$cpu" ]] && echo "$v" > "$cpu"
            done
            ;;
          *) die "Invalid --epp '$v'" ;;
        esac
        ;;
      --profile)
        shift; v="${1:-}"
        case "$v" in
          cool|quiet|balanced|performance)
            echo "$v" > "$PROF_PATH"
            ;;
          *) die "Invalid --profile '$v'" ;;
        esac
        ;;
      *)
        die "Unknown option: $1"
        ;;
    esac
    shift
  done
  echo "APPLY OK"
}

cmd_sample() {
  require_root
  /usr/bin/python3 - <<'PY'
import glob, json, time
def rf(p):
    try: return open(p).read().strip()
    except OSError: return ""
def rint(p):
    v = rf(p)
    return int(v) if v.lstrip("-").isdigit() else None
z = {}
for p in glob.glob("/sys/class/thermal/thermal_zone*"):
    t = rf(p + "/type")
    if t in ("SEN6", "SKIN", "SEN5", "TCPU", "SEN9"):
        v = rint(p + "/temp")
        z[t] = round(v / 1000.0, 2) if v is not None else None
print(json.dumps({
    "ts": round(time.time(), 3),
    "energy_uj": rint("/sys/class/powercap/intel-rapl:0/energy_uj"),
    "max_energy_uj": rint("/sys/class/powercap/intel-rapl:0/max_energy_range_uj"),
    "pl1_msr_w": round((rint("/sys/class/powercap/intel-rapl:0/constraint_0_power_limit_uw") or 0) / 1e6, 2),
    "pl1_mmio_w": round((rint("/sys/class/powercap/intel-rapl-mmio:0/constraint_0_power_limit_uw") or 0) / 1e6, 2),
    "pl2_msr_w": round((rint("/sys/class/powercap/intel-rapl:0/constraint_1_power_limit_uw") or 0) / 1e6, 2),
    "no_turbo": rint("/sys/devices/system/cpu/intel_pstate/no_turbo"),
    "epp": rf("/sys/devices/system/cpu/cpu0/cpufreq/energy_performance_preference"),
    "profile": rf("/sys/firmware/acpi/platform_profile"),
    "uuid": rf("/sys/bus/platform/devices/INTC10A0:00/uuids/current_uuid"),
    **z,
}))
PY
}

cmd_status() {
  cmd_sample
  nvidia-smi --query-gpu=power.draw,power.limit,clocks.gr,clocks.max.gr,clocks.mem,clocks.max.mem,temperature.gpu,pcie.link.gen.current --format=csv
}

cmd_preset() {
  require_root
  case "${1:-}" in
    nemochonk-udq4|udq4|default)
      cmd_reset >/dev/null
      cmd_apply --profile performance --vram-clk 7001 --gpu-clk 1050 --cpu-pl1 19 --cpu-pl2 28 --cpu-tw 16 --epp performance
      ;;
    nemochonk-udq4-fast|udq4-fast)
      cmd_reset >/dev/null
      cmd_apply --profile performance --vram-clk 7001 --gpu-clk 1050 --cpu-pl1 20 --cpu-pl2 20 --epp performance
      ;;
    nemochonk-ultra|ultra)
      cmd_reset >/dev/null
      cmd_apply --profile performance --vram-clk 7001 --gpu-clk 900 --cpu-pl1 19 --cpu-pl2 28 --cpu-tw 16 --epp performance
      ;;
    qwen4)
      cmd_reset >/dev/null
      cmd_apply --profile performance --vram-clk 7001 --gpu-clk 1200 --cpu-pl1 18 --cpu-pl2 28 --cpu-tw 16 --epp performance
      ;;
    *)
      die "Unknown preset '${1:-}' (valid: nemochonk-udq4, nemochonk-udq4-fast, nemochonk-ultra, qwen4)"
      ;;
  esac
}

case "${1:-}" in
  apply) shift; cmd_apply "$@" ;;
  preset) shift; cmd_preset "${1:-}" ;;
  reset) cmd_reset ;;
  sample) cmd_sample ;;
  status) cmd_status ;;
  *)
    cat >&2 <<'EOF'
Usage:
  xps15-powercap apply [--gpu-pl 10..35|reset] [--gpu-clk 600..3105|reset] [--vram-clk 405..8001|reset] \
                       [--cpu-pl1 10..115] [--cpu-pl2 10..115] [--cpu-tw 1..56] \
                       [--cpu-max-mhz 800..5000|reset] [--no-turbo 0|1] \
                       [--epp default|performance|balance_performance|balance_power|power] \
                       [--profile cool|quiet|balanced|performance]
  xps15-powercap preset <nemochonk-udq4|nemochonk-udq4-fast|nemochonk-ultra|qwen4>
  xps15-powercap reset
  xps15-powercap sample
  xps15-powercap status
EOF
    exit 2
    ;;
esac
