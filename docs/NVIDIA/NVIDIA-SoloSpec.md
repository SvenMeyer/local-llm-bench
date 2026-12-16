# NVIDIA SoloSpec

## Resources

### Official Links

* **GitHub Repo:** [NVlabs/SoloSpec](https://github.com/NVlabs/SoloSpec) — contains the PyTorch reference decoder, on-policy adapter trainer, SGLang serving setup, and vLLM porting notes [1.2.1].
* **Paper (PDF):** [SoloSpec: Turning Any LLM into Its Own Diffusion Drafter](https://nvlabs.github.io/SoloSpec/downloads/SoloSpec.pdf) (Project page: [nvlabs.github.io/SoloSpec](https://nvlabs.github.io/SoloSpec/)) [1.1.1, 1.2.1].
* **Hugging Face Weights:** [nvidia/solospec collection](https://huggingface.co/collections/nvidia/solospec), currently hosting adapters for [1.2.2]:
* `nvidia/Qwen3.8-27B-SoloSpec` [1.2.2]
* `nvidia/diffusiongemma-26B-A4B-it-NVFP4-SoloSpec` [1.2.2]
* `nvidia/NVIDIA-Nemotron-3.5-Lightning-30B-A3B-SoloSpec` [1.2.2]



---

### Will It Work on Consumer NVIDIA GPUs?

**Yes, theoretically—and consumer GPUs actually stand to gain a lot from it.** Single-user (`BS=1`) generation is memory-bandwidth bound [1.1.1], so amortizing weight reads across a parallel block of tokens pays off even more on lower-bandwidth consumer cards than on HBM-equipped datacenter GPUs.

However, it takes **more than just an updated model**—you need both a **model-specific adapter** and **inference engine support**:

1. **Model side (no base model retrain needed):**
SoloSpec leaves the base LLM completely frozen [1.1.1]. You only need the matching **SoloSpec LoRA adapter** (~370 MB for two-pass / ~1.62 GB for one-pass) and the small **LiteTree head** (~8M params) trained for that specific base model [1.1.3, 1.2.3]. The repo even includes a PyTorch script to train your own adapter on-policy [1.2.1].
2. **Inference engine side (the actual bottleneck right now):**
Standard runners like `llama.cpp`, `vLLM`, or `Ollama` can't just load the adapter and get the speedup out of the box [1.1.3]. The serving engine has to implement the SoloSpec execution loop:
* Dynamically toggle the LoRA **on** during the draft pass and **off** during the verify pass on the same frozen base weights [1.1.1, 1.2.1].
* Apply a **hybrid attention mask** (causal over the prefix KV cache, bidirectional inside the draft block) and overwrite those draft KV/recurrent state slots during verification [1.1.1].
* Run the **LiteTree** scoring head to build and verify candidate token trees (and for the one-pass schedule, fuse verifying block $t$ with drafting block $t+1$) [1.1.1, 1.1.3].
* Right now, NVIDIA's fast serving path is a custom **SGLang** setup built for Linux/GB200, plus a slow eager **PyTorch** reference implementation for visualization/debugging [1.1.3, 1.2.1, 1.2.3]. Porting to `vLLM`, `llama.cpp`, or local engines is still up to the community (RFCs are already starting to pop up in local inference repos) [1.3.3].


3. **Hardware & quantization caveats:**
* **Algorithmically hardware-agnostic:** Nothing in SoloSpec requires Blackwell or NVFP4. NVIDIA's own PyTorch reference runs on standard BF16 weights [1.2.3].
* **RTX 50-series (Blackwell, e.g., RTX 5090):** Natively supports **NVFP4**, which is what NVIDIA used to shrink `Qwen3.8-27B` down to ~21.9 GB [1.1.3]. Once engines support the SoloSpec schedule on desktop x86, a 32 GB RTX 5090 is a direct fit for the exact NVFP4 checkpoint.
* **RTX 30/40-series (Ampere / Ada):** No native NVFP4 hardware acceleration. You'd need the inference engine to pair the SoloSpec LoRA/LiteTree loop with **FP8 (Ada), AWQ/GPTQ INT4, or GGUF Q4** base weights instead—totally feasible once `llama.cpp` or `vLLM` adds support, though raw tok/s will scale with your card's memory bandwidth and VRAM ceiling.
