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
            # The primary rib direction is bound to measured geometry, not hardcoded X.
            required.update({
                "topping_flexure", "rib_flexure_x", "rib_flexure_y",
                "rib_shear_x", "rib_shear_y",
            })
            non_optional.update({"topping_flexure"})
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
        if float(utilisation) > 1.0 + 1e-6 and category not in {"slenderness_x", "slenderness_y"}:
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










def _validate_column_identification_and_design(
    source_element: dict[str, Any],
    member: dict[str, Any],
    request: dict[str, Any],
    detail: dict[str, Any],
    checks: list[dict[str, Any]],
) -> None:
    """Reconcile column output with drawing identity, section geometry and action class.

    This is a result consistency gate, not a replacement for the selected
    edition's effective-length, slenderness, N-M interaction or reinforcement
    calculations. Those values must be supplied by the selected method engine.
    """
    identity=source_element.get("column_identification")
    if not isinstance(identity,dict):
        _fail("column requires source-grounded column_identification: "+member["element_id"])
    if source_element.get("identification_status")!="confirmed_from_source":
        _fail("column identity must be confirmed from source drawings before design: "+member["element_id"])
    mark=str(identity["column_mark"]).strip()
    if not mark or mark!=str(member["member_mark"]).strip():
        _fail("column member mark differs from drawing identification: "+member["element_id"])
    if str(source_element["source_evidence"].get("member_mark") or "").strip()!=mark:
        _fail("column mark conflicts with the source evidence member mark: "+member["element_id"])
    if identity["bottom_level_id"]!=source_element["level_id"]:
        _fail("column bottom level differs from source inventory level: "+member["element_id"])
    source_levels=set(request["source_model_context"]["level_ids"])
    if identity["bottom_level_id"] not in source_levels or identity["top_level_id"] not in source_levels:
        _fail("column top/bottom levels must exist in the source model: "+member["element_id"])
    if identity["bottom_level_id"]==identity["top_level_id"]:
        _fail("column top and bottom level IDs must differ: "+member["element_id"])
    height=float(identity["top_elevation_mm"])-float(identity["bottom_elevation_mm"])
    if height<=0 or abs(height-float(identity["storey_height_mm"]))>1.0:
        _fail("column storey height does not reconcile to its drawing elevations: "+member["element_id"])

    sheet_ids=set(request["source_model_context"]["source_sheet_ids"])
    for field in ("plan_source_sheet_id","section_source_sheet_id","bracing_source_sheet_id_x","bracing_source_sheet_id_y"):
        if identity[field] not in sheet_ids:
            _fail("column drawing reference is absent from source_model_context.source_sheet_ids: "+field)
    grid=str(identity["grid_reference"]).strip()
    grids=set(request["source_model_context"].get("grid_ids") or [])
    axes=[
        token.strip()
        for token in grid.replace("-", "/").replace(":", "/").split("/")
        if token.strip()
    ]
    grid_is_source_bound=grid in grids or (len(axes)>=2 and all(axis in grids for axis in axes))
    if not grid or (grids and not grid_is_source_bound):
        _fail("column grid reference is blank or absent from source model grids: "+member["element_id"])
    if identity["bracing_class_x"]=="requires_clarification" or identity["bracing_class_y"]=="requires_clarification":
        _fail("column lateral bracing is unresolved; ask for clarification before design: "+member["element_id"])

    cage=detail.get("column_cage_layout")
    if not cage:
        _fail("column requires measured column_cage_layout: "+member["element_id"])
    if identity["section_shape"]!="rectangular" or cage["section_shape"]!="rectangular":
        _fail("column section shape is outside the current rectangular-section cage validator: "+member["element_id"])
    if (
        abs(float(cage["section_width_mm"])-float(identity["section_width_mm"]))>1.0
        or abs(float(cage["section_depth_mm"])-float(identity["section_depth_mm"]))>1.0
        or abs(float(cage["section_orientation_degrees"])-float(identity["orientation_degrees"]))>0.1
    ):
        _fail("column cage dimensions/orientation differ from the drawing-identified section: "+member["element_id"])
    if cage["section_geometry_source_reference"]!=identity["section_reference"]:
        _fail("column cage section reference differs from the drawing section schedule: "+member["element_id"])

    classification=member.get("column_design_classification")
    if not isinstance(classification,dict):
        _fail("column result requires explicit axial/moment, bracing and slenderness classification: "+member["element_id"])
    checks_by_category: dict[str,list[dict[str,Any]]]={}
    for check in checks:
        checks_by_category.setdefault(str(check["check_category"]),[]).append(check)

    for axis in ("x","y"):
        if classification["bracing_class_"+axis]!=identity["bracing_class_"+axis]:
            _fail("column bracing result conflicts with the source drawing: "+axis)
        ratio=float(classification["slenderness_ratio_"+axis])
        limit=float(classification["slenderness_limit_"+axis])
        expected_class="slender" if ratio>limit+1e-9 else "short"
        if classification["slenderness_class_"+axis]!=expected_class:
            _fail("column short/slender class does not match the reported selected-code ratio and limit: "+axis)
        factor=float(classification["effective_length_factor_"+axis])
        effective_length=float(classification["effective_length_"+axis+"_mm"])
        if abs(effective_length-factor*height)>max(1.0,height*1e-4):
            _fail("column effective length does not reconcile to storey height and returned factor: "+axis)
        ratio_check=next((row for row in checks_by_category.get("slenderness_"+axis,[]) if row["applicability"]=="applicable"),None)
        if (
            ratio_check is None or ratio_check["units"]!="dimensionless"
            or abs(float(ratio_check["demand_value"])-ratio)>max(1e-6,ratio*1e-4)
            or abs(float(ratio_check["capacity_value"])-limit)>max(1e-6,limit*1e-4)
            or ratio_check["reference_clause"]!=classification["slenderness_reference_"+axis]
        ):
            _fail("column slenderness check does not reconcile to axis ratio/limit and method reference: "+axis)

    mx=float(classification["moment_x_kNm"])
    my=float(classification["moment_y_kNm"])
    has_x,has_y=abs(mx)>1e-6,abs(my)>1e-6
    expected_action=("biaxial" if has_x and has_y else "uniaxial_x" if has_x else "uniaxial_y" if has_y else "axial_only")
    if classification["action_state"]!=expected_action:
        _fail("column axial/uniaxial/biaxial classification does not reconcile to Mx/My: "+member["element_id"])
    combinations={
        str(row["combination_id"])
        for row in (request.get("load_basis") or {}).get("load_combinations",[])
        if row.get("combination_id")
    }
    governing=str(classification["governing_combination"])
    if not combinations or governing not in combinations:
        _fail("column governing load combination is not in the exact project request: "+member["element_id"])
    for axis in ("x","y"):
        if not str(classification["effective_length_reference_"+axis]).strip() or not str(classification["slenderness_reference_"+axis]).strip():
            _fail("column effective-length/slenderness method references cannot be blank: "+axis)

    for category in ("axial_resistance","bending_interaction"):
        if not any(
            row["applicability"]=="applicable" and row["result_status"]=="pass"
            and row["governing_combination"]==governing
            for row in checks_by_category.get(category,[])
        ):
            _fail("column requires passed axial and combined interaction checks for the governing load combination: "+category)

    active_interactions={
        "axial_only":set(),
        "uniaxial_x":{"bending_interaction_x"},
        "uniaxial_y":{"bending_interaction_y"},
        "biaxial":{"bending_interaction_x","bending_interaction_y","biaxial_interaction"},
    }[expected_action]
    for category in ("bending_interaction_x","bending_interaction_y","biaxial_interaction"):
        rows=checks_by_category.get(category,[])
        if not rows:
            _fail("column action classification is missing its directional interaction disposition: "+category)
        if category in active_interactions:
            if not any(
                row["applicability"]=="applicable" and row["result_status"]=="pass"
                and row["governing_combination"]==governing
                for row in rows
            ):
                _fail("active column action axis requires a passed matching interaction check: "+category)
        elif any(
            row["applicability"]!="not_applicable" or row["result_status"]!="not_evaluated"
            or not str(row.get("not_applicable_reason") or "").strip()
            for row in rows
        ):
            _fail("inactive column bending axis requires an explicit not-applicable reason: "+category)

    slender=any(classification["slenderness_class_"+axis]=="slender" for axis in ("x","y"))
    second_order=checks_by_category.get("second_order_effects",[])
    if slender:
        if not any(row["applicability"]=="applicable" and row["result_status"]=="pass" for row in second_order):
            _fail("slender column requires a passed second-order effects check: "+member["element_id"])
    elif not second_order or any(
        row["applicability"]!="not_applicable" or row["result_status"]!="not_evaluated"
        or not str(row.get("not_applicable_reason") or "").strip()
        for row in second_order
    ):
        _fail("short column must explicitly justify the second-order check as not applicable: "+member["element_id"])

    provided_as=sum(
        int(group["quantity"])*3.141592653589793*float(group["bar_diameter_mm"])**2/4.0
        for group in detail["main_bar_groups"]
    )
    steel=next((row for row in checks_by_category.get("longitudinal_steel",[]) if row["applicability"]=="applicable"),None)
    if steel is None or steel["units"]!="mm2" or abs(float(steel["capacity_value"])-provided_as)>max(0.1,provided_as*1e-4) or float(steel["demand_value"])>provided_as+1e-6:
        _fail("column longitudinal steel check does not reconcile to actual provided bar area: "+member["element_id"])

    ties=[row for row in detail["shear_link_tie_groups"] if row["link_type"] in {"column_tie","confinement_link"}]
    if not ties:
        _fail("column requires actual confinement tie groups: "+member["element_id"])
    actual_diameter=min(float(row["bar_diameter_mm"]) for row in ties)
    diameter_check=next((row for row in checks_by_category.get("transverse_bar_diameter",[]) if row["applicability"]=="applicable"),None)
    if diameter_check is None or diameter_check["units"]!="mm" or float(diameter_check["demand_value"])>actual_diameter+1e-6 or float(diameter_check["capacity_value"])+1e-6<actual_diameter:
        _fail("column transverse reinforcement diameter check does not reconcile to provided ties: "+member["element_id"])

    actual_spacing=max(float(row["spacing_mm"]) for row in ties)
    spacing_check=next((row for row in checks_by_category.get("tie_spacing_confinement",[]) if row["applicability"]=="applicable"),None)
    if spacing_check is None or spacing_check["units"]!="mm" or abs(float(spacing_check["demand_value"])-actual_spacing)>1e-6 or actual_spacing>float(spacing_check["capacity_value"])+1e-6:
        _fail("column tie spacing check does not reconcile to the actual confinement spacing: "+member["element_id"])

