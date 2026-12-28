"""Rule-based proposed MEP device placement and schematic routing.

This module turns an approved architectural room schedule into an editable
schematic MEP proposal. It is deliberately NOT a code-compliant engineering
design engine: device spacing, circuits, loads, cable/duct/pipe sizes, gradients,
fire requirements, coordination and jurisdictional compliance need review by
the responsible building-services professionals.
"""
from __future__ import annotations

import math
import re
from typing import Any, Mapping, Sequence

from floorplan_contract import validate_floor_plan, FloorPlanError
from mep_drawing_generator import generate_mep_drawing, MEPDrawingError


class MEPAutoLayoutError(ValueError):
    pass


def _slug(value: str) -> str:
    value = re.sub(r"[^a-zA-Z0-9_-]+", "-", value.strip()).strip("-").lower()
    return value or "space"


def _room_kind(room: Mapping[str, Any]) -> str:
    value = (str(room.get("room_type", "")) + " " +
             str(room.get("name", "")) + " " +
             str(room.get("id", ""))).casefold()
    if any(x in value for x in ("ensuite", "en-suite", "bathroom", "washroom", "toilet", "wc", "shower")):
        return "bathroom"
    if any(x in value for x in ("kitchen", "pantry", "scullery")):
        return "kitchen"
    if any(x in value for x in ("laundry", "utility", "wash area")):
        return "utility"
    if any(x in value for x in ("bedroom", "master bedroom", "guest room")):
        return "bedroom"
    if any(x in value for x in ("living", "lounge", "sitting", "family room")):
        return "living"
    if "dining" in value:
        return "dining"
    if any(x in value for x in ("hall", "corridor", "passage", "foyer", "lobby")):
        return "circulation"
    if any(x in value for x in ("plant", "mechanical", "service room", "pump room")):
        return "plant"
    return "other"


def _point_in_room(room: Mapping[str, Any], fx: float = 0.5, fy: float = 0.5) -> dict[str, float]:
    rect = room["rect"]
    width = float(rect["width_mm"])
    depth = float(rect["depth_mm"])
    # Keep symbols away from room boundaries and retain a minimum 150 mm edge margin.
    mx = min(300.0, width * 0.15)
    my = min(300.0, depth * 0.15)
    if width <= 2 * mx or depth <= 2 * my:
        raise MEPAutoLayoutError(
            f"Room '{room['name']}' is too small for a reliable schematic device-placement margin."
        )
    x = float(rect["x_mm"]) + mx + (width - 2 * mx) * min(1.0, max(0.0, fx))
    y = float(rect["y_mm"]) + my + (depth - 2 * my) * min(1.0, max(0.0, fy))
    return {"x_mm": round(x, 1), "y_mm": round(y, 1)}


def _distributed_points(room: Mapping[str, Any], count: int) -> list[dict[str, float]]:
    if isinstance(count, bool) or not isinstance(count, int) or count < 0 or count > 100:
        raise MEPAutoLayoutError("Device counts must be integers from 0 to 100.")
    if count == 0:
        return []
    cols = math.ceil(math.sqrt(count))
    rows = math.ceil(count / cols)
    points: list[dict[str, float]] = []
    for index in range(count):
        row, col = divmod(index, cols)
        fx = (col + 1) / (cols + 1)
        fy = (row + 1) / (rows + 1)
        points.append(_point_in_room(room, fx, fy))
    return points


def _positive_count(overrides: Any, room_id: str, default: int, label: str) -> int:
    value = overrides.get(room_id, default) if isinstance(overrides, Mapping) else default
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100:
        raise MEPAutoLayoutError(f"{label} for room '{room_id}' must be an integer from 0 to 100.")
    return value


def _default_lighting_count(room: Mapping[str, Any], kind: str) -> int:
    rect = room["rect"]
    area = float(rect["width_mm"]) * float(rect["depth_mm"]) / 1_000_000
    target_area = 12.0 if kind == "kitchen" else 16.0 if kind in {"living", "dining"} else 18.0
    if kind == "circulation":
        target_area = 24.0
    return max(1, min(12, math.ceil(area / target_area)))


