"""Host-neutral multi-storey building brief and geometry contract.

This v1 contract keeps site/land boundaries separate from the buildable footprint,
allows every level to carry its own room programme, and records areas in m² while
retaining mm as the CAD geometry unit. MEP routes are schematic coordination
geometry only; this contract does not calculate or certify services.
"""
from __future__ import annotations

import math
from typing import Any, Mapping

SCHEMA_VERSION = "2.0.0"
MAX_STOREYS = 12
MAX_ROOMS_PER_STOREY = 40
MAX_MEP_ROUTES = 300


class BuildingModelError(ValueError):
    pass


def _number(value: Any, name: str, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise BuildingModelError(f"{name} must be a number.")
    result = float(value)
    if not math.isfinite(result) or not minimum <= result <= maximum:
        raise BuildingModelError(f"{name} must be between {minimum:g} and {maximum:g}.")
    return result


def _point3(value: Any, name: str) -> list[float]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise BuildingModelError(f"{name} must contain exactly three coordinates in millimetres.")
    point = [_number(part, f"{name}[{i}]", -100_000, 100_000) for i, part in enumerate(value)]
    return point


def _rect(value: Any, name: str, max_width: float, max_depth: float) -> dict[str, float]:
    if not isinstance(value, Mapping):
        raise BuildingModelError(f"{name} must be an object.")
    x = _number(value.get("x_mm"), f"{name}.x_mm", 0, max_width)
    y = _number(value.get("y_mm"), f"{name}.y_mm", 0, max_depth)
    width = _number(value.get("width_mm"), f"{name}.width_mm", 900, max_width)
    depth = _number(value.get("depth_mm"), f"{name}.depth_mm", 900, max_depth)
    if x + width > max_width + 1e-6 or y + depth > max_depth + 1e-6:
        raise BuildingModelError(f"{name} extends outside the building footprint.")
    return {"x_mm": x, "y_mm": y, "width_mm": width, "depth_mm": depth}


def _check_no_overlaps(rooms: list[dict[str, Any]], storey_name: str) -> None:
    for index, first in enumerate(rooms):
        a = first["rect"]
        for second in rooms[index + 1:]:
            b = second["rect"]
            overlap_x = min(a["x_mm"] + a["width_mm"], b["x_mm"] + b["width_mm"]) - max(a["x_mm"], b["x_mm"])
            overlap_y = min(a["y_mm"] + a["depth_mm"], b["y_mm"] + b["depth_mm"]) - max(a["y_mm"], b["y_mm"])
            if overlap_x > 1e-6 and overlap_y > 1e-6:
                raise BuildingModelError(
                    f"Rooms '{first['name']}' and '{second['name']}' overlap on {storey_name}."
                )


def validate_building_model(spec: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(spec, Mapping) or spec.get("schema_version") != SCHEMA_VERSION:
        raise BuildingModelError(f"building model schema_version must be {SCHEMA_VERSION}.")
    if spec.get("units") != "mm":
        raise BuildingModelError("CAD coordinates must use millimetres; room areas are reported separately in m².")

    site = spec.get("site")
    if not isinstance(site, Mapping):
        raise BuildingModelError("A surveyed or user-supplied land/site boundary is required.")
    site_width = _number(site.get("width_mm"), "site.width_mm", 1_500, 1_000_000)
    site_depth = _number(site.get("depth_mm"), "site.depth_mm", 1_500, 1_000_000)
    setbacks = site.get("setbacks_mm", {})
    if not isinstance(setbacks, Mapping):
        raise BuildingModelError("site.setbacks_mm must be an object.")
    front = _number(setbacks.get("front", 0), "site.setbacks_mm.front", 0, site_depth)
    rear = _number(setbacks.get("rear", 0), "site.setbacks_mm.rear", 0, site_depth)
    left = _number(setbacks.get("left", 0), "site.setbacks_mm.left", 0, site_width)
    right = _number(setbacks.get("right", 0), "site.setbacks_mm.right", 0, site_width)

    footprint = spec.get("footprint")
    if not isinstance(footprint, Mapping):
        raise BuildingModelError("A separate building footprint is required; it must not be assumed equal to the land area.")
    fx = _number(footprint.get("x_mm"), "footprint.x_mm", left, site_width - right)
    fy = _number(footprint.get("y_mm"), "footprint.y_mm", front, site_depth - rear)
    fw = _number(footprint.get("width_mm"), "footprint.width_mm", 1_500, site_width)
    fd = _number(footprint.get("depth_mm"), "footprint.depth_mm", 1_500, site_depth)
    if fx + fw > site_width - right + 1e-6 or fy + fd > site_depth - rear + 1e-6:
        raise BuildingModelError("The building footprint violates the supplied land boundary or setbacks.")

    wall_thickness = _number(spec.get("wall_thickness_mm", 200), "wall_thickness_mm", 50, 1_000)
    default_wall_height = _number(spec.get("wall_height_mm", 3_000), "wall_height_mm", 2_000, 10_000)
    storeys_raw = spec.get("storeys")
    if not isinstance(storeys_raw, list) or not 1 <= len(storeys_raw) <= MAX_STOREYS:
        raise BuildingModelError(f"storeys must contain between 1 and {MAX_STOREYS} separately designed levels.")

    storeys: list[dict[str, Any]] = []
    storey_ids: set[str] = set()
    global_room_ids: set[str] = set()
    previous_elevation = -1.0
    previous_top = 0.0
    for index, raw_storey in enumerate(storeys_raw):
        if not isinstance(raw_storey, Mapping):
            raise BuildingModelError(f"storeys[{index}] must be an object.")
        storey_id = str(raw_storey.get("id", "")).strip()
        name = str(raw_storey.get("name", "")).strip()
        if not storey_id or storey_id in storey_ids:
            raise BuildingModelError("Every storey needs a unique, non-empty id.")
        if not name or len(name) > 80:
            raise BuildingModelError(f"storeys[{index}].name must contain 1 to 80 characters.")
        storey_ids.add(storey_id)
        elevation = _number(raw_storey.get("elevation_mm"), f"storeys[{index}].elevation_mm", 0, 100_000)
        if index == 0 and abs(elevation) > 1e-6:
            raise BuildingModelError("The first storey elevation must be 0 mm relative to the building datum.")
        if elevation <= previous_elevation or (index > 0 and elevation < previous_top - 1e-6):
            raise BuildingModelError(f"{name} overlaps the previous storey vertically or is out of order.")
        wall_height = _number(raw_storey.get("wall_height_mm", default_wall_height),
                              f"storeys[{index}].wall_height_mm", 2_000, 10_000)
        rooms_raw = raw_storey.get("rooms")
        if not isinstance(rooms_raw, list) or not 1 <= len(rooms_raw) <= MAX_ROOMS_PER_STOREY:
            raise BuildingModelError(f"{name} needs between 1 and {MAX_ROOMS_PER_STOREY} named rooms.")
        rooms: list[dict[str, Any]] = []
        room_ids: set[str] = set()
        for room_index, raw_room in enumerate(rooms_raw):
            if not isinstance(raw_room, Mapping):
                raise BuildingModelError(f"{name}.rooms[{room_index}] must be an object.")
            room_id = str(raw_room.get("id", "")).strip()
            room_name = str(raw_room.get("name", "")).strip()
            if not room_id or room_id in room_ids or f"{storey_id}:{room_id}" in global_room_ids:
                raise BuildingModelError(f"{name} has a missing or duplicate room id.")
            if not room_name or len(room_name) > 80:
                raise BuildingModelError(f"{name}.rooms[{room_index}].name must contain 1 to 80 characters.")
            room_ids.add(room_id)
            global_room_ids.add(f"{storey_id}:{room_id}")
            rect = _rect(raw_room.get("rect"), f"{name}.{room_name}.rect", fw, fd)
            area = rect["width_mm"] * rect["depth_mm"] / 1_000_000.0
            target = raw_room.get("target_area_m2")
            if target is not None:
                target = _number(target, f"{name}.{room_name}.target_area_m2", 1, 10_000)
                if abs(area - target) > max(0.02, target * 0.01):
                    raise BuildingModelError(
                        f"{name}.{room_name} geometry gives {area:.3f} m² but the requested area is {target:.3f} m²."
                    )
            rooms.append({
                "id": room_id,
                "name": room_name,
                "rect": rect,
                "area_m2": round(area, 3),
                "target_area_m2": target,
                "dimension_status": str(raw_room.get("dimension_status", "proposed")),
            })
        _check_no_overlaps(rooms, name)

        openings_raw = raw_storey.get("openings", [])
        if not isinstance(openings_raw, list) or len(openings_raw) > 200:
            raise BuildingModelError(f"{name}.openings must contain at most 200 doors/windows.")
        openings = []
        opening_ids: set[str] = set()
        for opening_index, raw_opening in enumerate(openings_raw):
            if not isinstance(raw_opening, Mapping):
                raise BuildingModelError(f"{name}.openings[{opening_index}] must be an object.")
            opening_id = str(raw_opening.get("id", "")).strip()
            kind = str(raw_opening.get("kind", "")).casefold()
            room_id = str(raw_opening.get("room_id", "")).strip()
            wall = str(raw_opening.get("wall", "")).casefold()
            if not opening_id or opening_id in opening_ids or kind not in {"door", "window"}:
                raise BuildingModelError(f"{name}.openings[{opening_index}] has an invalid id or kind.")
            if room_id not in room_ids or wall not in {"north", "south", "east", "west"}:
                raise BuildingModelError(f"{name}.openings[{opening_index}] must reference a room and one of its four walls.")
            width = _number(raw_opening.get("width_mm"), f"{name}.openings[{opening_index}].width_mm", 300, 4_000)
            height = _number(raw_opening.get("height_mm", 2_100 if kind == "door" else 1_200),
                             f"{name}.openings[{opening_index}].height_mm", 300, wall_height - 100)
            sill = _number(raw_opening.get("sill_height_mm", 0 if kind == "door" else 900),
                           f"{name}.openings[{opening_index}].sill_height_mm", 0, wall_height - height)
            offset = _number(raw_opening.get("offset_mm", 0), f"{name}.openings[{opening_index}].offset_mm", 0, max(fw, fd))
            room = next(item for item in rooms if item["id"] == room_id)
            wall_length = room["rect"]["width_mm"] if wall in {"north", "south"} else room["rect"]["depth_mm"]
            if offset + width > wall_length + 1e-6:
                raise BuildingModelError(f"{name}.{opening_id} does not fit on the selected room wall.")
            openings.append({
                "id": opening_id, "kind": kind, "room_id": room_id, "wall": wall,
                "width_mm": width, "height_mm": height, "sill_height_mm": sill,
                "offset_mm": offset, "dimension_status": str(raw_opening.get("dimension_status", "proposed")),
            })
            opening_ids.add(opening_id)

        storeys.append({
            "id": storey_id, "name": name, "elevation_mm": elevation,
            "wall_height_mm": wall_height, "wall_thickness_mm": wall_thickness,
            "rooms": rooms, "openings": openings,
            "floor_area_m2": round(sum(room["area_m2"] for room in rooms), 3),
        })
        previous_elevation = elevation
        previous_top = elevation + wall_height

    circulation = spec.get("vertical_circulation", {})
    if not isinstance(circulation, Mapping):
        raise BuildingModelError("vertical_circulation must be an object.")
    if len(storeys) > 1:
        kind = str(circulation.get("kind", "")).casefold()
        if kind not in {"stairs", "lift", "stairs_and_lift"}:
            raise BuildingModelError("A multi-storey building requires stairs, a lift or both in its design brief.")
        if kind in {"stairs", "stairs_and_lift"} and str(circulation.get("stair_type", "straight")).casefold() != "straight":
            raise BuildingModelError("This first native multi-storey builder supports straight stair flights only; other stair forms must not be guessed.")
        shaft = circulation.get("shaft_rect")
        if not isinstance(shaft, Mapping):
            raise BuildingModelError("Vertical circulation needs a dimensioned shaft_rect in millimetres.")
        shaft_rect = _rect(shaft, "vertical_circulation.shaft_rect", fw, fd)
        for floor in storeys:
            for room in floor["rooms"]:
                room_rect = room["rect"]
                overlap_x = min(
                    shaft_rect["x_mm"] + shaft_rect["width_mm"],
                    room_rect["x_mm"] + room_rect["width_mm"],
                ) - max(shaft_rect["x_mm"], room_rect["x_mm"])
                overlap_y = min(
                    shaft_rect["y_mm"] + shaft_rect["depth_mm"],
                    room_rect["y_mm"] + room_rect["depth_mm"],
                ) - max(shaft_rect["y_mm"], room_rect["y_mm"])
                if overlap_x > 1e-6 and overlap_y > 1e-6:
                    raise BuildingModelError(
                        f"The vertical circulation shaft overlaps '{room['name']}' on {floor['name']}."
                    )

    routes_raw = spec.get("mep_routes", [])
    if not isinstance(routes_raw, list) or len(routes_raw) > MAX_MEP_ROUTES:
        raise BuildingModelError(f"mep_routes must contain at most {MAX_MEP_ROUTES} route objects.")
    routes = []
    route_ids: set[str] = set()
    storey_by_id = {storey["id"]: storey for storey in storeys}
    for index, raw_route in enumerate(routes_raw):
        if not isinstance(raw_route, Mapping):
            raise BuildingModelError(f"mep_routes[{index}] must be an object.")
        route_id = str(raw_route.get("id", "")).strip()
        discipline = str(raw_route.get("discipline", "")).casefold()
        route_type = str(raw_route.get("route_type", "")).casefold()
        storey_id = str(raw_route.get("storey_id", "")).strip()
        if not route_id or route_id in route_ids:
            raise BuildingModelError("Each MEP route needs a unique non-empty id.")
        if discipline not in {"electrical", "mechanical", "plumbing"}:
            raise BuildingModelError(f"{route_id}.discipline must be electrical, mechanical or plumbing.")
        if route_type not in {"pipe", "duct", "conduit"}:
            raise BuildingModelError(f"{route_id}.route_type must be pipe, duct or conduit.")
        if storey_id not in storey_by_id:
            raise BuildingModelError(f"{route_id} references an unknown storey.")
        compatible = {
            "pipe": {"plumbing", "mechanical"},
            "duct": {"mechanical"},
            "conduit": {"electrical"},
        }
        if discipline not in compatible[route_type]:
            raise BuildingModelError(f"{route_id} route type {route_type} is not compatible with {discipline}.")
        points_raw = raw_route.get("points_mm")
        if not isinstance(points_raw, list) or len(points_raw) < 2 or len(points_raw) > 100:
            raise BuildingModelError(f"{route_id}.points_mm must contain 2 to 100 3D route points.")
        points = [_point3(point, f"{route_id}.points_mm[{point_index}]")
                  for point_index, point in enumerate(points_raw)]
        floor = storey_by_id[storey_id]
        top = floor["elevation_mm"] + floor["wall_height_mm"]
        for point in points:
            if not 0 <= point[0] <= fw or not 0 <= point[1] <= fd or not floor["elevation_mm"] <= point[2] <= top:
                raise BuildingModelError(f"{route_id} leaves the selected floor's building envelope or vertical range.")
        if any(math.dist(points[i], points[i - 1]) <= 1e-6 for i in range(1, len(points))):
            raise BuildingModelError(f"{route_id} contains consecutive duplicate route points.")
        if route_type in {"pipe", "conduit"}:
            size = _number(raw_route.get("diameter_mm"), f"{route_id}.diameter_mm", 10, 1_000)
            route = {"id": route_id, "discipline": discipline, "route_type": route_type,
                     "storey_id": storey_id, "system_name": str(raw_route.get("system_name", discipline))[:80],
                     "points_mm": points, "diameter_mm": size}
        else:
            width = _number(raw_route.get("width_mm"), f"{route_id}.width_mm", 50, 5_000)
            height = _number(raw_route.get("height_mm"), f"{route_id}.height_mm", 50, 5_000)
            route = {"id": route_id, "discipline": discipline, "route_type": route_type,
                     "storey_id": storey_id, "system_name": str(raw_route.get("system_name", discipline))[:80],
                     "points_mm": points, "width_mm": width, "height_mm": height}
        routes.append(route)
        route_ids.add(route_id)

    return {
        "schema_version": SCHEMA_VERSION,
        "units": "mm",
        "building_name": str(spec.get("building_name", "NextAI Building"))[:120],
        "building_type": str(spec.get("building_type", "residential"))[:80],
        "site": {
            "width_mm": site_width, "depth_mm": site_depth,
            "setbacks_mm": {"front": front, "rear": rear, "left": left, "right": right},
            "area_m2": round(site_width * site_depth / 1_000_000, 3),
        },
        "footprint": {"x_mm": fx, "y_mm": fy, "width_mm": fw, "depth_mm": fd,
                      "area_m2": round(fw * fd / 1_000_000, 3)},
        "wall_thickness_mm": wall_thickness,
        "storeys": storeys,
        "vertical_circulation": dict(circulation),
        "mep_routes": routes,
        "design_status": "schematic_proposal",
        "validation_notes": [
            "Room areas are calculated from editable rectangle dimensions and displayed in m².",
            "Each storey has an independent room programme and independent room coordinates.",
            "MEP routes are schematic native geometry only; sizing, circuiting, pressure loss, ventilation and code calculations are not included.",
            "No structural or building-services compliance is claimed.",
        ],
    }


def building_metrics(spec: Mapping[str, Any]) -> dict[str, Any]:
    model = validate_building_model(spec)
    return {
        "site_area_m2": model["site"]["area_m2"],
        "footprint_area_m2": model["footprint"]["area_m2"],
        "storey_count": len(model["storeys"]),
        "storey_floor_areas_m2": {storey["name"]: storey["floor_area_m2"] for storey in model["storeys"]},
        "total_room_area_m2": round(sum(storey["floor_area_m2"] for storey in model["storeys"]), 3),
        "room_area_schedule_m2": {
            storey["name"]: {room["name"]: room["area_m2"] for room in storey["rooms"]}
            for storey in model["storeys"]
        },
        "mep_route_count": len(model["mep_routes"]),
        "mep_disciplines": sorted({route["discipline"] for route in model["mep_routes"]}),
    }
