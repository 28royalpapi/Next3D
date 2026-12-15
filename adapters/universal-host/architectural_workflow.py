"""Approved-ground-floor replication into a coordinated architectural building.

This is an architecture workflow, not a structural-design engine. It begins
with one validated, user-approved ground-floor plan, duplicates that exact
plan to upper levels by default, reserves a stairwell void, and derives the
upper-floor openings and elevation data from the same building identity.
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any, Mapping

from building_model import BuildingModelError, derive_massing_elevations, validate_building_model
from floorplan_contract import validate_floor_plan
from staircase_design import (
    StaircaseDesignError,
    candidate_staircase_locations,
    derive_staircase_geometry,
)


def _level_name(index: int) -> str:
    names = [
        "Ground Floor", "First Floor", "Second Floor", "Third Floor",
        "Fourth Floor", "Fifth Floor", "Sixth Floor", "Seventh Floor",
        "Eighth Floor", "Ninth Floor",
    ]
    return names[index] if index < len(names) else f"Level {index + 1}"


def _overlap(a: Mapping[str, float], b: Mapping[str, float]) -> bool:
    return (
        min(a["x_mm"] + a["width_mm"], b["x_mm"] + b["width_mm"])
        - max(a["x_mm"], b["x_mm"]) > 1e-6
        and min(a["y_mm"] + a["depth_mm"], b["y_mm"] + b["depth_mm"])
        - max(a["y_mm"], b["y_mm"]) > 1e-6
    )


def build_from_approved_ground_floor(
    *,
    ground_floor_plan: Mapping[str, Any],
    building_name: str,
    storey_count: int,
    storey_heights_mm: list[float],
    roof: Mapping[str, Any],
    staircase: Mapping[str, Any] | None = None,
    services_requested: list[str] | None = None,
    jurisdiction: Mapping[str, Any] | None = None,
    ground_floor_approved: bool = False,
    upper_floor_overrides: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build the multi-storey package only after ground-floor approval.

    Unless an explicit upper-level override is supplied, every upper floor is
    a deep copy of the approved ground-floor room plan. Stairwell geometry and
    slab opening are then copied at the same coordinates on every repeated
    level. Each lower-to-upper pair receives its own real stair instance.
    """
    if ground_floor_approved is not True:
        raise BuildingModelError(
            "Approve the ground-floor plan before NextAI duplicates it to upper floors."
        )
    if isinstance(storey_count, bool) or not isinstance(storey_count, int) or not 1 <= storey_count <= 100:
        raise BuildingModelError("storey_count must be a whole number from 1 to 100.")
    if not isinstance(storey_heights_mm, list) or len(storey_heights_mm) != storey_count:
        raise BuildingModelError("Provide one floor-to-floor/wall height for every storey.")
    if not isinstance(roof, Mapping):
        raise BuildingModelError("A roof definition is required.")

    plan = validate_floor_plan(ground_floor_plan)
    width = plan["envelope"]["width_mm"]
    depth = plan["envelope"]["depth_mm"]
    if upper_floor_overrides is not None and not isinstance(upper_floor_overrides, Mapping):
        raise BuildingModelError("upper_floor_overrides must map a level name to a floor-plan override.")

    stair: dict[str, Any] | None = None
    stair_shape = ""
    if storey_count > 1:
        if not isinstance(staircase, Mapping):
            raise BuildingModelError(
                "A staircase choice is required for a multi-storey building. Choose straight, L, U or spiral."
            )
        stair_shape = str(staircase.get("shape", "")).casefold()
        orientation = str(staircase.get("orientation", "left")).casefold()
        width_mm = staircase.get("clear_width_mm", 1000)
        location = staircase.get("location")
        preferred_zone = str(staircase.get("preferred_zone", "center"))
        first_height = float(storey_heights_mm[0])
        base_geometry = derive_staircase_geometry(
            storey_height_mm=first_height,
            shape=stair_shape,
            clear_width_mm=width_mm,
            location={"x_mm": 0, "y_mm": 0},
            orientation=orientation,
            max_riser_mm=staircase.get("max_riser_mm"),
            min_going_mm=staircase.get("min_going_mm"),
            landing_depth_mm=staircase.get("landing_depth_mm"),
            jurisdiction=jurisdiction,
        )
        stair_width = base_geometry["footprint"]["width_mm"]
        stair_depth = base_geometry["footprint"]["depth_mm"]
        if isinstance(location, Mapping):
            candidates = [{
                "x_mm": location.get("x_mm"),
                "y_mm": location.get("y_mm"),
            }]
        else:
            candidates = candidate_staircase_locations(
                width, depth, stair_width, stair_depth, preferred_zone,
                float(staircase.get("edge_clearance_mm", 200)),
            )

        original_rooms = list(plan["rooms"])
        chosen = None
        failures = []
        for candidate in candidates:
            geometry = derive_staircase_geometry(
                storey_height_mm=first_height,
                shape=stair_shape,
                clear_width_mm=width_mm,
                location=candidate,
                orientation=orientation,
                max_riser_mm=staircase.get("max_riser_mm"),
                min_going_mm=staircase.get("min_going_mm"),
                landing_depth_mm=staircase.get("landing_depth_mm"),
                jurisdiction=jurisdiction,
            )
            if (
                geometry["footprint"]["x_mm"] + geometry["footprint"]["width_mm"] > width + 1e-6
                or geometry["footprint"]["y_mm"] + geometry["footprint"]["depth_mm"] > depth + 1e-6
            ):
                failures.append("outside footprint")
                continue
            if any(_overlap(geometry["footprint"], room["rect"]) for room in original_rooms):
                failures.append("overlaps an existing room")
                continue
            chosen = geometry
            break
        if chosen is None:
            detail = ", ".join(failures[:3]) or "no valid location"
            raise BuildingModelError(
                f"The {stair_shape} staircase does not fit the approved ground-floor layout ({detail}). "
                "Choose another position or staircase type, or revise the room layout."
            )
        stair = chosen
        plan["rooms"].append({
            "id": "stairwell-void",
            "name": "Stairwell / floor opening",
            "kind": "stairwell",
            "rect": dict(stair["footprint"]),
            "dimension_status": "proposed",
        })
        plan = validate_floor_plan(plan)

    levels = []
    cumulative_elevation = 0.0
    overrides = dict(upper_floor_overrides or {})
    for index in range(storey_count):
        name = _level_name(index)
        floor = deepcopy(plan)
        floor["storey_name"] = name
        floor["building_name"] = building_name
        floor["design_status"] = "proposed"
        if index > 0 and name in overrides:
            override = validate_floor_plan(overrides[name])
            if (
                abs(override["envelope"]["width_mm"] - width) > 1.0
                or abs(override["envelope"]["depth_mm"] - depth) > 1.0
            ):
                raise BuildingModelError(f"{name} override must retain the confirmed building footprint.")
            if stair is not None:
                if not any(
                    room.get("kind") == "stairwell"
                    and all(abs(room["rect"][k] - stair["footprint"][k]) <= 1.0
                            for k in ("x_mm", "y_mm", "width_mm", "depth_mm"))
                    for room in override["rooms"]
                ):
                    raise BuildingModelError(f"{name} override must preserve the stairwell void and opening.")
            floor = override
            floor["storey_name"] = name
        height = float(storey_heights_mm[index])
        levels.append({
            "id": f"level-{index}",
            "name": name,
            "elevation_mm": cumulative_elevation,
            "height_mm": height,
            "floor_plan": floor,
            "source": "approved_ground_floor_copy" if index > 0 and name not in overrides else "ground_floor_approved",
        })
        cumulative_elevation += height

    routes = []
    if storey_count > 1 and stair is not None:
        for index in range(storey_count - 1):
            height = float(storey_heights_mm[index])
            geometry = derive_staircase_geometry(
                storey_height_mm=height,
                shape=stair_shape,
                clear_width_mm=stair["clear_width_mm"],
                location=stair["footprint"],
                orientation=stair["orientation"],
                max_riser_mm=stair["design_basis"]["max_riser_mm"],
                min_going_mm=stair["design_basis"]["min_going_mm"],
                landing_depth_mm=stair["landing_depth_mm"],
                jurisdiction=jurisdiction,
            )
            routes.append({
                "id": f"stair-{index}-to-{index + 1}",
                "kind": "staircase",
                "shape": stair_shape,
                "orientation": stair["orientation"],
                "lower_level_id": f"level-{index}",
                "upper_level_id": f"level-{index + 1}",
                "footprint": dict(stair["footprint"]),
                "opening": dict(stair["opening"]),
                "clear_width_mm": stair["clear_width_mm"],
                "stair_design": geometry,
            })

    requested = services_requested or ["architectural"]
    engineering = {"services_requested": requested}
    if jurisdiction is not None:
        engineering["jurisdiction"] = dict(jurisdiction)

    raw = {
        "schema_version": "1.0.0",
        "units": "mm",
        "building": {
            "name": building_name,
            "footprint": {"width_mm": width, "depth_mm": depth},
        },
        "levels": levels,
        "vertical_circulation": routes,
        "roof": dict(roof),
        "engineering": engineering,
    }
    model = validate_building_model(raw)
    elevations = derive_massing_elevations(model)
    return {
        "schema_version": "1.0.0",
        "units": "mm",
        "workflow": {
            "ground_floor_source": "user-approved_floor_plan",
            "upper_floor_strategy": "duplicate_ground_floor_then_preserve_stair_opening",
            "approval_required_before_upper_floor_copy": True,
            "steps": [
                "approve_ground_floor",
                "copy_ground_floor_geometry_to_upper_levels",
                "place_stair_instances_between_adjacent_levels",
                "cut_stair_openings_in_upper_floor_plates",
                "derive_elevations_from_coordinated_levels",
            ],
        },
        "building_model": model,
        "staircase_catalog": [
            {"id": key, **value} for key, value in __import__("staircase_design").STAIRCASE_CATALOG.items()
        ],
        "staircase_design": stair,
        "elevations": elevations,
    }


