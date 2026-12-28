#!/usr/bin/env python3
"""Validate the four real-desktop NextAI native connector acceptance receipts.

This gate intentionally does not treat CI builds, unit tests, CLI-only tests,
prior smoke examples or queued gateway requests as installed-app acceptance.
Each host must provide a final receipt written by its own desktop acceptance
runner after create, edit, native undo, save, close, reopen and verification.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
from typing import Any


def default_acceptance_dir() -> Path:
    if os.environ.get("NEXTAI_ACCEPTANCE_DIR"):
        return Path(os.environ["NEXTAI_ACCEPTANCE_DIR"])
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "NextAI" / "acceptance"
    return Path.home() / ".local" / "share" / "NextAI" / "acceptance"


def load_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as stream:
        value = json.load(stream)
    if not isinstance(value, dict):
        raise ValueError(f"{path.name}: receipt root must be a JSON object.")
    return value


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def valid_sha(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-fA-F]{64}", value) is not None


def nonempty(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def validate_common(host: str, receipt: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if receipt.get("status") != "PASS":
        errors.append(f"status must be PASS (found {receipt.get('status')!r})")
    if receipt.get("host_id") != host:
        errors.append(f"host_id must be {host!r}")
    if not nonempty(receipt.get("host_version")):
        errors.append("host_version is missing")
    process_id = receipt.get("host_process_id")
    if not isinstance(process_id, int) or process_id <= 0:
        errors.append("host_process_id must identify the real desktop process")
    return errors


def validate_file_identity(receipt: dict[str, Any], path_key: str, hash_key: str) -> list[str]:
    errors: list[str] = []
    path_value = receipt.get(path_key)
    expected_hash = receipt.get(hash_key)
    if not nonempty(path_value):
        errors.append(f"{path_key} is missing")
        return errors
    if not valid_sha(expected_hash):
        errors.append(f"{hash_key} must be a SHA-256 value")
        return errors
    saved_file = Path(path_value)
    if not saved_file.is_file():
        errors.append(f"saved native project file does not exist: {saved_file}")
        return errors
    actual_hash = sha256(saved_file)
    if actual_hash.lower() != expected_hash.lower():
        errors.append(f"saved native project file hash mismatch: expected {expected_hash}, got {actual_hash}")
    return errors


def validate_autocad(receipt: dict[str, Any]) -> list[str]:
    errors = validate_common("autocad", receipt)
    for key in ("native_object_handle", "create_request_id", "create_operation_id",
                "edit_request_id", "edit_operation_id"):
        if not nonempty(receipt.get(key)):
            errors.append(f"{key} is missing")
    if receipt.get("native_create") != "PASS":
        errors.append("native_create must be PASS")
    if receipt.get("native_edit") != "PASS":
        errors.append("native_edit must be PASS")
    if receipt.get("previous_real_undo") != "PASS":
        errors.append("AutoCAD's actual UNDO must be PASS")
    if not nonempty(receipt.get("undo_operation_id")) or receipt.get("undo_of_request_id") != receipt.get("edit_request_id"):
        errors.append("AutoCAD undo operation ID/target request is missing or mismatched")
    if receipt.get("save") != "PASS":
        errors.append("save must be PASS")
    if not str(receipt.get("close_reopen", "")).startswith("PASS_"):
        errors.append("close_reopen must be PASS after the DWG was closed and reopened in AutoCAD")
    errors += validate_file_identity(receipt, "reopened_document", "saved_dwg_sha256")
    return errors


def validate_revit(receipt: dict[str, Any]) -> list[str]:
    errors = validate_common("revit", receipt)
    for key in ("native_element_id", "create_request_id", "create_operation_id",
                "edit_request_id", "edit_operation_id"):
        if not nonempty(receipt.get(key)):
            errors.append(f"{key} is missing")
    if receipt.get("native_object_type") != "Autodesk.Revit.DB.ModelCurve":
        errors.append("native_object_type must be Autodesk.Revit.DB.ModelCurve")
    if not str(receipt.get("native_undo", "")).startswith("PASS_REAL_REVIT"):
        errors.append("real Revit PostableCommand.Undo must be PASS")
    if not nonempty(receipt.get("undo_operation_id")) or receipt.get("undo_of_request_id") != receipt.get("edit_request_id"):
        errors.append("Revit undo operation ID/target request is missing or mismatched")
    if receipt.get("save") != "PASS":
        errors.append("save must be PASS")
    if not str(receipt.get("close_reopen", "")).startswith("PASS_"):
        errors.append("close_reopen must be PASS after the RVT was closed and reopened in Revit")
    errors += validate_file_identity(receipt, "reopened_project", "saved_rvt_sha256")
    return errors


def validate_freecad(receipt: dict[str, Any]) -> list[str]:
    errors = validate_common("freecad", receipt)
    phases = receipt.get("native_operations")
    by_phase = {
        item.get("phase"): item
        for item in phases if isinstance(item, dict)
    } if isinstance(phases, list) else {}
    for phase in ("create", "edit"):
        item = by_phase.get(phase)
        if not isinstance(item, dict):
            errors.append(f"native_operations is missing {phase}")
            continue
        for key in ("request_id", "operation_id", "tool_id"):
            if not nonempty(item.get(key)):
                errors.append(f"{phase}.{key} is missing")
        ids = item.get("native_object_ids")
        if not isinstance(ids, list) or not ids or not all(nonempty(value) for value in ids):
            errors.append(f"{phase}.native_object_ids must contain real FreeCAD object names")
        if item.get("status") != "PASS":
            errors.append(f"{phase}.status must be PASS")
    if receipt.get("real_gui_undo") != "PASS":
        errors.append("FreeCAD's actual GUI Std_Undo must be PASS")
    if not nonempty(receipt.get("undo_operation_id")) or receipt.get("undo_of_request_id") != by_phase.get("edit", {}).get("request_id"):
        errors.append("FreeCAD undo operation ID/target request is missing or mismatched")
    if receipt.get("save") != "PASS":
        errors.append("save must be PASS")
    if not str(receipt.get("close_reopen", "")).startswith("PASS"):
        errors.append("close_reopen must be PASS after user-confirmed save/close/reopen and live-project verification")
    errors += validate_file_identity(receipt, "acceptance_project", "saved_fcstd_sha256")
    if receipt.get("reopened_fcstd_sha256") != receipt.get("saved_fcstd_sha256"):
        errors.append("reopened_fcstd_sha256 does not match the saved FCStd hash")
    return errors


def validate_bimcraft(receipt: dict[str, Any]) -> list[str]:
    errors = validate_common("bimcraft", receipt)
    operations = receipt.get("native_operations")
    by_phase = {
        item.get("phase"): item
        for item in operations if isinstance(item, dict)
    } if isinstance(operations, list) else {}
    for phase in ("create", "edit"):
        item = by_phase.get(phase)
        if not isinstance(item, dict):
            errors.append(f"native_operations is missing {phase}")
            continue
        for key in ("request_id", "operation_id", "tool_id", "native_command_id"):
            if not nonempty(item.get(key)):
                errors.append(f"{phase}.{key} is missing")
        ids = item.get("native_object_ids")
        if not isinstance(ids, list) or not ids or not all(nonempty(value) for value in ids):
            errors.append(f"{phase}.native_object_ids must contain BIMCraft native GUIDs/IDs")
        if item.get("status") != "PASS":
            errors.append(f"{phase}.status must be PASS")
    if receipt.get("native_undo") != "PASS":
        errors.append("BIMCraft live native undo and exact model-state restoration must be PASS")
    if not nonempty(receipt.get("undo_request_id")) or not nonempty(receipt.get("undo_operation_id")):
        errors.append("BIMCraft native undo request/operation IDs are missing")
    if receipt.get("undo_of_request_id") != by_phase.get("edit", {}).get("request_id"):
        errors.append("BIMCraft undo must target the exact verified edit request")
    if not valid_sha(receipt.get("pre_edit_model_sha256")) or receipt.get("restored_model_sha256") != receipt.get("pre_edit_model_sha256"):
        errors.append("BIMCraft native undo did not prove exact restoration of the pre-edit model snapshot")
    if receipt.get("save") != "PASS":
        errors.append("save must be PASS")
    if receipt.get("close_reopen") != "PASS":
        errors.append("close_reopen must be PASS")
    errors += validate_file_identity(receipt, "reopened_project", "saved_bimcraft_sha256")
    return errors


VALIDATORS = {
    "autocad": ("nextai-autocad-native-line-acceptance.json", validate_autocad),
    "revit": ("nextai-revit-native-line-acceptance.json", validate_revit),
    "freecad": ("nextai-freecad-native-line-acceptance.json", validate_freecad),
    "bimcraft": ("nextai-bimcraft-native-acceptance.json", validate_bimcraft),
}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--acceptance-dir", type=Path, default=default_acceptance_dir())
    parser.add_argument("--json-out", type=Path, help="Optional machine-readable summary path.")
    args = parser.parse_args()

    results: dict[str, Any] = {}
    all_passed = True
    for host, (filename, validator) in VALIDATORS.items():
        path = args.acceptance_dir / filename
        if not path.is_file():
            results[host] = {
                "status": "PENDING",
                "receipt": str(path),
                "errors": ["Final real-desktop acceptance receipt has not been produced."],
            }
            all_passed = False
            continue
        try:
            receipt = load_json(path)
            errors = validator(receipt)
        except Exception as exc:
            errors = [f"Could not validate receipt: {exc}"]
        results[host] = {
            "status": "PASS" if not errors else "FAIL",
            "receipt": str(path),
            "errors": errors,
        }
        all_passed = all_passed and not errors

    summary = {
        "schema_version": "nextai.native-connector-acceptance-gate.v1",
        "status": "PASS" if all_passed else "BLOCKED",
        "acceptance_dir": str(args.acceptance_dir),
        "hosts": results,
        "phase3_gpu_training_authorized_by_native_gate": all_passed,
        "note": "A PASS covers real native app create/edit/undo/save/close/reopen receipts only. Phase 3 dataset and Phase 2 adapter attachment are separate mandatory gates.",
    }
    rendered = json.dumps(summary, indent=2)
    print(rendered)
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(rendered + "\n", encoding="utf-8")
    return 0 if all_passed else 2


if __name__ == "__main__":
    raise SystemExit(main())
