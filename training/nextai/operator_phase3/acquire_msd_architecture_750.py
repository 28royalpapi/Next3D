#!/usr/bin/env python3
"""Acquire and build a reproducible 750-building MSD architecture image corpus.

MSD images are geometry-rendered plans, not original architect-authored scans.
This package preserves that provenance and the CC BY 4.0 attribution.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import urllib.request
import zipfile

import pyarrow.parquet as pq
from PIL import Image
from shapely import wkt as shapely_wkt

DATASET_ID = "philippds/modified-swiss-dwellings-enriched"
DATASET_REVISION = "fcf10091b7f8133a984cd5eb7778d48579f87673"
DATASET_LICENSE = "CC-BY-4.0"
SOURCE_URL = "https://huggingface.co/datasets/" + DATASET_ID
PAPER_URL = "https://arxiv.org/abs/2407.10121"
SWISS_DWELLINGS_DOI = "https://doi.org/10.5281/zenodo.7788422"
ATTRIBUTION = (
    "MSD: C. van Engelenburg et al., 'MSD: A Benchmark Dataset for Floor Plan "
    "Generation of Building Complexes', ECCV 2024, https://arxiv.org/abs/2407.10121. "
    "Derived from Swiss Dwellings v3.0.0: M. Standfest et al., "
    "https://doi.org/10.5281/zenodo.7788422. CC BY 4.0."
)
FILES = {
    "data/train-00000-of-00003.parquet": 48129426,
    "data/train-00001-of-00003.parquet": 49452621,
    "data/train-00002-of-00003.parquet": 50164921,
    "data/test-00000-of-00001.parquet": 26082532,
    "geometries/train-00000-of-00001.parquet": 154641570,
    "geometries/test-00000-of-00001.parquet": 26877935,
}
EXPECTED_GROUPS = {"train": 600, "validation": 75, "test": 75}
IMAGE_COLUMNS = {
    "struct_in": ("auto", "structural_input"),
    "full_out": ("auto", "semantic_room_output"),
}
REQUIRED_LABELS = {
    "wall": ("separator", "WALL"),
    "door": ("opening", "DOOR"),
    "window": ("opening", "WINDOW"),
    "entrance_door": ("opening", "ENTRANCE_DOOR"),
    "staircase": ("area", "STAIRCASE"),
    "room": ("area", "ROOM"),
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def group_key(row: dict) -> str:
    return f"site-{int(row['site_id']):06d}_building-{int(row['building_id']):06d}"


def stable_rank(key: str, seed: str) -> str:
    return hashlib.sha256((seed + ":" + key).encode("utf-8")).hexdigest()


def download(url: str, destination: Path, expected_size: int) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.is_file() and destination.stat().st_size == expected_size:
        return
    temporary = destination.with_suffix(destination.suffix + ".part")
    request = urllib.request.Request(
        url, headers={"User-Agent": "NextAI-Architecture-Corpus/1.0"}
    )
    with urllib.request.urlopen(request, timeout=180) as response, temporary.open("wb") as output:
        shutil.copyfileobj(response, output)
    actual = temporary.stat().st_size
    if actual != expected_size:
        temporary.unlink(missing_ok=True)
        raise RuntimeError(
            f"Source byte-count mismatch for {destination.name}: "
            f"expected {expected_size}, received {actual}"
        )
    temporary.replace(destination)


def read_default_rows(files: list[Path]) -> dict[str, list[dict]]:
    by_split: dict[str, list[dict]] = {"train": [], "test": []}
    for path in files:
        split = "test" if "/test-" in path.as_posix() else "train"
        table = pq.read_table(path)
        for row in table.to_pylist():
            row["_group_key"] = group_key(row)
            row["_source_split"] = split
            by_split[split].append(row)
    return by_split


def select_groups(rows: dict[str, list[dict]]) -> tuple[dict[str, set[str]], dict]:
    train_keys = {row["_group_key"] for row in rows["train"]}
    test_keys = {row["_group_key"] for row in rows["test"]}
    overlap = sorted(train_keys & test_keys)
    test_only = test_keys - set(overlap)
    train_only = train_keys - set(overlap)
    if len(train_only) < EXPECTED_GROUPS["train"] + EXPECTED_GROUPS["validation"]:
        raise RuntimeError(
            "Insufficient independent train-source building groups after leakage removal: "
            f"{len(train_only)} available, "
            f"{EXPECTED_GROUPS['train'] + EXPECTED_GROUPS['validation']} required."
        )
    if len(test_only) < EXPECTED_GROUPS["test"]:
        raise RuntimeError(
            "Insufficient independent source-test building groups after leakage removal: "
            f"{len(test_only)} available, {EXPECTED_GROUPS['test']} required."
        )
    ordered_train = sorted(train_only, key=lambda key: stable_rank(key, "nextai-msd-v1"))
    ordered_test = sorted(test_only, key=lambda key: stable_rank(key, "nextai-msd-v1-test"))
    assignments = {
        "train": set(ordered_train[: EXPECTED_GROUPS["train"]]),
        "validation": set(
            ordered_train[
                EXPECTED_GROUPS["train"]:
                EXPECTED_GROUPS["train"] + EXPECTED_GROUPS["validation"]
            ]
        ),
        "test": set(ordered_test[: EXPECTED_GROUPS["test"]]),
    }
    summary = {
        "source_train_plan_rows": len(rows["train"]),
        "source_test_plan_rows": len(rows["test"]),
        "source_train_unique_buildings": len(train_keys),
        "source_test_unique_buildings": len(test_keys),
        "cross_split_building_groups_excluded": len(overlap),
        "eligible_source_train_groups": len(train_only),
        "eligible_source_test_groups": len(test_only),
        "selected_building_groups": {
            split: len(keys) for split, keys in assignments.items()
        },
    }
    return assignments, summary


def extract_image_bytes(value: object) -> bytes:
    if not isinstance(value, dict):
        raise RuntimeError(f"Unexpected Hugging Face Image cell: {type(value).__name__}")
    data = value.get("bytes")
    if not isinstance(data, (bytes, bytearray)) or not data:
        raise RuntimeError(
            "Parquet image bytes are absent; refusing to replace originals with "
            "remote URLs or generated placeholders."
        )
    return bytes(data)


def validate_image(data: bytes, context: str) -> tuple[int, int, str]:
    from io import BytesIO
    with Image.open(BytesIO(data)) as image:
        image.verify()
    with Image.open(BytesIO(data)) as image:
        fmt = (image.format or "").upper()
        extensions = {"PNG": "png", "TIFF": "tiff", "JPEG": "jpg"}
        if fmt not in extensions:
            raise RuntimeError(f"{context}: unsupported original image format {fmt}.")
        if image.width != 512 or image.height != 512:
            raise RuntimeError(
                f"{context}: expected 512x512, found {image.width}x{image.height}."
            )
        return image.width, image.height, extensions[fmt]


def normalize_coordinate_axis(values: object, context: str) -> dict:
    """Preserve the dataset's real raster coordinate axis without assuming origin."""
    if not isinstance(values, (list, tuple)) or len(values) < 2:
        raise RuntimeError(f"{context}: source coordinate axis is absent or too short.")
    coordinates = [float(value) for value in values]
    if not all(math.isfinite(value) for value in coordinates):
        raise RuntimeError(f"{context}: coordinate axis contains a non-finite value.")
    differences = [b - a for a, b in zip(coordinates, coordinates[1:])]
    if all(value > 0 for value in differences):
        direction = "increasing"
    elif all(value < 0 for value in differences):
        direction = "decreasing"
    else:
        raise RuntimeError(f"{context}: coordinate axis is not strictly monotonic.")
    return {
        "coordinate_units": "m",
        "direction": direction,
        "sample_count": len(coordinates),
        "coordinates": coordinates,
    }


