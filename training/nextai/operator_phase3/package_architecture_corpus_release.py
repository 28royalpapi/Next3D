#!/usr/bin/env python3
"""Create and independently verify an immutable, self-contained NextAI MSD corpus release."""
from __future__ import annotations

import argparse
import hashlib
import json
import tempfile
import time
import zipfile
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

CLASSES = ("wall", "room", "door", "window", "staircase_area", "balcony")
EXPECTED_GROUPS = {"train": 600, "validation": 75, "test": 75}
EXPECTED_PLANS = {"train": 1234, "validation": 149, "test": 142}

README = """# NextAI 750-building architecture corpus — complete release

This package contains 750 unique site/building groups from the pinned Modified Swiss Dwellings enriched dataset, with building-group-isolated 600/75/75 train/validation/test splits. It includes the source JSONL records and retained source raster assets, all six pinned source Parquet shards, 1,525 independently rendered monochrome architectural plan inputs, and 1,525 six-class geometry-derived semantic masks.

## Image provenance
The 1,525 model-facing plan images are CAD-style drawings rendered from audited source WKT geometry. They are not scans or photographs of original architect-authored drawing sheets. The source structural-input and semantic-room-output rasters are retained separately as source assets and are not used as model-facing inputs.

## Labels and limits
Six classes: wall, room region, door, window, staircase area, and balcony. Staircase annotations are areas only; they do not provide flight, tread, riser, landing, headroom, or inter-storey stair-connection geometry. The source has no authoritative opening-to-host-wall IDs. Physical scale is not inferred from pixels. This corpus does not establish native AutoCAD, Revit, FreeCAD, or BIMcraft execution acceptance.

## Licence and attribution
Derived from Modified Swiss Dwellings / Swiss Dwellings v3.0.0 under CC BY 4.0. Preserve the included attribution and source links in any redistribution. See source_dataset/ATTRIBUTION.txt.

## Package layout
- source_dataset/: corpus manifest, records and source raster assets
- msd-source/: six exact source Parquet shards at their pinned acquisition paths
- rendered_drawings/: 1,525 model-facing monochrome drawings and their manifest
- semantic_mask_bundle/semantic_masks/: 1,525 six-class masks and their manifest
- release_manifest.json: SHA-256 for every other packaged file
"""

def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()

def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))

def fail(message: str) -> None:
    raise ValueError(message)

def resolve_source_path(source_root: Path, relative_path: str) -> Path:
    relative = Path(relative_path)
    if relative.parts and relative.parts[0] == source_root.name:
        relative = Path(*relative.parts[1:])
    return source_root / relative

