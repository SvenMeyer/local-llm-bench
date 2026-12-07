# Handover 2026-12-07: MedGemma-2, model profiles, Unsloth Studio integration

Read this, then README.md's last status line. Everything below is verified unless marked open.

## State
- **MedGemma-2 26B-A4B-it UD-Q4_K_XL** (unsloth, arch `gemma4`, real MoE 128 experts / 8 active) runs on **llama.cpp only**
  (Strata has no Gemma 4; ik_llama.cpp reported slower; KTransformers not yet). Report: [2026-12-07_benchmark_medgemma2-26b-a4b.md](2026-12-07_benchmark_medgemma2-26b-a4b.md).
- Best config (profile `profiles/medgemma2-26b-a4b.json`): 64k ctx, q8_0 KV, `-np 1`, all layers GPU, 24 expert layers on CPU,
  base Gemma-4 MTP drafter (n-max 2 since 2026-12-08), vision off, `-fa on`, **`--logit-bias 1-10`**. ~33 t/s greedy, ~29-31 t/s at temp 1.0 on a cool box.
- Engine: Unsloth llama.cpp bundle **b13029-mix-3d14997** (updated today; old b12966 in `~/.unsloth/llama.cpp-b12966-mix`).
  Unsloth Studio uses this same bundle (no custom path set). A Studio update can replace it - check `~/.unsloth/llama.cpp/BUILD_INFO.txt`.
- `hf` CLI updated 1.5.0 -> 2.6.0 (pip --user). Side effect: `tokenizers` 0.22.2 wants `huggingface_hub<2` (import still works).

## New tooling
- `profiles/<name>.json` = one tuned config per model; `./serve.sh <name> [stop|args]` starts it standalone;
  `./studio-sync.py <name>` writes it into Unsloth Studio's per-model settings (Studio must be closed). See `profiles/README.md`,
  [MODELS-HOW-TO-START.md](MODELS-HOW-TO-START.md). Profiles exist for medgemma2-26b-a4b and qwen4-35b-a3b only.
- `hf-ratelimit.py` = `hf` CLI with a download cap: `HF_RATE_BYTES=5000000 ./hf-ratelimit.py download <repo> <file>` (40 Mbit; disables Xet).
- Benchmark scripts are unattended and print one summary (user rule): `medgemma2-llamacpp-bench.sh` (llama-bench -ncmoe sweep),
  `medgemma2-llamacpp-serve-ab.sh` (server A/B with OOM step-up + 1 s GPU/CPU load sampler).

## Gotchas found today
1. **Studio's model folder is `~/.cache/lm-studio/models/hub`**, not `~/.cache/huggingface/hub`. Download with
   `HF_HUB_CACHE=~/.cache/lm-studio/models/hub` or Studio re-offers the download. Studio also wants the repo's `mmproj-F16.gguf` to call a GGUF complete.
2. **Studio drops drafters from another repo** ("MTP requested but this GGUF has no MTP head or drafter"); pass
   `--model-draft ... --spec-type draft-mtp ...` in Extra Arguments (studio-sync.py does this).
3. **Empty follow-up replies** (tools + thinking, Studio default): first token is `<eos>` ~27% of the time on follow-up turns.
   Fix `--logit-bias 1-10`; `1-inf` is refused with tools ("EOG tokens cannot be banned when a grammar is set").
4. llama-server needs `-np 1` at 64k (default 4 slots OOM). Decode is limited by the CPU<->GPU hand-off (GPU ~45%, CPU ~16% busy).
5. Long sessions heat-soak the XPS: after ~1.5 h the GPU braked to 210 MHz ~30% of the time. Check `*.power` before trusting t/s.
6. `serve.sh stop` used to leave llama-server running (fixed: exec + wait). Free disk jumped 73 -> 350 GB at 17:00 because Timeshift
   deleted its 2026-11-07 root snapshot (likely still holding the removed Docker data), not because of anything here.

## 2026-12-08 update
- MedGemma-2 26B: drafter **n-max 2** (Studio sampling: 31 vs 27 t/s without; n-max 4 only ties). Studio confirmed 33.4 t/s.
- **MedGemma-2 E4B UD-Q6_K_XL** (profile `medgemma2-e4b`, port 8096): all on GPU, 32k, vision with 1120 image tokens, E4B MTP
  drafter n-max 4. Text 65-74 t/s, PDF page -> Markdown 110-126 t/s (5-8 s/page). Studio confirmed 113 t/s on a real PDF.
  Report: [2026-12-08_benchmark_medgemma2-e4b.md](2026-12-08_benchmark_medgemma2-e4b.md).
- PDF tools (originals in `~/Scripts`, copies here): `pdf2md-dir.sh` (pymupdf4llm text layer, fast, can drop text) and
  `pdf2md-vision.sh` (E4B vision page by page; starts/stops the server; `<name>.check.txt` lists pages whose numbers differ
  from the text layer). User's blood-test PDF: all numbers correct (checked by hand).
- Studio gotcha: an auto-loaded model can skip the stored settings (E4B ran 37 t/s with f16 KV / 280 image tokens / spec-default).
  Eject, reselect, check Run Settings, load; verify in the llama-server log.
- Engine now **b13042-mix-4eb7550** (AUR Unsloth v0.1.929); no speed change on the 26B (32.3 t/s at 11k ctx).

## Open / next
- [ ] **Unsloth v0.1.930-beta** (MoE hot-expert caching, Q8_0-KV decode speedups) once it is on AUR: check BUILD_INFO, then rerun
      `medgemma2-mtp-temp1-ab.sh` (26B) and `ARMS="t-nodraft t-mtp4 v1120-32k-mtp4" ./medgemma2-e4b-bench.sh` for before/after.
      Start on a cool laptop; compare unbraked runs only.
- [x] 2026-12-08: Studio runs the new Extra Arguments (drafter + logit-bias confirmed in ps/log). Extra Arguments now use `--spec-draft-n-max 2` (user, 2026-12-08: 27.4 -> 33.4 t/s in Studio on a cold laptop).
- [ ] ~~Studio still has the old Extra Arguments.~~ Either paste the line from `./studio-sync.py medgemma2-26b-a4b --dry-run`
      into Run Settings > Extra Arguments + Save, or close Studio and run `./studio-sync.py medgemma2-26b-a4b`. Then reload and confirm
      in `ps` that llama-server has `--model-draft` and `--logit-bias 1-10`.
- [x] 2026-12-08 done (`medgemma2-mtp-temp1-ab.sh`): n-max 2 31.0 vs none 27.0 vs n-max 4 ~26.5 t/s -> profile n-max 2.
- [ ] ~~Cool-box A/B of the drafter at temp 1.0~~ (Studio sampling): part B of `medgemma2-eosban-and-spec-temp.sh`; today's temp-1 runs were braked.
      If the drafter does not beat ~29-31 t/s without it, drop `spec` from the profile.
- [ ] Optional: profiles for Qwen3.8 IQ3_S (Strata) and TwIL-8B; report the `<eos>` first-token issue upstream (Unsloth MedGemma-2 GGUF / Gemma 4 template).
