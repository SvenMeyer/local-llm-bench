# MedGemma-2 E4B-it UD-Q6_K_XL on llama.cpp (2026-12-08)

Goal: small MedGemma fully on the 8 GB GPU, mainly to turn medical PDFs (200 KB+) into Markdown page by page.
Engine: Unsloth llama.cpp b13029-mix-3d14997. Script: `medgemma2-e4b-bench.sh` (unattended, `ARMS="..."` runs a subset).
Raw: medgemma2-e4b-bench-20261208-0059.txt, medgemma2-e4b-bench-20261208-0107.txt (+ .jsonl/.power), page outputs in medgemma2-e4b-pages-*/.

## Fit (read from the GGUF headers before downloading)
Gemma 4 E4B = 42 layers, dense, plus per-layer embeddings (PLE) that llama.cpp keeps in system RAM. GPU part per quant:
Q4_K_XL ~3.6 GB, Q5 ~4.7, **Q6 ~5.1** (file 7.4), Q8 ~5.7. Only 4 of the 24 KV-owning layers are global (18 layers share KV,
sliding window 512), so q8_0 KV costs ~0.6 GB at 64k and ~1.1 GB at 128k. Chose Q6 for transcription fidelity.

## Speed and VRAM (all layers on GPU, q8_0 KV, -fa on)
| setup | VRAM | decode |
|---|---|---|
| llama-bench | - | pp512 5100, tg128 38.3; at 16k depth pp 3520, tg 31.1 |
| text, 64k, no drafter | 6.03 GB | 37 t/s (temp 0 and 1.0) |
| text, 64k, E4B MTP drafter n-max 2 | 6.45 GB | 53 / 50 t/s (temp 0 / 1.0), acc ~0.47 |
| **text, 64k, MTP n-max 4** | 6.45 GB | **74 / 65 t/s**, acc ~0.35 |
| vision 280 img tok, 64k, no drafter | 7.12 GB | 29 t/s |
| vision 280, 64k, MTP 4 | 7.54 GB | 86-93 t/s |
| vision 560, 64k, MTP 4 | 7.63 GB | 109-117 t/s |
| vision 1120, 64k, MTP 2 | - | crash: out of memory in the image encoder |
| vision 128k + MTP 2 | - | out of memory at load |
| **vision 1120, 32k, MTP 4 (profile)** | 7.27 GB (7.40 via serve.sh) | **110-126 t/s, acc 0.85-0.90** |
| vision 1120, 16k, MTP 4 | 6.97 GB | 121-126 t/s |

On this all-GPU model drafting is cheap, so n-max 4 beats 2 (opposite of the 26B with CPU experts). Copying a page is very
predictable: 85-90% of drafts accepted.

## PDF page -> Markdown (3 public pages: text, 12-row table, dense text; 200 dpi PNG; temp 0, thinking off)
- One page = ~1155 prompt tokens at 1120 image tokens; 600-850 tokens out; **5-8 s per page** with the drafter (20-29 s without).
- **Image tokens matter:** at the default 280 (llama.cpp caps it, the model supports 1120) the model misread identifiers
  ("IJS_EIO" -> "JS_EIO"/"LJS", "deBry" -> "deBr"). At 560 and 1120 all read correctly. Numbers: 100% recall, none invented, at every setting.
- The text-layer converter (pymupdf4llm, `~/Scripts/pdf2md-dir.sh`) **dropped whole sentences** on page 1 that the model got
  right, so neither is a reference alone. Word similarity model vs pymupdf4llm: 0.82-0.98 (mostly formatting and those gaps).
- Table page came out as a clean Markdown table.

## Profile
`profiles/medgemma2-e4b.json`: 32k ctx, q8_0 KV, all GPU, mmproj-F16, 1120 image tokens, E4B MTP drafter n-max 4,
`--logit-bias 1-10` (carried over from the 26B empty-reply fix, not measured here). `./serve.sh medgemma2-e4b` (port 8096);
`./studio-sync.py medgemma2-e4b` for Studio. For chat with long context instead: 64k + 560 image tokens fits (7.63 GB).