def _validate_beam_stationing_and_zones(
    source_element: dict[str, Any],
    member: dict[str, Any],
    detail: dict[str, Any],
    checks: list[dict[str, Any]],
) -> None:
    """Bind beam reinforcement and shear-link zones to drawing-measured supports/spans."""
    stationing = source_element.get("beam_stationing")
    if not isinstance(stationing, dict):
        _fail("beam calculation requires source-confirmed beam_stationing: " + member["element_id"])

    beam_length = float(stationing["beam_length_mm"])
    if beam_length <= 0:
        _fail("beam stationing length must be positive: " + member["element_id"])

    support_by_id: dict[str, dict[str, Any]] = {}
    previous_station = -1.0
    previous_face_end = -1.0
    for support in stationing["supports"]:
        support_id = str(support["support_id"]).strip()
        station = float(support["station_mm"])
        face_start = float(support["support_face_start_mm"])
        face_end = float(support["support_face_end_mm"])
        if not support_id or support_id in support_by_id:
            _fail("beam support IDs must be non-empty and unique: " + member["element_id"])
        if (
            station <= previous_station
            or face_start < 0
            or face_end <= face_start
            or not face_start <= station <= face_end
            or face_end > beam_length + 1e-6
        ):
            _fail("beam support stations/faces must be ordered and lie on the measured beam axis: " + support_id)
        if face_start < previous_face_end - 1e-6:
            _fail("beam support face intervals overlap: " + support_id)
        if support["restraint_class"] == "free_end":
            if support["support_element_id"] is not None:
                _fail("a free beam end cannot claim a physical support element: " + support_id)
        else:
            support_element_id = support.get("support_element_id")
            if support_element_id is not None and support_element_id not in set(source_element.get("support_element_ids") or []):
                _fail("beam support element ID is absent from source-confirmed support_element_ids: " + support_id)
        if not str(support["support_reference"]).strip() or not str(support["source_reference"]).strip():
            _fail("beam support requires an identifiable physical reference and drawing source: " + support_id)
        support_by_id[support_id] = support
        previous_station = station
        previous_face_end = face_end

    if len(support_by_id) < 2:
        _fail("beam stationing requires at least two physical support/end references: " + member["element_id"])

    span_by_id: dict[str, dict[str, Any]] = {}
    ordered_supports = list(stationing["supports"])
    expected_support_pairs = {
        (ordered_supports[index]["support_id"], ordered_supports[index + 1]["support_id"])
        for index in range(len(ordered_supports) - 1)
    }
    observed_support_pairs: set[tuple[str, str]] = set()
    previous_clear_end = -1.0
    for span in stationing["spans"]:
        span_id = str(span["span_id"]).strip()
        start_id, end_id = str(span["start_support_id"]), str(span["end_support_id"])
        if not span_id or span_id in span_by_id:
            _fail("beam span IDs must be non-empty and unique: " + member["element_id"])
        if start_id not in support_by_id or end_id not in support_by_id:
            _fail("beam span references an unknown physical support ID: " + span_id)
        if (start_id, end_id) not in expected_support_pairs:
            _fail("beam span must connect consecutive source-ordered supports: " + span_id)
        if (start_id, end_id) in observed_support_pairs:
            _fail("beam stationing repeats a support-to-support span: " + span_id)
        start = float(span["clear_station_start_mm"])
        end = float(span["clear_station_end_mm"])
        clear_span = float(span["clear_span_mm"])
        start_face = float(support_by_id[start_id]["support_face_end_mm"])
        end_face = float(support_by_id[end_id]["support_face_start_mm"])
        if (
            start < 0 or end <= start or end > beam_length + 1e-6
            or abs(start - start_face) > 1.0
            or abs(end - end_face) > 1.0
            or abs(clear_span - (end - start)) > 1.0
            or start < previous_clear_end - 1e-6
        ):
            _fail("beam clear span does not reconcile to the measured support-face stations: " + span_id)
        start_restraint = support_by_id[start_id]["restraint_class"]
        end_restraint = support_by_id[end_id]["restraint_class"]
        if span["span_type"] == "cantilever":
            if not (
                (start_restraint == "cantilever_root" and end_restraint == "free_end")
                or (end_restraint == "cantilever_root" and start_restraint == "free_end")
            ):
                _fail("cantilever span must connect a source-confirmed cantilever root to a free edge: " + span_id)
        elif "free_end" in {start_restraint, end_restraint}:
            _fail("a span connected to a free edge must be classified as cantilever: " + span_id)
        if not str(span["source_reference"]).strip():
            _fail("beam span requires a drawing/source reference: " + span_id)
        span_by_id[span_id] = span
        observed_support_pairs.add((start_id, end_id))
        previous_clear_end = end

    if observed_support_pairs != expected_support_pairs:
        _fail("beam stationing must define every consecutive physical support-to-support span: " + member["element_id"])

    bars_by_mark = {str(group["bar_mark"]): group for group in detail["main_bar_groups"]}
    links_by_mark = {str(group["bar_mark"]): group for group in detail["shear_link_tie_groups"]}
    checks_by_id = {str(check["check_id"]): check for check in checks}
    zones = member.get("beam_reinforcement_zones") or []
    zone_by_id: dict[str, dict[str, Any]] = {}
    zones_by_span: dict[str, list[dict[str, Any]]] = {}
    zones_by_support: dict[str, list[dict[str, Any]]] = {}

    for zone in zones:
        zone_id = str(zone["zone_id"]).strip()
        start, end = float(zone["station_start_mm"]), float(zone["station_end_mm"])
        if not zone_id or zone_id in zone_by_id:
            _fail("beam reinforcement zone IDs must be non-empty and unique: " + member["element_id"])
        if start < 0 or end <= start or end > beam_length + 1e-6:
            _fail("beam reinforcement zone station extents must lie within the measured beam axis: " + zone_id)
        zone_by_id[zone_id] = zone

        for check_id in zone["design_check_ids"]:
            check = checks_by_id.get(str(check_id))
            expected_category = "shear_resistance" if zone["zone_type"] == "shear_link_zone" else "flexural_resistance"
            if (
                check is None or check["check_category"] != expected_category
                or check["applicability"] != "applicable" or check["result_status"] != "pass"
            ):
                _fail("beam zone must reference a passed, action-matched design check: " + zone_id)

        if zone["zone_type"] == "sagging_span":
            span_id = str(zone.get("span_id") or "")
            span = span_by_id.get(span_id)
            if span is None:
                _fail("beam sagging zone references an unknown source span: " + zone_id)
            if (
                zone["face"] != "bottom"
                or start > float(span["clear_station_start_mm"]) + 1.0
                or end < float(span["clear_station_end_mm"]) - 1.0
            ):
                _fail("beam sagging zone must cover the measured clear span on the bottom face: " + zone_id)
            if not zone["bar_marks"] or zone["link_bar_marks"]:
                _fail("beam sagging zone must reference bottom longitudinal bars only: " + zone_id)
            for mark in zone["bar_marks"]:
                group = bars_by_mark.get(str(mark))
                if group is None or group["face"] != "bottom" or group.get("zone_type") != "sagging_span":
                    _fail("beam sagging zone bar mark does not resolve to a bottom span group: " + zone_id)
            zones_by_span.setdefault(span_id, []).append(zone)

        elif zone["zone_type"] in {"hogging_support", "cantilever_support"}:
            support_id = str(zone.get("support_id") or "")
            support = support_by_id.get(support_id)
            if support is None:
                _fail("beam support reinforcement zone references an unknown source support: " + zone_id)
            if not (start < float(support["station_mm"]) < end):
                _fail("beam support reinforcement zone must straddle the measured support station: " + zone_id)
            if zone["face"] != "top" or zone["link_bar_marks"]:
                _fail("beam support reinforcement zone must reference top longitudinal bars only: " + zone_id)
            if zone["zone_type"] == "hogging_support" and support["restraint_class"] not in {"continuous", "fixed"}:
                _fail("hogging support reinforcement is not supported by the source restraint classification: " + zone_id)
            if zone["zone_type"] == "cantilever_support":
                span_id = str(zone.get("span_id") or "")
                span = span_by_id.get(span_id)
                if support["restraint_class"] != "cantilever_root" or span is None or span["span_type"] != "cantilever":
                    _fail("cantilever top bars must bind to a source-confirmed cantilever root and cantilever span: " + zone_id)
                if support_id not in {span["start_support_id"], span["end_support_id"]}:
                    _fail("cantilever support zone is not at an endpoint of its referenced span: " + zone_id)
                zones_by_span.setdefault(span_id, []).append(zone)
            zones_by_support.setdefault(support_id, []).append(zone)

        elif zone["zone_type"] == "shear_link_zone":
            span_id = str(zone.get("span_id") or "")
            span = span_by_id.get(span_id)
            if span is None:
                _fail("beam shear-link zone references an unknown source span: " + zone_id)
            if zone["face"] != "not_applicable" or zone["bar_marks"]:
                _fail("beam shear-link zone must not be presented as a longitudinal bar-face zone: " + zone_id)
            link_marks = zone["link_bar_marks"]
            if not link_marks:
                _fail("beam shear-link zone requires actual link-group bar marks: " + zone_id)
            for mark in link_marks:
                link = links_by_mark.get(str(mark))
                if (
                    link is None or link["link_type"] not in {"stirrup", "shear_link"}
                    or str(link.get("span_id") or "") != span_id
                    or abs(float(link["zone_start_mm"]) - start) > 1.0
                    or abs(float(link["zone_end_mm"]) - end) > 1.0
                ):
                    _fail("beam shear-link zone does not match its measured link-group stations: " + zone_id)
            if start > float(span["clear_station_start_mm"]) + 1.0 or end < float(span["clear_station_end_mm"]) - 1.0:
                _fail("beam shear-link zone must cover the measured clear span: " + zone_id)
            zones_by_span.setdefault(span_id, []).append(zone)

    for span_id, span in span_by_id.items():
        span_zones = zones_by_span.get(span_id, [])
        if not any(zone["zone_type"] == "sagging_span" for zone in span_zones):
            _fail("each source-confirmed beam span requires a bottom sagging reinforcement zone: " + span_id)
        if not any(zone["zone_type"] == "shear_link_zone" for zone in span_zones):
            _fail("each source-confirmed beam span requires a measured shear-link station zone: " + span_id)

    for support_id, support in support_by_id.items():
        restraint = support["restraint_class"]
        support_zones = zones_by_support.get(support_id, [])
        if restraint in {"continuous", "fixed"} and not any(zone["zone_type"] == "hogging_support" for zone in support_zones):
            _fail("each continuous/fixed beam support requires a top hogging reinforcement zone: " + support_id)
        if restraint == "cantilever_root" and not any(zone["zone_type"] == "cantilever_support" for zone in support_zones):
            _fail("each cantilever root requires a top cantilever reinforcement zone: " + support_id)

