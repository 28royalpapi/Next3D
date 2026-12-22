"""Topology checks for realistic residential floor-plan access and openings.

This is a geometric quality gate, not a building-code or structural-design check.
Coordinates and opening offsets are millimetres, matching floorplan_contract.py.
"""
from __future__ import annotations

from collections import deque
from typing import Any, Mapping

from floorplan_contract import FloorPlanError, validate_floor_plan


BEDROOM_TYPES = {"bedroom", "master_bedroom"}
HABITABLE_TYPES = {
    "bedroom", "master_bedroom", "living", "living_room", "lounge",
    "family_lounge", "kitchen", "dining", "dining_room", "bathroom",
    "ensuite", "ensuite_bathroom", "toilet", "wc", "corridor",
    "hall", "lobby", "entry_hall", "stair_hall", "study", "office",
}
NON_HABITABLE_TYPES = {
    "shaft", "void", "open_to_below", "store", "storage", "plant_room",
    "service", "service_zone", "balcony", "patio", "terrace", "garage",
}


def _side(room: Mapping[str, Any], wall: str) -> tuple[str, float, float, float]:
    rect = room["rect"]
    x = float(rect["x_mm"])
    y = float(rect["y_mm"])
    width = float(rect["width_mm"])
    depth = float(rect["depth_mm"])
    if wall in {"north", "south"}:
        return "horizontal", y + depth if wall == "north" else y, x, x + width
    return "vertical", x + width if wall == "east" else x, y, y + depth


def _external(side: tuple[str, float, float, float], envelope: Mapping[str, Any]) -> bool:
    axis, coordinate, _, _ = side
    width = float(envelope["width_mm"])
    depth = float(envelope["depth_mm"])
    limit = depth if axis == "horizontal" else width
    return abs(coordinate) <= 1.0 or abs(coordinate - limit) <= 1.0


def _touching_door_neighbour(
    room: Mapping[str, Any],
    opening: Mapping[str, Any],
    other: Mapping[str, Any],
) -> bool:
    side = _side(room, str(opening["wall"]))
    axis, coordinate, start, end = side
    opposite = {"north": "south", "south": "north", "east": "west", "west": "east"}[
        str(opening["wall"])
    ]
    other_axis, other_coordinate, other_start, other_end = _side(other, opposite)
    if axis != other_axis or abs(coordinate - other_coordinate) > 1.0:
        return False
    shared_start = max(start, other_start)
    shared_end = min(end, other_end)
    if shared_end - shared_start <= 1.0:
        return False
    offset = float(opening["offset_mm"])
    door_start = start + offset
    door_end = door_start + float(opening["width_mm"])
    return door_start >= shared_start - 1.0 and door_end <= shared_end + 1.0


def _window_is_external(
    room: Mapping[str, Any],
    opening: Mapping[str, Any],
    envelope: Mapping[str, Any],
) -> bool:
    return _external(_side(room, str(opening["wall"])), envelope)


