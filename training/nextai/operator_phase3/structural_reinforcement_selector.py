"""Deterministic RC bar selection using limits from an admitted code-method pack.

The module converts a reviewed required steel area and a user's selected bar
diameter into a geometric reinforcement proposal. It contains no BS 8110 or
Eurocode limit values, does not calculate required steel area, and does not
authorize native drawing mutations.
"""
from __future__ import annotations

import hashlib
import math
from typing import Any


class ReinforcementSelectionError(ValueError):
    """Raised when a selected bar diameter cannot satisfy the supplied limits."""


def _positive(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ReinforcementSelectionError(label + " must be numeric.")
    result = float(value)
    if not math.isfinite(result) or result <= 0:
        raise ReinforcementSelectionError(label + " must be finite and greater than zero.")
    return result


def _non_negative(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ReinforcementSelectionError(label + " must be numeric.")
    result = float(value)
    if not math.isfinite(result) or result < 0:
        raise ReinforcementSelectionError(label + " must be finite and non-negative.")
    return result


def bar_area_mm2(diameter_mm: float) -> float:
    """Area of one circular reinforcing bar, in square millimetres."""
    diameter = _positive(diameter_mm, "bar_diameter_mm")
    return math.pi * diameter * diameter / 4.0


def _canonical_sha256(value: Any) -> str:
    import json
    payload = json.dumps(
        value, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _method_evidence(
    envelope: dict[str, Any],
    member_family: str,
    required_limits: dict[str, str],
) -> tuple[dict[str, str], dict[str, float]]:
    """Resolve detailing limits through an immutable, admitted method pack."""
    if not isinstance(envelope, dict):
        raise ReinforcementSelectionError("method_evidence must be an object.")
    pack = envelope.get("method_pack")
    if not isinstance(pack, dict) or pack.get("admission_status") != "verified":
        raise ReinforcementSelectionError("A verified code-method pack is required before reinforcement selection.")
    if pack.get("member_family") != member_family:
        raise ReinforcementSelectionError("The verified method pack is for a different structural member family.")
    if not str(pack.get("method_pack_id") or "").strip():
        raise ReinforcementSelectionError("Verified method pack ID is missing.")
    review = pack.get("independent_review") or {}
    if not isinstance(review, dict) or review.get("approval_status") != "approved":
        raise ReinforcementSelectionError("The code-method pack must have approved independent engineer review.")
    digest = str(envelope.get("method_pack_sha256") or "").lower()
    if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
        raise ReinforcementSelectionError("Verified method evidence needs the immutable method-pack SHA-256.")
    if _canonical_sha256(pack) != digest:
        raise ReinforcementSelectionError("Method-pack SHA-256 does not match the supplied immutable pack bytes.")
    registry = envelope.get("registry_receipt")
    if not isinstance(registry, dict) or registry.get("status") != "verified":
        raise ReinforcementSelectionError("A verified Next3D method-library registry receipt is required.")
    if registry.get("source") != "training/nextai/operator_phase3/structural_calculation_method_library.v1.json":
        raise ReinforcementSelectionError("Method-pack registry receipt is not from the Next3D-owned method library.")
    if registry.get("method_pack_id") != pack.get("method_pack_id") or registry.get("method_pack_sha256") != digest:
        raise ReinforcementSelectionError("Method-library registry receipt does not bind this exact method pack.")
    registry_hash = str(registry.get("registry_sha256") or "").lower()
    if len(registry_hash) != 64 or any(char not in "0123456789abcdef" for char in registry_hash):
        raise ReinforcementSelectionError("Method-library registry receipt needs a valid registry SHA-256.")
    code_basis = pack.get("code_basis") or {}
    for key in ("code_profile_id", "standard_title", "edition"):
        if not str(code_basis.get(key) or "").strip():
            raise ReinforcementSelectionError("Verified method pack code_basis is missing " + key + ".")

    source_docs = {
        item.get("source_document_id"): item
        for item in pack.get("source_documents", [])
        if isinstance(item, dict) and item.get("source_document_id")
    }
    method_refs = {
        item.get("method_reference_id"): item
        for item in pack.get("method_references", [])
        if isinstance(item, dict) and item.get("method_reference_id")
    }
    if not source_docs or not method_refs:
        raise ReinforcementSelectionError("Verified method pack has no resolvable source documents and clause references.")

    raw_limits = envelope.get("applied_detailing_limits")
    if not isinstance(raw_limits, dict):
        raise ReinforcementSelectionError("applied_detailing_limits must be source-bound to the verified method pack.")
    resolved: dict[str, float] = {}
    resolved_provenance: dict[str, dict[str, str | float]] = {}
    for name, expected_unit in required_limits.items():
        item = raw_limits.get(name)
        if not isinstance(item, dict):
            raise ReinforcementSelectionError("Verified method pack did not provide detailing limit " + name + ".")
        if item.get("unit") != expected_unit:
            raise ReinforcementSelectionError("Detailing limit " + name + " has an unexpected unit.")
        source_id = item.get("source_document_id")
        method_id = item.get("method_reference_id")
        if source_id not in source_docs or method_id not in method_refs:
            raise ReinforcementSelectionError("Detailing limit " + name + " does not resolve to a pack source and clause.")
        if method_refs[method_id].get("source_document_id") != source_id:
            raise ReinforcementSelectionError("Detailing limit " + name + " clause/source binding is inconsistent.")
        source_hash = str(source_docs[source_id].get("source_sha256") or "").lower()
        if len(source_hash) != 64 or any(char not in "0123456789abcdef" for char in source_hash):
            raise ReinforcementSelectionError("Detailing limit " + name + " source document hash is invalid.")
        value = item.get("value")
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)) or float(value) <= 0:
            raise ReinforcementSelectionError("Detailing limit " + name + " must be finite and positive.")
        resolved[name] = float(value)
        resolved_provenance[name] = {
            "value": float(value),
            "unit": expected_unit,
            "source_document_id": str(source_id),
            "source_reference": str(source_docs[source_id].get("source_reference") or ""),
            "source_sha256": source_hash,
            "method_reference_id": str(method_id),
            "clause": str(method_refs[method_id].get("clause") or ""),
            "subclause": str(method_refs[method_id].get("subclause") or ""),
        }

    primary_source = next(iter(source_docs.values()))
    primary_ref = next(iter(method_refs.values()))
    return ({
        "method_pack_id": str(pack["method_pack_id"]),
        "method_pack_sha256": digest,
        "code_profile_id": str(code_basis["code_profile_id"]),
        "standard_title": str(code_basis["standard_title"]),
        "edition": str(code_basis["edition"]),
        "method_clause_reference": str(primary_ref.get("clause") or ""),
        "source_reference": str(primary_source.get("source_reference") or ""),
        "source_sha256": str(primary_source["source_sha256"]).lower(),
        "applied_detailing_limits": resolved_provenance,
    }, resolved)


def _round_result(value: float) -> float:
    return round(float(value), 6)


def select_transverse_reinforcement(
    *,
    member_family: str,
    required_transverse_area_mm2_per_m: float,
    selected_bar_diameter_mm: float,
    transverse_leg_count: int,
    cross_tie_count: int,
    bar_mark: str,
    zone_id: str,
    zone_type: str,
    zone_start_mm: float,
    zone_end_mm: float,
    member_length_mm: float,
    section_width_mm: float,
    section_depth_mm: float,
    nominal_cover_mm: float,
    method_evidence: dict[str, Any],
) -> dict[str, Any]:
    """Select source-method-bound column ties or beam shear links for one zone.

    Required transverse steel per metre is supplied by the independently reviewed
    design result. Selected link diameter changes the computed centre spacing and
    station count. All diameter, spacing and maximum-density limits come from the
    verified code-method pack. This is a proposal, not native mutation.
    """
    family = str(member_family).strip().casefold()
    if family not in {"column", "beam"}:
        raise ReinforcementSelectionError("Transverse reinforcement supports only column or beam method families.")
    evidence, limits = _method_evidence(
        method_evidence,
        family,
        {
            "minimum_transverse_bar_diameter_mm": "mm",
            "maximum_transverse_bar_diameter_mm": "mm",
            "minimum_link_spacing_mm": "mm",
            "maximum_link_spacing_mm": "mm",
            "maximum_transverse_steel_area_mm2_per_m": "mm2/m",
        },
    )
    required_area = _positive(required_transverse_area_mm2_per_m, "required_transverse_area_mm2_per_m")
    diameter = _positive(selected_bar_diameter_mm, "selected_bar_diameter_mm")
    width = _positive(section_width_mm, "section_width_mm")
    depth = _positive(section_depth_mm, "section_depth_mm")
    cover = _positive(nominal_cover_mm, "nominal_cover_mm")
    member_length = _positive(member_length_mm, "member_length_mm")
    start = _non_negative(zone_start_mm, "zone_start_mm")
    end = _positive(zone_end_mm, "zone_end_mm")
    mark = str(bar_mark).strip()
    zone = str(zone_id).strip()
    zone_kind = str(zone_type).strip()
    if not mark or not zone or not zone_kind:
        raise ReinforcementSelectionError("Transverse reinforcement requires a bar mark, zone ID and zone type.")
    if isinstance(transverse_leg_count, bool) or not isinstance(transverse_leg_count, int) or transverse_leg_count < 2:
        raise ReinforcementSelectionError("transverse_leg_count must be a whole number of at least two.")
    if isinstance(cross_tie_count, bool) or not isinstance(cross_tie_count, int) or cross_tie_count < 0:
        raise ReinforcementSelectionError("cross_tie_count must be a non-negative whole number.")
    if family == "beam" and cross_tie_count:
        raise ReinforcementSelectionError("Beam shear-link selector does not permit column cross-ties.")
    if family == "column" and cross_tie_count:
        raise ReinforcementSelectionError(
            "Column cross-tie paths and hook detailing are not yet implemented; do not issue a partial cage proposal."
        )
    if end <= start or end > member_length + 1e-6:
        raise ReinforcementSelectionError("Transverse reinforcement zone must have a positive extent inside the member length.")

    min_diameter = _positive(
        limits["minimum_transverse_bar_diameter_mm"],
        "minimum_transverse_bar_diameter_mm",
    )
    max_diameter = _positive(
        limits["maximum_transverse_bar_diameter_mm"],
        "maximum_transverse_bar_diameter_mm",
    )
    min_spacing = _positive(limits["minimum_link_spacing_mm"], "minimum_link_spacing_mm")
    max_spacing = _positive(limits["maximum_link_spacing_mm"], "maximum_link_spacing_mm")
    maximum_density = _positive(
        limits["maximum_transverse_steel_area_mm2_per_m"],
        "maximum_transverse_steel_area_mm2_per_m",
    )
    if min_diameter > max_diameter or min_spacing > max_spacing:
        raise ReinforcementSelectionError("Verified transverse detailing limits are internally inconsistent.")
    if diameter < min_diameter or diameter > max_diameter:
        raise ReinforcementSelectionError("Selected link/tie diameter is outside the verified method-pack range.")
    if required_area > maximum_density:
        raise ReinforcementSelectionError("Required transverse steel density exceeds the verified method-pack maximum.")

    core_width = width - 2.0 * (cover + diameter / 2.0)
    core_depth = depth - 2.0 * (cover + diameter / 2.0)
    if core_width <= 0 or core_depth <= 0:
        raise ReinforcementSelectionError("Selected link diameter and cover leave no positive closed-link core.")
    bar_area = bar_area_mm2(diameter)
    theoretical_spacing = 1000.0 * transverse_leg_count * bar_area / required_area
    target_spacing = min(theoretical_spacing, max_spacing)
    if target_spacing < min_spacing - 1e-9:
        raise ReinforcementSelectionError(
            "Selected link diameter requires spacing below the verified minimum; use a revised independently reviewed design."
        )
    interval_count = max(1, int(math.ceil((end - start) / target_spacing)))
    actual_spacing = (end - start) / interval_count
    if actual_spacing < min_spacing - 1e-9 or actual_spacing > max_spacing + 1e-9:
        raise ReinforcementSelectionError("No discrete tie/link station layout satisfies the verified spacing limits.")
    provided_area = transverse_leg_count * bar_area * 1000.0 / actual_spacing
    if provided_area + 1e-6 < required_area:
        raise ReinforcementSelectionError("Selected tie/link diameter and spacing provide less transverse steel than required.")
    if provided_area - maximum_density > 1e-6:
        raise ReinforcementSelectionError("Selected tie/link arrangement exceeds the method-pack maximum transverse steel density.")

    half_width = core_width / 2.0
    half_depth = core_depth / 2.0
    path = [
        {"x_mm": _round_result(-half_width), "y_mm": _round_result(-half_depth)},
        {"x_mm": _round_result(half_width), "y_mm": _round_result(-half_depth)},
        {"x_mm": _round_result(half_width), "y_mm": _round_result(half_depth)},
        {"x_mm": _round_result(-half_width), "y_mm": _round_result(half_depth)},
        {"x_mm": _round_result(-half_width), "y_mm": _round_result(-half_depth)},
    ]
    stations = [
        _round_result(start + index * actual_spacing)
        for index in range(interval_count + 1)
    ]
    output_group = {
        "bar_mark": mark,
        "bar_diameter_mm": _round_result(diameter),
        "spacing_mm": _round_result(actual_spacing),
        "quantity": len(stations),
        "link_type": "column_tie" if family == "column" else "shear_link",
        "zone": zone,
        "tie_shape": "rectangular_closed",
        "transverse_leg_count": transverse_leg_count,
        "cross_tie_count": cross_tie_count,
        "zone_start_mm": _round_result(start),
        "zone_end_mm": _round_result(end),
        "tie_centerline_path_mm": path,
    }
    return {
        "proposal_status": "selection_proposal",
        "reinforcement_form": "transverse_link_or_tie_zone",
        "member_family": family,
        "bar_mark": mark,
        "zone_id": zone,
        "zone_type": zone_kind,
        "bar_diameter_mm": _round_result(diameter),
        "bar_area_mm2": _round_result(bar_area),
        "transverse_leg_count": transverse_leg_count,
        "cross_tie_count": cross_tie_count,
        "required_transverse_area_mm2_per_m": _round_result(required_area),
        "provided_transverse_area_mm2_per_m": _round_result(provided_area),
        "zone_start_mm": _round_result(start),
        "zone_end_mm": _round_result(end),
        "station_positions_mm": stations,
        "spacing_mm": _round_result(actual_spacing),
        "tie_centerline_path_mm": path,
        "result_link_group": output_group,
        "method_evidence": evidence,
        "native_mutation_permitted": False,
        "independent_engineer_review_required": True,
    }


def select_beam_longitudinal_reinforcement(
    *,
    required_area_mm2: float,
    selected_bar_diameter_mm: float,
    face: str,
    zone_type: str,
    zone_id: str,
    bar_mark: str,
    zone_start_mm: float,
    zone_end_mm: float,
    member_length_mm: float,
    section_width_mm: float,
    section_depth_mm: float,
    nominal_cover_mm: float,
    link_diameter_mm: float,
    method_evidence: dict[str, Any],
) -> dict[str, Any]:
    """Select a single-layer top/bottom beam bar group for one reviewed moment zone.

    Sagging span groups are bottom-face groups; hogging support and cantilever
    support groups are top-face groups. All spacing, cover and steel-area limits
    are supplied by the exact verified beam method pack. Multi-layer congestion
    is rejected rather than approximated.
    """
    evidence, limits = _method_evidence(
        method_evidence,
        "beam",
        {
            "minimum_clear_spacing_mm": "mm",
            "maximum_bar_spacing_across_beam_mm": "mm",
            "minimum_longitudinal_bar_count": "count",
            "maximum_longitudinal_steel_area_mm2": "mm2",
            "minimum_longitudinal_bar_diameter_mm": "mm",
            "maximum_longitudinal_bar_diameter_mm": "mm",
            "minimum_nominal_cover_mm": "mm",
        },
    )
    required = _positive(required_area_mm2, "required_area_mm2")
    diameter = _positive(selected_bar_diameter_mm, "selected_bar_diameter_mm")
    width = _positive(section_width_mm, "section_width_mm")
    depth = _positive(section_depth_mm, "section_depth_mm")
    cover = _positive(nominal_cover_mm, "nominal_cover_mm")
    link_diameter = _positive(link_diameter_mm, "link_diameter_mm")
    member_length = _positive(member_length_mm, "member_length_mm")
    start = _non_negative(zone_start_mm, "zone_start_mm")
    end = _positive(zone_end_mm, "zone_end_mm")
    face_value = str(face).strip().casefold()
    zone_value = str(zone_type).strip().casefold()
    bar_mark_value = str(bar_mark).strip()
    if not bar_mark_value:
        raise ReinforcementSelectionError("Beam reinforcement bar_mark must be explicit and non-empty.")
    if not str(zone_id).strip():
        raise ReinforcementSelectionError("Beam reinforcement zone_id must be explicit and non-empty.")
    if face_value not in {"top", "bottom"}:
        raise ReinforcementSelectionError("Beam longitudinal group face must be top or bottom.")
    if zone_value not in {"hogging_support", "sagging_span", "cantilever_support", "other"}:
        raise ReinforcementSelectionError("Unsupported beam reinforcement zone type.")
    if zone_value in {"hogging_support", "cantilever_support"} and face_value != "top":
        raise ReinforcementSelectionError("Hogging and cantilever support reinforcement must be assigned to the top face.")
    if zone_value == "sagging_span" and face_value != "bottom":
        raise ReinforcementSelectionError("Sagging span reinforcement must be assigned to the bottom face.")
    if end <= start or end > member_length + 1e-6:
        raise ReinforcementSelectionError("Beam reinforcement zone must have a positive extent inside the member length.")

    minimum_clear = _positive(limits["minimum_clear_spacing_mm"], "minimum_clear_spacing_mm")
    maximum_spacing = _positive(
        limits["maximum_bar_spacing_across_beam_mm"],
        "maximum_bar_spacing_across_beam_mm",
    )
    minimum_count_raw = limits["minimum_longitudinal_bar_count"]
    if (
        isinstance(minimum_count_raw, bool)
        or not isinstance(minimum_count_raw, (int, float))
        or not float(minimum_count_raw).is_integer()
        or minimum_count_raw < 2
    ):
        raise ReinforcementSelectionError("Verified beam method must provide a whole-number minimum bar count of at least two.")
    minimum_count = int(minimum_count_raw)
    maximum_area = _positive(
        limits["maximum_longitudinal_steel_area_mm2"],
        "maximum_longitudinal_steel_area_mm2",
    )
    minimum_diameter = _positive(
        limits["minimum_longitudinal_bar_diameter_mm"],
        "minimum_longitudinal_bar_diameter_mm",
    )
    maximum_diameter = _positive(
        limits["maximum_longitudinal_bar_diameter_mm"],
        "maximum_longitudinal_bar_diameter_mm",
    )
    minimum_cover = _positive(
        limits["minimum_nominal_cover_mm"],
        "minimum_nominal_cover_mm",
    )
    if minimum_diameter > maximum_diameter:
        raise ReinforcementSelectionError("Method-pack minimum bar diameter exceeds its maximum.")
    if diameter < minimum_diameter or diameter > maximum_diameter:
        raise ReinforcementSelectionError("Selected bar diameter is outside the verified beam method-pack range.")
    if cover < minimum_cover:
        raise ReinforcementSelectionError("Selected nominal cover is below the verified beam method-pack minimum.")
    if required > maximum_area:
        raise ReinforcementSelectionError("Required beam steel area exceeds the method-pack maximum permitted area.")

    core_width = width - 2.0 * (cover + link_diameter + diameter / 2.0)
    if core_width <= 0:
        raise ReinforcementSelectionError("Selected bars, link diameter and cover leave no positive beam bar row width.")
    bar_area = bar_area_mm2(diameter)
    required_count = max(minimum_count, int(math.ceil(required / bar_area)))
    if required_count < 2:
        required_count = 2

    def clear_spacing(count: int) -> float:
        if count <= 1:
            return float("inf")
        return core_width / (count - 1) - diameter

    def centre_spacing(count: int) -> float:
        if count <= 1:
            return 0.0
        return core_width / (count - 1)

    count = required_count
    while clear_spacing(count) < minimum_clear - 1e-9:
        raise ReinforcementSelectionError(
            "Selected beam bar diameter and required area cannot fit in one layer while preserving verified clear spacing; "
            "a separately reviewed multi-layer layout is required."
        )
    while centre_spacing(count) > maximum_spacing + 1e-9:
        count += 1
        if count > 100:
            raise ReinforcementSelectionError("Beam bar spacing cannot be satisfied within a 100-bar single-layer limit.")
        if clear_spacing(count) < minimum_clear - 1e-9:
            raise ReinforcementSelectionError("Maximum spacing and minimum clear spacing cannot both be satisfied in one beam bar layer.")

    provided_area = count * bar_area
    if provided_area + 1e-6 < required:
        raise ReinforcementSelectionError("Selected beam bar group provides less steel than the required area.")
    if provided_area - maximum_area > 1e-6:
        raise ReinforcementSelectionError("Selected beam bar group exceeds the method-pack maximum steel area.")

    spacing = centre_spacing(count)
    first_x = -width / 2.0 + cover + link_diameter + diameter / 2.0
    section_y = (
        depth / 2.0 - cover - link_diameter - diameter / 2.0
        if face_value == "top"
        else -depth / 2.0 + cover + link_diameter + diameter / 2.0
    )
    positions = [
        {
            "x_mm": _round_result(first_x + index * spacing),
            "y_mm": _round_result(section_y),
        }
        for index in range(count)
    ]
    bar_group = {
        "face": face_value,
        "direction": "longitudinal",
        "bar_mark": bar_mark_value,
        "bar_diameter_mm": _round_result(diameter),
        "spacing_mm": _round_result(spacing),
        "quantity": count,
        "zone": str(zone_id).strip(),
        "zone_type": zone_value,
        "bar_positions_mm": positions,
    }
    return {
        "proposal_status": "selection_proposal",
        "reinforcement_form": "beam_longitudinal_single_layer",
        "zone_id": str(zone_id).strip(),
        "zone_type": zone_value,
        "face": face_value,
        "member_zone_start_mm": _round_result(start),
        "member_zone_end_mm": _round_result(end),
        "section_width_mm": _round_result(width),
        "section_depth_mm": _round_result(depth),
        "nominal_cover_mm": _round_result(cover),
        "link_diameter_mm": _round_result(link_diameter),
        "bar_diameter_mm": _round_result(diameter),
        "bar_area_mm2": _round_result(bar_area),
        "bar_quantity": count,
        "bar_positions_mm": positions,
        "reinforcement_bar_group": bar_group,
        "centre_spacing_across_beam_mm": _round_result(spacing),
        "clear_spacing_across_beam_mm": _round_result(clear_spacing(count)),
        "required_area_mm2": _round_result(required),
        "provided_area_mm2": _round_result(provided_area),
        "method_evidence": evidence,
        "native_mutation_permitted": False,
        "independent_engineer_review_required": True,
    }


def select_distributed_reinforcement(
    *,
    member_family: str,
    required_area_mm2_per_m: float,
    selected_bar_diameter_mm: float,
    zone_width_mm: float,
    edge_offset_mm: float,
    method_evidence: dict[str, Any],
) -> dict[str, Any]:
    """Select a bar count and c/c spacing for a single distributed reinforcement zone.

    The minimum/maximum spacing and permitted steel-area envelope are read only
    from the independently reviewed method evidence. No universal spacing value
    or default diameter is assumed.
    """
    evidence, limits = _method_evidence(
        method_evidence,
        member_family,
        {
            "minimum_bar_spacing_mm": "mm",
            "maximum_bar_spacing_mm": "mm",
            "maximum_steel_area_mm2_per_m": "mm2/m",
        },
    )
    required = _positive(required_area_mm2_per_m, "required_area_mm2_per_m")
    diameter = _positive(selected_bar_diameter_mm, "selected_bar_diameter_mm")
    width = _positive(zone_width_mm, "zone_width_mm")
    offset = _non_negative(edge_offset_mm, "edge_offset_mm")
    minimum_spacing = _positive(limits["minimum_bar_spacing_mm"], "minimum_bar_spacing_mm")
    maximum_spacing = _positive(limits["maximum_bar_spacing_mm"], "maximum_bar_spacing_mm")
    maximum_area = _positive(
        limits["maximum_steel_area_mm2_per_m"],
        "maximum_steel_area_mm2_per_m",
    )
    if minimum_spacing > maximum_spacing:
        raise ReinforcementSelectionError("Method minimum spacing exceeds its maximum spacing.")
    if required > maximum_area:
        raise ReinforcementSelectionError("Required steel area exceeds the method-pack maximum permitted area.")
    usable_width = width - 2.0 * offset
    if usable_width <= 0:
        raise ReinforcementSelectionError("Edge offsets consume the complete reinforcement zone width.")

    area_each = bar_area_mm2(diameter)
    ideal_spacing = 1000.0 * area_each / required
    target_spacing = min(ideal_spacing, maximum_spacing)
    if target_spacing < minimum_spacing - 1e-9:
        raise ReinforcementSelectionError(
            "Selected bar diameter cannot provide the required steel area without violating minimum spacing; "
            "select a smaller diameter or obtain a revised reviewed design."
        )
    intervals = max(1, int(math.ceil(usable_width / target_spacing)))
    actual_spacing = usable_width / intervals
    provided_area = area_each * 1000.0 / actual_spacing
    if actual_spacing < minimum_spacing - 1e-9 or actual_spacing > maximum_spacing + 1e-9:
        raise ReinforcementSelectionError("No whole-bar layout fits the zone and the verified spacing limits.")
    if provided_area + 1e-6 < required:
        raise ReinforcementSelectionError("Selected bar arrangement provides less steel than the required area.")
    if provided_area - maximum_area > 1e-6:
        raise ReinforcementSelectionError("Selected bar arrangement exceeds the method-pack maximum steel area.")

    return {
        "proposal_status": "selection_proposal",
        "reinforcement_form": "distributed_layer",
        "bar_diameter_mm": diameter,
        "bar_area_mm2": _round_result(area_each),
        "bar_quantity": intervals + 1,
        "spacing_mm": _round_result(actual_spacing),
        "spacing_basis": "centre_to_centre",
        "usable_zone_width_mm": _round_result(usable_width),
        "required_area_mm2_per_m": _round_result(required),
        "provided_area_mm2_per_m": _round_result(provided_area),
        "method_evidence": evidence,
        "native_mutation_permitted": False,
        "independent_engineer_review_required": True,
    }


def _column_positions(
    section_width_mm: float,
    section_depth_mm: float,
    x_intervals: int,
    y_intervals: int,
) -> list[dict[str, float]]:
    half_x = section_width_mm / 2.0
    half_y = section_depth_mm / 2.0
    core_x = half_x
    core_y = half_y
    points: list[tuple[float, float]] = []

    for index in range(x_intervals + 1):
        x = -core_x + 2.0 * core_x * index / x_intervals
        points.append((x, -core_y))
        points.append((x, core_y))
    for index in range(1, y_intervals):
        y = -core_y + 2.0 * core_y * index / y_intervals
        points.append((-core_x, y))
        points.append((core_x, y))

    unique: list[tuple[float, float]] = []
    for point in points:
        if not any(
            abs(point[0] - existing[0]) < 1e-8 and abs(point[1] - existing[1]) < 1e-8
            for existing in unique
        ):
            unique.append(point)
    return [{"x_mm": _round_result(x), "y_mm": _round_result(y)} for x, y in unique]


def select_column_perimeter_reinforcement(
    *,
    required_area_mm2: float,
    selected_bar_diameter_mm: float,
    section_width_mm: float,
    section_depth_mm: float,
    nominal_cover_mm: float,
    tie_diameter_mm: float,
    method_evidence: dict[str, Any],
) -> dict[str, Any]:
    """Choose a symmetric rectangular column perimeter cage for a selected diameter.

    The verified method pack supplies the minimum bar count, maximum longitudinal
    bar spacing, minimum clear spacing and maximum permitted total steel area.
    Geometry is calculated by Next3D; code resistance and tie-zone design are not.
    """
    evidence, limits = _method_evidence(
        method_evidence,
        "column",
        {
            "minimum_clear_spacing_mm": "mm",
            "maximum_longitudinal_bar_spacing_mm": "mm",
            "minimum_longitudinal_bar_count": "count",
            "maximum_longitudinal_steel_area_mm2": "mm2",
        },
    )
    required = _positive(required_area_mm2, "required_area_mm2")
    diameter = _positive(selected_bar_diameter_mm, "selected_bar_diameter_mm")
    width = _positive(section_width_mm, "section_width_mm")
    depth = _positive(section_depth_mm, "section_depth_mm")
    cover = _positive(nominal_cover_mm, "nominal_cover_mm")
    tie_diameter = _positive(tie_diameter_mm, "tie_diameter_mm")
    minimum_clear = _positive(
        limits["minimum_clear_spacing_mm"],
        "minimum_clear_spacing_mm",
    )
    maximum_spacing = _positive(
        limits["maximum_longitudinal_bar_spacing_mm"],
        "maximum_longitudinal_bar_spacing_mm",
    )
    maximum_area = _positive(
        limits["maximum_longitudinal_steel_area_mm2"],
        "maximum_longitudinal_steel_area_mm2",
    )
    minimum_count_raw = limits["minimum_longitudinal_bar_count"]
    if (
        isinstance(minimum_count_raw, bool)
        or not isinstance(minimum_count_raw, (int, float))
        or not float(minimum_count_raw).is_integer()
        or minimum_count_raw < 4
    ):
        raise ReinforcementSelectionError(
            "Verified method evidence must provide a whole-number minimum longitudinal bar count of at least four for a rectangular cage."
        )
    minimum_count = int(minimum_count_raw)
    if required > maximum_area:
        raise ReinforcementSelectionError("Required column steel area exceeds the method-pack maximum permitted area.")

    core_width = width - 2.0 * (cover + tie_diameter + diameter / 2.0)
    core_depth = depth - 2.0 * (cover + tie_diameter + diameter / 2.0)
    if core_width <= 0 or core_depth <= 0:
        raise ReinforcementSelectionError("Selected bars, cover and ties leave no positive longitudinal-bar core.")

    area_each = bar_area_mm2(diameter)
    required_count = max(minimum_count, int(math.ceil(required / area_each)))
    # The perimeter scheme includes both horizontal faces and both vertical faces.
    required_count += required_count % 2

    x_intervals = max(1, int(math.ceil(core_width / maximum_spacing)))
    y_intervals = max(1, int(math.ceil(core_depth / maximum_spacing)))

    def clear_x(intervals: int) -> float:
        return core_width / intervals - diameter

    def clear_y(intervals: int) -> float:
        return core_depth / intervals - diameter

    while 2 * (x_intervals + y_intervals) < required_count:
        options = []
        if clear_x(x_intervals + 1) >= minimum_clear - 1e-9:
            options.append((core_width / x_intervals, "x"))
        if clear_y(y_intervals + 1) >= minimum_clear - 1e-9:
            options.append((core_depth / y_intervals, "y"))
        if not options:
            raise ReinforcementSelectionError(
                "Selected diameter cannot achieve the required column steel area within the verified minimum clear spacing."
            )
        axis = max(options)[1]
        if axis == "x":
            x_intervals += 1
        else:
            y_intervals += 1

    clear_x_actual = clear_x(x_intervals)
    clear_y_actual = clear_y(y_intervals)
    spacing_x = core_width / x_intervals
    spacing_y = core_depth / y_intervals
    if clear_x_actual < minimum_clear - 1e-9 or clear_y_actual < minimum_clear - 1e-9:
        raise ReinforcementSelectionError("Column perimeter bars violate the verified minimum clear spacing.")

    positions = _column_positions(core_width, core_depth, x_intervals, y_intervals)
    count = len(positions)
    provided_area = count * area_each
    if provided_area + 1e-6 < required:
        raise ReinforcementSelectionError("Selected column cage provides less steel than the required area.")
    if provided_area - maximum_area > 1e-6:
        raise ReinforcementSelectionError("Selected column cage exceeds the method-pack maximum steel area.")

    for index, first in enumerate(positions):
        for second in positions[index + 1:]:
            distance = math.hypot(
                first["x_mm"] - second["x_mm"],
                first["y_mm"] - second["y_mm"],
            )
            if distance - diameter < minimum_clear - 1e-6:
                raise ReinforcementSelectionError("Column cage violates minimum clear spacing between adjacent bars.")

    return {
        "proposal_status": "selection_proposal",
        "reinforcement_form": "rectangular_perimeter_cage",
        "section_width_mm": width,
        "section_depth_mm": depth,
        "nominal_cover_mm": cover,
        "tie_diameter_mm": tie_diameter,
        "bar_diameter_mm": diameter,
        "bar_area_mm2": _round_result(area_each),
        "bar_quantity": count,
        "required_area_mm2": _round_result(required),
        "provided_area_mm2": _round_result(provided_area),
        "steel_ratio_percent": _round_result(100.0 * provided_area / (width * depth)),
        "bar_positions_mm": positions,
        "centre_spacing_x_mm": _round_result(spacing_x),
        "centre_spacing_y_mm": _round_result(spacing_y),
        "minimum_clear_spacing_mm": _round_result(minimum_clear),
        "method_evidence": evidence,
        "native_mutation_permitted": False,
        "independent_engineer_review_required": True,
    }