def _default_socket_count(room: Mapping[str, Any], kind: str) -> int:
    rect = room["rect"]
    area = float(rect["width_mm"]) * float(rect["depth_mm"]) / 1_000_000
    target_area = 8.0 if kind == "kitchen" else 10.0 if kind in {"living", "bedroom"} else 16.0
    return max(1, min(16, math.ceil(area / target_area)))


def _manhattan_route(start: Mapping[str, float], end: Mapping[str, float]) -> list[dict[str, float]]:
    a = {"x_mm": float(start["x_mm"]), "y_mm": float(start["y_mm"])}
    b = {"x_mm": float(end["x_mm"]), "y_mm": float(end["y_mm"])}
    corner = {"x_mm": b["x_mm"], "y_mm": a["y_mm"]}
    if abs(a["x_mm"] - b["x_mm"]) < 1.0 or abs(a["y_mm"] - b["y_mm"]) < 1.0:
        return [a, b]
    return [a, corner, b]


def _lookup_room(rooms: Mapping[str, Mapping[str, Any]], room_id: Any, field: str) -> Mapping[str, Any]:
    key = str(room_id or "").strip()
    if key not in rooms:
        raise MEPAutoLayoutError(f"{field} must identify an existing architectural room.")
    return rooms[key]


def _new_device(
    devices: list[dict[str, Any]], *,
    device_id: str, kind: str, room: Mapping[str, Any],
    point: Mapping[str, float], label: str | None = None,
) -> None:
    devices.append({
        "id": device_id,
        "kind": kind,
        "room_id": str(room["id"]),
        **dict(point),
        "label": label or kind.replace("_", " ").title(),
        "annotation": "Proposed schematic position; verify against room use and applicable standards.",
    })


def _new_route(
    routes: list[dict[str, Any]], *,
    route_id: str, kind: str, start_id: str, end_id: str,
    start: Mapping[str, float], end: Mapping[str, float], label: str | None = None,
) -> None:
    routes.append({
        "id": route_id,
        "kind": kind,
        "from_device_id": start_id,
        "to_device_id": end_id,
        "points": _manhattan_route(start, end),
        "label": label or kind.replace("_", " ").title(),
    })


def _build_electrical(
    rooms: Mapping[str, Mapping[str, Any]], brief: Mapping[str, Any],
) -> dict[str, Any]:
    db_room = _lookup_room(rooms, brief.get("distribution_board_room_id"), "electrical.distribution_board_room_id")
    lighting_overrides = brief.get("lighting_points_by_room", {})
    socket_overrides = brief.get("socket_outlets_by_room", {})
    devices: list[dict[str, Any]] = []
    routes: list[dict[str, Any]] = []

    db_id = "el-main-distribution-board"
    db_point = _point_in_room(db_room, 0.18, 0.82)
    _new_device(devices, device_id=db_id, kind="distribution_board", room=db_room,
                point=db_point, label="Main distribution board")

    for room in rooms.values():
        kind = _room_kind(room)
        if kind in {"plant", "other"}:
            continue
        light_count = _positive_count(
            lighting_overrides, str(room["id"]), _default_lighting_count(room, kind), "Lighting point count"
        )
        socket_count = _positive_count(
            socket_overrides, str(room["id"]), _default_socket_count(room, kind), "Socket outlet count"
        )
        for index, point in enumerate(_distributed_points(room, light_count), start=1):
            device_id = f"el-light-{_slug(str(room['id']))}-{index}"
            _new_device(devices, device_id=device_id, kind="lighting_point", room=room, point=point)
            _new_route(
                routes, route_id=f"el-light-circuit-{_slug(str(room['id']))}-{index}",
                kind="lighting_circuit", start_id=db_id, end_id=device_id,
                start=db_point, end=point,
            )
        for index, point in enumerate(_distributed_points(room, socket_count), start=1):
            device_id = f"el-socket-{_slug(str(room['id']))}-{index}"
            _new_device(devices, device_id=device_id, kind="socket_outlet", room=room, point=point)
            _new_route(
                routes, route_id=f"el-power-circuit-{_slug(str(room['id']))}-{index}",
                kind="power_circuit", start_id=db_id, end_id=device_id,
                start=db_point, end=point,
            )
    return {"devices": devices, "routes": routes}


