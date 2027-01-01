#!/usr/bin/env python3
"""Real image-conditioned runtime check for pinned Qwen3.5-0.8B."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import resource
import sys
import time
from pathlib import Path

import torch
from PIL import Image, ImageOps

from architecture_vision_output import (
    ARCHITECTURE_VISION_PROMPT,
    validate_architecture_vision_response,
)
import transformers
from huggingface_hub import snapshot_download
from transformers import AutoModelForImageTextToText, AutoProcessor
from peft import PeftModel

MODEL_ID = "Qwen/Qwen3.5-0.8B"
MODEL_REVISION = "2fc06364715b967f1860aea9cf38778875588b17"
TRANSFORMERS_REVISION = "bca8e2bce57fcb10b418a54c37b8585d35449c16"
PHASE2_ADAPTER_SHA256 = "3c4631b2a3fc7f1b4760c17bff5717baf88db976e12816b295b6177d343f6b74"
PHASE2_ADAPTER_CONFIG_SHA256 = "50b81cafc1ded836085dfa11bd19c9cad99ffd5263dc7fa063508e7ab58e8734"
PHASE2_PROCESSOR_CONFIG_SHA256 = "bfbc24af59a3e73a9cd0653b8d4ae758dfaec4e3e6c15dfb1c6c8ee8d5683c85"
PHASE2_TOKENIZER_SHA256 = "06b9509352d2af50381ab2247e083b80d32d5c0aba91c272ca9ff729b6a0e523"
PHASE2_TOKENIZER_CONFIG_SHA256 = "a27c2005b0a17cfdfddaa59ef7aef683100544c3602ab42f56bdd2c89e871175"
PHASE2_CHAT_TEMPLATE_SHA256 = "273d8e0e683b885071fb17e08d71e5f2a5ddfb5309756181681de4f5a1822d80"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", required=True)
    parser.add_argument("--adapter-dir", required=True, type=Path)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    image_path = Path(args.image).resolve()
    output_path = Path(args.output).resolve()
    if not image_path.is_file():
        raise FileNotFoundError(image_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    image_hash = sha256_file(image_path)
    with Image.open(image_path) as source:
        source_image = source.convert("RGB")
        original_image_size = source_image.size
        # Preserve the source plan's aspect ratio in a fixed 512x512 input.
        image = ImageOps.pad(source_image, (512, 512), method=Image.Resampling.LANCZOS, color="white")
        image_size = image.size
    from io import BytesIO
    normalized_buffer = BytesIO()
    image.save(normalized_buffer, format="PNG", optimize=True)
    normalized_image_bytes = normalized_buffer.getvalue()
    normalized_image_hash = hashlib.sha256(normalized_image_bytes).hexdigest()

    adapter_dir = args.adapter_dir.expanduser().resolve()
    if not adapter_dir.is_dir():
        raise FileNotFoundError(f"Phase 2 adapter directory not found: {adapter_dir}")
    adapter_hashes = {
        "adapter_model.safetensors": PHASE2_ADAPTER_SHA256,
        "adapter_config.json": PHASE2_ADAPTER_CONFIG_SHA256,
        "processor_config.json": PHASE2_PROCESSOR_CONFIG_SHA256,
        "tokenizer.json": PHASE2_TOKENIZER_SHA256,
        "tokenizer_config.json": PHASE2_TOKENIZER_CONFIG_SHA256,
        "chat_template.jinja": PHASE2_CHAT_TEMPLATE_SHA256,
    }
    for filename, expected in adapter_hashes.items():
        candidate = adapter_dir / filename
        if not candidate.is_file():
            raise FileNotFoundError(f"Required Phase 2 adapter file is missing: {filename}")
        actual = sha256_file(candidate)
        if actual != expected:
            raise RuntimeError(f"Phase 2 adapter file hash mismatch for {filename}: {actual}")
    adapter_config = json.loads((adapter_dir / "adapter_config.json").read_text(encoding="utf-8"))
    if adapter_config.get("base_model_name_or_path") != MODEL_ID:
        raise RuntimeError("Phase 2 adapter base model does not match pinned Qwen3.5-0.8B.")
    if adapter_config.get("peft_type") != "LORA" or int(adapter_config.get("r", 0)) != 16:
        raise RuntimeError("Expected the hash-pinned Phase 2 rank-16 LoRA adapter.")
    target_modules = str(adapter_config.get("target_modules", ""))
    if not any(token in target_modules.lower() for token in ("visual", "vision", "image", "patch")) or not ("model" in target_modules.lower() and "layers" in target_modules.lower()):
        raise RuntimeError("Phase 2 adapter target-module expression does not cover vision and language modules.")

    started = time.time()
    snapshot_path = Path(snapshot_download(
        repo_id=MODEL_ID,
        revision=MODEL_REVISION,
    )).resolve()
    model_files = []
    for file_path in sorted(item for item in snapshot_path.rglob("*") if item.is_file()):
        relative = file_path.relative_to(snapshot_path).as_posix()
        model_files.append({
            "path": relative,
            "bytes": file_path.stat().st_size,
            "sha256": sha256_file(file_path),
        })
    weight_files = [item for item in model_files if item["path"].endswith(".safetensors")]
    if not weight_files:
        raise RuntimeError("Pinned model snapshot contains no safetensors weight files.")
    processor = AutoProcessor.from_pretrained(
        str(adapter_dir),
        trust_remote_code=False,
    )
    base_model = AutoModelForImageTextToText.from_pretrained(
        str(snapshot_path),
        torch_dtype=torch.bfloat16,
        low_cpu_mem_usage=True,
        trust_remote_code=False,
    )
    base_model.to("cpu")
    model = PeftModel.from_pretrained(
        base_model,
        str(adapter_dir),
        is_trainable=True,
    )
    trainable_lora = [
        (name, parameter) for name, parameter in model.named_parameters()
        if parameter.requires_grad and "lora_" in name.lower()
    ]
    vision_trainable = [
        name for name, _ in trainable_lora
        if re.search(r"visual|vision|image|patch", name, re.IGNORECASE)
    ]
    language_trainable = [
        name for name, _ in trainable_lora
        if (re.search(r"language|text", name, re.IGNORECASE) or "model.layers." in name)
        and name not in vision_trainable
    ]
    if not vision_trainable or not language_trainable:
        raise RuntimeError(
            "Loaded Phase 2 adapter does not expose trainable vision and language LoRA modules: "
            f"vision={len(vision_trainable)}, language={len(language_trainable)}"
        )

    messages = [{
        "role": "user",
        "content": [
            {"type": "image", "image": image},
            {
                "type": "text",
                "text": (
                    ARCHITECTURE_VISION_PROMPT
                ),
            },
        ],
    }]
    encoded = processor.apply_chat_template(
        messages,
        tokenize=True,
        add_generation_prompt=True,
        return_tensors="pt",
        return_dict=True,
    )
    if "pixel_values" not in encoded:
        raise RuntimeError(f"Processor did not produce pixel_values. Keys={sorted(encoded.keys())}")
    pixel_values = encoded["pixel_values"]
    if not isinstance(pixel_values, torch.Tensor) or pixel_values.numel() == 0:
        raise RuntimeError("Processor returned empty pixel_values.")
    if not torch.isfinite(pixel_values).all():
        raise RuntimeError("Processor image tensor contains NaN or infinity.")
    image_token_id = getattr(model.config, "image_token_id", None)
    input_ids = encoded.get("input_ids")
    if input_ids is None or input_ids.ndim != 2:
        raise RuntimeError("Processor did not produce a two-dimensional input_ids tensor.")
    if image_token_id is None:
        raise RuntimeError("Model config does not declare image_token_id.")
    if not torch.any(input_ids == int(image_token_id)):
        raise RuntimeError("Image token ID is absent from the processed image prompt.")

    model_inputs = {key: value for key, value in encoded.items()}
    # Exercise a real image-conditioned forward/backward pass without an optimizer.
    # Gradient checkpointing keeps the CPU smoke test within the runner's memory budget.
    labels = input_ids.clone()
    labels[labels == int(image_token_id)] = -100
    if "attention_mask" in model_inputs:
        labels[model_inputs["attention_mask"] == 0] = -100
    model.train()
    model.config.use_cache = False
    if hasattr(model, "gradient_checkpointing_enable"):
        model.gradient_checkpointing_enable()
    training_inputs = dict(model_inputs)
    training_inputs["labels"] = labels
    with torch.enable_grad():
        training_output = model(**training_inputs, use_cache=False)
        loss = training_output.loss
        if loss is None or not torch.isfinite(loss):
            raise RuntimeError("Image-conditioned forward pass returned a non-finite loss.")
        loss.backward()
    gradients = [
        (name, parameter.grad) for name, parameter in model.named_parameters()
        if parameter.requires_grad and "lora_" in name.lower() and parameter.grad is not None
    ]
    if not gradients:
        raise RuntimeError("Image-conditioned backward pass produced no Phase 2 LoRA gradients.")
    if not all(torch.isfinite(gradient).all().item() for _, gradient in gradients):
        raise RuntimeError("Image-conditioned backward pass produced non-finite LoRA gradients.")
    vision_gradient_count = sum(
        1 for name, _ in gradients
        if re.search(r"visual|vision|image|patch", name, re.IGNORECASE)
    )
    language_gradient_count = sum(
        1 for name, _ in gradients
        if (re.search(r"language|text", name, re.IGNORECASE) or "model.layers." in name)
    )
    if not vision_gradient_count or not language_gradient_count:
        raise RuntimeError(
            "Image-conditioned backward pass did not train both visual and language LoRA paths: "
            f"vision={vision_gradient_count}, language={language_gradient_count}"
        )
    gradient_parameter_count = len(gradients)
    del training_output, loss, training_inputs, gradients
    for parameter in model.parameters():
        parameter.grad = None
    model.eval()
    if hasattr(model, "gradient_checkpointing_disable"):
        model.gradient_checkpointing_disable()
    model.config.use_cache = True

    with torch.inference_mode():
        output_ids = model.generate(**model_inputs, max_new_tokens=768, do_sample=False)
    if output_ids.ndim != 2 or output_ids.shape[0] != 1:
        raise RuntimeError(f"Unexpected generation output shape: {tuple(output_ids.shape)}")
    generated = processor.batch_decode(
        output_ids[:, input_ids.shape[1]:],
        skip_special_tokens=True,
        clean_up_tokenization_spaces=False,
    )[0].strip()
    if len(generated) < 3:
        raise RuntimeError("Image-conditioned model returned an empty or trivial response.")
    try:
        structured, architecture_vision_evidence = validate_architecture_vision_response(generated)
    except ValueError as exc:
        diagnostic = {
            "schema_version": "nextai.phase3.qwen35-vision-runtime-diagnostic.v1",
            "status": "FAILED",
            "failure_stage": "architecture_vision_output_validation",
            "model_id": MODEL_ID,
            "model_revision": MODEL_REVISION,
            "source_image_sha256": image_hash,
            "processed_image_sha256": normalized_image_hash,
            "phase2_adapter_sha256": PHASE2_ADAPTER_SHA256,
            "generated_text": generated,
            "generated_token_count": int(output_ids.shape[1] - input_ids.shape[1]),
            "validation_error": str(exc),
            "limitation": (
                "Diagnostic output only; no image-conditioned compatibility or semantic "
                "acceptance is claimed when this status is FAILED."
            ),
        }
        output_path.write_text(
            json.dumps(diagnostic, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        print(json.dumps(diagnostic, indent=2, ensure_ascii=False))
        raise RuntimeError(str(exc)) from exc

    receipt = {
        "schema_version": "nextai.phase3.qwen35-vision-runtime-receipt.v1",
        "status": "PASS",
        "runtime_test": "image_conditioned_cpu_forward_backward_and_generation",
        "compatibility_scope": {
            "status": "PASS",
            "image_tensor_finite": True,
            "image_token_present": True,
            "vision_lora_gradient_parameters": vision_gradient_count,
            "language_lora_gradient_parameters": language_gradient_count,
            "structured_response_schema": "language_nlp_trace_v1",
            "semantic_accuracy_claimed": False,
        },
        "source_image_sha256": image_hash,
        "processed_image_sha256": normalized_image_hash,
        "processed_image_size_px": {"width": image_size[0], "height": image_size[1]},
        "source_image_size_px": {"width": original_image_size[0], "height": original_image_size[1]},
        "model_id": MODEL_ID,
        "model_revision": MODEL_REVISION,
        "transformers_revision": TRANSFORMERS_REVISION,
        "transformers_version": transformers.__version__,
        "torch_version": torch.__version__,
        "python_version": sys.version,
        "platform": platform.platform(),
        "device": "cpu",
        "dtype": str(next(model.parameters()).dtype),
        "image_path": str(image_path),
        "image_sha256": image_hash,
        "image_size_px": {"width": image_size[0], "height": image_size[1]},
        "processor_class": type(processor).__name__,
        "model_class": type(model).__name__,
        "input_tensor_shapes": {
            key: list(value.shape) for key, value in encoded.items()
            if isinstance(value, torch.Tensor)
        },
        "pixel_values_finite": True,
        "image_token_id": int(image_token_id),
        "image_token_present": True,
        "generated_token_count": int(output_ids.shape[1] - input_ids.shape[1]),
        "generated_text": generated,
        "generated_json": structured,
        "generated_json_valid": True,
        "architecture_vision_evidence": architecture_vision_evidence,
        "elapsed_seconds": round(time.time() - started, 3),
        "forward_backward": {
            "status": "PASS",
            "loss_finite": True,
            "gradient_parameter_count": gradient_parameter_count,
            "vision_lora_gradient_parameters": vision_gradient_count,
            "language_lora_gradient_parameters": language_gradient_count,
            "optimizer_steps": 0,
        },
        "optimizer_steps": 0,
        "model_snapshot": {
            "revision": MODEL_REVISION,
            "file_count": len(model_files),
            "total_bytes": sum(item["bytes"] for item in model_files),
            "safetensors_bytes": sum(item["bytes"] for item in weight_files),
            "files": model_files,
        },
        "processor_source": "phase2_adapter_directory (hash-verified processor_config, tokenizer and chat template)",
        "phase2_adapter_loaded": True,
        "phase2_adapter": {
            "adapter_sha256": PHASE2_ADAPTER_SHA256,
            "adapter_config_sha256": PHASE2_ADAPTER_CONFIG_SHA256,
            "processor_config_sha256": PHASE2_PROCESSOR_CONFIG_SHA256,
            "tokenizer_sha256": PHASE2_TOKENIZER_SHA256,
            "tokenizer_config_sha256": PHASE2_TOKENIZER_CONFIG_SHA256,
            "chat_template_sha256": PHASE2_CHAT_TEMPLATE_SHA256,
            "adapter_rank": int(adapter_config["r"]),
            "peft_version_in_config": adapter_config.get("peft_version"),
            "peft_runtime_version": __import__("peft").__version__,
            "trainable_lora_parameter_count": len(trainable_lora),
            "trainable_vision_lora_parameter_count": len(vision_trainable),
            "trainable_language_lora_parameter_count": len(language_trainable),
            "vision_lora_parameter_names": vision_trainable[:12],
            "language_lora_parameter_names": language_trainable[:12],
        },
        "vision_projector": {
            "model_internal_vision_modules": "loaded_with_base_model",
            "phase2_vision_lora": "attached_and_forward_backward_verified",
            "separate_projector_checkpoint": "not_present_in_phase2_adapter; base model vision projector retained",
        },
        "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "limitation": (
            "This proves the hash-pinned Phase 2 LoRA is attached to the pinned Qwen3.5-0.8B base model, the exact Phase 2 processor/tokenizer files are used, and image-conditioned forward/backward produces finite gradients in both visual and language adapter modules on CPU. It does not prove held-out architectural accuracy, native host execution, or deployment-GPU performance."
        ),
    }
    output_path.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
