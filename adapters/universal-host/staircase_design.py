"""Conceptual staircase option generator for architectural layout selection.

The module compares geometric arrangements only. It does not certify stair
comfort, fire egress, headroom, accessibility or code compliance.
"""
from __future__ import annotations

import math
from typing import Any


class StaircaseDesignError(ValueError):
    pass


SUPPORTED_TYPES = ("straight", "l", "u", "spiral")


def generate_staircase_options(
    floor_to_floor_height_mm: float,
    *,
    clear_width_mm: float = 1000,
    target_riser_height_mm: float = 175,
    tread_depth_mm: float = 280,
    landing_depth_mm: float | None = None,
    include_types: list[str] | None = None,
) -> dict[str, Any]:
    values = (floor_to_floor_height_mm, clear_width_mm, target_riser_height_mm, tread_depth_mm)
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v <= 0 for v in values):
        raise StaircaseDesignError("Floor height, clear width, riser target and tread depth must be positive finite millimetre values.")
    if floor_to_floor_height_mm < 2000 or floor_to_floor_height_mm > 8000:
        raise StaircaseDesignError("Floor-to-floor height must be between 2,000 and 8,000 mm.")
    if clear_width_mm < 800 or clear_width_mm > 3000:
        raise StaircaseDesignError("Stair clear width must be between 800 and 3,000 mm.")
    if target_riser_height_mm < 100 or target_riser_height_mm > 250:
        raise StaircaseDesignError("Target riser height must be between 100 and 250 mm.")
    if tread_depth_mm < 200 or tread_depth_mm > 400:
        raise StaircaseDesignError("Tread depth must be between 200 and 400 mm.")

    landing = float(landing_depth_mm if landing_depth_mm is not None else clear_width_mm)
    if not math.isfinite(landing) or landing < clear_width_mm or landing > 4000:
        raise StaircaseDesignError("Landing depth must be at least the clear stair width and no more than 4,000 mm.")

    risers = max(1, int(round(floor_to_floor_height_mm / target_riser_height_mm)))
    actual_riser = floor_to_floor_height_mm / risers
    goings = max(0, risers - 1)
    total_run = goings * tread_depth_mm
    first_flight = math.ceil(goings / 2)
    second_flight = goings - first_flight
    run_a = first_flight * tread_depth_mm
    run_b = second_flight * tread_depth_mm
    core_radius = max(100.0, clear_width_mm * 0.18)
    spiral_outer_radius = core_radius + clear_width_mm

    builders = {
        "straight": {
            "name": "Straight flight",
            "footprint_mm": {"width_mm": clear_width_mm, "depth_mm": total_run},
            "flight_count": 1,
            "landings": 0,
            "path_mm": [[0, 0], [0, total_run]],
            "description": "Single straight run; check maximum permitted flight rise and landing rules for the project jurisdiction.",
        },
        "l": {
            "name": "Quarter-turn (L-shaped)",
            "footprint_mm": {"width_mm": clear_width_mm + landing, "depth_mm": run_a + landing + run_b},
            "flight_count": 2,
            "landings": 1,
            "path_mm": [[0, 0], [0, run_a], [landing, run_a], [landing, run_a + landing + run_b]],
            "description": "Two flights turn through 90 degrees at an intermediate landing.",
        },
        "u": {
            "name": "Half-turn (U-shaped)",
            "footprint_mm": {"width_mm": 2 * clear_width_mm + 150, "depth_mm": max(run_a, run_b) + landing},
            "flight_count": 2,
            "landings": 1,
            "path_mm": [[0, 0], [0, run_a], [clear_width_mm + 150, run_a], [clear_width_mm + 150, run_a - run_b]],
            "description": "Two parallel flights reverse direction at a shared half-turn landing.",
        },
        "spiral": {
            "name": "Spiral",
            "footprint_mm": {"width_mm": 2 * spiral_outer_radius, "depth_mm": 2 * spiral_outer_radius},
            "flight_count": 1,
            "landings": 0,
            "path_mm": [],
            "description": "Winding stair around a central core; radial going and clear walking-line dimensions require separate code checks.",
            "central_core_diameter_mm": 2 * core_radius,
            "outer_diameter_mm": 2 * spiral_outer_radius,
        },
    }

    selected = include_types or list(SUPPORTED_TYPES)
    if not selected or any(item not in SUPPORTED_TYPES for item in selected):
        raise StaircaseDesignError("Choose from straight, l, u or spiral staircase types.")

    options = []
    for kind in selected:
        item = dict(builders[kind])
        item.update({
            "id": kind,
            "type": kind,
            "clear_width_mm": float(clear_width_mm),
            "floor_to_floor_height_mm": float(floor_to_floor_height_mm),
            "riser_count": risers,
            "riser_height_mm": round(actual_riser, 2),
            "tread_depth_mm": float(tread_depth_mm),
            "going_count": goings,
            "total_developed_run_mm": float(total_run),
            "landing_depth_mm": landing if item["landings"] else 0,
            "dimension_status": "proposed",
            "code_compliance": "not_checked",
            "requires_project_code_review": True,
        })
        options.append(item)

    return {
        "schema_version": "1.0.0",
        "units": "mm",
        "floor_to_floor_height_mm": float(floor_to_floor_height_mm),
        "options": options,
        "selection_required": True,
        "warning": "Conceptual arrangement comparison only. Do not issue for construction until stair geometry, headroom, guarding, accessibility, fire/egress and all local code requirements are checked.",
    }