def _build_mechanical(
    rooms: Mapping[str, Mapping[str, Any]], brief: Mapping[str, Any],
) -> dict[str, Any]:
    plant = _lookup_room(rooms, brief.get("mechanical_plant_room_id"), "mechanical.mechanical_plant_room_id")
    explicit_supply = brief.get("supply_rooms")
    explicit_extract = brief.get("extract_rooms")
    if explicit_supply is not None and not isinstance(explicit_supply, list):
        raise MEPAutoLayoutError("mechanical.supply_rooms must be a list of room IDs.")
    if explicit_extract is not None and not isinstance(explicit_extract, list):
        raise MEPAutoLayoutError("mechanical.extract_rooms must be a list of room IDs.")
    supply_rooms = [
        _lookup_room(rooms, key, "mechanical.supply_rooms")
        for key in explicit_supply
    ] if isinstance(explicit_supply, list) else [
        room for room in rooms.values() if _room_kind(room) in {"living", "bedroom", "dining"}
    ]
    extract_rooms = [
        _lookup_room(rooms, key, "mechanical.extract_rooms")
        for key in explicit_extract
    ] if isinstance(explicit_extract, list) else [
        room for room in rooms.values() if _room_kind(room) in {"kitchen", "bathroom", "utility"}
    ]
    devices: list[dict[str, Any]] = []
    routes: list[dict[str, Any]] = []
    fan_id = "mech-main-fan"
    fan_point = _point_in_room(plant, 0.2, 0.8)
    _new_device(devices, device_id=fan_id, kind="mechanical_fan", room=plant,
                point=fan_point, label="Proposed supply/extract fan")
    for room in supply_rooms:
        point = _point_in_room(room, 0.5, 0.5)
        device_id = f"mech-supply-{_slug(str(room['id']))}"
        _new_device(devices, device_id=device_id, kind="supply_grille", room=room, point=point)
        _new_route(
            routes, route_id=f"mech-supply-duct-{_slug(str(room['id']))}",
            kind="supply_duct", start_id=fan_id, end_id=device_id, start=fan_point, end=point,
        )
        return_point = _point_in_room(room, 0.78, 0.22)
        return_id = f"mech-return-{_slug(str(room['id']))}"
        _new_device(devices, device_id=return_id, kind="return_grille", room=room, point=return_point)
        _new_route(
            routes, route_id=f"mech-return-duct-{_slug(str(room['id']))}",
            kind="return_duct", start_id=fan_id, end_id=return_id, start=fan_point, end=return_point,
        )
    for room in extract_rooms:
        point = _point_in_room(room, 0.82, 0.82)
        device_id = f"mech-extract-{_slug(str(room['id']))}"
        _new_device(devices, device_id=device_id, kind="extract_grille", room=room, point=point)
        _new_route(
            routes, route_id=f"mech-extract-duct-{_slug(str(room['id']))}",
            kind="extract_duct", start_id=fan_id, end_id=device_id, start=fan_point, end=point,
        )
    if not routes:
        raise MEPAutoLayoutError("The selected building has no rooms suitable for the requested mechanical layout.")
    return {"devices": devices, "routes": routes}


