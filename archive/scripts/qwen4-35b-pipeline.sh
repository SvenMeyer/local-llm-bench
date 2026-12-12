#!/usr/bin/env bash
# Qwen4-35B-A3B UD-Q4_K_XL: rate-limited download, then the basic benchmarks, not before START.
#   dl : curl both shards at RATE (resumable), sha256 against the HF LFS oid
#   wait: sleep until START (Australia/Sydney)
#   A  : occupied-context speed probe, no MTP, alloc 65536 (comparable to Qwen3.6-35B-A3B row C)
#   A2 : same probe with built-in MTP n3 (+ smoke test; decides MTP for B)
#   B  : agent suite llama-agent-eval.py, 8 tasks, SEEDS, 64k
# Usage: ./qwen4-35b-pipeline.sh    (env: STAGES="dl wait A A2 B" START="2026-12-05 01:30" RATE=3900K SEEDS=1)
set -uo pipefail
cd /home/sum/Downloads/AI-Runtime
STAGES="${STAGES:-dl wait A A2 B}"
START="${START:-2026-12-05 01:30}"
RATE="${RATE:-3900K}"
SEEDS="${SEEDS:-1}"
LABEL=qwen4-35b-udq4kxl
DIR=/home/sum/.cache/huggingface/models/unsloth/Qwen4-35B-A3B-GGUF
BASE=https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/resolve/main/UD-Q4_K_XL
FILES=("Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf 24719106144 c70ce391c1a6bb464837e52c5c5648292cb48b7ab38fb01b2238ed0676b97cb8"
       "Qwen4-35B-A3B-UD-Q4_K_XL-00002-of-00002.gguf 11520258240 419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4")
