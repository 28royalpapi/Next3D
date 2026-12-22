#!/usr/bin/env python3
"""Build a paired ASME/ISO mechanical drawing and STEP reference pack from Cadsy.

The 65 source STEP parts and their 130 generated technical drawing sheets are
synthetic reference assets, not certified manufacturing drawings. Each part's
two drawing profiles remain in a single train/validation/test split.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

DATASET_ID = "cadsy/cad-technical-drawings"
DATASET_REVISION = "01a38048c5eaf09b777d7929df8e3c8a03e36965"
DATASET_URL = f"https://huggingface.co/datasets/{DATASET_ID}"
SOURCE_MODEL_DATASET_ID = "ADSKAILab/Zero-To-CAD-100K"
SOURCE_MODEL_DATASET_URL = f"https://huggingface.co/datasets/{SOURCE_MODEL_DATASET_ID}"
LICENSE = "Apache-2.0"
SPLITS = ("train", "validation", "test")
PROFILES = ("asme", "iso")
HOSTS = ("autocad", "revit", "freecad", "bimcraft")
ANNOTATION_TYPES = {
    "label", "dimension", "callout", "feature_control_frame", "datum_definition",
    "title_block_value", "title_block_label", "projection_first_angle", "projection_third_angle",
    "view_heading", "view_reference",
}
OUTPUT_SCHEMA = "nextai.cadsy-mechanical-drawing-pack.v1"


class CadsyDrawingError(ValueError):
    pass


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_relative(value: str) -> Path:
    path = Path(value)
    if path.is_absolute() or ".." in path.parts or not path.parts:
        raise CadsyDrawingError(f"Unsafe source-relative path: {value!r}")
    return path


def _read_metadata(dataset_id: str = DATASET_ID, revision: str = DATASET_REVISION) -> list[dict[str, Any]]:
    try:
        from huggingface_hub import hf_hub_download
    except ImportError as exc:
        raise RuntimeError("Install huggingface_hub to fetch the pinned Cadsy source files.") from exc
    metadata_path = Path(hf_hub_download(
        repo_id=dataset_id, filename="metadata.jsonl", repo_type="dataset", revision=revision
    ))
    rows = []
    for line_number, line in enumerate(metadata_path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError as exc:
            raise CadsyDrawingError(f"metadata.jsonl line {line_number} is invalid JSON.") from exc
        rows.append(item)
    if len(rows) != 65:
        raise CadsyDrawingError(f"Expected 65 source CAD parts, found {len(rows)}.")
    part_ids = [str(item.get("part_id") or "") for item in rows]
    if any(not value for value in part_ids) or len(set(part_ids)) != 65:
        raise CadsyDrawingError("All 65 part IDs must be non-empty and unique.")
    return rows


def _split_part_ids(rows: list[dict[str, Any]]) -> dict[str, set[str]]:
    ordered = sorted(
        (str(row["part_id"]) for row in rows),
        key=lambda value: hashlib.sha256(value.encode("utf-8")).hexdigest(),
    )
    return {
        "train": set(ordered[:52]),
        "validation": set(ordered[52:58]),
        "test": set(ordered[58:]),
    }


def _download_source_file(relative_path: str, output_path: Path, revision: str = DATASET_REVISION) -> None:
    try:
        from huggingface_hub import hf_hub_download
    except ImportError as exc:
        raise RuntimeError("Install huggingface_hub to fetch Cadsy drawings.") from exc
    rel = _safe_relative(relative_path)
    cache_path = Path(hf_hub_download(
        repo_id=DATASET_ID, filename=rel.as_posix(), repo_type="dataset", revision=revision
    ))
    output_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(cache_path, output_path)


def _inspect_image(path: Path) -> tuple[int, int]:
    try:
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError("Pillow is required to verify mechanical drawings.") from exc
    with Image.open(path) as image:
        image.verify()
    with Image.open(path) as image:
        width, height = image.size
    if width < 1000 or height < 700:
        raise CadsyDrawingError(f"Drawing image is below expected sheet resolution: {path.name} ({width}x{height}).")
    return width, height


def _inspect_labels(path: Path) -> tuple[dict[str, int], list[dict[str, Any]]]:
    value = json.loads(path.read_text(encoding="utf-8"))
    annotations = value.get("annotations")
    if not isinstance(annotations, list) or not annotations:
        raise CadsyDrawingError(f"Drawing labels contain no annotations: {path.name}.")
    counts: Counter[str] = Counter()
    clean = []
    for annotation in annotations:
        if not isinstance(annotation, dict):
            raise CadsyDrawingError(f"Invalid annotation record in {path.name}.")
        kind = annotation.get("type")
        if kind not in ANNOTATION_TYPES:
            raise CadsyDrawingError(f"Unexpected annotation type {kind!r} in {path.name}.")
        box = annotation.get("box")
        if not isinstance(box, list) or len(box) != 4:
            raise CadsyDrawingError(f"Invalid annotation bounding box in {path.name}.")
        try:
            coords = [float(part) for part in box]
        except (TypeError, ValueError) as exc:
            raise CadsyDrawingError(f"Non-numeric annotation bounding box in {path.name}.") from exc
        if not all(0 <= coord <= 1 for coord in coords) or coords[2] < coords[0] or coords[3] < coords[1]:
            raise CadsyDrawingError(f"Annotation box must be normalized to [0,1] in {path.name}.")
        view = str(annotation.get("view") or "sheet")
        text = str(annotation.get("text") or "")
        counts[kind] += 1
        clean.append({"type": kind, "view": view, "text": text, "box": coords})
    return dict(counts), clean


def build_cadsy_drawing_pack(output_dir: Path) -> dict[str, Any]:
    output_dir = output_dir.resolve()
    manifest_path = output_dir / "manifest.json"
    if manifest_path.is_file():
        validate_cadsy_drawing_pack(output_dir)
        return {**json.loads(manifest_path.read_text(encoding="utf-8")), "already_prepared": True}

    rows = _read_metadata()
    split_by_part = _split_part_ids(rows)
    part_split = {part_id: split for split, ids in split_by_part.items() for part_id in ids}
    output_dir.mkdir(parents=True, exist_ok=True)
    records = []
    part_records = []
    for source in rows:
        part_id = str(source["part_id"])
        split = part_split[part_id]
        part_record = {
            "part_id": part_id,
            "source_row": int(source["source_row"]),
            "uuid": str(source["uuid"]),
            "split": split,
            "model_path": f"models/{split}/{part_id}.step",
            "model_sha256": "",
            "source_model_dataset_id": SOURCE_MODEL_DATASET_ID,
            "source_model_dataset_url": SOURCE_MODEL_DATASET_URL,
        }
        model_path = output_dir / part_record["model_path"]
        _download_source_file(str(source["model_step"]), model_path)
        if model_path.stat().st_size < 256:
            raise CadsyDrawingError(f"{part_id}: STEP model file is unexpectedly small.")
        part_record["model_sha256"] = sha256_file(model_path)
        part_records.append(part_record)

        for profile in PROFILES:
            image_rel = f"drawings/{split}/{part_id}_{profile}.png"
            labels_rel = f"labels/{split}/{part_id}_{profile}.json"
            source_image_key = f"{profile}_image"
            source_labels_key = f"{profile}_labels"
            _download_source_file(str(source[source_image_key]), output_dir / image_rel)
            _download_source_file(str(source[source_labels_key]), output_dir / labels_rel)
            width, height = _inspect_image(output_dir / image_rel)
            annotation_counts, annotations = _inspect_labels(output_dir / labels_rel)
            records.append({
                "record_id": f"cadsy-{part_id}-{profile}",
                "part_id": part_id,
                "source_row": int(source["source_row"]),
                "uuid": str(source["uuid"]),
                "split": split,
                "profile": profile,
                "drawing_path": image_rel,
                "drawing_sha256": sha256_file(output_dir / image_rel),
                "labels_path": labels_rel,
                "labels_sha256": sha256_file(output_dir / labels_rel),
                "paired_step_path": part_record["model_path"],
                "paired_step_sha256": part_record["model_sha256"],
                "image_width": width,
                "image_height": height,
                "annotation_count": len(annotations),
                "annotation_type_counts": annotation_counts,
                "annotations": annotations,
                "source_url": DATASET_URL,
                "source_revision": DATASET_REVISION,
                "license": LICENSE,
                "attribution": "Cadsy CAD Technical Drawings; generated from Autodesk Research Zero-to-CAD-100K part models.",
                "generated_parametric_reference": True,
                "native_execution_evidence": False,
                "counts_toward_native_trace_quota": False,
                "counts_toward_7600_operation_reference_quota": False,
            })

    manifest = {
        "schema_version": OUTPUT_SCHEMA,
        "status": "PASS",
        "dataset_id": DATASET_ID,
        "dataset_revision": DATASET_REVISION,
        "dataset_url": DATASET_URL,
        "source_model_dataset_id": SOURCE_MODEL_DATASET_ID,
        "source_model_dataset_url": SOURCE_MODEL_DATASET_URL,
        "license": LICENSE,
        "part_count": len(part_records),
        "record_count": len(records),
        "part_split_counts": {split: sum(item["split"] == split for item in part_records) for split in SPLITS},
        "drawing_split_counts": {split: sum(item["split"] == split for item in records) for split in SPLITS},
        "profile_counts": dict(Counter(item["profile"] for item in records)),
        "annotation_type_totals": dict(sum((Counter(item["annotation_type_counts"]) for item in records), Counter())),
        "unique_drawing_hashes": len({item["drawing_sha256"] for item in records}),
        "unique_step_hashes": len({item["model_sha256"] for item in part_records}),
        "split_group_isolation": True,
        "source_output_note": (
            "65 part STEP models, each paired with ASME-style and ISO-style generated technical drawing sheets. "
            "The source expressly labels these sheets as synthetic controlled-profile outputs; they are useful "
            "for learning annotation, projection, dimensions, callouts and datum/GD&T notation, not certified "
            "manufacturing drawings or a substitute for engineering review."
        ),
        "native_execution_evidence": False,
        "counts_toward_native_trace_quota": False,
        "counts_toward_7600_operation_reference_quota": False,
        "parts": part_records,
        "records": records,
    }
    canonical = json.dumps(manifest, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    manifest["manifest_sha256"] = hashlib.sha256(canonical).hexdigest()
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    validate_cadsy_drawing_pack(output_dir)
    return {**manifest, "already_prepared": False}


def validate_cadsy_drawing_pack(pack_dir: Path) -> dict[str, Any]:
    pack_dir = pack_dir.resolve()
    manifest_path = pack_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError("Cadsy mechanical drawing pack manifest is missing.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema_version") != OUTPUT_SCHEMA or manifest.get("status") != "PASS":
        raise CadsyDrawingError("Cadsy drawing manifest is not PASS.")
    unhashed = dict(manifest)
    digest = str(unhashed.pop("manifest_sha256", ""))
    expected = hashlib.sha256(json.dumps(unhashed, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()
    if digest != expected:
        raise CadsyDrawingError("Cadsy drawing manifest SHA-256 mismatch.")
    if manifest.get("dataset_id") != DATASET_ID or manifest.get("dataset_revision") != DATASET_REVISION or manifest.get("license") != LICENSE:
        raise CadsyDrawingError("Cadsy source revision or licence mismatch.")
    if manifest.get("native_execution_evidence") is not False or manifest.get("counts_toward_native_trace_quota") is not False:
        raise CadsyDrawingError("Cadsy reference material cannot claim native execution.")
    parts = manifest.get("parts") or []
    records = manifest.get("records") or []
    if len(parts) != 65 or manifest.get("part_count") != 65 or len(records) != 130 or manifest.get("record_count") != 130:
        raise CadsyDrawingError(f"Expected 65 paired STEP models and 130 drawings, got {len(parts)} and {len(records)}.")
    if manifest.get("part_split_counts") != {"train": 52, "validation": 6, "test": 7}:
        raise CadsyDrawingError("Part-family split counts must be 52/6/7.")
    if manifest.get("drawing_split_counts") != {"train": 104, "validation": 12, "test": 14}:
        raise CadsyDrawingError("Drawing split counts must be 104/12/14.")
    part_splits = {item["part_id"]: item["split"] for item in parts}
    if len(part_splits) != 65 or set(part_splits) != {item["part_id"] for item in parts}:
        raise CadsyDrawingError("Each STEP model needs one unique part ID.")
    drawing_pairs: dict[str, set[str]] = defaultdict(set)
    for item in records:
        if item.get("split") != part_splits.get(item.get("part_id")):
            raise CadsyDrawingError("A paired ASME/ISO drawing leaked across splits.")
        if item.get("profile") not in PROFILES:
            raise CadsyDrawingError("Unknown drawing projection profile.")
        drawing_pairs[str(item["part_id"])].add(str(item["profile"]))
        for path_key, hash_key in (("drawing_path", "drawing_sha256"), ("labels_path", "labels_sha256"), ("paired_step_path", "paired_step_sha256")):
            rel = _safe_relative(str(item.get(path_key) or ""))
            path = (pack_dir / rel).resolve()
            if pack_dir not in path.parents or not path.is_file():
                raise FileNotFoundError(f"Cadsy asset is missing: {rel}")
            if sha256_file(path) != item.get(hash_key):
                raise CadsyDrawingError(f"Cadsy asset hash mismatch: {rel}")
        if item.get("generated_parametric_reference") is not True or item.get("native_execution_evidence") is not False:
            raise CadsyDrawingError("Cadsy record provenance is invalid.")
        if item.get("counts_toward_7600_operation_reference_quota") is not False:
            raise CadsyDrawingError("Mechanical drawings cannot inflate the 7,600 native operation quota.")
    if set(drawing_pairs) != set(part_splits) or any(value != set(PROFILES) for value in drawing_pairs.values()):
        raise CadsyDrawingError("Each part must have both ASME and ISO drawing profiles.")
    for part in parts:
        rel = _safe_relative(str(part["model_path"]))
        model = (pack_dir / rel).resolve()
        if pack_dir not in model.parents or not model.is_file() or sha256_file(model) != part["model_sha256"]:
            raise CadsyDrawingError(f"Paired STEP model is missing or corrupt: {rel}")
    return {
        "status": "PASS",
        "part_count": len(parts),
        "drawing_count": len(records),
        "part_split_counts": manifest["part_split_counts"],
        "drawing_split_counts": manifest["drawing_split_counts"],
        "annotation_type_totals": manifest["annotation_type_totals"],
        "unique_drawing_hashes": manifest["unique_drawing_hashes"],
        "unique_step_hashes": manifest["unique_step_hashes"],
        "native_execution_evidence": False,
    }


def append_cadsy_drawing_examples(pack_dir: Path, sft_dir: Path) -> dict[str, Any]:
    pack_dir = pack_dir.resolve()
    sft_dir = sft_dir.resolve()
    validation = validate_cadsy_drawing_pack(pack_dir)
    manifest = json.loads((pack_dir / "manifest.json").read_text(encoding="utf-8"))
    augmentation_path = sft_dir / "cadsy_mechanical_augmentation_manifest.json"
    split_paths = {split: sft_dir / f"{split}.jsonl" for split in SPLITS}
    for path in split_paths.values():
        if not path.is_file():
            raise FileNotFoundError(f"Mechanical SFT split missing: {path}")
    pack_hash = manifest["manifest_sha256"]
    if augmentation_path.is_file():
        previous = json.loads(augmentation_path.read_text(encoding="utf-8"))
        if previous.get("cadsy_pack_manifest_sha256") != pack_hash:
            raise CadsyDrawingError("Cadsy drawing source pack changed after augmentation.")
        for split, path in split_paths.items():
            if sha256_file(path) != previous.get("combined_split_sha256", {}).get(split):
                raise CadsyDrawingError(f"{split}.jsonl changed after Cadsy augmentation.")
        return {**previous, "already_applied": True}

    appended = {split: [] for split in SPLITS}
    for item in manifest["records"]:
        digest = item["drawing_sha256"]
        relative_image = Path("assets") / f"cadsy_{digest}.png"
        image_target = sft_dir / relative_image
        image_target.parent.mkdir(parents=True, exist_ok=True)
        source_image = pack_dir / item["drawing_path"]
        if image_target.exists():
            if sha256_file(image_target) != digest:
                raise CadsyDrawingError(f"Cadsy image hash mismatch in SFT assets: {relative_image}")
        else:
            shutil.copyfile(source_image, image_target)

        relative_model = Path("paired_step_models") / f"{item['part_id']}.step"
        model_target = sft_dir / relative_model
        model_target.parent.mkdir(parents=True, exist_ok=True)
        source_model = pack_dir / item["paired_step_path"]
        if not model_target.exists():
            shutil.copyfile(source_model, model_target)
        elif sha256_file(model_target) != item["paired_step_sha256"]:
            raise CadsyDrawingError(f"Cadsy paired STEP model hash mismatch: {relative_model}")

        relative_labels = Path("cadsy_labels") / f"{item['record_id']}.json"
        labels_target = sft_dir / relative_labels
        labels_target.parent.mkdir(parents=True, exist_ok=True)
        source_labels = pack_dir / item["labels_path"]
        if not labels_target.exists():
            shutil.copyfile(source_labels, labels_target)
        elif sha256_file(labels_target) != item["labels_sha256"]:
            raise CadsyDrawingError(f"Cadsy label hash mismatch: {relative_labels}")

        annotations = item["annotations"]
        evidence_by_type = {
            kind: [annotation["text"] for annotation in annotations if annotation["type"] == kind and annotation["text"]]
            for kind in sorted(ANNOTATION_TYPES)
        }
        evidence_summary = {kind: values[:40] for kind, values in evidence_by_type.items() if values}
        for host in HOSTS:
            host_guidance = {
                "autocad": "Translate the source sheet into DWG geometry, layers, blocks, text, dimensions and leaders only after the active drawing units and style are confirmed. Preserve view alignment and annotation positions.",
                "revit": "Represent relevant equipment/parts as loaded FamilySymbols and FamilyInstances only where a suitable family exists; use native dimensions, detail components, views and sheets; do not model a manufacturing part as an architectural wall or generic mass.",
                "freecad": "Use PartDesign/Sketcher features for editable solids and TechDraw for aligned orthographic/section views; preserve the paired STEP as source geometry and validate shape and feature history.",
                "bimcraft": "Inspect the live project and MCP command catalogue. Use only supported native part/detail/component, view and sheet tools; do not assume an undocumented manufacturing-feature command.",
            }[host]
            user_text = {
                "task": "Interpret this mechanical technical drawing and its paired source STEP model; identify what is explicitly annotated and explain a host-appropriate reconstruction/verification strategy.",
                "part_id": item["part_id"],
                "drawing_profile": item["profile"],
                "paired_step_asset": relative_model.as_posix(),
                "source_annotations_by_type": evidence_summary,
                "annotation_source_note": "The annotation text and view names are source labels with normalized bounding boxes; check the visible sheet and treat labels as reference, not certified engineering facts.",
                "analysis_targets": [
                    "identify front, side, plan and isometric/auxiliary views actually present",
                    "read dimensions, callouts, tolerances, feature-control frames and datums without inventing missing values",
                    "distinguish title-block metadata from part dimensions",
                    "use the paired STEP model as reference geometry only where the host can import it",
                    "maintain one part identity across ASME and ISO drawings and avoid cross-split leakage",
                    "propose native operations only from the live host command/API catalogue",
                ],
                "source_url": item["source_url"],
                "source_license": LICENSE,
            }
            assistant_text = {
                "record_type": "cadsy_mechanical_drawing_interpretation_only",
                "part_id": item["part_id"],
                "drawing_profile": item["profile"],
                "source_annotations_by_type": evidence_summary,
                "annotation_count": item["annotation_count"],
                "paired_step_asset": relative_model.as_posix(),
                "native_host": host,
                "host_semantic_guidance": host_guidance,
                "verification_targets": [
                    "corresponding views describe one component",
                    "dimension and tolerance callouts agree across views",
                    "datum references and geometric-control frames remain associated with the correct feature",
                    "the reconstructed model remains consistent with the paired STEP geometry",
                    "orthographic/section drawing views and scale are checked",
                    "native document saved and reopened before claiming completion",
                ],
                "source_url": item["source_url"],
                "source_license": LICENSE,
                "native_execution_evidence": False,
            }
            appended[item["split"]].append({
                "record_id": f"cadsy-mechanical-{host}-{item['record_id']}",
                "split": item["split"],
                "split_group": f"cadsy-part:{item['part_id']}",
                "source_group_sha256": hashlib.sha256(item["part_id"].encode("utf-8")).hexdigest(),
                "application": host,
                "host_scope": [host],
                "domain": "mechanical",
                "scenario_family": f"mechanical_{item['profile']}_drawing_to_native",
                "curriculum_stage": "mechanical_geometry_and_assemblies",
                "phase": "operator_phase2",
                "record_type": "cadsy_mechanical_drawing_interpretation_only",
                "native_execution_evidence": False,
                "native_trace_record": False,
                "counts_toward_native_trace_quota": False,
                "counts_toward_7600_operation_reference_quota": False,
                "source_dataset": DATASET_ID,
                "source_revision": DATASET_REVISION,
                "source_license": LICENSE,
                "source_url": item["source_url"],
                "source_model_dataset_url": SOURCE_MODEL_DATASET_URL,
                "source_drawing_sha256": item["drawing_sha256"],
                "source_labels_sha256": item["labels_sha256"],
                "paired_step_sha256": item["paired_step_sha256"],
                "images": [relative_image.as_posix()],
                "paired_step_asset": relative_model.as_posix(),
                "labels_asset": relative_labels.as_posix(),
                "messages": [
                    {"role": "system", "content": (
                        f"You are NextAI, a precise {host} mechanical drawing interpreter and native CAD operator. "
                        "Distinguish source evidence from assumptions and do not claim a desktop operation has executed. "
                        + host_guidance
                    )},
                    {"role": "user", "content": [
                        {"type": "image"},
                        {"type": "text", "text": json.dumps(user_text, ensure_ascii=False, sort_keys=True)},
                    ]},
                    {"role": "assistant", "content": json.dumps(assistant_text, ensure_ascii=False, sort_keys=True)},
                ],
            })

    expected_counts = {"train": 416, "validation": 48, "test": 56}
    actual_counts = {split: len(appended[split]) for split in SPLITS}
    if actual_counts != expected_counts:
        raise CadsyDrawingError(f"Unexpected host-expanded Cadsy SFT counts: {actual_counts}.")
    combined_hashes, combined_counts = {}, {}
    for split, path in split_paths.items():
        lines = path.read_text(encoding="utf-8").rstrip("\n")
        existing_ids = {json.loads(line).get("record_id") for line in lines.splitlines() if line.strip()}
        if any(row["record_id"] in existing_ids for row in appended[split]):
            raise CadsyDrawingError("Cadsy record IDs already exist without a valid augmentation manifest.")
        serialised = "\n".join(json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in appended[split])
        path.write_text(lines + ("\n" if lines else "") + serialised + "\n", encoding="utf-8")
        combined_hashes[split] = sha256_file(path)
        combined_counts[split] = sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())

    result = {
        "schema_version": "nextai.cadsy-mechanical-augmentation.v1",
        "status": "PASS",
        "cadsy_pack_manifest_sha256": pack_hash,
        "drawing_records_added": actual_counts,
        "total_records_added": sum(actual_counts.values()),
        "source_drawing_count": validation["drawing_count"],
        "paired_step_model_count": validation["part_count"],
        "host_coverage": {host: {split: actual_counts[split] // len(HOSTS) for split in SPLITS} for host in HOSTS},
        "native_operation_training_records_added": 0,
        "native_execution_evidence": False,
        "combined_split_sha256": combined_hashes,
        "combined_split_record_counts": combined_counts,
    }
    (sft_dir / "cadsy_mechanical_augmentation_manifest.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--append-to-sft-dir", type=Path)
    parser.add_argument("--pack-dir", type=Path)
    args = parser.parse_args()
    if args.output_dir:
        result = build_cadsy_drawing_pack(args.output_dir)
    elif args.append_to_sft_dir and args.pack_dir:
        result = append_cadsy_drawing_examples(args.pack_dir, args.append_to_sft_dir)
    else:
        parser.error("Use --output-dir to build, or --append-to-sft-dir with --pack-dir to augment.")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
