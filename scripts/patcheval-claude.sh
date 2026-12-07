#!/usr/bin/env bash
# BenchKit PatchEval with the Claude Code CLI as the agent (BENCHKIT_AGENT=claude, local addition claude_agent.py),
# same sandbox / grading / 1800 s per task / 1 task at a time as the pi runs. The CLI runs inside the podman sandbox;
# its requests go through BenchKit's proxy (Anthropic mode) to claude-auth-proxy.py on the host, which adds the
# user's Claude login (never enters the sandbox) and holds requests while the subscription window is used up.
# The task timeout counts only time outside those freezes (freeze.jsonl).
# Needs claude-auth-proxy.py running on :8098 (see claude-bench/).
# Usage: LABEL=claude-opus55-high SLICE=patcheval ./patcheval-claude.sh
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
BK=/home/sum/Downloads/AI-Runtime/benchkit-src/BenchKit
LABEL=${LABEL:?set LABEL}
SLICE=${SLICE:-patcheval}
MODEL=${MODEL:-claude-opus-5-5}
EFFORT=${EFFORT:-high}
OUT=benchkit-patcheval-$LABEL.log
say() { echo "[$(date +%H:%M:%S)] $*"; }
export BENCHKIT_PATCHEVAL_DATASET=/home/sum/Downloads/AI-Runtime/patcheval-dataset/pilot-20-local1
export BENCHKIT_DOCKER=podman
export BENCHKIT_UPSTREAM_HOST=169.254.1.2
curl -s -m5 localhost:8098/health | grep -q ok || { say "claude-auth-proxy not running on :8098"; exit 1; }
say "PatchEval start: $LABEL, $MODEL effort $EFFORT, $SLICE, claude $(readlink -f ~/.local/bin/claude | xargs basename)"
(cd $BK && BENCHKIT_AGENT=claude BENCHKIT_CLAUDE_BIN=/home/sum/.local/bin/claude BENCHKIT_CLAUDE_MODEL=$MODEL \
    BENCHKIT_CLAUDE_EFFORT=$EFFORT BENCHKIT_CLAUDE_FREEZE_FILE=/home/sum/Downloads/AI-Runtime/claude-bench/freeze.jsonl \
    BENCHKIT_PI_TIMEOUT=1800 BENCHKIT_TIMEOUT=25000 BENCHKIT_SANDBOX_MEMORY=3g BENCHKIT_CONCURRENCY=1 \
    BENCHKIT_PROVIDER=openai BENCHKIT_HOST=http://localhost:8098/v1 \
    BENCHKIT_HARDWARE="hosted: Anthropic $MODEL via Claude Code CLI (subscription), effort $EFFORT, podman sandbox" \
    uv run benchkit --headless --models "$MODEL" --benchmarks "$SLICE" --harness pi) > $OUT 2>&1 < /dev/null
say "benchkit exit $?"
grep -E '^\[.*(PASS|FAIL|TIMEOUT|ERR)|^Saved:' $OUT | tail -25
