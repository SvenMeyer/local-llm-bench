# Fresh-Session Handover (2026-12-23 Evening)

Start a fresh session from this document. Every track from [`docs/2026-12-23_optimization-tracks-report.md`](2026-12-23_optimization-tracks-report.md) (Tracks 2, 3A, 3B, 4, 5A, 5B) is complete, verified, and committed.

---

## 1. Workstation & Session-Start Checklist

- **Hardware:** Dell XPS 15 9530 · Intel Core i7-13700H (6P/12t + 8E, `avx_vnni`, no AVX-512) · 125 GiB DDR5 · RTX 4070 Laptop 8 GB (`sm_89`, 35 W steady TDP, PCIe Gen4 x8 `12.6–12.7 GB/s`).
- **Always check at session start:**
  ```bash
  lsmod | grep gpu_unlock && cat /sys/module/gpu_unlock/parameters/targets
  # Expected: 0000:01:00.0
  ```
- **Benchmarking rules (from `AGENTS.md`):** 8-bit (`int8`/`q8_0`) KV cache + flash attention ON; cool to `SEN6 <= 56 °C` & `CPU <= 62 °C` between runs; state expected wall time + local ETA before launching benchmarks; confirm with user before filing/editing public GitHub issues or PRs.

---

## 2. Verified Production Baselines (as of 2026-12-23)

| Model / Engine | Launcher / Binary | Verified Speed & Gates |
|---|---|---|
| **Qwen4-35B-A3B GSQ-RCO `IQ3_XXS`** (Strata `v0.2.40` `strata-pr10852-fix150` + Control `0.1.92`) | [`launchers/qwen4-35b-strata-official-serve.sh`](../launchers/qwen4-35b-strata-official-serve.sh) (`PREFILL=auto`, `STRATA_L3_PF=0`, default `9w 5P+4E`, `--kv-resident 16384 --vram-reserve-mib 160`, 9 env flags) | **`87.4–87.6 t/s`** steady 34 W ABBA (`103.1 t/s` peak agent), `1,729` 5.3K PP, `1,761` 10–63K PP (`0` KV overflows), **`80.8 t/s` @ 148K** (`4/4` needle recall, `1,625` PP, `0` overflows), **`2/2` `pi v1.11.0`** codemode (`27.4s`) |
| **NemoChonk-Nano-95B `Compact.strata`** (`ncx 0.1.91 + #10604` `NCX_CPU_INT8=1`, `NCX_GPU_SAMPLE=1`, defaults) | `/home/sum/DEV/AI/engines/Strata-v0240-ncx-pr10604/build-ncx/ncx` | **`39.40 t/s`** `spec2` (`34.30` plain), **`34.05 t/s`** PatchEval-sampled serve, **`2/2` `pi v1.11.0`** codemode (`64.9s`, `0` tool errors) |
| **NemoChonk-Nano-95B `UD-Q4_K_XL`** (`Strata-track-a`, clean `ff13203`, `STRATA_NC_MTP_SHORT_VOCAB=65536`) | `/home/sum/DEV/AI/engines/Strata-track-a/build/strata-nemochonk` | **`41.06`** `CODE_NEW` / **`32.43`** `PROSE` / **`41.43`** `CODE_EDIT` / **`38.74`** `SAMPLED`, **`2/2` `pi v1.11.0`** codemode (`71.8s`, `0` tool errors) |
| **`pi` CLI** | `pi v1.11.0` (`--modes build` required for file-editing tasks when `pi-agent-modes` is installed) | **6/6 PASS** across all 3 production stacks |

---

## 3. Upstream `Niko1221/Strata` PRs & Ready Fork Branches

