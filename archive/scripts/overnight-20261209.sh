#!/usr/bin/env bash
# Overnight 2026-12-09 (start when the user says go; nothing to download): see 2026-12-09_handover_overnight-patcheval.md. Unattended; one log, one summary.
#  A: PatchEval 20 tasks at high on OUR default (qwen4-35b-strata-official-serve.sh: engine 0.1.77, DFlash2 drafter, --spec 6 --draft-conf 0.35)
#  B: Strata's OWN stock setup of the same UD-Q4_K_XL files (strata 0.2.29 / Control 0.1.77, prepared 2026-12-08: its run config chose
#     MTP off on this card; the 0.2.29 plan lists the MTP sidecar on - record what launch uses), its quick tuner, a 3-prompt speed trace, then PatchEval 20 tasks at high on it.
# B needs no download (plan: "Nothing to download"); if the plan ever wants one it needs ALLOW_STRATA_FETCH=1 and stays under ~2 GB.
# Usage: [PHASES="A B"] [ALLOW_STRATA_FETCH=1] [TUNE=quick|skip] ./overnight-20261209.sh > overnight-20261209.log 2>&1
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
PHASES=${PHASES:-"A B"}; TUNE=${TUNE:-quick}; TS=$(date +%Y%m%d-%H%M)
SUM=overnight-20261209-summary.txt
say() { echo "[$(date '+%m-%d %H:%M:%S')] $*" | tee -a $SUM; }
sen6() { echo $(( $(cat /sys/class/thermal/thermal_zone6/temp)/1000 )); }
cool() { for i in $(seq 1 40); do [[ $(sen6) -le 58 ]] && break; sleep 15; done; }
health() { for i in $(seq 1 ${1:-300}); do curl -s -m3 localhost:8099/v1/models 2>/dev/null | grep -q '"id"' && return 0; sleep 2; done; return 1; }
results() { grep -aE '(✓|✗) [0-9]+/20|(✓|✗) patcheval|^Saved:' "$1" 2>/dev/null; }
pe() {  # $1 label -> PatchEval 20 at high against :8099
  LABEL=$1 SLICE=patcheval THINKING=high MAX_TOKENS=32768 ./patcheval-qwen4-35b.sh
  results benchkit-patcheval-$1.log | tail -22 | tee -a $SUM
}
say "# overnight start, phases '$PHASES', SEN6 $(sen6)C, $(nvidia-smi --query-gpu=memory.used --format=csv,noheader) used, gpu-unlock: $(lsmod | grep -q '^gpu_unlock' && echo loaded || echo NOT loaded) ($(grep -o 'gpu_unlock[^ ]*' /proc/cmdline || echo no cmdline entry))"
if [[ " $PHASES " == *" A "* ]]; then
  say "## A: our default"
  ./qwen4-35b-strata-official-serve.sh stop >/dev/null 2>&1; cool
  EFFORT=high ./qwen4-35b-strata-official-serve.sh | tail -1 | tee -a $SUM || { say "A: start failed"; exit 1; }
  pe qwen4-official0177-df2-high-pi18-t1-20-$TS
  ./qwen4-35b-strata-official-serve.sh stop >/dev/null 2>&1
fi
if [[ " $PHASES " == *" B "* ]]; then
  plan=$(timeout 120 strata launch --family qwen4-35b-a3b --model ud-q4_k_xl --context 64k --kv int8 --vision off --plan --no-tui 2>&1)
  if ! grep -q "Nothing to download" <<< "$plan" && [[ "${ALLOW_STRATA_FETCH:-0}" != 1 ]]; then say "B skipped: the plan wants a download and ALLOW_STRATA_FETCH is not 1"; exit 0; fi
  say "## B: Strata's own setup ($(strata --version 2>&1 | head -1))"
  timeout 120 strata launch --family qwen4-35b-a3b --model ud-q4_k_xl --context 64k --kv int8 --vision off --plan --no-tui 2>&1 | grep -E 'download|drafting' | tee -a $SUM
  if timeout 120 strata launch --family qwen4-35b-a3b --model ud-q4_k_xl --context 64k --kv int8 --vision off --plan --no-tui 2>&1 | grep -qE 'About ([2-9]|[1-9][0-9])[0-9.]* GB to download'; then
    say "B stopped: the plan wants more than ~1 GB - not allowed (bandwidth rule)"; exit 1; fi
  cool
  timeout 7200 strata launch --family qwen4-35b-a3b --model ud-q4_k_xl --context 64k --kv int8 --vision off --effort high --tune $TUNE \
     --access local --port 8099 --no-tui --yes < /dev/null > strata-launch-own-$TS.log 2>&1; rc=$?
  tail -15 strata-launch-own-$TS.log | tee -a $SUM
  health 300 || { say "B: Strata's server did not come up on :8099 (launch rc $rc) - see strata-launch-own-$TS.log"; exit 1; }
  say "B: serving: $(curl -s -m5 localhost:8099/v1/models | head -c 200)"
  timeout 120 strata models inspect qwen4-35b-a3b/UD-Q4_K_XL > strata-own-runconfig-$TS.txt 2>&1
  cool
  pid=$(pgrep -n -x strata-host || pgrep -n -f 'strata.* --serve' | head -1)
  if [[ -n "$pid" ]]; then
    TRACE_MODEL=$(curl -s -m5 localhost:8099/v1/models | python3 -I -c 'import json,sys; print(json.load(sys.stdin)["data"][0]["id"])') TRACE_ROUNDS=2 \
      python3 -I strata-throttle-trace.py strata-own $pid qwen4-strata-own-trace-$TS.jsonl 2>&1 | tee -a $SUM
  fi
  pe qwen4-strata-own-0177-high-pi18-t1-20-$TS
  timeout 120 strata launch --stop > /dev/null 2>&1
fi
say "# overnight done"
