#!/usr/bin/env python3
"""Rasterize audited MSD architectural geometry into aligned multilabel masks."""
from __future__ import annotations

import argparse
import bisect
import hashlib
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw
from shapely import wkt as shapely_wkt

try:
    from .architecture_staircase_geometry import staircase_area_sources
except ImportError:  # direct script execution from the workflow
    from architecture_staircase_geometry import staircase_area_sources

CLASSES = ("wall", "room", "door", "window", "staircase_area", "balcony")
WIDTH = 512
HEIGHT = 512


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_axis(container: dict[str, Any], key: str) -> list[float]:
    axis = container.get(key, {})
    values = axis.get("coordinates")
    if not isinstance(values, list) or len(values) != WIDTH:
        raise ValueError(f"{key} axis must contain exactly {WIDTH} coordinates.")
    coordinates = [float(value) for value in values]
    if not all(math.isfinite(value) for value in coordinates):
        raise ValueError(f"{key} axis contains a non-finite coordinate.")
    differences = [b - a for a, b in zip(coordinates, coordinates[1:])]
    if not (all(value > 0 for value in differences) or all(value < 0 for value in differences)):
        raise ValueError(f"{key} axis must be strictly monotonic.")
    if axis.get("sample_count") != WIDTH:
        raise ValueError(f"{key} axis sample_count metadata is inconsistent.")
    return coordinates


def axis_index(value: float, coordinates: list[float]) -> int:
    """Map a world coordinate to the nearest pixel-axis sample, including descending axes."""
    ascending = coordinates[0] < coordinates[-1]
    axis = coordinates if ascending else list(reversed(coordinates))
    target = float(value)
    index = bisect.bisect_left(axis, target)
    if index <= 0:
        position = 0
    elif index >= len(axis):
        position = len(axis) - 1
    else:
        low, high = axis[index - 1], axis[index]
        fraction = (target - low) / (high - low)
        position = index - 1 if fraction < 0.5 else index
    return position if ascending else len(axis) - 1 - position


def pixel(point: tuple[float, float], x_axis: list[float], y_axis: list[float]) -> tuple[int, int]:
    # The source axes are ordered as image columns and rows; y increases down the raster.
    return axis_index(point[0], x_axis), axis_index(point[1], y_axis)


def draw_polygon(draw: ImageDraw.ImageDraw, polygon: Any, x_axis: list[float], y_axis: list[float]) -> None:
    exterior = [pixel((x, y), x_axis, y_axis) for x, y in polygon.exterior.coords]
    if len(exterior) >= 3:
        draw.polygon(exterior, fill=255)
    for ring in polygon.interiors:
        hole = [pixel((x, y), x_axis, y_axis) for x, y in ring.coords]
        if len(hole) >= 3:
            draw.polygon(hole, fill=0)


def draw_geometry(draw: ImageDraw.ImageDraw, geometry: Any, x_axis: list[float], y_axis: list[float]) -> None:
    kind = geometry.geom_type
    if kind == "Polygon":
        draw_polygon(draw, geometry, x_axis, y_axis)
    elif kind == "MultiPolygon":
        for item in geometry.geoms:
            draw_polygon(draw, item, x_axis, y_axis)
    elif kind == "LineString":
        points = [pixel((x, y), x_axis, y_axis) for x, y in geometry.coords]
        if len(points) >= 2:
            draw.line(points, fill=255, width=2)
    elif kind == "MultiLineString":
        for item in geometry.geoms:
            points = [pixel((x, y), x_axis, y_axis) for x, y in item.coords]
            if len(points) >= 2:
                draw.line(points, fill=255, width=2)
    else:
        raise ValueError(f"Unsupported rasterization geometry type: {kind}")


