#!/usr/bin/env python3
"""Validate full multi-storey native building geometry in all four real desktop hosts.

A line create/edit/undo receipt is only a connector smoke test. This gate requires
an independently reopened multi-storey project with architectural geometry that
matches the shared building intent in the actual installed host application.
No CI fixture, mock host, CLI-only build, or queued MCP proposal can satisfy it.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
from typing import Any


HOSTS = ("autocad", "revit", "freecad", "bimcraft")
EXPECTED_GEOMETRY_KIND = {
    "autocad": "autocad_native_3d_building",
    "revit": "revit_native_bim_building",
    "freecad": "freecad_native_arch_part_building",
    "bimcraft": "bimcraft_native_3d_command_building",
}


def default_acceptance_dir() -> Path:
    if os.environ.get("NEXTAI_ACCEPTANCE_DIR"):
        return Path(os.environ["NEXTAI_ACCEPTANCE_DIR"])
    if os.name == "nt":
        return Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "NextAI" / "acceptance"
    return Path.home() / ".local" / "share" / "NextAI" / "acceptance"


def load_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"{path.name}: receipt root must be an object")
    return value


def valid_sha(value: Any) -> bool:
    return isinstance(value, str) and re.fullmatch(r"[0-9a-fA-F]{64}", value) is not None


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_file(path_value: Any, hash_value: Any, label: str) -> list[str]:
    errors: list[str] = []
    if not isinstance(path_value, str) or not path_value.strip():
        return [f"{label} path is missing"]
    if not valid_sha(hash_value):
        return [f"{label} SHA-256 is missing or invalid"]
    path = Path(path_value)
    if not path.is_file():
        return [f"{label} file does not exist: {path}"]
    actual = file_sha256(path)
    if actual.lower() != hash_value.lower():
        errors.append(f"{label} hash mismatch: expected {hash_value}, got {actual}")
    return errors


def positive_int(value: Any, minimum: int = 1) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= minimum


def finite_number(value: Any, minimum: float = 0.0) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
        and float(value) >= minimum
    )


def validate_operations(receipt: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    operations = receipt.get("native_operations")
    if not isinstance(operations, dict):
        return ["native_operations must contain create and edit operation records"]
    created = operations.get("create")
    edited = operations.get("edit")
    undone = operations.get("undo")
    for phase, item in (("create", created), ("edit", edited)):
        if not isinstance(item, dict):
            errors.append(f"native_operations.{phase} is missing")
            continue
        if item.get("status") != "PASS":
            errors.append(f"native_operations.{phase}.status must be PASS")
        for key in ("request_id", "operation_id", "tool_id"):
            if not isinstance(item.get(key), str) or not item[key].strip():
                errors.append(f"native_operations.{phase}.{key} is missing")
        if not valid_sha(item.get("schema_hash")):
            errors.append(f"native_operations.{phase}.schema_hash must be a live tool SHA-256")
        ids = item.get("native_object_ids")
        if not isinstance(ids, list) or not ids or not all(isinstance(v, str) and v.strip() for v in ids):
            errors.append(f"native_operations.{phase}.native_object_ids must contain native object identifiers")
    if isinstance(created, dict) and isinstance(edited, dict):
        created_ids = set(created.get("native_object_ids", []))
        edited_ids = set(edited.get("native_object_ids", []))
        if not created_ids.intersection(edited_ids):
            errors.append("edit must modify at least one exact native object created in the create phase")
    if not isinstance(undone, dict):
        errors.append("native_operations.undo is missing")
    else:
        if undone.get("status") != "PASS":
            errors.append("native_operations.undo.status must be PASS after the real host undo")
        for key in ("request_id", "operation_id", "undo_of_request_id"):
            if not isinstance(undone.get(key), str) or not undone[key].strip():
                errors.append(f"native_operations.undo.{key} is missing")
        if isinstance(edited, dict) and undone.get("undo_of_request_id") != edited.get("request_id"):
            errors.append("native undo must target the exact edit request")
        pre_edit = undone.get("pre_edit_model_sha256")
        restored = undone.get("restored_model_sha256")
        if not valid_sha(pre_edit) or restored != pre_edit:
            errors.append("native undo must restore the exact pre-edit model snapshot SHA-256")
    return errors


def validate_building_geometry(geometry: Any) -> list[str]:
    errors: list[str] = []
    if not isinstance(geometry, dict):
        return ["geometry_after_reopen must be an object read from the reopened native project"]

    if not positive_int(geometry.get("storey_count"), 2):
        errors.append("storey_count must prove at least two independent storeys")
    storey_ids = geometry.get("storey_ids")
    if not isinstance(storey_ids, list) or len(storey_ids) < 2 or len(set(map(str, storey_ids))) < 2:
        errors.append("storey_ids must contain two distinct native storey/level identifiers")

    rooms = geometry.get("room_count_by_storey")
    if not isinstance(rooms, dict) or len(rooms) < 2 or any(not positive_int(v) for v in rooms.values()):
        errors.append("room_count_by_storey must prove at least one bounded room on each of two storeys")

    for key, minimum in (
        ("wall_count", 4),
        ("door_count", 1),
        ("window_count", 1),
        ("floor_slab_count", 2),
        ("slab_opening_count", 1),
        ("stair_3d_solid_count", 1),
        ("roof_solid_count", 1),
    ):
        if not positive_int(geometry.get(key), minimum):
            errors.append(f"{key} must be at least {minimum} in the reopened native project")

    if geometry.get("stair_geometry_kind") != "native_3d_solid":
        errors.append("stair_geometry_kind must be native_3d_solid, not a 2D plan annotation")
    if geometry.get("stair_shape") not in ("dog_leg", "half_turn", "straight", "l", "spiral"):
        errors.append("stair_shape must record the actual native stair form")
    turns = geometry.get("stair_landing_turns_degrees")
    if not isinstance(turns, list):
        errors.append("stair_landing_turns_degrees must record actual native landing turns")
    elif geometry.get("stair_shape") in ("dog_leg", "half_turn") and not any(v in (180, -180) for v in turns):
        errors.append("dog-leg/half-turn stair must contain an actual 180-degree return landing")

    if geometry.get("shape_validity") != "ALL_VALID":
        errors.append("shape_validity must be ALL_VALID after reopen")
    if geometry.get("interference_check") != "PASS":
        errors.append("interference_check must be PASS for walls, floors, openings, stairs and roof")
    for key in ("geometry_digest", "native_model_digest"):
        if not valid_sha(geometry.get(key)):
            errors.append(f"{key} must be a SHA-256 digest read from the reopened native model")
    return errors


def validate_host(host: str, receipt: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if receipt.get("schema_version") != "nextai.multistorey-native-acceptance.v1":
        errors.append("schema_version must be nextai.multistorey-native-acceptance.v1")
    if receipt.get("status") != "PASS":
        errors.append("status must be PASS from the actual installed desktop application")
    if receipt.get("host_id") != host:
        errors.append(f"host_id must be {host}")
    if receipt.get("native_geometry_kind") != EXPECTED_GEOMETRY_KIND[host]:
        errors.append(f"native_geometry_kind must be {EXPECTED_GEOMETRY_KIND[host]}")
    if not isinstance(receipt.get("host_version"), str) or not receipt["host_version"].strip():
        errors.append("host_version must identify the installed application version")
    if not positive_int(receipt.get("host_process_id")):
        errors.append("host_process_id must identify the real native application process")
    if receipt.get("native_application_visible") is not True:
        errors.append("native_application_visible must be true during the acceptance run")
    if receipt.get("native_document_reopened") is not True:
        errors.append("native_document_reopened must be true after closing and reopening the saved copy")
    if not isinstance(receipt.get("document_id"), str) or not receipt["document_id"].strip():
        errors.append("document_id is missing")
    if receipt.get("reopened_document_id") != receipt.get("document_id"):
        errors.append("reopened_document_id must match the accepted native document identity")
    if not valid_sha(receipt.get("source_building_intent_sha256")):
        errors.append("source_building_intent_sha256 must identify the reviewed source building contract")
    errors.extend(validate_operations(receipt))
    errors.extend(validate_building_geometry(receipt.get("geometry_after_reopen")))

    if receipt.get("save") != "PASS" or receipt.get("close_reopen") != "PASS":
        errors.append("save and close_reopen must both be PASS in the actual native application")
    errors.extend(verify_file(
        receipt.get("reopened_native_project"),
        receipt.get("reopened_native_project_sha256"),
        "reopened native project",
    ))
    errors.extend(verify_file(
        receipt.get("native_application_screenshot"),
        receipt.get("native_application_screenshot_sha256"),
        "native application screenshot",
    ))
    return errors


def validate_acceptance_directory(directory: Path) -> dict[str, Any]:
    hosts: dict[str, Any] = {}
    all_passed = True
    for host in HOSTS:
        filename = f"nextai-{host}-multistorey-building-acceptance.json"
        path = directory / filename
        if not path.is_file():
            hosts[host] = {
                "status": "PENDING",
                "receipt": str(path),
                "errors": ["Final multi-storey native-building acceptance receipt has not been produced."],
            }
            all_passed = False
            continue
        try:
            errors = validate_host(host, load_json(path))
        except Exception as exc:
            errors = [f"receipt validation failed: {exc}"]
        status = "PASS" if not errors else "FAIL"
        hosts[host] = {"status": status, "receipt": str(path), "errors": errors}
        all_passed = all_passed and not errors
    return {
        "schema_version": "nextai.multistorey-native-acceptance-gate.v1",
        "status": "PASS" if all_passed else "BLOCKED",
        "required_hosts": list(HOSTS),
        "hosts": hosts,
        "phase3_training_authorized_by_building_gate": all_passed,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--acceptance-dir", type=Path, default=default_acceptance_dir())
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args()
    report = validate_acceptance_directory(args.acceptance_dir)
    rendered = json.dumps(report, indent=2)
    print(rendered)
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(rendered + "\n", encoding="utf-8")
    return 0 if report["status"] == "PASS" else 2


if __name__ == "__main__":
    raise SystemExit(main())