def validate_tree(
    dataset_root: Path,
    source_root: Path,
    drawing_root: Path,
    mask_root: Path,
) -> dict[str, Any]:
    started = time.time()
    dataset_root = dataset_root.resolve()
    source_root = source_root.resolve()
    drawing_root = drawing_root.resolve()
    mask_root = mask_root.resolve()
    dataset_manifest_path = dataset_root / "manifest.json"
    records_path = dataset_root / "records.jsonl"
    drawing_manifest_path = drawing_root / "architectural_drawing_manifest.json"
    mask_manifest_path = mask_root / "semantic_masks" / "manifest.json"
    for path in (dataset_manifest_path, records_path, drawing_manifest_path, mask_manifest_path):
        if not path.is_file():
            fail(f"Required release input is missing: {path}")

    dataset_manifest = read_json(dataset_manifest_path)
    dataset_manifest_sha256 = sha256_file(dataset_manifest_path)
    if dataset_manifest.get("status") != "PASS" or dataset_manifest.get("building_group_count") != 750:
        fail("The source corpus is not an independently validated 750-building package.")
    if dataset_manifest.get("split_counts") != EXPECTED_GROUPS:
        fail("Source building-group split counts do not match 600/75/75.")
    if dataset_manifest.get("plan_record_count") != EXPECTED_PLANS:
        fail("Source plan-record counts do not match the required held-out split.")
    if len(dataset_manifest.get("image_sha256", {})) != 3050:
        fail("The source image manifest must contain exactly 3,050 raster assets.")
    records_sha256 = sha256_file(records_path)
    if records_sha256 != dataset_manifest.get("record_sha256"):
        fail("records.jsonl SHA-256 does not match the source dataset manifest.")

    for relative_path, expected_hash in dataset_manifest["image_sha256"].items():
        path = dataset_root / relative_path
        if not path.is_file() or sha256_file(path) != expected_hash:
            fail(f"Missing or hash-mismatched source raster: {relative_path}")

    source_files = dataset_manifest.get("source_bundle", {}).get("source_files", {})
    if len(source_files) != 6:
        fail("The pinned source bundle must contain all six Parquet shards.")
    for relative_path, metadata in source_files.items():
        source_path = resolve_source_path(source_root, relative_path)
        if not source_path.is_file():
            fail(f"Missing pinned source Parquet shard: {source_path}")
        if source_path.stat().st_size != int(metadata["bytes"]):
            fail(f"Pinned Parquet byte-count mismatch: {relative_path}")
        if sha256_file(source_path) != metadata["sha256"]:
            fail(f"Pinned Parquet SHA-256 mismatch: {relative_path}")

    expected_group_ids = {
        split: set(str(value) for value in values)
        for split, values in dataset_manifest["group_ids_by_split"].items()
    }
    if {split: len(ids) for split, ids in expected_group_ids.items()} != EXPECTED_GROUPS:
        fail("The explicit group-id lists do not match the required split sizes.")
    if (
        expected_group_ids["train"] & expected_group_ids["validation"]
        or expected_group_ids["train"] & expected_group_ids["test"]
        or expected_group_ids["validation"] & expected_group_ids["test"]
    ):
        fail("The source manifest itself contains cross-split building-group leakage.")

    groups_by_split: dict[str, set[str]] = defaultdict(set)
    plans_by_split: Counter[str] = Counter()
    seen_groups: set[str] = set()
    seen_plan_pairs: set[tuple[str, str]] = set()
    geometry_presence: Counter[str] = Counter()
    with records_path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            building = json.loads(line)
            group_id = str(building["group_id"])
            split = str(building["split"])
            if split not in EXPECTED_GROUPS or group_id not in expected_group_ids[split]:
                fail(f"Unexpected split or building group in records.jsonl line {line_number}.")
            if group_id in seen_groups:
                fail(f"Duplicate building-group record: {group_id}")
            seen_groups.add(group_id)
            groups_by_split[split].add(group_id)
            for plan in building.get("plans", []):
                pair = (group_id, str(plan["plan_id"]))
                if pair in seen_plan_pairs:
                    fail(f"Duplicate building/plan pair: {pair}")
                seen_plan_pairs.add(pair)
                plans_by_split[split] += 1
                geometry = plan.get("semantic_geometry") or {}
                for key in ("walls", "rooms", "openings", "stair_areas"):
                    geometry_presence[key] += bool(geometry.get(key))
    if len(seen_groups) != 750 or groups_by_split != expected_group_ids:
        fail("Parsed record groups do not reproduce the exact 600/75/75 manifest split.")
    if dict(plans_by_split) != EXPECTED_PLANS or len(seen_plan_pairs) != 1525:
        fail("Parsed record plan counts or unique building/plan identities are invalid.")
    if not all(geometry_presence[key] == 1525 for key in ("walls", "rooms", "openings")):
        fail("Walls, rooms and openings must have geometry records on all 1,525 retained plans.")
    if geometry_presence["stair_areas"] <= 0:
        fail("No staircase-area geometry is present.")

    drawing_manifest = read_json(drawing_manifest_path)
    drawing_manifest_sha256 = sha256_file(drawing_manifest_path)
    if drawing_manifest.get("status") != "PASS" or drawing_manifest.get("plan_image_count") != 1525:
        fail("The independent drawing renderer did not produce 1,525 plan inputs.")
    if drawing_manifest.get("source_corpus_manifest_sha256") != dataset_manifest_sha256:
        fail("Drawing manifest does not bind to the exact dataset manifest.")
    if drawing_manifest.get("source_records_sha256") != records_sha256:
        fail("Drawing manifest does not bind to the exact records.jsonl.")
    if drawing_manifest.get("semantic_room_output_used_as_input") is not False:
        fail("Semantic target rasters leaked into perception inputs.")
    if drawing_manifest.get("structural_input_used_as_input") is not False:
        fail("Structural-input rasters leaked into perception inputs.")
    if drawing_manifest.get("room_type_labels_printed_in_model_input") is not False:
        fail("Source room-type labels are not explicitly excluded from model-facing drawings.")
    if drawing_manifest.get("building_groups_by_split") != EXPECTED_GROUPS:
        fail("Drawing manifest split counts are inconsistent.")
    drawing_by_pair: dict[tuple[str, str], dict[str, Any]] = {}
    for item in drawing_manifest["rendered_images"]:
        pair = (str(item["group_id"]), str(item["plan_id"]))
        if pair in drawing_by_pair:
            fail(f"Duplicate rendered plan identity: {pair}")
        drawing_by_pair[pair] = item
        image_path = drawing_root / item["path"]
        if not image_path.is_file() or sha256_file(image_path) != item["sha256"]:
            fail(f"Missing or hash-mismatched rendered drawing: {item['path']}")
        with Image.open(image_path) as image:
            if image.size != (512, 512):
                fail(f"Rendered image is not 512x512: {item['path']}")
    if len(drawing_by_pair) != 1525 or set(drawing_by_pair) != seen_plan_pairs:
        fail("Rendered plan keys do not match the 1,525 source building/plan pairs exactly.")

    mask_manifest = read_json(mask_manifest_path)
    mask_manifest_sha256 = sha256_file(mask_manifest_path)
    if mask_manifest.get("status") != "PASS" or mask_manifest.get("plan_masks") != 1525:
        fail("The semantic mask builder did not produce 1,525 labelled plans.")
    if tuple(mask_manifest.get("class_order", [])) != CLASSES:
        fail("Semantic mask class order is incompatible with the current perception model.")
    if mask_manifest.get("source_corpus_manifest_sha256") != dataset_manifest_sha256:
        fail("Mask manifest does not bind to the exact dataset manifest.")
    if mask_manifest.get("source_records_sha256") != records_sha256:
        fail("Mask manifest does not bind to the exact records.jsonl.")
    if mask_manifest.get("source_drawing_manifest_sha256") != drawing_manifest_sha256:
        fail("Mask manifest does not bind to the exact renderer manifest.")
    if mask_manifest.get("renderer_source_sha256") != drawing_manifest.get("renderer_source_sha256"):
        fail("Renderer source hash differs between drawing and mask manifests.")
    if mask_manifest.get("building_groups_by_split") != EXPECTED_GROUPS:
        fail("Mask manifest split counts are inconsistent.")

    mask_pairs: set[tuple[str, str]] = set()
    class_positive_pixel_totals = {name: 0 for name in CLASSES}
    for item in mask_manifest["masks"]:
        pair = (str(item["group_id"]), str(item["plan_id"]))
        if pair in mask_pairs:
            fail(f"Duplicate semantic mask plan identity: {pair}")
        mask_pairs.add(pair)
        drawing_item = drawing_by_pair.get(pair)
        if drawing_item is None:
            fail(f"Semantic mask has no matching rendered plan: {pair}")
        if item.get("split") != drawing_item.get("split"):
            fail(f"Semantic mask split mismatch: {pair}")
        if item.get("source_image_path") != drawing_item.get("path"):
            fail(f"Semantic mask points to a different source image than the renderer: {pair}")
        if item.get("source_image_sha256") != drawing_item.get("sha256"):
            fail(f"Semantic mask source-image hash does not match the rendered drawing: {pair}")
        relative_mask = Path(item["mask_path"])
        if relative_mask.is_absolute() or ".." in relative_mask.parts:
            fail(f"Unsafe semantic-mask path: {item['mask_path']}")
        mask_path = mask_root / relative_mask
        if not mask_path.is_file() or sha256_file(mask_path) != item["mask_sha256"]:
            fail(f"Missing or hash-mismatched semantic mask: {item['mask_path']}")
        with np.load(mask_path, allow_pickle=False) as archive:
            masks = archive["masks"]
            class_names = tuple(str(value) for value in archive["class_names"].tolist())
            if masks.shape != (len(CLASSES), 512, 512) or class_names != CLASSES:
                fail(f"Semantic mask dimensions or classes are invalid: {item['mask_path']}")
            if not np.isin(masks, (0, 255)).all():
                fail(f"Semantic mask contains values outside binary 0/255 labels: {item['mask_path']}")
            pixel_counts = {
                name: int(np.count_nonzero(masks[index]))
                for index, name in enumerate(CLASSES)
            }
            declared_counts = item.get("class_positive_pixel_counts", {})
            for name in CLASSES:
                if declared_counts.get(name) != pixel_counts[name]:
                    fail(f"Semantic mask positive-pixel metadata differs for {name}: {item['mask_path']}")
                class_positive_pixel_totals[name] += pixel_counts[name]
        if item.get("mask_shape") != [len(CLASSES), 512, 512]:
            fail(f"Semantic mask shape metadata is invalid: {item['mask_path']}")
    if mask_pairs != set(drawing_by_pair) or len(mask_pairs) != 1525:
        fail("Semantic mask identities do not match the 1,525 rendered plans.")
    if any(total <= 0 for total in class_positive_pixel_totals.values()):
        fail(f"One or more semantic classes have no positive pixels: {class_positive_pixel_totals}")

    attribution = dataset_root / "ATTRIBUTION.txt"
    if not attribution.is_file() or "CC-BY-4.0" not in attribution.read_text(encoding="utf-8"):
        fail("CC BY 4.0 attribution file is missing or incomplete.")

    return {
        "dataset_manifest_sha256": dataset_manifest_sha256,
        "records_sha256": records_sha256,
        "source_parquet_files_verified": len(source_files),
        "source_raster_images_verified": len(dataset_manifest["image_sha256"]),
        "unique_building_groups": len(seen_groups),
        "groups_by_split": {split: len(ids) for split, ids in groups_by_split.items()},
        "plan_records_by_split": dict(plans_by_split),
        "unique_building_plan_pairs": len(seen_plan_pairs),
        "source_geometry_present_on_plans": dict(geometry_presence),
        "rendered_plan_inputs_verified": len(drawing_by_pair),
        "six_class_masks_verified": len(mask_pairs),
        "class_order": list(CLASSES),
        "class_positive_pixel_totals": class_positive_pixel_totals,
        "mask_manifest_sha256": mask_manifest_sha256,
        "drawing_manifest_sha256": drawing_manifest_sha256,
        "raster_provenance": dataset_manifest["dataset"]["raster_provenance"],
        "license": dataset_manifest["dataset"]["license"],
        "attribution": dataset_manifest["dataset"]["attribution"],
        "dataset_limitations": dataset_manifest["dataset"]["limitations"],
        "elapsed_seconds": round(time.time() - started, 3),
    }

