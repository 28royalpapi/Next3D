#!/usr/bin/env python3
"""Convert reviewed Phase 3 drawing-to-native-action plans into multimodal SFT rows.

The source corpus remains planning_supervision, never native execution evidence.
Images are copied byte-for-byte into the prepared package and remain hash-pinned.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path
from typing import Any

from validate_action_plan_dataset import validate_dataset

HERE = Path(__file__).resolve().parent
CURRICULUM_PATH = HERE.parent / "operator_phase2" / "operator_step_curriculum.v1.json"
OUTPUT_SCHEMA = "nextai.phase3.action-plan-sft.v1"
RECORD_SCHEMA = "nextai.phase3.action-plan-sft-record.v1"
HOSTS = ("autocad", "revit", "freecad", "bimcraft")
SPLITS = ("train", "validation", "test")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def build_prompt(record: dict[str, Any]) -> str:
    image = record["reference_image"]
    catalogue = record["host_capability_catalogue"]
    interpretation = record["interpretation"]
    return (
        "TASK: Interpret the supplied engineering drawing and produce a proposed, ordered "
        "native action plan for the specified application. This is planning supervision only: "
        "do not claim that any action has run, do not invent a native object ID or execution receipt, "
        "and do not use another application's tool IDs.\n\n"
        f"Host: {record['host']}\n"
        f"Application: {catalogue.get('application', 'not supplied')}\n"
        f"Application version: {catalogue.get('application_version', 'not supplied')}\n"
        f"Task family: {record['task_family']}\n"
        f"Drawing identity: {image.get('drawing_id', record.get('drawing_id', 'not supplied'))}\n"
        f"Sheet identity: {image.get('sheet_id', record.get('sheet_id', 'not supplied'))}\n"
        f"Discipline: {record.get('discipline', 'not supplied')}\n"
        f"Level: {record.get('level', 'not supplied')}\n"
        f"Drawing units/status: {interpretation.get('units')}\n\n"
        "Drawing-grounded interpretation (observations, dimension text and locations, topology, "
        "rooms/spaces, openings, annotations, confidence and known assumptions):\n"
        f"{json.dumps(interpretation, ensure_ascii=False, indent=2)}\n\n"
        "Phase 3 engineering principles to apply:\n"
        f"{json.dumps(record['principles_applied'], ensure_ascii=False, indent=2)}\n\n"
        "Host-native capability catalogue. Treat these IDs, schemas, parameter names, units, "
        "preconditions and limitations as the only approved tools for this host/version. "
        "Choose the appropriate tools and respect their constraints; do not invent operations:\n"
        f"{json.dumps(catalogue, ensure_ascii=False, indent=2)}\n\n"
        "Return a JSON object with keys: host, task_family, interpretation_summary, "
        "clarifications_required, assumptions, proposed_actions, and verification_plan. "
        "Each proposed action must use an exact tool_id from this host catalogue, have schema-valid "
        "arguments, explicit depends_on action IDs, expected_postconditions and verification_method. "
        "Do not put coordinate-dependent actions after an unresolved dimensional/topological ambiguity. "
        "When important information is missing, request clarification instead of guessing. "
        "Do not claim execution or persistence."
    )


def build_completion(record: dict[str, Any]) -> str:
    interpretation = record["interpretation"]
    payload = {
        "host": record["host"],
        "task_family": record["task_family"],
        "interpretation_summary": {
            "observations": interpretation.get("observations", []),
            "dimensions": interpretation.get("dimensions", []),
            "units": interpretation.get("units"),
            "confidence": interpretation.get("confidence"),
        },
        "clarifications_required": interpretation.get("unknowns", []),
        "assumptions": interpretation.get("assumptions", []),
        "proposed_actions": record["proposed_actions"],
        "verification_plan": record.get("verification_plan", [
            "Inspect planned object types and geometry using the host-native inspection capability.",
            "Verify dimensions, units, topology, hosted openings and level relationships against the drawing.",
            "Treat all checks as proposed verification steps, not completed execution evidence."
        ]),
        "execution_status": "NOT_EXECUTED_PLANNING_ONLY",
    }
    return json.dumps(payload, ensure_ascii=False, indent=2)


def prepare_dataset(source_root: Path, output_root: Path) -> dict[str, Any]:
    source_root = source_root.resolve()
    output_root = output_root.resolve()
    if (
        source_root == output_root
        or source_root in output_root.parents
        or output_root in source_root.parents
    ):
        raise ValueError("Source and output dataset directories must be disjoint; neither may contain the other.")
    if output_root.exists() and any(output_root.iterdir()):
        raise FileExistsError(f"Output directory must be empty: {output_root}")

    source_validation = validate_dataset(source_root)
    source_manifest_path = source_root / "dataset_manifest.json"
    source_manifest_sha = sha256_file(source_manifest_path)
    source_manifest = json.loads(source_manifest_path.read_text(encoding="utf-8"))
    curriculum = json.loads(CURRICULUM_PATH.read_text(encoding="utf-8"))
    scenario_map = curriculum.get("scenario_family_to_stage") or {}

    output_root.mkdir(parents=True, exist_ok=True)
    image_hashes: dict[str, str] = {}
    prepared_counts: dict[str, int] = {}
    prepared_host_counts = {split: {host: 0 for host in HOSTS} for split in SPLITS}
    artifact_info: dict[str, dict[str, Any]] = {}
    source_split_hashes: dict[str, str] = {}

    for split in SPLITS:
        source_file = source_root / f"{split}.jsonl"
        source_split_hashes[split] = sha256_file(source_file)
        out_file = output_root / f"{split}.jsonl"
        count = 0
        with source_file.open("r", encoding="utf-8") as source, out_file.open("w", encoding="utf-8") as target:
            for line_number, line in enumerate(source, 1):
                if not line.strip():
                    continue
                record = json.loads(line)
                validate_dataset_record_against_source(record, split, source_root)
                image = record["reference_image"]
                relative_image = Path(str(image["path"]))
                source_image = (source_root / relative_image).resolve()
                output_image = (output_root / relative_image).resolve()
                output_image.relative_to(output_root)
                output_image.parent.mkdir(parents=True, exist_ok=True)
                digest = str(image["sha256"]).lower()
                if digest not in image_hashes:
                    shutil.copy2(source_image, output_image)
                    if sha256_file(output_image) != digest:
                        raise ValueError(f"{record['record_id']}: copied image hash changed")
                    image_hashes[digest] = str(relative_image.as_posix())
                elif image_hashes[digest] != relative_image.as_posix():
                    # Preserve one canonical byte-identical copy per image hash.
                    canonical = output_root / image_hashes[digest]
                    if not canonical.is_file() or sha256_file(canonical) != digest:
                        raise ValueError(f"{record['record_id']}: canonical reference image copy is invalid")
                    relative_image = Path(image_hashes[digest])

                task_family = str(record["task_family"])
                stage = scenario_map.get(task_family)
                if stage not in curriculum.get("curriculum_stage_order", []):
                    raise ValueError(
                        f"{record['record_id']}: task_family {task_family!r} has no approved curriculum-stage mapping"
                    )
                prompt = build_prompt(record)
                completion = build_completion(record)
                image_ref = str(relative_image.as_posix())
                row = {
                    "schema_version": RECORD_SCHEMA,
                    "record_id": record["record_id"],
                    "phase": "operator_phase3_planning",
                    "split": split,
                    "split_group": digest,
                    "source_group_sha256": digest,
                    "domain": f"phase3_action_plan_{record['host']}_{task_family}",
                    "curriculum_stage": stage,
                    "host_scope": [record["host"]],
                    "images": [image_ref],
                    "messages": [
                        {
                            "role": "system",
                            "content": (
                                "You are NextAI, a careful CAD/BIM engineering operator planner. "
                                "Interpret drawing evidence, apply engineering principles, select only "
                                "the active host's supplied native tools, respect parameter schemas and "
                                "constraints, and ask for missing information. A proposed plan is not "
                                "an executed host action."
                            ),
                        },
                        {
                            "role": "user",
                            "content": [
                                {"type": "image"},
                                {"type": "text", "text": prompt},
                            ],
                        },
                        {"role": "assistant", "content": completion},
                    ],
                    "source_planning_record_id": record["record_id"],
                    "source_reference_image_sha256": digest,
                }
                target.write(canonical_json(row) + "\n")
                count += 1
                prepared_host_counts[split][record["host"]] += 1
        if count != source_validation["split_counts"][split]:
            raise ValueError(f"{split}: prepared {count} rows but source validator counted {source_validation['split_counts'][split]}")
        prepared_counts[split] = count
        artifact_info[split] = {
            "path": f"{split}.jsonl",
            "records": count,
            "sha256": sha256_file(out_file),
        }

    manifest = {
        "schema_version": OUTPUT_SCHEMA,
        "record_schema_version": RECORD_SCHEMA,
        "status": "PASS",
        "phase": "operator_phase3_planning",
        "source_evidence_class": "planning_supervision",
        "native_execution_claimed": False,
        "source_dataset_manifest_sha256": source_manifest_sha,
        "source_dataset_schema_version": source_manifest["schema_version"],
        "source_validation": source_validation,
        "source_split_sha256": source_split_hashes,
        "split_counts": prepared_counts,
        "host_split_counts": prepared_host_counts,
        "distinct_reference_image_count": len(image_hashes),
        "artifacts": artifact_info,
        "data_fingerprint": hashlib.sha256(
            "".join(artifact_info[split]["sha256"] for split in SPLITS).encode("ascii")
        ).hexdigest(),
        "training_rows_are_multimodal": True,
        "tool_catalogues_embedded_in_user_context": True,
        "native_execution_receipts_required_for_training": False,
        "native_connector_acceptance_remains_separate_release_gate": True,
    }
    manifest_path = output_root / "dataset_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    shutil.copy2(source_manifest_path, output_root / "source_planning_manifest.json")
    return manifest


def validate_dataset_record_against_source(record: dict[str, Any], split: str, root: Path) -> None:
    if record.get("split") != split:
        raise ValueError(f"{record.get('record_id')}: record split does not match {split}")
    image = record.get("reference_image") or {}
    path = (root / str(image.get("path") or "")).resolve()
    path.relative_to(root.resolve())
    if not path.is_file() or sha256_file(path) != image.get("sha256"):
        raise ValueError(f"{record.get('record_id')}: source image is missing or its hash changed")
    if not record.get("task_family"):
        raise ValueError(f"{record.get('record_id')}: task_family is required")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-data-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    result = prepare_dataset(args.source_data_dir, args.output_dir)
    print(json.dumps(result, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
