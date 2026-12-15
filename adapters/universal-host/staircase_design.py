"""Architecture-first staircase catalogue and preliminary geometry.

The user chooses the staircase family and preferred location. This module
derives a repeatable geometric envelope and flight schedule from storey
height. It does not certify code compliance: local riser, going, headroom,
width, landing, guarding and escape requirements remain a separate review.
"""
from __future__ import annotations
import math
from typing import Any, Mapping

STAIRCASE_CATALOG = {
    "straight": {
        "label": "Straight flight",
        "description": "One uninterrupted flight; simplest plan footprint, but it needs the longest run.",
        "best_for": ["narrow side zone", "long rectangular stair bay", "simple circulation"],
    },
    "l": {
        "label": "Quarter-turn L staircase",
        "description": "Two flights turn 90 degrees around a landing; useful beside a corner or party wall.",
        "best_for": ["corner stair core", "side/rear location", "compact turn"],
    },
    "u": {
        "label": "Half-turn U staircase",
        "description": "Two parallel flights return 180 degrees around a landing; a compact common-house solution.",
        "best_for": ["central stair core", "duplex and two-storey homes", "stacked upper-floor opening"],
    },
    "spiral": {
        "label": "Spiral staircase",
        "description": "Wedge treads wrap around a central column; compact, but access and egress need careful review.",
        "best_for": ["secondary access", "tight floor area", "feature stair where permitted"],
    },
}
DEFAULT_CRITERIA = {
    "max_riser_mm": 180.0, "min_going_mm": 250.0,
    "preferred_blondel_mm": 630.0, "minimum_landing_depth_mm": 1000.0,
    "central_gap_mm": 150.0, "central_column_diameter_mm": 150.0,
}


class StaircaseDesignError(ValueError):
    pass


def staircase_catalog() -> list[dict[str, Any]]:
    return [{"id": key, **value} for key, value in STAIRCASE_CATALOG.items()]


