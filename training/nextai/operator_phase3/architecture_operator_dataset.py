#!/usr/bin/env python3
"""Fail-closed architecture-only Phase 3 dataset builder and validator.

This path reuses the canonical drawing-to-native-action-plan v2 record validator,
but admits only reviewed architectural records and enforces an independent
architecture-only profile. It never labels planning records as native execution.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
import tempfile
from typing import Any

from validate_action_plan_dataset import (
    HOSTS,
    SCHEMA,
    SPLITS,
    validate_dataset,
    validate_record,
)

HERE = Path(__file__).resolve().parent
PROFILE_PATH = HERE / "architecture_operator_profile.v1.json"
SOURCE_REGISTER_PATH = HERE / "architecture_reference_source_register.v1.json"
PROFILE = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
EXPECTED_HOSTS = set(PROFILE["training"]["hosts"])
EXPECTED_SPLIT_COUNTS = {
    "train": int(PROFILE["training"]["planned_train_records"]),
    "validation": int(PROFILE["training"]["planned_validation_records"]),
    "test": int(PROFILE["training"]["planned_test_records"]),
}
EXPECTED_GROUP_COUNTS = {
    "train": int(PROFILE["training"]["train_reference_groups"]),
    "validation": int(PROFILE["training"]["validation_reference_groups"]),
    "test": int(PROFILE["training"]["test_reference_groups"]),
}
ARCHITECTURE_TASK = PROFILE["task_family"]
ARCHITECTURE_FAMILY = PROFILE["reference_group_family"]
ALLOWED_LICENSES = {"CC0-1.0", "CC-BY-4.0", "CC-BY-SA-3.0", "Apache-2.0"}
WALL_CLASSES = {"external_perimeter", "internal_partition", "structural_symbol_unknown", "uncertain"}
ROOM_TYPES = set(PROFILE["required_architectural_labels"]["rooms"])
OPENING_TYPES = set(PROFILE["required_architectural_labels"]["openings"])
STAIR_TYPES = set(PROFILE["required_architectural_labels"]["stairs"])


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _number(value: Any, label: str) -> float:
    require(isinstance(value, (int, float)) and not isinstance(value, bool), f"{label} must be numeric")
    result = float(value)
    require(math.isfinite(result), f"{label} must be finite")
    return result


def _point(value: Any, label: str) -> list[float]:
    require(isinstance(value, list) and len(value) == 2, f"{label} must be a 2D point")
    return [_number(value[0], label + "[0]"), _number(value[1], label + "[1]")]


def _points(value: Any, label: str, minimum: int) -> list[list[float]]:
    require(isinstance(value, list) and len(value) >= minimum, f"{label} must contain at least {minimum} points")
    return [_point(point, f"{label}[{index}]") for index, point in enumerate(value)]


def _confidence(value: Any, label: str) -> None:
    confidence = _number(value, label)
    require(0.0 <= confidence <= 1.0, f"{label} must be between 0 and 1")


def _source_location(value: Any, label: str) -> None:
    require(isinstance(value, dict), f"{label} must be an object")
    require(str(value.get("sheet_id") or "").strip(), f"{label}.sheet_id is required")
    require(str(value.get("region") or "").strip(), f"{label}.region is required")


def validate_architectural_geometry(geometry: dict[str, Any], record_id: str) -> dict[str, int]:
    prefix = f"{record_id}: architectural_geometry"
    require(isinstance(geometry, dict), f"{prefix} must be an object")
    require(geometry.get("schema_version") == "nextai.phase3.architectural-geometry.v2",
            f"{prefix} schema_version mismatch")

    coordinate = geometry.get("coordinate_reference")
    require(isinstance(coordinate, dict), f"{prefix}.coordinate_reference is required")
    require(coordinate.get("coordinate_space") in {"image_pixels", "drawing_coordinates"},
            f"{prefix}: unsupported coordinate_space")
    require(coordinate.get("units") in {"px", "mm", "m", "unknown"},
            f"{prefix}: units must be px, mm, m or unknown")
    require(coordinate.get("origin") in {"top_left", "bottom_left", "unknown"},
            f"{prefix}: coordinate origin is invalid")
    require(coordinate.get("scale_status") in {"known", "unknown"},
            f"{prefix}: scale_status must be known or unknown")
    if coordinate.get("scale_status") == "known":
        factor = _number(coordinate.get("model_units_per_pixel"), f"{prefix}.model_units_per_pixel")
        require(factor > 0, f"{prefix}: calibrated scale must be positive")
        require(coordinate.get("units") in {"mm", "m"}, f"{prefix}: calibrated geometry needs model units")
    else:
        require(coordinate.get("model_units_per_pixel") is None,
                f"{prefix}: unknown scale cannot contain an invented scale factor")
    _confidence(coordinate.get("confidence"), f"{prefix}.coordinate_reference.confidence")

    coordinate_frames = geometry.get("coordinate_frames")
    require(isinstance(coordinate_frames, list) and coordinate_frames,
            f"{prefix}.coordinate_frames must contain at least one source-sheet frame")
    frame_ids: set[str] = set()
    frame_sheets: dict[str, str] = {}
    for index, frame in enumerate(coordinate_frames):
        label = f"{prefix}.coordinate_frames[{index}]"
        require(isinstance(frame, dict), f"{label} must be an object")
        frame_id = str(frame.get("id") or "").strip()
        require(frame_id and frame_id not in frame_ids, f"{label} has a missing or duplicate id")
        frame_ids.add(frame_id)
        sheet_id = str(frame.get("sheet_id") or "").strip()
        require(sheet_id, f"{label}.sheet_id is required")
        frame_sheets[frame_id] = sheet_id
        require(frame.get("coordinate_space") in {"image_pixels", "drawing_coordinates"}, f"{label}.coordinate_space is unsupported")
        require(frame.get("units") in {"px", "mm", "m", "unknown"}, f"{label}.units must be px, mm, m or unknown")
        require(frame.get("origin") in {"top_left", "bottom_left", "unknown"}, f"{label}.origin is invalid")
        require(frame.get("scale_status") in {"known", "unknown"}, f"{label}.scale_status is invalid")
        if frame.get("scale_status") == "known":
            factor = _number(frame.get("model_units_per_pixel"), f"{label}.model_units_per_pixel")
            require(factor > 0 and frame.get("units") in {"mm", "m"}, f"{label}: calibrated source frame requires positive scale and model units")
        else:
            require(frame.get("model_units_per_pixel") is None, f"{label}: unknown scale cannot contain an invented conversion factor")
        _confidence(frame.get("confidence"), f"{label}.confidence")

    levels = geometry.get("levels")
    require(isinstance(levels, list) and levels, f"{prefix}.levels must contain at least one declared building level")
    level_ids: set[str] = set()
    level_frames: dict[str, str] = {}
    for index, level in enumerate(levels):
        label = f"{prefix}.levels[{index}]"
        require(isinstance(level, dict), f"{label} must be an object")
        level_id = str(level.get("id") or "").strip()
        require(level_id and level_id not in level_ids, f"{label} has a missing or duplicate id")
        level_ids.add(level_id)
        require(level.get("kind") in {"basement", "ground_floor", "upper_floor", "mezzanine", "roof", "other", "unknown"}, f"{label}.kind is unsupported")
        require(isinstance(level.get("label"), str) and level["label"].strip(), f"{label}.label is required")
        elevation = level.get("elevation")
        require(isinstance(elevation, dict) and elevation.get("status") in {"known", "unknown"}, f"{label}.elevation must state known/unknown")
        if elevation.get("status") == "known":
            _number(elevation.get("value"), f"{label}.elevation.value")
            require(elevation.get("units") in {"mm", "m"}, f"{label}.elevation must use mm or m")
        else:
            require(elevation.get("value") is None and elevation.get("units") in {None, "unknown"}, f"{label}: unknown elevation cannot contain a guessed value or unit")
        frame_id = str(level.get("coordinate_frame_id") or "")
        require(frame_id in frame_ids, f"{label}.coordinate_frame_id must reference a declared source-sheet frame")
        level_frames[level_id] = frame_id
        require(level.get("evidence_status") in {"directly_observed", "inferred", "unknown"}, f"{label}.evidence_status is required")
        _source_location(level.get("source_location"), label + ".source_location")
        require(level["source_location"]["sheet_id"] == frame_sheets[frame_id], f"{label}: level source sheet must match its coordinate frame")
        _confidence(level.get("confidence"), f"{label}.confidence")

    def _require_level_source(level_id: str, source_location: Any, label: str) -> None:
        require(level_id in level_ids, f"{label}.level_id must reference a declared building level")
        _source_location(source_location, label + ".source_location")
        require(source_location["sheet_id"] == frame_sheets[level_frames[level_id]], f"{label}: source sheet does not match the level coordinate frame")

    walls = geometry.get("walls")
    require(isinstance(walls, list) and walls, f"{prefix}.walls must be a non-empty array")
    wall_ids: set[str] = set()
    wall_levels: dict[str, str] = {}
    for index, wall in enumerate(walls):
        label = f"{prefix}.walls[{index}]"
        require(isinstance(wall, dict), f"{label} must be an object")
        wall_id = str(wall.get("id") or "").strip()
        require(wall_id and wall_id not in wall_ids, f"{label} has a missing or duplicate id")
        wall_ids.add(wall_id)
        wall_level_id = str(wall.get("level_id") or "")
        _require_level_source(wall_level_id, wall.get("source_location"), label)
        wall_levels[wall_id] = wall_level_id
        require(wall.get("classification") in WALL_CLASSES, f"{label} has an unsupported wall classification")
        require("load_bearing" not in str(wall.get("classification", "")).lower()
                and wall.get("load_bearing") is not True,
                f"{label}: visual interpretation must not assert structural load-bearing")
        _points(wall.get("polyline"), label + ".polyline", 2)
        require(wall.get("evidence_status") in {"directly_observed", "inferred", "unknown"},
                f"{label}.evidence_status is required")
        _source_location(wall.get("source_location"), label + ".source_location")
        _confidence(wall.get("confidence"), label + ".confidence")
        thickness = wall.get("thickness")
        require(isinstance(thickness, dict), f"{label}.thickness must state known/unknown")
        require(thickness.get("status") in {"known", "unknown"}, f"{label}.thickness.status is invalid")
        if thickness.get("status") == "known":
            value = _number(thickness.get("value"), label + ".thickness.value")
            require(value > 0 and thickness.get("units") in {"mm", "m"},
                    f"{label}.thickness must be positive and expressed in mm or m")
        else:
            require(thickness.get("value") is None, f"{label}: unknown wall thickness cannot contain a guessed value")

    spaces = geometry.get("spaces")
    require(isinstance(spaces, list) and spaces, f"{prefix}.spaces must be a non-empty array")
    space_ids: set[str] = set()
    space_levels: dict[str, str] = {}
    for index, space in enumerate(spaces):
        label = f"{prefix}.spaces[{index}]"
        require(isinstance(space, dict), f"{label} must be an object")
        space_id = str(space.get("id") or "").strip()
        require(space_id and space_id not in space_ids, f"{label} has a missing or duplicate id")
        space_ids.add(space_id)
        space_level_id = str(space.get("level_id") or "")
        _require_level_source(space_level_id, space.get("source_location"), label)
        space_levels[space_id] = space_level_id
        require(space.get("room_type") in ROOM_TYPES, f"{label}.room_type is unsupported")
        require(isinstance(space.get("label"), str), f"{label}.label must be a string")
        _points(space.get("polygon"), label + ".polygon", 3)
        require(space.get("evidence_status") in {"directly_observed", "inferred", "unknown"},
                f"{label}.evidence_status is required")
        _source_location(space.get("source_location"), label + ".source_location")
        _confidence(space.get("confidence"), label + ".confidence")
        area = space.get("area")
        require(isinstance(area, dict) and area.get("status") in {"known", "unknown"},
                f"{label}.area must state known/unknown")
        if area.get("status") == "known":
            area_value = _number(area.get("value"), label + ".area.value")
            require(area_value > 0 and area.get("units") in {"m2", "mm2"},
                    f"{label}.area must be positive and use m2 or mm2")
        else:
            require(area.get("value") is None, f"{label}: unknown room area cannot contain a guessed value")
        adjacent = space.get("adjacent_space_ids")
        require(isinstance(adjacent, list) and all(isinstance(item, str) for item in adjacent),
                f"{label}.adjacent_space_ids must be a string array")

    require(all(set(space.get("adjacent_space_ids") or []).issubset(space_ids) for space in spaces),
            f"{prefix}: room adjacency references an unknown space")
    for space in spaces:
        for adjacent_id in space.get("adjacent_space_ids") or []:
            require(space_levels[space["id"]] == space_levels[adjacent_id], f"{prefix}: room adjacency cannot cross building levels; use a stair connection")

    openings = geometry.get("openings")
    require(isinstance(openings, list), f"{prefix}.openings must be an array, including when empty")
    opening_ids: set[str] = set()
    for index, opening in enumerate(openings):
        label = f"{prefix}.openings[{index}]"
        require(isinstance(opening, dict), f"{label} must be an object")
        opening_id = str(opening.get("id") or "").strip()
        require(opening_id and opening_id not in opening_ids, f"{label} has a missing or duplicate id")
        opening_ids.add(opening_id)
        opening_level_id = str(opening.get("level_id") or "")
        _require_level_source(opening_level_id, opening.get("source_location"), label)
        require(opening.get("kind") in OPENING_TYPES, f"{label}.kind is unsupported")
        require(opening.get("host_wall_id") in wall_ids, f"{label} must reference an identified host wall")
        require(opening_level_id == wall_levels[opening["host_wall_id"]], f"{label}: opening level must match its host wall level")
        _point(opening.get("position"), label + ".position")
        width = opening.get("width")
        require(isinstance(width, dict) and width.get("status") in {"known", "unknown"},
                f"{label}.width must state known/unknown")
        if width.get("status") == "known":
            amount = _number(width.get("value"), label + ".width.value")
            require(amount > 0 and width.get("units") in {"mm", "m"},
                    f"{label}.width must be positive and use mm or m")
        else:
            require(width.get("value") is None, f"{label}: unknown opening width cannot contain a guessed value")
        connections = opening.get("connects_space_ids")
        require(isinstance(connections, list) and all(item in space_ids for item in connections),
                f"{label}.connects_space_ids must reference known spaces")
        require(all(space_levels[item] == opening_level_id for item in connections), f"{label}: an opening cannot connect spaces on different building levels")
        require(opening.get("evidence_status") in {"directly_observed", "inferred", "unknown"},
                f"{label}.evidence_status is required")
        _source_location(opening.get("source_location"), label + ".source_location")
        _confidence(opening.get("confidence"), label + ".confidence")

    stairs = geometry.get("staircases")
    require(isinstance(stairs, list), f"{prefix}.staircases must be an array, including when none are visible")
    stair_ids: set[str] = set()
    stair_level_pairs: dict[str, tuple[str, str]] = {}
    for index, stair in enumerate(stairs):
        label = f"{prefix}.staircases[{index}]"
        require(isinstance(stair, dict), f"{label} must be an object")
        stair_id = str(stair.get("id") or "").strip()
        require(stair_id and stair_id not in stair_ids, f"{label} has a missing or duplicate id")
        stair_ids.add(stair_id)
        from_level_id = str(stair.get("from_level_id") or "")
        to_level_id = str(stair.get("to_level_id") or "")
        require(from_level_id in level_ids and to_level_id in level_ids, f"{label}: stair from/to levels must reference declared building levels")
        require(from_level_id != to_level_id, f"{label}: a stair must connect two distinct building levels")
        stair_level_pairs[stair_id] = (from_level_id, to_level_id)
        _source_location(stair.get("source_location"), label + ".source_location")
        stair_sheet = stair["source_location"]["sheet_id"]
        require(stair_sheet in {frame_sheets[level_frames[from_level_id]], frame_sheets[level_frames[to_level_id]]},
                f"{label}: stair source sheet must belong to one of its endpoint levels")
        require(stair.get("type") in STAIR_TYPES, f"{label}.type is unsupported")
        _point(stair.get("start_point"), label + ".start_point")
        _point(stair.get("termination_point"), label + ".termination_point")
        require(stair.get("travel_direction") in {"up", "down", "left", "right", "unknown"},
                f"{label}.travel_direction is required")
        flights = stair.get("flights")
        require(isinstance(flights, list) and flights, f"{label}.flights must contain at least one flight")
        flight_levels: set[str] = set()
        for flight_index, flight in enumerate(flights):
            flight_label = f"{label}.flights[{flight_index}]"
            require(isinstance(flight, dict), f"{flight_label} must be an object")
            flight_level_id = str(flight.get("level_id") or "")
            require(flight_level_id in {from_level_id, to_level_id}, f"{flight_label}.level_id must be one of the stair endpoint levels")
            flight_levels.add(flight_level_id)
            _require_level_source(flight_level_id, flight.get("source_location"), flight_label)
            _points(flight.get("path"), f"{flight_label}.path", 2)
        require(flight_levels == {from_level_id, to_level_id}, f"{label}: stair flights must be represented on both endpoint levels")
        landings = stair.get("landings")
        require(isinstance(landings, list), f"{label}.landings must be an array")
        landing_levels: set[str] = set()
        for landing_index, landing in enumerate(landings):
            landing_label = f"{label}.landings[{landing_index}]"
            require(isinstance(landing, dict), f"{landing_label} must be an object")
            landing_level_id = str(landing.get("level_id") or "")
            require(landing_level_id in {from_level_id, to_level_id}, f"{landing_label}.level_id must be one of the stair endpoint levels")
            landing_levels.add(landing_level_id)
            _require_level_source(landing_level_id, landing.get("source_location"), landing_label)
            _points(landing.get("polygon"), f"{landing_label}.polygon", 3)
        require(landing_levels == {from_level_id, to_level_id}, f"{label}: stair landings must be represented on both endpoint levels")
        require(stair.get("evidence_status") in {"directly_observed", "inferred", "unknown"},
                f"{label}.evidence_status is required")
        _source_location(stair.get("source_location"), label + ".source_location")
        _confidence(stair.get("confidence"), label + ".confidence")

    dimensions = geometry.get("dimensions")
    require(isinstance(dimensions, list), f"{prefix}.dimensions must be an array, including when none are legible")
    for index, dimension in enumerate(dimensions):
        label = f"{prefix}.dimensions[{index}]"
        require(isinstance(dimension, dict), f"{label} must be an object")
        require(dimension.get("status") in {"visible", "illegible", "not_present"},
                f"{label}.status is invalid")
        dimension_level_id = str(dimension.get("level_id") or "")
        _require_level_source(dimension_level_id, dimension.get("source_location"), label)
        if dimension.get("status") == "visible":
            require(str(dimension.get("text") or "").strip(), f"{label}.text is required for visible dimensions")
        else:
            require(dimension.get("text") in (None, ""), f"{label}: illegible/not-present dimension cannot fabricate text")
        _source_location(dimension.get("source_location"), label + ".source_location")
        _confidence(dimension.get("confidence"), label + ".confidence")

    circulation = geometry.get("circulation_graph")
    require(isinstance(circulation, dict), f"{prefix}.circulation_graph is required")
    nodes = circulation.get("nodes")
    edges = circulation.get("edges")
    require(isinstance(nodes, list) and isinstance(edges, list), f"{prefix}.circulation_graph nodes/edges must be arrays")
    require(set(str(node) for node in nodes).issubset(space_ids), f"{prefix}: circulation graph contains an unknown room node")
    for index, edge in enumerate(edges):
        label = f"{prefix}.circulation_graph.edges[{index}]"
        require(isinstance(edge, dict), f"{label} must be an object")
        from_space_id = edge.get("from_space_id")
        to_space_id = edge.get("to_space_id")
        require(from_space_id in space_ids and to_space_id in space_ids, f"{label}: circulation edge references an unknown room")
        connection_type = edge.get("connection_type")
        if connection_type == "opening":
            require(edge.get("opening_id") in opening_ids, f"{label}: opening connection must cite an identified opening")
            require(space_levels[from_space_id] == space_levels[to_space_id], f"{label}: opening circulation cannot cross building levels")
            opening = next(item for item in openings if item["id"] == edge["opening_id"])
            require({from_space_id, to_space_id}.issubset(set(opening.get("connects_space_ids") or [])), f"{label}: opening does not connect the referenced spaces")
        elif connection_type == "stair":
            stair_id = edge.get("staircase_id")
            require(stair_id in stair_level_pairs, f"{label}: cross-level circulation must cite an identified staircase")
            from_level, to_level = stair_level_pairs[stair_id]
            require({space_levels[from_space_id], space_levels[to_space_id]} == {from_level, to_level}, f"{label}: stair connection does not match the referenced spaces' building levels")
        else:
            raise ValueError(f"{label}.connection_type must be opening or stair")

    unknowns = geometry.get("unknowns")
    require(isinstance(unknowns, list) and all(isinstance(item, str) and item.strip() for item in unknowns),
            f"{prefix}.unknowns must explicitly record unresolved items")
    return {
        "level_count": len(levels),
        "wall_count": len(walls),
        "space_count": len(spaces),
        "opening_count": len(openings),
        "staircase_count": len(stairs),
        "dimension_count": len(dimensions),
    }


def load_source_register(root: Path) -> tuple[dict[str, Any], str]:
    path = root / SOURCE_REGISTER_PATH.name
    if not path.is_file():
        raise FileNotFoundError(f"Dataset source-rights register is missing: {path}")
    raw = path.read_bytes()
    register = json.loads(raw.decode("utf-8"))
    require(register.get("schema_version") == "nextai.phase3.architecture-reference-source-register.v1",
            "Architecture source register schema mismatch")
    return register, sha256_bytes(raw)


def validate_architecture_record(record: dict[str, Any], root: Path, source_register: dict[str, Any]) -> dict[str, Any]:
    rid = str(record.get("record_id") or "<missing>")
    require(record.get("task_family") == ARCHITECTURE_TASK, f"{rid}: only architectural_plan_interpretation is admitted")
    require(record.get("discipline") == "architecture", f"{rid}: architecture discipline is required")
    require(record.get("reference_group", {}).get("family") == ARCHITECTURE_FAMILY,
            f"{rid}: reference group must be architectural_building")
    require(record.get("native_execution_claim") is False, f"{rid}: planning records cannot claim native execution")

    rights = record.get("source_rights")
    require(isinstance(rights, dict), f"{rid}: source_rights is required")
    source_id = str(rights.get("source_id") or "")
    source = next((item for item in source_register.get("sources", []) if item.get("id") == source_id), None)
    require(source is not None, f"{rid}: source_id is not present in the versioned rights register")
    require(source.get("admission_status") == "APPROVED_FOR_TRAINING" and source.get("training_allowed") is True,
            f"{rid}: source {source_id} has not been approved for training")
    require(rights.get("permission_status") == "approved_for_training",
            f"{rid}: rights permission_status is not approved_for_training")
    require(rights.get("commercial_training_allowed") is True,
            f"{rid}: commercial training permission must be explicit")
    license_id = str(rights.get("license_spdx") or "")
    require(license_id in ALLOWED_LICENSES, f"{rid}: license is not admitted for architecture training")
    require(license_id == source.get("approved_license_spdx"),
            f"{rid}: record licence does not match the approved source register")
    require(str(rights.get("license_evidence_url") or "").startswith("https://"),
            f"{rid}: a public HTTPS licence/permission evidence URL is required")
    source_sha = str(rights.get("source_file_sha256") or "").lower()
    require(len(source_sha) == 64 and all(char in "0123456789abcdef" for char in source_sha),
            f"{rid}: original source file SHA-256 must be a valid 64-character digest")
    source_rel = Path(str(rights.get("source_file_path") or ""))
    require(source_rel.parts and not source_rel.is_absolute() and ".." not in source_rel.parts,
            f"{rid}: source_file_path must be a safe relative path")
    source_path = (root / source_rel).resolve()
    try:
        source_path.relative_to(root.resolve())
    except ValueError as exc:
        raise ValueError(f"{rid}: source_file_path escapes the dataset root") from exc
    require(source_path.is_file(), f"{rid}: original source file is missing: {source_rel}")
    require(sha256_file(source_path) == source_sha,
            f"{rid}: original source file SHA-256 mismatch")
    require(str(rights.get("source_project_id") or "").strip(),
            f"{rid}: source_project_id is required for split leakage protection")
    require(str(rights.get("source_version") or "").strip(),
            f"{rid}: exact source version/revision is required")
    approved_files = source.get("approved_source_files")
    require(isinstance(approved_files, list),
            f"{rid}: source register must contain exact approved_source_files entries")
    matching_approved_files = [
        item for item in approved_files
        if isinstance(item, dict)
        and item.get("source_project_id") == rights["source_project_id"]
        and item.get("source_version") == rights["source_version"]
        and item.get("source_file_path") == rights["source_file_path"]
        and str(item.get("source_file_sha256") or "").lower() == source_sha
    ]
    require(len(matching_approved_files) == 1,
            f"{rid}: original file/project/version is not individually approved in the source register")
    require(str(rights.get("source_file_sha256") or "").strip(),
            f"{rid}: original source file SHA-256 is required")
    require(str(rights.get("attribution") or "").strip(),
            f"{rid}: required attribution text is missing")
    require(str(rights.get("reviewer") or "").strip(),
            f"{rid}: rights reviewer is required")
    reviewed_at = rights.get("reviewed_at")
    try:
        parsed = datetime.fromisoformat(str(reviewed_at).replace("Z", "+00:00"))
        require(parsed.tzinfo is not None, f"{rid}: rights review timestamp needs a timezone")
    except (TypeError, ValueError):
        raise ValueError(f"{rid}: rights review timestamp is invalid")

    geometry_summary = validate_architectural_geometry(record.get("architectural_geometry"), rid)
    return {
        "record_id": rid,
        "host": record["host"],
        "split": record["split"],
        "group_id": record["reference_group"]["id"],
        "source_project_id": rights["source_project_id"],
        "source_id": source_id,
        "source_file_sha256": rights["source_file_sha256"],
        "source_file_path": rights["source_file_path"],
        "geometry_sha256": sha256_bytes(canonical_json(record["architectural_geometry"]).encode("utf-8")),
        "rights_sha256": sha256_bytes(canonical_json(rights).encode("utf-8")),
        **geometry_summary,
    }


def validate_architecture_operator_dataset(
    root: Path,
    *,
    require_full_training_coverage: bool = True,
    require_passing_manifest: bool = True,
) -> dict[str, Any]:
    root = root.resolve()
    manifest_path = root / "dataset_manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError("Architecture-only dataset_manifest.json is missing")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    profile_sha = sha256_file(PROFILE_PATH)
    require(manifest.get("architecture_profile_schema") == PROFILE["schema_version"],
            "Architecture-only dataset profile schema mismatch")
    require(manifest.get("architecture_profile_sha256") == profile_sha,
            "Architecture-only profile hash mismatch")
    register, register_sha = load_source_register(root)
    require(register_sha == sha256_file(SOURCE_REGISTER_PATH),
            "Dataset rights register does not match the exact reviewed repository source register")
    require(manifest.get("source_register_sha256") == register_sha,
            "Architecture source-rights register hash mismatch")
    if require_passing_manifest:
        require(manifest.get("status") == "PASS", "Architecture-only dataset manifest is not PASS")
        digest_path = manifest_path.with_name("dataset_manifest.sha256")
        require(digest_path.is_file(), "Architecture-only manifest SHA-256 sidecar is missing")
        require(digest_path.read_text(encoding="ascii").strip().lower() == sha256_file(manifest_path),
                "Architecture-only manifest SHA-256 mismatch")
        require(manifest.get("architecture_only") is True, "Manifest does not declare architecture-only scope")
        require(manifest.get("native_execution_claimed") is False, "Planning manifest cannot claim native execution")

    base = validate_dataset(
        root,
        require_full_training_coverage=False,
        require_passing_manifest=require_passing_manifest,
    )
    require(manifest.get("architecture_only") is True, "Manifest must declare architecture_only=true")
    require(manifest.get("task_family") == ARCHITECTURE_TASK,
            "Manifest task_family must be architectural_plan_interpretation")
    require(set(manifest.get("excluded_task_families") or []) == set(PROFILE["excluded_task_families"]),
            "Manifest excluded task families must match the architecture-only profile")
    records: list[dict[str, Any]] = []
    group_records: dict[str, list[dict[str, Any]]] = defaultdict(list)
    project_splits: dict[str, str] = {}
    for split in SPLITS:
        path = root / f"{split}.jsonl"
        for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            record = json.loads(line)
            checked = validate_architecture_record(record, root, register)
            require(checked["split"] == split, f"{path}:{line_no}: split mismatch")
            project_key = checked["source_id"] + ":" + checked["source_project_id"]
            previous_split = project_splits.setdefault(project_key, split)
            require(previous_split == split, f"Source project leakage across splits: {project_key}")
            group_records[checked["group_id"]].append(checked)
            records.append(checked)

    for group_id, members in group_records.items():
        require(len(members) == 4, f"{group_id}: architecture group must have exactly four host records")
        require({item["host"] for item in members} == EXPECTED_HOSTS,
                f"{group_id}: all four independent host records are required")
        first = members[0]
        for member in members[1:]:
            for key in ("split", "source_project_id", "source_id", "source_file_sha256", "source_file_path", "geometry_sha256", "rights_sha256"):
                require(member[key] == first[key], f"{group_id}: host records disagree on {key}")

    split_counts = {split: sum(1 for item in records if item["split"] == split) for split in SPLITS}
    group_counts = {split: sum(1 for group_id, members in group_records.items() if members[0]["split"] == split) for split in SPLITS}
    if require_full_training_coverage:
        require(split_counts == EXPECTED_SPLIT_COUNTS,
                f"Architecture split counts mismatch: {split_counts} != {EXPECTED_SPLIT_COUNTS}")
        require(group_counts == EXPECTED_GROUP_COUNTS,
                f"Architecture group counts mismatch: {group_counts} != {EXPECTED_GROUP_COUNTS}")
        require(len({item["source_project_id"] for item in records if item["split"] == "test"}) >= EXPECTED_GROUP_COUNTS["test"],
                "Held-out architectural projects are not independent")
    else:
        require(all(split_counts[split] > 0 for split in SPLITS), "All architecture splits must be non-empty")
        require(all(group_counts[split] > 0 for split in SPLITS), "All architecture splits must contain whole building groups")

    family_counts = manifest.get("family_group_counts") or {}
    for split in SPLITS:
        split_families = family_counts.get(split) or {}
        require(int(split_families.get(ARCHITECTURE_FAMILY, 0)) == group_counts[split],
                f"{split}: manifest architectural family count does not match actual groups")
        require(sum(int(value) for value in split_families.values()) == group_counts[split],
                f"{split}: non-architectural group families are present")
    return {
        "status": "PASS",
        "scope": "architecture_only",
        "evidence_class": "planning_supervision",
        "record_counts": split_counts,
        "reference_group_counts": group_counts,
        "host_counts": base["host_counts"],
        "all_groups_paired_across_four_hosts": True,
        "source_project_split_leakage": False,
        "source_rights_register_sha256": register_sha,
        "architecture_profile_sha256": profile_sha,
        "record_geometry_counts": {
            key: sum(int(item[key]) for item in records)
            for key in ("level_count", "wall_count", "space_count", "opening_count", "staircase_count", "dimension_count")
        },
        "native_execution_claimed": False,
    }


def _write_exclusive(path: Path, payload: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(payload)
            handle.flush()
            os.fsync(handle.fileno())
    except Exception:
        path.unlink(missing_ok=True)
        raise


def build_architecture_manifest(root: Path) -> dict[str, Any]:
    root = root.resolve()
    manifest_path = root / "dataset_manifest.json"
    sidecar_path = root / "dataset_manifest.sha256"
    if manifest_path.exists() or sidecar_path.exists():
        raise FileExistsError("Architecture manifests are write-once; create a new versioned dataset directory")
    source_register_dest = root / SOURCE_REGISTER_PATH.name
    if not source_register_dest.exists():
        import shutil
        shutil.copy2(SOURCE_REGISTER_PATH, source_register_dest)
    register, register_sha = load_source_register(root)

    split_counts: dict[str, int] = {}
    group_counts: dict[str, int] = {}
    source_hashes: dict[str, str] = {}
    family_counts: dict[str, dict[str, int]] = {}
    known_families = sorted(json.loads((HERE / "phase3_training_budget.v1.json").read_text(encoding="utf-8"))
                            ["planning_supervision"]["reference_group_family_hosts"])
    for split in SPLITS:
        path = root / f"{split}.jsonl"
        if not path.is_file():
            raise FileNotFoundError(f"Missing architecture {split}.jsonl")
        source_hashes[split] = sha256_file(path)
        groups: dict[str, str] = {}
        count = 0
        for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if not line.strip():
                continue
            record = json.loads(line)
            validate_record(record, root)
            checked = validate_architecture_record(record, root, register)
            require(checked["split"] == split, f"{path}:{line_number}: split mismatch")
            groups[checked["group_id"]] = ARCHITECTURE_FAMILY
            count += 1
        split_counts[split] = count
        group_counts[split] = len(groups)
        family_counts[split] = {family: int(sum(1 for value in groups.values() if value == family))
                                for family in known_families}

    if split_counts != EXPECTED_SPLIT_COUNTS or group_counts != EXPECTED_GROUP_COUNTS:
        raise ValueError(
            "Architecture-only corpus is not at the complete 6,000-step target: "
            + json.dumps({"records": split_counts, "groups": group_counts}, sort_keys=True)
        )

    manifest: dict[str, Any] = {
        "schema_version": SCHEMA,
        "architecture_profile_schema": PROFILE["schema_version"],
        "architecture_profile_sha256": sha256_file(PROFILE_PATH),
        "source_register_sha256": register_sha,
        "architecture_only": True,
        "task_family": ARCHITECTURE_TASK,
        "excluded_task_families": sorted(PROFILE["excluded_task_families"]),
        "status": "PENDING_VALIDATION",
        "evidence_class": "planning_supervision",
        "native_execution_claimed": False,
        "full_training_coverage": False,
        "immutable": True,
        "integrity": {"algorithm": "sha256", "sidecar": "dataset_manifest.sha256",
                      "write_policy": "write_once_new_versioned_directory_for_changes"},
        "split_counts": split_counts,
        "group_counts": group_counts,
        "family_group_counts": family_counts,
        "source_split_sha256": source_hashes,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "builder": "architecture_operator_dataset.py",
    }
    pending = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    _write_exclusive(manifest_path, pending)
    try:
        summary = validate_architecture_operator_dataset(
            root, require_full_training_coverage=True, require_passing_manifest=False
        )
        manifest["status"] = "PASS"
        manifest["data_fingerprint"] = hashlib.sha256(
            "".join(source_hashes[split] for split in sorted(SPLITS)).encode("ascii")
        ).hexdigest()
        manifest["architecture_validation_summary"] = summary
        final = (json.dumps(manifest, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        fd, temp_name = tempfile.mkstemp(prefix="architecture-manifest.", suffix=".tmp", dir=root)
        temporary = Path(temp_name)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(final)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, manifest_path)
        finally:
            temporary.unlink(missing_ok=True)
        _write_exclusive(sidecar_path, (sha256_bytes(final) + "\n").encode("ascii"))
        verified = validate_architecture_operator_dataset(root, require_full_training_coverage=True)
        if verified != summary:
            raise RuntimeError("Architecture manifest readback changed the validation summary")
        return manifest
    except Exception:
        if manifest_path.is_file():
            try:
                if json.loads(manifest_path.read_text(encoding="utf-8")).get("status") == "PENDING_VALIDATION":
                    manifest_path.unlink()
            except Exception:
                pass
        sidecar_path.unlink(missing_ok=True)
        raise


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", required=True, type=Path)
    parser.add_argument("--build-manifest", action="store_true")
    parser.add_argument("--allow-incomplete-for-audit", action="store_true",
                        help="Only inspect current records; never creates a training-ready PASS manifest.")
    args = parser.parse_args()
    if args.build_manifest:
        result = build_architecture_manifest(args.data_dir)
    else:
        result = validate_architecture_operator_dataset(
            args.data_dir,
            require_full_training_coverage=not args.allow_incomplete_for_audit,
        )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
