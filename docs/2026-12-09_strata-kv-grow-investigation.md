# Strata `--kv-grow` (elastic K/V) on an 8 GB card: investigation and handover

*Written 2026-12-09. Status: **open upstream** ([Niko1221/Strata#8750](https://github.com/Niko1221/Strata/issues/8750), with a follow-up comment
giving the root cause and a workaround). It is **not** in our default setup. This file holds everything needed to continue in a fresh session.*

## 1. The idea and why we want it

Without `--kv-grow`, Strata reserves the whole K/V cache for `--max-context` (64k cells, int8, 0.73 GiB) at start. Most requests use far less,
so that VRAM sits idle. With `--kv-grow` (also `STRATA_KV_GROW=1`) the K/V opens at 16,384 cells. The VRAM it saves goes to the expert cache,
and the expert cache hands slots back to the K/V as a conversation grows. On an 8 GB card the expert cache is the main speed lever, so all VRAM
would always be in use: experts at low context, K/V at high context. Strata's tuner lists `--kv-grow` as "exact" (same answers).
The user's view: a great idea, and it should be fixed upstream.

## 2. Setup used

| item | value |
|---|---|
| box | Dell XPS 15 9530, RTX 4070 Laptop **8 GB** (sm_89), i7-13700H, 125 GB RAM, Linux 6.18 (GPU unlock boot) |
| engine | strata-q4-lite **0.1.76** (`strata-official/q4lite-0.1.76/strata`); 0.1.74 for the first A/B |
| server | Strata Terminal 0.1.76 server (`~/.local/share/strata/terminal/0.1.76`) |
| model | unsloth Qwen4-35B-A3B UD-Q4_K_XL, our pack `~/.cache/lm-studio/packs/qwen4-35b-udq4kxl-official` (trunk40.gguf + iq_pack, learned expert profile) |
| drafter | Dec-7 MTP, native experts (`qwen4-35b-udq4kxl-mtp-rt-dec7-native`, 679 MiB), `--spec 4 --spec-min-p 0.5` |
| context / KV | `--max-context 65536`, int8 KV (our rule: KV always 8-bit) |
| tuned flags | `--expert-cache auto --vram-reserve-mib 160 --pool-affinity p-cores --pool-workers 5` |
| launcher | `qwen4-35b-strata-official-serve.sh` (overrides: EXE SRV TPY MTPRT SPEC EXTRA ENGINE_ENV PREFILL LOG) |

Reproduce a kv-grow server (MTP drafter, 0.1.76):
```
EXE=strata-official/q4lite-0.1.76/strata SRV=~/.local/share/strata/terminal/0.1.76 \
TPY=~/.local/share/strata/terminal/0.1.76/python/bin/python3.12 \
SPEC=4 EXTRA="--spec-min-p 0.5 --kv-grow" PREFILL=4096 ./qwen4-35b-strata-official-serve.sh
```
Leave out `PREFILL` (= `--prefill auto`) to reproduce the failure. The engine log is `<LOG>.engine`.

## 3. What was tested, in order

### 3.1 Option sweep and final A/B: kv-grow looked like +4%
- **Sweep** (`qwen4-strata-ab-arms-20261208.txt` -> `qwen4-strata-ab-20261208-1450.txt`): of 14 options, only `--kv-grow` looked like a gain
  (64.0 t/s vs ~61-62).
- **Final round** (`...-arms-20261208-final.txt` -> `qwen4-strata-ab-20261208-1554.txt`, 3 passes, short prompts of 0.1-4k tokens):

| arm | t/s (mean) |
|---|---:|
| 0.1.74 | 60.7 |
| 0.1.76 | 61.1 |
| 0.1.74 + `--kv-grow` | 63.4 |
| 0.1.76 + `--kv-grow` | 63.7 |

- **Agent suite** with kv-grow: 8/8 on both engines (`llama-agent-eval-qwen4-strata-ab-e7{4,6}-kvgrow-*.jsonl`). These are short contexts.

### 3.2 Long contexts: it refuses requests
- **Stress test** `kvgrow_stress.py`: one conversation adding ~40k characters (~10k tokens) per turn, `max_tokens` 300, at most 6 steps,
  against `http://127.0.0.1:8099`. The filler text is the BenchKit source under `benchkit-src/` (the path is hard-coded).
- **Result with `--kv-grow --prefill auto`:** fine at 10k, 21k and 31k, then HTTP 400 at ~42k.
- **Without `--kv-grow`:** the same test runs to 63,125 prompt tokens.
- **PatchEval tasks 1-6 at high** (`benchkit-patcheval-qwen4-official0176-kvgrow-mtpdec7-high-pi18-t1-6.log`): json-repair-207 hit the same
  refusal at ~32k tokens mid-task (17:24:54), so a real agent session fails.

Key lines from the engine log `strata-serve-qwen4-35b-official-20261208-1649.log.engine` (`--prefill auto`):
```
expert cache auto: 3.36 GiB free, 160 MiB reserved (+178 MiB for the draft head, +256 MiB ...) -> 1429 slots
strata serve: the prompt path borrows 1281 CUDA0 cache slots (2.49 GiB)
elastic K/V: 16384 of 65536 cells in VRAM (0.21 of 0.73 GiB); the expert cache (1429 slots) gives the K/V room below slot 148 as the context grows
K/V grown to 24576 cells (0.30 GiB); the expert cache gave 20 slots for it ... (1409 of 1429 slots hold experts) - and new VRAM, the cache being at its floor
K/V grown to 32768 cells (0.39 GiB); the expert cache gave 0 slots for it ... - and new VRAM, the cache being at its floor
the elastic K/V could not map 2 chunks (the driver has no VRAM left)
native ERR the K/V cannot grow to this prompt: no VRAM is left
```
For comparison: without `--kv-grow` the expert cache gets 1173 slots and the prompt loan is 828 slots.

### 3.3 Root cause (engine log + source)
Source read: `strata-main/engine/src/program/generate.cpp` (local checkout at f73230dbd, the v0.2.27 merge; the 0.1.76 binary may differ slightly).
The relevant code is the `kvg_ensure` lambda (~line 11954) and the kv-grow setup at ~line 8072.

1. With `--kv-grow` the expert cache opens bigger: **1429 slots** instead of 1173.
2. `--prefill auto` sizes the prompt chunk from the cache size and picks **6144 tokens**. The prompt path then **borrows 1281 slots** (2.49 GiB)
   for that chunk.
3. `kvg_ensure` only takes K/V room from slots **below the loan** (`kvg.top` = slot 148) and **above the cache floor** (`kvg.floor`).
   The while loop stops at `kvg.lo > kvg.floor`. That band holds only **~20 slots**.
4. Growing from 16,384 to 65,536 cells needs 0.52 GiB, about **268 slots**. The rest has to be new VRAM (`grow_take`, "the cache being at its floor").
   On 8 GB there is none, so the request gets HTTP 400.

**Inference:** the elastic K/V itself works. It fails because `--prefill auto` does not reserve the room the K/V will need at
`--max-context`. The bigger cache leads to a bigger prompt chunk, which leads to a bigger loan, and that loan uses up the K/V's room.

### 3.4 Workaround: a smaller prompt chunk
Stress logs: `strata-serve-qwen4-stress-kvgrow-pf4096.log.engine` and `...-pf2048.log.engine` (19:14 / 19:15).

| `--kv-grow` + | loan | K/V room below slot | 63k stress test | prompt reading 10k -> 63k |
|---|---:|---:|---|---|
| `--prefill auto` (6144) | 1281 slots | 148 | HTTP 400 at ~42k | - |
| **`--prefill 4096`** | 754 slots | 675 | **passes**; K/V grows to 65,536 cells (experts 1429 -> 1164 slots) | 1654 -> 1313 tok/s |
| `--prefill 2048` | 442 slots | 987 | passes | 1321 -> 931 tok/s (slower) |
| no `--kv-grow`, `--prefill auto` | 828 slots | - | passes | 1513 -> 1278 tok/s |

With `--prefill 4096` the K/V grows in steps of 45/45/88/43/44 slots, and hotter experts are moved into colder experts' slots each time.
Prompt reading is not slower than the default.

### 3.5 Does the workaround gain speed? No (on this card)
A/B `qwen4-strata-ab-arms-20261208-kvgrow.txt` -> `qwen4-strata-ab-20261208-1918.txt` (0.1.76, 3 passes, SEN6 <= 58 C before each arm):

| arm | median t/s | mean t/s | MTP accepted |
|---|---:|---:|---:|
| default (no kv-grow) | 62.5 | 62.9 | 65.2% |
| `--kv-grow --prefill 4096` | 62.6 | 62.8 | 65.3% |

**Conclusion:** they tie. The earlier +4% (3.1) was mostly run-to-run noise: Dynamic Boost (44 W for the first ~4.5 min) and the SEN6 400 MHz
brake were not yet controlled in those rounds. ~250 more expert slots (of 10,240 experts, 8,811 off the GPU) do not change decode speed here.
It should matter more on cards where a larger share of the model fits.

## 4. Possible fixes (posted on #8750), smallest first
1. **Size the loan with the K/V in mind.** With `--kv-grow`, `--prefill auto` should keep
   `loan <= slots - floor - slots(K/V at max-context)`. Here that is ~1030 slots (a ~5k chunk); `--prefill 4096` does this by hand.
2. **Move the loan instead of asking for new VRAM.** When the K/V needs more than the band below the loan, shift the loan's start up and read
   later prompts in smaller chunks.
3. **Host spill as a last resort.** Keep the tail of the K/V in mapped pinned host memory. The Inkling engine's elastic path already does this.
4. **Fail early.** At minimum, check at start that `--max-context` is reachable and say so then, not with an HTTP 400 mid-conversation.

With fix 1, `--kv-grow` could become a safe default on small cards.

## 5. Current decision
- `--kv-grow` stays **out** of `qwen4-35b-strata-official-serve.sh` (a comment there points to #8750).
- If used, always pair it with `--prefill 4096` (or lower) on this card.
- The default since 2026-12-08 20:35 is engine 0.1.77 + DFlash2 drafter (69.4 t/s). **kv-grow was not tested on 0.1.77 or with DFlash2.**
  DFlash2 uses 399 MiB of VRAM instead of 679 MiB, so the slot numbers above change.

## 6. Open / next steps for a new session
1. **Check upstream first:** `timeout 60 gh issue view 8750 -R Niko1221/Strata --comments`. Also check new releases
   (`gh release view --json assets`; assets change silently) for a kv-grow or prefill change.
2. **Re-test on the current default** (0.1.77 + DFlash2): add arms `--kv-grow` with `PREFILL=4096` / `5120` to a `qwen4-strata-ab.sh` arms file.
   Run `kvgrow_stress.py` against each and compare short-prompt decode with WARMUP=1 and 3 passes.
3. **Try fix 1 locally** if upstream is slow. Find where `--prefill auto` picks the chunk and the loan (server side; search `borrows` and
   `prefill auto` in `strata-main/engine/src`), and clamp it as in fix 1. This needs a CUDA build of q4-lite. It is not done yet, so check
   the build docs in `strata-main`.
4. **Measure where kv-grow should pay off:** long agent sessions are bound by prompt reading, so compare PatchEval wall time rather than
   short-prompt t/s.
5. Related upstream issues: #8135 and #8666 (elastic-K/V faults on other builds).

## 7. Files
| file | what |
|---|---|
| `kvgrow_stress.py` | 63k growing-conversation stress test |
| `qwen4-strata-ab.sh` + `qwen4-strata-ab-arms-20261208{,-final,-kvgrow}.txt` | A/B harness and arms tables |
| `qwen4-strata-ab-20261208-{1450,1554,1918}.txt` | sweep, final round, prefill-4096 A/B results |
| `benchkit-patcheval-qwen4-official0176-kvgrow-mtpdec7-high-pi18-t1-6.log` | PatchEval slice with the refusal |
| `strata-issue-drafts-20261208.md` | issue text as filed (#8750 is section 3) |
| `2026-12-08_benchmark_strata-0176-upgrade.md` | the full upgrade report this came from |
| engine logs (local only, not in git) | `strata-serve-qwen4-35b-official-20261208-1649.log.engine` (failure), `strata-serve-qwen4-stress-kvgrow-pf{4096,2048}.log.engine` (workaround) |
