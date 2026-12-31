"""Validate external structural calculations before NextAI may prepare drawing plans.

This validator checks binding, provenance, coverage and completeness. It does not
recalculate, certify or independently prove the engineering correctness of results.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator
from validate_structural_calculation_transmission import validate_structural_calculation_transmission

HERE = Path(__file__).resolve().parent
RESULT_SCHEMA_PATH = HERE / "structural_calculation_result.v2.schema.json"
REQUEST_VALIDATOR_PATH = HERE / "validate_structural_orchestration.py"


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def _sha(value: Any) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _fail(message: str) -> None:
    raise ValueError(message)


REQUIRED_RC_CHECKS: dict[str, set[str]] = {
    "column": {
        "axial_resistance", "bending_interaction", "slenderness_x", "slenderness_y",
        "second_order_effects", "minimum_eccentricity", "shear_resistance", "longitudinal_steel",
        "transverse_reinforcement", "transverse_bar_diameter", "tie_spacing_confinement",
        "bar_clear_spacing", "cover_anchorage_laps",
    },
    "beam": {
        "flexural_resistance", "shear_resistance", "torsional_resistance",
        "deflection_serviceability", "crack_control", "longitudinal_steel",
        "shear_link_diameter", "shear_link_spacing", "bar_clear_spacing", "cover_anchorage_laps",
    },
    "ground_bearing_slab": {
        "flexural_resistance_x", "flexural_resistance_y", "shear_resistance",
        "punching_shear", "deflection_serviceability", "crack_control",
        "main_reinforcement", "distribution_reinforcement", "bar_clear_spacing",
        "cover_anchorage_laps",
    },
    "suspended_floor_slab": {
        "flexural_resistance_x", "flexural_resistance_y", "shear_resistance",
        "punching_shear", "deflection_serviceability", "crack_control",
        "main_reinforcement", "distribution_reinforcement", "bar_clear_spacing",
        "cover_anchorage_laps",
    },
    "roof_slab": {
        "flexural_resistance_x", "flexural_resistance_y", "shear_resistance",
        "punching_shear", "deflection_serviceability", "crack_control",
        "main_reinforcement", "distribution_reinforcement", "bar_clear_spacing",
        "cover_anchorage_laps",
    },
}


NON_OPTIONAL_RC_CHECKS: dict[str, set[str]] = {
    "column": {
        "axial_resistance", "bending_interaction", "slenderness_x", "slenderness_y",
        "minimum_eccentricity", "shear_resistance", "longitudinal_steel", "transverse_reinforcement",
        "transverse_bar_diameter", "tie_spacing_confinement", "bar_clear_spacing",
        "cover_anchorage_laps",
    },
    "beam": {
        "flexural_resistance", "shear_resistance", "deflection_serviceability",
        "crack_control", "longitudinal_steel", "shear_link_diameter",
        "shear_link_spacing", "bar_clear_spacing", "cover_anchorage_laps",
    },
    "ground_bearing_slab": {
        "shear_resistance", "deflection_serviceability", "crack_control",
        "main_reinforcement", "distribution_reinforcement", "bar_clear_spacing",
        "cover_anchorage_laps",
    },
    "suspended_floor_slab": {
        "shear_resistance", "deflection_serviceability", "crack_control",
        "main_reinforcement", "distribution_reinforcement", "bar_clear_spacing",
        "cover_anchorage_laps",
    },
    "roof_slab": {
        "shear_resistance", "deflection_serviceability", "crack_control",
        "main_reinforcement", "distribution_reinforcement", "bar_clear_spacing",
        "cover_anchorage_laps",
    },
}


def _validate_rc_design_check_coverage(
    element_type: str,
    element_id: str,
    checks: list[dict[str, Any]],
    slab_system_type: str | None = None,
) -> None:
    """Require every family-specific check to be explicitly passed or justified N/A.

    This is a completeness/consistency gate. It does not calculate the underlying
    resistance, infer code formulae, or replace an independent calculation engine.
    """
    required = set(REQUIRED_RC_CHECKS.get(element_type, set()))
    if not required:
        return
    non_optional = set(NON_OPTIONAL_RC_CHECKS.get(element_type, set()))
    if element_type in {"ground_bearing_slab", "suspended_floor_slab", "roof_slab"}:
        if slab_system_type not in {"solid", "flat", "waffle", "ribbed"}:
            _fail("source-bound slab_system_type must be solid, flat, waffle or ribbed for " + element_id)
        if slab_system_type == "flat":
            required.add("slab_column_integrity")
            non_optional.update({
                "punching_shear", "slab_column_integrity",
            })
        elif slab_system_type == "waffle":
            required.update({
                "topping_flexure", "rib_flexure_x", "rib_flexure_y",
                "rib_shear_x", "rib_shear_y", "rib_topping_interface",
            })
            non_optional.update({
                "topping_flexure", "rib_flexure_x", "rib_flexure_y",
                "rib_shear_x", "rib_shear_y", "rib_topping_interface",
            })
        elif slab_system_type == "ribbed":
            required.update({"topping_flexure", "rib_flexure_x", "rib_shear_x"})
            non_optional.update({"topping_flexure", "rib_flexure_x", "rib_shear_x"})
    by_category: dict[str, list[dict[str, Any]]] = {}
    check_ids: set[str] = set()
    for check in checks:
        check_id = str(check.get("check_id") or "").strip()
        if not check_id or check_id in check_ids:
            _fail("design check IDs must be non-empty and unique for " + element_id)
        check_ids.add(check_id)
        category = str(check.get("check_category") or "")
        by_category.setdefault(category, []).append(check)
        applicability = check.get("applicability")
        status = check.get("result_status")
        if applicability == "not_applicable":
            reason = str(check.get("not_applicable_reason") or "").strip()
            if category in non_optional:
                _fail("mandatory design check cannot be marked not applicable for " + element_id + ": " + category)
            if status != "not_evaluated" or not reason:
                _fail(
                    "not-applicable check requires not_evaluated status and an explicit reason for "
                    + element_id + ": " + category
                )
            continue
        if applicability != "applicable":
            _fail("design check applicability must be explicit for " + element_id + ": " + category)
        if status != "pass":
            _fail("failed or unchecked design check blocks drawing translation for " + element_id + ": " + category)
        demand = float(check["demand_value"])
        capacity = float(check["capacity_value"])
        utilisation = check.get("utilisation_ratio")
        if demand < 0 or capacity <= 0 or not isinstance(utilisation, (int, float)) or isinstance(utilisation, bool):
            _fail("applicable design check needs non-negative demand, positive capacity and utilisation for " + element_id + ": " + category)
        expected = demand / capacity
        if abs(float(utilisation) - expected) > max(1e-6, abs(expected) * 1e-4):
            _fail("design check utilisation does not reconcile to demand/capacity for " + element_id + ": " + category)
        if float(utilisation) > 1.0 + 1e-6:
            _fail("design check utilisation exceeds unity for " + element_id + ": " + category)

    missing = required - set(by_category)
    if missing:
        _fail(
            element_type + " design check coverage incomplete for " + element_id + ": "
            + ", ".join(sorted(missing))
        )
    if element_type in {"ground_bearing_slab", "suspended_floor_slab", "roof_slab"}:
        flexure_x = by_category.get("flexural_resistance_x", [])
        flexure_y = by_category.get("flexural_resistance_y", [])
        if not any(
            row.get("applicability") == "applicable"
            for row in flexure_x + flexure_y
        ):
            _fail("slab must have a governing principal flexural design direction: " + element_id)


def validate_structural_calculation_result(
    result: dict[str, Any],
    request: dict[str, Any],
    transmission_receipt: dict[str, Any],
) -> dict[str, Any]:
    """Return PASS only for a complete, source-bound and independently approved result.

    PASS permits preparation of a host-specific drawing action plan only. It never
    grants native mutation or execution permission.
    """
    schema = json.loads(RESULT_SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    errors = sorted(Draft202012Validator(schema).iter_errors(result), key=lambda item: list(item.path))
    if errors:
        _fail("structural calculation result schema failed: " + "; ".join(
            f"{'/'.join(map(str, e.absolute_path))}: {e.message}" for e in errors[:10]
        ))

    transmission_gate = validate_structural_calculation_transmission(
        transmission_receipt, request, result
    )
    binding = result["request_binding"]
    source = request["source_model_context"]
    project = request["project_context"]
    if binding["request_id"] != request["request_id"]:
        _fail("result request_id does not match the exact external calculation request")
    if binding["project_id"] != project["project_id"]:
        _fail("result project_id does not match the structural request")
    if binding["document_sha256"] != source["document_sha256"]:
        _fail("result document hash does not match the native source model")
    if binding["drawing_bundle_sha256"] != source["drawing_bundle_sha256"]:
        _fail("result drawing-bundle hash does not match the reviewed source sheets")
    if binding["request_sha256"] != _sha(request):
        _fail("result request hash does not match the exact request payload")

    requested_roof = request["roof_system"]
    returned_roof = result["roof_system"]
    for key in ("system_type", "roof_level_id", "member_ids", "source_sheet_types", "source_sheet_ids"):
        if returned_roof.get(key) != requested_roof.get(key):
            _fail("external result roof-system classification/provenance differs from request: " + key)

    provider = request["external_provider"]
    run = result["provider_run"]
    if provider.get("status") != "selected" or run["provider_id"] != provider.get("provider_id") or run["model_id"] != provider.get("model_id"):
        _fail("calculation response provider/model does not match the user-selected external model")
    basis = request["design_basis"]
    returned_basis = result["design_basis"]
    for key in ("code_profile_id", "standard_title", "edition", "national_annex_id"):
        if returned_basis.get(key) != basis.get(key):
            _fail("external result code basis differs from the exact project request: " + key)

    elements = {item["element_id"]: item for item in request["element_inventory"]}
    expected: dict[tuple[str, str], dict[str, Any]] = {}
    for calculation in request["requested_calculations"]:
        for element_id in calculation["element_ids"]:
            key = (calculation["calculation_id"], element_id)
            if key in expected:
                _fail("request contains a duplicate calculation/member pair: " + repr(key))
            expected[key] = calculation

    observed: dict[tuple[str, str], dict[str, Any]] = {}
    expected_bar_specs: dict[str, dict[str, Any]] = {}

    def register_expected_bar(element_id: str, group: dict[str, Any], allowed_types: set[str]) -> None:
        mark = str(group.get("bar_mark") or "")
        if not mark:
            _fail("reinforcement group is missing its bar mark for " + element_id)
        if mark in expected_bar_specs:
            _fail("duplicate reinforcement bar mark across member groups: " + mark)
        expected_bar_specs[mark] = {
            "element_id": element_id,
            "diameter_mm": float(group["bar_diameter_mm"]),
            "quantity": int(group["quantity"]),
            "allowed_bbs_types": sorted(allowed_types),
        }

    for member in result["member_results"]:
        key = (member["calculation_id"], member["element_id"])
        if key not in expected:
            _fail("external result contains an unrequested or unknown member: " + repr(key))
        if key in observed:
            _fail("external result repeats a calculation/member pair: " + repr(key))
        source_element = elements.get(member["element_id"])
        if source_element is None:
            _fail("external result references an element absent from the source inventory")
        if member["element_type"] != source_element["element_type"]:
            _fail("external result element type differs from the source inventory: " + member["element_id"])
        if member["level_id"] != source_element["level_id"]:
            _fail("external result level differs from the source inventory: " + member["element_id"])
        if member["element_type"] in {"ground_bearing_slab", "suspended_floor_slab", "roof_slab"}:
            if member.get("slab_system_type") != source_element.get("slab_system_type"):
                _fail("external slab-system classification differs from the source-bound/user-selected request: " + member["element_id"])
            if source_element.get("slab_system_selection_basis") not in {"confirmed_from_source", "user_selected"}:
                _fail("slab system selection is unresolved and cannot be used for a structural result: " + member["element_id"])
        if member["result_status"] != "complete":
            _fail("external calculation is incomplete or failed for member " + member["element_id"])
        if not member["units"].strip():
            _fail("external calculation has no units for member " + member["element_id"])

        required_outputs = set(expected[key]["required_outputs"])
        supplied_outputs = set(member["provided_outputs"])
        absent_outputs = required_outputs - supplied_outputs
        if absent_outputs:
            _fail(
                "external result omits requested outputs for " + member["element_id"] + ": "
                + ", ".join(sorted(absent_outputs))
            )
        element_type = member["element_type"]
        checks = member["design_checks"]
        if not checks:
            _fail("structural member has no design-check evidence: " + member["element_id"])
        if element_type in REQUIRED_RC_CHECKS:
            _validate_rc_design_check_coverage(
                element_type,
                member["element_id"],
                checks,
                source_element.get("slab_system_type"),
            )
        elif any(check["result_status"] != "pass" for check in checks):
            _fail("failed or unchecked design check blocks drawing translation for " + member["element_id"])

        framed_roof_types = {"roof_truss", "rafter", "purlin", "roof_bracing"}
        if element_type in framed_roof_types:
            if member["reinforcement_detailing"] is not None:
                _fail("non-reinforced framed roof member must not contain invented RC reinforcement: " + member["element_id"])
            connection = member["connection_detailing"]
            if not connection:
                _fail("framed roof member requires external connection/fabrication detailing: " + member["element_id"])
            if not connection["material_specification"].strip() or not connection["section_profile"].strip():
                _fail("framed roof material and section profile must be source/project-selected: " + member["element_id"])
            if not connection["connection_groups"] or not connection["fabrication_schedule_ids"] or not connection["section_detail_ids"]:
                _fail("framed roof connection groups, fabrication schedule and section details are incomplete: " + member["element_id"])
            check_ids = {check["check_id"] for check in checks}
            for joint in connection["connection_groups"]:
                if not set(joint["design_check_ids"]).issubset(check_ids):
                    _fail("framed roof connection references a design check absent from the result: " + member["element_id"])
            check_descriptions = " ".join(check["description"].lower() for check in checks)
            if not any(word in check_descriptions for word in ("resistance", "capacity", "stability", "buckling")):
                _fail("framed roof member requires an external resistance/stability check: " + member["element_id"])
            if not any("deflection" in check["description"].lower() or "serviceability" in check["description"].lower() for check in checks):
                _fail("framed roof member requires an external deflection/serviceability check: " + member["element_id"])
            detail = None
        else:
            detail = member["reinforcement_detailing"]
            if not detail:
                _fail("reinforced-concrete member is missing its reinforcement detailing: " + member["element_id"])
            if member["connection_detailing"] is not None:
                _fail("RC reinforcement result must not silently substitute a framed-roof connection package: " + member["element_id"])
            if detail["cover_mm"] <= 0 or not detail["anchorage_and_lap_details"]:
                _fail("reinforcement cover, anchorage or lap details are incomplete for " + member["element_id"])
            if not detail["section_detail_ids"] or not detail["bar_schedule_ids"]:
                _fail("member sections/details or bar schedule references are missing for " + member["element_id"])

            main_bars = detail["main_bar_groups"]
            distribution_bars = detail["distribution_bar_groups"]
            links = detail["shear_link_tie_groups"]
            for group in main_bars:
                face = str(group["face"])
                register_expected_bar(
                    member["element_id"], group,
                    {"top", "main"} if face == "top" else
                    {"bottom", "main"} if face == "bottom" else
                    {"main", "other"},
                )
            for group in distribution_bars:
                register_expected_bar(member["element_id"], group, {"distribution"})
            for group in links:
                if "end_zones" in group and element_type != "beam":
                    _fail("BIMCraft-symmetric beam end stirrup zones are only valid for beam shear links")
                link_type = str(group["link_type"])
                register_expected_bar(
                    member["element_id"], group,
                    {"stirrup", "link"} if link_type in {"stirrup", "shear_link"} else
                    {"tie", "link"} if link_type in {"column_tie", "confinement_link"} else
                    {"link", "other"},
                )
            if element_type in {"beam", "column"} and not main_bars:
                _fail("main reinforcement bars are missing for " + member["element_id"])
            if element_type == "beam":
                faces = {bar["face"] for bar in main_bars}
                if not {"top", "bottom"}.issubset(faces) or not links:
                    _fail("beam top/bottom bars and shear links/stirrups are required for " + member["element_id"])
            if element_type == "column":
                if not links or not any(item["link_type"] in {"column_tie", "confinement_link"} for item in links):
                    _fail("column main bars and ties/confinement links are required for " + member["element_id"])
                cage = detail.get("column_cage_layout")
                if not cage:
                    _fail("column reinforcement requires a measured column_cage_layout for " + member["element_id"])
                width = float(cage["section_width_mm"])
                depth = float(cage["section_depth_mm"])
                cover = float(detail["cover_mm"])
                if cage["section_shape"] != "rectangular":
                    _fail("this column cage geometry validator currently supports rectangular sections only")
                column_ties = [
                    item for item in links
                    if item["link_type"] in {"column_tie", "confinement_link"}
                ]
                tie_diameter = max(float(item["bar_diameter_mm"]) for item in column_ties)
                seen_positions: list[tuple[float, float, float]] = []
                for group in main_bars:
                    if group["face"] != "perimeter" or group["direction"] not in {"longitudinal", "vertical"}:
                        _fail("column longitudinal bars must be represented as perimeter-positioned longitudinal groups")
                    positions = group.get("bar_positions_mm") or []
                    if len(positions) != int(group["quantity"]):
                        _fail("column bar position count must equal the reported reinforcement quantity for " + group["bar_mark"])
                    max_x = width / 2 - cover - tie_diameter - float(group["bar_diameter_mm"]) / 2
                    max_y = depth / 2 - cover - tie_diameter - float(group["bar_diameter_mm"]) / 2
                    for point in positions:
                        x = float(point["x_mm"])
                        y = float(point["y_mm"])
                        if abs(x) > max_x + 1e-6 or abs(y) > max_y + 1e-6:
                            _fail("column longitudinal bar lies outside the cover/tie-bounded concrete core for " + group["bar_mark"])
                        if any(abs(x - px) < 1e-6 and abs(y - py) < 1e-6 for px, py, _ in seen_positions):
                            _fail("column cage contains duplicate longitudinal bar coordinates")
                        for px, py, previous_diameter in seen_positions:
                            centre_distance = ((x - px) ** 2 + (y - py) ** 2) ** 0.5
                            if centre_distance <= (float(group["bar_diameter_mm"]) + previous_diameter) / 2 + 1e-6:
                                _fail("column longitudinal bars physically overlap in the section layout")
                        seen_positions.append((x, y, float(group["bar_diameter_mm"])))
                if not seen_positions:
                    _fail("column cage has no positioned longitudinal bars")
                for tie in column_ties:
                    if float(tie["zone_end_mm"]) <= float(tie["zone_start_mm"]):
                        _fail("column tie zone end must be beyond its start for " + tie["bar_mark"])
                    if int(tie["transverse_leg_count"]) < 4:
                        _fail("rectangular column ties require a reported minimum four-leg path for " + tie["bar_mark"])
                    path = tie["tie_centerline_path_mm"]
                    points = [(float(point["x_mm"]), float(point["y_mm"])) for point in path]
                    if len(points) < 5 or any(
                        abs(points[0][axis] - points[-1][axis]) > 1e-6 for axis in (0, 1)
                    ):
                        _fail("column tie centerline must be a closed section path for " + tie["bar_mark"])
                    vertices = points[:-1]
                    tie_limit_x = width / 2 - cover - float(tie["bar_diameter_mm"]) / 2
                    tie_limit_y = depth / 2 - cover - float(tie["bar_diameter_mm"]) / 2
                    if any(abs(x) > tie_limit_x + 1e-6 or abs(y) > tie_limit_y + 1e-6 for x, y in vertices):
                        _fail("column tie path exceeds the cover-bounded section for " + tie["bar_mark"])
                    for x, y, _diameter in seen_positions:
                        inside = False
                        for index, (x1, y1) in enumerate(vertices):
                            x2, y2 = vertices[(index + 1) % len(vertices)]
                            if ((y1 > y) != (y2 > y)) and (
                                x < (x2 - x1) * (y - y1) / ((y2 - y1) or 1e-30) + x1
                            ):
                                inside = not inside
                        if not inside:
                            _fail("column longitudinal bar lies outside the closed tie path")
                    if int(tie["cross_tie_count"]) < 0:
                        _fail("column cross-tie count cannot be negative")
            if element_type in {"ground_bearing_slab", "suspended_floor_slab", "roof_slab"}:
                if not main_bars or not distribution_bars:
                    _fail("slab main and distribution reinforcement groups are required for " + member["element_id"])
        structural_role = str(member.get("structural_role") or "").lower()
        if "cantilever" in structural_role:
            cantilever = detail.get("cantilever_detail")
            if not cantilever:
                _fail("cantilever support, backspan, anchorage and deflection reference are required for " + member["element_id"])
            if not any("deflection" in check["description"].lower() for check in checks):
                _fail("cantilever deflection/serviceability check is missing for " + member["element_id"])
        observed[key] = member

    missing = set(expected) - set(observed)
    if missing:
        _fail("external result omits requested structural members: " + ", ".join(f"{a}/{b}" for a, b in sorted(missing)))

    bar_marks: set[str] = set()
    observed_bbs: dict[str, dict[str, Any]] = {}
    known_elements = set(elements)
    for bar in result["drawing_package"]["bar_bending_schedule"]:
        if bar["element_id"] not in known_elements:
            _fail("bar-bending schedule references an element not in the source request")
        if bar["bar_mark"] in bar_marks:
            _fail("bar-bending schedule contains duplicate bar marks")
        bar_marks.add(bar["bar_mark"])
        observed_bbs[bar["bar_mark"]] = bar

    expected_marks = set(expected_bar_specs)
    missing_bbs_marks = expected_marks - set(observed_bbs)
    if missing_bbs_marks:
        _fail("bar-bending schedule omits reinforcement bar marks: " + ", ".join(sorted(missing_bbs_marks)))
    unreferenced_bbs_marks = set(observed_bbs) - expected_marks
    if unreferenced_bbs_marks:
        _fail("bar-bending schedule contains marks absent from member reinforcement groups: " + ", ".join(sorted(unreferenced_bbs_marks)))
    for mark, spec in expected_bar_specs.items():
        bar = observed_bbs[mark]
        if bar["element_id"] != spec["element_id"]:
            _fail("bar-bending schedule element binding differs from reinforcement group for " + mark)
        if abs(float(bar["diameter_mm"]) - spec["diameter_mm"]) > 1e-6:
            _fail("bar-bending schedule diameter differs from reinforcement group for " + mark)
        if int(bar["quantity"]) != spec["quantity"]:
            _fail("bar-bending schedule quantity differs from reinforcement group for " + mark)
        if bar["bar_type"] not in spec["allowed_bbs_types"]:
            _fail("bar-bending schedule bar_type conflicts with reinforcement group for " + mark)

    required_sheets = {
        "structural_foundation_plan",
        "structural_column_layout",
        "structural_beam_framing_plan",
        "structural_slab_layout",
        "structural_reinforcement_details",
        "structural_sections_and_details",
        "structural_bar_bending_schedule",
        "structural_general_notes",
    }
    sheet_register = result["drawing_package"]["sheet_register"]
    sheet_status = {item["sheet_type"]: item for item in sheet_register}
    required_sheets.update(requested_roof["source_sheet_types"])
    for sheet_type in required_sheets:
        item = sheet_status.get(sheet_type)
        if item is None:
            _fail("structural drawing package lacks sheet-register entry: " + sheet_type)
        if item["status"] == "not_applicable" and not item.get("not_applicable_reason"):
            _fail("not-applicable structural sheet requires an explicit reason: " + sheet_type)
    if result["result_status"] != "complete_and_independently_reviewed":
        _fail("external calculation result is not marked complete and independently reviewed")
    review = result["independent_review"]
    if review["status"] != "approved":
        _fail("independent engineer review is not approved")
    if not review.get("review_artifact_sha256"):
        _fail("independent engineer review evidence is not hash-bound")
    if result["native_mutation_permitted"] is not False or result["native_execution_authorized"] is not False:
        _fail("a calculation result must never authorize native mutation or execution")

    return {
        "status": "PASS",
        "request_id": request["request_id"],
        "result_id": result["result_id"],
        "transmission_receipt_id": transmission_gate["receipt_id"],
        "transmission_receipt_sha256": _sha(transmission_receipt),
        "member_result_count": len(observed),
        "bar_mark_count": len(bar_marks),
        "independent_review": "APPROVED_HASH_BOUND",
        "drawing_plan_preparation_permitted": True,
        "native_mutation_permitted": False,
        "native_execution_authorized": False,
        "local_structural_calculation_performed": False,
    }
