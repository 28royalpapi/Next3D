#!/usr/bin/env python3
"""Fail-closed builder for NextAI's four-host native-operator Phase 2 dataset.

Only independently captured native-application traces are eligible. This module
never fabricates execution traces, fills missing tool calls, or counts images,
drawings, knowledge lessons, schemas, or authored plans as native operations.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import struct
import shutil
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any
import sys

HOSTS = ("autocad", "revit", "freecad", "bimcraft")
PROFILE_PATH = Path(__file__).with_name("operator_training_profile.v2.json")
TRAINING_PROFILE = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
CURRICULUM_PATH = Path(__file__).with_name("operator_step_curriculum.v1.json")
OPERATOR_CURRICULUM = json.loads(CURRICULUM_PATH.read_text(encoding="utf-8"))
SCENARIO_FAMILY_TO_STAGE = {
    str(family): str(stage)
    for family, stage in OPERATOR_CURRICULUM["scenario_family_to_stage"].items()
}
OPERATOR_STAGE_ORDER = tuple(OPERATOR_CURRICULUM["curriculum_stage_order"])
HOST_BUCKET_TARGETS = {
    str(host): int(count)
    for host, count in TRAINING_PROFILE["host_allocation"].items()
}
MIN_DISTINCT_ARCHITECTURAL_PLANS = int(
    TRAINING_PROFILE["min_distinct_architectural_reference_plans"]
)
REQUIRED_FOOTPRINT_SHAPES = tuple(TRAINING_PROFILE["required_footprint_shapes"])
OPERATOR_STEPS_TARGET = int(TRAINING_PROFILE["phase2"]["additional_optimizer_steps"])
CROSS_HOST_MEP_TARGET = 400
# Kept as a full reference map for reports/tests; preparation defaults to the
# four host buckets only and requires an explicit user-approved CLI opt-in
# before it accepts or counts the additional cross-host MEP bucket.
BUCKET_TARGETS = {**HOST_BUCKET_TARGETS, "cross_host_mep": CROSS_HOST_MEP_TARGET}
TOTAL_HOST_TRAIN_TARGET = sum(HOST_BUCKET_TARGETS.values())
TOTAL_TRAIN_TARGET = TOTAL_HOST_TRAIN_TARGET + CROSS_HOST_MEP_TARGET


def allocation_targets(*, confirm_cross_host_mep_allocation: bool = False) -> dict[str, int]:
    targets = dict(HOST_BUCKET_TARGETS)
    if confirm_cross_host_mep_allocation:
        targets["cross_host_mep"] = CROSS_HOST_MEP_TARGET
    return targets
SPLITS = ("train", "validation", "test")
VISUAL_IMAGE_KINDS = {
    "architectural_floor_plan", "electrical_plan", "mechanical_plan",
    "plumbing_plan", "workspace_snapshot", "legend_or_schedule", "detail",
}
MEP_DISCIPLINES = ("electrical", "mechanical", "plumbing")
REQUIRED_TEST_FAMILIES = tuple(TRAINING_PROFILE["required_test_families"])
REQUIRED_TRAIN_FAMILIES = tuple(TRAINING_PROFILE["required_train_families"])
# Host-specific obligations prevent an architecture-only dataset from passing
# merely because every application has a floor-plan label. These are minimum
# *evidence families*, not synthetic examples or claims that a host exposes a
# capability; every positive record still needs live-discovered tools and a
# native save/reopen receipt.
REQUIRED_HOST_TRAIN_FAMILIES = {
    "autocad": set(REQUIRED_TRAIN_FAMILIES) | {
        "mechanical_detail_to_native_cad", "mechanical_assembly_to_native_cad",
        "electrical_plan_to_native_dwg", "plumbing_plan_to_native_dwg",
    },
    "revit": set(REQUIRED_TRAIN_FAMILIES) | {"mep_coordination", "hvac_coordination"},
    "freecad": set(REQUIRED_TRAIN_FAMILIES) | {
        "mechanical_detail_to_native_cad", "mechanical_assembly_to_native_cad",
    },
    "bimcraft": set(REQUIRED_TRAIN_FAMILIES) | {"mep_coordination", "hvac_coordination"},
}
REQUIRED_HOST_TEST_FAMILIES = {
    "autocad": set(REQUIRED_TEST_FAMILIES) | {
        "mechanical_detail_to_native_cad", "electrical_plan_to_native_dwg",
        "plumbing_plan_to_native_dwg",
    },
    "revit": set(REQUIRED_TEST_FAMILIES) | {"hvac_coordination"},
    "freecad": set(REQUIRED_TEST_FAMILIES) | {"mechanical_detail_to_native_cad"},
    "bimcraft": set(REQUIRED_TEST_FAMILIES) | {"hvac_coordination"},
}
REQUIRED_DESKTOP_ACCEPTANCE_FAMILIES = {
    "autocad": {
        "live_tool_discovery", "native_line", "native_arc", "native_polyline",
        "interactive_selection", "dimensions_and_editing", "architectural_floorplan",
        "architectural_multistorey_plan", "electrical_plan", "plumbing_plan",
        "hvac_plan", "mechanical_3d", "save_close_reopen",
    },
    "freecad": {
        "live_tool_discovery", "sketcher_geometry", "sketcher_constraints",
        "partdesign_pad_pocket_revolution", "partdesign_fillet_chamfer",
        "mechanical_drawing_to_solid", "architectural_floorplan",
        "multistorey_roof_elevation", "mep_schematic", "save_close_reopen",
    },
    "revit": {
        "live_tool_discovery", "levels_grids_walls_rooms", "hosted_doors_windows",
        "architectural_structural_columns", "native_3d_stairs", "roof_elevation_section",
        "hvac_system", "plumbing_system", "electrical_system", "save_close_reopen",
    },
    "bimcraft": {
        "live_tool_discovery", "architecture_wall_room_door_window",
        "architectural_and_structural_columns", "multistorey_stair_roof_views",
        "electrical_system", "plumbing_system", "hvac_system",
        "detail_line_arc_selection", "save_close_reopen",
    },
}
REQUIRED_HOST_DOMAINS = {
    "autocad": {"architecture", "mechanical_design", "electrical_design", "plumbing_design", "hvac_design"},
    "revit": {"architecture", "mep_coordination", "hvac_design"},
    "freecad": {"architecture", "mechanical_design", "hvac_design"},
    "bimcraft": {"architecture", "mep_coordination", "hvac_design"},
}
TASK_DOMAINS = {
    "architecture", "mechanical_design", "electrical_design", "plumbing_design", "hvac_design",
    "mep", "mep_coordination", "architecture_mep", "workflow",
}
FAMILY_VISUAL_DISCIPLINES = {
    "mechanical_detail_to_native_cad": {"mechanical"},
    "mechanical_assembly_to_native_cad": {"mechanical"},
    "electrical_plan_to_native_dwg": {"electrical"},
    "plumbing_plan_to_native_dwg": {"plumbing"},
    "hvac_plan_to_native_dwg": {"mechanical"},
    "hvac_coordination": {"mechanical"},
}
DOMAIN_VISUAL_DISCIPLINES = {
    "mechanical_design": {"mechanical"},
    "electrical_design": {"electrical"},
    "plumbing_design": {"plumbing"},
    "hvac_design": {"mechanical"},
}
FAMILY_REQUIRED_CHECKS = {
    "two_bedroom_variable_plot": {"two_bedrooms_exact", "plot_dimensions_respected"},
    "four_bedroom_apartment_design": {
        "four_bedrooms_exact", "plot_dimensions_respected",
        "entry_circulation_connected", "bedrooms_exterior_windows",
        "room_area_budget_reported",
    },
    "paired_three_bedroom_dogleg_identical_upper": {
        "two_apartments_exact", "six_bedrooms_per_floor",
        "dog_leg_stair_native", "stair_connects_levels",
        "stairwell_slab_opening_aligned", "identical_upper_floor_by_user_request",
        "ground_floor_named", "first_floor_named",
    },
    "distinct_ground_first_floor": {
        "ground_floor_native_plan", "first_floor_native_plan",
        "floor_plate_geometry_distinct", "stair_connects_levels",
    },
    "stairs_doors_windows": {"stair_connects_levels", "doors_present", "windows_present"},
    "native_save_close_reopen": {"native_recompute", "save_close_reopen"},
    "drawing_to_native_reconstruction": {
        "drawing_interpretation_complete", "native_geometry_matches_reference",
    },
    "drawing_symbol_terminology_to_native": {"drawing_interpretation_complete"},
    "mechanical_detail_to_native_cad": {
        "drawing_interpretation_complete", "critical_dimensions_preserved",
        "native_geometry_matches_reference",
    },
    "mechanical_assembly_to_native_cad": {
        "drawing_interpretation_complete", "assembly_components_present",
        "assembly_relationships_preserved", "native_geometry_matches_reference",
    },
    "electrical_plan_to_native_dwg": {
        "drawing_interpretation_complete", "electrical_symbols_mapped",
        "electrical_routes_connected", "native_geometry_matches_reference",
    },
    "plumbing_plan_to_native_dwg": {
        "drawing_interpretation_complete", "plumbing_symbols_mapped",
        "plumbing_network_connected", "native_geometry_matches_reference",
    },
    "hvac_plan_to_native_dwg": {
        "drawing_interpretation_complete", "hvac_symbols_mapped",
        "supply_return_exhaust_routes_connected", "hvac_plant_and_terminals_present",
        "hvac_floor_sheet_coverage", "native_geometry_matches_reference",
    },
    "hvac_coordination": {
        "hvac_system_connected", "supply_return_exhaust_separated",
        "hvac_plant_equipment_and_terminals_present", "hvac_vertical_riser_continuity",
        "hvac_floor_sheet_coverage", "architecture_hvac_clashes_checked",
    },
    "mep_coordination": {
        "mep_routes_connected", "mep_vertical_riser_continuity", "mep_floor_sheet_coverage",
    },
    "native_line_operation": {"native_line_created", "line_dimensions_verified", "live_tool_schema_used"},
    "native_arc_operation": {"native_arc_created", "arc_geometry_verified", "arc_construction_method_confirmed", "live_tool_schema_used"},
    "interactive_region_selection": {"workspace_selection_observed", "cursor_region_selection_confirmed", "selected_entities_verified"},
    "footprint_shape_generalization": {"footprint_topology_valid", "footprint_shape_matches_confirmed_intent", "footprint_boundary_geometry_verified"},
    "floor_area_budget_optimization": {"room_area_targets_verified", "net_gross_area_budget_checked", "remaining_area_reported_or_confirmed_intentionally_unused"},
    "elevation_generation": {"front_elevation_generated", "rear_elevation_generated", "left_elevation_generated", "right_elevation_generated", "building_orientation_verified"},
    "section_generation": {"section_cut_valid", "level_heights_and_vertical_relationships_verified"},
    "architecture_linked_mep_generation": {"mep_service_discipline_identified", "mep_routes_connected", "architectural_reference_link_verified", "mep_geometry_matches_same_floor_plan"},
}


class DatasetError(ValueError):
    """Raised when the phase-two native evidence or its allocation is invalid."""


def curriculum_stage_for_scenario(scenario_family: str) -> str:
    """Map one verified native task family to its reviewed Phase 2 learning stage."""
    family = str(scenario_family or "").strip()
    stage = SCENARIO_FAMILY_TO_STAGE.get(family)
    if stage is None:
        raise DatasetError(
            f"Scenario family {family!r} has no explicit Phase 2 curriculum stage."
        )
    if stage not in OPERATOR_STAGE_ORDER:
        raise DatasetError(
            f"Scenario family {family!r} maps to unknown curriculum stage {stage!r}."
        )
    return stage


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise DatasetError(message)


def _sha(value: Any, label: str) -> str:
    value = str(value or "").lower()
    _require(len(value) == 64 and all(ch in "0123456789abcdef" for ch in value),
             f"{label} must be a lowercase SHA-256 digest")
    return value


def _artifact(root: Path, item: dict[str, Any], label: str) -> Path:
    _require(isinstance(item, dict), f"{label} artifact descriptor is missing")
    relative = str(item.get("path") or "")
    _require(relative and not Path(relative).is_absolute(), f"{label} path must be relative")
    target = (root / relative).resolve()
    try:
        target.relative_to(root.resolve())
    except ValueError as exc:
        raise DatasetError(f"{label} path escapes the evidence root") from exc
    _require(target.is_file(), f"{label} evidence file is missing: {relative}")
    expected = _sha(item.get("sha256"), f"{label}.sha256")
    actual = sha256_file(target)
    _require(actual == expected, f"{label} SHA-256 does not match the actual file: {relative}")
    return target


def _validate_native_host_acceptance(root: Path) -> dict[str, Any]:
    """Require independent native desktop acceptance for all four supported hosts."""
    report_path = root / "native_host_acceptance.v1.json"
    _require(
        report_path.is_file(),
        "Actual four-host desktop acceptance is missing: native_host_acceptance.v1.json",
    )
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DatasetError(f"Native host acceptance report is not valid JSON: {exc}") from exc

    _require(
        report.get("schema_version") == "nextai.native-host-acceptance.v1",
        "Unsupported native host acceptance report schema.",
    )
    _require(report.get("status") == "PASS", "Native host acceptance report status must be PASS.")
    _require(report.get("actual_desktop_acceptance") is True,
             "Acceptance must have been executed in the actual desktop applications.")
    _require(report.get("simulation") is False,
             "Simulated/CI-only host results cannot satisfy desktop acceptance.")
    captured_at = str(report.get("captured_at_utc") or "").strip()
    _require(captured_at, "Native host acceptance report needs captured_at_utc.")

    hosts = report.get("hosts")
    _require(isinstance(hosts, dict) and set(hosts) == set(HOSTS),
             "Desktop acceptance must contain exactly AutoCAD, FreeCAD, Revit and BIMCraft.")
    host_summaries: dict[str, Any] = {}

    for host in HOSTS:
        entry = hosts.get(host)
        _require(isinstance(entry, dict), f"{host}: desktop acceptance entry is missing.")
        for field in ("application_version", "addon_version", "active_document", "units"):
            _require(str(entry.get(field) or "").strip(), f"{host}: {field} is required.")
        _require(entry.get("actual_desktop_run") is True,
                 f"{host}: acceptance did not confirm an actual desktop run.")
        _require(entry.get("simulation") is False,
                 f"{host}: simulated acceptance is not allowed.")
        _require(entry.get("host_process_observed") is True,
                 f"{host}: native host process was not observed.")
        process_id = entry.get("host_process_id")
        _require(isinstance(process_id, int) and process_id > 0,
                 f"{host}: a real host process ID is required.")

        catalogue_path = _artifact(root, entry.get("live_tool_catalogue"), f"{host}.live_tool_catalogue")
        try:
            catalogue = json.loads(catalogue_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise DatasetError(f"{host}: live native tool catalogue is not valid JSON: {exc}") from exc
        _require(catalogue.get("host_id") == host,
                 f"{host}: live tool catalogue belongs to a different host.")
        _require(catalogue.get("capture_mode") == "live_application",
                 f"{host}: tool catalogue must be captured from the live application.")
        _require(catalogue.get("host_version") == entry.get("application_version"),
                 f"{host}: tool catalogue application version does not match the host report.")
        tool_items = catalogue.get("tools")
        _require(isinstance(tool_items, list) and tool_items,
                 f"{host}: live tool catalogue is empty.")
        tool_schemas: dict[str, str] = {}
        for tool in tool_items:
            _require(isinstance(tool, dict), f"{host}: live tool catalogue has a malformed tool.")
            tool_id = str(tool.get("tool_id") or "").strip()
            _require(tool_id, f"{host}: a live tool is missing tool_id.")
            _require(tool.get("executable") is True,
                     f"{host}: tool {tool_id!r} is not marked executable by its native adapter.")
            _require(isinstance(tool.get("input_schema"), dict),
                     f"{host}: tool {tool_id!r} is missing its exact input_schema.")
            tool_schemas[tool_id] = _sha(
                tool.get("schema_sha256"), f"{host}.tools[{tool_id}].schema_sha256"
            )

        runs = entry.get("test_runs")
        _require(isinstance(runs, list) and runs,
                 f"{host}: no actual desktop acceptance test runs were supplied.")
        observed_families: set[str] = set()
        seen_test_ids: set[str] = set()
        for index, run in enumerate(runs):
            label = f"{host}.test_runs[{index}]"
            _require(isinstance(run, dict), f"{label} must be an object.")
            test_id = str(run.get("test_id") or "").strip()
            _require(test_id and test_id not in seen_test_ids,
                     f"{label}: test_id must be non-empty and unique.")
            seen_test_ids.add(test_id)
            family = str(run.get("capability_family") or "").strip()
            _require(family in REQUIRED_DESKTOP_ACCEPTANCE_FAMILIES[host],
                     f"{label}: unexpected desktop acceptance family {family!r}.")
            _require(run.get("status") == "PASS", f"{label}: test did not pass.")
            for field in ("actual_desktop_run", "host_process_observed",
                          "native_result_verified", "geometry_validation_pass"):
                _require(run.get(field) is True, f"{label}: {field} must be true.")
            _require(run.get("host_process_id") == process_id,
                     f"{label}: test run is not tied to the observed native host process.")

            used_tools = run.get("tools_used")
            _require(isinstance(used_tools, list) and used_tools,
                     f"{label}: tools_used must list actual native operations.")
            schema_hashes = run.get("tool_schema_hashes")
            _require(isinstance(schema_hashes, dict),
                     f"{label}: exact live tool schema hashes are missing.")
            for tool_id in used_tools:
                _require(tool_id in tool_schemas,
                         f"{label}: tool {tool_id!r} was not present in the live host catalogue.")
                _require(
                    schema_hashes.get(tool_id) == tool_schemas[tool_id],
                    f"{label}: the action schema hash for {tool_id!r} does not match live discovery.",
                )

            receipt_path = _artifact(root, run.get("native_execution_receipt"), f"{label}.native_execution_receipt")
            try:
                receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise DatasetError(f"{label}: native execution receipt is not valid JSON: {exc}") from exc
            _require(receipt.get("host_id") == host and receipt.get("test_id") == test_id,
                     f"{label}: native execution receipt host/test identity mismatch.")
            _require(receipt.get("application_version") == entry.get("application_version"),
                     f"{label}: native execution receipt application version mismatch.")
            _require(receipt.get("host_process_id") == process_id,
                     f"{label}: native execution receipt came from a different host process.")
            _require(receipt.get("status") == "succeeded",
                     f"{label}: native execution receipt is not a successful native result.")
            _require(isinstance(receipt.get("native_object_ids"), list) and receipt["native_object_ids"],
                     f"{label}: successful execution has no resulting native object/selection IDs.")
            _require(receipt.get("geometry_validation") == "PASS",
                     f"{label}: native geometry validation did not pass.")
            operations = receipt.get("operations")
            _require(isinstance(operations, list) and operations,
                     f"{label}: receipt must retain the ordered native operation arguments.")
            operation_tool_ids: set[str] = set()
            for operation_index, operation in enumerate(operations):
                operation_label = f"{label}.operations[{operation_index}]"
                _require(isinstance(operation, dict), f"{operation_label} must be an object.")
                operation_tool_id = str(operation.get("tool_id") or "").strip()
                _require(operation_tool_id in tool_schemas,
                         f"{operation_label}: native operation tool was not discovered live.")
                _require(isinstance(operation.get("arguments"), dict),
                         f"{operation_label}: exact native operation arguments are missing.")
                _require(operation.get("schema_sha256") == tool_schemas[operation_tool_id],
                         f"{operation_label}: native operation schema hash does not match live discovery.")
                _require(operation.get("status") == "succeeded",
                         f"{operation_label}: native operation did not succeed.")
                operation_object_ids = operation.get("native_object_ids")
                _require(isinstance(operation_object_ids, list) and operation_object_ids,
                         f"{operation_label}: native operation has no resulting object IDs.")
                operation_tool_ids.add(operation_tool_id)
            _require(operation_tool_ids == set(used_tools),
                     f"{label}: tools_used does not match the actual ordered operation receipt.")

            _artifact(root, run.get("saved_project"), f"{label}.saved_project")
            round_trip = run.get("save_close_reopen")
            _require(isinstance(round_trip, dict), f"{label}: save_close_reopen receipt is missing.")
            for field in ("save_pass", "close_confirmed", "reopen_confirmed", "post_reopen_validation_pass"):
                _require(round_trip.get(field) is True, f"{label}: {field} must be true.")

            observed_families.add(family)

        missing = REQUIRED_DESKTOP_ACCEPTANCE_FAMILIES[host] - observed_families
        _require(not missing, f"{host}: required desktop acceptance tests are missing: {sorted(missing)}")
        host_summaries[host] = {
            "application_version": entry["application_version"],
            "addon_version": entry["addon_version"],
            "live_tool_count": len(tool_schemas),
            "passed_test_count": len(runs),
            "required_test_families": sorted(REQUIRED_DESKTOP_ACCEPTANCE_FAMILIES[host]),
            "observed_test_families": sorted(observed_families),
            "host_process_id": process_id,
        }

    return {
        "status": "PASS",
        "report_sha256": sha256_file(report_path),
        "captured_at_utc": captured_at,
        "host_results": host_summaries,
        "actual_desktop_acceptance": True,
        "simulation": False,
    }


def _image_dimensions(path: Path) -> tuple[int, int, str]:
    """Read image dimensions from PNG/JPEG/WebP headers without image-library dependencies."""
    data = path.read_bytes()
    if len(data) < 32:
        raise DatasetError(f"Visual input image is truncated or unsupported: {path.name}")
    if data.startswith(bytes([137]) + b"PNG" + bytes([13, 10, 26, 10])):
        width, height = struct.unpack(">II", data[16:24])
        return width, height, "png"
    if data[:2] == b"\\xff\\xd8":
        offset = 2
        while offset + 4 <= len(data):
            if data[offset] != 0xFF:
                offset += 1
                continue
            while offset < len(data) and data[offset] == 0xFF:
                offset += 1
            if offset >= len(data):
                break
            marker = data[offset]
            offset += 1
            if marker in (0xD8, 0xD9) or 0xD0 <= marker <= 0xD7:
                continue
            if offset + 2 > len(data):
                break
            segment_length = struct.unpack(">H", data[offset:offset + 2])[0]
            if segment_length < 2 or offset + segment_length > len(data):
                break
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                if segment_length < 7:
                    break
                height, width = struct.unpack(">HH", data[offset + 3:offset + 7])
                return width, height, "jpeg"
            offset += segment_length
        raise DatasetError(f"JPEG visual input has no valid frame dimensions: {path.name}")
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        chunk = data[12:16]
        if chunk == b"VP8X" and len(data) >= 30:
            width = 1 + int.from_bytes(data[24:27], "little")
            height = 1 + int.from_bytes(data[27:30], "little")
            return width, height, "webp"
        if chunk == b"VP8 " and len(data) >= 30:
            width = int.from_bytes(data[26:28], "little") & 0x3FFF
            height = int.from_bytes(data[28:30], "little") & 0x3FFF
            return width, height, "webp"
        if chunk == b"VP8L" and len(data) >= 25:
            bits = int.from_bytes(data[21:25], "little")
            width = (bits & 0x3FFF) + 1
            height = ((bits >> 14) & 0x3FFF) + 1
            return width, height, "webp"
    raise DatasetError(f"Visual input must be a supported PNG, JPEG or WebP image: {path.name}")


def _validate_visual_inputs(
    record: dict[str, Any],
    evidence_root: Path,
    *,
    allow_test_fixture: bool = False,
) -> tuple[list[dict[str, Any]], set[str]]:
    """Validate visual reference sheets, provenance and distinct storey coverage."""
    record_id = str(record.get("record_id") or "<missing>")
    raw_items = record.get("visual_inputs")
    _require(isinstance(raw_items, list) and raw_items,
             f"{record_id}: at least one visual reference or native workspace image is required")
    normalized: list[dict[str, Any]] = []
    sheet_ids: set[str] = set()
    image_hashes: set[str] = set()
    disciplines: set[str] = set()
    allowed_disciplines = {"architecture", "electrical", "mechanical", "plumbing", "coordination"}
    kind_to_discipline = {
        "architectural_floor_plan": "architecture",
        "electrical_plan": "electrical",
        "mechanical_plan": "mechanical",
        "plumbing_plan": "plumbing",
    }
    for index, item in enumerate(raw_items):
        _require(isinstance(item, dict), f"{record_id}: visual_inputs[{index}] must be an object")
        sheet_id = str(item.get("sheet_id") or "").strip()
        _require(sheet_id and sheet_id not in sheet_ids,
                 f"{record_id}: visual sheet IDs must be present and unique")
        sheet_ids.add(sheet_id)
        kind = str(item.get("kind") or "")
        _require(kind in VISUAL_IMAGE_KINDS,
                 f"{record_id}: visual sheet {sheet_id} has unsupported kind {kind!r}")
        discipline = str(item.get("discipline") or "")
        _require(discipline in allowed_disciplines,
                 f"{record_id}: visual sheet {sheet_id} has unsupported discipline {discipline!r}")
        expected_discipline = kind_to_discipline.get(kind)
        if expected_discipline:
            _require(discipline == expected_discipline,
                     f"{record_id}: {kind} must be tagged as {expected_discipline}")
        if kind == "workspace_snapshot":
            _require(discipline in {"architecture", "electrical", "mechanical", "plumbing", "coordination"},
                     f"{record_id}: workspace snapshot must identify its observed discipline")
        title = str(item.get("title") or "").strip()
        scale = str(item.get("scale") or "").strip()
        _require(title and scale,
                 f"{record_id}: visual sheet {sheet_id} must retain its title and drawing scale")
        level_id = item.get("level_id")
        if kind == "architectural_floor_plan":
            _require(isinstance(level_id, str) and level_id.strip(),
                     f"{record_id}: each architectural floor-plan image must identify its own level_id")
        elif level_id is not None:
            _require(isinstance(level_id, str) and level_id.strip(),
                     f"{record_id}: level_id must be a non-empty string or null")

        artifact = item.get("artifact")
        image_path = _artifact(evidence_root, artifact, f"{record_id}.visual_inputs[{sheet_id}]")
        _require(image_path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"},
                 f"{record_id}: visual input {sheet_id} must be a PNG, JPEG or WebP raster")
        size_bytes = image_path.stat().st_size
        _require(1024 <= size_bytes <= 25 * 1024 * 1024,
                 f"{record_id}: visual input {sheet_id} has implausible file size {size_bytes} bytes")
        width, height, encoding = _image_dimensions(image_path)
        _require(width >= 512 and height >= 512,
                 f"{record_id}: visual input {sheet_id} is too small to teach drawing reading ({width}x{height})")
        _require(width <= 12000 and height <= 12000,
                 f"{record_id}: visual input {sheet_id} exceeds the safe image dimension limit")
        digest = str(artifact.get("sha256")).lower()
        _require(digest not in image_hashes,
                 f"{record_id}: duplicate visual image bytes cannot stand in for a distinct sheet")
        image_hashes.add(digest)

        source = item.get("source")
        _require(isinstance(source, dict), f"{record_id}: visual sheet {sheet_id} needs source and licensing evidence")
        _require(source.get("terms_reviewed") is True,
                 f"{record_id}: visual sheet {sheet_id} terms were not reviewed")
        _require(source.get("permission_status") == "granted",
                 f"{record_id}: visual sheet {sheet_id} permission is not granted")
        _require(str(source.get("license") or "").strip(),
                 f"{record_id}: visual sheet {sheet_id} license is missing")
        source_type = source.get("source_type")
        _require(source_type in {"native_application_session", "user_owned", "public_open_license"},
                 f"{record_id}: visual sheet {sheet_id} has unapproved source_type")
        if source_type == "user_owned":
            _require(source.get("user_consent") is True,
                     f"{record_id}: user-owned visual sheet {sheet_id} needs explicit training consent")
        if source_type == "public_open_license":
            _require(str(source.get("source_uri") or "").startswith(("https://", "http://")),
                     f"{record_id}: openly licensed visual sheet {sheet_id} needs its source URI")
        if source_type == "native_application_session":
            _require(record.get("provenance", {}).get("application_process_observed") is True,
                     f"{record_id}: native visual sheet {sheet_id} needs a verified host process")

        disciplines.add(discipline)
        normalized.append({
            "sheet_id": sheet_id,
            "kind": kind,
            "discipline": discipline,
            "level_id": level_id,
            "title": title,
            "scale": scale,
            "image_path": str(image_path.relative_to(evidence_root.resolve())),
            "image_sha256": digest,
            "width": width,
            "height": height,
            "encoding": encoding,
            "source_type": source_type,
        })

    task = record.get("task") or {}
    family = str(task.get("scenario_family") or "")
    domain = str(task.get("domain") or "")
    if domain in {"architecture", "architecture_mep"} or family in {
        "two_bedroom_variable_plot", "distinct_ground_first_floor", "stairs_doors_windows",
        "floor_plan_create", "floor_plan_modify", "footprint_shape_generalization",
        "floor_area_budget_optimization", "elevation_generation", "section_generation",
    }:
        _require("architecture" in disciplines,
                 f"{record_id}: architectural operator task has no architectural drawing image")
    if family == "distinct_ground_first_floor":
        floor_sheets = [
            item for item in normalized
            if item["kind"] == "architectural_floor_plan" and item["discipline"] == "architecture"
        ]
        levels = {str(item["level_id"]).casefold() for item in floor_sheets}
        ground_aliases = {"ground", "ground_floor", "level_0", "0"}
        first_aliases = {"first", "first_floor", "level_1", "1"}
        _require(len(floor_sheets) >= 2 and
                 bool(levels & ground_aliases) and bool(levels & first_aliases),
                 f"{record_id}: distinct ground/first floor training needs separate ground and first floor images")
        _require(len({item["image_sha256"] for item in floor_sheets}) == len(floor_sheets),
                 f"{record_id}: ground and upper-floor visual sheets must contain distinct image evidence")
    if family == "architecture_linked_mep_generation":
        service = str(task.get("service_discipline") or "")
        _require(service in MEP_DISCIPLINES,
                 f"{record_id}: architecture-linked MEP task must identify electrical, mechanical or plumbing")
        _require(any(item["kind"] == f"{service}_plan" for item in normalized),
                 f"{record_id}: architecture-linked MEP task needs its matching service drawing")
        _require("architecture" in disciplines,
                 f"{record_id}: MEP training must reference the same architectural floor plan")
    if bucket := record.get("allocation_bucket"):
        if bucket == "cross_host_mep":
            service = str(task.get("service_discipline") or "")
            _require(service in MEP_DISCIPLINES,
                     f"{record_id}: MEP visual evidence must name electrical, mechanical or plumbing")
            expected_kind = f"{service}_plan"
            _require(any(item["kind"] == expected_kind for item in normalized),
                     f"{record_id}: {service} operation has no matching {expected_kind} image evidence")
            _require("architecture" in disciplines or "coordination" in disciplines,
                     f"{record_id}: MEP plan must be paired with its architectural/coordination background")
    return normalized, disciplines


def validate_record(
    record: dict[str, Any],
    evidence_root: Path,
    *,
    allow_test_fixture: bool = False,
    confirm_cross_host_mep_allocation: bool = False,
) -> dict[str, Any]:
    """Validate one real host trace and verify the hashes of its saved evidence."""
    _require(isinstance(record, dict), "record must be a JSON object")
    _require(record.get("schema_version") == "nextai.native-operator-trace.v1",
             "unsupported native-operator trace schema")
    record_id = str(record.get("record_id") or "")
    _require(record_id, "record_id is required")
    split = record.get("split")
    _require(split in SPLITS, f"{record_id}: split must be train, validation or test")

    bucket = record.get("allocation_bucket")
    _require(
        bucket in HOST_BUCKET_TARGETS
        or (bucket == "cross_host_mep" and confirm_cross_host_mep_allocation),
        f"{record_id}: allocation bucket {bucket!r} is not enabled; the 400-record "
        "cross_host_mep bucket requires explicit --confirm-cross-host-mep-allocation approval",
    )
    host_scope = record.get("host_scope")
    _require(isinstance(host_scope, list) and host_scope, f"{record_id}: host_scope is required")
    _require(len(host_scope) == len(set(host_scope)), f"{record_id}: host_scope contains duplicates")
    _require(set(host_scope).issubset(HOSTS), f"{record_id}: host_scope has an unsupported host")
    if bucket == "cross_host_mep":
        # Each sample is one host's native action-plan turn. Coordinated plans are
        # linked by project_lineage_id across the four hosts; the dataset audit
        # verifies coverage of every host in both train and held-out MEP splits.
        _require(len(host_scope) == 1, f"{record_id}: one native action-plan record must target exactly one active host")
    else:
        _require(host_scope == [bucket], f"{record_id}: host-specific bucket must use exactly its named host")

    lineage = str(record.get("project_lineage_id") or "")
    _require(lineage, f"{record_id}: project_lineage_id is required")
    task = record.get("task") or {}
    _require(str(task.get("prompt") or "").strip(), f"{record_id}: task prompt is missing")
    visual_inputs, visual_disciplines = _validate_visual_inputs(record, evidence_root, allow_test_fixture=allow_test_fixture)
    _require(task.get("task_type") in {
        "inspect", "discover", "intake", "create", "modify", "coordinate",
        "save_reopen", "recover", "revise",
    }, f"{record_id}: task_type is not an operator task")
    family = str(task.get("scenario_family") or "")
    _require(family, f"{record_id}: scenario_family is required")
    specification = task.get("confirmed_specification") or {}
    if family == "footprint_shape_generalization":
        footprint_shape = str(specification.get("footprint_shape") or "").strip().lower()
        _require(footprint_shape in set(REQUIRED_FOOTPRINT_SHAPES),
                 f"{record_id}: footprint_shape_generalization must name one of {list(REQUIRED_FOOTPRINT_SHAPES)}")
    else:
        footprint_shape = None
    if family == "architecture_linked_mep_generation":
        _require(task.get("service_discipline") in MEP_DISCIPLINES,
                 f"{record_id}: architecture-linked MEP trace must identify electrical, mechanical or plumbing")
    domain = str(task.get("domain") or "")
    _require(domain in TASK_DOMAINS,
             f"{record_id}: unsupported task domain")
    specification = task.get("confirmed_specification")
    _require(isinstance(specification, dict), f"{record_id}: confirmed specification must be an object")
    _require(isinstance(task.get("acceptance_requirements"), list) and task["acceptance_requirements"],
             f"{record_id}: explicit acceptance_requirements are required")
    if bucket == "cross_host_mep":
        _require(domain in {"mep", "mep_coordination", "architecture_mep"},
                 f"{record_id}: cross_host_mep bucket must contain MEP coordination work")
        _require(task.get("service_discipline") in MEP_DISCIPLINES,
                 f"{record_id}: MEP trace must name electrical, mechanical or plumbing service_discipline")
    required_visual_disciplines = set(FAMILY_VISUAL_DISCIPLINES.get(family, set()))
    required_visual_disciplines.update(DOMAIN_VISUAL_DISCIPLINES.get(domain, set()))
    if domain in {"mep", "mep_coordination", "architecture_mep"} and task.get("service_discipline"):
        required_visual_disciplines.add(str(task["service_discipline"]))
    if required_visual_disciplines:
        _require(required_visual_disciplines.issubset(visual_disciplines),
                 f"{record_id}: {family} / {domain} requires matching "
                 f"{sorted(required_visual_disciplines)} drawing imagery")

    model_io = record.get("model_io") or {}
    model_contract = model_io.get("contract")
    model_input = model_io.get("input")
    model_target = model_io.get("target")
    _require(isinstance(model_input, dict), f"{record_id}: model_io.input must be an object")
    _require(isinstance(model_target, dict), f"{record_id}: model_io.target must be an object")
    if domain in {"mechanical_design", "electrical_design", "plumbing_design", "hvac_design"}:
        _require(model_contract == "nextai_action_plan.v2",
                 f"{record_id}: mechanical/electrical/plumbing/HVAC drawing reconstruction requires the native action-plan contract")
    if family == "footprint_shape_generalization":
        _require(model_contract == "nextai_action_plan.v2",
                 f"{record_id}: footprint-shape generalisation must use the native action-plan contract; the current Designer Control floor-plan schema only supports a rectangular envelope and rectangular rooms.")
    if model_contract == "nextai_designer_control.v1":
        _require(bucket != "cross_host_mep",
                 f"{record_id}: the current Designer Control contract cannot supervise MEP host execution")
        _require(domain not in {"mechanical_design", "electrical_design", "plumbing_design", "hvac_design"},
                 f"{record_id}: Designer Control is architectural; use the native action-plan contract for engineering drawings")
        _require(isinstance(model_input.get("host_context"), dict),
                 f"{record_id}: Designer Control host_context is missing")
        model_host = str(model_input["host_context"].get("host_id") or "")
        _require(model_host in host_scope and len(host_scope) == 1,
                 f"{record_id}: Designer Control model input must identify the one active host")
        runtime_host = (record.get("runtime") or {}).get("hosts", {}).get(model_host, {})
        _require(str(model_input["host_context"].get("application_version") or "") ==
                 str(runtime_host.get("application_version") or ""),
                 f"{record_id}: model host version does not match the captured native session")
        _require(isinstance(model_input.get("confirmed_brief"), dict),
                 f"{record_id}: Designer Control confirmed_brief is missing")
        _require(str(model_input.get("user_message") or "").strip(),
                 f"{record_id}: Designer Control user_message is missing")
        _require(set(model_target) == {"message", "brief_updates", "floor_plan", "building_spec"},
                 f"{record_id}: Designer Control target must use its exact four-property runtime response")
        _require(isinstance(model_target.get("message"), str) and model_target["message"].strip(),
                 f"{record_id}: Designer Control target message is missing")
        _require(isinstance(model_target.get("brief_updates"), dict),
                 f"{record_id}: Designer Control brief_updates must be an object")
        floor_plan_target = model_target.get("floor_plan")
        building_target = model_target.get("building_spec")
        _require((isinstance(floor_plan_target, dict) and building_target is None) or
                 (floor_plan_target is None and isinstance(building_target, dict)),
                 f"{record_id}: provide exactly one of floor_plan or building_spec")
        if family == "distinct_ground_first_floor":
            _require(isinstance(building_target, dict),
                     f"{record_id}: distinct ground/first floor scenario must target building_spec")
            target_levels = building_target.get("levels")
            _require(isinstance(target_levels, list) and len(target_levels) >= 2,
                     f"{record_id}: building_spec must contain separate level plans")
    elif model_contract == "nextai_action_plan.v2":
        _require(len(host_scope) == 1,
                 f"{record_id}: one action-plan turn must target exactly one active native host")
        host_id = host_scope[0]
        host_context = model_input.get("host_context")
        _require(isinstance(host_context, dict) and host_context.get("host_id") == host_id,
                 f"{record_id}: action plan must identify the active native host")
        _require(str(model_input.get("user_message") or "").strip(),
                 f"{record_id}: action-plan user_message is missing")
        _require(isinstance(model_input.get("confirmed_specification"), dict),
                 f"{record_id}: action-plan confirmed_specification is missing")
        _require(isinstance(model_input.get("available_native_tools"), list)
                 and model_input["available_native_tools"],
                 f"{record_id}: action plan must be grounded in live-discovered host tools")
        plan = model_target
        _require(plan.get("schema_version") == "2.0.0",
                 f"{record_id}: target must use native action-plan schema 2.0.0")
        _require(plan.get("host", {}).get("host_id") == host_id,
                 f"{record_id}: action-plan host differs from the active native host")
        _require(isinstance(plan.get("steps"), list) and plan["steps"],
                 f"{record_id}: action plan must contain executed native operations")
        if task.get("service_discipline") is not None:
            _require(model_input.get("service_discipline") == task.get("service_discipline"),
                     f"{record_id}: action-plan input must name the confirmed MEP service discipline")
        if bucket == "cross_host_mep":
            _require(model_input.get("service_discipline") in MEP_DISCIPLINES,
                     f"{record_id}: cross-host MEP action plan must name electrical, mechanical or plumbing")
        elif domain in {"mechanical_design", "electrical_design", "plumbing_design", "hvac_design"}:
            expected_discipline = {
                "mechanical_design": "mechanical",
                "electrical_design": "electrical",
                "plumbing_design": "plumbing",
                "hvac_design": "mechanical",
            }[domain]
            _require(model_input.get("drawing_discipline") == expected_discipline,
                     f"{record_id}: drawing_discipline must match the requested engineering drawing domain")

        runtime_tools = [
            item for item in (record.get("runtime") or {}).get("available_tools", [])
            if item.get("host") == host_id
        ]
        input_tool_index = {
            (item.get("tool_id"), item.get("schema_version")): item.get("schema")
            for item in model_input["available_native_tools"]
            if item.get("host") == host_id
        }
        runtime_tool_index = {
            (item.get("tool_id"), item.get("schema_version")): item.get("schema")
            for item in runtime_tools
        }
        _require(bool(runtime_tool_index) and input_tool_index == runtime_tool_index,
                 f"{record_id}: model input tool catalogue must exactly match the captured live host catalogue")

        interpretation = plan.get("drawing_interpretation")
        _require(isinstance(interpretation, dict),
                 f"{record_id}: action plan must include a structured drawing_interpretation")
        visual_sheet_ids = {str(item.get("sheet_id")) for item in visual_inputs}
        cited_sheets = interpretation.get("source_sheet_ids")
        _require(isinstance(cited_sheets, list) and cited_sheets
                 and set(cited_sheets).issubset(visual_sheet_ids),
                 f"{record_id}: drawing interpretation must cite the supplied source sheets")
        for field, required_fields in (
            ("symbols", ("symbol", "meaning", "source_sheet_id")),
            ("terminology", ("term", "meaning", "source_sheet_id")),
            ("dimensions", ("value", "unit", "meaning", "source_sheet_id")),
        ):
            items = interpretation.get(field)
            _require(isinstance(items, list) and items,
                     f"{record_id}: drawing interpretation must include non-empty {field}")
            for index, item in enumerate(items):
                _require(isinstance(item, dict)
                         and all(item.get(key) is not None and str(item.get(key)).strip()
                                 for key in required_fields),
                         f"{record_id}: drawing interpretation {field}[{index}] is incomplete")
                _require(item.get("source_sheet_id") in cited_sheets,
                         f"{record_id}: drawing interpretation {field}[{index}] cites an unknown sheet")
        relationships = interpretation.get("relationships")
        uncertainties = interpretation.get("uncertainties")
        _require(isinstance(relationships, list) and isinstance(uncertainties, list),
                 f"{record_id}: drawing interpretation must include relationships and uncertainties arrays")

        discovered = {
            (item.get("tool_id"), item.get("schema_version"))
            for item in runtime_tools
        }
        mutating_steps = False
        valid_risks = {"read_only", "reversible_change", "project_change", "external_effect", "engineering_analysis"}
        for step_index, step in enumerate(plan["steps"]):
            _require((step.get("tool"), step.get("tool_schema_version")) in discovered,
                     f"{record_id}: action-plan step {step_index} is not in the live host tool catalogue")
            _require(isinstance(step.get("arguments"), dict),
                     f"{record_id}: action-plan step {step_index} arguments must be an object")
            risk = step.get("risk")
            _require(risk in valid_risks,
                     f"{record_id}: action-plan step {step_index} has an invalid risk classification")
            if risk != "read_only":
                mutating_steps = True
                _require(step.get("confirmation") in {"before_step", "before_plan_execution"},
                         f"{record_id}: mutating action-plan steps require explicit confirmation policy")
        if mutating_steps:
            _require(plan.get("approved_by_user") is True,
                     f"{record_id}: mutating action-plan requires explicit user approval")
    else:
        raise DatasetError(
            f"{record_id}: model_io.contract must match the app runtime (Designer Control v1 "
            "or the native action-plan v2 broker contract)"
        )
    if model_contract == "nextai_designer_control.v1":
        _validate_designer_target(record, model_target)

    runtime = record.get("runtime") or {}
    host_runtime = runtime.get("hosts") or {}
    _require(set(host_scope).issubset(host_runtime), f"{record_id}: runtime details missing for a host")
    for host in host_scope:
        details = host_runtime[host]
        _require(str(details.get("application_version") or "").strip(),
                 f"{record_id}: {host} application_version is missing")
        _require(str(details.get("tool_schema_version") or "").strip(),
                 f"{record_id}: {host} tool_schema_version is missing")
        _require(str(details.get("session_id") or "").strip(),
                 f"{record_id}: {host} native session_id is missing")
        pid = details.get("process_id")
        _require(isinstance(pid, int) and pid > 0,
                 f"{record_id}: {host} native application process_id is missing")

    tools = runtime.get("available_tools")
    _require(isinstance(tools, list) and tools, f"{record_id}: runtime tool catalogue is missing")
    tool_index: dict[tuple[str, str, str], dict[str, Any]] = {}
    for tool in tools:
        key = (
            str(tool.get("host") or ""),
            str(tool.get("tool_id") or ""),
            str(tool.get("schema_version") or ""),
        )
        _require(key[0] in host_scope and key[1] and key[2],
                 f"{record_id}: a discovered tool has invalid host/id/schema version")
        _require(isinstance(tool.get("schema"), dict) and tool["schema"],
                 f"{record_id}: tool {key[1]} is missing its argument schema")
        _require(key not in tool_index, f"{record_id}: duplicate discovered tool {key}")
        tool_index[key] = tool

    states = record.get("native_states") or {}
    before = states.get("before") or {}
    after = states.get("after") or {}
    before_hash = _sha(before.get("sha256"), f"{record_id}.native_states.before.sha256")
    after_hash = _sha(after.get("sha256"), f"{record_id}.native_states.after.sha256")
    _require(isinstance(before.get("state_summary"), dict),
             f"{record_id}: pre-operation native workspace summary is missing")
    _require(isinstance(after.get("state_summary"), dict),
             f"{record_id}: post-operation native workspace summary is missing")

    actions = record.get("actions")
    _require(isinstance(actions, list) and actions, f"{record_id}: executed native actions are missing")
    prior_hash = before_hash
    used_hosts = set()
    for index, action in enumerate(actions):
        _require(action.get("sequence") == index,
                 f"{record_id}: action sequence must be contiguous from zero")
        host = str(action.get("host") or "")
        tool_id = str(action.get("tool_id") or "")
        schema_version = str(action.get("tool_schema_version") or "")
        _require(host in host_scope, f"{record_id}: action references a host outside host_scope")
        used_hosts.add(host)
        _require((host, tool_id, schema_version) in tool_index,
                 f"{record_id}: action references a tool/schema not discovered at runtime")
        _require(isinstance(action.get("arguments"), dict),
                 f"{record_id}: action arguments must be a typed object")
        _require(action.get("status") == "succeeded",
                 f"{record_id}: only successful native action traces count toward positive operator data")
        _require(isinstance(action.get("native_result"), dict) and action["native_result"],
                 f"{record_id}: actual native action result is missing")
        _require(str(action.get("transaction_id") or "").strip(),
                 f"{record_id}: action transaction_id is missing")
        action_before = _sha(action.get("before_state_sha256"), f"{record_id}.action[{index}].before_state_sha256")
        action_after = _sha(action.get("after_state_sha256"), f"{record_id}.action[{index}].after_state_sha256")
        _require(action_before == prior_hash,
                 f"{record_id}: native action state chain is discontinuous at action {index}")
        prior_hash = action_after
    _require(prior_hash == after_hash,
             f"{record_id}: final native action state does not match the recorded after-state")
    round_trip = record.get("round_trip") or {}
    _require(round_trip.get("close_confirmed") is True,
             f"{record_id}: application close was not verified")
    _require(round_trip.get("reopen_confirmed") is True,
             f"{record_id}: native project reopen was not verified")
    _require(_sha(round_trip.get("reopened_state_sha256"), f"{record_id}.round_trip.reopened_state_sha256") == after_hash,
             f"{record_id}: reopened native state does not match the saved after-state")
    saved_file = round_trip.get("saved_file") or {}
    _artifact(evidence_root, saved_file, f"{record_id}.saved_native_project")

    validation = record.get("validation") or {}
    _require(validation.get("status") == "PASS",
             f"{record_id}: independent/native validation status is not PASS")
    checks = validation.get("checks")
    _require(isinstance(checks, list) and checks,
             f"{record_id}: validation checks are missing")
    check_ids = set()
    for check in checks:
        _require(check.get("status") == "PASS",
                 f"{record_id}: validation check {check.get('check_id')!r} did not pass")
        check_id = str(check.get("check_id") or "")
        _require(check_id, f"{record_id}: validation check_id is missing")
        check_ids.add(check_id)
    _require("native_recompute" in check_ids,
             f"{record_id}: native recompute acceptance evidence is missing")
    _require("save_close_reopen" in check_ids,
             f"{record_id}: save-close-reopen acceptance evidence is missing")
    required_checks = set(FAMILY_REQUIRED_CHECKS.get(family, set()))
    if family == "footprint_shape_generalization" and footprint_shape != "rectangular":
        required_checks.add("non_rectangular_geometry_verified")
    missing_checks = required_checks - check_ids
    _require(not missing_checks,
             f"{record_id}: scenario family {family!r} lacks native acceptance checks: {sorted(missing_checks)}")

    provenance = record.get("provenance") or {}
    _require(provenance.get("capture_mode") == "live_native_application",
             f"{record_id}: trace was not captured from a live native application")
    _require(provenance.get("application_process_observed") is True,
             f"{record_id}: native host process observation is missing")
    source = provenance.get("source") or {}
    _require(source.get("terms_reviewed") is True,
             f"{record_id}: source terms have not been reviewed")
    _require(source.get("permission_status") in {"granted", "not_required"},
             f"{record_id}: source permission is not cleared")
    _require(str(source.get("license") or "").strip(),
             f"{record_id}: source licence is missing")
    privacy = provenance.get("privacy") or {}
    _require(privacy.get("contains_personal_data") is False or
             privacy.get("redaction_status") == "complete",
             f"{record_id}: personal data is not appropriately redacted")
    if source.get("source_type") == "user_owned":
        _require(privacy.get("user_consent") is True,
                 f"{record_id}: user-owned project requires explicit training consent")
    if not allow_test_fixture:
        _require(source.get("source_type") == "native_application_session",
                 f"{record_id}: synthetic/authored examples cannot count as native operator training")
    capture_receipt = provenance.get("capture_receipt") or {}
    _artifact(evidence_root, capture_receipt, f"{record_id}.capture_receipt")

    plot_width = specification.get("plot_width_mm")
    plot_depth = specification.get("plot_depth_mm")
    plot_dimensions = (
        (float(plot_width), float(plot_depth))
        if isinstance(plot_width, (int, float)) and isinstance(plot_depth, (int, float))
        else None
    )
    return {
        "record_id": record_id,
        "split": split,
        "allocation_bucket": bucket,
        "project_lineage_id": lineage,
        "scenario_family": family,
        "domain": domain,
        "host_scope": list(host_scope),
        "action_count": len(actions),
        "tool_ids": sorted({str(item.get("tool_id")) for item in actions}),
        "visual_disciplines": visual_disciplines,
        "service_discipline": task.get("service_discipline"),
        "plot_dimensions_mm": plot_dimensions,
        "footprint_shape": footprint_shape,
        "architectural_plan_hashes": sorted({
            item["image_sha256"] for item in visual_inputs
            if item["kind"] == "architectural_floor_plan"
        }),
    }


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    _require(path.is_file(), f"Required trace split file is missing: {path}")
    rows = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            item = json.loads(line)
        except json.JSONDecodeError as exc:
            raise DatasetError(f"{path.name}:{line_number}: invalid JSON: {exc}") from exc
        _require(isinstance(item, dict), f"{path.name}:{line_number}: record must be an object")
        rows.append(item)
    return rows


def _validate_split_lineage(reports: dict[str, list[dict[str, Any]]]) -> None:
    seen: dict[str, str] = {}
    for split, items in reports.items():
        for item in items:
            lineage = item["project_lineage_id"]
            prior = seen.get(lineage)
            _require(prior is None or prior == split,
                     f"project lineage {lineage!r} leaks between {prior} and {split}")
            seen[lineage] = split


def _validate_visual_split_leakage(reports: dict[str, list[dict[str, Any]]]) -> None:
    """Prevent the same architectural reference sheet leaking across data splits."""
    seen: dict[str, str] = {}
    for split, items in reports.items():
        for item in items:
            for digest in item.get("architectural_plan_hashes", []):
                prior = seen.get(digest)
                _require(prior is None or prior == split,
                         f"architectural reference image {digest} leaks between {prior} and {split}")
                seen[digest] = split


def _check_coverage(
    reports: dict[str, list[dict[str, Any]]],
    *,
    confirm_cross_host_mep_allocation: bool = False,
    supplemental_architectural_plan_hashes: set[str] | None = None,
) -> dict[str, Any]:
    train = reports["train"]
    val = reports["validation"]
    test = reports["test"]
    targets = allocation_targets(
        confirm_cross_host_mep_allocation=confirm_cross_host_mep_allocation
    )
    bucket_counts = Counter(item["allocation_bucket"] for item in train)
    unexpected = set(bucket_counts) - set(targets)
    _require(
        not unexpected,
        "training records contain allocation bucket(s) that are not enabled: "
        f"{sorted(unexpected)}. The 400-record cross_host_mep bucket requires "
        "explicit --confirm-cross-host-mep-allocation approval.",
    )
    for bucket, target in targets.items():
        _require(bucket_counts[bucket] == target,
                 f"training allocation {bucket}: expected exactly {target}, found {bucket_counts[bucket]}")
    target_total = sum(targets.values())
    _require(len(train) == target_total,
             f"training set must contain exactly {target_total} unique native traces; found {len(train)}")
    unique_architectural_plans = {
        digest for item in train for digest in item.get("architectural_plan_hashes", [])
    }
    if supplemental_architectural_plan_hashes:
        unique_architectural_plans.update(supplemental_architectural_plan_hashes)
    _require(
        len(unique_architectural_plans) >= MIN_DISTINCT_ARCHITECTURAL_PLANS,
        f"training set needs at least {MIN_DISTINCT_ARCHITECTURAL_PLANS} distinct, hash-verified, licensed architectural floor-plan sheets; found {len(unique_architectural_plans)}",
    )

    for split, items in (("validation", val), ("test", test)):
        buckets = {item["allocation_bucket"] for item in items}
        missing = set(targets) - buckets
        unexpected_split_buckets = buckets - set(targets)
        _require(not unexpected_split_buckets,
                 f"{split} contains disabled allocation bucket(s): {sorted(unexpected_split_buckets)}")
        _require(not missing, f"{split} set has no native evidence for allocation bucket(s): {sorted(missing)}")

    domain_counts_by_host: dict[str, dict[str, int]] = {}
    for host in HOSTS:
        host_train = [item for item in train if host in item["host_scope"]]
        host_test = [item for item in test if host in item["host_scope"]]
        train_families = {item["scenario_family"] for item in host_train}
        missing_train = REQUIRED_HOST_TRAIN_FAMILIES[host] - train_families
        _require(not missing_train,
                 f"{host} training data lacks required native operator families: {sorted(missing_train)}")
        test_families = {item["scenario_family"] for item in host_test}
        missing_test = REQUIRED_HOST_TEST_FAMILIES[host] - test_families
        _require(not missing_test,
                 f"{host} held-out native tests lack required task families: {sorted(missing_test)}")

        host_train_domains = {item.get("domain") for item in host_train}
        host_test_domains = {item.get("domain") for item in host_test}
        missing_train_domains = REQUIRED_HOST_DOMAINS[host] - host_train_domains
        missing_test_domains = REQUIRED_HOST_DOMAINS[host] - host_test_domains
        _require(not missing_train_domains,
                 f"{host} training set lacks drawing/application domains: {sorted(missing_train_domains)}")
        _require(not missing_test_domains,
                 f"{host} held-out set lacks drawing/application domains: {sorted(missing_test_domains)}")
        domain_counts_by_host[host] = dict(sorted(Counter(
            item.get("domain", "unknown") for item in host_train
        ).items()))

        for split_name, host_rows in (("training", host_train), ("held-out", host_test)):
            plot_cases = [
                item.get("plot_dimensions_mm")
                for item in host_rows
                if item["scenario_family"] == "two_bedroom_variable_plot"
                and item.get("plot_dimensions_mm") is not None
            ]
            distinct_plots = {tuple(value) for value in plot_cases}
            _require(len(distinct_plots) >= 2,
                     f"{host} {split_name} two-bedroom tests must use at least two different confirmed plot dimensions")
            shapes = {
                item.get("footprint_shape") for item in host_rows
                if item["scenario_family"] == "footprint_shape_generalization"
            }
            missing_shapes = set(REQUIRED_FOOTPRINT_SHAPES) - shapes
            _require(not missing_shapes,
                     f"{host} {split_name} footprint generalization lacks shapes: {sorted(missing_shapes)}")

    if confirm_cross_host_mep_allocation:
        mep_train = [item for item in train if item["allocation_bucket"] == "cross_host_mep"]
        mep_val = [item for item in val if item["allocation_bucket"] == "cross_host_mep"]
        mep_test = [item for item in test if item["allocation_bucket"] == "cross_host_mep"]
        for split_name, items in (("training", mep_train), ("validation", mep_val), ("held-out test", mep_test)):
            _require(set(host for item in items for host in item["host_scope"]) == set(HOSTS),
                     f"{split_name} MEP coordination traces must exercise all four host tool surfaces")
            for host in HOSTS:
                service_coverage = {
                    item["service_discipline"] for item in items
                    if item["allocation_bucket"] == "cross_host_mep" and host in item["host_scope"]
                }
                _require(set(MEP_DISCIPLINES).issubset(service_coverage),
                         f"{split_name} MEP traces for {host} must cover electrical, mechanical and plumbing separately")
        _require(any(item["scenario_family"] == "mep_coordination" for item in mep_test),
                 "held-out set must include a real cross-host MEP coordination test")

    return {
        "train": dict(sorted(bucket_counts.items())),
        "validation": dict(sorted(Counter(item["allocation_bucket"] for item in val).items())),
        "test": dict(sorted(Counter(item["allocation_bucket"] for item in test).items())),
        "domain_counts_by_host": domain_counts_by_host,
    }


SYSTEM_PROMPT = (
    "You are NextAI, a native CAD/BIM and engineering-drawing operator. Read the supplied "
    "drawing images rather than describing them: identify views, dimensions, units, symbols, "
    "legends, callouts, terminology, component/room relationships and the user's intended result. "
    "Inspect the active host and its exact live-discovered tool schemas. Convert the confirmed "
    "specification into ordered, typed native operations for that host only. Preserve dimensions "
    "and distinguish observed facts from assumptions. Never invent symbols, dimensions, tolerances, "
    "loads, ratings, tool names or unsupported engineering values. Ask one concise question when "
    "a critical input is missing. Never claim an operation was executed until the native host "
    "returns a successful receipt and the saved project has been reopened and checked."
)


def _designer_system_prompt() -> str:
    """Read the exact active designer prompt instead of training on a divergent paraphrase."""
    source = Path(__file__).resolve().parents[3] / (
        "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs"
    )
    text = source.read_text(encoding="utf-8")
    start = text.find('private const string SystemPrompt = @"')
    end = text.find('";', start)
    _require(start >= 0 and end > start,
             "Could not extract the exact NextAIDesignerControl SystemPrompt from source.")
    prompt = text[start + len('private const string SystemPrompt = @"'):end]
    prompt = prompt.replace('""', '"').strip()
    _require(prompt, "The extracted Designer Control system prompt is empty.")
    return prompt


def _validate_designer_target(record: dict[str, Any], target: dict[str, Any]) -> None:
    """Validate model-generated geometry against the same contracts used by the host handoff."""
    adapter_dir = Path(__file__).resolve().parents[3] / "adapters" / "universal-host"
    _require(adapter_dir.is_dir(), "The shared native floor-plan contract source is missing.")
    adapter_path = str(adapter_dir)
    if adapter_path not in sys.path:
        sys.path.insert(0, adapter_path)
    try:
        from floorplan_contract import validate_floor_plan, FloorPlanError
        from building_level_stack import assemble_level_stack, BuildingLevelError
        from residential_topology import validate_residential_topology
    except Exception as exc:
        raise DatasetError("Could not load the authoritative host floor-plan validators: " + repr(exc)) from exc

    family = record["task"]["scenario_family"]
    specification = record["task"]["confirmed_specification"]

    def validate_plot(plan: dict[str, Any], label: str) -> dict[str, Any]:
        try:
            cleaned = validate_floor_plan(plan)
        except FloorPlanError as exc:
            raise DatasetError(f"{record['record_id']}: {label} violates native floor-plan geometry rules: {exc}") from exc
        return cleaned

    if isinstance(target.get("floor_plan"), dict):
        plan = validate_plot(target["floor_plan"], "floor_plan")
        if family in {"two_bedroom_variable_plot", "four_bedroom_apartment_design"}:
            bedrooms = [
                room for room in plan["rooms"]
                if str(room.get("space_type", "")).casefold() in {"bedroom", "master_bedroom"}
            ]
            expected_bedrooms = 2 if family == "two_bedroom_variable_plot" else 4
            _require(len(bedrooms) == expected_bedrooms,
                     f"{record['record_id']}: the native floor_plan target must contain exactly {expected_bedrooms} bedrooms")
            expected_width = specification.get("plot_width_mm")
            expected_depth = specification.get("plot_depth_mm")
            _require(expected_width is not None and expected_depth is not None,
                     f"{record['record_id']}: variable-plot task must specify confirmed plot_width_mm and plot_depth_mm")
            plot = plan.get("plot")
            floor_plate = plan.get("floor_plate")
            _require(isinstance(plot, dict) and isinstance(floor_plate, dict),
                     f"{record['record_id']}: scaled plot task must retain both plot and building floor_plate dimensions")
            _require(abs(float(plot["width_mm"]) - float(expected_width)) <= 1.0 and
                     abs(float(plot["depth_mm"]) - float(expected_depth)) <= 1.0,
                     f"{record['record_id']}: proposed plan does not respect the confirmed land dimensions")
        if family == "four_bedroom_apartment_design":
            try:
                topology = validate_residential_topology(plan, expected_entry_count=1)
            except FloorPlanError as exc:
                raise DatasetError(
                    f"{record['record_id']}: four-bedroom floor plan has invalid entry/circulation/windows: {exc}"
                ) from exc
            _require(topology["bedroom_count"] == 4
                     and topology["bedrooms_with_exterior_windows"] == 4,
                     f"{record['record_id']}: all four bedrooms must have exterior windows and connected access")
        if family == "stairs_doors_windows":
            opening_kinds = [str(item.get("kind", "")).casefold() for item in plan.get("openings", [])]
            _require("door" in opening_kinds,
                     f"{record['record_id']}: native proposal has no scheduled door opening")
            _require("window" in opening_kinds,
                     f"{record['record_id']}: native proposal has no scheduled window opening")
        return

    building = target.get("building_spec")
    _require(isinstance(building, dict), f"{record['record_id']}: the model target has no native design proposal")
    plot = building.get("plot")
    levels = building.get("levels")
    _require(isinstance(plot, dict) and isinstance(levels, list) and len(levels) >= 2,
             f"{record['record_id']}: multi-storey building must include a plot and two or more independent levels")
    if family == "two_bedroom_variable_plot":
        expected_width = specification.get("plot_width_mm")
        expected_depth = specification.get("plot_depth_mm")
        _require(expected_width is not None and expected_depth is not None,
                 f"{record['record_id']}: variable-plot task must specify confirmed plot_width_mm and plot_depth_mm")
        _require(abs(float(plot.get("width_mm", 0)) - float(expected_width)) <= 1.0 and
                 abs(float(plot.get("depth_mm", 0)) - float(expected_depth)) <= 1.0,
                 f"{record['record_id']}: multi-storey proposal does not respect the confirmed land dimensions")

    try:
        stack = assemble_level_stack(plot=plot, levels=levels, voids=building.get("voids", []))
    except (BuildingLevelError, TypeError, ValueError, KeyError) as exc:
        raise DatasetError(f"{record['record_id']}: native multi-storey stack is invalid: {exc}") from exc

    floor_layouts = []
    for source, normalized_level in zip(levels, stack["levels"]):
        plan = source.get("floor_plan")
        _require(isinstance(plan, dict),
                 f"{record['record_id']}: level {normalized_level['level_id']} has no independent floor_plan")
        cleaned = validate_plot(plan, "level " + normalized_level["level_id"])
        plate = normalized_level["floor_plate"]
        _require(abs(float(cleaned["envelope"]["width_mm"]) - float(plate["width_mm"])) <= 1.0 and
                 abs(float(cleaned["envelope"]["depth_mm"]) - float(plate["depth_mm"])) <= 1.0,
                 f"{record['record_id']}: level {normalized_level['level_id']} plan does not match its own floor plate")
        bedrooms = [
            room for room in cleaned["rooms"]
            if str(room.get("space_type", "")).casefold() in {"bedroom", "master_bedroom"}
        ]
        floor_layouts.append({
            "level_id": normalized_level["level_id"],
            "plate": plate,
            "rooms": [
                (room["id"], room["name"], room["space_type"], tuple(sorted(room["rect"].items())))
                for room in cleaned["rooms"]
            ],
            "bedroom_count": len(bedrooms),
            "opening_kinds": [str(item.get("kind", "")).casefold() for item in cleaned.get("openings", [])],
        })

    if family == "distinct_ground_first_floor":
        ground, upper = floor_layouts[0], floor_layouts[1]
        _require(ground["rooms"] != upper["rooms"],
                 f"{record['record_id']}: ground and first floor plans are duplicates, not distinct layouts")
        _require(ground["plate"] != upper["plate"] or ground["rooms"] != upper["rooms"],
                 f"{record['record_id']}: ground and first floor have no demonstrated geometric difference")
        transitions = building.get("staircases")
        _require(isinstance(transitions, list) and len(transitions) == len(levels) - 1,
                 f"{record['record_id']}: a native staircase transition is required between each pair of levels")
        for index, stair in enumerate(transitions):
            _require(stair.get("source_level_id") == floor_layouts[index]["level_id"] and
                     stair.get("upper_level_id") == floor_layouts[index + 1]["level_id"],
                     f"{record['record_id']}: staircase does not connect the intended adjacent levels")

    if family == "paired_three_bedroom_dogleg_identical_upper":
        _require(len(levels) == 2,
                 f"{record['record_id']}: the paired dog-leg training task requires Ground Floor and First Floor only")
        _require(str(specification.get("upper_floor_strategy") or "").casefold() == "identical_repeat",
                 f"{record['record_id']}: identical upper-floor geometry requires explicit user confirmation")
        _require([str(level.get("level_name") or "").casefold() for level in levels]
                 == ["ground floor", "first floor"],
                 f"{record['record_id']}: floors must be named Ground Floor and First Floor")
        for source, layout in zip(levels, floor_layouts):
            plan = source["floor_plan"]
            bedrooms = [
                room for room in plan["rooms"]
                if str(room.get("space_type", "")).casefold() in {"bedroom", "master_bedroom"}
            ]
            _require(len(bedrooms) == 6,
                     f"{record['record_id']}: each floor must contain exactly six bedrooms")
            for unit_prefix in ("Apartment 1", "Apartment 2"):
                unit_bedrooms = [
                    room for room in bedrooms
                    if str(room.get("name", "")).casefold().startswith(unit_prefix.casefold())
                ]
                _require(len(unit_bedrooms) == 3,
                         f"{record['record_id']}: {unit_prefix} must contain exactly three bedrooms on each floor")
            try:
                topology = validate_residential_topology(
                    plan, expected_entry_count=2,
                    entry_name_prefixes=["Apartment 1", "Apartment 2"],
                )
            except FloorPlanError as exc:
                raise DatasetError(
                    f"{record['record_id']}: paired-apartment plan has invalid independent entry/circulation/windows: {exc}"
                ) from exc
            _require(topology["bedrooms_with_exterior_windows"] == 6,
                     f"{record['record_id']}: all six apartment bedrooms must have exterior windows")
        def repeated_signature(level_plan):
            cleaned = validate_plot(level_plan, "repeated apartment floor")
            rooms = sorted(
                (
                    str(room["name"]),
                    str(room["space_type"]),
                    tuple(sorted((key, round(float(value), 1)) for key, value in room["rect"].items())),
                )
                for room in cleaned["rooms"]
            )
            openings = sorted(
                (
                    str(item["kind"]), str(item["room_id"]), str(item["wall"]),
                    round(float(item["offset_mm"]), 1), round(float(item["width_mm"]), 1),
                )
                for item in cleaned["openings"]
            )
            return rooms, openings
        _require(floor_layouts[0]["plate"] == floor_layouts[1]["plate"],
                 f"{record['record_id']}: the repeated upper apartment floor must match the lower floor plate")
        _require(repeated_signature(levels[0]["floor_plan"]) == repeated_signature(levels[1]["floor_plan"]),
                 f"{record['record_id']}: First Floor must repeat the Ground Floor geometry because the user requested identical repetition")
        transitions = building.get("staircases")
        _require(isinstance(transitions, list) and len(transitions) == 1,
                 f"{record['record_id']}: one dog-leg stair must connect Ground Floor to First Floor")
        stair = transitions[0]
        _require(str(stair.get("type") or "").casefold() == "dog_leg",
                 f"{record['record_id']}: requested staircase must be a native dog-leg stair")
        _require(stair.get("source_level_id") == floor_layouts[0]["level_id"]
                 and stair.get("upper_level_id") == floor_layouts[1]["level_id"],
                 f"{record['record_id']}: dog-leg stair must connect Ground Floor to First Floor")
        rect = stair.get("stairwell_rect") or {}
        plot_width = float(plot["width_mm"])
        plot_depth = float(plot["depth_mm"])
        sx, sy = float(rect.get("x_mm", -1)), float(rect.get("y_mm", -1))
        sw, sd = float(rect.get("width_mm", 0)), float(rect.get("depth_mm", 0))
        _require(sw > 0 and sd > 0 and sx >= 0 and sy >= 0
                 and sx + sw <= plot_width + 1.0 and sy + sd <= plot_depth + 1.0,
                 f"{record['record_id']}: dog-leg stairwell must be a valid measured rectangle inside the plot")
        _require(float(stair.get("clear_width_mm", 0)) > 0
                 and float(stair.get("tread_depth_mm", 0)) > 0
                 and float(stair.get("landing_depth_mm", 0)) > 0,
                 f"{record['record_id']}: dog-leg stair must include measured clear width, tread and landing dimensions")
        voids = building.get("voids") or []
        aligned_opening = any(
            item.get("source_level_id") == floor_layouts[0]["level_id"]
            and item.get("upper_level_id") == floor_layouts[1]["level_id"]
            and all(abs(float((item.get("rect") or {}).get(key, -999999))
                        - float(rect.get(key, 999999))) <= 1.0
                    for key in ("x_mm", "y_mm", "width_mm", "depth_mm"))
            for item in voids
        )
        _require(aligned_opening,
                 f"{record['record_id']}: the dog-leg stairwell must have a matching open-to-below slab opening on First Floor")

    if family == "stairs_doors_windows":
        _require(any("door" in layout["opening_kinds"] for layout in floor_layouts),
                 f"{record['record_id']}: multi-storey proposal has no scheduled door opening")
        _require(any("window" in layout["opening_kinds"] for layout in floor_layouts),
                 f"{record['record_id']}: multi-storey proposal has no scheduled window opening")


ACTION_PLAN_SYSTEM_PROMPT = (
    "You are NextAI, a visual engineering-drawing reader and native CAD/BIM operator. "
    "Inspect every supplied sheet: read its title, scale, views, dimensions, units, notes, "
    "symbols, legend entries, callouts, component labels, terminology and relationships. "
    "For mechanical engineering drawings, distinguish front/top/side/isometric views, hidden "
    "and centre lines, section/detail markers, dimensions, tolerances, fits, threads, surface "
    "finish, weld symbols, parts lists and assembly balloons. For electrical drawings, map "
    "lighting, switching, sockets, panels, circuit references and cable routes. For plumbing, "
    "map fixtures, hot/cold water, soil/waste/vent, drainage, pipe sizes, fittings, slopes and "
    "risers. For HVAC/mechanical services, map plant, supply/return/exhaust, ducts and terminals. "
    "For architecture, map rooms, walls, openings, stairs, levels, independent floor plans, elevations and sections. "
    "Recognize rectangular, L-shaped, C-shaped, U-shaped, T-shaped, stepped, irregular-polygon, asymmetric and cut-through footprints; never force an irregular footprint into a rectangle. "
    "Keep ground floor, first floor and higher levels explicitly named and geometrically related, with distinct floor plates, voids, setbacks and stair transitions where requested. "
    "Calculate room areas and total usable area; verify room-area targets, circulation, walls and remaining area instead of filling space arbitrarily. "
    "For line requests, discover the live line operation and ask for missing start point, endpoint or length, direction/angle and units. "
    "For arc requests, discover the exact native arc construction methods available in the active application, ask which supported method the user intends, and collect only the parameters required by that method. "
    "For region or object selection, guide the user to move the cursor and select the intended region when the host exposes interactive selection; observe the actual selection result before editing. "
    "Generate front, rear, left and right elevations and building sections from the same verified building model, preserving orientation, levels, openings and heights. "
    "Generate electrical, mechanical/HVAC and plumbing drawings from and linked to the same architectural floor plan, dimensions, rooms, shafts and levels. "
    "Return a host-neutral native action plan schema 2.0.0 with a drawing_interpretation object "
    "that cites source_sheet_ids and records symbols, terminology, dimensions, relationships and "
    "uncertainties. Inspect the live host identity, current native document state and exact live "
    "tool catalogue; every step must use a discovered tool and its exact schema version. "
    "Never emit code, macros, shell commands, invented tools or unsupported engineering values. "
    "When a request is underspecified (for example, 'draw a line'), ask for the missing geometric "
    "parameters such as length, start point, direction/angle and units before mutation; do not invent them. "
    "For residential floor plans, reason about the measured plot separately from the building plate, "
    "room schedule and target areas, public/private zoning, actual room adjacency, entry-to-room door "
    "connectivity, corridor and stair space, door openings, exterior bedroom windows, area budget and "
    "remaining usable floor area. A room grid is not a floor plan: produce coherent room relationships "
    "and readable architectural drafting. For multi-storey projects, verify the exact requested upper-floor "
    "strategy, vertical circulation, stairwell and slab opening. MEP sheets must be coordinated against "
    "the actual architectural levels, rooms, shafts and openings. Mutating operations require explicit "
    "user approval and a confirmation policy. The "
    "native host adapter executes the approved plan and returns measured native results."
)


def _to_sft(record: dict[str, Any]) -> dict[str, Any]:
    task = record["task"]
    model_io = record["model_io"]
    contract = model_io["contract"]
    model_input = model_io["input"]
    model_target = model_io["target"]
    visual_inputs, _ = _validate_visual_inputs(record, Path(record["_evidence_root"]))
    visual_manifest = [
        {
            "sheet_id": item["sheet_id"],
            "kind": item["kind"],
            "discipline": item["discipline"],
            "level_id": item["level_id"],
            "title": item["title"],
            "scale": item["scale"],
            "image_order": index,
        }
        for index, item in enumerate(visual_inputs)
    ]
    if contract == "nextai_designer_control.v1":
        system_prompt = _designer_system_prompt()
        # This mirrors the actual deployed designer payload and adds raster
        # drawing evidence as multimodal user content for the vision model.
        context = {
            "host_context": model_input["host_context"],
            "confirmed_brief": model_input["confirmed_brief"],
            "user_message": model_input["user_message"],
            "visual_sheet_manifest": visual_manifest,
        }
    else:
        system_prompt = ACTION_PLAN_SYSTEM_PROMPT
        context = dict(model_input)
        context["visual_sheet_manifest"] = visual_manifest
    user_content = [{"type": "image"} for _ in visual_inputs]
    user_content.append({
        "type": "text",
        "text": json.dumps(context, ensure_ascii=False, sort_keys=True),
    })
    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_content},
        {"role": "assistant", "content": json.dumps(model_target, ensure_ascii=False, sort_keys=True)},
    ]
    # Full results and after-state are retained only in an evidence sidecar.
    # They are deliberately excluded from the model's input and target.
    evidence = {
        "record_id": record["record_id"],
        "allocation_bucket": record["allocation_bucket"],
        "native_actions": record["actions"],
        "native_states": record["native_states"],
        "round_trip": record["round_trip"],
        "validation": record["validation"],
        "capture_receipt": record["provenance"]["capture_receipt"],
        "visual_inputs": record["visual_inputs"],
    }
    return {
        "messages": messages,
        "images": [item["image_path"] for item in visual_inputs],
        "record_id": record["record_id"],
        "visual_sheet_count": len(visual_inputs),
        "visual_disciplines": sorted({item["discipline"] for item in visual_inputs}),
        "split_group": record["project_lineage_id"],
        "application": record["allocation_bucket"],
        "domain": task["domain"],
        "curriculum_stage": curriculum_stage_for_scenario(task["scenario_family"]),
        "host_scope": record["host_scope"],
        "split": record["split"],
        "scenario_family": task["scenario_family"],
        "phase": "operator_phase2",
        "evidence_record_id": record["record_id"],
        "_evidence_sidecar": evidence,
    }


def materialize_training_images(
    example: dict[str, Any],
    evidence_root: Path,
    output_dir: Path,
) -> list[str]:
    """Copy validated visual evidence into the SFT directory and rewrite paths.

    The trainer resolves image references relative to --data-dir. Keeping
    references relative to the source evidence tree silently breaks multimodal
    training when the prepared dataset is stored elsewhere.
    """
    source_root = evidence_root.resolve()
    assets_dir = output_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    rewritten: list[str] = []
    for index, raw_path in enumerate(example.get("images") or []):
        relative = Path(str(raw_path))
        if relative.is_absolute():
            raise DatasetError(f"images[{index}] must be relative to the evidence root")
        source = (source_root / relative).resolve()
        try:
            source.relative_to(source_root)
        except ValueError as exc:
            raise DatasetError(f"images[{index}] escapes the evidence root") from exc
        if not source.is_file():
            raise DatasetError(f"images[{index}] source file is missing: {raw_path}")
        digest = sha256_file(source)
        suffix = source.suffix.lower()
        if suffix not in {".png", ".jpg", ".jpeg", ".webp"}:
            raise DatasetError(f"images[{index}] has unsupported image extension: {suffix}")
        target_relative = Path("assets") / f"{digest}{suffix}"
        target = output_dir / target_relative
        if target.exists():
            if sha256_file(target) != digest:
                raise DatasetError(f"Prepared image hash collision at {target_relative}")
        else:
            shutil.copyfile(source, target)
            if sha256_file(target) != digest:
                raise DatasetError(f"Prepared image copy hash mismatch at {target_relative}")
        rewritten.append(target_relative.as_posix())
    example["images"] = rewritten
    return rewritten


def _validate_architectural_reference_pack(pack_dir: Path | None) -> dict[str, Any]:
    """Verify a separate openly licensed 200-plan reference pack and its image hashes."""
    if pack_dir is None:
        return {"status": "NOT_PROVIDED", "plan_hashes": set(), "manifest_sha256": None}
    root = pack_dir.expanduser().resolve()
    manifest_path = root / "manifest.json"
    _require(manifest_path.is_file(), "Architectural reference pack manifest.json is missing.")
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DatasetError(f"Architectural reference pack manifest is invalid: {exc}") from exc
    _require(manifest.get("schema_version") == "nextai.architectural-reference-pack.v1",
             "Unsupported architectural reference pack schema.")
    _require(manifest.get("status") == "PASS", "Architectural reference pack status must be PASS.")
    _require(manifest.get("dataset_id") == "philippds/modified-swiss-dwellings-enriched",
             "Architectural reference pack must use the reviewed Modified Swiss Dwellings source.")
    _require(manifest.get("dataset_revision") == "fcf10091b7f8133a984cd5eb7778d48579f87673",
             "Architectural reference pack must use the pinned reviewed dataset revision.")
    _require(manifest.get("license") == "CC-BY-4.0",
             "Architectural reference pack licence must be CC-BY-4.0.")
    _require(manifest.get("native_execution_evidence") is False and
             manifest.get("counts_toward_native_trace_quota") is False,
             "Architectural reference material cannot be counted as native operation evidence.")
    declared_manifest_hash = str(manifest.get("manifest_sha256") or "")
    manifest_without_hash = dict(manifest)
    manifest_without_hash.pop("manifest_sha256", None)
    actual_manifest_hash = hashlib.sha256(
        json.dumps(manifest_without_hash, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    _require(declared_manifest_hash == actual_manifest_hash,
             "Architectural reference manifest SHA-256 mismatch.")
    records = manifest.get("records")
    _require(isinstance(records, list), "Architectural reference pack records must be a list.")
    training = [item for item in records if item.get("split") == "train"]
    _require(len(training) >= MIN_DISTINCT_ARCHITECTURAL_PLANS,
             f"Architectural reference pack needs at least {MIN_DISTINCT_ARCHITECTURAL_PLANS} training plans; found {len(training)}.")
    hashes: set[str] = set()
    all_hashes: set[str] = set()
    split_plan_hashes: dict[str, set[str]] = {
        "train": set(), "validation": set(), "test": set()
    }
    training_building_groups: set[tuple[int, int]] = set()
    building_splits: dict[tuple[int, int], str] = {};
    plan_ids: set[tuple[int, int, int]] = set()
    for item in records:
        split_name = str(item.get("split") or "")
        _require(split_name in split_plan_hashes, "Architectural reference record has an unsupported split.")
        _require(item.get("license") == "CC-BY-4.0" and
                 item.get("terms_reviewed") is True and
                 item.get("permission_status") == "granted",
                 "Architectural reference record has missing licence, terms or permission evidence.")
        _require(str(item.get("source_uri") or "").startswith("https://"),
                 "Architectural reference record needs a public source URI.")
        attribution = item.get("attribution")
        _require(isinstance(attribution, list) and len(attribution) >= 2,
                 "Architectural reference record must retain MSD and Swiss Dwellings attribution.")
        group = (int(item["site_id"]), int(item["building_id"]))
        previous_split = building_splits.get(group)
        _require(previous_split is None or previous_split == item.get("split"),
                 "Architectural reference building lineage leaks between splits.")
        building_splits[group] = str(item.get("split"))
        plan_key = (int(item["site_id"]), int(item["building_id"]), int(item["plan_id"]))
        _require(plan_key not in plan_ids, "Duplicate source plan IDs are not allowed in the reference pack.")
        plan_ids.add(plan_key)
        digest = str(item.get("image_sha256") or "")
        _require(len(digest) == 64 and all(ch in "0123456789abcdef" for ch in digest),
                 "Architectural reference image has an invalid SHA-256.")
        relative = Path(str(item.get("image_path") or ""))
        _require(not relative.is_absolute() and ".." not in relative.parts,
                 "Architectural reference image path must be relative.")
        image_path = (root / relative).resolve()
        try:
            image_path.relative_to(root)
        except ValueError as exc:
            raise DatasetError("Architectural reference image path escapes its pack.") from exc
        _require(image_path.is_file(), f"Architectural reference image is missing: {relative}")
        _require(sha256_file(image_path) == digest,
                 f"Architectural reference image hash mismatch: {relative}")
        _require(digest not in all_hashes,
                 "Duplicate architectural reference image bytes cannot appear in any split.")
        all_hashes.add(digest)
        split_plan_hashes[split_name].add(digest)
        if split_name == "train":
            _require(digest not in hashes, "Duplicate training architectural reference image hashes are not allowed.")
            hashes.add(digest)
            training_building_groups.add(group)
    _require(len(hashes) >= MIN_DISTINCT_ARCHITECTURAL_PLANS,
             f"Only {len(hashes)} unique training plan hashes were verified.")
    manifest_hash = hashlib.sha256(
        json.dumps(manifest, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    return {
        "status": "PASS",
        "dataset_id": manifest["dataset_id"],
        "dataset_revision": manifest["dataset_revision"],
        "license": manifest["license"],
        "training_plan_count": len(training),
        "distinct_training_plan_hash_count": len(hashes),
        "training_building_group_count": len(training_building_groups),
        "manifest_sha256": declared_manifest_hash,
        "native_execution_evidence": False,
        "plan_hashes": hashes,
        "split_plan_hashes": split_plan_hashes,
    }


def prepare_dataset(
    input_dir: Path,
    output_dir: Path,
    *,
    validate_only: bool = False,
    confirm_cross_host_mep_allocation: bool = False,
    architectural_reference_pack: Path | None = None,
) -> dict[str, Any]:
    input_dir = input_dir.resolve()
    reference_pack_summary = _validate_architectural_reference_pack(architectural_reference_pack)
    desktop_acceptance = _validate_native_host_acceptance(input_dir)
    reports: dict[str, list[dict[str, Any]]] = {}
    rows_by_split: dict[str, list[dict[str, Any]]] = {}
    seen_ids: set[str] = set()
    for split in SPLITS:
        rows = _read_jsonl(input_dir / f"{split}.jsonl")
        split_reports = []
        for row in rows:
            _require(row.get("split") == split,
                     f"{row.get('record_id', '<missing>')}: row is in the wrong split file")
            row["_evidence_root"] = str(input_dir)
            summary = validate_record(
                row, input_dir,
                confirm_cross_host_mep_allocation=confirm_cross_host_mep_allocation,
            )
            _require(summary["record_id"] not in seen_ids,
                     f"duplicate record_id across splits: {summary['record_id']}")
            seen_ids.add(summary["record_id"])
            split_reports.append(summary)
        reports[split] = split_reports
        rows_by_split[split] = rows

    _validate_split_lineage(reports)
    _validate_visual_split_leakage(reports)
    reference_split_hashes = reference_pack_summary.get("split_plan_hashes", {})
    native_plan_hashes_by_split = {
        split: {
            digest for item in reports[split]
            for digest in item.get("architectural_plan_hashes", [])
        }
        for split in SPLITS
    }
    for source_split in SPLITS:
        for target_split in SPLITS:
            if source_split == target_split:
                continue
            overlap = reference_split_hashes.get(source_split, set()) & native_plan_hashes_by_split[target_split]
            _require(
                not overlap,
                f"Architectural reference plan image lineage leaks from reference {source_split} into native {target_split}: "
                + json.dumps(sorted(overlap)[:5]),
            )
    coverage = _check_coverage(
        reports,
        confirm_cross_host_mep_allocation=confirm_cross_host_mep_allocation,
        supplemental_architectural_plan_hashes=reference_pack_summary["plan_hashes"],
    )
    targets = allocation_targets(
        confirm_cross_host_mep_allocation=confirm_cross_host_mep_allocation
    )
    manifest = {
        "schema_version": "nextai.operator-phase2-dataset.v1",
        "status": "PASS",
        "phase": "operator_phase2",
        "native_trace_evidence_required": True,
        "native_host_acceptance_status": desktop_acceptance["status"],
        "native_host_acceptance_actual_desktop": desktop_acceptance["actual_desktop_acceptance"],
        "native_host_acceptance": desktop_acceptance,
        "training_record_count": len(reports["train"]),
        "validation_record_count": len(reports["validation"]),
        "test_record_count": len(reports["test"]),
        "training_allocation_target": targets,
        "cross_host_mep_allocation_confirmed": confirm_cross_host_mep_allocation,
        "training_allocation_actual": coverage["train"],
        "split_allocation_counts": coverage,
        "unique_record_ids": len(seen_ids),
        "unique_project_lineages": len({
            item["project_lineage_id"]
            for split_rows in reports.values() for item in split_rows
        }),
        "distinct_architectural_reference_plan_count": len({
            digest for item in reports["train"] for digest in item.get("architectural_plan_hashes", [])
        } | set(reference_pack_summary["plan_hashes"])),
        "architectural_reference_pack": {
            key: value for key, value in reference_pack_summary.items()
            if key not in {"plan_hashes", "split_plan_hashes"}
        },
        "required_distinct_architectural_reference_plan_count": MIN_DISTINCT_ARCHITECTURAL_PLANS,
        "footprint_shape_coverage": sorted({
            item.get("footprint_shape") for item in reports["train"]
            if item.get("footprint_shape")
        }),
        "required_footprint_shapes": list(REQUIRED_FOOTPRINT_SHAPES),
        "training_is_operator_only": True,
        "optimizer_steps_are_not_record_counts": True,
        "runtime_contracts": [
            "nextai_designer_control.v1: exact four-property message/brief_updates/floor_plan/building_spec output",
            "nextai_action_plan.v2: single-host action plan grounded in live-discovered tools; MEP broker integration must pass native acceptance",
        ],
        "operator_loop": TRAINING_PROFILE["operator_loop"],
        "required_architectural_outputs": TRAINING_PROFILE["required_architectural_outputs"],
        "host_priority_percent": TRAINING_PROFILE["host_priority_percent"],
        "model_initialization": "NextAI phase-one 6000-step adapter weights only; phase-two optimizer/scheduler start fresh",
        "phase_two_optimizer_steps_target": OPERATOR_STEPS_TARGET,
    }
    if validate_only:
        return manifest

    output_dir.mkdir(parents=True, exist_ok=True)
    for split in SPLITS:
        output_path = output_dir / f"{split}.jsonl"
        evidence_path = output_dir / f"{split}.native-evidence.jsonl"
        with output_path.open("w", encoding="utf-8") as data_handle, evidence_path.open("w", encoding="utf-8") as evidence_handle:
            for row in rows_by_split[split]:
                example = _to_sft(row)
                evidence = example.pop("_evidence_sidecar")
                example.pop("_evidence_root", None)
                materialize_training_images(example, input_dir, output_dir)
                data_handle.write(json.dumps(example, ensure_ascii=False) + "\n")
                evidence_handle.write(json.dumps(evidence, ensure_ascii=False) + "\n")
        manifest.setdefault("artifacts", {})[split] = {
            "sft_path": output_path.name,
            "sft_sha256": sha256_file(output_path),
            "evidence_path": evidence_path.name,
            "evidence_sha256": sha256_file(evidence_path),
            "records": len(reports[split]),
        }
    manifest["data_fingerprint"] = hashlib.sha256(
        "".join(manifest["artifacts"][split]["sft_sha256"] for split in SPLITS).encode("ascii")
    ).hexdigest()
    (output_dir / "dataset_manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, required=True,
                        help="Directory containing train/validation/test JSONL, native evidence files and native_host_acceptance.v1.json.")
    parser.add_argument("--output-dir", type=Path, required=True,
                        help="Output directory for prepared SFT splits and evidence sidecars.")
    parser.add_argument("--validate-only", action="store_true",
                        help="Validate all source traces and quotas without writing SFT data.")
    parser.add_argument(
        "--confirm-cross-host-mep-allocation",
        action="store_true",
        help="Explicitly approve adding the proposed 400 cross-host MEP records to the 7,600 host-specific records.",
    )
    parser.add_argument(
        "--architectural-reference-pack",
        type=Path,
        default=None,
        help="Optional, independently verified, openly licensed architectural reference pack (must contain 200 unique training plans).",
    )
    args = parser.parse_args()
    result = prepare_dataset(
        args.input_dir, args.output_dir,
        validate_only=args.validate_only,
        confirm_cross_host_mep_allocation=args.confirm_cross_host_mep_allocation,
        architectural_reference_pack=args.architectural_reference_pack,
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
