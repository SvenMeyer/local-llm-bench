#!/usr/bin/env bash
# llama-server launcher for unsloth/Qwen4-35B-A3B-GGUF UD-Q4_K_XL (arch qwen4exp, 35B / 3B active,
# 20B n-gram embedding, MTP head built in as block 40). Unsloth Studio engine, same argv shape as
# llama-serve-qwen38-direct.sh (experts on CPU, q8_0 KV, full-RAM n-gram table).
# Usage:  CTX=65536 MTP=1 ./llama-serve-qwen4-35b.sh      (port 8099)
# Sampling: model card thinking mode (temp 1.0, top-p 0.95, top-k 20, min-p 0).
set -euo pipefail
BIN="${BIN:-$HOME/.unsloth/llama.cpp/build/bin}"
MODEL="${MODEL:-/home/sum/.cache/huggingface/models/unsloth/Qwen4-35B-A3B-GGUF/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf}"
CTX="${CTX:-65536}"
PORT="${PORT:-8099}"
UB="${UB:-1024}"
# b12966-mix turns the in-file MTP head on by itself; MTP=0 must say --spec-type none explicitly.
SPEC_ARGS=(--spec-type none)
[[ "${MTP:-1}" == "1" ]] && SPEC_ARGS=(--spec-type draft-mtp --spec-draft-n-max "${MTP_N:-3}")
# CPU_MOE=1 (default): every expert on the CPU. CPU_MOE=0: --fit places as many experts on the GPU as fit
# beside the KV and compute buffers (FIT_TARGET MiB left free; the NVIDIA card drives no display here).
# (--fit aborts when --n-gpu-layers is given, so that mode leaves it out)
CPU_MOE_ARGS=(--cpu-moe --n-gpu-layers 999)
[[ "${CPU_MOE:-1}" == "0" ]] && CPU_MOE_ARGS=(--fit-target "${FIT_TARGET:-512}")
exec "$BIN/llama-server" \
    -m "$MODEL" \
    --host 127.0.0.1 --port "$PORT" \
    --parallel 1 --no-context-shift \
    -c "$CTX" --fit on --fit-ctx "$CTX" \
    --metrics \
    "${SPEC_ARGS[@]}" \
    --reasoning on --chat-template-kwargs '{"preserve_thinking": true}' \
    "${CPU_MOE_ARGS[@]}" \
    --flash-attn on \
    --cache-type-k q8_0 --cache-type-v q8_0 \
    --threads 10 \
    --jinja --no-mmproj \
    --temp 1.0 --top-p 0.95 --top-k 20 --min-p 0.0 \
    --load-mode none --lazy-mode off \
    --ubatch-size "$UB" \
    "$@"
