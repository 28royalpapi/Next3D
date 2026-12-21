#!/usr/bin/env python3
"""Build a licensed, hash-verified architectural plan-reading corpus from MSD.

The output is an auxiliary visual/semantic training set. It is not native CAD/BIM
execution evidence and never counts toward the 7,600 verified native operator traces.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

DATASET_ID = "philippds/modified-swiss-dwellings-enriched"
DATASET_REVISION = "fcf10091b7f8133a984cd5eb7778d48579f87673"
DATASET_LICENSE = "CC-BY-4.0"
DATASET_URL = "https://huggingface.co/datasets/philippds/modified-swiss-dwellings-enriched"
DATASET_CARD_URL = DATASET_URL + "/blob/" + DATASET_REVISION + "/README.md"
MSD_CITATION = "van Engelenburg et al., MSD: A Benchmark Dataset for Floor Plan Generation of Building Complexes, ECCV 2024, https://arxiv.org/abs/2407.10121"
SWISS_DWELLINGS_CITATION = "Standfest et al., Swiss Dwellings v3.0.0, Zenodo (2023), https://doi.org/10.5281/zenodo.7788422"
ROOM_TYPE_NAMES = {
    0: "Bedroom",
    1: "Living room",
    2: "Kitchen",
    3: "Dining",
    4: "Corridor",
    5: "Stairs",
    6: "Storeroom",
    7: "Bathroom",
    8: "Balcony",
    9: "Structure",
    10: "Door",
    11: "Entrance door",
    12: "Window",
}
HOSTS = ("autocad", "revit", "freecad", "bimcraft")
# 35/35/15/15 application priority, represented as a 20-plan deterministic cycle.
WEIGHTED_HOST_CYCLE = (
    ["autocad"] * 7 + ["revit"] * 7 + ["freecad"] * 3 + ["bimcraft"] * 3
)
STAGE = "architectural_reasoning_and_native_building"


class ReferenceCorpusError(ValueError):
    """Raised when an architectural reference pack cannot be trusted or reused."""


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_int(value: Any) -> int | None:
    try:
        if value is None:
            return None
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return None


def _json_list(value: Any) -> list:
    return list(value) if isinstance(value, (list, tuple)) else []


def _first_ring(value: Any) -> list[list[float]]:
    """Find a coordinate ring in the dataset's nested polygon representation."""
    if not isinstance(value, (list, tuple)) or not value:
        return []
    if (
        isinstance(value[0], (list, tuple))
        and len(value[0]) >= 2
        and isinstance(value[0][0], (int, float))
        and isinstance(value[0][1], (int, float))
    ):
        ring = []
        for point in value:
            if isinstance(point, (list, tuple)) and len(point) >= 2:
                try:
                    ring.append([float(point[0]), float(point[1])])
                except (TypeError, ValueError):
                    continue
        return ring
    for child in value:
        ring = _first_ring(child)
        if len(ring) >= 3:
            return ring
    return []


def _polygon_area_raw(value: Any) -> float | None:
    ring = _first_ring(value)
    if len(ring) < 3:
        return None
    total = 0.0
    for index, (x1, y1) in enumerate(ring):
        x2, y2 = ring[(index + 1) % len(ring)]
        total += x1 * y2 - x2 * y1
    area = abs(total) / 2.0
    return round(area, 4) if math.isfinite(area) else None


