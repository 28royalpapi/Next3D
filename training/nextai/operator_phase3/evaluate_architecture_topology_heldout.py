#!/usr/bin/env python3
"""Evaluate room, opening and floor topology on every held-out building plan."""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np

from interpret_architecture_topology import CLASSES, interpret_topology


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-root", required=True, type=Path)
    parser.add_argument("--drawing-root", required=True, type=Path)
    parser.add_argument("--mask-root", required=True, type=Path)
    parser.add_argument("--perception-root", required=True, type=Path)
    parser.add_argument("--output-root", required=True, type=Path)
    args = parser.parse_args()

    dataset_root = args.dataset_root.resolve()
    drawing_root = args.drawing_root.resolve()
    mask_root = args.mask_root.resolve()
    perception_root = args.perception_root.resolve()
    output_root = args.output_root.resolve()
    dataset_manifest_path = dataset_root / "manifest.json"
    records_path = dataset_root / "records.jsonl"
    drawing_manifest_path = drawing_root / "architectural_drawing_manifest.json"
    mask_manifest_path = mask_root / "semantic_masks" / "manifest.json"
    perception_receipt_path = perception_root / "architecture_perception_receipt.json"
    for path in (dataset_manifest_path, records_path, drawing_manifest_path,
                 mask_manifest_path, perception_receipt_path):
        if not path.is_file():
            raise FileNotFoundError(path)

    dataset_manifest = read_json(dataset_manifest_path)
    drawing_manifest = read_json(drawing_manifest_path)
    mask_manifest = read_json(mask_manifest_path)
    perception_receipt = read_json(perception_receipt_path)
    if dataset_manifest.get("status") != "PASS" or dataset_manifest.get("building_group_count") != 750:
        raise ValueError("The source corpus is not the verified 750-building package.")
    if dataset_manifest.get("split_counts") != {"train": 600, "validation": 75, "test": 75}:
        raise ValueError("The building-group split is not 600/75/75.")
    if sha256_file(records_path) != dataset_manifest.get("record_sha256"):
        raise ValueError("Source records hash does not match the corpus manifest.")
    if drawing_manifest.get("status") != "PASS" or drawing_manifest.get("plan_image_count") != 1525:
        raise ValueError("The independent drawing package is not a complete 1,525-plan package.")
    if drawing_manifest.get("source_corpus_manifest_sha256") != sha256_file(dataset_manifest_path):
        raise ValueError("The drawings do not bind to the exact corpus manifest.")
    if mask_manifest.get("status") != "PASS" or tuple(mask_manifest.get("class_order", [])) != CLASSES:
        raise ValueError("Semantic masks do not match the six-class contract.")
    if mask_manifest.get("source_corpus_manifest_sha256") != sha256_file(dataset_manifest_path):
        raise ValueError("Semantic masks do not bind to the exact source corpus.")
    if mask_manifest.get("source_drawing_manifest_sha256") != sha256_file(drawing_manifest_path):
        raise ValueError("Semantic masks do not bind to the exact drawing manifest.")
    if perception_receipt.get("pipeline_status") != "PASS":
        raise ValueError("The perception pipeline did not pass.")
    if perception_receipt.get("model_quality_status") != "PASS":
        raise ValueError("The six-class held-out Dice criteria did not pass.")

    drawings = {
        (str(item["group_id"]), str(item["plan_id"])): item
        for item in drawing_manifest["rendered_images"]
    }
    masks = {
        (str(item["group_id"]), str(item["plan_id"])): item
        for item in mask_manifest["masks"]
    }
    if len(drawings) != 1525 or len(masks) != 1525 or set(drawings) != set(masks):
        raise ValueError("Drawing and mask plans are not paired one-to-one.")

    output_root.mkdir(parents=True, exist_ok=True)
    plan_dir = output_root / "plans"
    plan_dir.mkdir(parents=True, exist_ok=True)
    level_statuses: Counter[str] = Counter()
    opening_statuses: Counter[str] = Counter()
    room_component_count = 0
    room_unclosed_count = 0
    room_truncated_count = 0
    stair_area_component_count = 0
    tested_groups: set[str] = set()
    plan_summaries = []
    tested_plans = 0

    with records_path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            building = json.loads(line)
            if building.get("split") != "test":
                continue
            group_id = str(building["group_id"])
            tested_groups.add(group_id)
            for plan in building.get("plans", []):
                plan_id = str(plan["plan_id"])
                identity = (group_id, plan_id)
                drawing = drawings.get(identity)
                mask_item = masks.get(identity)
                if drawing is None or mask_item is None:
                    raise ValueError(f"Missing drawing or mask provenance for {identity}, record line {line_number}.")
                if drawing.get("split") != "test" or mask_item.get("split") != "test":
                    raise ValueError(f"Held-out split mismatch for {identity}.")
                drawing_path = drawing_root / drawing["path"]
                mask_path = mask_root / mask_item["mask_path"]
                if not drawing_path.is_file() or sha256_file(drawing_path) != drawing["sha256"]:
                    raise ValueError(f"Drawing hash mismatch for {identity}.")
                if not mask_path.is_file() or sha256_file(mask_path) != mask_item["mask_sha256"]:
                    raise ValueError(f"Mask hash mismatch for {identity}.")

                prediction_path = (
                    perception_root / "test_predictions" / "test"
                    / f"{group_id}_plan-{plan_id}.npz"
                )
                if not prediction_path.is_file():
                    raise FileNotFoundError(f"Missing held-out prediction {prediction_path}")
                with np.load(prediction_path, allow_pickle=False) as saved:
                    class_order = [str(value) for value in saved["class_names"].tolist()]
                    if class_order != list(CLASSES):
                        raise ValueError(f"Prediction class order mismatch for {identity}.")
                    prediction = saved["prediction"].astype(bool)
                    if "prediction_probability_u8" not in saved:
                        raise ValueError(f"Model probabilities not retained for {identity}.")
                    probabilities_array = saved["prediction_probability_u8"].astype(np.float32) / 255.0
                    target = saved["target"].astype(np.uint8)
                if prediction.shape != (len(CLASSES), 512, 512) or probabilities_array.shape != prediction.shape:
                    raise ValueError(f"Unexpected prediction array shape for {identity}.")
                with np.load(mask_path, allow_pickle=False) as saved_mask:
                    target_mask = saved_mask["masks"].astype(np.uint8)
                    target_classes = [str(value) for value in saved_mask["class_names"].tolist()]
                if target_classes != list(CLASSES) or not np.array_equal(target, target_mask):
                    raise ValueError(f"Held-out prediction target differs from its pinned mask for {identity}.")
                source_geometry = plan.get("semantic_geometry")
                if not isinstance(source_geometry, dict):
                    raise ValueError(f"Source geometry is missing for {identity}.")

                probability_by_class = {
                    name: probabilities_array[index] for index, name in enumerate(CLASSES)
                }
                mask_by_class = {
                    name: prediction[index] for index, name in enumerate(CLASSES)
                }
                report = interpret_topology(
                    probability_by_class, mask_by_class, source_geometry
                )
                report["provenance"] = {
                    "group_id": group_id,
                    "plan_id": plan_id,
                    "split": "test",
                    "source_row_id": plan.get("source_row_id"),
                    "source_records_sha256": dataset_manifest["record_sha256"],
                    "source_manifest_sha256": sha256_file(dataset_manifest_path),
                    "drawing_manifest_sha256": sha256_file(drawing_manifest_path),
                    "drawing_sha256": drawing["sha256"],
                    "mask_manifest_sha256": sha256_file(mask_manifest_path),
                    "mask_sha256": mask_item["mask_sha256"],
                    "prediction_sha256": sha256_file(prediction_path),
                    "perception_checkpoint_sha256": perception_receipt["model"]["checkpoint_sha256"],
                }
                report_path = plan_dir / f"{group_id}_plan-{plan_id}.json"
                report_path.write_text(
                    json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                    encoding="utf-8",
                )

                level_statuses[report["source_level_metadata_audit"]["status"]] += 1
                rooms = report["room_regions"]["components"]
                room_component_count += len(rooms)
                room_unclosed_count += sum(
                    item.get("boundary_trace_status") != "PASS_CLOSED_PIXEL_CELL_RINGS"
                    for item in rooms
                )
                room_truncated_count += sum(
                    item.get("boundary_status") == "TRUNCATED_AT_IMAGE_EDGE"
                    for item in rooms
                )
                stair_area_component_count += len(report["staircases"]["components"])
                for kind in ("doors", "windows"):
                    for opening in report[kind]["components"]:
                        opening_statuses[opening["host_wall_status"]] += 1
                plan_summaries.append({
                    "group_id": group_id,
                    "plan_id": plan_id,
                    "source_level_metadata_audit_status": report["source_level_metadata_audit"]["status"],
                    "room_component_count": len(rooms),
                    "unclosed_room_boundary_count": sum(
                        item.get("boundary_trace_status") != "PASS_CLOSED_PIXEL_CELL_RINGS"
                        for item in rooms
                    ),
                    "truncated_room_component_count": sum(
                        item.get("boundary_status") == "TRUNCATED_AT_IMAGE_EDGE"
                        for item in rooms
                    ),
                    "staircase_area_component_count": len(report["staircases"]["components"]),
                    "topology_receipt": report_path.relative_to(output_root).as_posix(),
                })
                tested_plans += 1

    level_states_allowed = {
        "SOURCE_FLOOR_AND_ELEVATION_VERIFIED",
        "FLOOR_ID_ONLY_ELEVATION_UNAVAILABLE",
    }
    source_level_metadata_audit_pass = bool(level_statuses) and set(level_statuses).issubset(level_states_allowed)
    room_boundary_pass = room_component_count > 0 and room_unclosed_count == 0 and room_truncated_count == 0
    status = (
        "PASS" if tested_plans == 142 and len(tested_groups) == 75
        and source_level_metadata_audit_pass and room_boundary_pass else "NOT_YET_PASSED"
    )
    receipt = {
        "schema_version": "nextai.architecture-heldout-topology-evaluation.v1",
        "status": status,
        "evaluation_scope": "PREDICTED_SINGLE_PLAN_SEMANTIC_COMPONENTS_AND_PIXEL_BOUNDARIES_PLUS_SOURCE_SIDE_CAR_LEVEL_METADATA_AUDIT_ONLY",
        "tested_building_groups": len(tested_groups),
        "tested_plan_count": tested_plans,
        "expected_building_groups": 75,
        "expected_plan_count": 142,
        "source_level_metadata_status_counts": dict(level_statuses),
        "source_level_metadata_audit_pass": source_level_metadata_audit_pass,
        "model_level_binding_inference_status": "NOT_EVALUATED_BY_SIX_CLASS_SEGMENTER",
        "model_inter_storey_stair_connection_inference_status": "NOT_EVALUATED_BY_SIX_CLASS_SEGMENTER",
        "room_component_count": room_component_count,
        "room_boundary_unclosed_count": room_unclosed_count,
        "room_boundary_truncated_count": room_truncated_count,
        "room_boundary_pass": room_boundary_pass,
        "staircase_area_component_count": stair_area_component_count,
        "opening_to_wall_candidate_status_counts": dict(opening_statuses),
        "opening_host_wall_identity_claimed": False,
        "stair_flight_geometry_claimed": False,
        "model_level_binding_inferred": False,
        "model_inter_storey_stair_connection_inferred": False,
        "coordinate_space": "512x512 pixels; no physical scale or native CAD geometry inferred",
        "source_manifest_sha256": sha256_file(dataset_manifest_path),
        "drawing_manifest_sha256": sha256_file(drawing_manifest_path),
        "mask_manifest_sha256": sha256_file(mask_manifest_path),
        "perception_checkpoint_sha256": perception_receipt["model"]["checkpoint_sha256"],
        "per_plan": plan_summaries,
        "limitations": [
            "Staircase-area masks do not identify flights, treads, risers or landings.",
            "The source does not provide explicit opening-to-host-wall IDs; nearest components are candidates or uncertain.",
            "Closed raster contours are pixel regions, not native CAD objects or physically scaled vectors.",
        ],
    }
    (output_root / "architecture_heldout_topology_receipt.json").write_text(
        json.dumps(receipt, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "status": status,
        "tested_building_groups": len(tested_groups),
        "tested_plan_count": tested_plans,
        "level_binding_status_counts": dict(level_statuses),
        "room_component_count": room_component_count,
        "room_boundary_unclosed_count": room_unclosed_count,
        "room_boundary_truncated_count": room_truncated_count,
        "staircase_area_component_count": stair_area_component_count,
        "opening_status_counts": dict(opening_statuses),
    }, indent=2))
    return 0 if status == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