TAG=$(date +%Y%m%d-%H%M)
MTP_OK=0
cpu_t() { sensors 2>/dev/null | awk '/Package id 0/{gsub(/[+°C]/,"",$4); print int($4)}'; }
stop() { pkill -TERM -x llama-server; for i in $(seq 1 30); do pgrep -x llama-server >/dev/null || return 0; sleep 1; done; pkill -KILL -x llama-server; }
cool() { for i in $(seq 1 20); do [[ $(cpu_t) -lt 65 ]] && break; sleep 15; done; echo "#   start cpu=$(cpu_t)C"; }
power_summary() { awk '{c6=$8; gsub(/cpu=|C/,"",c6); w+=$3; c+=c6; if(c6+0>m)m=c6+0; n++} END{if(n) printf "#   mean GPU W %.1f  mean CPU %.0fC max %dC  (%d samples)\n", w/n, c/n, m, n}' "$1"; }
start_server() {  # $1 log, env MTP CTX
  setsid ./llama-serve-qwen4-35b.sh > "$1" 2>&1 < /dev/null &
  ./llama-wait-ready.sh 8099 600 || { echo "#   server FAILED to start:"; tail -5 "$1"; return 1; }
  grep -E "offloaded|CUDA0 (model|KV|compute) buffer|draft|mtp" "$1" | grep -viE "^\s*$" | head -8 | sed 's/^/#   /'
}
smoke() {  # prints answer; returns 0 if it contains 391
  local out
  out=$(curl -s -m 600 http://127.0.0.1:8099/v1/chat/completions -H 'Content-Type: application/json' \
    -d '{"messages":[{"role":"user","content":"What is 17*23? Reply with just the number."}],"max_tokens":4096,"temperature":1.0,"top_p":0.95,"top_k":20}' \
    | python3 -c 'import json,sys; d=json.load(sys.stdin); m=d["choices"][0]["message"]; t=d.get("timings",{}); print(repr((m.get("content") or "")[:80]), "tg=%.1f" % t.get("predicted_per_second",0), "draft=%s/%s" % (t.get("draft_n_accepted","-"), t.get("draft_n","-")))' 2>&1)
  echo "#   smoke: $out"; [[ "$out" == *391* ]]
}
probe() {  # $1 out-log
  PORT=8099 NPREDICT=128 CHARS=2000,56000,224000 python3 llama-bench-occupied-ctx.py > "$1" 2>&1 & local bp=$!
  ./llama-gpu-power-log.sh "$1.power" $bp & wait $bp
  grep -E '^ +[0-9]|FAIL|trim|^# n_ctx' "$1"; power_summary "$1.power"
}
echo "# qwen4-35b pipeline STAGES=$STAGES START=$START RATE=$RATE SEEDS=$SEEDS begin $(date -Iseconds)"
for s in $STAGES; do
  echo "## stage $s $(date +%T)"
  case $s in
  dl)
    mkdir -p "$DIR"
    for f in "${FILES[@]}"; do
      read -r name size sha <<< "$f"
      if [[ -f "$DIR/$name" ]]; then echo "#   $name already present"; continue; fi
      for try in $(seq 1 50); do
        cur=$(stat -c %s "$DIR/$name.part" 2>/dev/null || echo 0)
        [[ $cur -ge $size ]] && break
        curl -sS -L --fail --limit-rate "$RATE" --connect-timeout 30 --speed-time 120 --speed-limit 10000 \
             -C - -o "$DIR/$name.part" "$BASE/$name" < /dev/null
        echo "#   $name try $try curl exit $? at $(stat -c %s "$DIR/$name.part" 2>/dev/null || echo 0)/$size $(date +%T)"
        sleep 10
      done
      got=$(sha256sum "$DIR/$name.part" | cut -d' ' -f1)
      if [[ "$got" == "$sha" ]]; then command mv -f "$DIR/$name.part" "$DIR/$name"; echo "#   $name sha256 OK"
      else echo "#   $name sha256 MISMATCH ($got) - abort"; exit 1; fi
    done
    df -h /home | tail -1 | sed 's/^/#   disk: /'
    ;;
  wait)
    t=$(TZ=Australia/Sydney date -d "$START" +%s); now=$(date +%s)
    (( t > now )) && { echo "#   sleeping $(( (t-now)/60 )) min until $START Sydney"; sleep $(( t - now )); }
    echo "#   go $(TZ=Australia/Sydney date)"
    ;;
  A)
    stop; cool
    MTP=0 CTX=65536 start_server llama-serve-$LABEL-A-$TAG.log || continue
    smoke || true
    probe llama-bench-$LABEL-nomtp-occupied-$TAG.log
    ;;
  A2)
    stop; cool
    MTP=1 CTX=65536 start_server llama-serve-$LABEL-A2-$TAG.log || continue
    if smoke; then MTP_OK=1; probe llama-bench-$LABEL-mtp3-occupied-$TAG.log
    else echo "#   MTP smoke failed - stage B runs without MTP"; fi
    ;;
  B)
    stop; cool
    MTP=$MTP_OK CTX=65536 start_server llama-serve-$LABEL-B-$TAG.log || continue
    echo "#   agent suite MTP=$MTP_OK seeds=$SEEDS"
    LABEL=$LABEL SEEDS=$SEEDS python3 llama-agent-eval.py > llama-agent-eval-$LABEL.log 2>&1 & bp=$!
    ./llama-gpu-power-log.sh llama-agent-eval-$LABEL.log.power $bp & wait $bp
    grep -E 'PASS|FAIL|fail' llama-agent-eval-$LABEL.log | tail -12; power_summary llama-agent-eval-$LABEL.log.power
    python3 llama-agent-eval-summary.py $LABEL gsq-iq3xxs strata0220-iq3s-noskip-prior15-nospill twil8b-i1q4km 2>&1 | tail -8
    echo "#   CUDA errors: $(grep -c 'CUDA error' llama-serve-$LABEL-B-$TAG.log)"
    ;;
  esac
done
stop
echo "# qwen4-35b pipeline done $(date -Iseconds)"
