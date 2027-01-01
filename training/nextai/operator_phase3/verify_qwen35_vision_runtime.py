#!/usr/bin/env python3
"""Real image-conditioned runtime check for pinned Qwen3.5-0.8B."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import sys
import time
from pathlib import Path

import torch
from PIL import Image
import transformers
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
        image = source.convert("RGB")
        image_size = image.size
        if min(image_size) < 256:
            raise RuntimeError(f"Input image is too small for the compatibility check: {image_size}")

    started = time.time()
    processor = AutoProcessor.from_pretrained(
        MODEL_ID,
        revision=MODEL_REVISION,
        trust_remote_code=False,
    )
    model = AutoModelForImageTextToText.from_pretrained(
        MODEL_ID,
        revision=MODEL_REVISION,
        torch_dtype=torch.bfloat16,
        low_cpu_mem_usage=True,
        trust_remote_code=False,
    )
    model.eval()
    model.to("cpu")

    messages = [{
        "role": "user",
        "content": [
            {"type": "image", "image": image},
            {
                "type": "text",
                "text": (
                    "Inspect this architectural floor plan. Return a compact JSON object "
                    "with three fields: visible_wall_evidence, visible_opening_evidence, "
                    "and visible_room_evidence. Report uncertainty instead of guessing."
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
    with torch.inference_mode():
        output_ids = model.generate(**model_inputs, max_new_tokens=48, do_sample=False)
    if output_ids.ndim != 2 or output_ids.shape[0] != 1:
        raise RuntimeError(f"Unexpected generation output shape: {tuple(output_ids.shape)}")
    generated = processor.batch_decode(
        output_ids[:, input_ids.shape[1]:],
        skip_special_tokens=True,
        clean_up_tokenization_spaces=False,
    )[0].strip()
    if len(generated) < 3:
        raise RuntimeError("Image-conditioned model returned an empty or trivial response.")

    receipt = {
        "schema_version": "nextai.phase3.qwen35-vision-runtime-receipt.v1",
        "status": "PASS",
        "runtime_test": "image_conditioned_cpu_generation",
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
        "elapsed_seconds": round(time.time() - started, 3),
        "optimizer_steps": 0,
        "phase2_adapter_loaded": False,
        "limitation": (
            "This proves base-model image-conditioned runtime compatibility only. "
            "It does not prove Phase 2 adapter attachment, architectural accuracy, "
            "training readiness or native host execution."
        ),
    }
    output_path.write_text(json.dumps(receipt, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(receipt, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