def _build_plumbing(
    rooms: Mapping[str, Mapping[str, Any]], brief: Mapping[str, Any],
) -> dict[str, Any]:
    stack_room = _lookup_room(rooms, brief.get("plumbing_stack_room_id"), "plumbing.plumbing_stack_room_id")
    water_room = _lookup_room(rooms, brief.get("water_source_room_id"), "plumbing.water_source_room_id")
    fixtures_override = brief.get("fixtures_by_room", {})
    if not isinstance(fixtures_override, Mapping):
        raise MEPAutoLayoutError("plumbing.fixtures_by_room must map room IDs to fixture-name lists.")
    devices: list[dict[str, Any]] = []
    routes: list[dict[str, Any]] = []

    soil_id, waste_id, vent_id = "pl-soil-stack", "pl-waste-stack", "pl-vent-stack"
    soil_point = _point_in_room(stack_room, 0.18, 0.18)
    waste_point = _point_in_room(stack_room, 0.82, 0.18)
    vent_point = _point_in_room(stack_room, 0.18, 0.82)
    _new_device(devices, device_id=soil_id, kind="soil_stack", room=stack_room, point=soil_point)
    _new_device(devices, device_id=waste_id, kind="waste_stack", room=stack_room, point=waste_point)
    _new_device(devices, device_id=vent_id, kind="vent_stack", room=stack_room, point=vent_point)

    tank_id, heater_id = "pl-main-water-tank", "pl-main-water-heater"
    tank_point = _point_in_room(water_room, 0.2, 0.2)
    heater_point = _point_in_room(water_room, 0.8, 0.2)
    _new_device(devices, device_id=tank_id, kind="water_tank", room=water_room, point=tank_point)
    _new_device(devices, device_id=heater_id, kind="water_heater", room=water_room, point=heater_point)

    used_fixtures = 0
    for room in rooms.values():
        kind = _room_kind(room)
        if kind == "bathroom":
            defaults = ["wc", "wash_basin", "shower"]
        elif kind == "kitchen":
            defaults = ["kitchen_sink"]
        elif kind == "utility":
            defaults = ["floor_drain"]
        else:
            defaults = []
        fixture_names = fixtures_override.get(str(room["id"]), defaults)
        if not isinstance(fixture_names, list):
            raise MEPAutoLayoutError(f"Fixture list for room '{room['id']}' must be a list.")
        allowed = {"wc", "wash_basin", "shower", "bath", "kitchen_sink", "floor_drain"}
        if any(str(x).casefold() not in allowed for x in fixture_names):
            raise MEPAutoLayoutError(f"Unsupported fixture specified for room '{room['id']}'.")
        points = _distributed_points(room, len(fixture_names))
        for index, (fixture, point) in enumerate(zip(fixture_names, points), start=1):
            fixture = str(fixture).casefold()
            used_fixtures += 1
            fixture_id = f"pl-{fixture}-{_slug(str(room['id']))}-{index}"
            _new_device(devices, device_id=fixture_id, kind=fixture, room=room, point=point)
            drain_stack_id = soil_id if fixture == "wc" else waste_id
            drain_point = soil_point if fixture == "wc" else waste_point
            route_kind = "soil" if fixture == "wc" else "waste"
            _new_route(
                routes, route_id=f"pl-{route_kind}-{_slug(str(room['id']))}-{index}",
                kind=route_kind, start_id=fixture_id, end_id=drain_stack_id,
                start=point, end=drain_point,
            )
            if fixture != "floor_drain":
                cold_id = f"pl-cold-{_slug(str(room['id']))}-{index}"
                _new_device(devices, device_id=cold_id, kind="cold_water_point", room=room, point=point,
                            label=f"Cold water to {fixture.replace('_', ' ')}")
                _new_route(
                    routes, route_id=f"pl-cold-water-{_slug(str(room['id']))}-{index}",
                    kind="cold_water", start_id=tank_id, end_id=cold_id,
                    start=tank_point, end=point,
                )
            if fixture in {"wash_basin", "shower", "bath", "kitchen_sink"}:
                hot_id = f"pl-hot-{_slug(str(room['id']))}-{index}"
                _new_device(devices, device_id=hot_id, kind="hot_water_point", room=room, point=point,
                            label=f"Hot water to {fixture.replace('_', ' ')}")
                _new_route(
                    routes, route_id=f"pl-hot-water-{_slug(str(room['id']))}-{index}",
                    kind="hot_water", start_id=heater_id, end_id=hot_id,
                    start=heater_point, end=point,
                )
    if used_fixtures == 0:
        raise MEPAutoLayoutError("No plumbing fixtures were derived; specify fixtures_by_room.")
    return {"devices": devices, "routes": routes}