def _apartment_typologies(row: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract apartment-level room programmes from aligned building-graph arrays."""
    room_types = _json_list(row.get("graph_out_room_type"))
    usages = _json_list(row.get("graph_out_unit_usage"))
    apartment_ids = _json_list(row.get("graph_out_apartment_id"))
    elevations = _json_list(row.get("graph_out_elevation"))
    grouped: dict[str, dict[str, Any]] = {}
    for index in range(max(len(room_types), len(usages), len(apartment_ids))):
        usage = str(usages[index]) if index < len(usages) and usages[index] is not None else ""
        apartment_id = apartment_ids[index] if index < len(apartment_ids) else None
        if usage != "RESIDENTIAL" or apartment_id is None:
            continue
        key = str(apartment_id)
        item = grouped.setdefault(key, {
            "bedrooms": 0, "bathrooms": 0, "living_rooms": 0, "kitchens": 0,
            "dining_rooms": 0, "corridors": 0, "storerooms": 0, "balconies": 0,
            "elevations_m": [],
        })
        type_code = _safe_int(room_types[index]) if index < len(room_types) else None
        if type_code == 0:
            item["bedrooms"] += 1
        elif type_code == 1:
            item["living_rooms"] += 1
        elif type_code == 2:
            item["kitchens"] += 1
        elif type_code == 3:
            item["dining_rooms"] += 1
        elif type_code == 4:
            item["corridors"] += 1
        elif type_code == 6:
            item["storerooms"] += 1
        elif type_code == 7:
            item["bathrooms"] += 1
        elif type_code == 8:
            item["balconies"] += 1
        if index < len(elevations) and isinstance(elevations[index], (int, float)):
            item["elevations_m"].append(round(float(elevations[index]), 3))
    result = []
    for index, item in enumerate(grouped.values(), 1):
        floor_values = sorted(set(item.pop("elevations_m")))
        item["unit_index_in_source_plan"] = index
        if floor_values:
            item["floor_elevations_m"] = floor_values
        item["typology_signature"] = (
            f'{item["bedrooms"]}BR-{item["bathrooms"]}BA-'
            f'{item["kitchens"]}K-{item["living_rooms"]}L-'
            f'{item["dining_rooms"]}D-{item["balconies"]}B'
        )
        result.append(item)
    return result


def _plan_candidate(row: dict[str, Any]) -> dict[str, Any]:
    elevations = sorted({
        round(float(value), 3)
        for value in _json_list(row.get("graph_out_elevation"))
        if isinstance(value, (int, float)) and math.isfinite(float(value))
    })
    room_types = _json_list(row.get("graph_out_room_type"))
    subtypes = _json_list(row.get("graph_out_subtype"))
    staircase_count = sum(
        1 for index, value in enumerate(room_types)
        if _safe_int(value) == 5
        or (index < len(subtypes) and str(subtypes[index]).upper() == "STAIRCASE")
    )
    site_id = _safe_int(row.get("site_id"))
    building_id = _safe_int(row.get("building_id"))
    plan_id = _safe_int(row.get("plan_id"))
    return {
        "building_key": (site_id, building_id),
        "plan_key": (site_id, building_id, plan_id),
        "elevations": elevations,
        "primary_elevation_m": elevations[0] if elevations else None,
        "apartment_typologies": _apartment_typologies(row),
        "staircase_count": staircase_count,
    }


def _describe_plan(row: dict[str, Any]) -> dict[str, Any]:
    room_types = _json_list(row.get("graph_out_room_type"))
    subtypes = _json_list(row.get("graph_out_subtype"))
    unit_usage = _json_list(row.get("graph_out_unit_usage"))
    elevations = _json_list(row.get("graph_out_elevation"))
    heights = _json_list(row.get("graph_out_height"))
    centroids = _json_list(row.get("graph_out_centroid"))
    geometries = _json_list(row.get("graph_out_geometry"))
    area_ids = _json_list(row.get("graph_out_area_id"))
    unit_ids = _json_list(row.get("graph_out_unit_id"))
    apartment_ids = _json_list(row.get("graph_out_apartment_id"))

    class_counts: Counter[str] = Counter()
    subtype_counts: Counter[str] = Counter()
    residential_counts: Counter[str] = Counter()
    residential_apartments: set[str] = set()
    room_samples: list[dict[str, Any]] = []
    node_count = max(len(room_types), len(subtypes), len(unit_usage))
    for index in range(node_count):
        type_code = _safe_int(room_types[index]) if index < len(room_types) else None
        type_name = ROOM_TYPE_NAMES.get(type_code, f"Unknown class {type_code}")
        subtype = str(subtypes[index]) if index < len(subtypes) and subtypes[index] is not None else "UNKNOWN"
        usage = str(unit_usage[index]) if index < len(unit_usage) and unit_usage[index] is not None else "UNKNOWN"
        class_counts[type_name] += 1
        subtype_counts[subtype] += 1
        if usage == "RESIDENTIAL":
            residential_counts[subtype] += 1
            if index < len(apartment_ids) and apartment_ids[index] is not None:
                residential_apartments.add(str(apartment_ids[index]))
        if len(room_samples) < 30:
            sample: dict[str, Any] = {
                "node_index": index,
                "room_type": type_name,
                "source_subtype": subtype,
                "unit_usage": usage,
            }
            if index < len(centroids) and isinstance(centroids[index], (list, tuple)) and len(centroids[index]) >= 2:
                sample["centroid_source_coordinates"] = [
                    round(float(centroids[index][0]), 3),
                    round(float(centroids[index][1]), 3),
                ]
            if index < len(geometries):
                sample["polygon_area_source_units_squared"] = _polygon_area_raw(geometries[index])
            if index < len(elevations) and elevations[index] is not None:
                sample["elevation_m"] = round(float(elevations[index]), 3)
            if index < len(heights) and heights[index] is not None:
                sample["height_m"] = round(float(heights[index]), 3)
            if index < len(area_ids) and area_ids[index] is not None:
                sample["source_area_id"] = int(area_ids[index])
            if index < len(unit_ids) and unit_ids[index] is not None:
                sample["source_unit_id"] = int(unit_ids[index])
            room_samples.append(sample)

    edge_sources = _json_list(row.get("graph_out_edge_source"))
    edge_targets = _json_list(row.get("graph_out_edge_target"))
    edge_kinds = _json_list(row.get("graph_out_edge_connectivity"))
    edge_counts: Counter[str] = Counter()
    edge_samples: list[dict[str, Any]] = []
    for index in range(min(len(edge_sources), len(edge_targets), len(edge_kinds))):
        kind = str(edge_kinds[index])
        edge_counts[kind] += 1
        if len(edge_samples) < 40:
            source = _safe_int(edge_sources[index])
            target = _safe_int(edge_targets[index])
            source_type = ROOM_TYPE_NAMES.get(
                _safe_int(room_types[source]) if source is not None and source < len(room_types) else None,
                "Unknown",
            )
            target_type = ROOM_TYPE_NAMES.get(
                _safe_int(room_types[target]) if target is not None and target < len(room_types) else None,
                "Unknown",
            )
            edge_samples.append({
                "from_node": source,
                "from_type": source_type,
                "to_node": target,
                "to_type": target_type,
                "connection": kind,
            })

    elevations_unique = sorted({
        round(float(value), 3)
        for value in elevations
        if isinstance(value, (int, float)) and math.isfinite(float(value))
    })
    heights_unique = sorted({
        round(float(value), 3)
        for value in heights
        if isinstance(value, (int, float)) and math.isfinite(float(value))
    })
    return {
        "interpretation_only": True,
        "native_execution_evidence": False,
        "source_coordinate_units": "not established by this dataset card; do not convert to mm or m²",
        "floor_elevation_values_m": elevations_unique,
        "storey_or_element_heights_m": heights_unique,
        "node_count": node_count,
        "apartment_count": len(residential_apartments),
        "apartment_typologies": _apartment_typologies(row),
        "apartment_typology_signatures": sorted({
            item["typology_signature"] for item in _apartment_typologies(row)
            if int(item.get("bedrooms", 0)) >= 1
        }),
        "staircase_count": sum(
            1 for index, value in enumerate(room_types)
            if _safe_int(value) == 5
            or (index < len(subtypes) and str(subtypes[index]).upper() == "STAIRCASE")
        ),
        "room_type_counts": dict(sorted(class_counts.items())),
        "source_subtype_counts": dict(sorted(subtype_counts.items())),
        "residential_subtype_counts": dict(sorted(residential_counts.items())),
        "access_edge_count": min(len(edge_sources), len(edge_targets), len(edge_kinds)),
        "access_edge_type_counts": dict(sorted(edge_counts.items())),
        "room_samples": room_samples,
        "access_edge_samples": edge_samples,
        "truncation_note": "At most 30 room nodes and 40 access edges are shown in this supervision target; counts cover the complete source graph.",
    }


def _serialise_image(image: Any) -> bytes:
    try:
        from PIL import Image
        if not isinstance(image, Image.Image):
            raise ReferenceCorpusError("The selected dataset image did not decode to a PIL image.")
        import io
        buffer = io.BytesIO()
        image.convert("RGB").save(buffer, format="PNG", optimize=True)
        return buffer.getvalue()
    except ImportError as exc:
        raise ReferenceCorpusError("Pillow is required to export floor-plan images.") from exc


def _record_metadata(row: dict[str, Any], split: str, image_bytes: bytes, path: str) -> dict[str, Any]:
    apartment_typologies = row.get("_nextai_apartment_typologies") or _apartment_typologies(row)
    signatures = sorted({
        item["typology_signature"] for item in apartment_typologies
        if int(item.get("bedrooms", 0)) >= 1
    })
    full_image_bytes = row.get("_nextai_full_out_bytes")
    if not isinstance(full_image_bytes, bytes) or not full_image_bytes:
        raise ReferenceCorpusError(f"Plan {row.get('id')} has no full floor-plan output image.")
    full_image_path = f"images/{split}/msd-full-{int(row['id'])}.png"
    return {
        "sheet_id": f"msd-floor-{int(row['id'])}",
        "dataset_row_id": int(row["id"]),
        "site_id": int(row["site_id"]),
        "building_id": int(row["building_id"]),
        "plan_id": int(row["plan_id"]),
        "split": split,
        "kind": "architectural_floor_plan_structural_mask",
        "image_path": path,
        "image_sha256": sha256_bytes(image_bytes),
        "image_bytes": len(image_bytes),
        "image_width": 512,
        "image_height": 512,
        "full_plan_image_path": full_image_path,
        "full_plan_image_sha256": sha256_bytes(full_image_bytes),
        "full_plan_image_bytes": len(full_image_bytes),
        "full_plan_image_width": int(getattr(row.get("full_out"), "width", 512) or 512),
        "full_plan_image_height": int(getattr(row.get("full_out"), "height", 512) or 512),
        "floor_elevation_m": row.get("_nextai_primary_elevation_m"),
        "apartment_typologies": apartment_typologies,
        "apartment_typology_signatures": signatures,
        "staircase_count": int(row.get("_nextai_staircase_count", 0)),
        "paired_storey_group_id": row.get("_nextai_paired_storey_group_id"),
        "paired_storey_role": row.get("_nextai_paired_storey_role"),
        "paired_storeys_are_same_duplex_unit": False,
        "source_uri": DATASET_URL,
        "dataset_card_uri": DATASET_CARD_URL,
        "source_revision": DATASET_REVISION,
        "license": DATASET_LICENSE,
        "terms_reviewed": True,
        "permission_status": "granted",
        "attribution": [MSD_CITATION, SWISS_DWELLINGS_CITATION],
    }


def _collect_rows(
    dataset: Any,
    *,
    count: int,
    excluded_buildings: set[tuple[int, int]],
    split: str,
) -> list[tuple[dict[str, Any], bytes]]:
    """Select diverse apartment typologies and same-building multi-storey references."""
    try:
        shuffled = dataset.shuffle(seed=3407 if split == "train" else (9011 if split == "validation" else 17713))
    except Exception:
        shuffled = dataset

    # Scan only graph columns first. Do not retain thousands of decoded images
    # while scoring diversity; fetch pixels for the selected 200/40/50 records only.
    graph_view = shuffled.remove_columns(
        [name for name in ("struct_in", "full_out") if name in shuffled.column_names]
    )
    candidates: list[tuple[int, dict[str, Any]]] = []
    seen_plans: set[tuple[int, int, int]] = set()
    for shuffled_index, row in enumerate(graph_view):
        candidate = _plan_candidate(row)
        building = candidate["building_key"]
        plan_key = candidate["plan_key"]
        if None in building or None in plan_key or building in excluded_buildings or plan_key in seen_plans:
            continue
        if candidate["primary_elevation_m"] is None:
            continue
        candidates.append((shuffled_index, candidate))
        seen_plans.add(plan_key)

    if len(candidates) < count:
        raise ReferenceCorpusError(
            f"Could collect only {len(candidates)} distinct eligible {split} plans; {count} are required."
        )

    selected: list[tuple[int, dict[str, Any]]] = []
    selected_plan_keys: set[tuple[int, int, int]] = set()
    pair_group_by_plan: dict[tuple[int, int, int], tuple[str, str]] = {}

    def add(row_index: int, meta: dict[str, Any]) -> None:
        key = meta["plan_key"]
        if key in selected_plan_keys or len(selected) >= count:
            return
        selected.append((row_index, meta))
        selected_plan_keys.add(key)

    if split == "train":
        by_building: dict[tuple[int, int], list[tuple[int, dict[str, Any]]]] = {}
        for row_index, meta in candidates:
            by_building.setdefault(meta["building_key"], []).append((row_index, meta))
        pair_options = []
        for building, members in by_building.items():
            ordered = sorted(
                members,
                key=lambda entry: (entry[1]["primary_elevation_m"], entry[1]["plan_key"][2]),
            )
            lower = ordered[0]
            upper = next(
                (item for item in reversed(ordered[1:])
                 if item[1]["primary_elevation_m"] > lower[1]["primary_elevation_m"]),
                None,
            )
            if upper is not None:
                pair_options.append((building, lower, upper))
        for building, lower, upper in pair_options:
            if len({lower[1]["primary_elevation_m"], upper[1]["primary_elevation_m"]}) < 2:
                continue
            group_id = f"msd-storey-pair-{building[0]}-{building[1]}"
            add(*lower)
            add(*upper)
            pair_group_by_plan[lower[1]["plan_key"]] = (group_id, "lower_storey_reference")
            pair_group_by_plan[upper[1]["plan_key"]] = (group_id, "upper_storey_reference")
            if len(pair_group_by_plan) >= 60:
                break
        actual_pairs = len({value[0] for value in pair_group_by_plan.values()})
        if actual_pairs < 30:
            raise ReferenceCorpusError(
                f"Only {actual_pairs} same-building multi-storey plan pairs were found; 30 are required."
            )

        known_signatures = {
            signature
            for _row_index, meta in selected
            for signature in (
                item["typology_signature"] for item in meta["apartment_typologies"]
                if int(item.get("bedrooms", 0)) >= 1
            )
        }
        for row_index, meta in candidates:
            if len(known_signatures) >= 30:
                break
            if meta["plan_key"] in selected_plan_keys:
                continue
            signatures = {
                item["typology_signature"]
                for item in meta["apartment_typologies"]
                if int(item.get("bedrooms", 0)) >= 1
            }
            if signatures - known_signatures:
                add(row_index, meta)
                known_signatures.update(signatures)
        if len(known_signatures) < 30:
            raise ReferenceCorpusError(
                f"Only {len(known_signatures)} distinct apartment programmes were selected; 30 are required."
            )

        bedroom_coverage = {
            int(item["bedrooms"])
            for _row_index, meta in selected
            for item in meta["apartment_typologies"]
            if int(item.get("bedrooms", 0)) in {1, 2, 3}
        }
        for bedroom_count in (1, 2, 3):
            if bedroom_count not in bedroom_coverage:
                choice = next((
                    (row_index, meta) for row_index, meta in candidates
                    if meta["plan_key"] not in selected_plan_keys
                    and any(int(item.get("bedrooms", 0)) == bedroom_count
                            for item in meta["apartment_typologies"])
                ), None)
                if choice:
                    add(*choice)
                    bedroom_coverage.add(bedroom_count)
        if bedroom_coverage != {1, 2, 3}:
            raise ReferenceCorpusError(
                f"Apartment bedroom-count coverage is incomplete: {sorted(bedroom_coverage)}."
            )

        stair_records = sum(1 for _row, meta in selected if meta["staircase_count"] > 0)
        for row_index, meta in candidates:
            if stair_records >= 30:
                break
            if meta["plan_key"] not in selected_plan_keys and meta["staircase_count"] > 0:
                add(row_index, meta)
                stair_records += 1
        if stair_records < 30:
            raise ReferenceCorpusError(
                f"Only {stair_records} stair-containing floorplans were selected; 30 are required."
            )

    for row_index, meta in candidates:
        if len(selected) >= count:
            break
        add(row_index, meta)
    if len(selected) != count:
        raise ReferenceCorpusError(
            f"Could collect only {len(selected)} of {count} distinct {split} plans."
        )

    chosen: list[tuple[dict[str, Any], bytes]] = []
    seen_hashes: set[str] = set()
    for row_index, meta in selected:
        row = dict(shuffled[int(row_index)])
        image_bytes = _serialise_image(row.get("struct_in"))
        full_image_bytes = _serialise_image(row.get("full_out"))
        digest = sha256_bytes(image_bytes)
        full_digest = sha256_bytes(full_image_bytes)
        if digest == full_digest:
            raise ReferenceCorpusError("The structural input and full floor-plan output must be distinct source images.")
        row["_nextai_full_out_bytes"] = full_image_bytes
        if digest in seen_hashes:
            raise ReferenceCorpusError("Two selected floorplan records contain identical image bytes.")
        seen_hashes.add(digest)
        row["_nextai_apartment_typologies"] = meta["apartment_typologies"]
        row["_nextai_staircase_count"] = meta["staircase_count"]
        row["_nextai_primary_elevation_m"] = meta["primary_elevation_m"]
        pair = pair_group_by_plan.get(meta["plan_key"])
        row["_nextai_paired_storey_group_id"] = pair[0] if pair else None
        row["_nextai_paired_storey_role"] = pair[1] if pair else None
        chosen.append((row, image_bytes))
    return chosen

def build_reference_pack(output_dir: Path, *, train_count: int = 200, validation_count: int = 40, test_count: int = 50) -> dict[str, Any]:
    """Download the pinned public dataset and export unique plan images with hashes."""
    if train_count < 200:
        raise ReferenceCorpusError("The training reference requirement is at least 200 distinct plans.")
    try:
        from datasets import load_dataset
    except ImportError as exc:
        raise ReferenceCorpusError("Install the 'datasets' package before building the MSD plan pack.") from exc

    output_dir = output_dir.resolve()
    manifest_path = output_dir / "manifest.json"
    if manifest_path.exists():
        existing = json.loads(manifest_path.read_text(encoding="utf-8"))
        validate_reference_pack(output_dir)
        return {**existing, "already_prepared": True}

    output_dir.mkdir(parents=True, exist_ok=True)
    try:
        train_ds = load_dataset(
            DATASET_ID, "default", split="train",
            revision=DATASET_REVISION, trust_remote_code=False,
        )
        test_ds = load_dataset(
            DATASET_ID, "default", split="test",
            revision=DATASET_REVISION, trust_remote_code=False,
        )
    except Exception as exc:
        raise ReferenceCorpusError(f"Could not download the pinned public MSD dataset: {exc}") from exc

    train_rows = _collect_rows(train_ds, count=train_count, excluded_buildings=set(), split="train")
    train_buildings = {
        (_safe_int(row["site_id"]), _safe_int(row["building_id"]))
        for row, _ in train_rows
    }
    val_rows = _collect_rows(
        train_ds, count=validation_count,
        excluded_buildings=train_buildings, split="validation",
    )
    val_buildings = {
        (_safe_int(row["site_id"]), _safe_int(row["building_id"]))
        for row, _ in val_rows
    }
    test_rows = _collect_rows(
        test_ds, count=test_count,
        excluded_buildings=train_buildings | val_buildings, split="test",
    )

    manifest = {
        "schema_version": "nextai.architectural-reference-pack.v1",
        "status": "PASS",
        "dataset_id": DATASET_ID,
        "dataset_revision": DATASET_REVISION,
        "dataset_url": DATASET_URL,
        "dataset_card_url": DATASET_CARD_URL,
        "license": DATASET_LICENSE,
        "license_review": "Dataset card and source attribution sections checked; both MSD and Swiss Dwellings v3.0.0 are attributed.",
        "attribution": [MSD_CITATION, SWISS_DWELLINGS_CITATION],
        "plan_scope": "200 structural floorplate images from multi-apartment building complexes, selected to include at least 30 distinct observed apartment room-programme signatures, 1/2/3-bedroom coverage, 30 same-building paired storey references and 30 stair-containing floorplates. These are not construction-ready detached-house or duplex drawing sets; paired storeys are not asserted to belong to the same duplex unit.",
        "selected_training_plan_count": train_count,
        "selected_validation_plan_count": validation_count,
        "selected_held_out_plan_count": test_count,
        "unique_training_building_groups": len(train_buildings),
        "unique_validation_building_groups": len(val_buildings),
        "distinct_apartment_typology_count": len({
            signature for row, _image in train_rows
            for signature in (
                item["typology_signature"] for item in _apartment_typologies(row)
                if int(item.get("bedrooms", 0)) >= 1
            )
        }),
        "minimum_required_apartment_typology_count": 30,
        "apartment_bedroom_count_coverage": sorted({
            int(item["bedrooms"])
            for row, _image in train_rows
            for item in _apartment_typologies(row)
            if int(item.get("bedrooms", 0)) in {1, 2, 3}
        }),
        "staircase_reference_records": sum(
            1 for row, _image in train_rows if int(row.get("_nextai_staircase_count", 0)) > 0
        ),
        "paired_storey_group_count": len({
            row.get("_nextai_paired_storey_group_id")
            for row, _image in train_rows if row.get("_nextai_paired_storey_group_id")
        }),
        "minimum_required_paired_storey_group_count": 30,
        "paired_storeys_are_same_duplex_unit": False,
        "records": [],
        "native_execution_evidence": False,
        "counts_toward_native_trace_quota": False,
    }

    split_rows = [("train", train_rows), ("validation", val_rows), ("test", test_rows)]
    for split, selected in split_rows:
        for row, image_bytes in selected:
            sheet_id = f"msd-floor-{int(row['id'])}"
            relative = Path("images") / split / f"{sheet_id}.png"
            target = output_dir / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(image_bytes)
            if sha256_file(target) != sha256_bytes(image_bytes):
                raise ReferenceCorpusError(f"Image hash mismatch after export for {sheet_id}.")
            record = _record_metadata(row, split, image_bytes, relative.as_posix())
            full_relative = Path("images") / split / f"msd-full-{int(row['id'])}.png"
            full_target = output_dir / full_relative
            full_target.parent.mkdir(parents=True, exist_ok=True)
            full_bytes = row["_nextai_full_out_bytes"]
            full_target.write_bytes(full_bytes)
            if sha256_file(full_target) != sha256_bytes(full_bytes):
                raise ReferenceCorpusError(f"Full floor-plan image hash mismatch for {sheet_id}.")
            record["interpretation_target"] = _describe_plan(row)
            manifest["records"].append(record)

    manifest["training_image_hashes_unique"] = len({
        item["image_sha256"] for item in manifest["records"] if item["split"] == "train"
    })
    manifest["training_plan_ids_unique"] = len({
        (item["site_id"], item["building_id"], item["plan_id"])
        for item in manifest["records"] if item["split"] == "train"
    })
    manifest["total_records"] = len(manifest["records"])
    manifest["manifest_sha256_basis"] = "Canonical JSON of manifest records excluding manifest_sha256"
    canonical = json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    manifest["manifest_sha256"] = sha256_bytes(canonical)
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    validate_reference_pack(output_dir)
    return {**manifest, "already_prepared": False}


def validate_reference_pack(pack_dir: Path) -> dict[str, Any]:
    pack_dir = pack_dir.resolve()
    manifest_path = pack_dir / "manifest.json"
    if not manifest_path.is_file():
        raise ReferenceCorpusError("The architectural reference pack manifest is missing.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema_version") != "nextai.architectural-reference-pack.v1" or manifest.get("status") != "PASS":
        raise ReferenceCorpusError("Unsupported or non-PASS architectural reference manifest.")
    if manifest.get("dataset_id") != DATASET_ID or manifest.get("dataset_revision") != DATASET_REVISION:
        raise ReferenceCorpusError("Architectural reference dataset ID/revision does not match the approved source.")
    if manifest.get("license") != DATASET_LICENSE or manifest.get("native_execution_evidence") is not False:
        raise ReferenceCorpusError("Architectural reference licence or native-evidence provenance is not approved.")
    records = manifest.get("records")
    if not isinstance(records, list):
        raise ReferenceCorpusError("Architectural reference records must be a list.")
    expected_split_counts = {
        "train": int(manifest.get("selected_training_plan_count", 0)),
        "validation": int(manifest.get("selected_validation_plan_count", 0)),
        "test": int(manifest.get("selected_held_out_plan_count", 0)),
    }
    actual_split_counts = Counter(str(item.get("split") or "") for item in records)
    if expected_split_counts["train"] < 200 or dict(actual_split_counts) != expected_split_counts:
        raise ReferenceCorpusError(
            f"Architectural reference pack split counts mismatch: expected {expected_split_counts}, got {dict(actual_split_counts)}."
        )
    declared_manifest_hash = str(manifest.get("manifest_sha256") or "")
    unhashed_manifest = dict(manifest)
    unhashed_manifest.pop("manifest_sha256", None)
    computed_manifest_hash = sha256_bytes(
        json.dumps(unhashed_manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    )
    if declared_manifest_hash != computed_manifest_hash:
        raise ReferenceCorpusError("Architectural reference manifest SHA-256 mismatch.")
    training = [item for item in records if item.get("split") == "train"]
    if len(training) < 200:
        raise ReferenceCorpusError(f"Only {len(training)} training reference plans are present; 200 are required.")
    seen_hashes: set[str] = set()
    all_image_hashes: set[str] = set()
    training_buildings: set[tuple[int, int]] = set()
    seen_plan_ids: set[tuple[int, int, int]] = set()
    all_building_splits: dict[tuple[int, int], str] = {}
    for item in records:
        if item.get("license") != DATASET_LICENSE or item.get("terms_reviewed") is not True or item.get("permission_status") != "granted":
            raise ReferenceCorpusError("An architectural reference record has incomplete licence/permission provenance.")
        if item.get("source_revision") != DATASET_REVISION:
            raise ReferenceCorpusError("An architectural reference record is from a different dataset revision.")
        if not str(item.get("source_uri") or "").startswith("https://"):
            raise ReferenceCorpusError("An architectural reference record is missing its source URI.")
        if not isinstance(item.get("attribution"), list) or len(item["attribution"]) < 2:
            raise ReferenceCorpusError("An architectural reference record must cite both MSD and Swiss Dwellings.")
        building_key = (int(item["site_id"]), int(item["building_id"]))
        prior_split = all_building_splits.get(building_key)
        if prior_split is not None and prior_split != item.get("split"):
            raise ReferenceCorpusError("One source building group appears in more than one reference split.")
        all_building_splits[building_key] = str(item.get("split"))
        plan_key = (int(item["site_id"]), int(item["building_id"]), int(item["plan_id"]))
        if plan_key in seen_plan_ids:
            raise ReferenceCorpusError("Duplicate source plan IDs are not allowed in the reference pack.")
        seen_plan_ids.add(plan_key)
        relative = Path(str(item.get("image_path") or ""))
        if relative.is_absolute() or ".." in relative.parts:
            raise ReferenceCorpusError("Architectural reference image path must be relative and remain inside its pack.")
        image_path = (pack_dir / relative).resolve()
        if pack_dir not in image_path.parents or not image_path.is_file():
            raise ReferenceCorpusError(f"Architectural reference image is missing: {relative}")
        digest = sha256_file(image_path)
        if digest != item.get("image_sha256"):
            raise ReferenceCorpusError(f"Architectural reference image hash mismatch: {relative}")
        full_relative = Path(str(item.get("full_plan_image_path") or ""))
        if full_relative.is_absolute() or ".." in full_relative.parts:
            raise ReferenceCorpusError("Full plan image path must remain inside the architectural pack.")
        full_image_path = (pack_dir / full_relative).resolve()
        if pack_dir not in full_image_path.parents or not full_image_path.is_file():
            raise ReferenceCorpusError(f"Full architectural plan image is missing: {full_relative}")
        full_digest = sha256_file(full_image_path)
        if full_digest != item.get("full_plan_image_sha256"):
            raise ReferenceCorpusError(f"Full architectural plan image hash mismatch: {full_relative}")
        if digest in all_image_hashes or full_digest in all_image_hashes or digest == full_digest:
            raise ReferenceCorpusError("Duplicate architectural reference image bytes cannot appear in any split or image role.")
        all_image_hashes.add(digest)
        all_image_hashes.add(full_digest)
        if item.get("split") == "train":
            if digest in seen_hashes:
                raise ReferenceCorpusError("Duplicate training plan image hashes are not allowed.")
            seen_hashes.add(digest)
            training_buildings.add((int(item["site_id"]), int(item["building_id"])))
    if len(seen_hashes) < 200:
        raise ReferenceCorpusError(f"Only {len(seen_hashes)} distinct plan hashes are verified; 200 are required.")
    train_typologies = {
        signature for item in training for signature in item.get("apartment_typology_signatures", [])
    }
    bedroom_coverage = {
        int(apartment.get("bedrooms", 0))
        for item in training for apartment in item.get("apartment_typologies", [])
        if int(apartment.get("bedrooms", 0)) in {1, 2, 3}
    }
    pair_members: dict[str, list[dict[str, Any]]] = {}
    for item in training:
        group_id = item.get("paired_storey_group_id")
        if group_id:
            pair_members.setdefault(str(group_id), []).append(item)
    valid_pair_groups = []
    for group_id, members in pair_members.items():
        roles = {str(item.get("paired_storey_role")) for item in members}
        buildings = {(int(item["site_id"]), int(item["building_id"])) for item in members}
        elevations = {float(item.get("floor_elevation_m")) for item in members if item.get("floor_elevation_m") is not None}
        if len(members) == 2 and roles == {"lower_storey_reference", "upper_storey_reference"} and len(buildings) == 1 and len(elevations) == 2:
            valid_pair_groups.append(group_id)
        else:
            raise ReferenceCorpusError(
                f"Paired storey group {group_id!r} must contain exactly two different elevations from the same source building."
            )
    paired_group_count = len(valid_pair_groups)
    if manifest.get("paired_storeys_are_same_duplex_unit") is not False:
        raise ReferenceCorpusError("Related building floorplates must not be falsely labelled as a verified duplex unit.")
    staircase_records = sum(1 for item in training if int(item.get("staircase_count", 0)) > 0)
    if len(train_typologies) < 30:
        raise ReferenceCorpusError(f"Only {len(train_typologies)} distinct apartment typologies are verified; 30 are required.")
    if bedroom_coverage != {1, 2, 3}:
        raise ReferenceCorpusError(f"Apartment coverage must include 1BR, 2BR and 3BR; found {sorted(bedroom_coverage)}.")
    if paired_group_count < 30:
        raise ReferenceCorpusError(f"Only {paired_group_count} paired storey groups are verified; 30 are required.")
    if staircase_records < 30:
        raise ReferenceCorpusError(f"Only {staircase_records} stair-containing plans are verified; 30 are required.")
    return {
        "status": "PASS",
        "training_plan_count": len(training),
        "distinct_training_plan_hashes": len(seen_hashes),
        "training_building_groups": len(training_buildings),
        "distinct_apartment_typology_count": len(train_typologies),
        "apartment_bedroom_count_coverage": sorted(bedroom_coverage),
        "paired_storey_group_count": paired_group_count,
        "staircase_reference_records": staircase_records,
        "paired_storeys_are_same_duplex_unit": False,
        "manifest_sha256": manifest.get("manifest_sha256"),
    }


def _system_prompt(host: str) -> str:
    host_rules = {
        "autocad": "AutoCAD creates drawing entities and solids; do not describe a line or block as a semantic BIM Room unless a verified add-on exposes that object type.",
        "revit": "Revit uses native categories, Levels, Rooms/Spaces, hosted openings, Stairs and MEP systems; a detail line is not a building element.",
        "freecad": "Distinguish Sketcher geometry, constrained sketches, Part/PartDesign features and Arch/BIM objects; a sketch edge is not automatically a wall or room.",
        "bimcraft": "Use BIMCraft's live project tool and command catalogue; do not assume commands not present in the connected project's live list.",
    }[host]
    return (
        "You are learning architectural plan interpretation as one capability of a native CAD/BIM operator. "
        "Read the visual structural representation and its source graph. Identify room categories, access "
        "relationships, doors/passages/entrances and storey metadata. Distinguish evidence from assumptions. "
        "The dataset coordinates are not established as mm or metres; never invent plot dimensions or m². "
        "This is a reference interpretation only, not a live desktop task or native execution receipt. "
        "Do not claim that any CAD/BIM object was created. " + host_rules
    )


def _make_sft_row(item: dict[str, Any], pack_dir: Path, sft_dir: Path) -> dict[str, Any]:
    source = (pack_dir / item["image_path"]).resolve()
    digest = item["image_sha256"]
    suffix = ".png"
    asset_relative = Path("assets") / f"{digest}{suffix}"
    asset = sft_dir / asset_relative
    asset.parent.mkdir(parents=True, exist_ok=True)
    if asset.exists():
        if sha256_file(asset) != digest:
            raise ReferenceCorpusError(f"SFT asset hash mismatch for {asset_relative}.")
    else:
        import shutil
        shutil.copyfile(source, asset)
    host_index = int(item["dataset_row_id"]) % len(WEIGHTED_HOST_CYCLE)
    host = WEIGHTED_HOST_CYCLE[host_index]
    split = item["split"]
    prompt_context = {
        "source_dataset": DATASET_ID,
        "source_dataset_revision": DATASET_REVISION,
        "source_record_id": item["dataset_row_id"],
        "site_id": item["site_id"],
        "building_id": item["building_id"],
        "plan_id": item["plan_id"],
        "scope": "multi-apartment building-complex floor plan",
        "requested_output": [
            "room type and subtype counts",
            "residential apartment count",
            "per-apartment bedroom/bathroom/kitchen/living/dining/balcony programme",
            "door, entrance and passage connectivity summary",
            "observed floor elevations and element heights",
            "common staircase/lift/corridor presence",
            "paired storey reference role where supplied (not proof of one duplex apartment)",
            "limits and ambiguities in the source coordinate units",
        ],
        "paired_storey_group_id": item.get("paired_storey_group_id"),
        "paired_storey_role": item.get("paired_storey_role"),
        "paired_storeys_are_same_duplex_unit": False,
    }
    target = item["interpretation_target"]
    full_source = (pack_dir / item["full_plan_image_path"]).resolve()
    full_digest = item["full_plan_image_sha256"]
    full_relative = Path("assets") / f"{full_digest}.png"
    full_asset = sft_dir / full_relative
    full_asset.parent.mkdir(parents=True, exist_ok=True)
    if full_asset.exists():
        if sha256_file(full_asset) != full_digest:
            raise ReferenceCorpusError(f"SFT full-plan asset hash mismatch for {full_relative}.")
    else:
        import shutil
        shutil.copyfile(full_source, full_asset)
    messages = [
        {"role": "system", "content": _system_prompt(host)},
        {"role": "user", "content": [
            {"type": "image"},
            {"type": "image"},
            {"type": "text", "text": json.dumps(prompt_context, ensure_ascii=False, sort_keys=True)},
        ]},
        {"role": "assistant", "content": json.dumps(target, ensure_ascii=False, sort_keys=True)},
    ]
    return {
        "record_id": f"msd-plan-interpretation-{host}-{item['dataset_row_id']}",
        "split": split,
        "split_group": f"msd-building:{item['site_id']}:{item['building_id']}",
        "source_group_sha256": hashlib.sha256(
            f"{item['site_id']}:{item['building_id']}:{item['plan_id']}".encode("utf-8")
        ).hexdigest(),
        "application": host,
        "host_scope": [host],
        "domain": "architecture",
        "scenario_family": "architectural_plan_interpretation",
        "curriculum_stage": STAGE,
        "phase": "operator_phase2",
        "record_type": "architectural_reference_interpretation_only",
        "native_execution_evidence": False,
        "native_trace_record": False,
        "semantic_concepts": [
            "architectural_floor_plan",
            "room_types",
            "room_subtypes",
            "adjacency",
            "door_connectivity",
            "entrances",
            "storey_elevation",
            "geometry_interpretation",
        ],
        "evidence_record_id": f"msd-reference-{item['dataset_row_id']}",
        "images": [asset_relative.as_posix(), full_relative.as_posix()],
        "messages": messages,
    }


def append_reference_examples(pack_dir: Path, sft_dir: Path) -> dict[str, Any]:
    """Append the 200/40/50 image/graph interpretation examples, without native trace inflation."""
    pack_dir = pack_dir.resolve()
    sft_dir = sft_dir.resolve()
    pack_summary = validate_reference_pack(pack_dir)
    manifest = json.loads((pack_dir / "manifest.json").read_text(encoding="utf-8"))
    aug_path = sft_dir / "architectural_reference_augmentation_manifest.json"
    split_paths = {split: sft_dir / f"{split}.jsonl" for split in ("train", "validation", "test")}
    for path in split_paths.values():
        if not path.is_file():
            raise ReferenceCorpusError(f"Prepared native SFT split is missing: {path}")
    pack_hash = str(manifest.get("manifest_sha256") or "")
    if aug_path.exists():
        previous = json.loads(aug_path.read_text(encoding="utf-8"))
        if previous.get("reference_pack_manifest_sha256") != pack_hash:
            raise ReferenceCorpusError("Reference pack changed after SFT augmentation; rebuild the SFT directory.")
        for split, path in split_paths.items():
            if sha256_file(path) != previous.get("combined_split_sha256", {}).get(split):
                raise ReferenceCorpusError(f"{split}.jsonl changed after reference augmentation; refusing duplicate append.")
        return {**previous, "already_applied": True}

    records = manifest["records"]
    split_records = {
        split: [item for item in records if item["split"] == split]
        for split in split_paths
    }
    rows_by_split = {
        split: [_make_sft_row(item, pack_dir, sft_dir) for item in items]
        for split, items in split_records.items()
    }
    train_host_counts = Counter(row["application"] for row in rows_by_split["train"])
    for host in HOSTS:
        if train_host_counts[host] < 10:
            raise ReferenceCorpusError(
                f"Architectural plan interpretation examples under-represent {host}: "
                f"{train_host_counts[host]} train records."
            )
    expected = {"train": 200, "validation": 40, "test": 50}
    counts = {split: len(items) for split, items in rows_by_split.items()}
    if any(counts.get(split, 0) != expected_count for split, expected_count in expected.items()):
        raise ReferenceCorpusError(f"Reference examples do not match the approved split counts: {counts}")

    existing_ids: set[str] = set()
    combined_hashes: dict[str, str] = {}
    combined_counts: dict[str, int] = {}
    base_hashes: dict[str, str] = {}
    for split, path in split_paths.items():
        raw = path.read_bytes()
        base_hashes[split] = sha256_bytes(raw)
        for line_number, line in enumerate(raw.decode("utf-8").splitlines(), 1):
            if not line.strip():
                continue
            row = json.loads(line)
            record_id = str(row.get("record_id") or "")
            if record_id:
                existing_ids.add(record_id)
            if row.get("record_type") == "architectural_reference_interpretation_only":
                raise ReferenceCorpusError("Reference examples already exist without a valid augmentation manifest.")

    temporary_paths: dict[str, Path] = {}
    for split, path in split_paths.items():
        serialised = []
        for row in rows_by_split[split]:
            if row["record_id"] in existing_ids:
                raise ReferenceCorpusError(f"Duplicate SFT record ID: {row['record_id']}")
            serialised.append(json.dumps(row, ensure_ascii=False, separators=(",", ":")))
        base = path.read_text(encoding="utf-8").rstrip("\n")
        temp = path.with_name(path.name + ".reference.tmp")
        temp.write_text(base + "\n" + "\n".join(serialised) + "\n", encoding="utf-8")
        temporary_paths[split] = temp
        combined_hashes[split] = sha256_file(temp)
        combined_counts[split] = sum(1 for line in temp.read_text(encoding="utf-8").splitlines() if line.strip())

    for split, path in split_paths.items():
        temporary_paths[split].replace(path)

    result = {
        "schema_version": "nextai.architectural-reference-augmentation.v1",
        "status": "PASS",
        "reference_pack_manifest_sha256": pack_hash,
        "reference_pack_validation": pack_summary,
        "architectural_reference_examples_added": counts,
        "total_architectural_reference_examples_added": sum(counts.values()),
        "native_operation_training_records_added": 0,
        "native_execution_evidence": False,
        "combined_sft_split_counts": combined_counts,
        "base_split_sha256": base_hashes,
        "combined_split_sha256": combined_hashes,
        "host_assignment": "35/35/15/15 deterministic 20-plan cycle: 7 AutoCAD, 7 Revit, 3 FreeCAD, 3 BIMCraft",
        "plan_interpretation_is_not_native_execution": True,
        "already_applied": False,
    }
    aug_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--append-to-sft-dir", type=Path)
    parser.add_argument("--pack-dir", type=Path)
    parser.add_argument("--train-count", type=int, default=200)
    parser.add_argument("--validation-count", type=int, default=40)
    parser.add_argument("--test-count", type=int, default=50)
    args = parser.parse_args()
    if args.output_dir:
        result = build_reference_pack(
            args.output_dir,
            train_count=args.train_count,
            validation_count=args.validation_count,
            test_count=args.test_count,
        )
        print(json.dumps(result, indent=2, ensure_ascii=False))
    elif args.append_to_sft_dir:
        if not args.pack_dir:
            parser.error("--append-to-sft-dir requires --pack-dir")
        result = append_reference_examples(args.pack_dir, args.append_to_sft_dir)
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        parser.error("Specify --output-dir to prepare the plan pack or --append-to-sft-dir to append examples.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
