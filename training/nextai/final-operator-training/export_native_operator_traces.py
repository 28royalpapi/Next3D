#!/usr/bin/env python3
"""Export opt-in local AutoCAD, Revit, FreeCAD and BIMCraft native operator captures as a private Kaggle dataset.

This tool accepts only successful L2 traces produced by NextAI's native host
recorder. It never synthesizes traces, screenshots, tool results or save/reopen
receipts. The dataset remains local until a user explicitly uploads it.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
from pathlib import Path
from typing import Any, Mapping

PROFILE_PATH = Path(__file__).with_name("operator_training_profile.json")
PROFILE = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
HOST_VERSIONS = {
    "autocad": "2025",
    "revit": "2025",
    "freecad": "26.3",
    "bimcraft": "0.12",
}
EVIDENCE_FIELDS = (
    "workspace_observations_by_host",
    "tool_use_episodes_by_host",
    "native_execution_traces_by_host",
    "save_reopen_receipts_by_host",
)


class TraceExportError(ValueError):
    """A native trace is incomplete, inconsistent, or not genuine evidence."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise TraceExportError(f"Could not read valid JSON from {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise TraceExportError(f"Expected a JSON object in {path}.")
    return value


def _safe_child(root: Path, relative: str) -> Path:
    candidate = (root / relative).resolve()
    if not candidate.is_relative_to(root.resolve()):
        raise TraceExportError(f"Path escapes the capture directory: {relative}")
    return candidate


def _copy_images(
    trace_dir: Path,
    row: dict[str, Any],
    export_root: Path,
    host: str,
    record_id: str,
) -> list[str]:
    images = row.get("images") or []
    if not isinstance(images, list):
        raise TraceExportError(f"{record_id}: images must be an array.")
    output: list[str] = []
    for index, item in enumerate(images):
        if not isinstance(item, str) or not item.strip():
            raise TraceExportError(f"{record_id}: image path must be a non-empty string.")
        source = _safe_child(trace_dir, item)
        if not source.is_file():
            raise TraceExportError(f"{record_id}: captured viewport image is missing: {item}")
        if source.suffix.lower() not in {".png", ".jpg", ".jpeg"}:
            raise TraceExportError(f"{record_id}: unsupported viewport image type: {source.suffix}")
        relative = Path("images") / host / f"{record_id}-{index}{source.suffix.lower()}"
        destination = export_root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        output.append(relative.as_posix())
    if not output:
        raise TraceExportError(
            f"{record_id}: no genuine viewport image was captured. "
            "The operator training set requires visual workspace evidence."
        )
    return output


def _common_receipt(
    evidence: Mapping[str, Any],
    *,
    record_id: str,
    host: str,
    version: str,
    artifact_path: str,
    artifact_sha: str,
    evidence_suffix: str,
) -> dict[str, Any]:
    for key, expected in (
        ("record_id", record_id),
        ("application", host),
        ("application_version", version),
        ("project_id_hash", evidence.get("project_id_hash")),
        ("split", "train"),
        ("source_type", "native_host_capture"),
        ("synthetic", False),
    ):
        if evidence.get(key) != expected:
            raise TraceExportError(
                f"{record_id}: evidence.{key} does not match the native capture."
            )
    project_hash = str(evidence.get("project_id_hash") or "")
    if len(project_hash) != 64 or any(ch not in "0123456789abcdef" for ch in project_hash):
        raise TraceExportError(f"{record_id}: project_id_hash must be a lowercase SHA-256.")
    return {
        "evidence_id": f"{record_id}-{evidence_suffix}",
        "record_id": record_id,
        "artifact_path": artifact_path,
        "artifact_sha256": artifact_sha,
        "project_id_hash": project_hash,
        "application": host,
        "application_version": version,
        "split": "train",
        "source_type": "native_host_capture",
        "synthetic": False,
    }


def _iter_trace_directories(capture_root: Path):
    for host in ("autocad", "revit", "freecad", "bimcraft"):
        host_root = capture_root / host
        if not host_root.is_dir():
            continue
        for trace_dir in sorted(path for path in host_root.iterdir() if path.is_dir()):
            yield host, trace_dir


def export_native_operator_traces(capture_root: Path, output_dir: Path) -> dict[str, Any]:
    capture_root = capture_root.resolve()
    output_dir = output_dir.resolve()
    if not capture_root.is_dir():
        raise TraceExportError(f"Capture root does not exist: {capture_root}")
    if output_dir.exists() and any(output_dir.iterdir()):
        raise TraceExportError(f"Output directory must be empty: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)

    rows_by_host: dict[str, list[dict[str, Any]]] = {host: [] for host in HOST_VERSIONS}
    evidence_manifest: dict[str, Any] = {
        "schema_version": "nextai-operator-evidence-bundle.v1",
        "host_versions": {host: {"version": version} for host, version in HOST_VERSIONS.items()},
        "workspace_observations_by_host": {host: [] for host in HOST_VERSIONS},
        "tool_use_episodes_by_host": {host: [] for host in HOST_VERSIONS},
        "native_execution_traces_by_host": {host: [] for host in HOST_VERSIONS},
        "save_reopen_receipts_by_host": {host: [] for host in HOST_VERSIONS},
        "host_training_weights": dict(PROFILE["host_training_weights"]),
        "split_integrity": {
            "cross_split_project_leakage": 0,
            "cross_split_skill_leakage": 0,
            "heldout_used_for_gradient_updates": False,
            "heldout_used_for_retrieval": False,
        },
    }
    seen_records: set[str] = set()
    evidence_files: list[dict[str, Any]] = []

    for host, trace_dir in _iter_trace_directories(capture_root):
        trace_path = trace_dir / "trace.json"
        row_path = trace_dir / "training_record.json"
        receipt_path = trace_dir / "evidence.json"
        if not (trace_path.is_file() and row_path.is_file() and receipt_path.is_file()):
            continue

        trace = _read_json(trace_path)
        row = _read_json(row_path)
        evidence = _read_json(receipt_path)
        record_id = str(trace.get("record_id") or "").strip()
        version = str(trace.get("application_version") or "").strip()
        if not record_id or record_id in seen_records:
            raise TraceExportError(f"Missing or duplicate native trace record ID in {trace_dir}.")
        seen_records.add(record_id)
        if host not in HOST_VERSIONS or version != HOST_VERSIONS[host]:
            raise TraceExportError(
                f"{record_id}: pinned host/version mismatch ({host} {version!r})."
            )
        if trace.get("source_type") != "native_host_capture" or trace.get("synthetic") is not False:
            raise TraceExportError(f"{record_id}: only genuine native host captures can be exported.")
        if trace.get("evidence_level") != "L2_native_execution_trace":
            raise TraceExportError(f"{record_id}: expected L2 native execution evidence.")
        if row.get("record_id") != record_id or row.get("application") != host:
            raise TraceExportError(f"{record_id}: training row identity does not match its trace.")
        if row.get("application_version") != version or row.get("split") != "train":
            raise TraceExportError(f"{record_id}: training row version/split is invalid.")
        if row.get("source_type") != "native_host_capture" or row.get("synthetic") is not False:
            raise TraceExportError(f"{record_id}: training row must explicitly be non-synthetic native evidence.")
        result = trace.get("native_execution_result")
        if not isinstance(result, dict) or result.get("status") != "executed" or result.get("transaction") != "committed":
            raise TraceExportError(f"{record_id}: only successfully committed native transactions are admitted.")
        plan = trace.get("approved_operator_plan")
        schemas = trace.get("tool_schemas")
        if not isinstance(plan, dict) or not isinstance(plan.get("actions"), list) or not plan["actions"]:
            raise TraceExportError(f"{record_id}: approved native action plan is missing.")
        if not isinstance(schemas, list) or not schemas:
            raise TraceExportError(f"{record_id}: runtime-validated tool schemas are missing.")
        for schema in schemas:
            expected_schema_source = "installed_native_adapter" if host in {"autocad", "revit"} else "live_host"
            if not isinstance(schema, dict) or schema.get("schema_source") != expected_schema_source:
                raise TraceExportError(
                    f"{record_id}: tool schema provenance must be {expected_schema_source!r} for {host}."
                )
            if not isinstance(schema.get("tool_schema_sha256"), str) or len(schema["tool_schema_sha256"]) != 64:
                raise TraceExportError(f"{record_id}: tool schema hash is missing or invalid.")

        actual_trace_hash = sha256_file(trace_path)
        if evidence.get("record_id") != record_id or evidence.get("artifact_sha256") != actual_trace_hash:
            raise TraceExportError(f"{record_id}: evidence receipt does not match trace.json SHA-256.")
        if evidence.get("project_id_hash") != row.get("source_group_sha256"):
            raise TraceExportError(f"{record_id}: project lineage hash does not match the training row.")
        if evidence.get("application") != host or evidence.get("application_version") != version:
            raise TraceExportError(f"{record_id}: host/version evidence lineage is inconsistent.")

        artifact_rel = Path("evidence") / host / record_id / "trace.json"
        artifact_dest = output_dir / artifact_rel
        artifact_dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(trace_path, artifact_dest)
        artifact_sha = sha256_file(artifact_dest)

        exported_row = dict(row)
        exported_row["images"] = _copy_images(trace_dir, exported_row, output_dir, host, record_id)
        exported_row["operator_training_evidence"] = {
            "host_id": host,
            "workspace_observation": True,
            "tool_use_episode": True,
            "native_execution_trace": True,
            "save_reopen_receipt": False,
            "trace_artifact_sha256": artifact_sha,
        }
        rows_by_host[host].append(exported_row)

        common = {
            "record_id": record_id,
            "application": host,
            "application_version": version,
            "project_id_hash": evidence["project_id_hash"],
            "split": "train",
            "source_type": "native_host_capture",
            "synthetic": False,
        }
        workspace = evidence.get("workspace_observation")
        tool_use = evidence.get("tool_use_episode")
        native = evidence.get("native_execution_trace")
        if not all(isinstance(item, dict) for item in (workspace, tool_use, native)):
            raise TraceExportError(f"{record_id}: workspace, tool-use and execution receipts are required.")
        evidence_manifest["workspace_observations_by_host"][host].append({
            **_common_receipt(common, record_id=record_id, host=host, version=version,
                              artifact_path=artifact_rel.as_posix(), artifact_sha=artifact_sha,
                              evidence_suffix="workspace"),
            "workspace_state_sha256": workspace.get("workspace_state_sha256"),
            "live_observation": workspace.get("live_observation"),
            "viewport_or_native_state_captured": workspace.get("viewport_or_native_state_captured"),
        })
        evidence_manifest["tool_use_episodes_by_host"][host].append({
            **_common_receipt(common, record_id=record_id, host=host, version=version,
                              artifact_path=artifact_rel.as_posix(), artifact_sha=artifact_sha,
                              evidence_suffix="tool-use"),
            "tool_schema_sha256": tool_use.get("tool_schema_sha256"),
            "arguments_sha256": tool_use.get("arguments_sha256"),
            "tool_result_sha256": tool_use.get("tool_result_sha256"),
            "schema_source": tool_use.get("schema_source"),
            "schema_validation_pass": tool_use.get("schema_validation_pass"),
            "tool_name": tool_use.get("tool_name"),
        })
        evidence_manifest["native_execution_traces_by_host"][host].append({
            **_common_receipt(common, record_id=record_id, host=host, version=version,
                              artifact_path=artifact_rel.as_posix(), artifact_sha=artifact_sha,
                              evidence_suffix="execution"),
            "before_state_sha256": trace.get("workspace_before_sha256"),
            "after_state_sha256": trace.get("workspace_after_sha256"),
            "tool_result_sha256": native.get("tool_result_sha256"),
            "native_execution_confirmed": native.get("native_execution_confirmed"),
            "execution_status": native.get("execution_status"),
        })

        save_receipt = evidence.get("save_reopen_receipt")
        save_path = trace_dir / "save-reopen.json"
        if isinstance(save_receipt, dict) and save_path.is_file():
            save = _read_json(save_path)
            save_rel = Path("evidence") / host / record_id / "save-reopen.json"
            save_dest = output_dir / save_rel
            save_dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(save_path, save_dest)
            save_sha = sha256_file(save_dest)
            evidence_manifest["save_reopen_receipts_by_host"][host].append({
                **_common_receipt(common, record_id=record_id, host=host, version=version,
                                  artifact_path=save_rel.as_posix(), artifact_sha=save_sha,
                                  evidence_suffix="save-reopen"),
                "saved_file_sha256": save.get("saved_native_file_sha256"),
                "reopened_state_sha256": save.get("reopened_state_sha256"),
                "save_confirmed": save.get("save_confirmed"),
                "close_confirmed": save.get("close_confirmed"),
                "reopen_confirmed": save.get("reopen_confirmed"),
                "state_revalidated": save.get("state_revalidated"),
            })
            exported_row["operator_training_evidence"]["save_reopen_receipt"] = True

        evidence_files.append({
            "record_id": record_id,
            "host": host,
            "trace_path": artifact_rel.as_posix(),
            "trace_sha256": artifact_sha,
            "images": exported_row["images"],
        })

    total = sum(len(rows) for rows in rows_by_host.values())
    if total == 0:
        raise TraceExportError(
            "No native trace bundles were found. Run NextAI with the per-operation "
            "local training consent enabled in AutoCAD, Revit, FreeCAD or BIMCraft, "
            "then execute approved native operations."
        )

    rows = [row for host in HOST_VERSIONS for row in rows_by_host[host]]
    record_ids = [str(row["record_id"]) for row in rows]
    if len(record_ids) != len(set(record_ids)):
        raise TraceExportError("Duplicate record IDs were found while combining hosts.")

    train_path = output_dir / "train.jsonl"
    with train_path.open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")

    (output_dir / "operator_evidence_manifest.json").write_text(
        json.dumps(evidence_manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    manifest = {
        "schema_version": "nextai-native-operator-trace-bundle.v1",
        "status": "PASS",
        "evidence_level": "L2_native_execution_trace",
        "source_type": "native_host_capture",
        "synthetic": False,
        "record_count": total,
        "record_counts_by_host": {host: len(rows_by_host[host]) for host in HOST_VERSIONS},
        "save_reopen_counts_by_host": {
            host: len(evidence_manifest["save_reopen_receipts_by_host"][host])
            for host in HOST_VERSIONS
        },
        "host_versions": evidence_manifest["host_versions"],
        "host_training_weights": evidence_manifest["host_training_weights"],
        "max_replays_per_distinct_native_trace": int(PROFILE["max_replays_per_distinct_native_trace"]),
        "files": [],
    }
    for file_path in sorted(item for item in output_dir.rglob("*") if item.is_file()):
        manifest["files"].append({
            "path": file_path.relative_to(output_dir).as_posix(),
            "bytes": file_path.stat().st_size,
            "sha256": sha256_file(file_path),
        })
    (output_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (output_dir / "dataset-metadata.json").write_text(
        json.dumps({
            "title": "NextAI Genuine Native CAD-BIM Operator Traces",
            "id": "habeeblateef/nextai-native-operator-traces",
            "subtitle": "Opt-in real AutoCAD, Revit, FreeCAD and BIMCraft native execution and viewport trajectories",
            "description": "L2 native execution traces captured from user-approved local NextAI operations. No authored or synthetic records are labelled as native execution.",
            "licenses": [{"name": "other"}],
        }, indent=2) + "\n",
        encoding="utf-8",
    )
    (output_dir / "README.md").write_text(
        "# NextAI native operator trace dataset\n\n"
        "This is a private, user-controlled export of real successful native host operations. "
        "It contains only records captured by the opt-in NextAI host recorder. "
        "Review the projects, screenshots and model content before uploading. "
        "The exporter does not upload anything.\n\n"
        "The bundle includes training rows, original viewport captures, the native execution "
        "evidence manifest and SHA-256 file inventory. A successful native operation is L2; "
        "only records with an accompanying save-reopen receipt count as L3.\n",
        encoding="utf-8",
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-root", required=True, type=Path)
    parser.add_argument("--output-dir", required=True, type=Path)
    args = parser.parse_args()
    result = export_native_operator_traces(args.capture_root, args.output_dir)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    print("NEXTAI_NATIVE_OPERATOR_TRACE_EXPORT=PASS")
    print("UPLOAD_TO_KAGGLE_ONLY_AFTER_REVIEW=YES")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
