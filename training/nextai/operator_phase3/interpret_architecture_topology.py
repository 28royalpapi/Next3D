#!/usr/bin/env python3
"""Fail-closed topology interpretation for NextAI architectural perception masks.

This module deliberately stops at raster-space evidence. It does not emit CAD
geometry, infer physical scale, name rooms, or invent stair-flight connectivity.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
from scipy import ndimage

CLASSES = ("wall", "room", "door", "window", "staircase_area", "balcony")
GEOMETRY_KEYS = ("walls", "rooms", "openings", "stair_areas")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _components(mask: np.ndarray, probability: np.ndarray) -> tuple[np.ndarray, list[dict[str, Any]]]:
    binary = np.asarray(mask, dtype=bool)
    scores = np.asarray(probability, dtype=np.float32)
    if binary.ndim != 2 or scores.shape != binary.shape:
        raise ValueError("Each class mask and probability map must be equal-sized 2D arrays.")
    if not np.isfinite(scores).all() or np.any(scores < 0.0) or np.any(scores > 1.0):
        raise ValueError("Probability maps must contain finite values in [0, 1].")
    labels, count = ndimage.label(binary, structure=ndimage.generate_binary_structure(2, 1))
    height, width = binary.shape
    rows: list[dict[str, Any]] = []
    for component_id in range(1, count + 1):
        ys, xs = np.nonzero(labels == component_id)
        if len(xs) == 0:
            continue
        values = scores[ys, xs]
        touches_edge = bool(
            np.any(xs == 0) or np.any(xs == width - 1)
            or np.any(ys == 0) or np.any(ys == height - 1)
        )
        rows.append({
            "component_id": int(component_id),
            "pixel_count": int(len(xs)),
            "pixel_bounds_xyxy": [
                int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
            ],
            "centroid_px": [round(float(xs.mean()), 3), round(float(ys.mean()), 3)],
            "mean_probability": round(float(values.mean()), 6),
            "minimum_probability": round(float(values.min()), 6),
            "maximum_probability": round(float(values.max()), 6),
            "boundary_status": (
                "TRUNCATED_AT_IMAGE_EDGE" if touches_edge else "CLOSED_WITHIN_IMAGE_FRAME"
            ),
        })
    return labels, rows


def _trace_component_rings(labels: np.ndarray, component_id: int) -> list[dict[str, Any]]:
    """Trace closed pixel-cell boundary rings around a 4-connected component."""
    component = labels == component_id
    ys, xs = np.nonzero(component)
    height, width = component.shape
    edges = set()
    for y, x in zip(ys.tolist(), xs.tolist()):
        if y == 0 or not component[y - 1, x]:
            edges.add(((x, y), (x + 1, y)))
        if x == width - 1 or not component[y, x + 1]:
            edges.add(((x + 1, y), (x + 1, y + 1)))
        if y == height - 1 or not component[y + 1, x]:
            edges.add(((x + 1, y + 1), (x, y + 1)))
        if x == 0 or not component[y, x - 1]:
            edges.add(((x, y + 1), (x, y)))

    outgoing = {}
    for start, end in edges:
        outgoing.setdefault(start, []).append(end)

    def direction(start, end):
        delta = (end[0] - start[0], end[1] - start[1])
        return {(1, 0): 0, (0, 1): 1, (-1, 0): 2, (0, -1): 3}[delta]

    remaining = set(edges)
    rings = []
    guard_limit = len(edges) + 1
    while remaining:
        first = min(remaining)
        start, current = first
        previous = start
        points = [start, current]
        remaining.remove(first)
        closed = False
        for _ in range(guard_limit):
            if current == start:
                closed = True
                break
            candidates = [
                candidate for candidate in outgoing.get(current, [])
                if (current, candidate) in remaining
            ]
            if not candidates:
                break
            previous_direction = direction(previous, current)
            priority = {1: 0, 0: 1, 3: 2, 2: 3}
            next_point = min(
                candidates,
                key=lambda candidate: priority[
                    (direction(current, candidate) - previous_direction) % 4
                ],
            )
            remaining.remove((current, next_point))
            previous, current = current, next_point
            points.append(current)
        if not closed:
            rings.append({
                "closed": False,
                "status": "OPEN_OR_AMBIGUOUS_BOUNDARY",
                "points_px": [[int(x), int(y)] for x, y in points],
            })
            continue
        open_points = points[:-1]
        simplified = []
        for index, point in enumerate(open_points):
            before = open_points[index - 1]
            after = open_points[(index + 1) % len(open_points)]
            incoming = (point[0] - before[0], point[1] - before[1])
            outgoing_delta = (after[0] - point[0], after[1] - point[1])
            if incoming != outgoing_delta:
                simplified.append(point)
        if len(simplified) < 3:
            rings.append({
                "closed": False,
                "status": "DEGENERATE_BOUNDARY",
                "points_px": [[int(x), int(y)] for x, y in points],
            })
            continue
        area_twice = sum(
            simplified[index][0] * simplified[(index + 1) % len(simplified)][1]
            - simplified[(index + 1) % len(simplified)][0] * simplified[index][1]
            for index in range(len(simplified))
        )
        area = area_twice / 2.0
        rings.append({
            "closed": True,
            "status": "CLOSED_PIXEL_CELL_BOUNDARY",
            "ring_role": "outer" if area > 0 else "hole",
            "signed_area_px2": round(float(area), 3),
            "points_px": [[int(x), int(y)] for x, y in simplified],
        })
    return sorted(
        rings, key=lambda ring: abs(float(ring.get("signed_area_px2", 0.0))),
        reverse=True,
    )


def _level_binding(source_geometry: dict[str, Any]) -> dict[str, Any]:
    observed: set[tuple[int, float | None]] = set()
    missing_id_count = 0
    for key in GEOMETRY_KEYS:
        items = source_geometry.get(key, [])
        if not isinstance(items, list):
            raise ValueError(f"Source geometry field {key!r} must be a list.")
        for item in items:
            raw_id = item.get("source_floor_id")
            if raw_id is None:
                missing_id_count += 1
                continue
            try:
                floor_id = int(raw_id)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Invalid source_floor_id in {key}.") from exc
            raw_elevation = item.get("source_elevation_m")
            elevation = None if raw_elevation is None else float(raw_elevation)
            if elevation is not None and not np.isfinite(elevation):
                raise ValueError(f"Non-finite source elevation in {key}.")
            observed.add((floor_id, elevation))

    floor_ids = sorted({floor_id for floor_id, _ in observed})
    elevations_by_floor: dict[int, list[float]] = {}
    for floor_id, elevation in observed:
        if elevation is not None:
            elevations_by_floor.setdefault(floor_id, []).append(elevation)

    if len(floor_ids) != 1:
        status = "LEVEL_UNRESOLVED" if not floor_ids else "MULTIPLE_FLOOR_IDS_IN_PLAN"
        return {
            "status": status,
            "source_floor_id": None,
            "source_elevation_m": None,
            "observed_floor_ids": floor_ids,
            "missing_floor_id_entity_count": missing_id_count,
        }

    floor_id = floor_ids[0]
    elevations = elevations_by_floor.get(floor_id, [])
    if not elevations:
        status = "FLOOR_ID_ONLY_ELEVATION_UNAVAILABLE"
        elevation = None
    elif max(elevations) - min(elevations) > 0.01:
        status = "FLOOR_ELEVATION_INCONSISTENT"
        elevation = None
    else:
        status = "SOURCE_FLOOR_AND_ELEVATION_VERIFIED"
        elevation = round(float(sum(elevations) / len(elevations)), 6)
    return {
        "status": status,
        "source_floor_id": floor_id,
        "source_elevation_m": elevation,
        "observed_floor_ids": floor_ids,
        "missing_floor_id_entity_count": missing_id_count,
    }


def _opening_associations(
    opening_components: list[dict[str, Any]],
    opening_labels: np.ndarray,
    wall_mask: np.ndarray,
    wall_labels: np.ndarray,
    max_distance_px: float,
    minimum_dominant_share: float,
) -> list[dict[str, Any]]:
    if not np.any(wall_mask):
        return [
            {
                **item,
                "host_wall_status": "UNCERTAIN_NO_PREDICTED_WALL_COMPONENT",
                "host_wall_component_id": None,
                "candidate_wall_components": [],
            }
            for item in opening_components
        ]

    distances, nearest_indices = ndimage.distance_transform_edt(
        ~wall_mask, return_indices=True
    )
    results = []
    for item in opening_components:
        component_id = int(item["component_id"])
        ys, xs = np.nonzero(opening_labels == component_id)
        nearest_ids = wall_labels[nearest_indices[0, ys, xs], nearest_indices[1, ys, xs]]
        nearest_distances = distances[ys, xs]
        usable = (nearest_ids > 0) & (nearest_distances <= max_distance_px)
        counts = Counter(int(value) for value in nearest_ids[usable])
        total = int(len(xs))
        ordered = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))
        candidates = [
            {"wall_component_id": wall_id, "pixel_count": pixels,
             "share_of_opening_pixels": round(pixels / total, 6)}
            for wall_id, pixels in ordered
        ]
        if ordered:
            best_id, best_count = ordered[0]
            dominant_share = best_count / total
            median_distance = float(np.median(nearest_distances))
            significant = [entry for entry in ordered if entry[1] / total >= 0.15]
        else:
            best_id, dominant_share, median_distance, significant = None, 0.0, float("inf"), []

        if (
            best_id is not None
            and dominant_share >= minimum_dominant_share
            and len(significant) == 1
            and median_distance <= max_distance_px
        ):
            status = "NEAREST_WALL_COMPONENT_CANDIDATE_NOT_VERIFIED_HOST_WALL"
            assigned_id: int | None = None
        elif not ordered or median_distance > max_distance_px:
            status = "UNCERTAIN_NO_WALL_WITHIN_DISTANCE"
            assigned_id = None
        else:
            status = "UNCERTAIN_AMBIGUOUS_NEAREST_WALLS"
            assigned_id = None
        results.append({
            **item,
            "host_wall_status": status,
            "host_wall_component_id": assigned_id,
            "nearest_wall_component_candidate_id": int(best_id) if best_id is not None else None,
            "host_wall_association_dominant_share": round(float(dominant_share), 6),
            "median_nearest_wall_distance_px": (
                None if not np.isfinite(median_distance) else round(median_distance, 3)
            ),
            "candidate_wall_components": candidates[:5],
        })
    return results


def interpret_topology(
    probabilities: dict[str, np.ndarray],
    masks: dict[str, np.ndarray],
    source_geometry: dict[str, Any],
    *,
    threshold: float = 0.5,
    max_opening_to_wall_distance_px: float = 6.0,
    minimum_wall_dominant_share: float = 0.80,
) -> dict[str, Any]:
    """Convert predicted class masks to cautious connected-region evidence."""
    if not 0.0 < threshold < 1.0:
        raise ValueError("threshold must be strictly between zero and one.")
    if max_opening_to_wall_distance_px <= 0:
        raise ValueError("max opening-to-wall distance must be positive.")
    if not 0.5 < minimum_wall_dominant_share <= 1.0:
        raise ValueError("minimum wall dominant share must be in (0.5, 1].")
    if set(probabilities) != set(CLASSES) or set(masks) != set(CLASSES):
        raise ValueError("Probability and mask inputs must contain exactly the six supported classes.")

    shape: tuple[int, int] | None = None
    labels_by_class: dict[str, np.ndarray] = {}
    records_by_class: dict[str, list[dict[str, Any]]] = {}
    for name in CLASSES:
        probability = np.asarray(probabilities[name], dtype=np.float32)
        mask = np.asarray(masks[name], dtype=bool)
        if shape is None:
            shape = probability.shape
        if probability.shape != shape or mask.shape != shape:
            raise ValueError("All class masks and probability maps must share one image shape.")
        labels, records = _components(mask, probability)
        labels_by_class[name] = labels
        if name == "room":
            for record in records:
                rings = _trace_component_rings(labels, int(record["component_id"]))
                record["boundary_rings_px"] = rings
                if record["boundary_status"] == "TRUNCATED_AT_IMAGE_EDGE":
                    record["boundary_trace_status"] = "CLIPPED_AT_IMAGE_EDGE_NOT_A_COMPLETE_ROOM"
                elif rings and all(ring.get("closed") is True for ring in rings):
                    record["boundary_trace_status"] = "PASS_CLOSED_PIXEL_CELL_RINGS"
                else:
                    record["boundary_trace_status"] = "NOT_YET_PASSED"
        records_by_class[name] = records

    wall_mask = np.asarray(masks["wall"], dtype=bool)
    wall_labels = labels_by_class["wall"]
    door_associations = _opening_associations(
        records_by_class["door"], labels_by_class["door"],
        wall_mask, wall_labels, max_opening_to_wall_distance_px,
        minimum_wall_dominant_share,
    )
    window_associations = _opening_associations(
        records_by_class["window"], labels_by_class["window"],
        wall_mask, wall_labels, max_opening_to_wall_distance_px,
        minimum_wall_dominant_share,
    )
    level = _level_binding(source_geometry)

    return {
        "schema_version": "nextai.architectural-raster-topology-interpretation.v1",
        "status": "PASS_WITH_EXPLICIT_UNCERTAINTIES",
        "coordinate_space": "512x512 raster pixels; no physical scale or CAD coordinates inferred",
        "probability_threshold": threshold,
        "source_level_metadata_audit": level,
        "source_level_metadata_audit_provenance": "GROUND_TRUTH_SOURCE_GEOMETRY_SIDECAR_NOT_MODEL_OUTPUT",
        "model_level_binding_inferred": False,
        "model_inter_storey_stair_connection_inferred": False,
        "wall_components": records_by_class["wall"],
        "room_regions": {
            "status": "CONNECTED_COMPONENT_PROPOSALS_ONLY",
            "room_names_inferred": False,
            "room_connectivity_inferred": False,
            "boundary_source": "closed pixel-cell contours traced from predicted room-region masks",
            "components": records_by_class["room"],
        },
        "doors": {
            "components": door_associations,
            "host_wall_relation": "NEAREST_COMPONENT_CANDIDATE_ONLY; NO SOURCE OR NATIVE HOST-WALL ID IS CLAIMED",
        },
        "windows": {
            "components": window_associations,
            "host_wall_relation": "PREDICTED_COMPONENT_PROXIMITY_ONLY; UNRESOLVED CASES REMAIN UNCERTAIN",
        },
        "staircases": {
            "status": "AREA_ONLY_NO_FLIGHT_OR_LEVEL_CONNECTION_GEOMETRY",
            "components": records_by_class["staircase_area"],
        },
        "balconies": records_by_class["balcony"],
        "class_component_counts": {
            name: len(records_by_class[name]) for name in CLASSES
        },
        "source_geometry_audit_counts": {
                "provenance": "GROUND_TRUTH_SOURCE_GEOMETRY_SIDECAR_NOT_MODEL_OUTPUT",
            "wall_entities": len(source_geometry.get("walls", [])),
            "room_entities": len(source_geometry.get("rooms", [])),
            "opening_entities": len(source_geometry.get("openings", [])),
            "stair_area_entities": len(source_geometry.get("stair_areas", [])),
        },
        "non_claims": [
            "Connected raster regions are not validated vector room polygons or native CAD entities.",
            "Room names and room-to-room connectivity are not inferred by this six-class model.",
            "Opening association refers only to predicted wall components in pixel space, not source IfcWall IDs or native host-wall identity.",
            "Staircase masks represent area only; no flight, tread, riser, landing, headroom or inter-storey connection is inferred.",
            "Physical dimensions require independent calibration against a user-confirmed measurement.",
            "A single source floor ID is metadata binding, not a vision-derived storey classification.",
        ],
    }


def load_inputs(
    dataset_root: Path,
    drawing_root: Path,
    inference_dir: Path,
    group_id: str,
    plan_id: str,
) -> tuple[dict[str, np.ndarray], dict[str, np.ndarray], dict[str, Any], dict[str, Any]]:
    manifest_path = dataset_root / "manifest.json"
    records_path = dataset_root / "records.jsonl"
    drawing_manifest_path = drawing_root / "architectural_drawing_manifest.json"
    inference_receipt_path = inference_dir / "architecture_perception_inference_receipt.json"
    probability_path = inference_dir / "architectural_perception.npz"
    for path in (manifest_path, records_path, drawing_manifest_path, inference_receipt_path, probability_path):
        if not path.is_file():
            raise FileNotFoundError(path)

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("status") != "PASS" or manifest.get("building_group_count") != 750:
        raise ValueError("Source corpus manifest is not a verified 750-building package.")
    drawing_manifest = json.loads(drawing_manifest_path.read_text(encoding="utf-8"))
    if drawing_manifest.get("status") != "PASS" or drawing_manifest.get("plan_image_count") != 1525:
        raise ValueError("Drawing manifest is not the verified 1,525-image package.")
    if drawing_manifest.get("source_corpus_manifest_sha256") != sha256_file(manifest_path):
        raise ValueError("Drawing manifest is not bound to this exact corpus manifest.")
    receipt = json.loads(inference_receipt_path.read_text(encoding="utf-8"))
    if receipt.get("status") != "PASS":
        raise ValueError("Perception inference receipt is not PASS.")
    if receipt.get("checkpoint", {}).get("sha256") is None:
        raise ValueError("Inference receipt is missing the checkpoint SHA-256.")
    if receipt.get("output", {}).get("class_order") != list(CLASSES):
        raise ValueError("Inference class order does not match the topology interpreter.")
    if receipt.get("input", {}).get("sha256") is None:
        raise ValueError("Inference receipt is missing its source drawing SHA-256.")

    drawing_matches = [
        item for item in drawing_manifest["rendered_images"]
        if item.get("group_id") == group_id and str(item.get("plan_id")) == str(plan_id)
    ]
    if len(drawing_matches) != 1:
        raise ValueError(f"Expected one exact group/plan drawing entry; found {len(drawing_matches)}.")
    drawing_item = drawing_matches[0]
    if drawing_item["sha256"] != receipt["input"]["sha256"]:
        raise ValueError("Inference input hash does not match the selected group/plan drawing.")
    input_path = drawing_root / drawing_item["path"]
    if not input_path.is_file() or sha256_file(input_path) != drawing_item["sha256"]:
        raise ValueError("Input drawing is missing or its SHA-256 differs from the drawing manifest.")

    split_membership = {
        split: group_id in set(manifest.get("group_ids_by_split", {}).get(split, []))
        for split in ("train", "validation", "test")
    }
    if sum(split_membership.values()) != 1:
        raise ValueError("Building group must belong to exactly one immutable split.")
    split = next(name for name, present in split_membership.items() if present)
    record_matches = []
    with records_path.open("r", encoding="utf-8") as handle:
        for line in handle:
            building = json.loads(line)
            if building.get("group_id") == group_id:
                if building.get("split") != split:
                    raise ValueError("records.jsonl and manifest disagree on building split.")
                record_matches.extend(
                    plan for plan in building.get("plans", [])
                    if str(plan.get("plan_id")) == str(plan_id)
                )
    if len(record_matches) != 1:
        raise ValueError(f"Expected one exact group/plan source record; found {len(record_matches)}.")
    source_geometry = record_matches[0].get("semantic_geometry")
    if not isinstance(source_geometry, dict):
        raise ValueError("Source plan is missing semantic_geometry for floor binding.")

    with np.load(probability_path, allow_pickle=False) as archive:
        probabilities: dict[str, np.ndarray] = {}
        masks: dict[str, np.ndarray] = {}
        for name in CLASSES:
            p_key = f"{name}_probability"
            m_key = f"{name}_mask"
            if p_key not in archive or m_key not in archive:
                raise ValueError(f"Inference probability archive is missing {name} arrays.")
            probabilities[name] = archive[p_key].astype(np.float32)
            masks[name] = archive[m_key].astype(bool)
    return probabilities, masks, source_geometry, {
        "group_id": group_id,
        "plan_id": str(plan_id),
        "split": split,
        "drawing_sha256": drawing_item["sha256"],
        "checkpoint_sha256": receipt["checkpoint"]["sha256"],
        "probability_archive_sha256": sha256_file(probability_path),
        "source_corpus_manifest_sha256": sha256_file(manifest_path),
        "drawing_manifest_sha256": sha256_file(drawing_manifest_path),
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-root", required=True, type=Path)
    parser.add_argument("--drawing-root", required=True, type=Path)
    parser.add_argument("--inference-dir", required=True, type=Path)
    parser.add_argument("--group-id", required=True)
    parser.add_argument("--plan-id", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    probabilities, masks, source_geometry, provenance = load_inputs(
        args.dataset_root.resolve(), args.drawing_root.resolve(),
        args.inference_dir.resolve(), args.group_id, args.plan_id,
    )
    report = interpret_topology(probabilities, masks, source_geometry)
    report["provenance"] = provenance
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": report["status"],
        "group_id": args.group_id,
        "plan_id": args.plan_id,
        "level_binding": report["level_binding"],
        "class_component_counts": report["class_component_counts"],
        "door_host_wall_statuses": [item["host_wall_status"] for item in report["doors"]["components"]],
        "window_host_wall_statuses": [item["host_wall_status"] for item in report["windows"]["components"]],
        "receipt": str(output),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
