"""Shared multi-storey building contract and derived massing elevations.

The source of truth is a set of validated, millimetre-based floor plans plus
explicit vertical-circulation links. Elevations are derived from this same
building model; they are not independently redrawn. This first contract
produces massing elevations only, not facade detailing or code approvals.
"""
from __future__ import annotations

import math
from typing import Any, Mapping

from floorplan_contract import FloorPlanError, validate_floor_plan

SCHEMA_VERSION = "1.0.0"
MAX_LEVELS = 100
MAX_BUILDING_EDGE_MM = 100_000.0
STAIR_SHAPES = {"straight", "l", "dog_leg", "half_turn", "spiral"}
STAIR_SHAPE_ALIASES = {"u": "half_turn", "u_shaped": "half_turn", "u-shaped": "half_turn",
                       "dogleg": "dog_leg", "dog-legged": "dog_leg"}
ROOF_TYPES = {"flat", "gable", "hip", "shed", "mansard", "other"}
SERVICE_TYPES = {"architectural", "electrical", "mechanical", "plumbing"}


class BuildingModelError(ValueError):
    """Raised when a coordinated multi-storey model is incomplete or inconsistent."""


def _finite_number(value: Any, field: str, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise BuildingModelError(f"{field} must be a number in millimetres.")
    number = float(value)
    if not math.isfinite(number) or number < minimum or number > maximum:
        raise BuildingModelError(f"{field} must be between {minimum:g} and {maximum:g} mm.")
    return number


def _rect(value: Any, field: str, envelope_width: float, envelope_depth: float,
          minimum_edge: float = 1.0) -> dict[str, float]:
    if not isinstance(value, Mapping):
        raise BuildingModelError(f"{field} must be a rectangle object.")
    x = _finite_number(value.get("x_mm"), f"{field}.x_mm", 0, envelope_width)
    y = _finite_number(value.get("y_mm"), f"{field}.y_mm", 0, envelope_depth)
    width = _finite_number(value.get("width_mm"), f"{field}.width_mm", minimum_edge, envelope_width)
    depth = _finite_number(value.get("depth_mm"), f"{field}.depth_mm", minimum_edge, envelope_depth)
    if x + width > envelope_width + 1e-6 or y + depth > envelope_depth + 1e-6:
        raise BuildingModelError(f"{field} extends beyond the building footprint.")
    return {"x_mm": x, "y_mm": y, "width_mm": width, "depth_mm": depth}


def _overlap(a: Mapping[str, float], b: Mapping[str, float]) -> bool:
    return (
        min(a["x_mm"] + a["width_mm"], b["x_mm"] + b["width_mm"])
        - max(a["x_mm"], b["x_mm"]) > 1e-6
        and
        min(a["y_mm"] + a["depth_mm"], b["y_mm"] + b["depth_mm"])
        - max(a["y_mm"], b["y_mm"]) > 1e-6
    )


def validate_building_model(spec: Mapping[str, Any]) -> dict[str, Any]:
    """Validate levels, floor plans, stairs/lifts, roof and discipline prerequisites."""
    if not isinstance(spec, Mapping) or spec.get("schema_version") != SCHEMA_VERSION:
        raise BuildingModelError(f"building schema_version must be {SCHEMA_VERSION}.")
    if spec.get("units") != "mm":
        raise BuildingModelError("The building model must use millimetres.")

    building = spec.get("building")
    if not isinstance(building, Mapping):
        raise BuildingModelError("A building identity and footprint are required.")
    name = str(building.get("name", "NextAI Building")).strip()[:120]
    footprint = building.get("footprint")
    if not isinstance(footprint, Mapping):
        raise BuildingModelError("building.footprint is required.")
    width = _finite_number(footprint.get("width_mm"), "building.footprint.width_mm", 1500, MAX_BUILDING_EDGE_MM)
    depth = _finite_number(footprint.get("depth_mm"), "building.footprint.depth_mm", 1500, MAX_BUILDING_EDGE_MM)

    raw_levels = spec.get("levels")
    if not isinstance(raw_levels, list) or not 1 <= len(raw_levels) <= MAX_LEVELS:
        raise BuildingModelError(f"levels must contain between 1 and {MAX_LEVELS} storeys.")

    levels: list[dict[str, Any]] = []
    level_ids: set[str] = set()
    for index, raw in enumerate(raw_levels):
        if not isinstance(raw, Mapping):
            raise BuildingModelError(f"levels[{index}] must be an object.")
        level_id = str(raw.get("id", "")).strip()
        level_name = str(raw.get("name", "")).strip()
        if not level_id or level_id in level_ids:
            raise BuildingModelError(f"levels[{index}].id must be non-empty and unique.")
        if not level_name:
            raise BuildingModelError(f"levels[{index}].name is required.")
        level_ids.add(level_id)
        elevation = _finite_number(raw.get("elevation_mm"), f"levels[{index}].elevation_mm", 0, 1_000_000)
        # Distinguish the floor-to-floor datum interval from usable clear
        # ceiling height and the slab/services zone. Older 1.0.0 inputs that
        # only supply height_mm remain readable but are marked as legacy.
        explicit_vertical_dimensions = any(
            key in raw for key in (
                "floor_to_floor_height_mm", "clear_ceiling_height_mm",
                "slab_thickness_mm", "ceiling_service_zone_mm",
            )
        )
        floor_to_floor = _finite_number(
            raw.get("floor_to_floor_height_mm", raw.get("height_mm")),
            f"levels[{index}].floor_to_floor_height_mm", 2000, 20_000,
        )
        slab_thickness = _finite_number(
            raw.get("slab_thickness_mm", 0 if not explicit_vertical_dimensions else None),
            f"levels[{index}].slab_thickness_mm", 0, 1500,
        )
        service_zone = _finite_number(
            raw.get("ceiling_service_zone_mm", 0),
            f"levels[{index}].ceiling_service_zone_mm", 0, 3000,
        )
        clear_ceiling = _finite_number(
            raw.get("clear_ceiling_height_mm",
                    floor_to_floor - slab_thickness - service_zone),
            f"levels[{index}].clear_ceiling_height_mm", 1800, 15_000,
        )
        vertical_total = clear_ceiling + service_zone + slab_thickness
        if vertical_total > floor_to_floor + 1e-6:
            raise BuildingModelError(
                f"Level '{level_name}' clear ceiling ({clear_ceiling:g} mm), "
                f"ceiling service zone ({service_zone:g} mm) and slab ({slab_thickness:g} mm) "
                f"total {vertical_total:g} mm, exceeding its floor-to-floor height "
                f"of {floor_to_floor:g} mm."
            )
        if index == 0 and abs(elevation) > 1e-6:
            raise BuildingModelError("The first level must start at elevation 0 mm.")
        if index > 0:
            previous = levels[index - 1]
            expected = previous["elevation_mm"] + previous["floor_to_floor_height_mm"]
            if abs(elevation - expected) > 1.0:
                raise BuildingModelError(
                    f"Level '{level_name}' is not coordinated with the storey below; "
                    f"expected elevation {expected:g} mm, received {elevation:g} mm."
                )
        raw_plan = raw.get("floor_plan")
        if not isinstance(raw_plan, Mapping):
            raise BuildingModelError(f"Level '{level_name}' needs its own floor_plan.")
        try:
            plan = validate_floor_plan(raw_plan)
        except FloorPlanError as exc:
            raise BuildingModelError(f"Level '{level_name}' floor plan is invalid: {exc}") from exc

        # A level can have a smaller or offset slab plate than the overall
        # building envelope. Room geometry remains local to that level plate.
        plate_source = raw.get("floor_plate")
        if plate_source is None:
            plate_source = {
                "x_mm": 0, "y_mm": 0,
                "width_mm": plan["envelope"]["width_mm"],
                "depth_mm": plan["envelope"]["depth_mm"],
            }
        floor_plate = _rect(plate_source, f"levels[{index}].floor_plate", width, depth)
        if (abs(plan["envelope"]["width_mm"] - floor_plate["width_mm"]) > 1.0 or
                abs(plan["envelope"]["depth_mm"] - floor_plate["depth_mm"]) > 1.0):
            raise BuildingModelError(
                f"Level '{level_name}' floor_plan envelope must match its floor_plate dimensions."
            )

        # Preserve and validate explicit open-to-below areas separately from
        # rooms. They represent missing slab, not an occupied room.
        raw_voids = raw.get("voids", raw_plan.get("voids", []))
        if not isinstance(raw_voids, list):
            raise BuildingModelError(f"Level '{level_name}' voids must be a list.")
        voids = []
        void_ids: set[str] = set()
        for void_index, raw_void in enumerate(raw_voids):
            if not isinstance(raw_void, Mapping):
                raise BuildingModelError(f"Level '{level_name}' voids[{void_index}] must be an object.")
            void_id = str(raw_void.get("id", "")).strip()
            if not void_id or void_id in void_ids:
                raise BuildingModelError(f"Level '{level_name}' void IDs must be non-empty and unique.")
            void_ids.add(void_id)
            void_rect = _rect(
                raw_void.get("rect"), f"levels[{index}].voids[{void_index}].rect",
                floor_plate["width_mm"], floor_plate["depth_mm"], 100,
            )
            for room in plan["rooms"]:
                if _overlap(void_rect, room["rect"]):
                    raise BuildingModelError(
                        f"Open-to-below void '{void_id}' overlaps room '{room['name']}' on {level_name}."
                    )
            for previous in voids:
                if _overlap(void_rect, previous["rect"]):
                    raise BuildingModelError(f"Open-to-below void '{void_id}' overlaps another void.")
            voids.append({
                "id": void_id,
                "name": str(raw_void.get("name", "Open to below"))[:100],
                "kind": "open_to_below",
                "rect": void_rect,
            })

        if explicit_vertical_dimensions and plan["wall_height_mm"] > clear_ceiling + 1.0:
            raise BuildingModelError(
                f"Level '{level_name}' wall height ({plan['wall_height_mm']:g} mm) exceeds "
                f"its clear ceiling height ({clear_ceiling:g} mm)."
            )
        levels.append({
            "id": level_id,
            "name": level_name,
            "elevation_mm": elevation,
            # height_mm is retained as a compatibility alias only.
            "height_mm": floor_to_floor,
            "floor_to_floor_height_mm": floor_to_floor,
            "clear_ceiling_height_mm": clear_ceiling,
            "ceiling_service_zone_mm": service_zone,
            "slab_thickness_mm": slab_thickness,
            "vertical_dimensions_status": "explicit" if explicit_vertical_dimensions else "legacy_assumed",
            "floor_plate": floor_plate,
            "voids": voids,
            "floor_plan": plan,
        })

    raw_routes = spec.get("vertical_circulation", [])
    if not isinstance(raw_routes, list):
        raise BuildingModelError("vertical_circulation must be a list.")
    routes: list[dict[str, Any]] = []
    route_ids: set[str] = set()
    connected_pairs: set[tuple[str, str]] = set()
    for index, raw in enumerate(raw_routes):
        if not isinstance(raw, Mapping):
            raise BuildingModelError(f"vertical_circulation[{index}] must be an object.")
        route_id = str(raw.get("id", "")).strip()
        kind = str(raw.get("kind", "")).casefold()
        if not route_id or route_id in route_ids:
            raise BuildingModelError(f"vertical_circulation[{index}].id must be unique.")
        if kind not in {"staircase", "elevator"}:
            raise BuildingModelError(f"Vertical route '{route_id}' must be a staircase or elevator.")
        route_ids.add(route_id)
        lower_id = str(raw.get("lower_level_id", ""))
        upper_id = str(raw.get("upper_level_id", ""))
        level_index = {level["id"]: i for i, level in enumerate(levels)}
        if lower_id not in level_index or upper_id not in level_index:
            raise BuildingModelError(f"Vertical route '{route_id}' refers to an unknown level.")
        if level_index[upper_id] != level_index[lower_id] + 1:
            raise BuildingModelError(
                f"Vertical route '{route_id}' must connect two adjacent levels, not skip a storey."
            )
        footprint_rect = _rect(raw.get("footprint"), f"vertical_circulation[{index}].footprint", width, depth, 900)
        opening_rect = _rect(raw.get("opening"), f"vertical_circulation[{index}].opening", width, depth, 900)
        if (
            opening_rect["x_mm"] < footprint_rect["x_mm"] - 1e-6
            or opening_rect["y_mm"] < footprint_rect["y_mm"] - 1e-6
            or opening_rect["x_mm"] + opening_rect["width_mm"] > footprint_rect["x_mm"] + footprint_rect["width_mm"] + 1e-6
            or opening_rect["y_mm"] + opening_rect["depth_mm"] > footprint_rect["y_mm"] + footprint_rect["depth_mm"] + 1e-6
        ):
            raise BuildingModelError(f"Vertical opening for '{route_id}' must fit inside its circulation footprint.")
        clear_width = _finite_number(raw.get("clear_width_mm"), f"vertical_circulation[{index}].clear_width_mm", 900 if kind == "staircase" else 1200, 5000)
        shape = str(raw.get("shape", "")).casefold()
        shape = STAIR_SHAPE_ALIASES.get(shape, shape)
        if kind == "staircase" and shape not in STAIR_SHAPES:
            raise BuildingModelError(
                f"Staircase '{route_id}' needs a supported shape: straight, L, dog_leg, half_turn or spiral."
            )
        lower_level = levels[level_index[lower_id]]
        upper_level = levels[level_index[upper_id]]
        lower_plate = lower_level["floor_plate"]
        if (footprint_rect["x_mm"] < lower_plate["x_mm"] - 1e-6 or
                footprint_rect["y_mm"] < lower_plate["y_mm"] - 1e-6 or
                footprint_rect["x_mm"] + footprint_rect["width_mm"] > lower_plate["x_mm"] + lower_plate["width_mm"] + 1e-6 or
                footprint_rect["y_mm"] + footprint_rect["depth_mm"] > lower_plate["y_mm"] + lower_plate["depth_mm"] + 1e-6):
            raise BuildingModelError(
                f"Vertical circulation '{route_id}' is not contained by the lower floor plate on {lower_level['name']}."
            )
        # A stepped-back upper floor need not cover the entire lower stair
        # flight. Only the actual slab opening at the upper landing must be
        # inside the upper floor plate. This permits a smaller/offset upper
        # storey while retaining a physically coordinated stair arrival.
        upper_plate = upper_level["floor_plate"]
        if (opening_rect["x_mm"] < upper_plate["x_mm"] - 1e-6 or
                opening_rect["y_mm"] < upper_plate["y_mm"] - 1e-6 or
                opening_rect["x_mm"] + opening_rect["width_mm"] > upper_plate["x_mm"] + upper_plate["width_mm"] + 1e-6 or
                opening_rect["y_mm"] + opening_rect["depth_mm"] > upper_plate["y_mm"] + upper_plate["depth_mm"] + 1e-6):
            raise BuildingModelError(
                f"Vertical opening for '{route_id}' must fall within the upper floor slab plate on {upper_level['name']}."
            )
        lower_rooms = lower_level["floor_plan"]["rooms"]
        for room in lower_rooms:
            global_room = {
                "x_mm": room["rect"]["x_mm"] + lower_plate["x_mm"],
                "y_mm": room["rect"]["y_mm"] + lower_plate["y_mm"],
                "width_mm": room["rect"]["width_mm"],
                "depth_mm": room["rect"]["depth_mm"],
            }
            if _overlap(footprint_rect, global_room):
                raise BuildingModelError(
                    f"Vertical circulation '{route_id}' overlaps room '{room['name']}' on lower level {lower_level['name']}."
                )
        upper_rooms = upper_level["floor_plan"]["rooms"]
        for room in upper_rooms:
            global_room = {
                "x_mm": room["rect"]["x_mm"] + upper_plate["x_mm"],
                "y_mm": room["rect"]["y_mm"] + upper_plate["y_mm"],
                "width_mm": room["rect"]["width_mm"],
                "depth_mm": room["rect"]["depth_mm"],
            }
            if _overlap(opening_rect, global_room):
                raise BuildingModelError(
                    f"Vertical opening for '{route_id}' overlaps room '{room['name']}' on upper level {upper_level['name']}."
                )
        pair = (lower_id, upper_id)
        if pair in connected_pairs:
            # Multiple stairs/lifts can serve one pair, but the route identity remains explicit.
            pass
        connected_pairs.add(pair)
        routes.append({
            "id": route_id,
            "kind": kind,
            "shape": shape if kind == "staircase" else "not_applicable",
            "lower_level_id": lower_id,
            "upper_level_id": upper_id,
            "footprint": footprint_rect,
            "opening": opening_rect,
            "clear_width_mm": clear_width,
        })

    if len(levels) > 1:
        for index in range(len(levels) - 1):
            lower_id = levels[index]["id"]
            upper_id = levels[index + 1]["id"]
            pair_routes = [route for route in routes
                           if route["lower_level_id"] == lower_id and route["upper_level_id"] == upper_id]
            if not any(route["kind"] == "staircase" for route in pair_routes):
                raise BuildingModelError(
                    f"No staircase connects {levels[index]['name']} to {levels[index + 1]['name']}; "
                    "a lift alone does not satisfy the required stair connection."
                )

    roof = spec.get("roof")
    if not isinstance(roof, Mapping):
        raise BuildingModelError("A roof definition is required.")
    roof_type = str(roof.get("type", "")).casefold()
    if roof_type not in ROOF_TYPES:
        raise BuildingModelError(f"Unsupported roof type: {roof_type!r}.")
    roof_height = _finite_number(roof.get("height_mm", 0), "roof.height_mm", 0, 30_000)
    if roof_type != "flat" and roof_height <= 0:
        raise BuildingModelError("A pitched or shaped roof requires an explicit positive rise/height.")

    engineering = spec.get("engineering", {})
    if not isinstance(engineering, Mapping):
        raise BuildingModelError("engineering must be an object.")
    requested = engineering.get("services_requested", ["architectural"])
    if not isinstance(requested, list) or not requested:
        raise BuildingModelError("engineering.services_requested must be a non-empty list.")
    services = {str(item).casefold() for item in requested}
    if not services.issubset(SERVICE_TYPES):
        raise BuildingModelError("engineering.services_requested contains an unsupported discipline.")
    jurisdiction = engineering.get("jurisdiction")
    if services - {"architectural"}:
        if not isinstance(jurisdiction, Mapping):
            raise BuildingModelError("MEP outputs require a declared code jurisdiction.")
        if not str(jurisdiction.get("country", "")).strip() or not str(jurisdiction.get("code", "")).strip():
            raise BuildingModelError("Engineering jurisdiction needs both country and governing code/standard.")

    return {
        "schema_version": SCHEMA_VERSION,
        "units": "mm",
        "building": {"name": name, "footprint": {"width_mm": width, "depth_mm": depth}},
        "levels": levels,
        "vertical_circulation": routes,
        "roof": {"type": roof_type, "height_mm": roof_height},
        "engineering": {
            "scope": "architectural_cad_bim_and_mep_only",
            "services_requested": sorted(services),
            "jurisdiction": dict(jurisdiction) if isinstance(jurisdiction, Mapping) else None,
        },
    }


def derive_massing_elevations(spec: Mapping[str, Any]) -> dict[str, Any]:
    """Derive four envelope elevations from the validated shared level model.

    The returned outlines show storey datums and roof rise. They deliberately
    do not invent doors, windows, facade materials or structural members.
    """
    model = validate_building_model(spec)
    width = model["building"]["footprint"]["width_mm"]
    depth = model["building"]["footprint"]["depth_mm"]
    top_of_walls = model["levels"][-1]["elevation_mm"] + model["levels"][-1]["floor_to_floor_height_mm"]
    total_height = top_of_walls + model["roof"]["height_mm"]
    datums = [
        {"level_id": level["id"], "name": level["name"], "elevation_mm": level["elevation_mm"]}
        for level in model["levels"]
    ]
    views = []
    roof_type = model["roof"]["type"]
    roof_rise = model["roof"]["height_mm"]
    if roof_type not in {"flat", "gable"}:
        raise BuildingModelError(
            f"Elevation geometry for roof type '{roof_type}' is not implemented. "
            "Use a flat or gable roof, or add explicit roof geometry before deriving elevations."
        )

    for name, span in (("front", width), ("rear", width), ("left", depth), ("right", depth)):
        if roof_type == "gable" and name in {"front", "rear"}:
            outline = [
                [0.0, 0.0],
                [span, 0.0],
                [span, top_of_walls],
                [span / 2.0, total_height],
                [0.0, top_of_walls],
                [0.0, 0.0],
            ]
        elif roof_type == "gable":
            # The gable ridge runs along the building depth, so it is level
            # across the left/right side elevations.
            outline = [
                [0.0, 0.0],
                [span, 0.0],
                [span, total_height],
                [0.0, total_height],
                [0.0, 0.0],
            ]
        else:
            # A flat roof may have a parapet/upstand when roof_height_mm > 0.
            outline = [
                [0.0, 0.0],
                [span, 0.0],
                [span, total_height],
                [0.0, total_height],
                [0.0, 0.0],
            ]
        floor_plate_faces = []
        for level in model["levels"]:
            plate = level["floor_plate"]
            start = plate["x_mm"] if name in {"front", "rear"} else plate["y_mm"]
            face_span = plate["width_mm"] if name in {"front", "rear"} else plate["depth_mm"]
            floor_plate_faces.append({
                "level_id": level["id"],
                "level_name": level["name"],
                "start_mm": start,
                "end_mm": start + face_span,
                "bottom_elevation_mm": level["elevation_mm"],
                "top_elevation_mm": level["elevation_mm"] + level["floor_to_floor_height_mm"],
                "clear_ceiling_height_mm": level["clear_ceiling_height_mm"],
                "slab_thickness_mm": level["slab_thickness_mm"],
                "setback_from_reference_edge_mm": start,
                "floor_plate_rect_mm": dict(plate),
            })
        open_to_below = []
        for level in model["levels"]:
            plate = level["floor_plate"]
            for void in level["voids"]:
                rect = void["rect"]
                open_to_below.append({
                    "level_id": level["id"],
                    "void_id": void["id"],
                    "name": void["name"],
                    "rect_global_mm": {
                        "x_mm": rect["x_mm"] + plate["x_mm"],
                        "y_mm": rect["y_mm"] + plate["y_mm"],
                        "width_mm": rect["width_mm"],
                        "depth_mm": rect["depth_mm"],
                    },
                })
        views.append({
            "view": name,
            "width_mm": span,
            "height_mm": total_height,
            "wall_top_elevation_mm": top_of_walls,
            "roof_type": roof_type,
            "roof_rise_mm": roof_rise,
            "level_datums": datums,
            "floor_plate_faces": floor_plate_faces,
            "open_to_below_voids": open_to_below,
            "outline_mm": outline,
            "scope": "massing envelope with per-storey floor-plate setbacks and explicit open-to-below zones; facade openings/details are separate",
        })
    return {
        "schema_version": SCHEMA_VERSION,
        "units": "mm",
        "building_name": model["building"]["name"],
        "source_of_truth": "validated multi-storey building model",
        "elevation_views": views,
        "total_height_mm": total_height,
    }
