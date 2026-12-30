#!/usr/bin/env python3
"""Validate a real installed-FreeCAD dog-leg stair geometry acceptance receipt.

This supplemental gate proves only the native stair solids and their persistence
through FCStd save/close/reopen. It is not the four-host line handoff gate and
does not certify architectural code compliance or whole-building acceptance.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
from typing import Any


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_receipt(receipt: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if receipt.get("status") != "PASS":
        errors.append("status must be PASS")
    if receipt.get("host_id") != "freecad":
        errors.append("host_id must be freecad")
    if not isinstance(receipt.get("host_version"), str) or not receipt["host_version"].strip():
        errors.append("host_version is missing")
    pid = receipt.get("host_process_id")
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        errors.append("host_process_id must identify the real FreeCAD process")
    if receipt.get("native_application_visible") is not True:
        errors.append("native_application_visible must be true")
    if receipt.get("stair_type") != "dog_leg":
        errors.append("stair_type must be dog_leg")
    for key in ("native_action_request_id", "native_action_operation_id"):
        if not isinstance(receipt.get(key), str) or not receipt[key].strip():
            errors.append(key + " must identify the typed native stair action")
    schema_hash = receipt.get("native_action_schema_hash")
    if not isinstance(schema_hash, str) or len(schema_hash) != 64 or any(ch not in "0123456789abcdef" for ch in schema_hash.lower()):
        errors.append("native_action_schema_hash must be a SHA-256 live tool schema fingerprint")
    ids = receipt.get("native_object_ids")
    ids_valid = isinstance(ids, list) and len(ids) == 3 and all(isinstance(x, str) and x for x in ids)
    if not ids_valid or len(set(ids)) != 3:
        errors.append("native_object_ids must contain the three distinct native flight/landing object names")
    expected_ids = set(ids) if ids_valid else set()
    builder = receipt.get("builder_receipt")
    if not isinstance(builder, dict):
        errors.append("builder_receipt is missing")
    else:
        if builder.get("landing_geometry_continuity_verified") is not True:
            errors.append("both physical flight/landing interfaces must be verified")
        if builder.get("top_elevation_matches_upper_floor") is not True:
            errors.append("stair top must meet the upper floor datum")
        if builder.get("flight_riser_counts") != [8, 8]:
            errors.append("dog-leg per-flight riser counts must be [8, 8]")
        if builder.get("flight_tread_counts") != [7, 7]:
            errors.append("dog-leg per-flight tread counts must be [7, 7]")
        if builder.get("stair_top_elevation_mm") != 2800.0 or builder.get("upper_floor_elevation_mm") != 2800.0:
            errors.append("stair top and upper floor elevations must both be 2,800 mm")
    native = receipt.get("native_geometry")
    if not isinstance(native, list) or len(native) != 3:
        errors.append("native_geometry must contain all three native solids")
    else:
        native_names = {item.get("name") for item in native if isinstance(item, dict)}
        if native_names != expected_ids:
            errors.append("native_geometry names do not match native_object_ids")
        for item in native:
            if not isinstance(item, dict) or item.get("shape_valid") is not True:
                errors.append("every pre-close native solid must be valid")
                break
            volume = item.get("volume_mm3")
            if isinstance(volume, bool) or not isinstance(volume, (int, float)) or not math.isfinite(float(volume)) or volume <= 0:
                errors.append("every pre-close native solid must have positive finite volume")
                break
    if receipt.get("save") != "PASS":
        errors.append("save must be PASS")
    if receipt.get("close_reopen") != "PASS":
        errors.append("close_reopen must be PASS")
    reopened = receipt.get("reopened_native_geometry")
    if not isinstance(reopened, list) or len(reopened) != 3:
        errors.append("reopened_native_geometry must contain all three native solids")
    else:
        reopened_names = {item.get("name") for item in reopened if isinstance(item, dict)}
        if reopened_names != expected_ids:
            errors.append("reopened native object names do not match original native_object_ids")
        for item in reopened:
            if not isinstance(item, dict) or item.get("shape_valid") is not True or item.get("stair_type") != "dog_leg":
                errors.append("reopened native stair geometry/identity is invalid")
                break
            volume = item.get("volume_mm3")
            if isinstance(volume, bool) or not isinstance(volume, (int, float)) or not math.isfinite(float(volume)) or volume <= 0:
                errors.append("reopened native stair solids must have positive finite volume")
                break
    if receipt.get("stair_native_object_count") != 3:
        errors.append("stair_native_object_count must be 3")
    if receipt.get("reopened_stair_native_object_count") != 3:
        errors.append("reopened_stair_native_object_count must be 3")
    before_count = receipt.get("document_object_count_before_close")
    after_count = receipt.get("document_object_count_after_reopen")
    if isinstance(before_count, bool) or not isinstance(before_count, int) or before_count < 7:
        errors.append("document_object_count_before_close must include the two levels, two slabs and three stair solids")
    if after_count != before_count:
        errors.append("document object count must be unchanged after close/reopen")
    if receipt.get("engineering_code_compliance") != "NOT_CHECKED":
        errors.append("the receipt must preserve the explicit NOT_CHECKED code-compliance boundary")

    project = receipt.get("acceptance_project")
    expected_hash = receipt.get("saved_fcstd_sha256")
    if not isinstance(project, str) or not project.strip():
        errors.append("acceptance_project is missing")
    elif not isinstance(expected_hash, str) or len(expected_hash) != 64:
        errors.append("saved_fcstd_sha256 must be a SHA-256 digest")
    else:
        path = Path(project)
        if not path.is_file():
            errors.append("saved native FCStd file does not exist")
        elif sha256(path).lower() != expected_hash.lower():
            errors.append("saved native FCStd hash does not match the receipt")
    if receipt.get("reopened_fcstd_sha256") != expected_hash:
        errors.append("reopened FCStd hash does not match the saved project hash")
    return errors


def default_receipt_path() -> Path:
    if os.environ.get("NEXTAI_FREECAD_STAIR_ACCEPTANCE_DIR"):
        directory = Path(os.environ["NEXTAI_FREECAD_STAIR_ACCEPTANCE_DIR"])
    elif os.name == "nt":
        directory = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "NextAI" / "acceptance"
    else:
        directory = Path.home() / ".local" / "share" / "NextAI" / "acceptance"
    return directory / "nextai-freecad-dogleg-stair-acceptance.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipt", type=Path, default=default_receipt_path())
    args = parser.parse_args()
    try:
        receipt = json.loads(args.receipt.read_text(encoding="utf-8"))
        if not isinstance(receipt, dict):
            raise ValueError("receipt root must be an object")
        errors = validate_receipt(receipt)
    except Exception as exc:
        errors = [f"Could not validate receipt: {exc}"]
    if errors:
        print("BLOCKED")
        for error in errors:
            print("- " + error)
        return 1
    print("PASS: installed-FreeCAD dog-leg stair solids and FCStd close/reopen verified.")
    print("Code compliance remains NOT_CHECKED.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
