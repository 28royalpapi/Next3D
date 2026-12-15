"""Conceptual staircase option generator for architectural layout selection.

Dog-leg and half-turn are distinct catalogue options:
* dog_leg: compact parallel flights separated by a narrow newel/well gap.
* half_turn: parallel flights reversing direction around a deliberately open well.

The module compares proposed geometry only. It does not certify stair comfort,
fire egress, headroom, accessibility, guarding or local code compliance.
"""
from __future__ import annotations

import math
from typing import Any


class StaircaseDesignError(ValueError):
    pass


SUPPORTED_TYPES = ("straight", "l", "dog_leg", "half_turn", "spiral")
LEGACY_TYPE_ALIASES = {
    "u": "half_turn",
    "u_shaped": "half_turn",
    "u-shaped": "half_turn",
    "dogleg": "dog_leg",
    "dog-legged": "dog_leg",
}


def _positive(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise StaircaseDesignError(f"{name} must be a positive finite millimetre value.")
    number = float(value)
    if not math.isfinite(number) or number <= 0:
        raise StaircaseDesignError(f"{name} must be a positive finite millimetre value.")
    return number


def generate_staircase_options(
    floor_to_floor_height_mm: float,
    *,
    clear_width_mm: float = 1000,
    target_riser_height_mm: float = 175,
    tread_depth_mm: float = 280,
    landing_depth_mm: float | None = None,
    dog_leg_newel_gap_mm: float = 150,
    half_turn_open_well_mm: float = 600,
    include_types: list[str] | None = None,
) -> dict[str, Any]:
    values = {
        "floor_to_floor_height_mm": floor_to_floor_height_mm,
        "clear_width_mm": clear_width_mm,
        "target_riser_height_mm": target_riser_height_mm,
        "tread_depth_mm": tread_depth_mm,
        "dog_leg_newel_gap_mm": dog_leg_newel_gap_mm,
        "half_turn_open_well_mm": half_turn_open_well_mm,
    }
    checked = {name: _positive(value, name) for name, value in values.items()}
    floor_height = checked["floor_to_floor_height_mm"]
    clear_width = checked["clear_width_mm"]
    target_riser = checked["target_riser_height_mm"]
    tread = checked["tread_depth_mm"]
    dog_gap = checked["dog_leg_newel_gap_mm"]
    open_well = checked["half_turn_open_well_mm"]

    if not 2000 <= floor_height <= 8000:
        raise StaircaseDesignError("Floor-to-floor height must be between 2,000 and 8,000 mm.")
    if not 800 <= clear_width <= 3000:
        raise StaircaseDesignError("Stair clear width must be between 800 and 3,000 mm.")
    if not 100 <= target_riser <= 250:
        raise StaircaseDesignError("Target riser height must be between 100 and 250 mm.")
    if not 200 <= tread <= 400:
        raise StaircaseDesignError("Tread depth must be between 200 and 400 mm.")
    if not 100 <= dog_gap <= 300:
        raise StaircaseDesignError("Dog-leg newel/well gap must be between 100 and 300 mm.")
    if not 300 <= open_well <= 1800:
        raise StaircaseDesignError("Half-turn open-well width must be between 300 and 1,800 mm.")

    landing = _positive(landing_depth_mm if landing_depth_mm is not None else clear_width, "landing_depth_mm")
    if landing < clear_width or landing > 4000:
        raise StaircaseDesignError("Landing depth must be at least the clear stair width and no more than 4,000 mm.")

    risers = max(2, int(round(floor_height / target_riser)))
    actual_riser = floor_height / risers
    goings = max(1, risers - 1)
    total_run = goings * tread
    first_flight = math.ceil(goings / 2)
    second_flight = goings - first_flight
    run_a = first_flight * tread
    run_b = second_flight * tread
    core_radius = max(100.0, clear_width * 0.18)
    spiral_outer_radius = core_radius + clear_width

    dog_width = 2 * clear_width + dog_gap
    half_width = 2 * clear_width + open_well
    return_width = clear_width * 2
    return_depth = max(run_a, run_b) + landing

    builders = {
        "straight": {
            "name": "Straight flight",
            "footprint_mm": {"width_mm": clear_width, "depth_mm": total_run},
            "flight_count": 1,
            "landings": 0,
            "flight_riser_counts": [risers],
            "path_centerline_mm": [[clear_width / 2, 0], [clear_width / 2, total_run]],
            "description": "Single straight run. Check permitted flight rise, intermediate landing and headroom for the project jurisdiction.",
        },
        "l": {
            "name": "Quarter-turn (L-shaped)",
            "footprint_mm": {"width_mm": clear_width + landing, "depth_mm": run_a + landing + run_b},
            "flight_count": 2,
            "landings": 1,
            "flight_riser_counts": [first_flight, second_flight],
            "path_centerline_mm": [
                [clear_width / 2, 0],
                [clear_width / 2, run_a],
                [clear_width / 2 + landing, run_a],
                [clear_width / 2 + landing, run_a + run_b],
            ],
            "description": "Two flights turn 90 degrees at an intermediate landing.",
        },
        "dog_leg": {
            "name": "Dog-leg staircase (compact half-turn)",
            "footprint_mm": {"width_mm": dog_width, "depth_mm": return_depth},
            "flight_count": 2,
            "landings": 1,
            "flight_riser_counts": [first_flight, second_flight],
            "flight_clear_width_mm": clear_width,
            "central_gap_mm": dog_gap,
            "central_gap_type": "narrow_newel_or_well_gap",
            "path_centerline_mm": [
                [clear_width / 2, 0],
                [clear_width / 2, run_a],
                [clear_width + dog_gap + clear_width / 2, run_a],
                [clear_width + dog_gap + clear_width / 2, max(0, run_a - run_b)],
            ],
            "description": "Compact Nigerian dog-leg arrangement: two parallel flights reverse direction around a narrow central newel/well gap.",
        },
        "half_turn": {
            "name": "Half-turn staircase (open-well U-shaped)",
            "footprint_mm": {"width_mm": half_width, "depth_mm": return_depth},
            "flight_count": 2,
            "landings": 1,
            "flight_riser_counts": [first_flight, second_flight],
            "flight_clear_width_mm": clear_width,
            "central_gap_mm": open_well,
            "central_gap_type": "open_well",
            "path_centerline_mm": [
                [clear_width / 2, 0],
                [clear_width / 2, run_a],
                [clear_width + open_well + clear_width / 2, run_a],
                [clear_width + open_well + clear_width / 2, max(0, run_a - run_b)],
            ],
            "description": "Two parallel flights reverse direction at a half-turn landing with a deliberately open central well.",
        },
        "spiral": {
            "name": "Spiral",
            "footprint_mm": {"width_mm": 2 * spiral_outer_radius, "depth_mm": 2 * spiral_outer_radius},
            "flight_count": 1,
            "landings": 0,
            "flight_riser_counts": [risers],
            "path_centerline_mm": [],
            "central_core_diameter_mm": 2 * core_radius,
            "outer_diameter_mm": 2 * spiral_outer_radius,
            "description": "Winding stair around a central core; radial going and clear walking-line dimensions need separate code checks.",
        },
    }

    selected_input = include_types or list(SUPPORTED_TYPES)
    selected: list[str] = []
    for requested in selected_input:
        key = str(requested).strip().casefold()
        key = LEGACY_TYPE_ALIASES.get(key, key)
        if key not in SUPPORTED_TYPES:
            raise StaircaseDesignError(
                "Choose from straight, l, dog_leg, half_turn or spiral. Legacy 'u' maps to half_turn."
            )
        if key not in selected:
            selected.append(key)
    if not selected:
        raise StaircaseDesignError("At least one staircase option must be selected.")

    options = []
    for kind in selected:
        item = dict(builders[kind])
        item.update({
            "id": kind,
            "type": kind,
            "clear_width_mm": clear_width,
            "floor_to_floor_height_mm": floor_height,
            "riser_count": risers,
            "riser_height_mm": round(actual_riser, 2),
            "tread_depth_mm": tread,
            "going_count": goings,
            "total_developed_run_mm": total_run,
            "landing_depth_mm": landing if item["landings"] else 0,
            "dimension_status": "proposed",
            "code_compliance": "not_checked",
            "requires_project_code_review": True,
        })
        options.append(item)

    return {
        "schema_version": "1.1.0",
        "units": "mm",
        "floor_to_floor_height_mm": floor_height,
        "options": options,
        "selection_required": True,
        "warning": (
            "Conceptual arrangement comparison only. Before construction, verify "
            "riser/going limits, landing dimensions, headroom, guarding, accessibility, "
            "fire/egress and all applicable local requirements."
        ),
    }
