"""Compile independently reviewed external structural results to a narrow BIMCraft beam proposal.

This module performs provenance, geometry and parameter-mapping validation only.
It does not calculate structural resistance, design reinforcement, execute host tools,
or authorize native mutation. The supported subset is a rectangular beam with one full-span top group, one full-span
bottom group and one full-member closed stirrup group. BIMCraft's pinned symmetric
`stirrup.ends` option is supported; arbitrary intermediate support zones remain blocked.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

from validate_structural_calculation_result import validate_structural_calculation_result


HERE = Path(__file__).resolve().parent
LAYOUT_SCHEMA_PATH = HERE / "structural_bimcraft_reinforcement_layout.v1.schema.json"
BIMCRAFT_UPSTREAM_COMMIT = "e589172ce701d087185d8e83b665591dda675a1f"
TOLERANCE_MM = 1e-6


def canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False,
    ).encode("utf-8")


def canonical_sha256(value: Any) -> str:
    return hashlib.sha256(canonical_bytes(value)).hexdigest()


def _fail(message: str) -> None:
    raise ValueError(message)


def _validate_layout_schema(layout: dict[str, Any]) -> None:
    schema = json.loads(LAYOUT_SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    errors = sorted(
        Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(layout),
        key=lambda error: list(error.path),
    )
    if errors:
        _fail(
            "BIMCraft reinforcement layout schema failed: "
            + "; ".join(error.message for error in errors[:12])
        )


def _close(actual: Any, expected: Any, label: str) -> None:
    if not isinstance(actual, (int, float)) or isinstance(actual, bool):
        _fail(label + " must be numeric")
    if abs(float(actual) - float(expected)) > TOLERANCE_MM:
        _fail(label + " differs from the independently reviewed external result")


def _full_member_zone(value: Any) -> bool:
    return str(value or "").strip().lower() in {
        "full_member", "full member", "full span", "full-span",
    }


def _spread_native_positions(lo: float, hi: float, step: float) -> list[float]:
    """Mirror BIMCraft e589172's spread() station calculation exactly."""
    span = hi - lo
    if span <= TOLERANCE_MM:
        return [(lo + hi) / 2.0]
    gaps = max(1, int(math.ceil(span / step)))
    return [lo + span * index / gaps for index in range(gaps + 1)]


def _native_beam_stirrup_stations(
    length_mm: float,
    side_cover_mm: float,
    stirrup_diameter_mm: float,
    spacing_mm: float,
    ends: dict[str, Any] | None,
) -> list[float]:
    """Mirror BIMCraft e589172's stations(lo, hi, spacing, ends) function."""
    lo = side_cover_mm + stirrup_diameter_mm / 2.0
    hi = length_mm - side_cover_mm - stirrup_diameter_mm / 2.0
    span = hi - lo
    if span <= 0 or spacing_mm <= 0:
        _fail("BIMCraft beam length/stirrup spacing cannot produce a valid stirrup station range")
    if not ends or 2.0 * float(ends["length"]) >= span - TOLERANCE_MM:
        effective_spacing = spacing_mm if not ends else min(spacing_mm, float(ends["spacing"]))
        return _spread_native_positions(lo, hi, effective_spacing)
    end_length = float(ends["length"])
    end_spacing = float(ends["spacing"])
    first = _spread_native_positions(lo, lo + end_length, end_spacing)
    last = _spread_native_positions(hi - end_length, hi, end_spacing)
    middle = _spread_native_positions(lo + end_length, hi - end_length, spacing_mm)
    inner = middle[1:-1]
    return first + inner + last