def _validate_slab_moment_results(
    source_element: dict[str, Any],
    member: dict[str, Any],
    request: dict[str, Any],
) -> None:
    """Validate signed slab moments, their physical regions and matching bar groups.

    This verifies completeness and provenance bindings for externally calculated
    results. It does not calculate moments or independently certify capacities.
    """
    slab_types = {"ground_bearing_slab", "suspended_floor_slab", "roof_slab"}
    if member["element_type"] not in slab_types:
        if member.get("slab_moment_results") is not None:
            _fail("slab moment components are only valid for slab members: " + member["element_id"])
        return

    behaviour = source_element.get("slab_behaviour")
    if behaviour not in {"one_way", "two_way", "cantilever"}:
        _fail("slab requires a source-bound one_way, two_way or cantilever behaviour classification: " + member["element_id"])
    main_direction = source_element.get("main_span_direction")
    if behaviour in {"one_way", "cantilever"} and main_direction not in {"X", "Y"}:
        _fail("one-way/cantilever slab requires a source-bound X/Y main_span_direction: " + member["element_id"])
    if source_element.get("slab_system_type") == "waffle" and behaviour != "two_way":
        _fail("waffle slab must be classified and designed as two_way: " + member["element_id"])

    detail = member.get("reinforcement_detailing") or {}
    moments = member.get("slab_moment_results")
    if not isinstance(moments, list) or not moments:
        _fail("slab result must include explicit signed slab_moment_results: " + member["element_id"])

    directions = {"X", "Y"} if behaviour == "two_way" else {main_direction}
    required_signs = {"positive", "negative"}
    if behaviour == "cantilever":
        backspan_status = source_element.get("cantilever_backspan_status")
        if backspan_status not in {"none", "confirmed"}:
            _fail("cantilever slab must resolve whether a backspan exists from source evidence: " + member["element_id"])
        required_signs = {"positive", "negative"} if backspan_status == "confirmed" else {"negative"}
    required_pairs = {(direction, sign) for direction in directions for sign in required_signs}
    observed_pairs: set[tuple[str, str]] = set()
    component_ids: set[str] = set()
    location_keys: set[tuple[str, str, str, str, str]] = set()
    checks_by_id = {str(check["check_id"]): check for check in member["design_checks"]}
    bars_by_mark = {
        str(group["bar_mark"]): group
        for group in detail.get("main_bar_groups", [])
    }
    combinations = {
        str(item["combination_id"])
        for item in (request.get("load_basis") or {}).get("load_combinations", [])
        if item.get("combination_id")
    }
    if not combinations:
        _fail("slab moment verification requires source-bound project load-combination IDs: " + member["element_id"])

    positive_zones = {"sagging_span", "rib_span", "middle_strip", "column_strip"}
    negative_zones = {"hogging_support", "rib_support", "middle_strip", "column_strip", "solid_support_zone"}
    for moment in moments:
        component_id = str(moment["component_id"]).strip()
        direction = str(moment["direction"])
        sign = str(moment["moment_sign"])
        pair = (direction, sign)
        if not component_id or component_id in component_ids:
            _fail("slab moment component IDs must be non-empty and unique: " + member["element_id"])
        component_ids.add(component_id)
        if pair not in required_pairs:
            _fail("slab moment result contains an unrequested direction/sign component: " + component_id)
        observed_pairs.add(pair)

        combination = str(moment["governing_combination"]).strip()
        if combination not in combinations:
            _fail("slab moment uses a load combination absent from the source-bound request: " + component_id)
        location = str(moment["location_reference"]).strip()
        region = str(moment["analysis_region"])
        support_reference = str(moment.get("support_reference") or "").strip()
        expected_face = "bottom" if sign == "positive" else "top"
        expected_region = "span" if sign == "positive" else "support"
        if region != expected_region or moment["tension_face"] != expected_face:
            _fail("slab moment sign, analysis region and tension face do not reconcile: " + component_id)
        if sign == "negative" and not support_reference:
            _fail("negative slab moment must identify its physical support reference: " + component_id)

        location_key = (direction, sign, region, location, combination)
        if location_key in location_keys:
            _fail("duplicate slab moment location/load-combination result: " + component_id)
        location_keys.add(location_key)

        check = checks_by_id.get(str(moment["design_check_id"]))
        category = "flexural_resistance_" + direction.lower()
        if (
            check is None or check["check_category"] != category
            or check["applicability"] != "applicable" or check["result_status"] != "pass"
        ):
            _fail("slab moment must reference a passed direction-matched flexural design check: " + component_id)
        if check["governing_combination"] != combination:
            _fail("slab moment and its flexural check must use the same governing combination: " + component_id)
        value = float(moment["moment_value_kNm_per_m"])
        if value < 0 or moment["units"] != "kNm/m" or check["units"] != "kNm/m":
            _fail("slab moment and flexural check must use non-negative kNm/m magnitudes: " + component_id)
        if abs(float(check["demand_value"]) - value) > max(1e-6, value * 1e-4):
            _fail("slab moment magnitude does not reconcile to its referenced flexural check demand: " + component_id)

        marks = moment["reinforcement_bar_marks"]
        if not marks:
            _fail("slab moment component must reference governing reinforcement bar marks: " + component_id)
        allowed_zones = positive_zones if sign == "positive" else negative_zones
        for mark in marks:
            group = bars_by_mark.get(str(mark))
            if (
                group is None or group["direction"] != direction
                or group["face"] != expected_face or group.get("zone_type") not in allowed_zones
            ):
                _fail("slab moment bar mark must resolve to matching direction, tension face and zone: " + component_id + "/" + str(mark))

    missing = required_pairs - observed_pairs
    if missing:
        labels = ", ".join(direction.lower() + "_" + sign for direction, sign in sorted(missing))
        _fail("slab moment result matrix is incomplete for " + member["element_id"] + ": " + labels)

    if behaviour in {"one_way", "cantilever"}:
        orthogonal = "Y" if main_direction == "X" else "X"
        rows = [check for check in member["design_checks"] if check["check_category"] == "flexural_resistance_" + orthogonal.lower()]
        if not rows or any(
            row["applicability"] != "not_applicable"
            or row["result_status"] != "not_evaluated"
            or not str(row.get("not_applicable_reason") or "").strip()
            for row in rows
        ):
            _fail("one-way/cantilever slab must explicitly justify the orthogonal flexural direction as not applicable: " + member["element_id"])

    if behaviour == "two_way":
        for direction in ("x", "y"):
            rows = [check for check in member["design_checks"] if check["check_category"] == "flexural_resistance_" + direction]
            if not any(row["applicability"] == "applicable" and row["result_status"] == "pass" for row in rows):
                _fail("two-way slab requires a passed flexural design check in both directions: " + member["element_id"])