def create_plan_intent(
    *,
    footprint_width_mm: float,
    footprint_depth_mm: float,
    room_program: list[Mapping[str, Any]],
    front_edge: str = "south",
    preferred_layout: str = "traditional",
    include_stairwell: bool = False,
    stair_preferred_zone: str = "center",
) -> dict[str, Any]:
    """Convert a confirmed room schedule into PlanScript's constrained intent.

    This function intentionally produces intent, not room coordinates. The
    pinned PlanScript solver owns 2D placement, adjacency and openings.
    """
    width_m = float(footprint_width_mm) / 1000.0
    depth_m = float(footprint_depth_mm) / 1000.0
    if not 3 <= len(room_program) <= 40:
        raise BuildingModelError("PlanScript input needs between 3 and 40 confirmed room zones.")
    room_items = []
    for index, item in enumerate(room_program):
        name = str(item.get("name", "")).strip()
        if not name:
            raise BuildingModelError(f"room_program[{index}].name is required.")
        text = name.casefold()
        if "master" in text and "bedroom" in text:
            kind = "bedroom"
        elif "bedroom" in text:
            kind = "bedroom"
        elif "en-suite" in text or "ensuite" in text or "bath" in text or "toilet" in text or "wc" in text:
            kind = "bath"
        elif "kitchen" in text:
            kind = "kitchen"
        elif "dining" in text:
            kind = "dining"
        elif "living" in text or "sitting" in text:
            kind = "living"
        elif "stairwell" in text:
            kind = "stairwell"
        elif "foyer" in text or "hall" in text or "corridor" in text:
            kind = "hall"
        elif "laundry" in text or "store" in text:
            kind = "laundry"
        else:
            kind = "other"
        min_area = {
            "bedroom": 10.0, "bath": 3.5, "kitchen": 7.0, "dining": 7.0,
            "living": 16.0, "stairwell": 5.0, "hall": 4.0, "laundry": 3.0,
            "other": 4.0,
        }[kind]
        room = {
            "id": str(item.get("id", f"room-{index + 1}")),
            "label": name,
            "type": kind,
            "minArea": float(item.get("min_area_m2", min_area)),
            "targetArea": float(item.get("target_area_m2", min_area * 1.2)),
        }
        if kind in {"bedroom", "living", "dining", "kitchen"}:
            room["mustTouchExterior"] = True
        if kind in {"bedroom", "bath"}:
            room["preferredBands"] = ["private"]
            room["preferredDepths"] = ["rear", "middle"]
        elif kind in {"living", "dining", "kitchen"}:
            room["preferredBands"] = ["public"]
            room["preferredDepths"] = ["front", "middle"]
        elif kind == "stairwell":
            room["preferredBands"] = ["center"]
            room["preferredDepths"] = ["front", "middle"]
            room["isCirculation"] = True
        room_items.append(room)

    if include_stairwell and not any(room["type"] == "stairwell" for room in room_items):
        raise BuildingModelError("A multi-storey PlanScript intent must include a stairwell zone.")
    if preferred_layout in {"open", "open_plan"}:
        preset = "open_plan"
    else:
        preset = "traditional"
    band_width = width_m / 3.0
    depth_height = depth_m / 3.0
    return {
        "units": "m",
        "footprint": {"kind": "rect", "min": [0, 0], "max": [width_m, depth_m]},
        "frontEdge": front_edge,
        "defaults": {"doorWidth": 0.9, "windowWidth": 1.5, "exteriorDoorWidth": 1.1},
        "bands": [
            {"id": "private", "targetWidth": band_width},
            {"id": "center", "targetWidth": band_width},
            {"id": "public", "targetWidth": band_width},
        ],
        "depths": [
            {"id": "front", "targetDepth": depth_height},
            {"id": "middle", "targetDepth": depth_height},
            {"id": "rear", "targetDepth": depth_height},
        ],
        "rooms": room_items,
        "hard": {"noOverlap": True, "insideFootprint": True, "allRoomsReachable": True},
        "accessRulePreset": preset,
        "weights": {
            "adjacencySatisfaction": 6,
            "respectPreferredZones": 5,
            "maximizeExteriorGlazing": 2,
            "minimizeHallArea": 2,
        },
    }
