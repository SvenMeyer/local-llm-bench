#!/usr/bin/env bash
# A/B 2026-12-05: official Strata 0.2.26 Qwen4 engine (strata-q4-lite 0.1.74 package, its GGUF 'strata' binary) with the
# official install recipe (qwen4_split_gguf trunk view + iq_pack from v0.2.27 tools) vs the local PR #7790 build.
# Same learned profile, our MTP drafter (in-file blk.40), tuned T5 flags, 3-prompt trace each.
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
export TRACE_MODEL=qwen4-35b-a3b-udq4kxl-strata-pr7790
OFF=/home/sum/Downloads/AI-Runtime/strata-official/q4lite-0.1.74/strata
OP=/home/sum/.cache/huggingface/packs/qwen4-35b-udq4kxl-official
X="--vram-reserve-mib 160 --pool-affinity p-cores --pool-workers 5"
echo "=== arm A: official 0.1.74 + official pack, spec 2 $(date +%T)"
EXE=$OFF PACK=$OP/pack NATIVE=$OP/trunk40.gguf PROFILE=$OP/pack/expert-profile-learned-snap.bin ARM=off0174-t5 EXTRA="$X" STAGES=Str ./qwen4-35b-strata-tune-lib.sh 2>&1 | grep -v temp1_max
echo "=== arm C: same, official MTP default spec 3 + spec-min-p 0.5 $(date +%T)"
EXE=$OFF PACK=$OP/pack NATIVE=$OP/trunk40.gguf PROFILE=$OP/pack/expert-profile-learned-snap.bin ARM=off0174-t5-spec3p05 SPEC=3 EXTRA="$X --spec-min-p 0.5" STAGES=Str ./qwen4-35b-strata-tune-lib.sh 2>&1 | grep -v temp1_max
pkill -TERM -x strata-host
echo "=== A/B done $(date +%T)"