def _validate_ribbed_slab_layout(
    slab_system_type: str,
    element_id: str,
    detail: dict[str, Any],
    checks: list[dict[str, Any]],
) -> None:
    """Validate measured rib geometry and bind reinforcement to support zones.

    This validates geometry and result references; it does not calculate
    actions, capacities, code minima or reinforcement demand.
    """
    if slab_system_type not in {"waffle", "ribbed"}:
        if detail.get("slab_layout_geometry") is not None:
            _fail("rib layout geometry is only valid for waffle or ribbed slabs: " + element_id)
        return
    layout = detail.get("slab_layout_geometry")
    if not isinstance(layout, dict):
        _fail("waffle/ribbed slab requires measured slab_layout_geometry: " + element_id)

    span_x = float(layout["panel_span_x_mm"])
    span_y = float(layout["panel_span_y_mm"])
    topping = float(layout["topping_thickness_mm"])
    if min(span_x, span_y, topping) <= 0:
        _fail("slab panel spans and topping thickness must be positive: " + element_id)

    check_by_id = {str(item["check_id"]): item for item in checks}
    checks_by_category: dict[str, list[dict[str, Any]]] = {}
    for item in checks:
        checks_by_category.setdefault(str(item["check_category"]), []).append(item)

    def has_passed(category: str) -> bool:
        return any(
            item["applicability"] == "applicable" and item["result_status"] == "pass"
            for item in checks_by_category.get(category, [])
        )

    def explicitly_not_applicable(category: str) -> bool:
        rows = checks_by_category.get(category, [])
        return bool(rows) and all(
            item["applicability"] == "not_applicable"
            and item["result_status"] == "not_evaluated"
            and bool(str(item.get("not_applicable_reason") or "").strip())
            for item in rows
        )

    rib_sets = layout["rib_sets"]
    directions = [str(item["direction"]) for item in rib_sets]
    if len(set(directions)) != len(directions):
        _fail("slab rib layout contains duplicate rib directions: " + element_id)
    if slab_system_type == "waffle" and set(directions) != {"X", "Y"}:
        _fail("waffle slab requires source-bound rib sets in both X and Y directions: " + element_id)
    if slab_system_type == "ribbed" and len(rib_sets) != 1:
        _fail("ribbed slab requires exactly one source-bound primary rib direction: " + element_id)

    ribs_by_id: dict[str, dict[str, Any]] = {}
    for rib in rib_sets:
        rib_id = str(rib["rib_set_id"]).strip()
        direction = str(rib["direction"])
        if not rib_id or rib_id in ribs_by_id:
            _fail("slab rib_set_id values must be non-empty and unique: " + element_id)
        ribs_by_id[rib_id] = rib

        positions = [float(value) for value in rib["centreline_transverse_positions_mm"]]
        rib_count = int(rib["rib_count"])
        spacing = float(rib["nominal_spacing_mm"])
        rib_width = float(rib["rib_width_mm"])
        rib_depth = float(rib["rib_overall_depth_mm"])
        void_width = float(rib["void_former_width_mm"])
        void_depth = float(rib["void_former_depth_mm"])
        run_start = float(rib["run_start_mm"])
        run_end = float(rib["run_end_mm"])
        transverse_limit = span_y if direction == "X" else span_x
        run_limit = span_x if direction == "X" else span_y

        if rib_count < 2 or len(positions) != rib_count:
            _fail("rib_count must equal the number of measured rib centrelines: " + rib_id)
        if any(value < 0 or value > transverse_limit for value in positions):
            _fail("rib centreline lies outside the panel in the transverse direction: " + rib_id)
        if any(right <= left for left, right in zip(positions, positions[1:])):
            _fail("rib centreline positions must be strictly increasing: " + rib_id)
        if spacing <= rib_width:
            _fail("rib centre spacing must exceed rib width: " + rib_id)
        if any(abs((right-left)-spacing) > 1.0 for left, right in zip(positions, positions[1:])):
            _fail("measured rib centrelines do not reconcile to nominal spacing within 1 mm: " + rib_id)
        if run_start < 0 or run_end <= run_start or run_end > run_limit + 1e-6:
            _fail("rib run extents must lie inside the panel span: " + rib_id)
        if topping >= rib_depth:
            _fail("topping thickness must be less than the measured rib overall depth: " + rib_id)
        if void_width <= 0 or void_width >= spacing - rib_width:
            _fail("void former width must leave a positive rib width within the rib pitch: " + rib_id)
        if void_depth <= 0 or void_depth >= rib_depth - topping:
            _fail("void former depth must fit below the topping within the rib depth: " + rib_id)

    support_zones_by_id: dict[str, dict[str, Any]] = {}
    support_zones_by_rib: dict[str, list[dict[str, Any]]] = {}
    for zone in layout["support_zones"]:
        zone_id = str(zone["zone_id"]).strip()
        rib_id = str(zone["rib_set_id"]).strip()
        if not zone_id or zone_id in support_zones_by_id:
            _fail("slab support-zone IDs must be non-empty and unique: " + element_id)
        rib = ribs_by_id.get(rib_id)
        if rib is None or zone["direction"] != rib["direction"]:
            _fail("support zone must bind to a rib set in the same principal direction: " + zone_id)

        start = float(zone["start_station_mm"])
        end = float(zone["end_station_mm"])
        if (
            start < float(rib["run_start_mm"]) - 1e-6
            or end <= start
            or end > float(rib["run_end_mm"]) + 1e-6
        ):
            _fail("support-zone station extents must lie within their rib run: " + zone_id)

        direction = str(zone["direction"]).lower()
        shear = check_by_id.get(str(zone["shear_check_id"]))
        if (
            shear is None
            or shear["check_category"] != "rib_shear_" + direction
            or shear["applicability"] != "applicable"
            or shear["result_status"] != "pass"
        ):
            _fail("support zone must reference a passed rib shear check in its direction: " + zone_id)

        if zone["support_reinforcement_required"]:
            moment = check_by_id.get(str(zone.get("support_moment_check_id") or ""))
            if (
                zone["support_moment_sign"] not in {"negative_hogging", "positive_sagging"}
                or moment is None
                or moment["check_category"] != "flexural_resistance_" + direction
                or moment["applicability"] != "applicable"
                or moment["result_status"] != "pass"
            ):
                _fail("support reinforcement requires a passed, direction-matched support moment check: " + zone_id)
        elif (
            zone["support_moment_sign"] != "not_required"
            or not str(zone.get("not_required_reason") or "").strip()
        ):
            _fail("a support zone without support bars needs an explicit not-required reason: " + zone_id)

        if zone["zone_type"] == "column_band":
            punching = check_by_id.get(str(zone.get("punching_check_id") or ""))
            if (
                punching is None
                or punching["check_category"] != "punching_shear"
                or punching["applicability"] != "applicable"
                or punching["result_status"] != "pass"
            ):
                _fail("column support band must reference a passed punching-shear check: " + zone_id)

        support_zones_by_id[zone_id] = zone
        support_zones_by_rib.setdefault(rib_id, []).append(zone)

    main_bars = detail["main_bar_groups"]
    for rib_id, rib in ribs_by_id.items():
        support_zones = support_zones_by_rib.get(rib_id, [])
        if not support_zones:
            _fail("each rib direction requires at least one measured support zone: " + rib_id)
        direction = str(rib["direction"])
        direction_lower = direction.lower()
        if not has_passed("rib_flexure_" + direction_lower) or not has_passed("rib_shear_" + direction_lower):
            _fail("each source-confirmed rib direction requires passed flexure and shear checks: " + rib_id)

        span_bars = [
            group for group in main_bars
            if group.get("zone_type") == "rib_span"
            and group.get("rib_set_id") == rib_id
            and group.get("direction") == direction
            and group.get("face") == "bottom"
        ]
        if not span_bars:
            _fail("each rib set requires bottom-face span reinforcement assigned to that rib_set_id: " + rib_id)

        for zone in support_zones:
            if not zone["support_reinforcement_required"]:
                continue
            expected_face = "top" if zone["support_moment_sign"] == "negative_hogging" else "bottom"
            support_bars = [
                group for group in main_bars
                if group.get("zone_type") == "rib_support"
                and group.get("rib_set_id") == rib_id
                and group.get("support_zone_id") == zone["zone_id"]
                and group.get("direction") == direction
                and group.get("face") == expected_face
            ]
            if not support_bars:
                _fail("calculated support moment zone is missing its correctly faced rib support bars: " + zone["zone_id"])

    for group in main_bars:
        if group.get("zone_type") in {"rib_span", "rib_support"}:
            if str(group.get("rib_set_id") or "") not in ribs_by_id:
                _fail("rib reinforcement group references an unknown rib_set_id: " + element_id)
            if (
                group.get("zone_type") == "rib_support"
                and str(group.get("support_zone_id") or "") not in support_zones_by_id
            ):
                _fail("rib support reinforcement group references an unknown support_zone_id: " + element_id)
        elif group.get("rib_set_id") or group.get("support_zone_id"):
            _fail("rib/support identifiers require a rib_span or rib_support reinforcement zone: " + element_id)

    topping_groups = [
        group for group in detail["distribution_bar_groups"]
        if group.get("zone_type") == "topping"
    ]
    if {str(group["direction"]) for group in topping_groups} != {"X", "Y"}:
        _fail("waffle/ribbed topping requires explicit reinforcement groups in both X and Y directions: " + element_id)

    for direction in ("x", "y"):
        active = direction.upper() in set(directions)
        flexure_category = "flexural_resistance_" + direction
        if active:
            if not has_passed(flexure_category):
                _fail("ribbed/waffle active direction requires a passed principal flexural check: " + direction)
        elif slab_system_type == "waffle":
            _fail("waffle slab must be designed in both principal directions: " + element_id)
        elif not explicitly_not_applicable(flexure_category):
            _fail("single-direction ribbed slab must explicitly mark its orthogonal flexure not applicable: " + element_id)

        for prefix in ("rib_flexure_", "rib_shear_"):
            direction_category = prefix + direction
            if active and not has_passed(direction_category):
                _fail("active rib direction requires a passed directional check: " + direction_category)
            if not active and slab_system_type == "ribbed" and not explicitly_not_applicable(direction_category):
                _fail("single-direction ribbed slab must mark its orthogonal rib check not applicable: " + direction_category)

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
            if element_type in {"ground_bearing_slab", "suspended_floor_slab", "roof_slab"}:
                _validate_slab_moment_results(source_element, member, request)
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
                for bar in main_bars:
                    zone_type = bar.get("zone_type")
                    face = bar["face"]
                    if not zone_type:
                        _fail("beam longitudinal bars require an explicit support/span zone_type for " + bar["bar_mark"])
                    if face == "bottom" and zone_type not in {"sagging_span", "other"}:
                        _fail("bottom beam bars must be assigned to a sagging span or explicitly other zone: " + bar["bar_mark"])
                    if face == "top" and zone_type not in {"hogging_support", "cantilever_support", "other"}:
                        _fail("top beam bars must be assigned to a hogging/cantilever support or explicitly other zone: " + bar["bar_mark"])
                if not any(
                    bar["face"] == "bottom" and bar.get("zone_type") == "sagging_span"
                    for bar in main_bars
                ):
                    _fail("beam result requires bottom-face sagging-span reinforcement: " + member["element_id"])
                descriptions = " ".join(str(check.get("description", "")).lower() for check in checks)
                if any(token in descriptions for token in ("hogging", "negative moment", "negative bending")):
                    if not any(
                        bar["face"] == "top" and bar.get("zone_type") == "hogging_support"
                        for bar in main_bars
                    ):
                        _fail("negative/hogging beam actions require top-face hogging_support reinforcement: " + member["element_id"])
                _validate_beam_stationing_and_zones(source_element, member, detail, checks)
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
                _validate_column_identification_and_design(source_element, member, request, detail, checks)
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

                    def cross(
                        origin: tuple[float, float],
                        first: tuple[float, float],
                        second: tuple[float, float],
                    ) -> float:
                        return (
                            (first[0] - origin[0]) * (second[1] - origin[1])
                            - (first[1] - origin[1]) * (second[0] - origin[0])
                        )

                    def on_segment(
                        start: tuple[float, float],
                        end: tuple[float, float],
                        point: tuple[float, float],
                    ) -> bool:
                        return (
                            min(start[0], end[0]) - 1e-6 <= point[0] <= max(start[0], end[0]) + 1e-6
                            and min(start[1], end[1]) - 1e-6 <= point[1] <= max(start[1], end[1]) + 1e-6
                        )

                    def segments_intersect(
                        a: tuple[float, float], b: tuple[float, float],
                        c: tuple[float, float], d: tuple[float, float],
                    ) -> bool:
                        ab_c, ab_d = cross(a, b, c), cross(a, b, d)
                        cd_a, cd_b = cross(c, d, a), cross(c, d, b)
                        if (
                            ((ab_c > 1e-6 and ab_d < -1e-6) or (ab_c < -1e-6 and ab_d > 1e-6))
                            and ((cd_a > 1e-6 and cd_b < -1e-6) or (cd_a < -1e-6 and cd_b > 1e-6))
                        ):
                            return True
                        return (
                            (abs(ab_c) <= 1e-6 and on_segment(a, b, c))
                            or (abs(ab_d) <= 1e-6 and on_segment(a, b, d))
                            or (abs(cd_a) <= 1e-6 and on_segment(c, d, a))
                            or (abs(cd_b) <= 1e-6 and on_segment(c, d, b))
                        )

                    if any(
                        (
                            (vertices[(index + 1) % len(vertices)][0] - point[0]) ** 2
                            + (vertices[(index + 1) % len(vertices)][1] - point[1]) ** 2
                        ) <= 1e-12
                        for index, point in enumerate(vertices)
                    ):
                        _fail("column tie path contains a zero-length edge for " + tie["bar_mark"])
                    for first_index in range(len(vertices)):
                        a = vertices[first_index]
                        b = vertices[(first_index + 1) % len(vertices)]
                        for second_index in range(first_index + 1, len(vertices)):
                            if (
                                second_index == first_index + 1
                                or (first_index == 0 and second_index == len(vertices) - 1)
                            ):
                                continue
                            c = vertices[second_index]
                            d = vertices[(second_index + 1) % len(vertices)]
                            if segments_intersect(a, b, c, d):
                                _fail("column tie path self-intersects or touches itself for " + tie["bar_mark"])
                    twice_area = sum(
                        vertices[index][0] * vertices[(index + 1) % len(vertices)][1]
                        - vertices[(index + 1) % len(vertices)][0] * vertices[index][1]
                        for index in range(len(vertices))
                    )
                    if abs(twice_area) <= 1e-6:
                        _fail("column tie path encloses no section area for " + tie["bar_mark"])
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
                _validate_ribbed_slab_layout(
                    str(member["slab_system_type"]),
                    member["element_id"],
                    detail,
                    checks,
                )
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
