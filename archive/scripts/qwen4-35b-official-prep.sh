#!/usr/bin/env bash
# Official 0.2.27 GGUF install recipe (qwen4_family.py): trunk view -> iq_pack --compat-bf16 (tools from strata-main worktree)
set -uo pipefail
mkdir -p /home/sum/.cache/huggingface/packs/qwen4-35b-udq4kxl-official
cd /home/sum/Downloads/AI-Runtime/strata-main/terminal
date +%T
[[ -f /home/sum/.cache/huggingface/packs/qwen4-35b-udq4kxl-official/trunk40.gguf ]] || nice -n 19 /home/sum/.local/share/strata/terminal/0.1.52/python/bin/python3.12 tools/qwen4_split_gguf.py --gguf /home/sum/.cache/huggingface/models/unsloth/Qwen4-35B-A3B-GGUF/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf --out /home/sum/.cache/huggingface/packs/qwen4-35b-udq4kxl-official/trunk40.gguf || exit 1
date +%T
[[ -f /home/sum/.cache/huggingface/packs/qwen4-35b-udq4kxl-official/pack/native_experts.txt ]] || nice -n 19 /home/sum/.local/share/strata/terminal/0.1.52/python/bin/python3.12 tools/iq_pack.py --gguf /home/sum/.cache/huggingface/packs/qwen4-35b-udq4kxl-official/trunk40.gguf --out /home/sum/.cache/huggingface/packs/qwen4-35b-udq4kxl-official/pack --compat-bf16 || exit 2
date +%T; du -sh /home/sum/.cache/huggingface/packs/qwen4-35b-udq4kxl-official/*; df -h /home | tail -1
