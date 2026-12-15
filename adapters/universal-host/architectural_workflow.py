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
    """Convert a confirmed room schedule into PlanScript's architectural intent.

    Room sizing, circulation and access constraints are explicit. PlanScript
    owns the spatial solver; this function does not invent coordinates.
    """
    width_m = float(footprint_width_mm) / 1000.0
    depth_m = float(footprint_depth_mm) / 1000.0
    if not 3 <= len(room_program) <= 40:
        raise BuildingModelError("PlanScript input needs between 3 and 40 confirmed room zones.")
    if front_edge not in {"south", "north", "east", "west"}:
        raise BuildingModelError("front_edge must be south, north, east or west.")
    if width_m < 6 or depth_m < 6:
        raise BuildingModelError("The confirmed footprint is too small for the current residential layout solver.")

    defaults = {
        "bedroom": (10.0, 12.0),
        "bath": (3.5, 5.0),
        "kitchen": (7.0, 9.0),
        "dining": (7.0, 9.0),
        "living": (16.0, 20.0),
        "stairwell": (7.0, 11.0),
        "foyer": (5.0, 6.0),
        "hall": (4.0, 6.0),
        "laundry": (3.0, 4.0),
        "other": (4.0, 5.0),
    }
    dimensions = {
        "bedroom": {"minWidth": 3.0, "minHeight": 3.2, "maxWidth": 5.5, "maxHeight": 6.0},
        "living": {"minWidth": 3.5, "minHeight": 4.0, "maxWidth": 7.0, "maxHeight": 6.0},
        "dining": {"minWidth": 2.5, "minHeight": 3.0, "maxWidth": 4.5, "maxHeight": 4.0},
        "kitchen": {"minWidth": 2.5, "minHeight": 3.0, "maxWidth": 4.5, "maxHeight": 4.5},
        "bath": {"minWidth": 1.8, "minHeight": 2.0, "maxWidth": 3.0, "maxHeight": 3.0},
        "stairwell": {
            "minWidth": 2.4, "minHeight": 4.0, "maxWidth": 4.0, "maxHeight": 6.0,
            "aspect": {"min": 0.5, "max": 1.0},
        },
        "foyer": {"minWidth": 1.8, "minHeight": 2.0, "maxWidth": 4.0, "maxHeight": 4.0},
    }

    room_items: list[dict[str, Any]] = []
    for index, item in enumerate(room_program):
        name = str(item.get("name", "")).strip()
        if not name:
            raise BuildingModelError(f"room_program[{index}].name is required.")
        label = name.casefold()
        if "stairwell" in label or "stair core" in label or "floor opening" in label:
            kind = "stairwell"
        elif "foyer" in label or "entrance hall" in label:
            kind = "foyer"
        elif "master" in label and "bedroom" in label or "bedroom" in label:
            kind = "bedroom"
        elif "en-suite" in label or "ensuite" in label or "bath" in label or "toilet" in label or "wc" in label:
            kind = "bath"
        elif "kitchen" in label:
            kind = "kitchen"
        elif "dining" in label:
            kind = "dining"
        elif "living" in label or "sitting" in label:
            kind = "living"
        elif "corridor" in label or "hall" in label or "passage" in label:
            kind = "hall"
        elif "laundry" in label or "store" in label or "utility" in label:
            kind = "laundry"
        else:
            kind = "other"

        minimum, target = defaults[kind]
        required_area = float(item.get("min_area_m2", minimum))
        target_area = float(item.get("target_area_m2", max(target, required_area * 1.14)))
        if required_area <= 0:
            raise BuildingModelError(f"room_program[{index}].min_area_m2 must be positive.")
        if target_area < required_area:
            target_area = required_area * 1.14
        room = {
            "id": str(item.get("id", f"room-{index + 1}")),
            "label": name,
            "type": kind,
            "minArea": required_area,
            "targetArea": target_area,
        }
        room.update(dimensions.get(kind, {}))
        if kind in {"bedroom", "living", "dining", "kitchen"}:
            room["mustTouchExterior"] = True
        if kind in {"foyer", "stairwell", "hall"}:
            room["isCirculation"] = True
        if kind == "foyer":
            room["mustTouchEdge"] = front_edge
            room["hasExteriorDoor"] = True
            room["preferredBands"] = ["center"]
            room["preferredDepths"] = ["front"]
        elif kind == "stairwell":
            room["preferredBands"] = ["center"]
            room["preferredDepths"] = ["middle"]
        elif kind in {"bedroom", "bath"}:
            room["preferredBands"] = ["private"]
            room["preferredDepths"] = ["rear", "middle"]
        elif kind in {"living", "dining", "kitchen"}:
            room["preferredBands"] = ["public"]
            room["preferredDepths"] = ["front", "middle"]
        room_items.append(room)

    stair_ids = [room["id"] for room in room_items if room["type"] == "stairwell"]
    foyer_ids = [room["id"] for room in room_items if room["type"] == "foyer"]
    has_private_rooms = any(room["type"] in {"bedroom", "bath"} for room in room_items)
    has_circulation_hall = any(room["type"] in {"hall", "corridor"} for room in room_items)
    if has_private_rooms and not has_circulation_hall:
        hall_id = "nextai-circulation-hall"
        room_items.append({
            "id": hall_id,
            "label": "NextAI Circulation Hall",
            "type": "hall",
            "minArea": 5.0,
            "targetArea": 6.0,
            "minWidth": 1.2,
            "minHeight": 2.0,
            "maxWidth": 4.0,
            "maxHeight": 3.0,
            "isCirculation": True,
            "preferredBands": ["center"],
            "preferredDepths": ["middle"],
        })
        for room in room_items:
            if room["id"] != hall_id:
                existing = list(room.get("adjacentTo", []))
                if hall_id not in existing:
                    existing.append(hall_id)
                room["adjacentTo"] = existing
        room_items[-1]["adjacentTo"] = [
            room["id"] for room in room_items
            if room["id"] != hall_id and room["type"] in {
                "foyer", "stairwell", "bedroom", "bath", "living", "dining", "kitchen"
            }
        ]
    living_ids = [room["id"] for room in room_items if room["type"] == "living"]
    dining_ids = [room["id"] for room in room_items if room["type"] == "dining"]
    kitchen_ids = [room["id"] for room in room_items if room["type"] == "kitchen"]
    circulation_id = stair_ids[0] if stair_ids else (foyer_ids[0] if foyer_ids else None)
    by_id = {room["id"]: room for room in room_items}

    for room in room_items:
        kind = room["type"]
        if kind == "stairwell" and foyer_ids:
            room["adjacentTo"] = [foyer_ids[0]]
        elif kind == "foyer" and stair_ids:
            room["adjacentTo"] = [stair_ids[0]]
        elif kind == "living":
            room["adjacentTo"] = [value for value in (foyer_ids[:1] + dining_ids[:1] + kitchen_ids[:1]) if value != room["id"]]
        elif kind == "dining":
            room["adjacentTo"] = [value for value in (living_ids[:1] + kitchen_ids[:1]) if value != room["id"]]
        elif kind == "kitchen":
            room["adjacentTo"] = [value for value in (living_ids[:1] + dining_ids[:1]) if value != room["id"]]
        elif kind in {"bedroom", "bath"} and circulation_id:
            room["adjacentTo"] = [circulation_id]

    if include_stairwell and not stair_ids:
        raise BuildingModelError("A multi-storey PlanScript intent must include a stairwell zone.")

    # Match the room-proportion patterns from the pinned two-bedroom
    # central-stair reference plans, scaling the centre band to the footprint.
    stair_zone = str(stair_preferred_zone).casefold().replace("-", "_").replace(" ", "_")
    stair_zone_preferences = {
        "center": ("center", "middle"),
        "central": ("center", "middle"),
        "front": ("center", "front"),
        "rear": ("center", "rear"),
        "left": ("private", "middle"),
        "right": ("public", "middle"),
        "front_left": ("private", "front"),
        "front_right": ("public", "front"),
        "rear_left": ("private", "rear"),
        "rear_right": ("public", "rear"),
    }
    if stair_zone not in stair_zone_preferences:
        raise BuildingModelError(f"Unsupported staircase preferred zone: {stair_preferred_zone}.")
    stair_band, stair_depth = stair_zone_preferences[stair_zone]
    for room in room_items:
        if room["type"] == "stairwell":
            room["preferredBands"] = [stair_band]
            room["preferredDepths"] = [stair_depth]
    center_width = min(7.0, max(3.0, width_m * 0.39))
    side_width = (width_m - center_width) / 2.0
    middle_depth = min(5.0, max(2.5, depth_m * 0.357))
    front_depth = (depth_m - middle_depth) / 2.0
    if side_width <= 0 or front_depth <= 0:
        raise BuildingModelError("The footprint cannot be divided into usable public, private and circulation zones.")

    preset = "open_plan" if preferred_layout in {"open", "open_plan"} else "traditional"
    return {
        "units": "m",
        "footprint": {"kind": "rect", "min": [0, 0], "max": [width_m, depth_m]},
        "frontEdge": front_edge,
        "defaults": {"doorWidth": 0.9, "windowWidth": 1.5, "exteriorDoorWidth": 1.1},
        "bands": [
            {"id": "private", "targetWidth": side_width},
            {"id": "center", "targetWidth": center_width},
            {"id": "public", "targetWidth": side_width},
        ],
        "depths": [
            {"id": "front", "targetDepth": front_depth},
            {"id": "middle", "targetDepth": middle_depth},
            {"id": "rear", "targetDepth": front_depth},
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