def _native_rebar_detail_runs(station_positions: list[float]) -> list[dict[str, Any]]:
    """Mirror BIMCraft rebar_detail::runs() for a single mark/shape/diameter group."""
    if not station_positions:
        return []
    steps = [station_positions[index + 1] - station_positions[index]
             for index in range(len(station_positions) - 1)]
    found: list[tuple[int, int, float]] = []
    index = 0
    while index < len(steps):
        step = steps[index]
        end = index
        while end + 1 < len(steps) and abs(steps[end + 1] - step) <= 0.5:
            end += 1
        found.append((index, end, step))
        index = end + 1

    owners: list[int | None] = [None] * len(station_positions)
    for run_index, (start, end, step) in enumerate(found):
        for bar_index in range(start, end + 2):
            held = owners[bar_index]
            if held is None or step < found[held][2]:
                owners[bar_index] = run_index

    output: list[dict[str, Any]] = []
    for run_index, (_start, _end, step) in enumerate(found):
        indexes = [i for i, owner in enumerate(owners) if owner == run_index]
        if not indexes:
            continue
        start_position = station_positions[indexes[0]]
        end_position = station_positions[indexes[-1]]
        output.append({
            "expected_quantity": len(indexes),
            "expected_spacing_mm": round(step, 6) if len(indexes) > 1 else None,
            "expected_first_station_mm": round(start_position, 6),
            "expected_last_station_mm": round(end_position, 6),
            "expected_detail_cut_station_mm": round((start_position + end_position) / 2.0, 1),
        })

    # A bar not part of a repeated run is a singleton set, just as BIMCraft's
    # rebar_detail::runs() returns it.
    for index, owner in enumerate(owners):
        if owner is None:
            position = station_positions[index]
            output.append({
                "expected_quantity": 1,
                "expected_spacing_mm": None,
                "expected_first_station_mm": round(position, 6),
                "expected_last_station_mm": round(position, 6),
                "expected_detail_cut_station_mm": round(position, 1),
            })
    output.sort(key=lambda item: item["expected_first_station_mm"])
    return output


def _native_rebar_detail_cut_stations(expected_sets: list[dict[str, Any]]) -> list[float]:
    """Mirror BIMCraft default_stations() put(): round to 0.1 mm and de-duplicate within 1 mm."""
    stations: list[float] = []
    for item in expected_sets:
        station = round(item["expected_detail_cut_station_mm"] * 10.0) / 10.0
        if not any(abs(existing - station) < 1.0 for existing in stations):
            stations.append(station)
    return sorted(stations)


def _source_binding(
    layout: dict[str, Any],
    request: dict[str, Any],
    result: dict[str, Any],
    transmission_receipt: dict[str, Any],
    result_validation: dict[str, Any],
) -> None:
    binding = layout["source_binding"]
    provider = request["external_provider"]
    run = result["provider_run"]
    source = request["source_model_context"]
    expected = {
        "request_id": request["request_id"],
        "request_sha256": canonical_sha256(request),
        "result_id": result["result_id"],
        "result_sha256": canonical_sha256(result),
        "transmission_receipt_sha256": result_validation["transmission_receipt_sha256"],
        "provider_id": provider["provider_id"],
        "model_id": provider["model_id"],
        "provider_run_id": run["run_id"],
        "source_document_sha256": source["document_sha256"],
        "drawing_bundle_sha256": source["drawing_bundle_sha256"],
    }
    for key, value in expected.items():
        if binding.get(key) != value:
            _fail("BIMCraft native-layout sidecar " + key + " is not bound to the exact validated calculation evidence")
    if transmission_receipt.get("request_id") != request["request_id"]:
        _fail("BIMCraft native-layout transmission receipt request binding differs")


