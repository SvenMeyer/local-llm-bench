# Strata issues filed 2026-12-08 (user approved): #8748 (--model-path refusal), #8749 (Dec-7 MTP / native blk.40 drafter), #8750 (--kv-grow refusals). The docs note at the end was not filed.

Environment for all: Linux x86_64, RTX 4070 Laptop GPU 8 GB (sm_89), 125 GB RAM, i7-13700H; Strata 0.2.28 / Terminal + Control 0.1.76,
engine strata-q4-lite 0.1.76 (cuda13), model unsloth/Qwen4-35B-A3B-GGUF UD-Q4_K_XL.
Existing related issues: #6672 (--model-path rejects Inkling GGUFs), #7902, #8143 (Qwen4 GGUF import), #8135 / #8666 (elastic KV faults).

---

## 1. [Other] `strata launch --model-path` refuses the pinned Unsloth Qwen4-35B-A3B UD-Q4_K_XL files that `strata scan` says can start

**What happens**
- `strata scan <folder>` on the two UD-Q4_K_XL shards: "found shard1 / shard2 ... can start".
- `strata launch --model-path <same folder> --plan` (and `strata install ... --gguf-dir <folder>`): "These files cannot be used as they are
  (this is not a model size Strata knows)".
- The files are byte-identical to what Strata pins (`qwen4_family.GGUF_QUANTS["UD-Q4_K_XL"]`: shard 1 sha256 c70ce391..., shard 2 419b9385...).
- Only copying/linking them into Strata's own folder (`<data>/models/qwen4-35b-a3b/`, found via `strata models explain`) makes them usable.

**Likely cause** `models.known_set_by_header` needs an exact row in `data/gguf_fingerprints.json`, which (0.1.76) has only
Qwen3.8-Flash-Next rows - no Qwen4-35B-A3B entry for any of the Unsloth or GSQ-RCO GGUFs that `qwen4_family` supports.

**Expected** `--model-path` / `--gguf-dir` accept a file set `strata scan` recognises (or both say the same thing). Users who already have
the 36 GB set otherwise download it again (the launch plan offered 40.8 GB; Unsloth Studio's managed Strata documents the same limit).

---

## 2. [Engine] Qwen4-35B-A3B UD GGUF drafter: Qwen's Dec-7 MTP update is not used; the in-file blk.40 with native experts is +12% on an 8 GB card

**Context** Qwen updated the MTP weights (Qwen/Qwen4-35B-A3B commit e45bb95, 2026-12-07); Unsloth grafted them into blk.40 of every GGUF
(`MTP/graft_mtp.py`, sha-checked; their llama.cpp acceptance at draft 2/3: 0.49/0.16 -> 0.68/0.54). Strata's UD route builds its drafter from
Qwen's repo at the pinned revision 849378c8 (`mtp_fetch.py`), i.e. the pre-update weights.

**Measured** (engine 0.1.74/0.1.76, 64k int8 KV, `--spec 4 --spec-min-p 0.5` unless noted, 3-prompt trace, steady 35 W GPU, 2 passes):

| drafter | t/s | MTP drafts accepted |
|---|---:|---:|
| pre-update blk.40, experts re-quantized Q2_0, --spec 2 | 55.4 | 67% |
| updated blk.40, Q2_0 experts, --spec 3 + min-p 0.5 | 56.1 | 72% |
| updated blk.40, `qwen4_mtp_rt.py --experts native` (Q5_K), --spec 2 | 60.3 | 69% |
| **updated blk.40, native experts, --spec 4 + min-p 0.5** | **62.1** | 65% |

Agent-suite and PatchEval spot checks passed. Native experts cost 679 MiB vs 367 MiB of VRAM and still win.

**Suggestion** For the UD builds, offer the in-file blk.40 route (`--experts native`, as for the GSQ-RCO builds) and/or bump the pinned
MTP revision, so users get the update without a 1 GB BF16 fetch.

---

## 3. [Engine] `--kv-grow` on an 8 GB card refuses requests past ~32k cells ("the K/V cannot grow: no VRAM is left") instead of taking more experts

**Repro** q4-lite 0.1.76, UD-Q4_K_XL, `--max-context 65536 --kv int8 --kv-grow --expert-cache auto` + learned profile + MTP drafter,
one conversation growing in ~10k-token steps: fine at 10k/21k/31k, then HTTP 400 at ~42k. Engine log:
```
strata: K/V grown to 32768 cells (0.39 GiB); the expert cache gave 0 slots for it ... (1409 of 1429 slots hold experts) - and new VRAM, the cache being at its floor
strata: the elastic K/V could not map 4 chunks (the driver has no VRAM left)
native ERR the K/V cannot grow to this prompt: no VRAM is left
```
Without `--kv-grow` the same test runs to 63k tokens. On short prompts `--kv-grow` is +4% decode (more expert slots), so it is attractive -
but a long agent session then fails mid-task (it failed one PatchEval task for us).

**Expected** Either shrink the expert cache below its floor (slower but working), or refuse `--kv-grow` at start when `--max-context`
cannot be reached, or document that the floor caps the reachable context. Related: #8135, #8666 (different builds/formats, same elastic-KV area).

---

## (optional) [Docs] v0.2.28 release notes vs assets

The v0.2.28 notes say Linux NVIDIA stays on q4-lite 0.1.74; the release assets now also hold q4-lite 0.1.75.1 (Dec 5) and 0.1.76 (Dec 7)
and Control 0.1.76 (install-manifest updated Dec 7). A line in the notes (or a new release) when assets change would help people who pin versions.