def package_files(dataset_root: Path, source_root: Path, drawing_root: Path, mask_root: Path) -> list[tuple[Path, str]]:
    files: list[tuple[Path, str]] = []
    for name in ("manifest.json", "records.jsonl", "ATTRIBUTION.txt"):
        files.append((dataset_root / name, f"source_dataset/{name}"))
    for path in sorted((dataset_root / "images").rglob("*")):
        if path.is_file():
            files.append((path, "source_dataset/" + path.relative_to(dataset_root).as_posix()))
    dataset_manifest = read_json(dataset_root / "manifest.json")
    for relative_path in sorted(dataset_manifest["source_bundle"]["source_files"]):
        files.append((resolve_source_path(source_root, relative_path), relative_path))
    files.append((drawing_root / "architectural_drawing_manifest.json",
                  "rendered_drawings/architectural_drawing_manifest.json"))
    for path in sorted((drawing_root / "drawings").rglob("*")):
        if path.is_file():
            files.append((path, "rendered_drawings/" + path.relative_to(drawing_root).as_posix()))
    mask_manifest_path = mask_root / "semantic_masks" / "manifest.json"
    files.append((mask_manifest_path, "semantic_mask_bundle/semantic_masks/manifest.json"))
    for path in sorted((mask_root / "semantic_masks").rglob("*")):
        if path.is_file() and path != mask_manifest_path:
            files.append((path, "semantic_mask_bundle/" + path.relative_to(mask_root).as_posix()))
    return files

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dataset-root", required=True, type=Path)
    parser.add_argument("--source-root", required=True, type=Path)
    parser.add_argument("--drawing-root", required=True, type=Path)
    parser.add_argument("--mask-root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--receipt", required=True, type=Path)
    args = parser.parse_args()

    dataset_root = args.dataset_root.resolve()
    source_root = args.source_root.resolve()
    drawing_root = args.drawing_root.resolve()
    mask_root = args.mask_root.resolve()
    output = args.output.resolve()
    receipt_path = args.receipt.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    receipt_path.parent.mkdir(parents=True, exist_ok=True)

    proof = validate_tree(dataset_root, source_root, drawing_root, mask_root)
    files = package_files(dataset_root, source_root, drawing_root, mask_root)
    if len({arc for _, arc in files}) != len(files):
        fail("Duplicate paths would be written into the corpus release archive.")
    for source_path, _ in files:
        if not source_path.is_file():
            fail(f"Release source file is missing: {source_path}")
    file_hashes = {arc: sha256_file(path) for path, arc in files}
    # The human-readable release README is also a packaged file and must be
    # covered by the independent clean-extraction SHA-256 audit.
    file_hashes["README.md"] = hashlib.sha256(README.encode("utf-8")).hexdigest()

    if output.exists():
        output.unlink()
    with zipfile.ZipFile(output, "w", allowZip64=True) as archive:
        archive.writestr("README.md", README, compress_type=zipfile.ZIP_DEFLATED, compresslevel=3)
        for source_path, arc in files:
            suffix = source_path.suffix.lower()
            method = zipfile.ZIP_STORED if suffix in {".png", ".tif", ".tiff", ".npz", ".parquet"} else zipfile.ZIP_DEFLATED
            archive.write(source_path, arcname=arc, compress_type=method,
                          compresslevel=3 if method == zipfile.ZIP_DEFLATED else None)
        release_manifest = {
            "schema_version": "nextai.architecture-corpus-release-manifest.v1",
            "status": "PASS",
            "file_count_excluding_release_manifest": len(file_hashes) + 1,
            "source_acceptance_evidence": proof,
            "file_sha256": file_hashes,
        }
        archive.writestr("release_manifest.json",
                         json.dumps(release_manifest, indent=2, ensure_ascii=False) + "\n",
                         compress_type=zipfile.ZIP_DEFLATED, compresslevel=3)

    clean_failures = []
    with tempfile.TemporaryDirectory(prefix="nextai-architecture-clean-extract-") as temporary:
        clean_root = Path(temporary)
        with zipfile.ZipFile(output) as archive:
            bad_member = archive.testzip()
            if bad_member:
                fail(f"ZIP CRC test failed for {bad_member}")
            archive.extractall(clean_root)
        clean_manifest = read_json(clean_root / "release_manifest.json")
        if clean_manifest.get("status") != "PASS":
            fail("Clean extraction did not contain a PASS release manifest.")
        for relative_path, expected_hash in clean_manifest["file_sha256"].items():
            clean_path = clean_root / relative_path
            if not clean_path.is_file() or sha256_file(clean_path) != expected_hash:
                clean_failures.append(relative_path)
        if clean_failures:
            fail(f"Clean-extraction SHA-256 verification failed: {clean_failures[:10]}")

        clean_proof = validate_tree(
            clean_root / "source_dataset",
            clean_root,
            clean_root / "rendered_drawings",
            clean_root / "semantic_mask_bundle",
        )
        if clean_proof["dataset_manifest_sha256"] != proof["dataset_manifest_sha256"]:
            fail("Clean extraction changed the source dataset manifest identity.")
        if clean_proof["mask_manifest_sha256"] != proof["mask_manifest_sha256"]:
            fail("Clean extraction changed the semantic-mask manifest identity.")
        if clean_proof["drawing_manifest_sha256"] != proof["drawing_manifest_sha256"]:
            fail("Clean extraction changed the drawing manifest identity.")

    result = {
        "schema_version": "nextai.architecture-corpus-clean-extraction-receipt.v1",
        "status": "PASS",
        "package_file": output.name,
        "package_bytes": output.stat().st_size,
        "package_sha256": sha256_file(output),
        "release_file_count": len(file_hashes) + 2,
        "files_rehashed_after_clean_extraction": len(file_hashes) + 1,
        "dataset_manifest_sha256": proof["dataset_manifest_sha256"],
        "records_sha256": proof["records_sha256"],
        "source_parquet_files": proof["source_parquet_files_verified"],
        "source_raster_images": proof["source_raster_images_verified"],
        "unique_building_groups": proof["unique_building_groups"],
        "groups_by_split": proof["groups_by_split"],
        "plan_records_by_split": proof["plan_records_by_split"],
        "rendered_plan_inputs": proof["rendered_plan_inputs_verified"],
        "six_class_masks": proof["six_class_masks_verified"],
        "class_order": proof["class_order"],
        "class_positive_pixel_totals": proof["class_positive_pixel_totals"],
        "mask_manifest_sha256": proof["mask_manifest_sha256"],
        "drawing_manifest_sha256": proof["drawing_manifest_sha256"],
        "clean_extraction_structural_revalidation": "PASS",
        "all_packaged_file_sha256_checks": "PASS",
        "raster_provenance": proof["raster_provenance"],
        "license": proof["license"],
        "limitations": proof["dataset_limitations"],
    }
    receipt_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
