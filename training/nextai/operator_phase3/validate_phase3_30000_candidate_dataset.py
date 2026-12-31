#!/usr/bin/env python3
"""Fail-closed validator and immutable manifest builder for the 30k Phase 3 corpus.

This is deliberately separate from the active 6,000-step dataset path. It validates
15,000 source-backed, human-reviewed planning records and 3,915 paired reference
groups. A PASS manifest is necessary but does not itself authorize a Kaggle run.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from PIL import Image

from validate_action_plan_dataset import (
    _validate_catalogue,
    _validate_visual_inputs,
    reference_bundle_sha256,
    requirements_sha256,
    sha256_file,
    tool_catalogue_sha256,
)
from validate_engineering_discipline_code_basis import validate_engineering_discipline_code_basis
from validate_structural_orchestration import validate_structural_calculation_request
from validate_structural_calculation_result import validate_structural_calculation_result
from validate_structural_native_drawing_plan import validate_structural_native_drawing_plan

HERE = Path(__file__).resolve().parent
CANDIDATE_PATH = HERE / "phase3_training_30000_candidate.v1.json"
RECORD_SCHEMA_PATH = HERE / "phase3_training_30000_candidate_record.v1.schema.json"
MANIFEST_SCHEMA_PATH = HERE / "phase3_training_30000_candidate_dataset_manifest.v1.schema.json"
FAMILY_HOSTS = {
    "tool_capability_grounding": {"autocad", "revit", "freecad", "bimcraft"},
    "architectural_building": {"autocad", "revit", "freecad", "bimcraft"},
    "architectural_edit_building": {"autocad", "revit", "freecad", "bimcraft"},
    "structural_calculation_request_building": {"autocad", "revit", "freecad", "bimcraft"},
    "structural_detailing_building": {"autocad", "revit", "freecad", "bimcraft"},
    "electrical_building": {"autocad", "revit", "freecad", "bimcraft"},
    "plumbing_building": {"autocad", "revit", "freecad", "bimcraft"},
    "coordinated_mep_building": {"autocad", "revit", "freecad", "bimcraft"},
    "mechanical_component_assembly": {"autocad", "freecad"},
    "edit_recovery_planning": {"autocad", "revit", "freecad", "bimcraft"},
    "integrated_operator_planning": {"autocad", "revit", "freecad", "bimcraft"},
}
SPLITS = ("train", "validation", "test")
REQUIRED_SHEET_TYPES = {
    "tool_capability_grounding": set(),
    "architectural_building": {"ground_floor_architectural_plan", "upper_floor_architectural_plan"},
    "architectural_edit_building": {"ground_floor_architectural_plan", "native_application_state_snapshot"},
    "structural_calculation_request_building": {
        "ground_floor_architectural_plan", "structural_foundation_plan",
        "structural_column_layout", "structural_beam_framing_plan",
        "structural_slab_layout", "structural_sections_and_details",
    },
    "structural_detailing_building": {
        "ground_floor_architectural_plan", "structural_foundation_plan",
        "structural_column_layout", "structural_beam_framing_plan",
        "structural_slab_layout", "structural_sections_and_details",
        "structural_reinforcement_details", "structural_bar_bending_schedule",
    },
    "electrical_building": {"ground_floor_electrical_plan", "upper_floor_electrical_plan"},
    "plumbing_building": {"ground_floor_plumbing_plan", "upper_floor_plumbing_plan"},
    "coordinated_mep_building": {
        "ground_floor_architectural_plan", "upper_floor_architectural_plan",
        "ground_floor_electrical_plan", "upper_floor_electrical_plan",
        "ground_floor_hvac_mechanical_services_plan", "upper_floor_hvac_mechanical_services_plan",
        "ground_floor_plumbing_plan", "upper_floor_plumbing_plan",
    },
    "mechanical_component_assembly": {"dimensioned_orthographic"},
    "edit_recovery_planning": set(),
    "integrated_operator_planning": {
        "ground_floor_architectural_plan", "upper_floor_architectural_plan",
        "ground_floor_electrical_plan", "upper_floor_electrical_plan",
        "ground_floor_hvac_mechanical_services_plan", "upper_floor_hvac_mechanical_services_plan",
        "ground_floor_plumbing_plan", "upper_floor_plumbing_plan",
        "structural_foundation_plan", "structural_column_layout",
        "structural_beam_framing_plan", "structural_slab_layout",
    },
}
REQUIRED_CODE_DISCIPLINES = {
    "architectural_building": {"architecture"},
    "architectural_edit_building": {"architecture"},
    "structural_calculation_request_building": {"structural"},
    "structural_detailing_building": {"structural"},
    "electrical_building": {"electrical"},
    "plumbing_building": {"plumbing"},
    "coordinated_mep_building": {"electrical", "plumbing", "hvac", "mechanical_building_services"},
    "mechanical_component_assembly": {"mechanical_component"},
    "integrated_operator_planning": {
        "architecture", "structural", "electrical", "plumbing", "hvac",
        "mechanical_building_services", "mechanical_component",
    },
}
ELECTRICAL_COVERAGE = {
    "lighting_fixture", "switch", "power_outlet", "distribution_board",
    "circuit", "cable_or_conduit_route", "earthing",
}
PLUMBING_COVERAGE = {
    "cold_hot_water_supply", "soil_waste_vent", "sanitary_drainage",
    "rainwater_site_drainage", "fixture_valve_cleanout", "riser_connection",
}
HVAC_COVERAGE = {
    "plant_equipment", "duct_fitting", "damper_diffuser", "mechanical_pipework",
    "service_access_clearance", "multi_level_route",
}
BBS_TYPES = {"top", "bottom", "main", "distribution", "stirrup", "link", "tie", "other"}


def _fail(message: str) -> None:
    raise ValueError(message)


def canonical_json(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def canonical_sha(value: Any) -> str:
    return hashlib.sha256(canonical_json(value)).hexdigest()


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        _fail(f"cannot read JSON file {path}: {exc}")
    if not isinstance(value, dict):
        _fail(f"JSON file must contain an object: {path}")
    return value


def _timestamp(value: str, label: str) -> None:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        _fail(label + " must be a valid ISO-8601 timestamp")
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        _fail(label + " must include a timezone")


def _asset_path(root: Path, relative: str, label: str) -> Path:
    path = (root / relative).resolve()
    try:
        path.relative_to(root.resolve())
    except ValueError:
        _fail(label + " path escapes the candidate dataset directory")
    if not path.is_file():
        _fail(label + " file does not exist")
    return path


def _validate_rights_and_review(record: dict[str, Any], root: Path, image_hashes: list[str]) -> None:
    rid = record["record_id"]
    rights = record["source_rights"]
    if rights["training_use_authorized"] is not True:
        _fail(rid + ": source rights do not authorize training use")
    _timestamp(rights["reviewed_at"], rid + ": source-rights review timestamp")
    rights_evidence = _asset_path(root, rights["authorization_evidence_path"], rid + ": source-rights evidence")
    if sha256_file(rights_evidence) != rights["authorization_evidence_sha256"]:
        _fail(rid + ": source-use authorization evidence SHA-256 mismatch")
    expected_assets = set(image_hashes)
    observation = record.get("host_ui_observation")
    if observation:
        expected_assets.add(observation["sha256"])
    if set(rights["covered_asset_sha256s"]) != expected_assets:
        _fail(rid + ": source-rights authorization does not cover the exact reference/UI image assets")
    review = record["review"]
    _timestamp(review["reviewed_at"], rid + ": reviewer timestamp")
    review_evidence = _asset_path(root, review["review_artifact_path"], rid + ": human-review evidence")
    if sha256_file(review_evidence) != review["review_artifact_sha256"]:
        _fail(rid + ": human review artifact SHA-256 mismatch")

def _validate_action_targets(record: dict[str, Any], tool_index: dict[str, dict[str, Any]]) -> None:
    rid = record["record_id"]
    actions = record["proposed_actions"]
    disposition = record["planning_disposition"]
    if disposition["mutation_permitted"] is not False:
        _fail(f"{rid}: planning-supervision records must never authorize native mutation")
    if actions:
        if disposition["status"] != "actions_proposed":
            _fail(f"{rid}: non-empty proposed_actions require actions_proposed disposition")
    else:
        if disposition["status"] != "requires_clarification":
            _fail(f"{rid}: empty proposed_actions require requires_clarification disposition")
        if not record["interpretation"]["unknowns"] or not disposition["clarification_questions"]:
            _fail(f"{rid}: clarification-only record must state unknowns and specific questions")
        return
    seen: set[str] = set()
    for action in actions:
        action_id = action["action_id"]
        if action_id in seen:
            _fail(f"{rid}: duplicate action_id {action_id}")
        for dependency in action["depends_on"]:
            if dependency not in seen:
                _fail(f"{rid}: action {action_id} dependency {dependency} must refer to an earlier action")
        tool = tool_index.get(action["tool_id"])
        if tool is None:
            _fail(f"{rid}: proposed action references unknown native tool {action['tool_id']}")
        errors = list(Draft202012Validator(tool["input_schema"]).iter_errors(action["arguments"]))
        if errors:
            _fail(f"{rid}: action {action_id} arguments fail the exact host schema: " + "; ".join(error.message for error in errors[:5]))
        seen.add(action_id)


def _validate_opening_inventory(record: dict[str, Any]) -> set[str]:
    openings = record["family_payload"].get("openings")
    if not isinstance(openings, list) or not openings:
        _fail(record["record_id"] + ": architectural records need a source-backed opening inventory")
    ids: set[str] = set()
    opening_types: set[str] = set()
    for opening in openings:
        element_id = str(opening.get("element_id") or "")
        if not element_id or element_id in ids:
            _fail(record["record_id"] + ": opening element IDs must be present and unique")
        ids.add(element_id)
        if opening.get("opening_type") not in {"door", "window"}:
            _fail(record["record_id"] + ": every opening must be classified as door or window, never an ambiguous generic opening")
        opening_types.add(opening["opening_type"])
        for field in ("wall_host_id", "source_sheet_id", "source_location", "recognition_evidence"):
            if not opening.get(field):
                _fail(record["record_id"] + ": opening is missing " + field)
        evidence = opening["recognition_evidence"]
        if not any(evidence.get(key) for key in ("symbol", "annotation", "native_category", "opening_geometry")):
            _fail(record["record_id"] + ": door/window classification needs symbol, annotation, native category or opening geometry evidence")
    return opening_types


def _validate_architectural_topology(record: dict[str, Any]) -> set[str]:
    rid = record["record_id"]
    payload = record["family_payload"]
    rooms = payload.get("rooms")
    walls = payload.get("walls")
    openings = payload.get("openings")
    if not isinstance(rooms, list) or not rooms:
        _fail(rid + ": architectural topology requires a source-backed room inventory")
    if not isinstance(walls, list) or not walls:
        _fail(rid + ": architectural topology requires a source-backed wall inventory")
    if not isinstance(openings, list) or not openings:
        _fail(rid + ": architectural topology requires a source-backed opening inventory")

    room_by_id: dict[str, dict[str, Any]] = {}
    for room in rooms:
        room_id = str(room.get("room_id") or "")
        if not room_id or room_id in room_by_id:
            _fail(rid + ": room IDs must be present and unique")
        for key in ("level_id", "source_sheet_id", "source_location", "room_use"):
            if not room.get(key):
                _fail(rid + ": source-backed room is missing " + key)
        room_by_id[room_id] = room

    wall_by_id: dict[str, dict[str, Any]] = {}
    derived_adjacency: dict[str, set[str]] = {room_id: set() for room_id in room_by_id}
    for wall in walls:
        wall_id = str(wall.get("wall_id") or "")
        if not wall_id or wall_id in wall_by_id:
            _fail(rid + ": wall IDs must be present and unique")
        for key in ("level_id", "source_sheet_id", "source_location", "wall_kind"):
            if not wall.get(key):
                _fail(rid + ": source-backed wall is missing " + key)
        if wall["wall_kind"] not in {"internal", "external", "party", "retaining_or_site"}:
            _fail(rid + ": unsupported wall_kind in architectural topology")
        room_a = wall.get("room_a_id")
        room_b = wall.get("room_b_id")
        if room_a not in room_by_id or (room_b is not None and room_b not in room_by_id):
            _fail(rid + ": wall room relationship must reference existing room IDs")
        if room_a == room_b:
            _fail(rid + ": a wall cannot have the same room on both sides")
        if wall["wall_kind"] == "internal" and room_b is None:
            _fail(rid + ": an internal wall must separate two identified rooms")
        if wall["wall_kind"] in {"external", "party"} and room_b is not None:
            _fail(rid + ": external/party wall must identify the outside/adjacent property separately, not as an internal room")
        if room_b is not None:
            derived_adjacency[room_a].add(room_b)
            derived_adjacency[room_b].add(room_a)
        wall_by_id[wall_id] = wall

    for room_id, room in room_by_id.items():
        declared = room.get("adjacent_room_ids")
        if not isinstance(declared, list) or len(declared) != len(set(declared)):
            _fail(rid + ": every room must declare a unique adjacent_room_ids list")
        if set(declared) != derived_adjacency[room_id]:
            _fail(rid + ": room adjacency does not match the source-backed wall topology for " + room_id)

    for opening in openings:
        opening_id = opening["element_id"]
        host_id = opening["wall_host_id"]
        wall = wall_by_id.get(host_id)
        if wall is None:
            _fail(rid + ": opening " + opening_id + " references a wall host absent from the wall inventory")
        if opening.get("level_id") != wall["level_id"]:
            _fail(rid + ": opening " + opening_id + " level differs from its wall host")
        adjacent = opening.get("adjacent_room_ids")
        if not isinstance(adjacent, list) or len(adjacent) != len(set(adjacent)):
            _fail(rid + ": opening " + opening_id + " must declare unique adjacent_room_ids")
        expected_adjacent = {wall["room_a_id"]}
        if wall.get("room_b_id") is not None:
            expected_adjacent.add(wall["room_b_id"])
        if set(adjacent) != expected_adjacent:
            _fail(rid + ": opening " + opening_id + " room adjacency does not match its host wall")
        if opening["opening_type"] == "door" and len(expected_adjacent) not in {1, 2}:
            _fail(rid + ": door opening must connect a room to another room or the exterior")
        if opening["opening_type"] == "window" and wall["wall_kind"] == "internal" and len(expected_adjacent) != 2:
            _fail(rid + ": internal glazed opening must preserve both adjacent room relationships")

    return {"rooms", "walls", "hosted_openings", "door_window_topology"}


def _validate_architectural_edits(record: dict[str, Any]) -> set[str]:
    tasks = record["family_payload"].get("edit_intents")
    if not isinstance(tasks, list) or not tasks:
        _fail(record["record_id"] + ": architectural edit record needs edit_intents")
    ids: set[str] = set()
    operations: set[str] = set()
    payload = record["family_payload"]
    known_ids = {room["room_id"] for room in payload.get("rooms", [])}
    known_ids.update(wall["wall_id"] for wall in payload.get("walls", []))
    known_ids.update(opening["element_id"] for opening in payload.get("openings", []))
    opening_by_id = {opening["element_id"]: opening for opening in payload.get("openings", [])}
    for task in tasks:
        target = str(task.get("target_element_id") or "")
        if not target or target in ids:
            _fail(record["record_id"] + ": each edit target must have a unique existing native element ID")
        if target not in known_ids:
            _fail(record["record_id"] + ": edit target does not exist in the source room/wall/opening inventory")
        ids.add(target)
        kind = task.get("operation")
        if kind not in {"resize_existing_window", "move_existing_door", "resize_existing_door", "move_existing_window"}:
            _fail(record["record_id"] + ": unsupported or ambiguous architectural edit operation")
        if kind.endswith("window") and task.get("target_category") != "window":
            _fail(record["record_id"] + ": window edit target must be a native window")
        if kind.endswith("window") and opening_by_id.get(target, {}).get("opening_type") != "window":
            _fail(record["record_id"] + ": window edit must target an existing source-classified window opening")
        if kind.endswith("door") and task.get("target_category") != "door":
            _fail(record["record_id"] + ": door edit target must be a native door")
        if kind.endswith("door") and opening_by_id.get(target, {}).get("opening_type") != "door":
            _fail(record["record_id"] + ": door edit must target an existing source-classified door opening")
        operations.add(kind)
        if not task.get("before_state_sha256") or not task.get("source_location"):
            _fail(record["record_id"] + ": architectural edit must bind existing before-state and source location")
        if len(str(task["before_state_sha256"])) != 64:
            _fail(record["record_id"] + ": architectural edit before-state SHA-256 must contain 64 hex characters")
        try:
            int(task["before_state_sha256"], 16)
        except ValueError:
            _fail(record["record_id"] + ": architectural edit before-state SHA-256 is not hexadecimal")
        preserved = task.get("preserve_element_ids")
        if not isinstance(preserved, list) or not preserved or target in preserved or len(preserved) != len(set(preserved)):
            _fail(record["record_id"] + ": edit must name unaffected elements that must remain unchanged")
        if not set(preserved).issubset(known_ids):
            _fail(record["record_id"] + ": edit preservation list references elements absent from the source topology")
    return operations


def _validate_design_parameters(record: dict[str, Any], item: dict[str, Any], field: str) -> bool:
    parameters = item.get("design_parameters", [])
    if not isinstance(parameters, list):
        _fail(record["record_id"] + ": design_parameters must be an explicit list")
    names: set[str] = set()
    unresolved = False
    for parameter in parameters:
        name = str(parameter.get("name") or "")
        if not name or name in names:
            _fail(record["record_id"] + ": design parameter names must be present and unique per component")
        names.add(name)
        status = parameter.get("status")
        if status == "source_confirmed":
            if parameter.get("value") is None or not parameter.get("units"):
                _fail(record["record_id"] + ": source-confirmed design parameter needs an exact value and units")
            if name in {"diameter", "slope"}:
                value = parameter["value"]
                if not isinstance(value, (int, float)) or isinstance(value, bool) or value <= 0:
                    _fail(record["record_id"] + ": pipe diameter/slope must be a positive source-confirmed numeric value")
            for key in ("source_sheet_id", "source_location", "source_reference", "source_sha256"):
                if not parameter.get(key):
                    _fail(record["record_id"] + ": numeric/design parameter is missing source evidence " + key)
            if len(str(parameter["source_sha256"])) != 64:
                _fail(record["record_id"] + ": design parameter source SHA-256 must contain 64 hex characters")
            try:
                int(parameter["source_sha256"], 16)
            except ValueError:
                _fail(record["record_id"] + ": design parameter source SHA-256 is not hexadecimal")
            known_source_hashes = {image["sha256"] for image in record["reference_images"]}
            if parameter["source_sha256"] not in known_source_hashes:
                _fail(record["record_id"] + ": design parameter evidence hash is not present in the reviewed source image bundle")
        elif status == "requires_clarification":
            unresolved = True
            if parameter.get("value") is not None or not parameter.get("clarification_question"):
                _fail(record["record_id"] + ": unresolved design parameter must have null value and a specific question")
            if parameter["clarification_question"] not in record["planning_disposition"]["clarification_questions"]:
                _fail(record["record_id"] + ": missing design parameter question must appear in planning_disposition")
        else:
            _fail(record["record_id"] + ": design parameter status must be source_confirmed or requires_clarification")
    if item.get("element_kind") == "pipe_segment":
        required = {"diameter"}
        if item.get("component_type") in {"soil_waste_vent", "sanitary_drainage", "rainwater_site_drainage"}:
            required.add("slope")
        missing = required - names
        if missing:
            _fail(record["record_id"] + ": pipe segment lacks explicit diameter/slope parameter state: " + ", ".join(sorted(missing)))
    if unresolved:
        if record["planning_disposition"]["status"] != "requires_clarification" or record["proposed_actions"]:
            _fail(record["record_id"] + ": unresolved service design parameters must stop native action planning and ask for clarification")
    return unresolved


def _validate_system_graph(record: dict[str, Any], allowed_types: set[str], field: str) -> set[str]:
    payload = record["family_payload"]
    inventory = payload.get("system_inventory")
    connections = payload.get("system_connections")
    if not isinstance(inventory, list) or not inventory:
        _fail(record["record_id"] + ": system_inventory must be a non-empty list")
    if not isinstance(connections, list):
        _fail(record["record_id"] + ": system_connections must be an explicit list, including empty when isolated equipment is evidenced")
    ids: set[str] = set()
    covered: set[str] = set()
    component_by_id: dict[str, dict[str, Any]] = {}
    for item in inventory:
        item_id = str(item.get("component_id") or "")
        item_type = str(item.get("component_type") or "")
        if not item_id or item_id in ids:
            _fail(record["record_id"] + ": system component IDs must be present and unique")
        if item_type not in allowed_types:
            _fail(record["record_id"] + ": unsupported " + field + " component type " + item_type)
        for key in ("level_id", "source_sheet_id", "source_location", "system_id"):
            if not item.get(key):
                _fail(record["record_id"] + ": system component is missing " + key)
        ids.add(item_id)
        component_by_id[item_id] = item
        covered.add(item_type)
        _validate_design_parameters(record, item, field)
    connection_ids: set[str] = set()
    adjacency: dict[str, set[str]] = {item_id: set() for item_id in ids}
    for edge in connections:
        edge_id = str(edge.get("connection_id") or "")
        if not edge_id or edge_id in connection_ids:
            _fail(record["record_id"] + ": connection IDs must be present and unique")
        source_id = edge.get("from_component_id")
        target_id = edge.get("to_component_id")
        if source_id not in ids or target_id not in ids:
            _fail(record["record_id"] + ": system connection endpoints must reference inventoried components")
        if source_id == target_id:
            _fail(record["record_id"] + ": system connection cannot loop a component to itself")
        source_system = component_by_id[source_id]["system_id"]
        target_system = component_by_id[target_id]["system_id"]
        if not edge.get("relationship") or not edge.get("system_id"):
            _fail(record["record_id"] + ": system connection needs relationship and system_id")
        if edge["system_id"] != source_system or edge["system_id"] != target_system:
            _fail(record["record_id"] + ": system connection endpoints must belong to the same declared system_id")
        adjacency[source_id].add(target_id)
        adjacency[target_id].add(source_id)
        connection_ids.add(edge_id)

    components_by_system: dict[str, set[str]] = defaultdict(set)
    for item_id, item in component_by_id.items():
        components_by_system[item["system_id"]].add(item_id)
    for system_id, component_ids in components_by_system.items():
        if len(component_ids) <= 1:
            continue
        start_id = next(iter(component_ids))
        reached = {start_id}
        pending = [start_id]
        while pending:
            current = pending.pop()
            for neighbour in adjacency[current] - reached:
                reached.add(neighbour)
                pending.append(neighbour)
        if reached != component_ids:
            disconnected = component_ids - reached
            _fail(record["record_id"] + ": declared " + field + " system " + system_id + " is disconnected; unconnected components: " + ", ".join(sorted(disconnected)))
    declared = payload.get("covered_system_types")
    if not isinstance(declared, list) or not set(declared).issubset(covered):
        _fail(record["record_id"] + ": covered_system_types must be backed by the actual system inventory")
    return covered


def _validate_edit_recovery(record: dict[str, Any]) -> None:
    contract = record["family_payload"].get("edit_recovery")
    if not isinstance(contract, dict):
        _fail(record["record_id"] + ": edit_recovery contract is required")
    if not contract.get("target_element_id") or not contract.get("observed_host_state_sha256"):
        _fail(record["record_id"] + ": recovery plan must bind target element to observed host state")
    if len(str(contract["observed_host_state_sha256"])) != 64:
        _fail(record["record_id"] + ": observed host state SHA-256 must contain 64 hex characters")
    try:
        int(contract["observed_host_state_sha256"], 16)
    except ValueError:
        _fail(record["record_id"] + ": observed host state SHA-256 is not hexadecimal")
    if contract.get("operation") not in {"modify", "move", "resize", "delete", "restore"}:
        _fail(record["record_id"] + ": edit recovery operation is unsupported")
    for key in ("precondition_checks", "rollback_steps", "postcondition_checks"):
        values = contract.get(key)
        if not isinstance(values, list) or not values or not all(isinstance(v, str) and v.strip() for v in values):
            _fail(record["record_id"] + ": edit recovery requires explicit " + key)
    if contract.get("execution_claimed") is not False:
        _fail(record["record_id"] + ": planning data must not claim that edit or undo was executed")


def _validate_structural_case(record: dict[str, Any], request: dict[str, Any]) -> set[str]:
    rid = record["record_id"]
    project = request["project_context"]
    above = int(project["storeys_above_ground"])
    if project["storey_count"] != above + 1:
        _fail(rid + ": structural occupied level count must equal upper storeys plus ground floor")
    if above == 0:
        archetype = "bungalow"
        if project["building_type"] not in {"bungalow", "single_storey"}:
            _fail(rid + ": zero upper storeys must be classified as bungalow/single-storey")
        if request["slab_schedule"]["suspended_floor_slab_ids"]:
            _fail(rid + ": bungalow case must not include an intermediate suspended floor slab")
    else:
        archetype = "multi_storey"
        if project["building_type"] in {"bungalow", "single_storey"}:
            _fail(rid + ": multi-storey occupied levels cannot be labelled bungalow/single-storey")

    elements = {item["element_id"]: item for item in request["element_inventory"]}
    cantilevers = record["family_payload"].get("cantilever_member_ids")
    if not isinstance(cantilevers, list) or len(cantilevers) != len(set(cantilevers)):
        _fail(rid + ": cantilever_member_ids must be an explicit unique list, empty when none are source-identified")
    if not set(cantilevers).issubset(elements):
        _fail(rid + ": cantilever member IDs must exist in the source structural element inventory")
    for member_id in cantilevers:
        member = elements[member_id]
        if member["element_type"] not in {"beam", "suspended_floor_slab", "roof_slab"}:
            _fail(rid + ": cantilever source member must be a beam or structural slab: " + member_id)
        supports = member.get("support_element_ids") or []
        if not supports or not set(supports).issubset(elements):
            _fail(rid + ": cantilever requires source-identified support/backspan members: " + member_id)

    roof = request["roof_system"]
    if roof["identification_status"] != "confirmed_from_source" or roof["system_type"] == "unknown":
        _fail(rid + ": structural record must identify the actual roof system from its source sheets")
    if not set(roof["member_ids"]).issubset(elements):
        _fail(rid + ": roof system member IDs must reference source-inventoried members")

    if record["task_family"] == "structural_detailing_building":
        result = record.get("external_calculation_result") or {}
        result_cantilevers = {
            member["element_id"] for member in result.get("member_results", [])
            if "cantilever" in str(member.get("structural_role") or "").lower()
        }
        if result_cantilevers != set(cantilevers):
            _fail(rid + ": external calculation result cantilever members differ from the source-tagged cantilever case")
    return {
        "structural_archetype:" + archetype,
        "cantilever_present" if cantilevers else "cantilever_absent",
        "roof_system:" + roof["system_type"],
    }


def _validate_family_payload(record: dict[str, Any]) -> set[str]:
    family = record["task_family"]
    payload = record["family_payload"]
    coverage: set[str] = set()
    if family == "architectural_building":
        coverage = _validate_opening_inventory(record) | _validate_architectural_topology(record)
    elif family == "architectural_edit_building":
        coverage = _validate_opening_inventory(record) | _validate_architectural_topology(record) | _validate_architectural_edits(record)
    elif family == "electrical_building":
        coverage = _validate_system_graph(record, ELECTRICAL_COVERAGE, "electrical")
    elif family == "plumbing_building":
        coverage = _validate_system_graph(record, PLUMBING_COVERAGE, "plumbing")
    elif family == "coordinated_mep_building":
        for field, allowed in (
            ("electrical", ELECTRICAL_COVERAGE),
            ("plumbing", PLUMBING_COVERAGE),
            ("hvac", HVAC_COVERAGE),
        ):
            sub = dict(record)
            sub["family_payload"] = payload.get(field) or {}
            coverage.update(_validate_system_graph(sub, allowed, field))
        coordination = payload.get("coordination")
        if not isinstance(coordination, dict):
            _fail(record["record_id"] + ": coordinated MEP requires coordination checks")
        for key in ("shaft_ids", "penetration_ids", "clearance_checks", "clash_check_status"):
            if key not in coordination:
                _fail(record["record_id"] + ": coordinated MEP coordination is missing " + key)
        if coordination["clash_check_status"] not in {"checked_no_unresolved_clashes", "clashes_listed_for_resolution"}:
            _fail(record["record_id"] + ": coordinated MEP must declare clash-check status")
        if coordination["clash_check_status"] == "clashes_listed_for_resolution" and not coordination.get("open_clash_ids"):
            _fail(record["record_id"] + ": unresolved clashes must be explicitly listed")
    elif family == "mechanical_component_assembly":
        if record["host"] not in {"autocad", "freecad"}:
            _fail(record["record_id"] + ": mechanical part/assembly modelling is limited to AutoCAD and FreeCAD")
        raw = payload.get("part_spec_json")
        if not isinstance(raw, str) or not raw:
            _fail(record["record_id"] + ": dimensioned mechanical part_spec_json is required")
        try:
            spec = json.loads(raw)
        except json.JSONDecodeError as exc:
            _fail(record["record_id"] + ": part_spec_json is invalid JSON: " + str(exc))
        registry = _read_json(HERE / "nested_native_tool_contracts.v1.json")
        nested = registry["contracts"]["controlled_mechanical_part_seed"]["spec_json_schema"]
        errors = list(Draft202012Validator(nested).iter_errors(spec))
        if errors:
            _fail(record["record_id"] + ": mechanical seed spec fails the controlled nested schema: " + "; ".join(error.message for error in errors[:6]))
    elif family == "edit_recovery_planning":
        _validate_edit_recovery(record)
    elif family in {"structural_calculation_request_building", "structural_detailing_building"}:
        request = record.get("external_calculation_request")
        if not isinstance(request, dict):
            _fail(record["record_id"] + ": structural case needs source-bound external calculation request")
        validate_structural_calculation_request(request, record=record)
        coverage = _validate_structural_case(record, request)
    elif family == "integrated_operator_planning":
        required = {"architecture", "structural", "electrical", "plumbing", "hvac", "mechanical_building_services"}
        declared = set(payload.get("integrated_disciplines") or [])
        if not required.issubset(declared):
            _fail(record["record_id"] + ": integrated task omits one or more core disciplines")
        if not payload.get("cross_discipline_dependency_map"):
            _fail(record["record_id"] + ": integrated task needs a cross-discipline dependency map")
    return coverage


def validate_candidate_record(record: dict[str, Any], root: Path) -> dict[str, Any]:
    schema = _read_json(RECORD_SCHEMA_PATH)
    Draft202012Validator.check_schema(schema)
    errors = sorted(Draft202012Validator(schema).iter_errors(record), key=lambda error: list(error.path))
    rid = str(record.get("record_id") or "<missing>")
    if errors:
        _fail(rid + ": candidate record schema failed: " + "; ".join(error.message for error in errors[:10]))
    family = record["task_family"]
    if record["reference_group"]["family"] != family:
        _fail(rid + ": reference-group family must exactly match candidate task family")
    if record["host"] not in FAMILY_HOSTS[family]:
        _fail(rid + ": host is not permitted for this candidate task family")
    catalogue = record["host_capability_catalogue"]
    if catalogue["host"] != record["host"]:
        _fail(rid + ": capability catalogue host differs from record host")
    if catalogue["catalogue_source"] != "live_host_runtime_capture":
        _fail(rid + ": candidate positive records require live captured host/tool catalogue, not documentation-only catalogue")
    _timestamp(catalogue["captured_at"], rid + ": catalogue captured_at")
    requirements_sha = requirements_sha256(record["confirmed_requirements"])
    if record["reference_group"]["requirements_sha256"] != requirements_sha:
        _fail(rid + ": confirmed requirements hash mismatch")
    images, image_hashes = _validate_visual_inputs(record, root)
    _validate_rights_and_review(record, root, image_hashes)
    bundle_sha = reference_bundle_sha256(images)
    if record["reference_group"]["source_bundle_sha256"] != bundle_sha:
        _fail(rid + ": reference source bundle hash mismatch")
    sheet_types = {image["sheet_type"] for image in images}
    required_sheets = REQUIRED_SHEET_TYPES[family]
    if not required_sheets.issubset(sheet_types):
        _fail(rid + ": source group lacks required sheet types " + ", ".join(sorted(required_sheets - sheet_types)))
    if family in {"architectural_building", "architectural_edit_building", "coordinated_mep_building", "structural_calculation_request_building", "structural_detailing_building", "integrated_operator_planning"}:
        if len({image["drawing_id"] for image in images}) != 1:
            _fail(rid + ": same-building source bundle must use one drawing_id/project identity")
    tool_index = _validate_catalogue(record, record["host"])
    if record["task_family"] not in catalogue["coverage_scope"]:
        _fail(rid + ": live tool catalogue does not declare candidate task-family coverage")
    if record["principles_applied"] == []:
        _fail(rid + ": at least one design/operator principle must be identified")
    if family not in {"structural_detailing_building", "structural_calculation_request_building"}:
        _validate_action_targets(record, tool_index)
    elif family == "structural_detailing_building":
        if record["proposed_actions"]:
            _fail(rid + ": structural detailing uses structural_native_drawing_plan, not a second generic proposed_actions list")
        if record["planning_disposition"]["status"] != "structural_drawing_plan_ready" or record["planning_disposition"]["mutation_permitted"] is not False:
            _fail(rid + ": structural detailing plan must remain proposal-only and non-mutating")
    else:
        if record["proposed_actions"]:
            _fail(rid + ": structural request records must not propose native actions")
        if record["planning_disposition"]["mutation_permitted"] is not False:
            _fail(rid + ": structural request records must keep native mutation disabled")

    if family in REQUIRED_CODE_DISCIPLINES:
        basis = record.get("discipline_code_basis")
        if not isinstance(basis, dict):
            _fail(rid + ": project-selected discipline_code_basis is required")
        basis_receipt = validate_engineering_discipline_code_basis(basis)
        missing = REQUIRED_CODE_DISCIPLINES[family] - set(basis_receipt["selected_disciplines"])
        if missing:
            _fail(rid + ": exact selected code profile missing for " + ", ".join(sorted(missing)))

    coverage = _validate_family_payload(record)
    if family in {"tool_capability_grounding", "edit_recovery_planning"}:
        observation = record.get("host_ui_observation")
        if not isinstance(observation, dict):
            _fail(rid + ": host-specific UI observation is required separately from the shared drawing bundle")
        if observation["host"] != record["host"] or observation["application_version"] != catalogue["application_version"]:
            _fail(rid + ": UI observation host/version differs from the active host catalogue")
        if family == "tool_capability_grounding" and observation["snapshot_kind"] != "toolbar_or_workbench":
            _fail(rid + ": tool grounding needs a toolbar/workbench/MCP inventory capture")
        if family == "edit_recovery_planning" and observation["snapshot_kind"] != "active_document_state":
            _fail(rid + ": edit recovery needs an active native document state snapshot")
        _timestamp(observation["captured_at"], rid + ": host_ui_observation captured_at")
        observation_path = root / observation["path"]
        if not observation_path.is_file() or sha256_file(observation_path) != observation["sha256"]:
            _fail(rid + ": host-specific UI observation image is missing or has the wrong SHA-256")
        try:
            with Image.open(observation_path) as im:
                im.verify()
        except Exception as exc:
            _fail(rid + ": host UI observation is not a decodable image: " + str(exc))
    elif record.get("host_ui_observation") is not None:
        observation = record["host_ui_observation"]
        if observation["host"] != record["host"] or observation["application_version"] != catalogue["application_version"]:
            _fail(rid + ": optional UI observation host/version differs from record")

    if family == "structural_calculation_request_building":
        request = record.get("external_calculation_request")
        if not isinstance(request, dict):
            _fail(rid + ": source-grounded external_calculation_request is required")
        request_receipt = validate_structural_calculation_request(request, record=record)
        if record.get("external_submission_status") != "NOT_SUBMITTED_PLANNING_ONLY":
            _fail(rid + ": structural request training must remain not submitted")
        if record["proposed_actions"]:
            _fail(rid + ": structural request records must not propose native actions")
        if any(record.get(key) is not None for key in ("external_calculation_result", "transmission_receipt", "structural_native_drawing_plan")):
            _fail(rid + ": request-only record must not contain an external result, transmission receipt or drawing plan")
        if request_receipt.get("request_status") not in {"ready_for_user_consent", "requires_clarification"}:
            _fail(rid + ": structural request did not pass its request schema gate")
        expected_disposition = "external_request_ready" if request_receipt["request_status"] == "ready_for_user_consent" else "requires_clarification"
        if record["planning_disposition"]["status"] != expected_disposition:
            _fail(rid + ": structural request planning disposition does not match request readiness")
        if request["clarification_questions"] != record["planning_disposition"]["clarification_questions"]:
            _fail(rid + ": structural request clarification questions differ from the external request")
    elif family == "structural_detailing_building":
        request = record.get("external_calculation_request")
        result = record.get("external_calculation_result")
        receipt = record.get("transmission_receipt")
        plan = record.get("structural_native_drawing_plan")
        if not all(isinstance(value, dict) for value in (request, result, receipt, plan)):
            _fail(rid + ": structural detailing requires request, transmission receipt, external result and native drawing plan")
        if record.get("external_submission_status") != "PROVIDER_RESPONSE_RECEIVED_USER_AUTHORIZED":
            _fail(rid + ": structural detailing must bind a received provider response to separate user authorization")
        result_gate = validate_structural_calculation_result(result, request, receipt)
        plan_gate = validate_structural_native_drawing_plan(plan, request, result, receipt)
        if plan["target_host"]["host"] != record["host"]:
            _fail(rid + ": structural drawing plan host differs from the paired reference record host")
        if result_gate["native_mutation_permitted"] or plan_gate["native_execution_authorized"]:
            _fail(rid + ": reviewed structural detailing may create a proposal only, never execute native actions")

    if family == "tool_capability_grounding":
        observation = record.get("host_ui_observation") or {}
        if observation.get("snapshot_kind") != "toolbar_or_workbench":
            _fail(rid + ": tool capability grounding requires the separate host-specific toolbar/workbench capture")
    if family == "edit_recovery_planning":
        observation = record.get("host_ui_observation") or {}
        if observation.get("snapshot_kind") != "active_document_state":
            _fail(rid + ": edit recovery requires a separate host-specific active document state snapshot")

    structural_storeys = None
    if family in {"structural_calculation_request_building", "structural_detailing_building"}:
        structural_storeys = record["external_calculation_request"]["project_context"]["storeys_above_ground"]
    return {
        "record_id": rid,
        "split": record["split"],
        "task_family": family,
        "group_id": record["reference_group"]["id"],
        "group_family": record["reference_group"]["family"],
        "host": record["host"],
        "expected_hosts": sorted(FAMILY_HOSTS[family]),
        "requirements_sha256": requirements_sha,
        "source_bundle_sha256": bundle_sha,
        "image_sha256s": image_hashes,
        "covered_system_types": sorted(coverage),
        "structural_storeys_above_ground": structural_storeys,
    }


def _validate_full_coverage(
    split_records: dict[str, int],
    split_groups: dict[str, int],
    family_counts: dict[str, Counter],
    structural_counts: dict[str, dict[str, dict[str, Any]]],
    candidate: dict[str, Any],
) -> None:
    targets = candidate["data_coverage"]
    for split in SPLITS:
        if split_records[split] != targets["split_record_targets"][split]:
            _fail(f"{split}: candidate corpus has {split_records[split]} records; expected {targets['split_record_targets'][split]}")
        if split_groups[split] != targets["split_reference_group_targets"][split]:
            _fail(f"{split}: candidate corpus has {split_groups[split]} groups; expected {targets['split_reference_group_targets'][split]}")
        expected = targets["family_group_targets"][split]
        actual = {family: int(family_counts[split].get(family, 0)) for family in FAMILY_HOSTS}
        if actual != expected:
            _fail(f"{split}: family group quotas differ from 30k candidate plan")

        structural_rules = candidate["structural_coverage"]["archetypes"]
        bungalow_share = float(structural_rules["bungalow"]["share_of_each_structural_family_groups"])
        cantilever_share = float(structural_rules["cantilever"]["minimum_share_of_structural_cases"])
        for family in ("structural_calculation_request_building", "structural_detailing_building"):
            stats = structural_counts[split][family]
            total = stats["bungalow"] + stats["multi_storey"]
            expected_bungalows = round(total * bungalow_share)
            if stats["bungalow"] != expected_bungalows or stats["multi_storey"] != total - expected_bungalows:
                _fail(f"{split}/{family}: bungalow/multi-storey case split does not match the approved curriculum ratio")
            required_cantilevers = int((total * cantilever_share) + 0.999999)
            if stats["cantilever"] < required_cantilevers:
                _fail(f"{split}/{family}: cantilever case share is below the candidate minimum")
            supported_storeys = set(candidate["structural_coverage"]["storeys_above_ground_supported"])
            if stats["storeys_above_ground"] != supported_storeys:
                _fail(f"{split}/{family}: structural examples do not cover bungalow through G+5")
            roof_types = stats["roof_systems"]
            has_rc_roof = "reinforced_concrete_roof_slab" in roof_types
            framed_options = {"reinforced_concrete_beam_roof", "steel_truss", "timber_truss", "steel_rafter_system", "timber_rafter_system", "hybrid_roof"}
            if not has_rc_roof or not (roof_types & framed_options):
                _fail(f"{split}/{family}: structural roof coverage must include both an RC roof slab and a framed/truss/rafter system")


def _read_records(root: Path) -> dict[str, list[dict[str, Any]]]:
    data: dict[str, list[dict[str, Any]]] = {}
    for split in SPLITS:
        path = root / f"{split}.jsonl"
        if not path.is_file():
            _fail("candidate dataset is missing " + path.name)
        records: list[dict[str, Any]] = []
        with path.open("r", encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, 1):
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError as exc:
                    _fail(f"{path.name}:{line_number}: invalid JSON: {exc}")
                records.append(record)
        data[split] = records
    return data


def _validate_corpus(root: Path, *, require_full_coverage: bool) -> dict[str, Any]:
    candidate = _read_json(CANDIDATE_PATH)
    configured_hosts = candidate["data_coverage"]["reference_group_family_hosts"]
    normalized_hosts = {family: set(hosts) for family, hosts in configured_hosts.items()}
    if normalized_hosts != FAMILY_HOSTS:
        _fail("candidate record validator host pairing map differs from the committed 30k candidate contract")
    if set(candidate["data_coverage"]["family_group_targets"]["train"]) != set(FAMILY_HOSTS):
        _fail("candidate record validator family set differs from the committed 30k family quotas")
    records_by_split = _read_records(root)
    record_ids: set[str] = set()
    group_splits: dict[str, str] = {}
    image_splits: dict[str, str] = {}
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    split_records = {split: 0 for split in SPLITS}
    split_family_counts = {split: Counter() for split in SPLITS}
    group_bundle: dict[str, tuple[str, str, str]] = {}
    system_coverage: dict[str, set[str]] = defaultdict(set)
    structural_counts: dict[str, dict[str, dict[str, Any]]] = {
        split: {
            family: {
                "bungalow": 0,
                "multi_storey": 0,
                "cantilever": 0,
                "storeys_above_ground": set(),
                "roof_systems": set(),
            }
            for family in ("structural_calculation_request_building", "structural_detailing_building")
        }
        for split in SPLITS
    }
    for split in SPLITS:
        for record in records_by_split[split]:
            result = validate_candidate_record(record, root)
            if result["split"] != split:
                _fail(result["record_id"] + ": record split differs from JSONL file")
            if result["record_id"] in record_ids:
                _fail("duplicate record_id across candidate corpus: " + result["record_id"])
            record_ids.add(result["record_id"])
            group_id = result["group_id"]
            prior_split = group_splits.setdefault(group_id, split)
            if prior_split != split:
                _fail("reference group leakage across train/validation/test: " + group_id)
            for image_hash in result["image_sha256s"]:
                prior = image_splits.setdefault(image_hash, split)
                if prior != split:
                    _fail("reference image bytes leak across dataset splits: " + image_hash)
            observation = record.get("host_ui_observation")
            if observation:
                observation_hash = observation["sha256"]
                prior = image_splits.setdefault(observation_hash, split)
                if prior != split:
                    _fail("host UI observation bytes leak across dataset splits: " + observation_hash)
            identity = (
                result["group_family"],
                result["requirements_sha256"],
                result["source_bundle_sha256"],
            )
            prior_identity = group_bundle.setdefault(group_id, identity)
            if prior_identity != identity:
                _fail("paired host records do not share exact group family, requirements and source bundle")
            groups[group_id].append(result)
            split_records[split] += 1
            split_family_counts[split][result["group_family"]] += 0  # family quotas are group counts below
            for system_type in result["covered_system_types"]:
                system_coverage[result["group_family"]].add(system_type)

    group_counts = {split: 0 for split in SPLITS}
    for group_id, members in groups.items():
        hosts = [member["host"] for member in members]
        if len(hosts) != len(set(hosts)):
            _fail("reference group contains duplicate host record: " + group_id)
        expected_hosts = set(members[0]["expected_hosts"])
        if set(hosts) != expected_hosts:
            _fail("reference group is missing or adds host records: " + group_id)
        family = members[0]["group_family"]
        if any(member["group_family"] != family for member in members):
            _fail("reference group combines different families: " + group_id)
        group_counts[members[0]["split"]] += 1
        split_family_counts[members[0]["split"]][family] += 1
        if family in {"structural_calculation_request_building", "structural_detailing_building"}:
            tags_by_host = {tuple(sorted(member["covered_system_types"])) for member in members}
            if len(tags_by_host) != 1:
                _fail("paired structural host records disagree on bungalow/multi-storey/cantilever/roof case labels: " + group_id)
            tags = set(next(iter(tags_by_host)))
            archetypes = {tag.split(":", 1)[1] for tag in tags if tag.startswith("structural_archetype:")}
            roofs = {tag.split(":", 1)[1] for tag in tags if tag.startswith("roof_system:")}
            if len(archetypes) != 1 or len(roofs) != 1:
                _fail("structural group must identify exactly one building archetype and one roof system: " + group_id)
            stats = structural_counts[members[0]["split"]][family]
            archetype = next(iter(archetypes))
            if archetype not in {"bungalow", "multi_storey"}:
                _fail("unsupported structural case archetype: " + group_id)
            stats[archetype] += 1
            if "cantilever_present" in tags:
                stats["cantilever"] += 1
            project = members[0].get("structural_project_context") if "structural_project_context" in members[0] else None
            # The actual storey count is derived and returned by the source request validator.
            for member in members:
                if member.get("structural_storeys_above_ground") is not None:
                    stats["storeys_above_ground"].add(member["structural_storeys_above_ground"])
            stats["roof_systems"].update(roofs)

    if require_full_coverage:
        _validate_full_coverage(split_records, group_counts, split_family_counts, structural_counts, candidate)
        architecture_required = {"door", "window"}
        if not architecture_required.issubset(system_coverage["architectural_building"]):
            _fail("candidate architecture corpus must include both door and window recognition examples")
        edit_required = {"resize_existing_window", "move_existing_door"}
        if not edit_required.issubset(system_coverage["architectural_edit_building"]):
            _fail("candidate architectural editing corpus must include window resizing and door movement")
        for family, required in (
            ("electrical_building", ELECTRICAL_COVERAGE),
            ("plumbing_building", PLUMBING_COVERAGE),
            ("coordinated_mep_building", ELECTRICAL_COVERAGE | PLUMBING_COVERAGE | HVAC_COVERAGE),
        ):
            if not required.issubset(system_coverage[family]):
                _fail(f"candidate {family} corpus-wide system coverage is incomplete: " + ", ".join(sorted(required - system_coverage[family])))
    return {
        "record_counts": split_records,
        "group_counts": group_counts,
        "family_group_counts": {
            split: {family: int(split_family_counts[split].get(family, 0)) for family in FAMILY_HOSTS}
            for split in SPLITS
        },
        "record_total": len(record_ids),
        "reference_group_total": len(groups),
        "corpus_coverage": {family: sorted(values) for family, values in system_coverage.items()},
        "structural_case_counts": {
            split: {
                family: {
                    "bungalow": stats["bungalow"],
                    "multi_storey": stats["multi_storey"],
                    "cantilever": stats["cantilever"],
                    "storeys_above_ground": sorted(stats["storeys_above_ground"]),
                    "roof_systems": sorted(stats["roof_systems"]),
                }
                for family, stats in structural_counts[split].items()
            }
            for split in SPLITS
        },
    }


def build_candidate_manifest(data_dir: Path) -> dict[str, Any]:
    root = data_dir.resolve()
    if not root.is_dir():
        _fail("candidate dataset directory does not exist")
    manifest_path = root / "candidate_dataset_manifest.json"
    sidecar_path = root / "candidate_dataset_manifest.sha256"
    if manifest_path.exists() or sidecar_path.exists():
        _fail("candidate manifests are write-once; use a new versioned dataset directory")
    summary = _validate_corpus(root, require_full_coverage=True)
    split_hashes = {split: sha256_file(root / f"{split}.jsonl") for split in SPLITS}
    manifest_schema = _read_json(MANIFEST_SCHEMA_PATH)
    Draft202012Validator.check_schema(manifest_schema)
    payload = {
        "schema_version": "nextai.phase3.30000-candidate-dataset-manifest.v1",
        "status": "PASS",
        "immutable": True,
        "evidence_class": "planning_supervision",
        "native_execution_claimed": False,
        "full_candidate_coverage": True,
        "candidate_contract_sha256": sha256_file(CANDIDATE_PATH),
        "record_schema_sha256": sha256_file(RECORD_SCHEMA_PATH),
        "manifest_schema_sha256": sha256_file(MANIFEST_SCHEMA_PATH),
        "source_split_sha256": split_hashes,
        "split_counts": summary["record_counts"],
        "group_counts": summary["group_counts"],
        "family_group_counts": summary["family_group_counts"],
        "record_total": summary["record_total"],
        "reference_group_total": summary["reference_group_total"],
        "created_at": datetime.now().astimezone().isoformat(),
        "validation_summary": summary,
    }
    errors = list(Draft202012Validator(manifest_schema, format_checker=Draft202012Validator.FORMAT_CHECKER).iter_errors(payload))
    if errors:
        _fail("candidate manifest schema failed: " + "; ".join(error.message for error in errors[:10]))
    encoded = (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    descriptor = os.open(manifest_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
    except Exception:
        manifest_path.unlink(missing_ok=True)
        raise
    digest = hashlib.sha256(encoded).hexdigest()
    sidecar_descriptor = os.open(sidecar_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(sidecar_descriptor, "w", encoding="ascii") as stream:
            stream.write(digest + "\n")
            stream.flush()
            os.fsync(stream.fileno())
    except Exception:
        manifest_path.unlink(missing_ok=True)
        sidecar_path.unlink(missing_ok=True)
        raise
    return payload


def verify_candidate_manifest(data_dir: Path) -> dict[str, Any]:
    root = data_dir.resolve()
    manifest_path = root / "candidate_dataset_manifest.json"
    sidecar_path = root / "candidate_dataset_manifest.sha256"
    if not manifest_path.is_file() or not sidecar_path.is_file():
        _fail("candidate manifest and SHA-256 sidecar are both required")
    digest = sidecar_path.read_text(encoding="ascii").strip().lower()
    actual = sha256_file(manifest_path)
    if digest != actual:
        _fail("candidate manifest sidecar hash mismatch")
    manifest = _read_json(manifest_path)
    manifest_schema = _read_json(MANIFEST_SCHEMA_PATH)
    Draft202012Validator.check_schema(manifest_schema)
    manifest_errors = list(Draft202012Validator(manifest_schema, format_checker=Draft202012Validator.FORMAT_CHECKER).iter_errors(manifest))
    if manifest_errors:
        _fail("candidate manifest schema failed: " + "; ".join(error.message for error in manifest_errors[:10]))
    if manifest.get("schema_version") != "nextai.phase3.30000-candidate-dataset-manifest.v1":
        _fail("candidate manifest schema version mismatch")
    if manifest.get("status") != "PASS" or manifest.get("immutable") is not True or manifest.get("full_candidate_coverage") is not True:
        _fail("candidate manifest is not a full immutable PASS manifest")
    candidate = _read_json(CANDIDATE_PATH)
    if manifest.get("candidate_contract_sha256") != sha256_file(CANDIDATE_PATH):
        _fail("candidate contract changed after manifest creation")
    if manifest.get("record_schema_sha256") != sha256_file(RECORD_SCHEMA_PATH):
        _fail("candidate record schema changed after manifest creation")
    if manifest.get("manifest_schema_sha256") != sha256_file(MANIFEST_SCHEMA_PATH):
        _fail("candidate manifest schema changed after manifest creation")
    for split in SPLITS:
        if manifest.get("source_split_sha256", {}).get(split) != sha256_file(root / f"{split}.jsonl"):
            _fail(split + ".jsonl differs from immutable candidate manifest")
    summary = _validate_corpus(root, require_full_coverage=True)
    if summary != manifest.get("validation_summary"):
        _fail("revalidated candidate dataset summary differs from immutable manifest")
    return {
        "status": "PASS",
        "manifest_sha256": actual,
        "record_total": summary["record_total"],
        "reference_group_total": summary["reference_group_total"],
        "split_counts": summary["record_counts"],
        "family_group_counts": summary["family_group_counts"],
        "training_submission_allowed": False,
        "note": "Dataset integrity PASS is necessary but separate GPU benchmark and explicit launch approval are still required.",
    }


def validate_candidate_dataset(data_dir: Path, *, require_full_coverage: bool = True) -> dict[str, Any]:
    root = data_dir.resolve()
    summary = _validate_corpus(root, require_full_coverage=require_full_coverage)
    manifest = None
    manifest_path = root / "candidate_dataset_manifest.json"
    if manifest_path.exists():
        manifest = verify_candidate_manifest(root)
    elif require_full_coverage:
        _fail("full candidate coverage requires a write-once verified candidate manifest")
    return {"status": "PASS" if require_full_coverage else "PARTIAL_TEST_PASS", "summary": summary, "manifest": manifest}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--build-manifest", action="store_true")
    args = parser.parse_args()
    if args.build_manifest:
        receipt = build_candidate_manifest(args.data_dir)
    else:
        receipt = validate_candidate_dataset(args.data_dir, require_full_coverage=True)
    print(json.dumps(receipt, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