def normalize_architectural_entities(entities: list[dict]) -> dict:
    """Convert source entity labels and WKT into explicit geometry semantics.

    No door-to-wall relationship is fabricated: the source table does not
    identify the exact host wall for each opening. Staircase rows remain
    staircase-area boundaries; the dataset does not supply flight/landing
    construction geometry.
    """
    result = {
        "coordinate_units": "m",
        "walls": [],
        "rooms": [],
        "openings": [],
        "stair_areas": [],
        "voids_and_shafts": [],
        "unclassified": [],
        "source_relationship_limitations": [],
    }
    counts = {key: 0 for key in (
        "walls", "rooms", "doors", "windows", "other_openings",
        "stair_areas", "voids_and_shafts", "unclassified"
    )}
    for entity in entities:
        kind = str(entity.get("entity_type", "")).lower()
        subtype = str(entity.get("entity_subtype", "")).upper()
        raw_wkt = str(entity.get("geom", ""))
        if not raw_wkt:
            raise RuntimeError("A source geometry entity has an empty WKT geometry.")
        geometry = shapely_wkt.loads(raw_wkt)
        if geometry.is_empty or not geometry.is_valid:
            raise RuntimeError(
                f"Invalid source geometry for {kind}/{subtype} (id={entity.get('id')})."
            )
        if geometry.geom_type not in {
            "Polygon", "MultiPolygon", "LineString", "MultiLineString"
        }:
            raise RuntimeError(
                f"Unsupported source geometry type {geometry.geom_type} for {kind}/{subtype}."
            )
        measure = float(geometry.area if "Polygon" in geometry.geom_type else geometry.length)
        if not measure > 0:
            raise RuntimeError(f"Zero-measure geometry for {kind}/{subtype}.")
        coordinates = json.loads(json.dumps(geometry.__geo_interface__))
        normalized = {
            "source_floor_record_id": int(entity.get("id", 0)),
            "source_area_id": int(entity["area_id"]) if entity.get("area_id") is not None else None,
            "source_unit_id": int(entity["unit_id"]) if entity.get("unit_id") is not None else None,
            "source_apartment_id": entity.get("apartment_id"),
            "source_entity_type": kind,
            "source_entity_subtype": subtype,
            "source_floor_id": (
                int(entity["floor_id"]) if entity.get("floor_id") is not None else None
            ),
            "source_elevation_m": (
                float(entity["elevation"]) if entity.get("elevation") is not None else None
            ),
            "source_height_m": (
                float(entity["height"]) if entity.get("height") is not None else None
            ),
            "source_geometry_type": geometry.geom_type,
            "source_geometry_measure_m2_or_m": measure,
            "geometry": coordinates,
            "source_wkt": raw_wkt,
        }
        if kind == "separator" and subtype == "WALL":
            result["walls"].append(normalized)
            counts["walls"] += 1
        elif kind == "opening" and subtype in {"DOOR", "ENTRANCE_DOOR"}:
            normalized.update({
                "semantic_class": "door" if subtype == "DOOR" else "entrance_door",
                "host_wall_id": None,
                "host_wall_status": "not_explicitly_provided_by_source",
            })
            result["openings"].append(normalized)
            counts["doors"] += 1
        elif kind == "opening" and subtype == "WINDOW":
            normalized.update({
                "semantic_class": "window",
                "host_wall_id": None,
                "host_wall_status": "not_explicitly_provided_by_source",
            })
            result["openings"].append(normalized)
            counts["windows"] += 1
        elif kind == "opening":
            normalized["semantic_class"] = "other_opening"
            result["openings"].append(normalized)
            counts["other_openings"] += 1
        elif kind == "area" and subtype == "STAIRCASE":
            normalized.update({
                "semantic_class": "staircase_area",
                "stair_flight_geometry_available": False,
                "landing_geometry_available": False,
            })
            result["stair_areas"].append(normalized)
            counts["stair_areas"] += 1
        elif kind == "area" and subtype in {"VOID", "SHAFT"}:
            normalized["semantic_class"] = subtype.lower()
            result["voids_and_shafts"].append(normalized)
            counts["voids_and_shafts"] += 1
        elif kind == "area":
            normalized["semantic_class"] = "room_or_usable_area"
            normalized["room_label"] = str(entity.get("roomtype") or subtype.lower())
            result["rooms"].append(normalized)
            counts["rooms"] += 1
        else:
            result["unclassified"].append(normalized)
            counts["unclassified"] += 1
    result["source_relationship_limitations"] = [
        "Opening-to-host-wall identifiers are not explicitly included in this source table.",
        "Staircase labels describe an area boundary only; flight, riser, landing and handrail geometry are not established.",
        "The normalized geometry preserves source coordinates in metres; no drawing scale or pixel transform is inferred here.",
    ]
    result["validated_entity_counts"] = counts
    return result


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )


