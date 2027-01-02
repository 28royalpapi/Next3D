# Recover the Phase 2 NextAI local student

**State:** adapter recovered from a retained training audit artifact; GGUF export and post-training evaluation are still pending.
**Date:** 29 December 2026.

## Why this recovery exists

The Phase 2 Kaggle notebook intentionally used --skip-gguf to protect the T4 training window and did not request a merged 16-bit checkpoint. The training process saved the final adapter and its provenance, but it did not produce the files needed by the Windows local runtime. The Kaggle kernel later exited with an error in its post-training report cell after the adapter had already been saved. The adapter itself is not lost.

The final Phase 2 output is preserved in GitHub Actions audit artifact **17927949245**, from workflow run **51989513087**. The artifact expires on **9 January 2027 at 18:26:53 UTC**. Its pinned ZIP SHA-256 is:

```text
241bb6598f5f67f370da7bbdba6f8cfbaa2ad004a0fd3626cf88cbdaa5c9c0d6
```

The final adapter file is 52,796,656 bytes and its SHA-256 is:

```text
3c4631b2a3fc7f1b4760c17bff5717baf88db976e12816b295b6177d343f6b74
```

Its adapter configuration SHA-256 is:

```text
50b81cafc1ded836085dfa11bd19c9cad99ffd5263dc7fa063508e7ab58e8734
```

The adapter is a rank-16 LoRA for Qwen/Qwen3.5-0.8B, with both vision and language target modules. It is not safe to run a text-only adapter merge and discard its visual pathway.

## Verify and extract without retraining

Download the GitHub Actions artifact from the run page, then run:

```powershell
python scripts/export_nextai_phase2_local_model.py --artifact-zip .\nextai-kaggle-cpu-gpu-status.zip --output-dir .\artifacts\nextai-phase2-recovery
```

The command verifies the ZIP, training result, final training configuration, resume receipt, final adapter config, adapter weights, tokenizer, chat template and processor hashes before extracting the final adapter. It excludes optimizer checkpoints, training corpus and other training-state files. It writes phase2-source-manifest.json and ends with NEXTAI_PHASE2_RELEASE_STATUS=BLOCKED_PENDING_PHASE3_AND_EVALUATION.

The resume receipt carries the hash of the **Phase 2 resume configuration** (7bb4425a...); the archived final training configuration has its own SHA-256 (acb32f1a...). They are two different files and the verifier pins them separately.

## Optional multimodal GGUF export

A one-time export requires the pinned Phase 2 Unsloth multimodal environment, access to the matching Qwen3.5-0.8B base model, a CUDA-capable machine with sufficient memory, and a llama.cpp checkout containing convert_hf_to_gguf.py and build/bin/llama-quantize.

```powershell
python scripts/export_nextai_phase2_local_model.py --artifact-zip .\nextai-kaggle-cpu-gpu-status.zip --output-dir .\artifacts\nextai-phase2-export --export --llama-cpp-dir C:\src\llama.cpp
```

The exporter follows the same FastVisionModel.from_pretrained(adapter_dir), save_pretrained_merged(..., save_method="merged_16bit") and save_pretrained_gguf(..., quantization_method="q4_k_m") path used by the repository trainer. It then converts the multimodal projector to Q8_0 with the existing packaging/nextai/quantize-mmproj-q8.sh helper. It refuses a text-only export or a missing projector.

The resulting Phase 2 candidate remains provisional. The current release runtime installer still validates the older 6,000-step package, and this recovery script intentionally does not bypass that guard. Before the Phase 2 candidate can replace the old local runtime, complete post-training per-domain validation, held-out evaluation, multimodal image-input checks, native plan-generation benchmarks, runtime packaging tests and the Phase 3 implementation-training decision. Do not call this artifact the final Local model.

## Phase 1/2/3 weight lineage

Phase 1 (6,000 steps) is already part of the Phase 2 adapter's sequential training lineage. Phase 2 continued from that adapter for another 10,000 steps; the verified cumulative total is 16,000. Phase 3, when its reviewed dataset and gates are complete, should continue from this final Phase 2 adapter. Do not add, average or concatenate Phase 1, Phase 2 and Phase 3 tensor files. Do not include external ChatGPT or other hosted reasoning model weights in the local model. External reasoning is an interchangeable planner, not part of the NextAI student weight lineage.