def validate_residential_topology(
    plan: Mapping[str, Any],
    *,
    expected_entry_count: int = 1,
    entry_name_prefixes: list[str] | None = None,
    require_bedroom_exterior_windows: bool = True,
) -> dict[str, Any]:
    """Validate exterior entry, door-connected circulation and bedroom windows.

    Every marked entry must have a door to the outside. Doors between rooms must
    lie completely within a shared wall segment. Every habitable room must be
    reachable from an entry. An optional unit-prefix list enforces independent
    apartment circulation and prevents doors between apartment groups.
    """
    try:
        clean = validate_floor_plan(plan)
    except FloorPlanError:
        raise
    rooms = clean["rooms"]
    envelope = clean["envelope"]
    by_id = {room["id"]: room for room in rooms}
    entries = [room for room in rooms if room.get("is_entry") is True]
    if len(entries) != expected_entry_count:
        raise FloorPlanError(
            f"Expected {expected_entry_count} explicitly marked entry room(s); found {len(entries)}."
        )

    prefixes = [str(item).strip().casefold() for item in (entry_name_prefixes or [])]
    if prefixes and len(prefixes) != expected_entry_count:
        raise FloorPlanError("entry_name_prefixes must match expected_entry_count.")
    entry_by_prefix: dict[str, str] = {}
    for prefix in prefixes:
        matches = [
            room for room in entries
            if str(room["name"]).casefold().startswith(prefix)
        ]
        if len(matches) != 1:
            raise FloorPlanError(
                f"Apartment group '{prefix}' must have exactly one marked entry room."
            )
        entry_by_prefix[prefix] = matches[0]["id"]

    room_prefix: dict[str, str] = {}
    if prefixes:
        for room in rooms:
            matching = [prefix for prefix in prefixes if str(room["name"]).casefold().startswith(prefix)]
            if len(matching) != 1:
                raise FloorPlanError(
                    f"Every apartment room must begin with exactly one unit prefix; '{room['name']}' does not."
                )
            room_prefix[room["id"]] = matching[0]

    graph: dict[str, set[str]] = {room["id"]: set() for room in rooms}
    external_entry_ids: set[str] = set()
    valid_internal_doors = 0
    for opening in clean["openings"]:
        if opening["kind"] != "door":
            continue
        room = by_id[opening["room_id"]]
        side = _side(room, opening["wall"])
        neighbours = [
            other for other in rooms
            if other["id"] != room["id"]
            and _touching_door_neighbour(room, opening, other)
        ]
        if neighbours:
            if len(neighbours) > 1:
                raise FloorPlanError(
                    f"Door '{opening['id']}' overlaps more than one adjoining room boundary."
                )
            other = neighbours[0]
            if prefixes and room_prefix[room["id"]] != room_prefix[other["id"]]:
                raise FloorPlanError(
                    f"Door '{opening['id']}' connects two independent apartment groups."
                )
            graph[room["id"]].add(other["id"])
            graph[other["id"]].add(room["id"])
            valid_internal_doors += 1
        elif _external(side, envelope):
            if room.get("is_entry") is True:
                external_entry_ids.add(room["id"])
        else:
            raise FloorPlanError(
                f"Door '{opening['id']}' is neither on an exterior boundary nor connected to an adjoining room."
            )

    missing_external_entries = {room["id"] for room in entries} - external_entry_ids
    if missing_external_entries:
        raise FloorPlanError(
            "Every marked building/apartment entry must contain a door opening to the exterior; "
            f"missing for {sorted(missing_external_entries)}."
        )

    habitable = [
        room for room in rooms
        if str(room.get("space_type", "")).casefold() in HABITABLE_TYPES
        and str(room.get("space_type", "")).casefold() not in NON_HABITABLE_TYPES
    ]
    if not habitable:
        raise FloorPlanError("The floor plan contains no recognised habitable or circulation spaces.")

    def reachable(start_id: str) -> set[str]:
        seen = {start_id}
        queue = deque([start_id])
        while queue:
            current = queue.popleft()
            for neighbour in graph[current] - seen:
                seen.add(neighbour)
                queue.append(neighbour)
        return seen

    if prefixes:
        reachable_by_unit = {
            prefix: reachable(entry_by_prefix[prefix])
            for prefix in prefixes
        }
        for room in habitable:
            prefix = room_prefix[room["id"]]
            if room["id"] not in reachable_by_unit[prefix]:
                raise FloorPlanError(
                    f"Room '{room['name']}' has no door-connected route from its own apartment entry."
                )
        accessible = set().union(*reachable_by_unit.values())
    else:
        accessible = reachable(entries[0]["id"])
        inaccessible = [room["name"] for room in habitable if room["id"] not in accessible]
        if inaccessible:
            raise FloorPlanError(
                "Habitable rooms are disconnected from the main entrance by doors/circulation: "
                + ", ".join(inaccessible)
            )

    bedroom_ids = {
        room["id"] for room in rooms
        if str(room.get("space_type", "")).casefold() in BEDROOM_TYPES
    }
    windowed_bedrooms: set[str] = set()
    if require_bedroom_exterior_windows:
        for opening in clean["openings"]:
            if opening["kind"] != "window" or opening["room_id"] not in bedroom_ids:
                continue
            room = by_id[opening["room_id"]]
            if _window_is_external(room, opening, envelope):
                windowed_bedrooms.add(room["id"])
        missing = bedroom_ids - windowed_bedrooms
        if missing:
            names = [by_id[item]["name"] for item in sorted(missing)]
            raise FloorPlanError(
                "Every bedroom must have at least one window on a true exterior wall; missing: "
                + ", ".join(names)
            )

    for room in rooms:
        kind = str(room.get("space_type", "")).casefold()
        is_ensuite = kind in {"ensuite", "ensuite_bathroom"} or "ensuite" in str(room["name"]).casefold()
        if not is_ensuite:
            continue

        served_bedroom_id = room.get("ensuite_for_room_id")
        if served_bedroom_id:
            served_bedroom = by_id.get(str(served_bedroom_id))
            if served_bedroom is None:
                raise FloorPlanError(
                    f"En-suite '{room['name']}' references unknown bedroom '{served_bedroom_id}'."
                )
            if str(served_bedroom.get("space_type", "")).casefold() not in BEDROOM_TYPES:
                raise FloorPlanError(
                    f"En-suite '{room['name']}' must reference a bedroom, not '{served_bedroom['name']}'."
                )
            if served_bedroom["id"] not in graph[room["id"]]:
                raise FloorPlanError(
                    f"En-suite '{room['name']}' must connect directly to its designated bedroom "
                    f"'{served_bedroom['name']}'."
                )
        else:
            adjacent_bedrooms = [
                other for other in rooms
                if str(other.get("space_type", "")).casefold() in BEDROOM_TYPES
                and other["id"] in graph[room["id"]]
            ]
            if len(adjacent_bedrooms) != 1:
                raise FloorPlanError(
                    f"En-suite '{room['name']}' must connect directly to exactly one bedroom; "
                    "set ensuite_for_room_id when a floor contains multiple suites."
                )

    plate = clean.get("floor_plate") or {
        "width_mm": envelope["width_mm"], "depth_mm": envelope["depth_mm"]
    }
    gross_area = float(plate["width_mm"]) * float(plate["depth_mm"]) / 1_000_000.0
    scheduled_area = sum(
        float(room["rect"]["width_mm"]) * float(room["rect"]["depth_mm"]) / 1_000_000.0
        for room in rooms
    )
    if scheduled_area > gross_area + 1e-6:
        raise FloorPlanError("Scheduled room area exceeds the usable building floor plate.")

    return {
        "status": "PASS",
        "entry_room_ids": sorted(room["id"] for room in entries),
        "external_entry_door_count": len(external_entry_ids),
        "internal_door_connections": valid_internal_doors,
        "accessible_habitable_room_count": sum(room["id"] in accessible for room in habitable),
        "habitable_room_count": len(habitable),
        "bedroom_count": len(bedroom_ids),
        "bedrooms_with_exterior_windows": len(windowed_bedrooms),
        "gross_floor_plate_area_m2": round(gross_area, 3),
        "scheduled_room_area_m2": round(scheduled_area, 3),
        "unallocated_area_m2": round(max(0.0, gross_area - scheduled_area), 3),
    }
