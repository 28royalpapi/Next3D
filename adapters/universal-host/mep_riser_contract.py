"""Geometry/provenance contract for vertical multi-storey MEP riser proposals.

This validates only the continuity and location of an explicitly proposed
vertical riser through the supplied building level stack. It does not size
services, select systems, calculate flow/current/pressure, design supports or
sleeves, perform clash detection, or establish code compliance.
"""
from __future__ import annotations

import math
from typing import Any, Mapping, Sequence


class MEPRiserError(ValueError):
    """A proposed inter-storey MEP riser is incomplete or inconsistent."""


SUPPORTED_SERVICES = {"electrical", "mechanical", "plumbing"}
_REQUIRED_KEYS = {
    "route_id", "service", "system_id", "shaft_id",
    "from_level_id", "to_level_id", "start_point_mm", "end_point_mm",
    "source_reference",
}


def _finite_number(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise MEPRiserError(f"{label} must be a finite number.")
    result = float(value)
    if not math.isfinite(result):
        raise MEPRiserError(f"{label} must be a finite number.")
    return result


def _point(value: Any, label: str) -> tuple[float, float, float]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise MEPRiserError(f"{label} must contain exactly [x, y, z] millimetre coordinates.")
    return tuple(_finite_number(item, f"{label}[{index}]") for index, item in enumerate(value))


def _inside_plate(point: tuple[float, float, float], plate: Mapping[str, Any], label: str, tolerance: float) -> None:
    x = _finite_number(plate.get("x_mm", 0), label + ".x_mm")
    y = _finite_number(plate.get("y_mm", 0), label + ".y_mm")
    width = _finite_number(plate.get("width_mm"), label + ".width_mm")
    depth = _finite_number(plate.get("depth_mm"), label + ".depth_mm")
    if width <= 0 or depth <= 0:
        raise MEPRiserError(f"{label} must have positive width and depth.")
    px, py, _ = point
    if not (x - tolerance <= px <= x + width + tolerance and
            y - tolerance <= py <= y + depth + tolerance):
        raise MEPRiserError(f"Riser shaft point lies outside {label}.")


def validate_mep_riser_routes(
    building_stack: Mapping[str, Any],
    riser_routes: Sequence[Mapping[str, Any]],
    *,
    tolerance_mm: float = 5.0,
) -> dict[str, Any]:
    """Validate explicit vertical riser geometry between identified storeys.

    Coordinates are global building coordinates, not floor-local drawing
    coordinates. Each route must start/end at the finished-floor datums of
    two different levels, remain vertically aligned, and lie inside both
    referenced floor plates. This is a geometry contract, not a services design.
    """
    if not isinstance(building_stack, Mapping) or building_stack.get("schema_version") != "1.0.0":
        raise MEPRiserError("A validated building stack with schema_version 1.0.0 is required.")
    levels = building_stack.get("levels")
    if not isinstance(levels, list) or not levels:
        raise MEPRiserError("The building stack must contain at least one level.")
    tolerance = _finite_number(tolerance_mm, "tolerance_mm")
    if tolerance < 0 or tolerance > 50:
        raise MEPRiserError("tolerance_mm must be between 0 and 50 mm.")
    if not isinstance(riser_routes, Sequence) or isinstance(riser_routes, (str, bytes)):
        raise MEPRiserError("riser_routes must be a sequence.")
    if len(riser_routes) > 1000:
        raise MEPRiserError("At most 1000 riser routes may be validated at once.")

    by_id: dict[str, tuple[int, Mapping[str, Any]]] = {}
    for index, level in enumerate(levels):
        if not isinstance(level, Mapping):
            raise MEPRiserError(f"building_stack.levels[{index}] must be an object.")
        level_id = str(level.get("level_id", "")).strip()
        if not level_id or level_id in by_id:
            raise MEPRiserError("Building level IDs must be unique and non-empty.")
        by_id[level_id] = (index, level)

    seen_routes: set[str] = set()
    normalized: list[dict[str, Any]] = []
    for index, route in enumerate(riser_routes):
        label = f"riser_routes[{index}]"
        if not isinstance(route, Mapping):
            raise MEPRiserError(f"{label} must be an object.")
        missing = sorted(_REQUIRED_KEYS - set(route))
        extra = sorted(set(route) - _REQUIRED_KEYS)
        if missing or extra:
            details = []
            if missing:
                details.append("missing " + ", ".join(missing))
            if extra:
                details.append("unexpected " + ", ".join(extra))
            raise MEPRiserError(label + " has " + "; ".join(details) + ".")

        route_id = str(route["route_id"]).strip()
        service = str(route["service"]).strip().casefold()
        system_id = str(route["system_id"]).strip()
        shaft_id = str(route["shaft_id"]).strip()
        source_reference = str(route["source_reference"]).strip()
        if not route_id or route_id in seen_routes:
            raise MEPRiserError("Riser route IDs must be unique and non-empty.")
        seen_routes.add(route_id)
        if service not in SUPPORTED_SERVICES:
            raise MEPRiserError(f"{label}.service must be electrical, mechanical or plumbing.")
        if not system_id or not shaft_id or not source_reference:
            raise MEPRiserError(f"{label} requires system_id, shaft_id and source_reference.")

        from_id = str(route["from_level_id"]).strip()
        to_id = str(route["to_level_id"]).strip()
        if from_id not in by_id or to_id not in by_id:
            raise MEPRiserError(f"{label} references a level absent from the building stack.")
        from_index, from_level = by_id[from_id]
        to_index, to_level = by_id[to_id]
        if to_index <= from_index:
            raise MEPRiserError(f"{label} must run from a lower level to a higher level.")

        start = _point(route["start_point_mm"], label + ".start_point_mm")
        end = _point(route["end_point_mm"], label + ".end_point_mm")
        from_z = _finite_number(from_level.get("finished_floor_elevation_mm"), from_id + ".finished_floor_elevation_mm")
        to_z = _finite_number(to_level.get("finished_floor_elevation_mm"), to_id + ".finished_floor_elevation_mm")
        if abs(start[2] - from_z) > tolerance:
            raise MEPRiserError(f"{label} start Z does not match the '{from_id}' finished-floor datum.")
        if abs(end[2] - to_z) > tolerance:
            raise MEPRiserError(f"{label} end Z does not match the '{to_id}' finished-floor datum.")
        if end[2] - start[2] <= tolerance:
            raise MEPRiserError(f"{label} must have a positive vertical rise.")
        if math.hypot(end[0] - start[0], end[1] - start[1]) > tolerance:
            raise MEPRiserError(f"{label} is not vertically aligned within the stated tolerance.")

        from_plate = from_level.get("floor_plate")
        to_plate = to_level.get("floor_plate")
        if not isinstance(from_plate, Mapping) or not isinstance(to_plate, Mapping):
            raise MEPRiserError(f"{label} references a level without a floor plate.")
        _inside_plate(start, from_plate, from_id + ".floor_plate", tolerance)
        _inside_plate(end, to_plate, to_id + ".floor_plate", tolerance)

        normalized.append({
            "route_id": route_id,
            "service": service,
            "system_id": system_id,
            "shaft_id": shaft_id,
            "from_level_id": from_id,
            "to_level_id": to_id,
            "start_point_mm": list(start),
            "end_point_mm": list(end),
            "vertical_rise_mm": round(end[2] - start[2], 3),
            "source_reference": source_reference,
            "geometry_status": "vertical_alignment_and_level_datums_verified",
            "engineering_design_status": "not_performed",
            "clash_status": "not_performed",
            "native_host_status": "not_executed",
        })

    return {
        "schema_version": "1.0.0",
        "status": "geometry_continuity_verified" if normalized else "no_risers_submitted",
        "coordinate_space": "global_building_mm",
        "tolerance_mm": tolerance,
        "route_count": len(normalized),
        "routes": normalized,
        "engineering_design_performed": False,
        "clash_detection_performed": False,
        "native_host_execution_performed": False,
        "construction_approved": False,
    }