def _number(value: Any, field: str, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise StaircaseDesignError(f"{field} must be a finite number in millimetres.")
    result = float(value)
    if not math.isfinite(result) or result < minimum or result > maximum:
        raise StaircaseDesignError(f"{field} must be between {minimum:g} and {maximum:g} mm.")
    return result


def _flight(count: int, going: float, width: float, name: str,
            start: tuple[float, float], direction: str) -> dict[str, Any]:
    return {
        "id": name, "riser_count": count, "going_mm": going,
        "run_mm": max(0, count - 1) * going, "clear_width_mm": width,
        "start_mm": [start[0], start[1]], "direction": direction,
    }


def derive_staircase_geometry(
    *, storey_height_mm: float, shape: str, clear_width_mm: float = 1000.0,
    location: Mapping[str, Any], orientation: str = "left",
    max_riser_mm: float | None = None, min_going_mm: float | None = None,
    landing_depth_mm: float | None = None, central_gap_mm: float | None = None,
    central_column_diameter_mm: float | None = None,
    jurisdiction: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Derive a proposed stairwell envelope, flights and slab opening in mm."""
    shape = str(shape).casefold().strip()
    if shape not in STAIRCASE_CATALOG:
        raise StaircaseDesignError("Choose straight, L, U or spiral staircase.")
    if orientation not in {"left", "right"}:
        raise StaircaseDesignError("orientation must be 'left' or 'right'.")
    height = _number(storey_height_mm, "storey_height_mm", 2000, 20000)
    width = _number(clear_width_mm, "clear_width_mm", 800, 3000)
    max_riser = _number(max_riser_mm if max_riser_mm is not None else DEFAULT_CRITERIA["max_riser_mm"], "max_riser_mm", 100, 220)
    min_going = _number(min_going_mm if min_going_mm is not None else DEFAULT_CRITERIA["min_going_mm"], "min_going_mm", 200, 400)
    landing = _number(landing_depth_mm if landing_depth_mm is not None else max(width, 1000.0), "landing_depth_mm", width, 5000)
    gap = _number(central_gap_mm if central_gap_mm is not None else 150.0, "central_gap_mm", 0, 1000)
    column = _number(central_column_diameter_mm if central_column_diameter_mm is not None else 150.0, "central_column_diameter_mm", 50, 500)
    risers = int(math.ceil(height / max_riser))
    if risers < 2 or risers > 120:
        raise StaircaseDesignError("The storey height produces an unsupported riser count.")
    riser = height / risers
    going = max(min_going, 630.0 - 2.0 * riser)
    comfort = 2.0 * riser + going
    x = _number(location.get("x_mm"), "location.x_mm", 0, 100000)
    y = _number(location.get("y_mm"), "location.y_mm", 0, 100000)
    first_count = int(math.ceil(risers / 2))
    second_count = risers - first_count
    flights: list[dict[str, Any]] = []
    landings: list[dict[str, Any]] = []

    if shape == "straight":
        run = max(0, risers - 1) * going
        fw, fd = width, run + landing
        flights.append(_flight(risers, going, width, "flight-1", (x, y), "north"))
        landings.append({"id": "top-landing", "width_mm": width, "depth_mm": landing, "origin_mm": [x, y + run]})
    elif shape == "l":
        run_a = max(0, first_count - 1) * going
        run_b = max(0, second_count - 1) * going
        fw, fd = width + landing, max(run_a, landing + run_b)
        flights.append(_flight(first_count, going, width, "flight-1", (x, y), "north"))
        sx = x + width if orientation == "right" else x
        sy = y + landing
        flights.append(_flight(second_count, going, width, "flight-2", (sx, sy), "east" if orientation == "right" else "west"))
        landings.append({"id": "quarter-landing", "width_mm": landing, "depth_mm": landing, "origin_mm": [sx, y]})
    elif shape == "u":
        run_a = max(0, first_count - 1) * going
        run_b = max(0, second_count - 1) * going
        fw, fd = 2.0 * width + gap, max(run_a, run_b) + landing
        flights.append(_flight(first_count, going, width, "flight-1", (x, y), "north"))
        flights.append(_flight(second_count, going, width, "flight-2", (x + width + gap, y + landing), "south"))
        landings.append({"id": "half-turn-landing", "width_mm": fw, "depth_mm": landing, "origin_mm": [x, y + max(run_a, run_b)]})
    else:
        radius = max(width, 900.0)
        fw = fd = radius * 2.0
        flights.append({
            "id": "spiral-flight", "riser_count": risers, "going_mm": going,
            "run_mm": 0.0, "clear_width_mm": width, "start_mm": [x + radius, y + radius],
            "direction": "clockwise" if orientation == "right" else "counterclockwise",
            "sweep_degrees": 360.0, "inner_column_diameter_mm": column,
            "outer_radius_mm": radius,
            "note": "Wedge-tread geometry belongs to the native spiral stair object.",
        })

    footprint = {"x_mm": x, "y_mm": y, "width_mm": fw, "depth_mm": fd}
    warnings = []
    if not 600.0 <= comfort <= 640.0:
        warnings.append(f"Preliminary stair comfort index 2R+G = {comfort:.1f} mm is outside the 600–640 mm design band.")
    if not isinstance(jurisdiction, Mapping) or not jurisdiction.get("code"):
        warnings.append("No governing stair code/edition was supplied; conceptual geometry only, compliance not assessed.")
    return {
        "schema_version": "1.0.0", "units": "mm", "shape": shape,
        "label": STAIRCASE_CATALOG[shape]["label"], "orientation": orientation,
        "storey_height_mm": height, "clear_width_mm": width,
        "riser_count": risers, "riser_height_mm": riser, "going_mm": going,
        "comfort_index_2r_plus_g_mm": comfort, "landing_depth_mm": landing,
        "footprint": footprint, "opening": dict(footprint),
        "flights": flights, "landings": landings,
        "design_status": "proposed", "code_compliance": "not_assessed",
        "design_basis": {
            "max_riser_mm": max_riser, "min_going_mm": min_going,
            "criteria_source": "user-specified criteria or NextAI preliminary defaults",
            "jurisdiction": dict(jurisdiction) if isinstance(jurisdiction, Mapping) else None,
        },
        "warnings": warnings,
    }


def candidate_staircase_locations(
    footprint_width_mm: float, footprint_depth_mm: float,
    stair_width_mm: float, stair_depth_mm: float,
    preferred_zone: str = "center", margin_mm: float = 200.0,
) -> list[dict[str, float]]:
    """Return ranked, collision-testable origins for the selected stair zone."""
    width = _number(footprint_width_mm, "footprint_width_mm", 1500, 100000)
    depth = _number(footprint_depth_mm, "footprint_depth_mm", 1500, 100000)
    stair_w = _number(stair_width_mm, "stair_width_mm", 900, width)
    stair_d = _number(stair_depth_mm, "stair_depth_mm", 900, depth)
    margin = _number(margin_mm, "margin_mm", 0, 5000)
    if stair_w + 2 * margin > width or stair_d + 2 * margin > depth:
        raise StaircaseDesignError("The selected staircase envelope does not fit inside the confirmed building footprint.")
    x0, y0 = margin, margin
    x1, y1 = width - stair_w - margin, depth - stair_d - margin
    xm, ym = (width - stair_w) / 2, (depth - stair_d) / 2
    options = {
        "center": [(xm, ym), (x0, ym), (x1, ym), (xm, y0), (xm, y1)],
        "front_left": [(x0, y0), (xm, y0), (x0, ym)],
        "front_right": [(x1, y0), (xm, y0), (x1, ym)],
        "rear_left": [(x0, y1), (xm, y1), (x0, ym)],
        "rear_right": [(x1, y1), (xm, y1), (x1, ym)],
        "left": [(x0, ym), (x0, y0), (x0, y1)],
        "right": [(x1, ym), (x1, y0), (x1, y1)],
        "front": [(xm, y0), (x0, y0), (x1, y0)],
        "rear": [(xm, y1), (x0, y1), (x1, y1)],
    }
    key = str(preferred_zone).casefold().replace("-", "_").replace(" ", "_")
    if key not in options:
        raise StaircaseDesignError(f"Unknown preferred stair location '{preferred_zone}'.")
    seen, result = set(), []
    for cx, cy in options[key]:
        point = (round(cx, 3), round(cy, 3))
        if point not in seen:
            seen.add(point)
            result.append({"x_mm": point[0], "y_mm": point[1]})
    return result
