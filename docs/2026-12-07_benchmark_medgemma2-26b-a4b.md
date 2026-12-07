# MedGemma-2 26B-A4B-it (Unsloth UD-Q4_K_XL) on the 8 GB RTX 4070 Laptop - 2026-12-07

Model: `unsloth/medgemma-2-26B-A4B-it-GGUF` UD-Q4_K_XL, 17.01 GB (sha256 9744ed7f...0c63956), arch `gemma4`:
30 layers, 128 routed experts (8 active) + 1 shared, ~3.8B active; 25 SWA layers (window 1024) + 5 global.
Engine: Unsloth llama.cpp bundle **b13029-mix-3d14997** (updated today from b12966; backup `~/.unsloth/llama.cpp-b12966-mix`).
Strata has no Gemma 4 support; ik_llama.cpp reported slower on this model (ik issue #1765); KTransformers not yet.
All runs: KV q8_0, FA on, balanced profile, laptop screen state as found.

## llama-bench (pp512 / tg128, depth 0 and 8192) - medgemma2-llamacpp-bench.sh
| -ncmoe | pp512 | tg128 | tg128 @ d8192 |
|---|---|---|---|
| 30 (all experts CPU) | 500 | 24.70 | 22.54 |
| 24 | 588 | 28.59 | 27.19 |
| 23 | 599 | 29.33 | 26.71 |
| **22** | 615 | **29.67** | 27.06 |
| 21 | 635 | 28.30 | 26.29 |
| 20 | OOM | | |
Threads (ncmoe 22): 4/6/8/10 = 29.6/29.8/28.4/30.0, 12 = 23.9 (E-cores hurt). Default is fine.

## llama-server, 64k ctx, -np 1, 3 medical prompts x 512 tok, temp 0 - medgemma2-llamacpp-serve-ab.sh
| arm | ncmoe | tg t/s | draft acc | VRAM MiB | GPU util | GPU W | CPU busy |
|---|---|---|---|---|---|---|---|
| base | 22 | 28.84 | - | 7818 | 45% | 32 | 16% |
| + moe-cache auto | 22 | 28.27 | - | 7818 | 45% | 32 | 15% |
| + MTP drafter (base Gemma-4 Q8_0, n-max 4) | 24 | **32.97** | 0.52 | 7704 | 37% | 22 | 20% |
| both | 24 | 32.68 | 0.52 | 7704 | 37% | 22 | 20% |
Server needs -np 1 at 64k (default 4 slots OOMs at ncmoe 22). Raw: medgemma2-serve-ab-20261207-1526.d/.

## Reading
- Decode is bound by the per-token CPU<->GPU hand-off of the 22 CPU expert layers, not by either device: GPU ~45%,
  CPU ~16% of 20 threads, more GPU experts (ncmoe 22 -> 21) or threads add nothing.
- MoE cache: no gain (VRAM is already full). MTP with the base-model drafter: +14% at 52% acceptance (not trained on MedGemma).
- Best config: `-ngl 99 -ncmoe 24 -fa on -ctk q8_0 -ctv q8_0 -c 65536 -np 1 --jinja --model-draft <mtp Q8_0> --spec-type draft-mtp --spec-draft-n-max 4` = ~33 t/s.

## Unsloth Studio follow-ups were empty - cause and fix (evening)
Studio request (from studio.db): tools on (web_search, python, terminal, ...), thinking on, temp 1.0 / top-k 64 / top-p 0.95,
earlier reasoning in history. llama-server generated **1 token** then stopped. Replayed on our server (`medgemma2-studio-replay.sh`):
first token of a follow-up is `<|channel>` (start thinking) or **`<eos>` (id 1)**; Gemma ends turns with `<turn|>` (id 106) instead.

| setup (30 samples, temp 1.0) | empty (first token `<eos>`) |
|---|---|
| follow-up, tools + thinking (Studio default) | 8/30 |
| follow-up, no tools, thinking | 4/30 |
| follow-up, thinking off | 0/30 |
| first question, tools + thinking | 0/30 |
| follow-up, tools + thinking, `--logit-bias 1-10` | **0/30** |

`--logit-bias 1-inf` is refused once tools add a grammar ("EOG tokens cannot be banned when a grammar is set"); the finite -10
penalty is accepted and full answers still end normally (4x stop with 4.7-5.1k chars, 2x web_search tool calls). Now in the profile.
Scripts: `medgemma2-eosban-check.sh`, `medgemma2-first-token-rates.sh`.

## MTP at Studio sampling (temp 1.0) - `medgemma2-eosban-and-spec-temp.sh`
nodraft temp 0: 27.7 t/s; mtp temp 0: 32.2 (acc 0.52). temp 1.0 runs were hit by the XPS firmware brake (GPU 210 MHz / 13 W for ~50 s
every ~1.5 min, see power logs): unbraked runs nodraft ~26, mtp 26-30 (acc 0.45). Drafter still helps at temp 1, less than at temp 0.

## MTP draft length at Studio sampling - `medgemma2-mtp-temp1-ab.sh` (2026-12-08, started cool: GPU 45 C, CPU 55 C)
Thinking on, temp 1.0 / top-k 64 / top-p 0.95, 4 medical prompts x 1024 tokens, arms in order ABC CBA, 1 s GPU sampler.
The firmware brake (SM 210 MHz) still hit ~30% of samples from the 2nd arm on, so only runs with <5% braked samples count:

| arm | unbraked runs | decode t/s | draft acceptance |
|---|---|---|---|
| no drafter | 5 | 27.0 | - |
| MTP n-max 4 (old profile) | 1 (+2 at 16-24% braked: 25.6, 28.4) | ~26.5 | 0.45 |
| **MTP n-max 2** | 4 (all prompts) | **31.0 (+15%)** | 0.59 |

At temp 1.0 acceptance falls off fast per draft position (0.67, 0.47, 0.33, 0.23 in Studio's own log), so drafts 3-4 are
mostly wasted work; n-max 4 only ties no drafter. **Profile switched to n-max 2.** Same seeds give identical outputs per arm
(acceptance identical across rounds), so the speed spread is the brake. Raw: medgemma2-mtp-temp1-ab-20261208-0020.{txt,jsonl,txt.power}.

**Confirmed in Unsloth Studio** (user, cold laptop, real follow-up chat, 8.5k-token prompt): n-max 4 gave 27.4 t/s on the previous reply;
after switching Extra Arguments to `--spec-draft-n-max 2`: **33.4 t/s**, 1212 tokens, draft acceptance 0.54 (Studio's llama-server log).