def _target_members(
    layout: dict[str, Any],
    target_manifest: dict[str, Any],
    request: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    target = layout["bimcraft_target"]
    if target_manifest.get("schema_version") != "nextai.bimcraft.readonly-model-manifest.v1":
        _fail("BIMCraft target requires the versioned read-only native model manifest")
    if target_manifest.get("application") != "BIMCraft":
        _fail("native model manifest does not identify BIMCraft")
    if target_manifest.get("upstream_commit") != BIMCRAFT_UPSTREAM_COMMIT:
        _fail("BIMCraft model manifest differs from the pinned upstream command contract")
    expected = {
        "application": "BIMCraft",
        "upstream_commit": BIMCRAFT_UPSTREAM_COMMIT,
        "document_id": target_manifest.get("document_id"),
        "document_sha256": target_manifest.get("document_sha256"),
        "source_model_document_sha256": request["source_model_context"]["document_sha256"],
        "drawing_bundle_sha256": request["source_model_context"]["drawing_bundle_sha256"],
        "model_manifest_sha256": canonical_sha256(target_manifest),
    }
    for key, value in expected.items():
        if target.get(key) != value:
            _fail("BIMCraft target " + key + " is not bound to the read-only native model manifest")
    if target_manifest.get("source_model_document_sha256") != expected["source_model_document_sha256"]:
        _fail("BIMCraft target manifest imported source-document fingerprint differs from the structural request")
    if target_manifest.get("drawing_bundle_sha256") != expected["drawing_bundle_sha256"]:
        _fail("BIMCraft target manifest source-drawing fingerprint differs from the structural request")
    if not isinstance(target_manifest.get("document_sha256"), str) or len(target_manifest["document_sha256"]) != 64:
        _fail("BIMCraft target document fingerprint is missing or malformed")
    members = target_manifest.get("members")
    if not isinstance(members, list) or not members:
        _fail("BIMCraft read-only manifest must contain its inspected member inventory")
    indexed: dict[str, dict[str, Any]] = {}
    native_ids: set[str] = set()
    for member in members:
        source_id = member.get("source_element_id")
        native_id = member.get("native_host_id")
        if not isinstance(source_id, str) or not source_id or source_id in indexed:
            _fail("BIMCraft model manifest has a missing or duplicate source-element binding")
        if not isinstance(native_id, str) or not native_id or native_id in native_ids:
            _fail("BIMCraft model manifest has a missing or duplicate native-host binding")
        geometry_hash = member.get("geometry_sha256")
        if not isinstance(geometry_hash, str) or len(geometry_hash) != 64:
            _fail("BIMCraft native member geometry fingerprint is missing or malformed")
        if not isinstance(member.get("geometry"), dict):
            _fail("BIMCraft native member geometry snapshot is missing")
        indexed[source_id] = member
        native_ids.add(native_id)
    return indexed


def _one_group(groups: list[dict[str, Any]], predicate, label: str) -> dict[str, Any]:
    matches = [group for group in groups if predicate(group)]
    if len(matches) != 1:
        _fail("the initial BIMCraft beam compiler requires exactly one " + label)
    return matches[0]


def _compile_beam_member(
    member_layout: dict[str, Any],
    result_member: dict[str, Any],
    target_member: dict[str, Any],
    bbs_by_mark: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    element_id = result_member["element_id"]
    if result_member["element_type"] != "beam":
        _fail("the first BIMCraft native reinforcement compiler supports beam members only")
    if "cantilever" in str(result_member.get("structural_role", "")).lower():
        _fail("cantilever beam reinforcement requires separate bent-bar and anchorage mapping")
    if member_layout["calculation_id"] != result_member["calculation_id"] or member_layout["result_element_id"] != element_id:
        _fail("BIMCraft native beam layout calculation/member identifiers differ from the reviewed result")
    if member_layout["native_host_id"] != target_member.get("native_host_id"):
        _fail("BIMCraft native host ID differs from the read-only target model manifest")
    if target_member.get("native_member_kind") != "beam" or member_layout["native_host_kind"] != "beam":
        _fail("BIMCraft target member is not a confirmed native beam")
    if member_layout["native_host_geometry_sha256"] != target_member.get("geometry_sha256"):
        _fail("BIMCraft native host geometry fingerprint differs from the reviewed layout")
    geometry = member_layout["native_geometry"]
    if target_member.get("geometry") != geometry:
        _fail("BIMCraft native beam geometry differs from the independently reviewed geometry snapshot")
    if geometry.get("shape") != "rectangular":
        _fail("round or non-rectangular beams are outside the pinned BIMCraft compiler subset")

    length = float(geometry["length_mm"])
    width = float(geometry["width_mm"])
    depth = float(geometry["depth_mm"])
    detail = result_member["reinforcement_detailing"]
    if detail is None:
        _fail("external structural result has no beam reinforcement detailing")
    if detail["distribution_bar_groups"]:
        _fail("additional distribution-bar groups are outside the first BIMCraft beam compiler subset")
    if len(detail["main_bar_groups"]) != 2:
        _fail("first BIMCraft beam compiler supports exactly one top and one bottom main-bar group")
    if len(detail["shear_link_tie_groups"]) != 1:
        _fail("first BIMCraft beam compiler supports exactly one uniform stirrup group")

    top = _one_group(detail["main_bar_groups"], lambda group: group["face"] == "top", "top main-bar group")
    bottom = _one_group(detail["main_bar_groups"], lambda group: group["face"] == "bottom", "bottom main-bar group")
    link = detail["shear_link_tie_groups"][0]
    for face, group in (("top", top), ("bottom", bottom)):
        if group["direction"] != "longitudinal" or not _full_member_zone(group["zone"]):
            _fail(face + " main bars are zoned or not longitudinal; split support/span patterns are not supported")
    if link["link_type"] not in {"stirrup", "shear_link"} or not _full_member_zone(link["zone"]):
        _fail("only one full-member beam stirrup/shear-link group is supported; zoned support/span link patterns are not supported")
    if any("cantilever" in str(result_member.get("structural_role", "")).lower() for _ in (0,)):
        _fail("cantilever beam reinforcement is blocked")

    parameters = member_layout["parameters"]
    cover = parameters["cover"]
    cover_top = float(cover["top"])
    cover_bottom = float(cover["bottom"])
    cover_sides = float(cover["sides"])
    if any(abs(value - float(detail["cover_mm"])) > TOLERANCE_MM for value in (cover_top, cover_bottom, cover_sides)):
        _fail("BIMCraft cover faces must exactly match the external member cover in this first symmetric-cover subset")
    main_diameter = float(top["bar_diameter_mm"])
    _close(bottom["bar_diameter_mm"], parameters["bottom"]["diameter"], "BIMCraft bottom bar diameter")
    _close(top["bar_diameter_mm"], parameters["top"]["diameter"], "BIMCraft top bar diameter")
    _close(bottom["quantity"], parameters["bottom"]["count"], "BIMCraft bottom bar quantity")
    _close(top["quantity"], parameters["top"]["count"], "BIMCraft top bar quantity")
    if int(top["quantity"]) < 1 or int(bottom["quantity"]) < 1:
        _fail("BIMCraft top and bottom main-bar quantities must be positive integers")

    stirrup_diameter = float(link["bar_diameter_mm"])
    _close(stirrup_diameter, parameters["stirrup"]["diameter"], "BIMCraft stirrup diameter")
    _close(link["spacing_mm"], parameters["stirrup"]["spacing"], "BIMCraft maximum stirrup pitch")
    _close(parameters["stirrup"]["spacing"], parameters["stirrup"]["spacing"], "BIMCraft stirrup spacing")
    reviewed_end_zones = link.get("end_zones")
    native_ends = parameters["stirrup"].get("ends")
    if reviewed_end_zones is None and native_ends is not None:
        _fail("BIMCraft stirrup.ends cannot be introduced unless the validated calculation result contains symmetric end_zones")
    if reviewed_end_zones is not None:
        if native_ends is None:
            _fail("reviewed symmetric stirrup end_zones are missing from BIMCraft stirrup.ends parameters")
        _close(native_ends.get("length"), reviewed_end_zones["length_mm"], "BIMCraft symmetric stirrup end-zone length")
        _close(native_ends.get("spacing"), reviewed_end_zones["spacing_mm"], "BIMCraft symmetric stirrup end-zone spacing")

    # BIMCraft's beam row positions are calculated from half_w = width/2 - side cover - stirrup diameter,
    # then row(half_w - main_diameter/2, count, main_diameter, clearance).
    half_w = width / 2.0 - cover_sides - stirrup_diameter
    if half_w <= 0:
        _fail("BIMCraft beam section cannot fit the reviewed stirrup and side cover")
    for face, group, row in (
        ("top", top, parameters["top"]),
        ("bottom", bottom, parameters["bottom"]),
    ):
        count = int(row["count"])
        diameter = float(row["diameter"])
        if count > 1:
            centre_spacing = 2.0 * (half_w - diameter / 2.0) / (count - 1)
            _close(group["spacing_mm"], centre_spacing, "BIMCraft " + face + " main-bar centre spacing")
            minimum_clear = float(parameters.get("clearance", max(diameter, 20.0)))
            if centre_spacing - diameter < minimum_clear - TOLERANCE_MM:
                _fail("BIMCraft " + face + " bars violate the native reinforce minimum clear-bar spacing")
        else:
            _close(group["spacing_mm"], 0.0, "single-bar group spacing")

    # Reproduce the exact pinned BIMCraft stations() algorithm, including its
    # symmetric first/last closer zones, so BBS count and expected readback positions
    # refer to the same native geometry rather than an approximate uniform count.
    station_start = cover_sides + stirrup_diameter / 2.0
    requested_pitch = float(parameters["stirrup"]["spacing"])
    native_station_positions = _native_beam_stirrup_stations(
        length, cover_sides, stirrup_diameter, requested_pitch, native_ends
    )
    expected_stirrup_count = len(native_station_positions)
    bbs_link = bbs_by_mark.get(link["bar_mark"])
    if bbs_link is None or bbs_link["element_id"] != element_id:
        _fail("BIMCraft stirrup mark has no exact member-bound BBS row")
    if int(bbs_link["quantity"]) != expected_stirrup_count:
        _fail("BIMCraft native stirrup station count differs from the reviewed BBS quantity")
    station_intervals = [
        (native_station_positions[index + 1] - native_station_positions[index],
         (native_station_positions[index + 1] + native_station_positions[index]) / 2.0)
        for index in range(len(native_station_positions) - 1)
    ]
    for actual_pitch, midpoint in station_intervals:
        in_end_zone = native_ends is not None and (
            midpoint <= station_start + float(native_ends["length"]) + TOLERANCE_MM
            or midpoint >= length - station_start - float(native_ends["length"]) - TOLERANCE_MM
        )
        permitted_pitch = float(native_ends["spacing"]) if in_end_zone else requested_pitch
        if actual_pitch > permitted_pitch + TOLERANCE_MM:
            _fail("BIMCraft native stirrup interval exceeds its source-reviewed zone maximum pitch")

    # BIMCraft's no-hook rectangular stirrup centreline perimeter is determined by the
    # native beam width/depth, three cover faces and the stirrup diameter.
    stirrup_width = width - 2.0 * cover_sides - stirrup_diameter
    stirrup_depth = depth - cover_top - cover_bottom - stirrup_diameter
    native_stirrup_cut_length = 2.0 * (stirrup_width + stirrup_depth)
    if stirrup_width <= 0 or stirrup_depth <= 0:
        _fail("BIMCraft native rectangular stirrup does not fit the beam section")
    _close(bbs_link["cut_length_mm"], native_stirrup_cut_length, "BIMCraft rectangular stirrup cut length")

    for row_key, group in (("top", top), ("bottom", bottom)):
        bbs = bbs_by_mark.get(group["bar_mark"])
        if bbs is None or bbs["element_id"] != element_id:
            _fail("BIMCraft " + row_key + " bar group has no exact member-bound BBS row")
        if bbs["bar_type"] != row_key:
            _fail("BIMCraft " + row_key + " bar mark has a conflicting BBS bar type")
        if int(bbs["quantity"]) != int(parameters[row_key]["count"]):
            _fail("BIMCraft " + row_key + " BBS quantity differs from the native row count")
        _close(bbs["diameter_mm"], parameters[row_key]["diameter"], "BIMCraft " + row_key + " BBS diameter")
        native_bar_length = length + float(parameters["anchor"]["start"]) + float(parameters["anchor"]["end"])
        _close(bbs["cut_length_mm"], native_bar_length, "BIMCraft " + row_key + " straight-bar cut length")

    if bbs_link["bar_type"] != "stirrup":
        _fail("BIMCraft stirrup group BBS row must use bar_type=stirrup")
    _close(bbs_link["diameter_mm"], parameters["stirrup"]["diameter"], "BIMCraft stirrup BBS diameter")

    native_groups = {
        top["bar_mark"]: ("top", "/top", "straight_beam_top", top, parameters["top"], bbs_by_mark[top["bar_mark"]]),
        bottom["bar_mark"]: ("bottom", "/bottom", "straight_beam_bottom", bottom, parameters["bottom"], bbs_by_mark[bottom["bar_mark"]]),
        link["bar_mark"]: ("stirrup", "/stirrup", "closed_rectangular_stirrup", link, parameters["stirrup"], bbs_link),
    }
    bindings = member_layout["bar_group_bindings"]
    marks = [binding["bar_mark"] for binding in bindings]
    if len(marks) != len(set(marks)) or set(marks) != set(native_groups):
        _fail("every external BBS mark must bind exactly once to a supported BIMCraft native reinforcement layer")

    expected_readback = []
    for binding in bindings:
        mark = binding["bar_mark"]
        layer, pointer, shape_class, result_group, native_parameters, bbs = native_groups[mark]
        expected = {
            "native_layer": layer,
            "parameter_pointer": pointer,
            "native_shape_class": shape_class,
            "expected_quantity": int(bbs["quantity"]),
            "expected_diameter_mm": float(bbs["diameter_mm"]),
            "expected_spacing_mm": float(result_group["spacing_mm"]),
            "expected_cut_length_mm": float(bbs["cut_length_mm"]),
            "expected_shape_reference": bbs["shape_reference"],
        }
        for key, value in expected.items():
            actual = binding.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                _close(actual, value, "BIMCraft bar-group binding " + mark + " " + key)
            elif actual != value:
                _fail("BIMCraft bar-group binding " + mark + " " + key + " differs from the validated calculation/BBS")
        expected_readback.append({
            "bar_mark": mark,
            "native_layer": layer,
            "expected_quantity": int(bbs["quantity"]),
            "expected_diameter_mm": float(bbs["diameter_mm"]),
            "maximum_spacing_mm": float(result_group["spacing_mm"]) if layer == "stirrup" else None,
            "exact_spacing_mm": float(result_group["spacing_mm"]) if layer != "stirrup" else None,
            "expected_cut_length_mm": float(bbs["cut_length_mm"]),
            "expected_shape_reference": bbs["shape_reference"],
            **({
                "expected_station_positions_mm": [round(value, 6) for value in native_station_positions],
                "expected_native_rebar_detail_sets": _native_rebar_detail_runs(native_station_positions),
                "expected_detail_cut_stations_mm": _native_rebar_detail_cut_stations(
                    _native_rebar_detail_runs(native_station_positions)
                ),
                "expected_symmetric_end_zones": ({
                    "length_mm": float(native_ends["length"]),
                    "maximum_spacing_mm": float(native_ends["spacing"]),
                } if native_ends is not None else None),
                "station_position_readback_basis": (
                    "positions are predicted from the pinned native stations() algorithm; rebar_detail returns set IDs, set counts, spacing, length and default section stations, not every individual station coordinate"
                ),
            } if layer == "stirrup" else {}),
        })

    return {
        "command": "reinforce",
        "parameters": {
            "host": member_layout["native_host_id"],
            **parameters,
        },
        "source_element_id": element_id,
        "native_host_id": member_layout["native_host_id"],
        "native_geometry_sha256": member_layout["native_host_geometry_sha256"],
        "expected_readback_groups": expected_readback,
        "post_action_verification": {
            "required_commands": ["rebar_detail", "steel_list"],
            "must_match": [
                "native_member_id", "bar_mark", "native_layer", "diameter_mm",
                "quantity", "spacing_mm", "cut_length_mm", "native_bar_ids",
                "rebar_detail.views[].stations",
                "rebar_detail.views[].sets[].mark/layer/diameter/count/spacing/length/ids",
            ],
            "stirrup_spacing_rule": "compare each native rebar_detail set's count and actual spacing against expected_native_rebar_detail_sets; the sum of set counts must equal the BBS quantity",
            "symmetric_end_zone_rule": "BIMCraft's pinned ends option creates symmetric closer runs at both ends and a middle run; compare the exact ordered set counts/spacings and default rebar_detail section stations. This is not arbitrary interior-zone support",
            "individual_bar_coordinate_readback_pending": True,
            "individual_bar_coordinate_readback_note": "rebar_detail returns each set's native bar IDs but not each bar's station coordinate; a separate per-ID geometry query is needed before claiming exact coordinate readback.",
            "rollback_required_on_any_mismatch": True,
            "confirm_original_model_snapshot_restored_on_rollback": True,
            "structural_calculation_performed_by_nextai": False,
            "design_code_approval_claimed_by_nextai": False,
        },
    }


def compile_structural_bimcraft_reinforcement_layout(
    request: dict[str, Any],
    result: dict[str, Any],
    transmission_receipt: dict[str, Any],
    layout: dict[str, Any],
    target_manifest: dict[str, Any],
) -> dict[str, Any]:
    """Return source-bound native command proposals; never execute or authorize them."""
    result_validation = validate_structural_calculation_result(result, request, transmission_receipt)
    _validate_layout_schema(layout)
    _source_binding(layout, request, result, transmission_receipt, result_validation)
    if layout["native_mutation_permitted"] is not False or layout["native_execution_authorized"] is not False:
        _fail("an external layout sidecar must never authorize native mutation or execution")
    review = layout["independent_review"]
    reviewed_payload = {key: value for key, value in layout.items() if key != "independent_review"}
    if review["reviewed_layout_sha256"] != canonical_sha256(reviewed_payload):
        _fail("independent review hash does not match the exact BIMCraft native-layout sidecar")
    manifest_members = _target_members(layout, target_manifest, request)
    result_members = {
        (member["calculation_id"], member["element_id"]): member
        for member in result["member_results"]
    }
    bbs_by_mark = {
        row["bar_mark"]: row for row in result["drawing_package"]["bar_bending_schedule"]
    }
    proposals: list[dict[str, Any]] = []
    compiled_elements: set[str] = set()
    for member_layout in layout["member_layouts"]:
        element_id = member_layout["result_element_id"]
        if element_id in compiled_elements:
            _fail("BIMCraft native-layout sidecar repeats an external result element")
        compiled_elements.add(element_id)
        key = (member_layout["calculation_id"], element_id)
        result_member = result_members.get(key)
        if result_member is None:
            _fail("BIMCraft native layout references a member outside the reviewed calculation result")
        target_member = manifest_members.get(element_id)
        if target_member is None:
            _fail("BIMCraft read-only manifest has no native host binding for " + element_id)
        proposals.append(_compile_beam_member(member_layout, result_member, target_member, bbs_by_mark))

    unsupported = [
        member["element_id"] for member in result["member_results"]
        if member["element_id"] not in compiled_elements
    ]
    return {
        "schema_version": "nextai.phase3.structural-bimcraft-native-reinforcement-proposal.v1",
        "status": "READY_FOR_NATIVE_HOST_USER_APPROVAL",
        "layout_id": layout["layout_id"],
        "result_id": result["result_id"],
        "source_result_sha256": canonical_sha256(result),
        "bimcraft_model_manifest_sha256": canonical_sha256(target_manifest),
        "supported_member_count": len(proposals),
        "unsupported_scope_not_compiled": unsupported,
        "native_mutation_permitted": False,
        "native_execution_authorized": False,
        "local_structural_calculation_performed": False,
        "native_command_proposals": proposals,
        "required_human_action": "Review and approve the exact member-specific BIMCraft host mutation in the live native application.",
        "required_post_action_gate": "Execute only after explicit live-host approval; then create native rebar_detail and compare with read-only steel_list. Roll back and verify restoration on every mismatch.",
    }


def _load_object(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        _fail("expected a JSON object in " + str(path))
    return value


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", type=Path, required=True)
    parser.add_argument("--result", type=Path, required=True)
    parser.add_argument("--transmission-receipt", type=Path, required=True)
    parser.add_argument("--native-layout", type=Path, required=True)
    parser.add_argument("--bimcraft-model-manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    proposal = compile_structural_bimcraft_reinforcement_layout(
        _load_object(args.request),
        _load_object(args.result),
        _load_object(args.transmission_receipt),
        _load_object(args.native_layout),
        _load_object(args.bimcraft_model_manifest),
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(proposal, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": proposal["status"],
        "proposal_count": len(proposal["native_command_proposals"]),
        "native_mutation_permitted": False,
        "native_execution_authorized": False,
    }, indent=2))


if __name__ == "__main__":
    main()
