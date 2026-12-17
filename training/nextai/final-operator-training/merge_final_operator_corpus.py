#!/usr/bin/env python3
"""Merge the audited NextAI corpus with the final 3D-first operator course.

All image references are rewritten to stable absolute paths in the working
environment. Source split membership is preserved, and the original
native-trace coverage metadata is retained rather than fabricated.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

SPLITS = ("train", "validation", "test")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_rows(path: Path) -> list[dict[str, Any]]:
    rows = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError(f"{path}:{line_number} is not a JSON object.")
            rows.append(row)
    return rows


def normalize_images(row: dict[str, Any], source_root: Path) -> dict[str, Any]:
    normalized = dict(row)
    images = normalized.get("images") or []
    if not isinstance(images, list):
        raise ValueError(f"{row.get('record_id')}: images must be an array.")
    resolved = []
    for entry in images:
        image_path = Path(str(entry))
        if not image_path.is_absolute():
            image_path = source_root / image_path
        image_path = image_path.resolve()
        if not image_path.is_file():
            raise FileNotFoundError(
                f"Missing image for record {row.get('record_id')!r}: {image_path}"
            )
        resolved.append(str(image_path))
    normalized["images"] = resolved
    return normalized


def validate_disjoint(rows_by_split: dict[str, list[dict[str, Any]]]) -> None:
    identities: dict[str, str] = {}
    record_ids: dict[str, str] = {}
    for split, rows in rows_by_split.items():
        for row in rows:
            record_id = str(row.get("record_id") or "").strip()
            if not record_id:
                raise ValueError(f"{split} record is missing record_id.")
            prior = record_ids.get(record_id)
            if prior:
                raise ValueError(f"Duplicate record_id {record_id!r} across {prior}/{split}.")
            record_ids[record_id] = split
            for key in ("source_group_sha256", "split_group"):
                value = str(row.get(key) or "").strip()
                if not value:
                    continue
                identity = key + ":" + value
                prior_split = identities.setdefault(identity, split)
                if prior_split != split:
                    raise ValueError(
                        f"Split leakage for {key} {value!r}: {prior_split}/{split}."
                    )


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def merge(base_dir: Path, operator_dir: Path, output_dir: Path) -> dict[str, Any]:
    base_dir = base_dir.resolve()
    operator_dir = operator_dir.resolve()
    output_dir = output_dir.resolve()
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(f"Output directory must be empty: {output_dir}")
    if not (base_dir / "manifest.json").is_file():
        raise FileNotFoundError(f"Base audited corpus manifest missing: {base_dir}")
    if not (operator_dir / "manifest.json").is_file():
        raise FileNotFoundError(f"Final operator manifest missing: {operator_dir}")
    base_manifest = json.loads((base_dir / "manifest.json").read_text(encoding="utf-8"))
    operator_manifest = json.loads((operator_dir / "manifest.json").read_text(encoding="utf-8"))
    evidence_manifest_path = base_dir / "operator_evidence_manifest.json"
    evidence_manifest = (
        json.loads(evidence_manifest_path.read_text(encoding="utf-8"))
        if evidence_manifest_path.is_file()
        else {}
    )
    if not isinstance(evidence_manifest, dict):
        raise ValueError("operator_evidence_manifest.json must contain a JSON object.")
    if operator_manifest.get("status") != "PASS":
        raise ValueError("Final operator curriculum preflight must pass before merging.")
    if operator_manifest.get("evidence_level") != "L0_authored_learning_example":
        raise ValueError("Unexpected evidence level for authored operator course.")
    if operator_manifest.get("native_execution_claimed") is not False:
        raise ValueError("Authored lessons cannot claim native execution.")

    output_dir.mkdir(parents=True, exist_ok=True)
    rows_by_split: dict[str, list[dict[str, Any]]] = {}
    source_counts: dict[str, dict[str, int]] = {}
    added_counts: dict[str, int] = {}
    images_by_sha: dict[str, str] = {}

    for split in SPLITS:
        base_path = base_dir / f"{split}.jsonl"
        operator_path = operator_dir / f"{split}.jsonl"
        if not base_path.is_file() or not operator_path.is_file():
            raise FileNotFoundError(f"Both {split}.jsonl files are required.")
        base_rows = [
            normalize_images(row, base_dir)
            for row in read_rows(base_path)
        ]
        operator_rows = [
            normalize_images(row, operator_dir)
            for row in read_rows(operator_path)
        ]
        if not base_rows or not operator_rows:
            raise ValueError(f"{split} source split cannot be empty.")
        if any(row.get("split") != split for row in operator_rows):
            raise ValueError(f"Operator records have incorrect declared split in {split}.")
        # Put the newly held-out operator examples first in validation/test.
        # The runner's bounded evaluation sample can then measure the new 3D,
        # history and four-host skills instead of only older legacy records.
        rows = operator_rows + base_rows if split in {"validation", "test"} else base_rows + operator_rows
        rows_by_split[split] = rows
        source_counts[split] = {
            "base_records": len(base_rows),
            "final_operator_records": len(operator_rows),
            "combined_records": len(rows),
        }
        added_counts[split] = len(operator_rows)
        for row in rows:
            for image in row.get("images") or []:
                path = Path(image)
                digest = sha256(path)
                images_by_sha.setdefault(digest, str(path))

    validate_disjoint(rows_by_split)

    # Evidence receipts must point to actual training records and to hashed
    # artifacts physically present in the audited source corpus. Bare counts
    # or hashes without corresponding files are never admitted.
    base_train_rows = read_rows(base_dir / "train.jsonl")
    base_train_by_id = {
        str(row.get("record_id", "")).strip(): row
        for row in base_train_rows
        if str(row.get("record_id", "")).strip()
    }
    base_train_ids = set(base_train_by_id)
    evidence_by_record: dict[str, dict[str, Any]] = {}
    evidence_fields = (
        "workspace_observations_by_host",
        "tool_use_episodes_by_host",
        "native_execution_traces_by_host",
        "save_reopen_receipts_by_host",
    )
    evidence_artifacts_verified = bool(evidence_manifest)
    if evidence_manifest:
        for field in evidence_fields:
            per_host = evidence_manifest.get(field)
            if not isinstance(per_host, dict):
                raise ValueError(f"Evidence manifest field {field} must be a host-to-receipts object.")
            for host in ("autocad", "revit", "freecad", "bimcraft"):
                receipts = per_host.get(host)
                if not isinstance(receipts, list):
                    raise ValueError(f"Evidence manifest {field}.{host} must be a list.")
                for index, receipt_item in enumerate(receipts):
                    if not isinstance(receipt_item, dict):
                        raise ValueError(f"Evidence receipt {field}.{host}[{index}] must be an object.")
                    record_id = str(receipt_item.get("record_id", "")).strip()
                    if not record_id or record_id not in base_train_ids:
                        raise ValueError(
                            f"Evidence receipt {field}.{host}[{index}] does not reference a real base training record."
                        )
                    if str(receipt_item.get("application", "")).strip().lower() != host:
                        raise ValueError(
                            f"Evidence receipt {field}.{host}[{index}] application does not match its host bucket."
                        )
                    source_row = base_train_by_id[record_id]
                    row_host = str(
                        source_row.get("application")
                        or source_row.get("active_host")
                        or ""
                    ).strip().lower()
                    if row_host != host:
                        raise ValueError(
                            f"Evidence receipt {field}.{host}[{index}] points to a training row "
                            f"labelled {row_host or 'without an application'}, not {host}."
                        )
                    relative_artifact = str(receipt_item.get("artifact_path", "")).strip()
                    if not relative_artifact:
                        raise ValueError(f"Evidence receipt {field}.{host}[{index}] needs artifact_path.")
                    artifact_path = (base_dir / relative_artifact).resolve()
                    if not artifact_path.is_relative_to(base_dir) or not artifact_path.is_file():
                        raise ValueError(
                            f"Evidence artifact for {field}.{host}[{index}] is missing or escapes the audited corpus."
                        )
                    expected_digest = str(receipt_item.get("artifact_sha256", "")).lower()
                    if not expected_digest or sha256(artifact_path) != expected_digest:
                        raise ValueError(
                            f"Evidence artifact hash mismatch for {field}.{host}[{index}]."
                        )
                    entry = evidence_by_record.setdefault(
                        record_id,
                        {
                            "host_id": host,
                            "evidence_types": set(),
                            "artifact_sha256s": set(),
                        },
                    )
                    if entry["host_id"] != host:
                        raise ValueError(
                            f"Training record {record_id} is assigned to multiple native hosts."
                        )
                    evidence_kind = {
                        "workspace_observations_by_host": "workspace_observation",
                        "tool_use_episodes_by_host": "tool_use_episode",
                        "native_execution_traces_by_host": "native_execution_trace",
                        "save_reopen_receipts_by_host": "save_reopen_receipt",
                    }[field]
                    entry["evidence_types"].add(evidence_kind)
                    entry["artifact_sha256s"].add(expected_digest)
    else:
        evidence_manifest = {}

    # Tag only the real base-corpus training rows that have verified native
    # receipts. Authored L0 lessons remain untagged and cannot enter operator
    # replay sampling.
    for row in rows_by_split["train"]:
        record_id = str(row.get("record_id", "")).strip()
        evidence = evidence_by_record.get(record_id)
        if evidence is None:
            continue
        levels = set(evidence["evidence_types"])
        row["operator_training_evidence"] = {
            "host_id": evidence["host_id"],
            "workspace_observation": "workspace_observation" in levels,
            "tool_use_episode": "tool_use_episode" in levels,
            "native_execution_trace": "native_execution_trace" in levels,
            "save_reopen_receipt": "save_reopen_receipt" in levels,
            "evidence_types": sorted(levels),
            "verified_artifact_sha256s": sorted(evidence["artifact_sha256s"]),
        }

    # Do not silently add duplicate records or accidentally sample away the
    # independent held-out skill families.
    operator_record_ids = {
        row["record_id"]
        for rows in rows_by_split.values()
        for row in rows
        if str(row.get("record_id", "")).startswith("finalop-")
    }
    if len(operator_record_ids) != sum(added_counts.values()):
        raise ValueError("Final operator record IDs are not globally unique.")

    for split, rows in rows_by_split.items():
        write_jsonl(output_dir / f"{split}.jsonl", rows)

    manifest = dict(base_manifest)
    manifest["schema_version"] = "nextai-final-combined-corpus.v1"
    manifest["parent_manifest_sha256"] = sha256(base_dir / "manifest.json")
    manifest["final_operator_manifest_sha256"] = sha256(operator_dir / "manifest.json")
    manifest["final_operator_curriculum_version"] = operator_manifest.get("curriculum_version")
    manifest["source_record_counts"] = source_counts
    manifest["final_operator_records"] = added_counts
    manifest["records_by_split"] = {
        split: len(rows) for split, rows in rows_by_split.items()
    }
    manifest["total_records"] = sum(len(rows) for rows in rows_by_split.values())
    manifest["total_image_references"] = sum(
        len(row.get("images") or [])
        for rows in rows_by_split.values()
        for row in rows
    )
    manifest["unique_image_content_count"] = len(images_by_sha)
    manifest["native_execution_trace_records"] = base_manifest.get(
        "native_execution_trace_records", {}
    )
    manifest["operator_evidence_manifest_sha256"] = (
        sha256(evidence_manifest_path) if evidence_manifest_path.is_file() else None
    )
    manifest["operator_evidence_artifacts_verified"] = evidence_artifacts_verified
    manifest["host_versions"] = evidence_manifest.get("host_versions", {})
    manifest["workspace_observations_by_host"] = evidence_manifest.get("workspace_observations_by_host", {})
    manifest["tool_use_episodes_by_host"] = evidence_manifest.get("tool_use_episodes_by_host", {})
    manifest["native_execution_traces_by_host"] = evidence_manifest.get("native_execution_traces_by_host", {})
    manifest["save_reopen_receipts_by_host"] = evidence_manifest.get("save_reopen_receipts_by_host", {})
    manifest["host_training_weights"] = evidence_manifest.get("host_training_weights", {})
    manifest["operator_training_evidence_records_by_host"] = {
        host: {
            "distinct_training_records": sum(
                1 for item in evidence_by_record.values() if item["host_id"] == host
            ),
            "successful_native_execution_records": sum(
                1 for item in evidence_by_record.values()
                if item["host_id"] == host
                and "native_execution_trace" in item["evidence_types"]
            ),
        }
        for host in ("autocad", "revit", "freecad", "bimcraft")
    }
    evidence_split_integrity = evidence_manifest.get("split_integrity", {})
    if not isinstance(evidence_split_integrity, dict):
        evidence_split_integrity = {}
    manifest["split_integrity"] = (
        evidence_split_integrity
        if evidence_manifest
        else base_manifest.get("split_integrity", {})
    )
    manifest["native_execution_traces_retained_outside_public_sampling_caps"] = (
        base_manifest.get("native_execution_traces_retained_outside_public_sampling_caps") is True
    )
    manifest["final_operator_additions_are_l0_only"] = True
    manifest["four_host_operator_training_claimed_as_native_execution"] = False
    manifest["merge_integrity"] = {
        "record_id_duplicates": 0,
        "cross_split_source_group_leakage": 0,
        "cross_split_split_group_leakage": 0,
        "test_used_for_training": False,
        "validation_used_for_gradient_updates": False,
    }
    manifest["source_lineage"] = {
        "base_corpus_directory": str(base_dir),
        "final_operator_corpus_directory": str(operator_dir),
        "images_resolved_to_absolute_paths": True,
        "source_splits_preserved": True,
    }
    manifest["merged_files"] = {}
    for split in SPLITS:
        path = output_dir / f"{split}.jsonl"
        manifest["merged_files"][path.name] = {
            "bytes": path.stat().st_size,
            "sha256": sha256(path),
        }
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    receipt = {
        "status": "PASS",
        "base_records": sum(x["base_records"] for x in source_counts.values()),
        "final_operator_records": sum(added_counts.values()),
        "combined_records": manifest["total_records"],
        "operator_records_by_split": added_counts,
        "combined_records_by_split": manifest["records_by_split"],
        "total_image_references": manifest["total_image_references"],
        "unique_image_contents": len(images_by_sha),
        "native_trace_coverage_retained_from_base_only": True,
        "new_native_execution_traces_claimed": 0,
        "manifest_sha256": sha256(output_dir / "manifest.json"),
        "training_split_sha256": manifest["merged_files"]["train.jsonl"]["sha256"],
        "validation_split_sha256": manifest["merged_files"]["validation.jsonl"]["sha256"],
        "test_split_sha256": manifest["merged_files"]["test.jsonl"]["sha256"],
    }
    (output_dir / "merge_receipt.json").write_text(
        json.dumps(receipt, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return receipt


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-dir", required=True, type=Path)
    parser.add_argument("--operator-dir", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(merge(args.base_dir, args.operator_dir, args.output_dir), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
