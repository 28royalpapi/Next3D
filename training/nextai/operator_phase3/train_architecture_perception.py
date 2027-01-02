#!/usr/bin/env python3
"""Train and evaluate a group-isolated architectural semantic segmenter."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
import torch
from torch import nn
from torch.utils.data import DataLoader, Dataset
from scipy import ndimage

CLASSES = ("wall", "room", "door", "window", "staircase_area", "balcony")
SPLITS = ("train", "validation", "test")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def monochrome_full_plan_image(source: Image.Image, seed: int) -> Image.Image:
    """Convert a semantic palette rendering into a per-plan monochrome drawing.

    Black linework and the white page remain black/white. Filled semantic regions
    receive independent, deterministic light-grey values so fixed palette colours
    cannot be used as class labels by the perception network.
    """
    if source.mode != "P":
        return source.convert("L")
    palette_values = source.getpalette()
    if not palette_values or len(palette_values) < 768:
        raise ValueError("Semantic output raster has no complete 256-colour palette.")
    palette = np.asarray(palette_values[:768], dtype=np.uint8).reshape(256, 3)
    indices = np.asarray(source, dtype=np.uint8)
    lookup = np.full(256, 255, dtype=np.uint8)
    rng = np.random.default_rng(seed)
    used_indices = np.unique(indices)
    for palette_index in used_indices:
        rgb = palette[int(palette_index)].astype(np.float32)
        luminance = float(rgb @ np.asarray([0.2126, 0.7152, 0.0722], dtype=np.float32))
        if luminance <= 18.0:
            value = 0
        elif luminance >= 245.0:
            value = 255
        else:
            value = int(rng.integers(112, 236))
        lookup[int(palette_index)] = value
    return Image.fromarray(lookup[indices], mode="L")


class PlanDataset(Dataset):
    def __init__(self, samples: list[dict[str, Any]], image_size: int, augment: bool):
        self.samples = samples
        self.image_size = image_size
        self.augment = augment

    def __len__(self) -> int:
        return len(self.samples)

    def __getitem__(self, index: int) -> tuple[torch.Tensor, torch.Tensor]:
        item = self.samples[index]
        image_seed = int(item["image_sha256"][:16], 16)
        if self.augment:
            image_seed = random.getrandbits(64)
        with Image.open(item["image_path"]) as source:
            image = monochrome_full_plan_image(source, image_seed).resize(
                (self.image_size, self.image_size), Image.Resampling.BILINEAR
            )
        x = np.asarray(image, dtype=np.float32)[None, ...] / 255.0
        with np.load(item["mask_path"], allow_pickle=False) as archive:
            mask = archive["masks"]
            labels = tuple(str(value) for value in archive["class_names"].tolist())
        if labels != CLASSES or mask.shape != (len(CLASSES), 512, 512):
            raise ValueError(f"Unexpected semantic target class order/shape for {item['plan_id']}.")
        y_planes = []
        for channel in mask:
            plane = Image.fromarray(channel.astype(np.uint8), mode="L").resize(
                (self.image_size, self.image_size), Image.Resampling.NEAREST
            )
            y_planes.append(np.asarray(plane, dtype=np.float32) / 255.0)
        y = np.stack(y_planes, axis=0)
        if self.augment:
            if random.random() < 0.5:
                x, y = x[:, :, ::-1].copy(), y[:, :, ::-1].copy()
            if random.random() < 0.5:
                x, y = x[:, ::-1, :].copy(), y[:, ::-1, :].copy()
        return torch.from_numpy(x), torch.from_numpy(y)


class ConvBlock(nn.Module):
    def __init__(self, in_channels: int, out_channels: int):
        super().__init__()
        self.block = nn.Sequential(
            nn.Conv2d(in_channels, out_channels, 3, padding=1, bias=False),
            nn.BatchNorm2d(out_channels),
            nn.ReLU(inplace=True),
            nn.Conv2d(out_channels, out_channels, 3, padding=1, bias=False),
            nn.BatchNorm2d(out_channels),
            nn.ReLU(inplace=True),
        )

    def forward(self, value: torch.Tensor) -> torch.Tensor:
        return self.block(value)


class UNet(nn.Module):
    def __init__(self, in_channels: int = 1, out_channels: int = len(CLASSES), width: int = 16):
        super().__init__()
        self.encoder1 = ConvBlock(in_channels, width)
        self.encoder2 = ConvBlock(width, width * 2)
        self.encoder3 = ConvBlock(width * 2, width * 4)
        self.encoder4 = ConvBlock(width * 4, width * 8)
        self.bottleneck = ConvBlock(width * 8, width * 16)
        self.pool = nn.MaxPool2d(2)
        self.up4 = nn.ConvTranspose2d(width * 16, width * 8, 2, stride=2)
        self.decode4 = ConvBlock(width * 16, width * 8)
        self.up3 = nn.ConvTranspose2d(width * 8, width * 4, 2, stride=2)
        self.decode3 = ConvBlock(width * 8, width * 4)
        self.up2 = nn.ConvTranspose2d(width * 4, width * 2, 2, stride=2)
        self.decode2 = ConvBlock(width * 4, width * 2)
        self.up1 = nn.ConvTranspose2d(width * 2, width, 2, stride=2)
        self.decode1 = ConvBlock(width * 2, width)
        self.head = nn.Conv2d(width, out_channels, 1)

    def forward(self, value: torch.Tensor) -> torch.Tensor:
        e1 = self.encoder1(value)
        e2 = self.encoder2(self.pool(e1))
        e3 = self.encoder3(self.pool(e2))
        e4 = self.encoder4(self.pool(e3))
        b = self.bottleneck(self.pool(e4))
        d4 = self.decode4(torch.cat((self.up4(b), e4), dim=1))
        d3 = self.decode3(torch.cat((self.up3(d4), e3), dim=1))
        d2 = self.decode2(torch.cat((self.up2(d3), e2), dim=1))
        d1 = self.decode1(torch.cat((self.up1(d2), e1), dim=1))
        return self.head(d1)


def dice_loss(logits: torch.Tensor, targets: torch.Tensor) -> torch.Tensor:
    probabilities = torch.sigmoid(logits)
    dimensions = (0, 2, 3)
    intersection = (probabilities * targets).sum(dim=dimensions)
    denominator = probabilities.sum(dim=dimensions) + targets.sum(dim=dimensions)
    dice = (2.0 * intersection + 1.0) / (denominator + 1.0)
    return 1.0 - dice.mean()


def training_class_positive_weights(
    samples: list[dict[str, Any]],
    *,
    maximum_weight: float = 10.0,
) -> dict[str, Any]:
    """Compute sparse-class BCE weights from training masks only.

    Uses sqrt(negative_pixels / positive_pixels) to avoid an excessive
    inverse-frequency correction. Validation and test labels are never read.
    """
    if not samples:
        raise ValueError("Training-class weighting requires non-empty training samples.")
    if not math.isfinite(maximum_weight) or maximum_weight < 1.0:
        raise ValueError("maximum_weight must be finite and at least 1.")
    positive_pixels = np.zeros(len(CLASSES), dtype=np.int64)
    total_pixels = 0
    for sample in samples:
        with np.load(sample["mask_path"], allow_pickle=False) as archive:
            masks = archive["masks"]
            class_names = tuple(str(value) for value in archive["class_names"].tolist())
        if class_names != CLASSES or masks.shape != (len(CLASSES), 512, 512):
            raise ValueError(f"Invalid training mask class order or shape: {sample['plan_id']}")
        positive_pixels += np.count_nonzero(masks, axis=(1, 2))
        total_pixels += int(masks.shape[1] * masks.shape[2])
    if total_pixels <= 0 or np.any(positive_pixels <= 0) or np.any(positive_pixels >= total_pixels):
        raise ValueError("Every class must have positive and negative pixels in the training split.")
    negative_pixels = total_pixels - positive_pixels
    raw_weights = np.sqrt(negative_pixels.astype(np.float64) / positive_pixels.astype(np.float64))
    weights = np.clip(raw_weights, 1.0, maximum_weight)
    return {
        "method": "sqrt_negative_over_positive_pixel_ratio_capped",
        "source_split": "train_only",
        "training_plan_count": len(samples),
        "training_building_group_count": len({str(sample["group_id"]) for sample in samples}),
        "total_pixels_per_class": int(total_pixels),
        "positive_pixels": {name: int(positive_pixels[i]) for i, name in enumerate(CLASSES)},
        "negative_pixels": {name: int(negative_pixels[i]) for i, name in enumerate(CLASSES)},
        "raw_positive_weights": {name: float(raw_weights[i]) for i, name in enumerate(CLASSES)},
        "positive_weights": {name: float(weights[i]) for i, name in enumerate(CLASSES)},
        "maximum_weight": float(maximum_weight),
        "validation_labels_used": False,
        "test_labels_used": False,
    }


def combined_loss(
    logits: torch.Tensor,
    targets: torch.Tensor,
    positive_weights: torch.Tensor,
) -> torch.Tensor:
    expected_shape = (1, len(CLASSES), 1, 1)
    if tuple(positive_weights.shape) != expected_shape:
        raise ValueError(f"positive_weights must have shape {expected_shape}.")
    weighted_bce = nn.functional.binary_cross_entropy_with_logits(
        logits, targets, pos_weight=positive_weights
    )
    return weighted_bce + dice_loss(logits, targets)


def collect_samples(dataset_root: Path, drawing_root: Path, mask_root: Path) -> tuple[dict[str, list[dict[str, Any]]], dict[str, Any]]:
    dataset_manifest = load_json(dataset_root / "manifest.json")
    drawing_manifest_path = drawing_root / "architectural_drawing_manifest.json"
    drawing_manifest = load_json(drawing_manifest_path)
    mask_manifest_path = mask_root / "semantic_masks" / "manifest.json"
    mask_manifest = load_json(mask_manifest_path)
    if dataset_manifest.get("status") != "PASS" or dataset_manifest.get("building_group_count") != 750:
        raise ValueError("Dataset manifest is not the independently validated 750-building corpus.")
    if drawing_manifest.get("status") != "PASS" or drawing_manifest.get("plan_image_count") != 1525:
        raise ValueError("Architectural drawing manifest is not the complete 1,525-plan rendered package.")
    if drawing_manifest.get("renderer_version") != "nextai-cad-plan-renderer.v3":
        raise ValueError("Architectural drawing package was not produced by the aligned v3 renderer.")
    if drawing_manifest.get("staircase_area_source_policy") != (
        "UNIQUE_VALID_GEOMETRY_FROM_EXPLICIT_STAIR_AREAS_AND_ROOM_POLYGONS_LABELLED_STAIRS_OR_STAIRCASE"
    ):
        raise ValueError("Architectural drawing staircase source policy is not the aligned contract.")
    staircase_helper_path = Path(__file__).with_name("architecture_staircase_geometry.py")
    helper_sha256 = sha256_file(staircase_helper_path)
    if drawing_manifest.get("staircase_geometry_helper_sha256") != helper_sha256:
        raise ValueError("Drawing manifest staircase helper hash does not match the training source.")
    if drawing_manifest.get("source_row_id_used_as_floor_id") is not False:
        raise ValueError("Drawing renderer incorrectly binds a source row ID as a floor ID.")
    if drawing_manifest.get("stair_flight_geometry_rendered") is not False:
        raise ValueError("Drawing renderer must not synthesize stair-flight geometry from area-only labels.")
    if drawing_manifest.get("room_type_labels_printed_in_model_input") is not False:
        raise ValueError("Room-type ground truth must not be printed into model input pixels.")
    if drawing_manifest.get("semantic_room_output_used_as_input") is not False or drawing_manifest.get("structural_input_used_as_input") is not False:
        raise ValueError("Semantic target or structural skeleton leaked into the rendered architecture drawing inputs.")
    if drawing_manifest.get("source_corpus_manifest_sha256") != sha256_file(dataset_root / "manifest.json"):
        raise ValueError("Architectural drawing manifest does not bind to this exact source corpus.")
    if mask_manifest.get("status") != "PASS" or tuple(mask_manifest.get("class_order", [])) != CLASSES:
        raise ValueError("Semantic masks are not the current six-class geometry-derived output.")
    if mask_manifest.get("source_corpus_manifest_sha256") != sha256_file(dataset_root / "manifest.json"):
        raise ValueError("Semantic masks do not identify this exact corpus manifest.")
    if mask_manifest.get("source_records_sha256") != dataset_manifest["record_sha256"]:
        raise ValueError("Semantic masks do not bind to this exact records.jsonl file.")
    if mask_manifest.get("source_drawing_manifest_sha256") != sha256_file(drawing_manifest_path):
        raise ValueError("Semantic masks do not bind to this exact rendered-drawing manifest.")
    if mask_manifest.get("renderer_source_sha256") != drawing_manifest.get("renderer_source_sha256"):
        raise ValueError("Renderer source hash differs between drawing and label manifests.")
    if mask_manifest.get("staircase_geometry_helper_sha256") != helper_sha256:
        raise ValueError("Staircase geometry helper hash differs between drawing and label manifests.")

    groups_by_split = {
        split: set(dataset_manifest["group_ids_by_split"][split]) for split in SPLITS
    }
    for index, first in enumerate(SPLITS):
        for second in SPLITS[index + 1:]:
            if groups_by_split[first] & groups_by_split[second]:
                raise ValueError(f"Building-group split leakage detected: {first} / {second}.")

    mask_by_plan = {}
    for item in mask_manifest["masks"]:
        key = (str(item["group_id"]), str(item["plan_id"]))
        if key in mask_by_plan:
            raise ValueError(f"Duplicate semantic mask identity: {key}")
        if not str(item["source_image_path"]).endswith("_architectural_drawing.png"):
            raise ValueError("Perception labels must align to an independent CAD-style architectural drawing.")
        mask_path = mask_root / item["mask_path"]
        if not mask_path.is_file() or sha256_file(mask_path) != item["mask_sha256"]:
            raise ValueError(f"Semantic mask file is absent or hash-mismatched: {item['mask_path']}")
        mask_by_plan[key] = item
    drawing_by_plan = {}
    for item in drawing_manifest["rendered_images"]:
        key = (str(item["group_id"]), str(item["plan_id"]))
        if key in drawing_by_plan:
            raise ValueError(f"Duplicate rendered drawing identity: {key}")
        drawing_by_plan[key] = item
    if set(mask_by_plan) != set(drawing_by_plan):
        raise ValueError("Rendered drawing and semantic-mask plan identities do not match exactly.")

    samples: dict[str, list[dict[str, Any]]] = {split: [] for split in SPLITS}
    seen_group_plan: set[tuple[str, str]] = set()
    records_path = dataset_root / "records.jsonl"
    if sha256_file(records_path) != dataset_manifest["record_sha256"]:
        raise ValueError("records.jsonl SHA-256 does not match corpus manifest.")
    with records_path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            building = json.loads(line)
            split = building["split"]
            group_id = building["group_id"]
            if split not in SPLITS or group_id not in groups_by_split[split]:
                raise ValueError(f"Unexpected split/building group at records.jsonl:{line_number}.")
            for plan in building["plans"]:
                plan_id = str(plan["plan_id"])
                identity = (group_id, plan_id)
                if identity in seen_group_plan:
                    raise ValueError(f"Duplicate building/plan identity: {identity}")
                seen_group_plan.add(identity)
                drawing = drawing_by_plan.pop(identity, None)
                mask_item = mask_by_plan.pop(identity, None)
                if drawing is None or mask_item is None:
                    raise ValueError(f"Missing rendered drawing or geometry mask for {identity}.")
                if drawing["split"] != split or mask_item["split"] != split:
                    raise ValueError(f"Drawing/label split mismatch for {identity}.")
                if drawing.get("semantic_room_output_used_as_input") is not False or drawing.get("structural_input_used_as_input") is not False:
                    raise ValueError(f"Forbidden raster input provenance for {identity}.")
                if mask_item["source_image_path"] != drawing["path"] or mask_item["source_image_sha256"] != drawing["sha256"]:
                    raise ValueError(f"Drawing/label source hash mismatch for {identity}.")
                image_path = drawing_root / drawing["path"]
                if not image_path.is_file() or sha256_file(image_path) != drawing["sha256"]:
                    raise ValueError(f"Rendered architectural drawing hash mismatch: {drawing['path']}.")
                samples[split].append({
                    "group_id": group_id,
                    "plan_id": plan_id,
                    "image_path": image_path,
                    "image_sha256": drawing["sha256"],
                    "source_floor_id": drawing.get("source_floor_id"),
                    "source_elevation_m": drawing.get("source_elevation_m"),
                    "mask_path": mask_root / mask_item["mask_path"],
                    "mask_sha256": mask_item["mask_sha256"],
                })
    if mask_by_plan or drawing_by_plan:
        raise ValueError(f"Unpaired drawings or semantic masks remain: masks={len(mask_by_plan)}, drawings={len(drawing_by_plan)}.")
    expected_groups = {"train": 600, "validation": 75, "test": 75}
    expected_plans = {"train": 1234, "validation": 149, "test": 142}
    for split in SPLITS:
        actual_groups = {item["group_id"] for item in samples[split]}
        if len(actual_groups) != expected_groups[split] or len(samples[split]) != expected_plans[split]:
            raise ValueError(
                f"{split} split mismatch: groups={len(actual_groups)}, plans={len(samples[split])}."
            )
    if seen_group_plan.__len__() != 1525:
        raise ValueError(f"Expected 1,525 unique building/plan pairs; got {len(seen_group_plan)}.")
    return samples, {
        "dataset_manifest_sha256": sha256_file(dataset_root / "manifest.json"),
        "records_sha256": dataset_manifest["record_sha256"],
        "mask_manifest_sha256": sha256_file(mask_manifest_path),
        "drawing_manifest_sha256": sha256_file(drawing_manifest_path),
        "renderer_source_sha256": drawing_manifest["renderer_source_sha256"],
        "building_groups_by_split": expected_groups,
        "plan_records_by_split": expected_plans,
        "class_order": list(CLASSES),
        "input_image_type": "fresh_monochrome_cad_style_architectural_drawing_rendered_from_audited_wkt",
        "input_palette_policy": "black CAD linework on white; room-type labels remain in the sidecar only and are not printed into model inputs; semantic target and structural skeleton excluded",
    }


def binary_counts(prediction: np.ndarray, target: np.ndarray) -> tuple[int, int, int, int]:
    pred = prediction.astype(bool)
    truth = target.astype(bool)
    tp = int(np.logical_and(pred, truth).sum())
    fp = int(np.logical_and(pred, np.logical_not(truth)).sum())
    fn = int(np.logical_and(np.logical_not(pred), truth).sum())
    tn = int(np.logical_and(np.logical_not(pred), np.logical_not(truth)).sum())
    return tp, fp, fn, tn


def metric_values(tp: int, fp: int, fn: int, tn: int) -> dict[str, float]:
    epsilon = 1e-9
    precision = tp / (tp + fp + epsilon)
    recall = tp / (tp + fn + epsilon)
    dice = 2 * tp / (2 * tp + fp + fn + epsilon)
    iou = tp / (tp + fp + fn + epsilon)
    specificity = tn / (tn + fp + epsilon)
    return {
        "precision": precision,
        "recall": recall,
        "f1_dice": dice,
        "polygon_iou_raster_equivalent": iou,
        "specificity": specificity,
    }


def connected_components(mask: np.ndarray) -> int:
    _, count = ndimage.label(mask.astype(bool), structure=np.ones((3, 3), dtype=np.uint8))
    return int(count)


def evaluate(
    model: nn.Module,
    samples: list[dict[str, Any]],
    image_size: int,
    device: torch.device,
    prediction_dir: Path | None = None,
    decision_thresholds: dict[str, float] | None = None,
) -> dict[str, Any]:
    dataset = PlanDataset(samples, image_size, augment=False)
    thresholds = {
        name: float((decision_thresholds or {}).get(name, 0.5))
        for name in CLASSES
    }
    if any(not math.isfinite(value) or not 0.0 < value < 1.0 for value in thresholds.values()):
        raise ValueError("Every calibrated class threshold must be finite and strictly between 0 and 1.")
    loader = DataLoader(dataset, batch_size=1, shuffle=False, num_workers=0)
    class_counts = {name: [0, 0, 0, 0] for name in CLASSES}
    per_plan = []
    by_group: dict[str, list[dict[str, Any]]] = defaultdict(list)
    topology_abs_errors = {name: [] for name in CLASSES}
    all_predictions = 0

    model.eval()
    with torch.inference_mode():
        for sample, (images, targets) in zip(samples, loader):
            images = images.to(device)
            logits = model(images)
            logits_512 = nn.functional.interpolate(
                logits, size=(512, 512), mode="bilinear", align_corners=False
            )
            prediction_probability = torch.sigmoid(logits_512)[0].cpu().numpy().astype(np.float32)
            prediction = np.stack([
                prediction_probability[channel] >= thresholds[name]
                for channel, name in enumerate(CLASSES)
            ])
            target = np.load(sample["mask_path"], allow_pickle=False)["masks"] > 0
            class_metrics = {}
            component_errors = {}
            for channel, class_name in enumerate(CLASSES):
                counts = binary_counts(prediction[channel], target[channel])
                class_counts[class_name] = [
                    class_counts[class_name][i] + counts[i] for i in range(4)
                ]
                metrics = metric_values(*counts)
                class_metrics[class_name] = metrics
                component_error = abs(
                    connected_components(prediction[channel]) -
                    connected_components(target[channel])
                )
                topology_abs_errors[class_name].append(component_error)
                component_errors[class_name] = component_error
            record = {
                "group_id": sample["group_id"],
                "plan_id": sample["plan_id"],
                "class_metrics": class_metrics,
                "connected_component_count_absolute_error": component_errors,
            }
            per_plan.append(record)
            by_group[sample["group_id"]].append(record)
            all_predictions += 1
            if prediction_dir is not None:
                relative = Path("test") / f"{sample['group_id']}_plan-{sample['plan_id']}.npz"
                path = prediction_dir / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                np.savez_compressed(
                    path,
                    prediction=prediction.astype(np.uint8),
                    prediction_probability_u8=np.rint(
                        np.clip(prediction_probability, 0.0, 1.0) * 255.0
                    ).astype(np.uint8),
                    target=target.astype(np.uint8),
                    class_names=np.asarray(CLASSES),
                )

    overall = {}
    for class_name, counts in class_counts.items():
        metrics = metric_values(*counts)
        metrics["mean_plan_dice"] = float(np.mean([
            item["class_metrics"][class_name]["f1_dice"] for item in per_plan
        ]))
        metrics["mean_building_group_dice"] = float(np.mean([
            np.mean([row["class_metrics"][class_name]["f1_dice"] for row in rows])
            for rows in by_group.values()
        ]))
        metrics["mean_connected_component_count_absolute_error"] = float(
            np.mean(topology_abs_errors[class_name])
        )
        metrics["test_pixels"] = int(sum(counts))
        overall[class_name] = metrics

    group_metrics = {}
    for group_id, rows in by_group.items():
        group_metrics[group_id] = {
            name: float(np.mean([row["class_metrics"][name]["f1_dice"] for row in rows]))
            for name in CLASSES
        }
    return {
        "plan_count": all_predictions,
        "building_group_count": len(by_group),
        "decision_thresholds": thresholds,
        "pixel_metrics_by_class": overall,
        "per_building_group_mean_dice": group_metrics,
        "per_plan_metrics": per_plan,
    }


def calibrate_decision_thresholds(
    model: nn.Module,
    samples: list[dict[str, Any]],
    image_size: int,
    device: torch.device,
) -> dict[str, Any]:
    """Calibrate one operating threshold per class using validation data only.

    Probabilities are binned into 256 reproducible levels. For each candidate
    cutoff, pooled validation Dice is computed from positive/negative histograms.
    The held-out test set is never read by this calibration function.
    """
    if not samples:
        raise ValueError("Threshold calibration requires a non-empty validation split.")
    dataset = PlanDataset(samples, image_size, augment=False)
    loader = DataLoader(dataset, batch_size=1, shuffle=False, num_workers=0)
    positive_histograms = {name: np.zeros(256, dtype=np.int64) for name in CLASSES}
    negative_histograms = {name: np.zeros(256, dtype=np.int64) for name in CLASSES}
    positive_pixels = {name: 0 for name in CLASSES}

    model.eval()
    with torch.inference_mode():
        for sample, (images, _) in zip(samples, loader):
            logits = model(images.to(device))
            logits_512 = nn.functional.interpolate(
                logits, size=(512, 512), mode="bilinear", align_corners=False
            )
            probabilities = torch.sigmoid(logits_512)[0].cpu().numpy().astype(np.float32)
            # Threshold calibration is performed on the original 512x512
            # sidecar mask grid, not the downsampled training tensor. This
            # keeps the probability and ground-truth pixel grids identical.
            with np.load(sample["mask_path"], allow_pickle=False) as archive:
                target_masks = archive["masks"]
                target_class_names = tuple(
                    str(value) for value in archive["class_names"].tolist()
                )
            expected_shape = (len(CLASSES), 512, 512)
            if target_class_names != CLASSES or target_masks.shape != expected_shape:
                raise ValueError(
                    f"Invalid original-resolution validation mask for {sample['plan_id']}."
                )
            truth = target_masks > 0
            # floor(p * 256) makes an integer cutoff exactly equivalent to
            # p >= cutoff / 256, avoiding inconsistent rounded probabilities.
            probability_bins = np.minimum(
                (np.clip(probabilities, 0.0, 1.0) * 256.0).astype(np.uint16),
                255,
            ).astype(np.uint8)
            for channel, name in enumerate(CLASSES):
                foreground_bins = probability_bins[channel][truth[channel]]
                background_bins = probability_bins[channel][~truth[channel]]
                positive_histograms[name] += np.bincount(
                    foreground_bins, minlength=256
                )
                negative_histograms[name] += np.bincount(
                    background_bins, minlength=256
                )
                positive_pixels[name] += int(truth[channel].sum())

    candidate_cutoffs = list(range(8, 249, 2))
    thresholds: dict[str, float] = {}
    calibration_results: dict[str, Any] = {}
    for name in CLASSES:
        positives = positive_histograms[name]
        negatives = negative_histograms[name]
        total_positive = int(positives.sum())
        if total_positive <= 0:
            raise ValueError(f"Validation split has no positive ground-truth pixels for {name}.")
        true_positives_by_cutoff = np.cumsum(positives[::-1])[::-1]
        false_positives_by_cutoff = np.cumsum(negatives[::-1])[::-1]
        best = None
        for cutoff in candidate_cutoffs:
            tp = int(true_positives_by_cutoff[cutoff])
            fp = int(false_positives_by_cutoff[cutoff])
            fn = total_positive - tp
            dice = (2.0 * tp + 1.0) / (2.0 * tp + fp + fn + 1.0)
            candidate = (dice, -abs(cutoff - 128), cutoff, tp, fp, fn)
            if best is None or candidate > best:
                best = candidate
        assert best is not None
        best_dice, _, best_cutoff, tp, fp, fn = best
        thresholds[name] = best_cutoff / 256.0
        calibration_results[name] = {
            "decision_threshold": thresholds[name],
            "validation_pooled_dice_at_threshold": float(best_dice),
            "validation_true_positive_pixels": tp,
            "validation_false_positive_pixels": fp,
            "validation_false_negative_pixels": fn,
            "validation_ground_truth_positive_pixels": total_positive,
            "candidate_cutoffs_evaluated": len(candidate_cutoffs),
            "threshold_search_at_boundary": best_cutoff in {candidate_cutoffs[0], candidate_cutoffs[-1]},
        }

    return {
        "status": "PASS",
        "method": "per_class_pooled_dice_maximization_on_validation_split_only",
        "validation_plan_count": len(samples),
        "validation_building_group_count": len({item["group_id"] for item in samples}),
        "candidate_cutoff_bins": candidate_cutoffs,
        "test_split_used_for_calibration": False,
        "thresholds": thresholds,
        "per_class": calibration_results,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-root", required=True, type=Path)
    parser.add_argument("--drawing-root", required=True, type=Path)
    parser.add_argument("--mask-root", required=True, type=Path)
    parser.add_argument("--output-root", required=True, type=Path)
    parser.add_argument("--epochs", type=int, default=6)
    parser.add_argument("--batch-size", type=int, default=4)
    parser.add_argument("--image-size", type=int, default=384)
    parser.add_argument("--width", type=int, default=16)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--seed", type=int, default=20270101)
    parser.add_argument("--learning-rate", type=float, default=0.001)
    args = parser.parse_args()
    if args.epochs < 1 or args.batch_size < 1 or args.image_size % 16:
        raise ValueError("epochs/batch-size must be positive and image-size must be divisible by 16.")
    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    torch.set_num_threads(args.threads)
    device = torch.device("cpu")
    output = args.output_root.resolve()
    output.mkdir(parents=True, exist_ok=True)
    samples, provenance = collect_samples(args.dataset_root.resolve(), args.drawing_root.resolve(), args.mask_root.resolve())
    train_data = PlanDataset(samples["train"], args.image_size, augment=True)
    val_data = PlanDataset(samples["validation"], args.image_size, augment=False)
    train_loader = DataLoader(
        train_data, batch_size=args.batch_size, shuffle=True, num_workers=0,
        generator=torch.Generator().manual_seed(args.seed),
    )
    val_loader = DataLoader(val_data, batch_size=args.batch_size, shuffle=False, num_workers=0)

    class_weight_report = training_class_positive_weights(samples["train"])
    positive_weight_tensor = torch.tensor(
        [class_weight_report["positive_weights"][name] for name in CLASSES],
        dtype=torch.float32,
        device=device,
    ).view(1, len(CLASSES), 1, 1)
    model = UNet(width=args.width).to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.learning_rate, weight_decay=1e-4)
    best_validation_dice = -1.0
    best_epoch = 0
    history = []
    started = time.time()
    best_path = output / "best_architecture_unet.pt"

    for epoch in range(1, args.epochs + 1):
        model.train()
        losses = []
        for images, targets in train_loader:
            images, targets = images.to(device), targets.to(device)
            optimizer.zero_grad(set_to_none=True)
            logits = model(images)
            loss = combined_loss(logits, targets, positive_weight_tensor)
            if not torch.isfinite(loss):
                raise RuntimeError(f"Non-finite training loss at epoch {epoch}.")
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
            losses.append(float(loss.detach()))
        model.eval()
        validation_dice = {name: [] for name in CLASSES}
        with torch.inference_mode():
            for images, targets in val_loader:
                logits = model(images.to(device))
                prediction = torch.sigmoid(logits) >= 0.5
                for channel, name in enumerate(CLASSES):
                    pred = prediction[:, channel]
                    truth = targets[:, channel].to(device) >= 0.5
                    numerator = 2.0 * (pred & truth).sum(dim=(1, 2)).float()
                    denominator = pred.sum(dim=(1, 2)).float() + truth.sum(dim=(1, 2)).float()
                    scores = (numerator + 1.0) / (denominator + 1.0)
                    validation_dice[name].extend(float(value) for value in scores.cpu())
        class_validation = {name: float(np.mean(values)) for name, values in validation_dice.items()}
        macro_dice = float(np.mean(list(class_validation.values())))
        history.append({
            "epoch": epoch,
            "mean_training_loss": float(np.mean(losses)),
            "validation_mean_plan_dice_by_class": class_validation,
            "validation_macro_plan_dice": macro_dice,
        })
        if macro_dice > best_validation_dice:
            best_validation_dice = macro_dice
            best_epoch = epoch
            torch.save({
                "model_state_dict": model.state_dict(),
                "class_order": list(CLASSES),
                "image_size": args.image_size,
                "width": args.width,
                "epoch": epoch,
                "seed": args.seed,
                "dataset_manifest_sha256": provenance["dataset_manifest_sha256"],
                "mask_manifest_sha256": provenance["mask_manifest_sha256"],
            }, best_path)

    checkpoint = torch.load(best_path, map_location="cpu", weights_only=True)
    model.load_state_dict(checkpoint["model_state_dict"])
    threshold_calibration = calibrate_decision_thresholds(
        model, samples["validation"], args.image_size, device
    )
    validation_metrics = evaluate(
        model, samples["validation"], args.image_size, device,
        decision_thresholds=threshold_calibration["thresholds"],
    )
    test_metrics = evaluate(
        model, samples["test"], args.image_size, device,
        prediction_dir=output / "test_predictions",
        decision_thresholds=threshold_calibration["thresholds"],
    )
    quality_thresholds = {
        "wall": 0.60,
        "room": 0.60,
        "door": 0.45,
        "window": 0.45,
        "staircase_area": 0.40,
        "balcony": 0.45,
    }
    measured = {
        name: test_metrics["pixel_metrics_by_class"][name]["f1_dice"]
        for name in CLASSES
    }
    quality_pass = all(measured[name] >= quality_thresholds[name] for name in CLASSES)
    receipt = {
        "schema_version": "nextai.architecture-perception-evaluation.v1",
        "pipeline_status": "PASS",
        "model_quality_status": "PASS" if quality_pass else "NOT_YET_PASSED",
        "model": {
            "architecture": "six-channel U-Net from 1-channel monochrome CAD-style plan drawing render",
            "parameter_count": sum(parameter.numel() for parameter in model.parameters()),
            "checkpoint_sha256": sha256_file(best_path),
            "best_epoch": best_epoch,
            "training_epochs": args.epochs,
            "training_image_size": args.image_size,
            "evaluation_image_size": 512,
            "optimizer": "AdamW",
            "optimizer_steps": sum(
                math.ceil(len(samples["train"]) / args.batch_size) for _ in history
            ),
            "seed": args.seed,
            "device": str(device),
        },
        "data_provenance": provenance,
        "training": {
            "history": history,
            "class_imbalance_correction": class_weight_report,
            "loss": "training-only class-weighted BCEWithLogits + soft Dice",
        },
        "validation": validation_metrics,
        "decision_threshold_calibration": threshold_calibration,
        "held_out_test": test_metrics,
        "quality_thresholds": quality_thresholds,
        "quality_results": {
            name: {
                "measured_test_dice": measured[name],
                "minimum_required_dice": quality_thresholds[name],
                "pass": measured[name] >= quality_thresholds[name],
            }
            for name in CLASSES
        },
        "data_limitations": [
            "Inputs are monochrome CAD-style architectural plan drawings rendered from audited source WKT, not architect-authored scans; semantic-room-output and structural-input rasters are excluded from model inputs.",
            "Staircase annotations identify staircase areas only; flight, riser, tread and landing geometry are not supplied.",
            "Source openings do not include explicit host-wall IDs; this task predicts opening pixels, not the verified host-wall relationship.",
            "The source corpus is predominantly Swiss residential multi-apartment buildings; wider jurisdiction/building-type generalisation needs additional sources.",
            "Balcony and terrace polygons are a separate class, not mislabeled as interior rooms.",
        ],
        "elapsed_seconds": round(time.time() - started, 3),
    }
    (output / "architecture_perception_receipt.json").write_text(
        json.dumps(receipt, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "pipeline_status": receipt["pipeline_status"],
        "model_quality_status": receipt["model_quality_status"],
        "best_epoch": best_epoch,
        "elapsed_seconds": receipt["elapsed_seconds"],
        "test_plan_count": test_metrics["plan_count"],
        "test_building_group_count": test_metrics["building_group_count"],
        "test_dice": measured,
        "decision_thresholds": threshold_calibration["thresholds"],
        "quality_thresholds": quality_thresholds,
        "checkpoint_sha256": receipt["model"]["checkpoint_sha256"],
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
