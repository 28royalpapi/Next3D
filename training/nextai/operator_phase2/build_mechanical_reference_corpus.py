#!/usr/bin/env python3
"""Build an openly licensed mechanical drawing interpretation pack from Rokala VLM.

The upstream sheets are programmatically generated/parametric references based
on 17 base STEP assemblies. They are useful for mechanical drawing literacy and
model/assembly interpretation, not proof of production drawing authenticity or
native CAD execution.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
from pathlib import Path
from typing import Any

DATASET_ID = "Rokala/as9100d-asme-y145-vlm-dataset"
DATASET_REVISION = "aae6781d732c4d53383ed7e56213f61a5184e288"
DATASET_URL = f"https://huggingface.co/datasets/{DATASET_ID}"
LICENSE = "MIT"
SPLITS = ("train", "validation", "test")
STAGE = "mechanical_geometry_and_assemblies"
HOST_CYCLE = (
    ["autocad"] * 7 + ["revit"] * 7 + ["freecad"] * 3 + ["bimcraft"] * 3
)
SYSTEM_PROMPT = (
    "You are NextAI, a mechanical engineering drawing reader and native CAD operator. "
    "Interpret the supplied parametric mechanical drawing reference, but distinguish "
    "what the sheet explicitly shows from assumptions. Read its title block, unit system, "
    "orthographic and isometric views, sections, dimensions, datums, GD&T feature-control "
    "frames, tolerances, threads, surface finish, weld symbols, BOM, balloons and hole tables. "
    "Relate multiple drawing views to a single component or assembly. Preserve component "
    "identity and the stated coordinate datum when proposing a model feature sequence. "
    "Do not invent dimensions, tolerances, materials, fits, loads, or regulatory compliance. "
    "Treat values and answers in this source as reference annotations to be checked against "
    "the visible drawing and authoritative project standards, not as universally certified "
    "engineering instructions. The source uses programmatically generated drawing variants "
    "derived from 17 base STEP assembly families; do not describe them as original production "
    "drawings. This is drawing interpretation training only: no native application operation "
    "has been executed, and no CAD model has been created or saved."
)

def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()

def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()

def _image_bytes(image: Any) -> bytes:
    if image is None:
        raise ValueError("Mechanical drawing record has no decoded image.")
    try:
        from PIL import Image
        if not isinstance(image, Image.Image):
            raise ValueError(f"Expected a decoded PIL Image, received {type(image)!r}.")
        import io
        buffer = io.BytesIO()
        image.convert("RGB").save(buffer, format="PNG", optimize=False, compress_level=1)
        return buffer.getvalue()
    except ImportError as exc:
        raise RuntimeError("Pillow is required to export mechanical drawing images.") from exc

def _to_messages(row: dict[str, Any]) -> list[dict[str, Any]]:
    source_turns = row.get("conversations")
    if not isinstance(source_turns, list) or not source_turns:
        raise ValueError(f"Mechanical source record {row.get('id')} has no conversation turns.")
    messages: list[dict[str, Any]] = [{"role": "system", "content": SYSTEM_PROMPT}]
    image_attached = False
    for turn in source_turns:
        if not isinstance(turn, dict):
            raise ValueError(f"Mechanical source record {row.get('id')} has malformed turn.")
        speaker = str(turn.get("from") or "").strip().lower()
        text = str(turn.get("value") or "").strip()
        if speaker in {"human", "user"}:
            # The upstream <image> token denotes the attached drawing.
            contains_image_token = "<image>" in text
            text = text.replace("<image>", "").strip()
            content: Any = text
            if contains_image_token and not image_attached:
                content = [{"type": "image"}, {"type": "text", "text": text}]
                image_attached = True
            messages.append({"role": "user", "content": content})
        elif speaker in {"gpt", "assistant"}:
            messages.append({"role": "assistant", "content": text})
        else:
            raise ValueError(f"Unknown upstream conversation role {speaker!r} in {row.get('id')}.")
    if not image_attached:
        first_user = next((i for i, msg in enumerate(messages) if msg["role"] == "user"), None)
        if first_user is None:
            raise ValueError(f"Mechanical source record {row.get('id')} has no user prompt.")
        original = messages[first_user]["content"]
        messages[first_user]["content"] = [
            {"type": "image"},
            {"type": "text", "text": original if isinstance(original, str) else json.dumps(original)},
        ]
    return messages

def build_mechanical_pack(output_dir: Path) -> dict[str, Any]:
    try:
        from datasets import load_dataset
    except ImportError as exc:
        raise RuntimeError("Install 'datasets' before building the mechanical reference pack.") from exc

    output_dir = output_dir.resolve()
    manifest_path = output_dir / "manifest.json"
    if manifest_path.exists():
        existing = json.loads(manifest_path.read_text(encoding="utf-8"))
        validate_mechanical_pack(output_dir)
        return {**existing, "already_prepared": True}

    dataset = load_dataset(DATASET_ID, revision=DATASET_REVISION, trust_remote_code=False)
    output_dir.mkdir(parents=True, exist_ok=True)
    manifest: dict[str, Any] = {
        "schema_version": "nextai.mechanical-reference-pack.v1",
        "status": "PASS",
        "dataset_id": DATASET_ID,
        "dataset_revision": DATASET_REVISION,
        "dataset_url": DATASET_URL,
        "license": LICENSE,
        "source_description": (
            "MIT-licensed, programmatically generated/parametric drawing sheets and VLM "
            "conversations derived from 17 base STEP assembly families using Build123d/OpenCASCADE."
        ),
        "source_assembly_family_count": 17,
        "source_drawing_sheet_count": 267,
        "source_derived_crop_count": "510+",
        "native_execution_evidence": False,
        "counts_toward_native_trace_quota": False,
        "records": [],
        "split_counts": {},
    }
    seen_ids: set[str] = set()
    seen_assembly_splits: dict[str, str] = {}
    for split in SPLITS:
        if split not in dataset:
            raise ValueError(f"Mechanical source dataset is missing its {split!r} split.")
        record_count_for_split = 0
        for row_index, row in enumerate(dataset[split]):
            record_id = str(row.get("id") or "").strip()
            assembly_id = str(row.get("base_assembly_id") or "").strip()
            variant_id = str(row.get("variant_id") or "").strip()
            if not record_id or not assembly_id or not variant_id:
                raise ValueError(f"Mechanical {split} row {row_index} has missing source identity.")
            if record_id in seen_ids:
                raise ValueError(f"Duplicate mechanical source record ID: {record_id}")
            seen_ids.add(record_id)
            previous_split = seen_assembly_splits.get(assembly_id)
            if previous_split and previous_split != split:
                raise ValueError(f"Assembly-family leakage across splits for {assembly_id}.")
            seen_assembly_splits[assembly_id] = split
            image_bytes = _image_bytes(row.get("image"))
            image_hash = sha256_bytes(image_bytes)
            processed = row_index + 1
            if processed % 100 == 0 or processed == len(dataset[split]):
                print(
                    f"mechanical[{split}] processed {processed}/{len(dataset[split])} rows; "
                    f"unique_source_ids={len(seen_ids)}",
                    file=sys.stderr,
                    flush=True,
                )
            image_relative = Path("images") / split / f"{image_hash}.png"
            image_target = output_dir / image_relative
            image_target.parent.mkdir(parents=True, exist_ok=True)
            if image_target.exists():
                if sha256_file(image_target) != image_hash:
                    raise ValueError(f"Mechanical image hash mismatch at {image_relative}.")
            else:
                image_target.write_bytes(image_bytes)
            task_name = str(row.get("task") or "mechanical_drawing_interpretation")
            record = {
                "record_id": record_id,
                "split": split,
                "source_row_index": row_index,
                "base_assembly_id": assembly_id,
                "variant_id": variant_id,
                "task": task_name,
                "num_turns": int(row.get("num_turns") or 0),
                "unit_system": str(row.get("unit_system") or "not specified"),
                "template": str(row.get("template") or "not specified"),
                "image_path": image_relative.as_posix(),
                "image_sha256": image_hash,
                "image_width": int(getattr(row.get("image"), "width", 0) or 0),
                "image_height": int(getattr(row.get("image"), "height", 0) or 0),
                "source_url": DATASET_URL,
                "source_revision": DATASET_REVISION,
                "license": LICENSE,
                "attribution": "Rokala Krishna, AS9100 Rev D & ASME Y14.5-2018 Aerospace Machine Assembly Drawings VLM Dataset, 2026.",
                "generated_parametric_reference": True,
                "native_execution_evidence": False,
                "counts_toward_native_trace_quota": False,
            }
            manifest["records"].append(record)
            conversation_dir = output_dir / "conversations"
            conversation_dir.mkdir(parents=True, exist_ok=True)
            (conversation_dir / f"{record_id}.json").write_text(
                json.dumps({
                    "id": record_id,
                    "conversations": row.get("conversations") or [],
                }, ensure_ascii=False) + "\n",
                encoding="utf-8",
            )
            # Do not retain the decoded PIL image in an intermediate list.
            # Dataset rows are lazy-decoded, and retaining every row would keep
            # gigabytes of full-resolution images alive through the split.
            record_count_for_split += 1
        manifest["split_counts"][split] = record_count_for_split

    manifest["record_count"] = len(manifest["records"])
    manifest["unique_image_hashes"] = len({item["image_sha256"] for item in manifest["records"]})
    # Some source conversations legitimately reuse the same rendered drawing
    # within one split. Count those references, but never permit one image to
    # cross train/validation/test where it would leak visual content.
    manifest["duplicate_image_references"] = manifest["record_count"] - manifest["unique_image_hashes"]
    manifest["unique_assembly_families"] = len(seen_assembly_splits)
    manifest["native_operation_records_added"] = 0
    manifest["held_out_test_split_used_for_training"] = False
    unhashed = json.dumps(manifest, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    manifest["manifest_sha256"] = sha256_bytes(unhashed)
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    validate_mechanical_pack(output_dir)
    return {**manifest, "already_prepared": False}

def validate_mechanical_pack(pack_dir: Path) -> dict[str, Any]:
    manifest_path = pack_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError("Mechanical reference pack manifest is missing.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema_version") != "nextai.mechanical-reference-pack.v1" or manifest.get("status") != "PASS":
        raise ValueError("Mechanical reference pack manifest is not PASS.")
    if manifest.get("dataset_id") != DATASET_ID or manifest.get("dataset_revision") != DATASET_REVISION:
        raise ValueError("Mechanical source dataset/revision mismatch.")
    if manifest.get("license") != LICENSE or manifest.get("native_execution_evidence") is not False:
        raise ValueError("Mechanical reference licence/evidence-class mismatch.")
    records = manifest.get("records") or []
    counts = {split: sum(1 for item in records if item.get("split") == split) for split in SPLITS}
    if counts != {"train": 1342, "validation": 335, "test": 212}:
        raise ValueError(f"Mechanical source split counts are not the pinned 1,889-row set: {counts}.")
    image_hash_splits: dict[str, str] = {}
    ids: set[str] = set()
    assembly_splits: dict[str, str] = {}
    for item in records:
        if item.get("license") != LICENSE or item.get("native_execution_evidence") is not False:
            raise ValueError("Mechanical record has invalid licence or execution provenance.")
        if item.get("counts_toward_native_trace_quota") is not False:
            raise ValueError("Mechanical interpretation example was incorrectly counted as a native trace.")
        record_id = str(item.get("record_id") or "")
        if not record_id or record_id in ids:
            raise ValueError(f"Duplicate or missing mechanical record ID: {record_id!r}")
        ids.add(record_id)
        assembly = str(item.get("base_assembly_id") or "")
        split = str(item.get("split") or "")
        if split not in SPLITS:
            raise ValueError(f"Mechanical record has an invalid split: {split!r}")
        if assembly in assembly_splits and assembly_splits[assembly] != split:
            raise ValueError("Mechanical assembly-family leakage across data splits.")
        assembly_splits[assembly] = split
        digest = str(item.get("image_sha256") or "")
        if len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest.lower()):
            raise ValueError("Mechanical drawing image SHA-256 is invalid.")
        previous_split = image_hash_splits.get(digest)
        if previous_split is not None and previous_split != split:
            raise ValueError(
                "Mechanical identical drawing image appears across data splits; "
                "visual-content leakage is not allowed."
            )
        image_hash_splits[digest] = split
        image_path = (pack_dir / str(item.get("image_path") or "")).resolve()
        if pack_dir.resolve() not in image_path.parents or not image_path.is_file():
            raise FileNotFoundError(f"Mechanical drawing asset missing or outside pack: {item.get('image_path')}")
        if sha256_file(image_path) != digest:
            raise ValueError(f"Mechanical image SHA-256 mismatch: {item.get('image_path')}")
    unique_hash_count = len(image_hash_splits)
    declared_unique_hash_count = manifest.get("unique_image_hashes")
    if declared_unique_hash_count is not None and int(declared_unique_hash_count) != unique_hash_count:
        raise ValueError("Mechanical manifest unique-image count does not match the validated files.")
    duplicate_references = len(records) - unique_hash_count
    declared_duplicates = manifest.get("duplicate_image_references")
    if declared_duplicates is not None and int(declared_duplicates) != duplicate_references:
        raise ValueError("Mechanical manifest duplicate-image count does not match the validated records.")
    return {
        "status": "PASS",
        "record_count": len(records),
        "split_counts": counts,
        "unique_image_hashes": unique_hash_count,
        "duplicate_image_references": duplicate_references,
        "assembly_family_count": len(assembly_splits),
        "native_execution_evidence": False,
    }

def append_mechanical_examples(pack_dir: Path, sft_dir: Path) -> dict[str, Any]:
    pack_dir = pack_dir.resolve()
    sft_dir = sft_dir.resolve()
    summary = validate_mechanical_pack(pack_dir)
    manifest = json.loads((pack_dir / "manifest.json").read_text(encoding="utf-8"))
    augmentation_path = sft_dir / "mechanical_reference_augmentation_manifest.json"
    split_paths = {split: sft_dir / f"{split}.jsonl" for split in SPLITS}
    for path in split_paths.values():
        if not path.is_file():
            raise FileNotFoundError(f"Prepared SFT split missing: {path}")
    pack_hash = str(manifest.get("manifest_sha256") or "")
    if augmentation_path.exists():
        previous = json.loads(augmentation_path.read_text(encoding="utf-8"))
        if previous.get("mechanical_pack_manifest_sha256") != pack_hash:
            raise ValueError("Mechanical pack changed after augmentation; rebuild SFT before appending.")
        for split, path in split_paths.items():
            if sha256_file(path) != previous.get("combined_split_sha256", {}).get(split):
                raise ValueError(f"{split}.jsonl changed after mechanical augmentation.")
        return {**previous, "already_applied": True}

    import shutil as _shutil
    host_index = 0
    appended = {split: [] for split in SPLITS}
    for item in manifest["records"]:
        source_image = (pack_dir / item["image_path"]).resolve()
        digest = item["image_sha256"]
        target_relative = Path("assets") / f"{digest}.png"
        target_image = sft_dir / target_relative
        target_image.parent.mkdir(parents=True, exist_ok=True)
        if target_image.exists():
            if sha256_file(target_image) != digest:
                raise ValueError(f"SFT mechanical image hash mismatch: {target_relative}")
        else:
            _shutil.copyfile(source_image, target_image)
        host = HOST_CYCLE[host_index % len(HOST_CYCLE)]
        host_index += 1
        split = item["split"]
        messages = _load_source_messages(item, pack_dir)
        row = {
            "record_id": f"mechanical-reference-{item['record_id']}",
            "split": split,
            "split_group": f"mechanical-assembly:{item['base_assembly_id']}",
            "source_group_sha256": hashlib.sha256(item["base_assembly_id"].encode("utf-8")).hexdigest(),
            "application": host,
            "host_scope": [host],
            "domain": "mechanical",
            "scenario_family": "mechanical_assembly_to_native_cad" if "assembly" in item["task"] else "mechanical_detail_to_native_cad",
            "curriculum_stage": STAGE,
            "phase": "operator_phase2",
            "record_type": "mechanical_reference_interpretation_only",
            "native_execution_evidence": False,
            "native_trace_record": False,
            "counts_toward_native_trace_quota": False,
            "generated_parametric_reference": True,
            "source_dataset": DATASET_ID,
            "source_dataset_revision": DATASET_REVISION,
            "source_license": LICENSE,
            "source_assembly_family": item["base_assembly_id"],
            "source_variant_id": item["variant_id"],
            "source_task": item["task"],
            "unit_system": item["unit_system"],
            "images": [target_relative.as_posix()],
            "messages": messages,
        }
        appended[split].append(row)

    for split, path in split_paths.items():
        current = path.read_text(encoding="utf-8").rstrip("\n")
        serialized = "\n".join(json.dumps(item, ensure_ascii=False, separators=(",", ":")) for item in appended[split])
        path.write_text(current + ("\n" if current else "") + serialized + "\n", encoding="utf-8")

    result = {
        "schema_version": "nextai.mechanical-reference-augmentation.v1",
        "status": "PASS",
        "mechanical_pack_manifest_sha256": pack_hash,
        "mechanical_reference_examples_added": {split: len(appended[split]) for split in SPLITS},
        "total_mechanical_reference_examples_added": sum(len(rows) for rows in appended.values()),
        "native_operation_training_records_added": 0,
        "native_execution_evidence": False,
        "generated_parametric_reference": True,
        "source_license": LICENSE,
        "source_dataset_revision": DATASET_REVISION,
        "validation": summary,
        "combined_split_sha256": {split: sha256_file(path) for split, path in split_paths.items()},
    }
    augmentation_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return result

def _load_source_messages(item: dict[str, Any], pack_dir: Path) -> list[dict[str, Any]]:
    """Materialise source conversation metadata from its JSON sidecar."""
    sidecar = pack_dir / "conversations" / f"{item['record_id']}.json"
    if not sidecar.is_file():
        raise FileNotFoundError(f"Mechanical conversation sidecar missing: {sidecar.name}")
    source = json.loads(sidecar.read_text(encoding="utf-8"))
    return _to_messages(source)

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--append-to-sft-dir", type=Path)
    parser.add_argument("--pack-dir", type=Path)
    args = parser.parse_args()
    if args.output_dir:
        result = build_mechanical_pack(args.output_dir)
    elif args.append_to_sft_dir and args.pack_dir:
        result = append_mechanical_examples(args.pack_dir, args.append_to_sft_dir)
    else:
        parser.error("Specify --output-dir to build, or --append-to-sft-dir with --pack-dir to augment SFT.")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
