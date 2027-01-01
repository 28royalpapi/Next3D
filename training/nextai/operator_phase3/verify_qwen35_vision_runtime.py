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
import transformers
from huggingface_hub import snapshot_download
from transformers import AutoModelForImageTextToText, AutoProcessor

MODEL_ID = "Qwen/Qwen3.5-0.8B"
MODEL_REVISION = "2fc06364715b967f1860aea9cf38778875588b17"
TRANSFORMERS_REVISION = "bca8e2bce57fcb10b418a54c37b8585d35449c16"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--image", required=True)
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
        str(snapshot_path),
        trust_remote_code=False,
    )
    model = AutoModelForImageTextToText.from_pretrained(
        str(snapshot_path),
        torch_dtype=torch.bfloat16,
        low_cpu_mem_usage=True,
        trust_remote_code=False,
    )
    model.to("cpu")

    messages = [{
        "role": "user",
        "content": [
            {"type": "image", "image": image},
            {
                "type": "text",
                "text": (
                    "Inspect the attached architectural floor plan. Return ONLY compact JSON, no Markdown or prose. "
                    'Use exactly these five keys with boolean or null values: {"walls":true,"rooms":true,"doors":true,"windows":true,"staircase_areas":null}. '
                    "Use true only when clearly visible, false only when confidently absent, and null when uncertain. "
                    "Do not infer detailed stair flights, risers, landings, dimensions or host-wall identities."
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
        parameter.grad for parameter in model.parameters()
        if parameter.grad is not None
    ]
    if not gradients:
        raise RuntimeError("Image-conditioned backward pass produced no parameter gradients.")
    if not all(torch.isfinite(gradient).all().item() for gradient in gradients):
        raise RuntimeError("Image-conditioned backward pass produced non-finite gradients.")
    gradient_parameter_count = len(gradients)
    del training_output, loss, training_inputs, gradients
    for parameter in model.parameters():
        parameter.grad = None
    model.eval()
    if hasattr(model, "gradient_checkpointing_disable"):
        model.gradient_checkpointing_disable()
    model.config.use_cache = True

    with torch.inference_mode():
        output_ids = model.generate(**model_inputs, max_new_tokens=96, do_sample=False)
    if output_ids.ndim != 2 or output_ids.shape[0] != 1:
        raise RuntimeError(f"Unexpected generation output shape: {tuple(output_ids.shape)}")
    generated = processor.batch_decode(
        output_ids[:, input_ids.shape[1]:],
        skip_special_tokens=True,
        clean_up_tokenization_spaces=False,
    )[0].strip()
    if len(generated) < 3:
        raise RuntimeError("Image-conditioned model returned an empty or trivial response.")
    decoder = json.JSONDecoder()
    structured = None
    for match in re.finditer(r"\{", generated):
        try:
            candidate, _end = decoder.raw_decode(generated[match.start():])
        except json.JSONDecodeError:
            continue
        if isinstance(candidate, dict):
            structured = candidate
            break
    if not isinstance(structured, dict):
        raise RuntimeError("Image-conditioned model did not return parseable JSON: " + generated[:500])
    expected_fields = {"walls", "rooms", "doors", "windows", "staircase_areas"}
    if set(structured) != expected_fields or any(
        value is not None and not isinstance(value, bool) for value in structured.values()
    ):
        raise RuntimeError("Generated JSON does not match the five-class boolean evidence schema.")

    receipt = {
        "schema_version": "nextai.phase3.qwen35-vision-runtime-receipt.v1",
        "status": "PASS",
        "runtime_test": "image_conditioned_cpu_forward_backward_and_generation",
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
        "elapsed_seconds": round(time.time() - started, 3),
        "forward_backward": {
            "status": "PASS",
            "loss_finite": True,
            "gradient_parameter_count": gradient_parameter_count,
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
        "processor_snapshot_path": str(snapshot_path),
        "phase2_adapter_loaded": False,
        "vision_projector": {
            "model_internal_vision_modules": "loaded_with_base_model",
            "separate_phase2_projector_artifact": "NOT_FOUND",
        },
        "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        "limitation": (
            "This proves pinned base-model image-conditioned forward/backward and generation "
            "only. The Phase 2 adapter and separately saved projector are not attached. "
            "The generated description is not an accuracy score or a pixel-level semantic "
            "segmentation result; held-out architecture evaluation and native host execution "
            "remain separate gates."
        ),
    }
    output_path.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