def generate_mep_auto_layout(
    architectural_plan: Mapping[str, Any],
    *,
    architectural_plan_approved: bool,
    requested_services: Sequence[str],
    brief: Mapping[str, Any],
    synthetic_reference_mode: bool = False,
) -> dict[str, Any]:
    """Create a preliminary room-aware MEP device/route schedule and SVG-ready drawing.

    The user supplies service plant/board/stack rooms and may override device
    counts or fixture lists. Other device locations and orthogonal schematics
    are proposed deterministically from the approved architectural room plan.
    """
    if not isinstance(synthetic_reference_mode, bool):
        raise MEPAutoLayoutError("synthetic_reference_mode must be boolean.")
    synthetic_plan = (
        architectural_plan.get("synthetic_reference") is True
        and architectural_plan.get("training_only") is True
    )
    if architectural_plan_approved is not True and not (synthetic_reference_mode and synthetic_plan):
        raise MEPAutoLayoutError("Approve the architectural floor plan before generating MEP drawings.")
    if synthetic_reference_mode and not synthetic_plan:
        raise MEPAutoLayoutError("Synthetic reference mode requires an explicitly flagged synthetic training-only architectural plan.")
    try:
        plan = validate_floor_plan(architectural_plan)
    except FloorPlanError as exc:
        raise MEPAutoLayoutError("Architectural plan is invalid: " + str(exc)) from exc
    # validate_floor_plan normalizes the schema and deliberately drops source-only
    # annotations. Re-attach the two trusted flags only after raw input validation.
    if synthetic_reference_mode:
        plan["synthetic_reference"] = True
        plan["training_only"] = True
    if not isinstance(brief, Mapping):
        raise MEPAutoLayoutError("An explicit MEP layout brief is required.")
    services = sorted({str(item).casefold() for item in requested_services})
    if not services or not set(services).issubset({"electrical", "mechanical", "plumbing"}):
        raise MEPAutoLayoutError("Choose one or more of electrical, mechanical or plumbing.")
    jurisdiction = str(brief.get("jurisdiction", "")).strip()
    standards = brief.get("standards")
    if not jurisdiction or not isinstance(standards, Mapping):
        raise MEPAutoLayoutError("State the project jurisdiction and applicable discipline standards.")

    rooms = {str(room["id"]): room for room in plan["rooms"]}
    service_builders = {
        "electrical": _build_electrical,
        "mechanical": _build_mechanical,
        "plumbing": _build_plumbing,
    }
    generated: dict[str, Any] = {}
    counts: dict[str, dict[str, int]] = {}
    for service in services:
        if not str(standards.get(service, "")).strip():
            raise MEPAutoLayoutError(f"Provide the applicable standard/design basis for {service}.")
        section = service_builders[service](rooms, brief.get(service, {}))
        generated[service] = section
        counts[service] = {
            "devices": len(section["devices"]),
            "routes": len(section["routes"]),
        }

    try:
        drawing = generate_mep_drawing(
            plan,
            architectural_plan_approved=architectural_plan_approved,
            requested_services=services,
            brief={
                "jurisdiction": jurisdiction,
                "standards": standards,
                **generated,
            },
            synthetic_reference_mode=synthetic_reference_mode,
        )
    except MEPDrawingError as exc:
        raise MEPAutoLayoutError("Automatic MEP schematic validation failed: " + str(exc)) from exc

    drawing["layout_generation"] = {
        "status": "synthetic_schematic_not_for_construction" if synthetic_reference_mode else "proposed_schematic",
        "method": "deterministic_room_type_rules_and_orthogonal_route_proposals",
        "synthetic_reference_mode": synthetic_reference_mode,
        "architectural_plan_approval": "synthetic_input_not_human_approved" if synthetic_reference_mode else "human_approved",
        "counts_by_discipline": counts,
        "default_spacing_is_not_a_code_rule": True,
        "human_review_required": True,
        "notes": [
            "Lighting and socket quantities are planning defaults unless the brief overrides them.",
            "Plant, distribution-board, plumbing-stack and water-source room choices are supplied by the user.",
            "Routes are schematic polylines; they are not coordinated with structure, ceilings, fire compartments or other services.",
            "No electrical demand/cable/protection calculations, HVAC load/duct calculations, pipe sizing, drainage-gradient calculations or code-compliance checks are performed.",
        ],
    }
    return drawing