def class_entities(semantic: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """Keep interior rooms, balconies and staircase-area zones as separate labels."""
    openings = semantic.get("openings", [])
    source_areas = semantic.get("rooms", [])
    room_labels = {
        "bedroom", "bathroom", "corridor", "kitchen", "livingroom",
        "storeroom", "dining",
    }
    interior_rooms = [
        item for item in source_areas
        if str(item.get("room_label") or item.get("source_entity_subtype") or "").casefold()
        in room_labels
    ]
    balconies = [
        item for item in source_areas
        if str(item.get("room_label") or item.get("source_entity_subtype") or "").casefold()
        in {"balcony", "terrace"}
    ]
    staircase_areas = [
        entity
        for entity, _source_kind, _geometry in staircase_area_sources(semantic)
    ]
    return {
        "wall": semantic.get("walls", []),
        "room": interior_rooms,
        "door": [item for item in openings if item.get("semantic_class") in {"door", "entrance_door"}],
        "window": [item for item in openings if item.get("semantic_class") == "window"],
        "staircase_area": staircase_areas,
        "balcony": balconies,
    }


def build_one(plan: dict[str, Any], drawing_root: Path, output_root: Path, drawing_item: dict[str, Any]) -> dict[str, Any]:
    axes = plan.get("raster_coordinate_axes", {}).get("semantic_room_output")
    if not isinstance(axes, dict):
        raise ValueError(f"Plan {plan.get('plan_id')} has no full-plan semantic-output coordinate axes.")
    x_axis = load_axis(axes, "x")
    y_axis = load_axis(axes, "y")
    if axes.get("image_width_px") != WIDTH or axes.get("image_height_px") != HEIGHT:
        raise ValueError("Only the pinned 512x512 raster coordinate frame is supported.")

    if drawing_item.get("semantic_room_output_used_as_input") is not False or drawing_item.get("structural_input_used_as_input") is not False:
        raise ValueError("Refusing a drawing render that used a semantic target or structural-input raster.")
    drawing_path = str(drawing_item.get("path", ""))
    if not drawing_path.endswith("_architectural_drawing.png"):
        raise ValueError("Expected a fresh monochrome architectural drawing render.")
    image_path = drawing_root / drawing_path
    if not image_path.is_file():
        raise FileNotFoundError(image_path)
    image_hash = sha256_file(image_path)
    if image_hash != drawing_item["sha256"]:
        raise ValueError(f"Rendered architectural drawing hash mismatch: {image_path}")

    planes: list[Image.Image] = []
    instance_counts: dict[str, int] = {}
    pixel_counts: dict[str, int] = {}
    semantic = plan["semantic_geometry"]
    for class_name in CLASSES:
        plane = Image.new("L", (WIDTH, HEIGHT), 0)
        draw = ImageDraw.Draw(plane)
        entities = class_entities(semantic)[class_name]
        for entity in entities:
            geometry = shapely_wkt.loads(entity["source_wkt"])
            if geometry.is_empty or not geometry.is_valid:
                raise ValueError(f"Invalid {class_name} geometry in plan {plan['plan_id']}.")
            draw_geometry(draw, geometry, x_axis, y_axis)
        pixels = np.asarray(plane, dtype=np.uint8)
        planes.append(plane)
        instance_counts[class_name] = len(entities)
        pixel_counts[class_name] = int(np.count_nonzero(pixels))

    mask_array = np.stack([np.asarray(plane, dtype=np.uint8) for plane in planes], axis=0)
    if mask_array.shape != (len(CLASSES), HEIGHT, WIDTH):
        raise ValueError(f"Unexpected mask shape: {mask_array.shape}")
    split = str(plan["_split"])
    group_id = str(plan["_group_id"])
    plan_id = str(plan["plan_id"])
    relative = Path("semantic_masks") / split / f"{group_id}_plan-{plan_id}.npz"
    destination = output_root / relative
    destination.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(
        destination,
        masks=mask_array,
        class_names=np.asarray(CLASSES),
        units=np.asarray("binary_8bit"),
    )
    return {
        "group_id": group_id,
        "split": split,
        "plan_id": plan_id,
        "source_row_id": plan.get("source_row_id"),
        "source_image_path": drawing_path,
        "source_image_sha256": image_hash,
        "mask_path": relative.as_posix(),
        "mask_sha256": sha256_file(destination),
        "mask_shape": list(mask_array.shape),
        "class_instance_counts": instance_counts,
        "class_positive_pixel_counts": pixel_counts,
        "stair_flight_geometry_available": False,
        "opening_host_wall_ids_available": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-root", required=True, type=Path)
    parser.add_argument("--drawing-root", required=True, type=Path)
    parser.add_argument("--output-root", type=Path)
    args = parser.parse_args()
    root = args.dataset_root.resolve()
    output = (args.output_root or root).resolve()
    drawing_root = args.drawing_root.resolve()
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    if manifest.get("status") != "PASS" or manifest.get("building_group_count") != 750:
        raise ValueError("Input corpus is not the pinned 750-building PASS package.")
    drawing_manifest_path = drawing_root / "architectural_drawing_manifest.json"
    drawing_manifest = json.loads(drawing_manifest_path.read_text(encoding="utf-8"))
    if drawing_manifest.get("status") != "PASS" or drawing_manifest.get("plan_image_count") != 1525:
        raise ValueError("Rendered architectural drawing manifest is not a 1,525-plan PASS package.")
    if drawing_manifest.get("renderer_version") != "nextai-cad-plan-renderer.v3":
        raise ValueError("Semantic masks require the aligned staircase renderer v3.")
    if drawing_manifest.get("staircase_area_source_policy") != (
        "UNIQUE_VALID_GEOMETRY_FROM_EXPLICIT_STAIR_AREAS_AND_ROOM_POLYGONS_LABELLED_STAIRS_OR_STAIRCASE"
    ):
        raise ValueError("Drawing staircase geometry sources do not match the semantic-mask contract.")
    if drawing_manifest.get("semantic_room_output_used_as_input") is not False or drawing_manifest.get("structural_input_used_as_input") is not False:
        raise ValueError("Rendered drawing manifest indicates semantic/structural raster leakage.")
    if drawing_manifest.get("source_corpus_manifest_sha256") != sha256_file(root / "manifest.json"):
        raise ValueError("Rendered drawing manifest does not bind to this exact source corpus.")
    drawing_by_key = {(item["group_id"], str(item["plan_id"])): item for item in drawing_manifest["rendered_images"]}
    if len(drawing_by_key) != 1525:
        raise ValueError("Rendered drawing manifest contains duplicate/missing plan identities.")
    records_path = root / "records.jsonl"
    if sha256_file(records_path) != manifest["record_sha256"]:
        raise ValueError("records.jsonl hash does not match the source corpus manifest.")

    expected_groups = manifest["group_ids_by_split"]
    group_sets = {split: set(values) for split, values in expected_groups.items()}
    if {key: len(value) for key, value in group_sets.items()} != manifest["split_counts"]:
        raise ValueError("Building-group split counts disagree with the corpus manifest.")
    if (group_sets["train"] & group_sets["validation"] or
            group_sets["train"] & group_sets["test"] or
            group_sets["validation"] & group_sets["test"]):
        raise ValueError("Building-group leakage detected before mask generation.")

    outputs: list[dict[str, Any]] = []
    seen_plans: set[tuple[str, str]] = set()
    with records_path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            building = json.loads(line)
            group_id = str(building["group_id"])
            split = str(building["split"])
            if group_id not in group_sets[split]:
                raise ValueError(f"Unexpected building group {group_id} in {split} split.")
            for source_plan in building.get("plans", []):
                plan = dict(source_plan)
                plan["_split"] = split
                plan["_group_id"] = group_id
                identity = (group_id, str(plan["plan_id"]))
                if identity in seen_plans:
                    raise ValueError(f"Duplicate building/plan identity: {identity}")
                seen_plans.add(identity)
                drawing_item = drawing_by_key.pop(identity, None)
                if drawing_item is None or drawing_item.get("split") != split:
                    raise ValueError(f"Missing or split-mismatched rendered drawing for {identity}.")
                outputs.append(build_one(plan, drawing_root, output, drawing_item))

    if drawing_by_key:
        raise ValueError(f"{len(drawing_by_key)} rendered drawings were not paired to source plans.")
    manifest_out = {
        "schema_version": "nextai.architecture-semantic-mask-manifest.v1",
        "status": "PASS",
        "source_corpus_manifest_sha256": sha256_file(root / "manifest.json"),
        "source_records_sha256": manifest["record_sha256"],
        "source_drawing_manifest_sha256": sha256_file(drawing_manifest_path),
        "staircase_area_source_policy": drawing_manifest["staircase_area_source_policy"],
        "staircase_geometry_helper_sha256": drawing_manifest["staircase_geometry_helper_sha256"],
        "renderer_source_sha256": drawing_manifest["renderer_source_sha256"],
        "building_groups_by_split": {key: len(value) for key, value in group_sets.items()},
        "plan_masks": len(outputs),
        "class_order": list(CLASSES),
        "rasterization": {
            "source_geometry_units": "m",
            "output": "six independent 8-bit binary masks per plan in one compressed NPZ",
            "image_frame": "512x512 source-geometry coordinate frame shared with independent monochrome CAD-style drawing render",
            "pixel_mapping": "nearest source coordinate-axis sample",
            "host_wall_assignment": "not inferred; opening geometry is a separate class",
            "stair_semantics": "unique validated source geometry from explicit staircase areas and Stairs/Staircase room polygons, shared exactly with renderer; not stair-flight or landing geometry",
            "room_semantics": "interior rooms exclude Balcony/Terrace and Stairs labels; these are separate channels",
        },
        "masks": outputs,
    }
    manifest_out["manifest_sha256_excludes_self"] = True
    manifest_path = output / "semantic_masks" / "manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest_out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": "PASS",
        "plan_masks": len(outputs),
        "building_groups_by_split": manifest_out["building_groups_by_split"],
        "mask_manifest": str(manifest_path),
        "class_order": CLASSES,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
