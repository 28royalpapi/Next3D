#!/usr/bin/env python3
"""Run the trained architectural semantic model on a new floor-plan image."""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageOps
import torch
import torch.nn.functional as F
from scipy import ndimage

from train_architecture_perception import CLASSES, UNet, monochrome_full_plan_image, sha256_file


def component_records(mask: np.ndarray, probability: np.ndarray) -> list[dict[str, Any]]:
    labels, count = ndimage.label(mask.astype(bool), structure=np.ones((3, 3), dtype=np.uint8))
    records = []
    for component_id in range(1, count + 1):
        ys, xs = np.nonzero(labels == component_id)
        if len(xs) == 0:
            continue
        records.append({
            "component_id": component_id,
            "pixel_count": int(len(xs)),
            "pixel_bounds_xyxy": [
                int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
            ],
            "centroid_px": [
                round(float(xs.mean()), 3), round(float(ys.mean()), 3)
            ],
            "mean_probability": round(float(probability[ys, xs].mean()), 6),
            "minimum_probability": round(float(probability[ys, xs].min()), 6),
            "maximum_probability": round(float(probability[ys, xs].max()), 6),
        })
    return sorted(records, key=lambda item: item["pixel_count"], reverse=True)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--checkpoint", required=True, type=Path)
    parser.add_argument("--image", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--threshold", type=float, default=0.5)
    parser.add_argument("--threads", type=int, default=2)
    args = parser.parse_args()
    if not 0.0 < args.threshold < 1.0:
        raise ValueError("threshold must be strictly between zero and one.")

    checkpoint_path = args.checkpoint.resolve()
    image_path = args.image.resolve()
    output_dir = args.output_dir.resolve()
    if not checkpoint_path.is_file() or not image_path.is_file():
        raise FileNotFoundError("Both a trained checkpoint and an input drawing image are required.")
    output_dir.mkdir(parents=True, exist_ok=True)
    started = time.time()
    torch.set_num_threads(args.threads)
    checkpoint = torch.load(checkpoint_path, map_location="cpu", weights_only=True)
    if tuple(checkpoint.get("class_order", [])) != CLASSES:
        raise ValueError("Perception checkpoint class order is incompatible with the current runtime.")
    image_size = int(checkpoint["image_size"])
    if image_size < 64 or image_size % 16:
        raise ValueError("Checkpoint image_size must be at least 64 and divisible by 16.")
    model = UNet(width=int(checkpoint["width"])).cpu()
    model.load_state_dict(checkpoint["model_state_dict"], strict=True)
    model.eval()

    input_image_hash = sha256_file(image_path)
    with Image.open(image_path) as source:
        original = source.convert("RGB")
        original_dimensions = list(original.size)
        gray = monochrome_full_plan_image(source, int(input_image_hash[:16], 16))
        # Match the training frame while retaining the exact rectangle to invert on export.
        content = ImageOps.contain(gray, (512, 512), method=Image.Resampling.LANCZOS)
        content_left = (512 - content.width) // 2
        content_top = (512 - content.height) // 2
        normalized = Image.new("L", (512, 512), color=255)
        normalized.paste(content, (content_left, content_top))
    model_input = normalized.resize(
        (image_size, image_size), Image.Resampling.BILINEAR
    )
    tensor = torch.from_numpy(
        np.asarray(model_input, dtype=np.float32)[None, None, ...] / 255.0
    )
    with torch.inference_mode():
        logits = model(tensor)
        probabilities = torch.sigmoid(logits)
        probabilities = F.interpolate(
            probabilities, size=(512, 512), mode="bilinear", align_corners=False
        )[0].cpu().numpy()

    labels = {}
    mask_archive = {}
    class_summary = {}
    for index, class_name in enumerate(CLASSES):
        probability = probabilities[index]
        binary = probability >= args.threshold
        mask = (binary.astype(np.uint8) * 255)
        content_mask = mask[
            content_top:content_top + content.height,
            content_left:content_left + content.width,
        ]
        mask_image = Image.fromarray(content_mask, mode="L").resize(
            tuple(original_dimensions), Image.Resampling.NEAREST
        )
        mask_path = output_dir / f"{class_name}.png"
        mask_image.save(mask_path, optimize=True)
        components = component_records(binary, probability)
        class_summary[class_name] = {
            "positive_pixel_count_512": int(binary.sum()),
            "coverage_ratio": round(float(binary.mean()), 8),
            "mean_probability": round(float(probability.mean()), 6),
            "maximum_probability": round(float(probability.max()), 6),
            "component_count": len(components),
            "components": components,
            "mask_path": mask_path.name,
            "mask_sha256": sha256_file(mask_path),
            "physical_coordinates_available": False,
        }
        labels[class_name] = components
        mask_archive[f"{class_name}_probability"] = probability.astype(np.float16)
        mask_archive[f"{class_name}_mask"] = binary.astype(np.uint8)
    npz_path = output_dir / "architectural_perception.npz"
    np.savez_compressed(npz_path, **mask_archive)

    receipt = {
        "schema_version": "nextai.architecture-perception-inference.v1",
        "status": "PASS",
        "checkpoint": {
            "path": str(checkpoint_path),
            "sha256": sha256_file(checkpoint_path),
            "architecture": "six-channel U-Net",
            "best_epoch": checkpoint.get("epoch"),
            "training_seed": checkpoint.get("seed"),
            "dataset_manifest_sha256": checkpoint.get("dataset_manifest_sha256"),
            "mask_manifest_sha256": checkpoint.get("mask_manifest_sha256"),
        },
        "input": {
            "path": str(image_path),
            "sha256": input_image_hash,
            "original_dimensions_px": original_dimensions,
            "model_frame_px": [512, 512],
            "preprocessing": "source-hash-seeded palette-aware grayscale transform; aspect-ratio-preserving white letterbox; bilinear resize",
        },
        "output": {
            "class_order": list(CLASSES),
            "threshold": args.threshold,
            "content_rectangle_in_model_frame_px": [content_left, content_top, content_left + content.width, content_top + content.height],
            "coordinate_space": "component bounds are model-frame pixels; exported PNG masks are mapped back to original image pixels",
            "physical_scale": "not inferred; supply calibrated dimensions before creating CAD geometry",
            "probability_archive": {
                "path": npz_path.name,
                "sha256": sha256_file(npz_path),
                "bytes": npz_path.stat().st_size,
            },
            "classes": class_summary,
        },
        "uncertainty_policy": [
            "Class masks are learned estimates, not construction-grade geometry.",
            "No room names or room connectivity are inferred by this segmentation checkpoint.",
            "Opening-to-host-wall associations are not predicted.",
            "Staircase-area labels are not stair flight, tread, riser, landing or headroom geometry.",
            "Physical dimensions require independent user-approved image calibration.",
        ],
        "elapsed_seconds": round(time.time() - started, 3),
    }
    receipt_path = output_dir / "architecture_perception_inference_receipt.json"
    receipt_path.write_text(
        json.dumps(receipt, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "status": receipt["status"],
        "checkpoint_sha256": receipt["checkpoint"]["sha256"],
        "input_image_sha256": receipt["input"]["sha256"],
        "class_summary": {
            name: {
                "component_count": value["component_count"],
                "coverage_ratio": value["coverage_ratio"],
                "mean_probability": value["mean_probability"],
            }
            for name, value in class_summary.items()
        },
        "receipt": str(receipt_path),
        "elapsed_seconds": receipt["elapsed_seconds"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
