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
import shutil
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


def merge_native_operator_trace_corpus(
    base_dir: Path,
    trace_dir: Path,
    output_dir: Path,
) -> dict[str, Any]:
    """Join a separately exported native-trace Kaggle dataset to the audited base corpus.

    The native trace dataset remains a separate, user-reviewed private upload.
    This function verifies its inventory, train rows, record-linked evidence
    receipts and artifact hashes before making an enriched working corpus.
    Validation/test rows are preserved from the audited base corpus only.
    """
    from operator_training_gate import EXPECTED_HOST_VERSIONS, TARGET_HOST_WEIGHTS

    base_dir = base_dir.resolve()
    trace_dir = trace_dir.resolve()
    output_dir = output_dir.resolve()
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(f"Native-trace merge output directory must be empty: {output_dir}")
    for required in ("manifest.json", "corpus_audit.json", "train.jsonl", "validation.jsonl", "test.jsonl"):
        if not (base_dir / required).is_file():
            raise FileNotFoundError(f"Audited base corpus is missing {required}: {base_dir}")
    for required in ("manifest.json", "operator_evidence_manifest.json", "train.jsonl"):
        if not (trace_dir / required).is_file():
            raise FileNotFoundError(f"Native trace dataset is missing {required}: {trace_dir}")

    base_manifest = json.loads((base_dir / "manifest.json").read_text(encoding="utf-8"))
    base_audit = json.loads((base_dir / "corpus_audit.json").read_text(encoding="utf-8"))
    trace_manifest_path = trace_dir / "manifest.json"
    trace_manifest = json.loads(trace_manifest_path.read_text(encoding="utf-8"))
    evidence_path = trace_dir / "operator_evidence_manifest.json"
    evidence_manifest = json.loads(evidence_path.read_text(encoding="utf-8"))

    if base_audit.get("status") != "PASS":
        raise ValueError("The original engineering corpus audit must pass before native traces are merged.")
    if trace_manifest.get("status") != "PASS" or trace_manifest.get("evidence_level") != "L2_native_execution_trace":
        raise ValueError("The separate native trace dataset must carry a PASS L2 native-execution manifest.")
    if trace_manifest.get("source_type") != "native_host_capture" or trace_manifest.get("synthetic") is not False:
        raise ValueError("Only genuine non-synthetic native host captures can be merged.")
    if evidence_manifest.get("schema_version") != "nextai-operator-evidence-bundle.v1":
        raise ValueError("Unsupported native operator evidence manifest schema.")

    trace_weights = evidence_manifest.get("host_training_weights")
    if not isinstance(trace_weights, Mapping) or any(
        abs(float(trace_weights.get(host, 0.0)) - float(TARGET_HOST_WEIGHTS[host])) > 1e-8
        for host in EXPECTED_HOST_VERSIONS
    ):
        raise ValueError("Native trace dataset weights do not match the committed 45/40/7.5/7.5 profile.")

    trace_versions = evidence_manifest.get("host_versions")
    if not isinstance(trace_versions, Mapping):
        raise ValueError("Native evidence manifest has no host_versions object.")
    for host, expected_version in EXPECTED_HOST_VERSIONS.items():
        value = trace_versions.get(host)
        actual = value.get("version") if isinstance(value, Mapping) else value
        if str(actual or "").strip() != expected_version:
            raise ValueError(f"Native trace version mismatch for {host}: expected {expected_version}.")

    # Verify the exported dataset inventory before trusting a single record.
    inventory = trace_manifest.get("files")
    if not isinstance(inventory, list) or not inventory:
        raise ValueError("Native trace dataset must include a file inventory.")
    inventory_by_path: dict[str, Mapping[str, Any]] = {}
    for item in inventory:
        if not isinstance(item, Mapping):
            raise ValueError("Native trace manifest contains a malformed file inventory entry.")
        relative = str(item.get("path") or "").strip()
        relative_path = Path(relative)
        if not relative or relative_path.is_absolute() or ".." in relative_path.parts:
            raise ValueError(f"Unsafe native trace inventory path: {relative!r}")
        artifact = (trace_dir / relative_path).resolve()
        if not artifact.is_relative_to(trace_dir) or not artifact.is_file():
            raise FileNotFoundError(f"Native trace inventory file is missing or escapes its dataset: {relative}")
        if int(item.get("bytes", -1)) != artifact.stat().st_size:
            raise ValueError(f"Native trace inventory size mismatch: {relative}")
        digest = str(item.get("sha256") or "").lower()
        if not digest or sha256(artifact) != digest:
            raise ValueError(f"Native trace inventory SHA-256 mismatch: {relative}")
        if relative in inventory_by_path:
            raise ValueError(f"Duplicate native trace inventory path: {relative}")
        inventory_by_path[relative] = item
    for required in ("train.jsonl", "operator_evidence_manifest.json"):
        if required not in inventory_by_path:
            raise ValueError(f"Native trace inventory does not cover {required}.")

    evidence_fields = (
        "workspace_observations_by_host",
        "tool_use_episodes_by_host",
        "native_execution_traces_by_host",
        "save_reopen_receipts_by_host",
    )
    for field in evidence_fields:
        per_host = evidence_manifest.get(field)
        if not isinstance(per_host, Mapping):
            raise ValueError(f"Native evidence field {field} must be a host-to-receipts object.")
        for host in EXPECTED_HOST_VERSIONS:
            if not isinstance(per_host.get(host), list):
                raise ValueError(f"Native evidence field {field}.{host} must be a receipt list.")

    rows = read_rows(trace_dir / "train.jsonl")
    if not rows:
        raise ValueError("Native trace dataset contains no training rows.")
    trace_rows_by_id: dict[str, dict[str, Any]] = {}
    normalized_trace_rows: list[dict[str, Any]] = []
    for source_row in rows:
        row = normalize_images(source_row, trace_dir)
        record_id = str(row.get("record_id") or "").strip()
        host = str(row.get("application") or "").strip().lower()
        evidence = row.get("operator_training_evidence")
        if not record_id or record_id in trace_rows_by_id:
            raise ValueError(f"Native trace dataset has a missing or duplicate record ID: {record_id!r}")
        if host not in EXPECTED_HOST_VERSIONS:
            raise ValueError(f"Native trace row {record_id} has an unsupported application: {host!r}")
        if row.get("split") != "train" or row.get("application_version") != EXPECTED_HOST_VERSIONS[host]:
            raise ValueError(f"Native trace row {record_id} has an invalid split or application version.")
        if row.get("source_type") != "native_host_capture" or row.get("synthetic") is not False:
            raise ValueError(f"Native trace row {record_id} is not genuine host-captured evidence.")
        if not isinstance(evidence, Mapping) or evidence.get("host_id") != host:
            raise ValueError(f"Native trace row {record_id} is missing host-matched operator evidence.")
        for flag in ("workspace_observation", "tool_use_episode", "native_execution_trace"):
            if evidence.get(flag) is not True:
                raise ValueError(f"Native trace row {record_id} is missing {flag}.")
        project_hash = str(row.get("source_group_sha256") or "").strip()
        if not project_hash or project_hash != str(row.get("split_group") or "").strip():
            raise ValueError(f"Native trace row {record_id} has missing or inconsistent project/skill lineage.")
        if not re.fullmatch(r"[0-9a-f]{64}", project_hash):
            raise ValueError(f"Native trace row {record_id} source_group_sha256 must be lowercase SHA-256.")
            raise ValueError(f"Native trace row {record_id} is missing project/skill split lineage.")
        trace_rows_by_id[record_id] = row
        normalized_trace_rows.append(row)

    # Every exported record must have all three L2 receipts on that same row.
    required_receipt_ids: dict[str, set[str]] = {
        field: set()
        for field in evidence_fields
    }
    artifact_references: dict[str, str] = {}
    for field in evidence_fields:
        for host in EXPECTED_HOST_VERSIONS:
            for index, receipt in enumerate(evidence_manifest[field][host]):
                if not isinstance(receipt, Mapping):
                    raise ValueError(f"Malformed native receipt {field}.{host}[{index}].")
                record_id = str(receipt.get("record_id") or "").strip()
                row = trace_rows_by_id.get(record_id)
                if row is None:
                    raise ValueError(f"Native evidence receipt {field}.{host}[{index}] references no training record.")
                if str(receipt.get("application") or "").lower() != host or row.get("application") != host:
                    raise ValueError(f"Native evidence receipt {field}.{host}[{index}] has a host mismatch.")
                if receipt.get("application_version") != EXPECTED_HOST_VERSIONS[host] or row.get("application_version") != EXPECTED_HOST_VERSIONS[host]:
                    raise ValueError(f"Native evidence receipt {field}.{host}[{index}] has a version mismatch.")
                if receipt.get("split") != "train" or receipt.get("source_type") != "native_host_capture" or receipt.get("synthetic") is not False:
                    raise ValueError(f"Native evidence receipt {field}.{host}[{index}] has invalid provenance.")
                row_project_hash = str(row.get("source_group_sha256") or "").strip()
                if receipt.get("project_id_hash") != row_project_hash:
                    raise ValueError(
                        f"Native evidence receipt {field}.{host}[{index}] project hash does not match its training row."
                    )
                relative = str(receipt.get("artifact_path") or "").strip()
                relative_path = Path(relative)
                if not relative or relative_path.is_absolute() or ".." in relative_path.parts:
                    raise ValueError(f"Unsafe native evidence artifact path: {relative!r}")
                artifact = (trace_dir / relative_path).resolve()
                if not artifact.is_relative_to(trace_dir) or not artifact.is_file():
                    raise FileNotFoundError(f"Native evidence artifact is missing: {relative}")
                expected = str(receipt.get("artifact_sha256") or "").lower()
                if not expected or sha256(artifact) != expected:
                    raise ValueError(f"Native evidence artifact hash mismatch: {relative}")
                if relative not in inventory_by_path:
                    raise ValueError(f"Native evidence artifact is not included in the dataset inventory: {relative}")
                required_receipt_ids[field].add(record_id)
                artifact_references[relative] = expected

    native_record_ids = set(trace_rows_by_id)
    for field in evidence_fields[:3]:
        if required_receipt_ids[field] != native_record_ids:
            missing = len(native_record_ids - required_receipt_ids[field])
            extra = len(required_receipt_ids[field] - native_record_ids)
            raise ValueError(
                f"Every native trace needs matching workspace, tool-use and execution receipts; "
                f"{field} missing={missing}, unknown={extra}."
            )
    if required_receipt_ids["save_reopen_receipts_by_host"] - native_record_ids:
        raise ValueError("A save/reopen receipt references a record outside the native trace dataset.")

    base_rows_by_split = {
        split: [
            normalize_images(row, base_dir)
            for row in read_rows(base_dir / f"{split}.jsonl")
        ]
        for split in SPLITS
    }
    base_ids = {
        str(row.get("record_id") or "").strip()
        for split_rows in base_rows_by_split.values()
        for row in split_rows
    }
    overlap = base_ids.intersection(native_record_ids)
    if overlap:
        raise ValueError("Native trace records duplicate existing corpus IDs: " + ", ".join(sorted(overlap)[:10]))
    base_rows_by_split["train"].extend(normalized_trace_rows)
    validate_disjoint(base_rows_by_split)

    output_dir.mkdir(parents=True, exist_ok=True)
    for relative, expected in artifact_references.items():
        source = (trace_dir / relative).resolve()
        destination = (output_dir / relative).resolve()
        if not destination.is_relative_to(output_dir):
            raise ValueError(f"Native artifact destination escapes the merged corpus: {relative}")
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        if sha256(destination) != expected:
            raise ValueError(f"Copied native evidence artifact failed SHA-256 verification: {relative}")

    shutil.copy2(evidence_path, output_dir / "operator_evidence_manifest.json")
    for split, split_rows in base_rows_by_split.items():
        write_jsonl(output_dir / f"{split}.jsonl", split_rows)

    enriched_manifest = dict(base_manifest)
    enriched_manifest["schema_version"] = "nextai-audited-plus-native-operator-corpus.v1"
    enriched_manifest["source_native_trace_manifest_sha256"] = sha256(trace_manifest_path)
    enriched_manifest["source_operator_evidence_manifest_sha256"] = sha256(evidence_path)
    enriched_manifest["native_operator_trace_bundle_sha256"] = sha256(trace_manifest_path)
    enriched_manifest["native_operator_trace_records"] = len(normalized_trace_rows)
    enriched_manifest["native_operator_trace_records_by_host"] = {
        host: sum(1 for row in normalized_trace_rows if row["application"] == host)
        for host in EXPECTED_HOST_VERSIONS
    }
    enriched_manifest["records_by_split"] = {
        split: len(split_rows) for split, split_rows in base_rows_by_split.items()
    }
    enriched_manifest["total_records"] = sum(enriched_manifest["records_by_split"].values())
    enriched_manifest["host_versions"] = evidence_manifest["host_versions"]
    enriched_manifest["workspace_observations_by_host"] = evidence_manifest["workspace_observations_by_host"]
    enriched_manifest["tool_use_episodes_by_host"] = evidence_manifest["tool_use_episodes_by_host"]
    enriched_manifest["native_execution_traces_by_host"] = evidence_manifest["native_execution_traces_by_host"]
    enriched_manifest["save_reopen_receipts_by_host"] = evidence_manifest["save_reopen_receipts_by_host"]
    enriched_manifest["host_training_weights"] = evidence_manifest["host_training_weights"]
    enriched_manifest["split_integrity"] = evidence_manifest.get("split_integrity", {})
    enriched_manifest["operator_evidence_artifacts_verified"] = True
    enriched_manifest["operator_training_evidence_records_by_host"] = {
        host: {
            "distinct_training_records": sum(1 for row in normalized_trace_rows if row["application"] == host),
            "successful_native_execution_records": sum(
                1 for row in normalized_trace_rows
                if row["application"] == host and row["operator_training_evidence"].get("native_execution_trace") is True
            ),
        }
        for host in EXPECTED_HOST_VERSIONS
    }
    enriched_manifest["merged_files"] = {}
    for split in SPLITS:
        file_path = output_dir / f"{split}.jsonl"
        enriched_manifest["merged_files"][file_path.name] = {
            "bytes": file_path.stat().st_size,
            "sha256": sha256(file_path),
        }
    (output_dir / "manifest.json").write_text(
        json.dumps(enriched_manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    audit = {
        "schema_version": "nextai-enriched-native-operator-audit.v1",
        "status": "PASS",
        "base_corpus_audit_sha256": sha256(base_dir / "corpus_audit.json"),
        "native_trace_manifest_sha256": sha256(trace_manifest_path),
        "native_trace_evidence_manifest_sha256": sha256(evidence_path),
        "native_trace_records": len(normalized_trace_rows),
        "native_trace_records_by_host": enriched_manifest["native_operator_trace_records_by_host"],
        "split_integrity": "PASS",
        "evidence_artifacts_hashed_and_copied": len(artifact_references),
    }
    (output_dir / "corpus_audit.json").write_text(
        json.dumps(audit, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return {
        "status": "PASS",
        "native_trace_records": len(normalized_trace_rows),
        "native_trace_records_by_host": enriched_manifest["native_operator_trace_records_by_host"],
        "records_by_split": {split: len(rows) for split, rows in base_rows_by_split.items()},
        "verified_artifacts": len(artifact_references),
        "manifest_sha256": sha256(output_dir / "manifest.json"),
        "evidence_manifest_sha256": sha256(output_dir / "operator_evidence_manifest.json"),
    }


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
    if operator_manifest.get("evidence_level") not in {"L0_authored_learning_example", "L0_and_L1_authored_curriculum"}:
        raise ValueError("Unexpected evidence level for authored operator course.")
    if operator_manifest.get("native_execution_claimed") is not False:
        raise ValueError("Authored L0/L1 curricula cannot claim native execution.")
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
        str(row.get("record_id") or "").strip()
        for split in SPLITS
        for row in read_rows(operator_dir / f"{split}.jsonl")
        if str(row.get("record_id") or "").strip()
    }
    if len(operator_record_ids) != sum(added_counts.values()):
        raise ValueError("Final authored operator record IDs are not globally unique.")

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
    manifest["final_operator_additions_are_l0_only"] = operator_manifest.get("evidence_level") == "L0_authored_learning_example"
    manifest["final_operator_evidence_level"] = operator_manifest.get("evidence_level")
    manifest["final_operator_evidence_level_counts"] = operator_manifest.get("evidence_level_counts", {"L0_authored_learning_example": added_counts})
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