def acquire_geometries(
    paths: list[Path],
    selected: dict[str, set[str]],
    output: Path,
) -> tuple[dict[str, dict[int, list[dict]]], dict]:
    wanted = set().union(*selected.values())
    geometry_by_plan: dict[str, dict[int, list[dict]]] = {
        split: {} for split in selected
    }
    label_counts: dict[str, dict[str, int]] = {
        split: {name: 0 for name in REQUIRED_LABELS} for split in selected
    }
    matched_plan_keys: dict[str, set[tuple[str, int]]] = {
        split: set() for split in selected
    }
    total_rows = 0
    selected_rows = 0
    for path in paths:
        source_split = "test" if "/test-" in path.as_posix() else "train"
        owner_split = "test" if source_split == "test" else None
        parquet = pq.ParquetFile(path)
        for batch in parquet.iter_batches(batch_size=65536):
            for row in batch.to_pylist():
                total_rows += 1
                key = f"site-{int(row['site_id']):06d}_building-{int(row['building_id']):06d}"
                if key not in wanted:
                    continue
                split = owner_split or (
                    "train" if key in selected["train"] else "validation"
                )
                plan_id = int(row["plan_id"])
                group_plans = geometry_by_plan[split].setdefault(key, {})
                group_plans.setdefault(plan_id, []).append(row)
                matched_plan_keys[split].add((key, plan_id))
                selected_rows += 1
                kind = str(row.get("entity_type", "")).lower()
                subtype = str(row.get("entity_subtype", "")).upper()
                for label, pair in REQUIRED_LABELS.items():
                    if (kind, subtype) == pair:
                        label_counts[split][label] += 1
    summary = {
        "geometry_rows_scanned": total_rows,
        "selected_geometry_rows": selected_rows,
        "geometry_entity_counts": label_counts,
        "matched_building_plan_pairs": {
            split: len(values) for split, values in matched_plan_keys.items()
        },
    }
    return geometry_by_plan, summary