### Open Upstream PRs (Check status / maintainer reviews)
1. **[`Niko1221/Strata#10604`](https://github.com/Niko1221/Strata/pull/10604)** — `ncx` AVX-VNNI `NCX_CPU_INT8=1` (`Compact.strata` `+19.3%` plain / `+15.1%` spec).
2. **[`Niko1221/Strata#10852`](https://github.com/Niko1221/Strata/pull/10852)** — PCIe ASPM wake for `probe_pcie_bw` (`1.7 → 12.7 GB/s`).
3. **[`Niko1221/Strata#11104`](https://github.com/Niko1221/Strata/pull/11104)** — `CpuMoeMissPool` `1.50×` calibration fix on `v0.2.40`.
4. **[`Niko1221/Strata#11117`](https://github.com/Niko1221/Strata/pull/11117)** *(NEW, filed 2026-12-23)* — `[Engine] Disable auto STRATA_L3_PF static row slices on mixed hybrid P+E CPU pools` (`Fixes #7154`, 4 files, `+17/-3`, commit `2b50ce35d` on `SvenMeyer:fix/hybrid-l3-pf-static-slices`).

### Pushed to Fork, Ready for Optional Feature PR (Awaiting User Approval)
- **Branch:** `SvenMeyer:ncx-iq-avxvnni` (commit `1abcb0ffc`, worktree `/home/sum/DEV/AI/engines/Strata-v0240-ncx-iq-avxvnni`, 6 files, `+882/-215`, `check_no_ggml.py --sources` = `0 problem(s)`).
- **What it adds:** AVX-VNNI (`vpdpwssd`/`vpdpbusd`), 2-row `M=1` unroll, and hoisted `Q8_K` activation quantization for `ncx` GGUF IQ/K CPU experts (`+15%` to `+45.6%` speedups, `0` bit-diffs `avxvnni` vs `avx2`).
- **Next step:** Because `CONTRIBUTING.md` requires a linked issue or maintainer scope check for feature PRs > 600 lines (or trimming the synthetic test harness), confirm with user whether to open a brief tracking issue or submit directly to `Niko1221/Strata`.

---

## 4. Prioritized Next-Session Opportunities

1. **Finish `NemoChonk-Nano-95B-A7B-Ultra.strata` (50.7 GB) download & run cooled ABBA vs `Compact.strata` (36 GB):**
   - Partial download is saved at `/home/sum/DEV/AI/models/nemochonk-strata/NemoChonk-Nano-95B-A7B-Ultra.strata.part` (~37 GB / 50.7 GB as of 19:07 AEDT; may already have finished if background `curl` completed).
   - Resume command if `.part` still exists:
     ```bash
     curl -sL --retry 5 --retry-delay 5 -C - \
       -o /home/sum/DEV/AI/models/nemochonk-strata/NemoChonk-Nano-95B-A7B-Ultra.strata.part \
       "https://huggingface.co/strata-engine/NemoChonk-Nano-95B-A7B-Preview-Strata/resolve/main/NemoChonk-Nano-95B-A7B-Ultra.strata" && \
     mv /home/sum/DEV/AI/models/nemochonk-strata/NemoChonk-Nano-95B-A7B-Ultra.strata.part \
        /home/sum/DEV/AI/models/nemochonk-strata/NemoChonk-Nano-95B-A7B-Ultra.strata
     ```
   - Run cooled 2-pass ABBA on `ncx 0.1.91 + #10604` (`NCX_CPU_INT8=1`): compare `spec2`, `ncx serve` PatchEval speed, quality (`pi v1.11.0` codemode / PatchEval), and RAM bandwidth impact vs `Compact.strata`.
2. **Track Upstream PRs (`#10604`, `#10852`, `#11104`, `#11117`) & Next Strata Release:**
   - Check CI status and maintainer feedback on all 4 PRs; update if review comments arrive.
   - When `v0.2.41+` lands, run the `.agents/skills/strata-release-eval/SKILL.md` playbook.
3. **Watch for NemoChonk-Nano-95B GSQ-RCO GGUF Release:**
   - Re-check `Strata/terminal/data/nemochonk-sources.json` (`gsqrco_released`) and `ISTA-DASLab` on Hugging Face.
   - Once released, benchmark end-to-end on our `fork/ncx-iq-avxvnni` build (`IQ3_XXS` `+26–29%` CPU expert speedup already ready and validated).
4. **Optional Track 1 (Skipped in Previous Session) — Thermal-Aware Agent Pacing:**
   - Only if long multi-turn PatchEval sessions show `SEN6` brake cycling (`>60 °C` -> 400 MHz); evaluate adaptive inter-turn cooldown in `bench/nc-patcheval-batch.py` or launcher wrapper.
5. **Pre-existing Uncommitted Workspace Items (Not Touched in This Session):**
   - Review whether to commit or clean up pre-existing working-tree items in `local-llm-bench`: `.agents/`, `bench/prompts/`, `bench/strata-release-*.py`, `docs/2026-12-23_handover_optimization-opportunities.md`, `docs/2026-12-23_handover_strata-v0240-benchmarks-and-prs.md`, `launchers/nemochonk-nano-95b-strata-serve.sh`, `launchers/qwen38-flash-next-strata-serve.sh`, and `xps15-9560/`.