def build_package(
    rows: dict[str, list[dict]],
    assignments: dict[str, set[str]],
    geometry_by_plan: dict[str, dict[int, list[dict]]],
    output: Path,
    source_hashes: dict,
    selection_summary: dict,
    geometry_summary: dict,
) -> dict:
    if output.exists():
        shutil.rmtree(output)
    output.mkdir(parents=True)
    records_path = output / "records.jsonl"
    all_group_ids: dict[str, list[str]] = {}
    image_hashes: dict[str, str] = {}
    image_count = 0
    record_count = 0
    label_totals: dict[str, int] = {name: 0 for name in REQUIRED_LABELS}
    plan_summaries: dict[str, int] = {split: 0 for split in assignments}
    with records_path.open("w", encoding="utf-8") as records:
        for split, group_set in assignments.items():
            group_ids = sorted(group_set)
            all_group_ids[split] = group_ids
            for key in group_ids:
                group_rows = [row for row in rows["train" if split != "test" else "test"]
                              if row["_group_key"] == key]
                if not group_rows:
                    raise RuntimeError(f"Selected group {key} has no source plan rows.")
                group_record = {
                    "schema_version": "nextai.architecture-image-record.v1",
                    "group_id": key,
                    "split": split,
                    "source_split": "test" if split == "test" else "train",
                    "source": {
                        "dataset_id": DATASET_ID,
                        "dataset_revision": DATASET_REVISION,
                        "license": DATASET_LICENSE,
                        "raster_provenance": "geometry_rendered_reference_not_original_authored_scan",
                    },
                    "plans": [],
                }
                for row in sorted(group_rows, key=lambda item: int(item["plan_id"])):
                    plan_id = int(row["plan_id"])
                    geometries = geometry_by_plan[split].get(key, {}).get(plan_id, [])
                    if not geometries:
                        raise RuntimeError(
                            f"No source geometry entities for {key}, plan_id={plan_id}."
                        )
                    plan_stub = f"{key}_plan-{plan_id:06d}"
                    image_paths = {}
                    for column, (expected_format, role) in IMAGE_COLUMNS.items():
                        data = extract_image_bytes(row.get(column))
                        context = f"{plan_stub}/{column}"
                        width, height, extension = validate_image(data, context)
                        relative = f"images/{split}/{plan_stub}_{role}.{extension}"
                        destination = output / relative
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        destination.write_bytes(data)
                        digest = hashlib.sha256(data).hexdigest()
                        image_hashes[relative] = digest
                        image_paths[column] = {
                            "path": relative,
                            "sha256": digest,
                            "bytes": len(data),
                            "width": width,
                            "height": height,
                            "role": role,
                        }
                        image_count += 1
                    entities = []
                    for item in geometries:
                        entity = {
                            name: (value.item() if hasattr(value, "item") else value)
                            for name, value in item.items()
                        }
                        entities.append(entity)
                        kind = str(entity.get("entity_type", "")).lower()
                        subtype = str(entity.get("entity_subtype", "")).upper()
                        for label, pair in REQUIRED_LABELS.items():
                            if (kind, subtype) == pair:
                                label_totals[label] += 1
                    semantic_geometry = normalize_architectural_entities(geometries)
                    plan_data = {
                        "plan_id": plan_id,
                        "source_row_id": int(row["id"]),
                        "semantic_geometry": semantic_geometry,
                        "elevations_m": row.get("graph_out_elevation", []),
                        "heights_m": row.get("graph_out_height", []),
                        "room_type_ids": row.get("graph_out_room_type", []),
                        "room_polygons_m": row.get("graph_out_geometry", []),
                        "room_centroids_m": row.get("graph_out_centroid", []),
                        "raster_coordinate_axes": {
                            "structural_input": {
                                "image_width_px": 512,
                                "image_height_px": 512,
                                "x": normalize_coordinate_axis(row.get("struct_x"), f"{plan_stub}/struct_x"),
                                "y": normalize_coordinate_axis(row.get("struct_y"), f"{plan_stub}/struct_y"),
                                "pixel_origin": "not_assumed",
                            },
                            "semantic_room_output": {
                                "image_width_px": 512,
                                "image_height_px": 512,
                                "x": normalize_coordinate_axis(row.get("full_x"), f"{plan_stub}/full_x"),
                                "y": normalize_coordinate_axis(row.get("full_y"), f"{plan_stub}/full_y"),
                                "pixel_origin": "not_assumed",
                            },
                        },
                        "connectivity": {
                            "source": row.get("graph_out_edge_source", []),
                            "target": row.get("graph_out_edge_target", []),
                            "type": row.get("graph_out_edge_connectivity", []),
                        },
                        "images": image_paths,
                        "geometry_entities": entities,
                    }
                    group_record["plans"].append(plan_data)
                    plan_summaries[split] += 1
                records.write(json.dumps(group_record, ensure_ascii=False) + "\n")
                record_count += 1

    if set(all_group_ids["train"]) & set(all_group_ids["validation"]):
        raise RuntimeError("Train/validation building group leakage detected.")
    if set(all_group_ids["train"]) & set(all_group_ids["test"]):
        raise RuntimeError("Train/test building group leakage detected.")
    if set(all_group_ids["validation"]) & set(all_group_ids["test"]):
        raise RuntimeError("Validation/test building group leakage detected.")
    if record_count != 750:
        raise RuntimeError(f"Expected 750 building groups, assembled {record_count}.")
    for split, expected in EXPECTED_GROUPS.items():
        if len(all_group_ids[split]) != expected:
            raise RuntimeError(
                f"Expected {expected} {split} groups, got {len(all_group_ids[split])}."
            )
    if not all(label_totals[label] > 0 for label in ("wall", "door", "window", "staircase", "room")):
        raise RuntimeError(f"Required architectural semantic labels missing: {label_totals}")
    if image_count < record_count * 2:
        raise RuntimeError("Each building group must retain both input and target raster images.")

    manifest = {
        "schema_version": "nextai.architecture-image-dataset-manifest.v1",
        "status": "PASS",
        "dataset": {
            "name": "NextAI MSD 750-building architectural image and geometry corpus",
            "source_dataset": DATASET_ID,
            "source_revision": DATASET_REVISION,
            "license": DATASET_LICENSE,
            "license_url": "https://creativecommons.org/licenses/by/4.0/",
            "attribution": ATTRIBUTION,
            "derived_from": SWISS_DWELLINGS_DOI,
            "paper": PAPER_URL,
            "raster_provenance": "geometry_rendered_reference_not_original_authored_scan",
            "limitations": [
                "The raster sheets are generated from source geometry; they are not scans or photographs of original architect-authored drawing sheets.",
                "The dataset is predominantly Swiss residential multi-unit building complexes and does not represent all architectural styles or jurisdictions.",
                "Staircase-labelled areas are present, but detailed stair-flight and landing construction geometry is not claimed by this dataset.",
                "No native AutoCAD, Revit, FreeCAD or BIMCraft execution is implied by this image/geometry corpus.",
            ],
        },
        "split_counts": EXPECTED_GROUPS,
        "building_group_count": record_count,
        "plan_record_count": plan_summaries,
        "raster_image_count": image_count,
        "source_geometry_entity_counts": label_totals,
        "label_coverage": {
            "walls": label_totals["wall"] > 0,
            "rooms": label_totals["room"] > 0,
            "doors": label_totals["door"] > 0,
            "windows": label_totals["window"] > 0,
            "staircase_areas": label_totals["staircase"] > 0,
        },
        "group_ids_by_split": all_group_ids,
        "selection_audit": selection_summary,
        "geometry_audit": geometry_summary,
        "source_files": source_hashes,
        "image_sha256": image_hashes,
        "record_sha256": sha256_file(records_path),
    }
    write_json(output / "manifest.json", manifest)
    (output / "ATTRIBUTION.txt").write_text(ATTRIBUTION + "\n\n" + DATASET_LICENSE + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--work-dir", default="msd-source")
    parser.add_argument("--output-dir", default="artifacts/nextai-msd-architecture-750")
    parser.add_argument("--seed", default="nextai-msd-v1")
    args = parser.parse_args()
    work = Path(args.work_dir).resolve()
    output = Path(args.output_dir).resolve()
    work.mkdir(parents=True, exist_ok=True)
    source_hashes = {}
    for relative, expected_size in FILES.items():
        destination = work / relative
        url = f"{SOURCE_URL}/resolve/{DATASET_REVISION}/{relative}"
        download(url, destination, expected_size)
        source_hashes[relative] = {
            "url": url,
            "bytes": destination.stat().st_size,
            "sha256": sha256_file(destination),
        }
    default_files = sorted((work / "data").glob("*.parquet"))
    geometry_files = sorted((work / "geometries").glob("*.parquet"))
    rows = read_default_rows(default_files)
    assignments, selection_summary = select_groups(rows)
    geometry_by_plan, geometry_summary = acquire_geometries(
        geometry_files, assignments, output
    )
    manifest = build_package(
        rows, assignments, geometry_by_plan, output,
        source_hashes, selection_summary, geometry_summary
    )

    # The original Parquet shards are retained in the companion acquisition-
    # evidence artifact (msd-source/). Keep the training package compact and
    # bind both deliverables with exact sizes and SHA-256 values in its manifest.
    manifest["source_bundle"] = {
        "artifact_name": "nextai-msd-architecture-acquisition-evidence",
        "root": "msd-source",
        "source_dataset": DATASET_ID,
        "source_revision": DATASET_REVISION,
        "source_files": {
            f"msd-source/{relative}": {
                **metadata,
                "source_repository_path": relative,
                "source_dataset": DATASET_ID,
                "source_revision": DATASET_REVISION,
            }
            for relative, metadata in sorted(source_hashes.items())
        },
    }
    write_json(output / "manifest.json", manifest)

    archive = output.with_suffix(".zip")
    archive.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for file in sorted(output.rglob("*")):
            if file.is_file():
                zf.write(file, file.relative_to(output.parent))
    print(json.dumps({
        "status": manifest["status"],
        "manifest": str(output / "manifest.json"),
        "archive": str(archive),
        "archive_bytes": archive.stat().st_size,
        "building_groups": manifest["building_group_count"],
        "split_counts": manifest["split_counts"],
        "image_count": manifest["raster_image_count"],
        "semantic_entity_counts": manifest["source_geometry_entity_counts"],
        "source_hashes": source_hashes,
    }, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
