"""MEP schematic drawing packages derived from a validated architectural floor plan.

These outputs are spatial design drawings, not hidden load calculations. Every
device and route retains the source floor-plan identity and proposed status.
Cable/pipe/duct sizing, electrical protection, airflow, pressure, gradients and
code compliance require discipline inputs and a separate validated calculator.
"""
from __future__ import annotations

import math
import hashlib
import json
from typing import Any, Mapping, Sequence

from floorplan_contract import FloorPlanError, validate_floor_plan

MEP_TYPES = {"electrical", "mechanical", "plumbing"}
OCCUPIED_ROOM_WORDS = ("living", "sitting", "bedroom", "office", "study", "dining")
WET_ROOM_WORDS = ("bath", "ensuite", "en-suite", "toilet", "wc", "kitchen", "laundry", "utility")


class MEPDesignError(ValueError):
    """A building-services drawing request is incomplete or inconsistent."""


def _point(value: Any, field: str, width: float, depth: float) -> dict[str, float]:
    if not isinstance(value, Mapping):
        raise MEPDesignError(f"{field} must be a coordinate object.")
    x, y = value.get("x_mm"), value.get("y_mm")
    if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)) for v in (x, y)):
        raise MEPDesignError(f"{field} needs finite x_mm and y_mm values.")
    x, y = float(x), float(y)
    if not (0 <= x <= width and 0 <= y <= depth):
        raise MEPDesignError(f"{field} is outside the floor-plan envelope.")
    return {"x_mm": x, "y_mm": y}


def _center(room: Mapping[str, Any]) -> dict[str, float]:
    rect = room["rect"]
    return {
        "x_mm": rect["x_mm"] + rect["width_mm"] / 2,
        "y_mm": rect["y_mm"] + rect["depth_mm"] / 2,
    }


def _route(start: Mapping[str, float], end: Mapping[str, float], route_id: str, layer: str) -> dict[str, Any]:
    # Manhattan routing is schematic and deliberately leaves coordination/clearance
    # to the native host checker. Prefer the shorter bend order deterministically.
    dx = abs(float(end["x_mm"]) - float(start["x_mm"]))
    dy = abs(float(end["y_mm"]) - float(start["y_mm"]))
    if dx >= dy:
        middle = {"x_mm": float(end["x_mm"]), "y_mm": float(start["y_mm"])}
    else:
        middle = {"x_mm": float(start["x_mm"]), "y_mm": float(end["y_mm"])}
    points = [dict(start)]
    if middle != points[-1] and middle != end:
        points.append(middle)
    if dict(end) != points[-1]:
        points.append(dict(end))
    return {
        "id": route_id,
        "layer": layer,
        "points_mm": points,
        "design_status": "proposed",
        "routing_status": "schematic_uncoordinated",
    }


def _room_type(room: Mapping[str, Any]) -> str:
    kind = str(room.get("kind", "room")).casefold()
    if kind != "room":
        return kind
    name = str(room.get("name", "")).casefold()
    if any(word in name for word in ("bath", "ensuite", "en-suite", "toilet", "washroom", "wc")):
        return "bathroom"
    if "kitchen" in name:
        return "kitchen"
    if "laundry" in name or "utility" in name:
        return "laundry"
    if "bedroom" in name:
        return "bedroom"
    if "living" in name or "sitting" in name:
        return "living"
    if "dining" in name:
        return "dining"
    if "office" in name or "study" in name:
        return "office"
    return "other"


def _device(device_id: str, kind: str, room: Mapping[str, Any], point: Mapping[str, float],
            layer: str, properties: Mapping[str, Any] | None = None) -> dict[str, Any]:
    return {
        "id": device_id,
        "kind": kind,
        "room_id": room["id"],
        "room_name": room["name"],
        "position_mm": dict(point),
        "layer": layer,
        "properties": dict(properties or {}),
        "design_status": "proposed",
    }


def _electrical(plan: Mapping[str, Any], options: Mapping[str, Any]) -> dict[str, Any]:
    width, depth = plan["envelope"]["width_mm"], plan["envelope"]["depth_mm"]
    panel = _point(options.get("panel_location"), "electrical.panel_location", width, depth)
    devices, routes = [], []
    circuits = [
        {"id": "EL-L1", "type": "lighting", "load_status": "not_calculated"},
        {"id": "EL-P1", "type": "general_power", "load_status": "not_calculated"},
    ]
    for index, room in enumerate(plan["rooms"]):
        kind = _room_type(room)
        if kind in {"stairwell", "shaft", "void"}:
            continue
        rect = room["rect"]
        center = _center(room)
        light_id = f"el-light-{index+1}"
        devices.append(_device(light_id, "ceiling_light_point", room, center, "E-LIGHTING",
                               {"circuit_id": "EL-L1", "symbol": "lighting_point"}))
        routes.append(_route(panel, center, f"el-route-light-{index+1}", "E-CONDUIT"))
        # Two provisional convenience outlets, inset from opposite side walls.
        inset = min(300.0, rect["width_mm"] / 4, rect["depth_mm"] / 4)
        socket_a = {"x_mm": rect["x_mm"] + inset, "y_mm": rect["y_mm"] + inset}
        socket_b = {
            "x_mm": rect["x_mm"] + rect["width_mm"] - inset,
            "y_mm": rect["y_mm"] + rect["depth_mm"] - inset,
        }
        for suffix, point in (("a", socket_a), ("b", socket_b)):
            outlet_id = f"el-outlet-{index+1}-{suffix}"
            devices.append(_device(outlet_id, "general_socket_point", room, point, "E-POWER",
                                   {"circuit_id": "EL-P1", "symbol": "socket_outlet"}))
            routes.append(_route(panel, point, f"el-route-{outlet_id}", "E-CONDUIT"))
        devices.append(_device(f"el-switch-{index+1}", "lighting_switch_point", room,
                               {"x_mm": rect["x_mm"] + inset, "y_mm": rect["y_mm"] + inset},
                               "E-LIGHTING", {"circuit_id": "EL-L1", "symbol": "switch"}))
    return {
        "discipline": "electrical",
        "drawing_name": "Electrical power and lighting layout",
        "source_plan_id": plan.get("building_name", "NextAI Floor Plan"),
        "devices": devices,
        "routes": routes,
        "circuits": circuits,
        "design_status": "proposed",
        "sizing_status": "not_calculated",
        "notes": [
            "Device positions are schematic proposals and must be moved to match furniture, doors and user requirements.",
            "Cable sizes, demand/diversity, protective devices, earthing and voltage drop have not been calculated.",
        ],
    }


def _mechanical(plan: Mapping[str, Any], options: Mapping[str, Any]) -> dict[str, Any]:
    system = str(options.get("system_type", "")).casefold()
    if system not in {"split_ac", "central_ducted", "exhaust_ventilation", "hybrid"}:
        raise MEPDesignError("mechanical.system_type must be split_ac, central_ducted, exhaust_ventilation or hybrid.")
    width, depth = plan["envelope"]["width_mm"], plan["envelope"]["depth_mm"]
    plant = _point(options.get("plant_location"), "mechanical.plant_location", width, depth)
    devices, routes = [], []
    for index, room in enumerate(plan["rooms"]):
        kind = _room_type(room)
        if kind in {"stairwell", "shaft", "void"}:
            continue
        center = _center(room)
        if system in {"split_ac", "hybrid"} and kind in {"living", "bedroom", "office"}:
            device = _device(f"mech-indoor-{index+1}", "split_ac_indoor_unit", room, center,
                             "M-HVAC", {"system_type": system, "pipe_sizing": "not_calculated"})
            devices.append(device)
            routes.append(_route(center, plant, f"mech-refrigerant-{index+1}", "M-REFRIGERANT"))
            devices.append(_device(f"mech-condensate-{index+1}", "condensate_drain_point", room,
                                   {"x_mm": center["x_mm"] + 200, "y_mm": center["y_mm"]},
                                   "M-DRAIN", {"slope": "not_calculated"}))
        if system in {"central_ducted", "hybrid"} and kind in {"living", "bedroom", "office", "dining"}:
            supply = {"x_mm": center["x_mm"] - 250, "y_mm": center["y_mm"]}
            ret = {"x_mm": center["x_mm"] + 250, "y_mm": center["y_mm"]}
            devices.append(_device(f"mech-supply-{index+1}", "supply_air_terminal", room, supply,
                                   "M-SUPPLY", {"airflow": "not_calculated"}))
            devices.append(_device(f"mech-return-{index+1}", "return_air_grille", room, ret,
                                   "M-RETURN", {"airflow": "not_calculated"}))
            routes.append(_route(plant, supply, f"mech-supply-duct-{index+1}", "M-DUCT"))
            routes.append(_route(ret, plant, f"mech-return-duct-{index+1}", "M-DUCT"))
        if system in {"exhaust_ventilation", "hybrid"} and kind in {"bathroom", "kitchen", "laundry"}:
            fan = {"x_mm": center["x_mm"], "y_mm": center["y_mm"]}
            devices.append(_device(f"mech-exhaust-{index+1}", "extract_fan_point", room, fan,
                                   "M-EXHAUST", {"airflow": "not_calculated"}))
            routes.append(_route(fan, plant, f"mech-exhaust-duct-{index+1}", "M-EXHAUST-DUCT"))
    return {
        "discipline": "mechanical",
        "drawing_name": "Mechanical HVAC and ventilation layout",
        "source_plan_id": plan.get("building_name", "NextAI Floor Plan"),
        "system_type": system,
        "plant_location_mm": plant,
        "devices": devices,
        "routes": routes,
        "design_status": "proposed",
        "sizing_status": "not_calculated",
        "notes": [
            "Equipment locations and schematic routes must be checked against ceiling space, access, structure and other services.",
            "Cooling loads, outdoor design conditions, airflow, duct sizes, pressure losses, refrigerant sizing and noise have not been calculated.",
        ],
    }


def _plumbing(plan: Mapping[str, Any], options: Mapping[str, Any]) -> dict[str, Any]:
    width, depth = plan["envelope"]["width_mm"], plan["envelope"]["depth_mm"]
    riser = _point(options.get("riser_location"), "plumbing.riser_location", width, depth)
    fixtures, routes = [], []
    room_index = 0
    for room in plan["rooms"]:
        room_index += 1
        kind = _room_type(room)
        if kind in {"stairwell", "shaft", "void"}:
            continue
        center = _center(room)
        proposed: list[tuple[str, str, float, float]] = []
        if kind == "bathroom":
            proposed = [
                ("toilet", "soil_fixture", -250, -200),
                ("basin", "basin_fixture", 250, -200),
                ("shower", "shower_fixture", 0, 250),
            ]
        elif kind == "kitchen":
            proposed = [("kitchen-sink", "sink_fixture", 0, 0)]
        elif kind == "laundry":
            proposed = [("laundry-sink", "utility_sink_fixture", -200, 0),
                        ("washing-machine", "washing_machine_fixture", 250, 0)]
        for suffix, fixture_kind, dx, dy in proposed:
            point = {
                "x_mm": min(max(center["x_mm"] + dx, room["rect"]["x_mm"] + 100),
                            room["rect"]["x_mm"] + room["rect"]["width_mm"] - 100),
                "y_mm": min(max(center["y_mm"] + dy, room["rect"]["y_mm"] + 100),
                            room["rect"]["y_mm"] + room["rect"]["depth_mm"] - 100),
            }
            fixture_id = f"pl-{suffix}-{room_index}"
            fixtures.append(_device(fixture_id, fixture_kind, room, point, "P-FIXTURES",
                                    {"cold_water": True, "hot_water": fixture_kind not in {"soil_fixture", "washing_machine_fixture"},
                                     "waste_connection": True}))
            routes.append(_route(riser, point, f"pl-cold-{fixture_id}", "P-COLD-WATER"))
            routes.append(_route(point, riser, f"pl-waste-{fixture_id}", "P-WASTE"))
    return {
        "discipline": "plumbing",
        "drawing_name": "Water supply, sanitary and drainage layout",
        "source_plan_id": plan.get("building_name", "NextAI Floor Plan"),
        "riser_location_mm": riser,
        "fixtures": fixtures,
        "routes": routes,
        "design_status": "proposed",
        "sizing_status": "not_calculated",
        "notes": [
            "Fixture placement is a schematic room-based proposal; confirm exact fixture selection and wall positions.",
            "Pipe diameters, gradients, venting, pump/tank duty, water demand and hydraulic calculations have not been completed.",
        ],
    }


def generate_mep_package(
    floor_plan: Mapping[str, Any],
    *,
    services: Sequence[str],
    jurisdiction: Mapping[str, Any],
    electrical: Mapping[str, Any] | None = None,
    mechanical: Mapping[str, Any] | None = None,
    plumbing: Mapping[str, Any] | None = None,
    floor_id: str = "ground",
) -> dict[str, Any]:
    """Generate independent electrical, mechanical and plumbing plan sheets.

    All sheets carry the same source-plan and floor identifiers so that a
    changed architectural plan invalidates stale MEP drawings instead of
    silently leaving unrelated systems behind.
    """
    try:
        plan = validate_floor_plan(floor_plan)
    except FloorPlanError as exc:
        raise MEPDesignError(f"MEP source architectural plan is invalid: {exc}") from exc
    if isinstance(services, str) or not isinstance(services, Sequence):
        raise MEPDesignError("services must be a list of MEP discipline names.")
    requested = {str(item).casefold() for item in services}
    if not requested or not requested.issubset(MEP_TYPES):
        raise MEPDesignError("Choose one or more MEP disciplines: electrical, mechanical, plumbing.")
    if not isinstance(jurisdiction, Mapping) or not str(jurisdiction.get("country", "")).strip() or not str(jurisdiction.get("code", "")).strip():
        raise MEPDesignError("Declare country and governing code/edition before creating MEP drawing packages.")

    canonical = json.dumps(plan, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    source_hash = hashlib.sha256(canonical).hexdigest()
    sheets = {}
    if "electrical" in requested:
        if not isinstance(electrical, Mapping):
            raise MEPDesignError("Electrical layout requires a confirmed distribution-board/panel location.")
        sheets["electrical"] = _electrical(plan, electrical)
    if "mechanical" in requested:
        if not isinstance(mechanical, Mapping):
            raise MEPDesignError("Mechanical layout requires system type and plant/equipment location.")
        sheets["mechanical"] = _mechanical(plan, mechanical)
    if "plumbing" in requested:
        if not isinstance(plumbing, Mapping):
            raise MEPDesignError("Plumbing layout requires a confirmed service riser/stack location.")
        sheets["plumbing"] = _plumbing(plan, plumbing)

    for sheet in sheets.values():
        sheet["source_plan_hash"] = source_hash
        sheet["floor_id"] = floor_id
        sheet["revision_status"] = "current_for_source_hash"

    return {
        "schema_version": "1.0.0",
        "units": "mm",
        "source": {
            "building_name": plan["building_name"],
            "source_plan_hash": source_hash,
            "storey": plan["storey_name"],
            "floor_id": floor_id,
            "envelope": plan["envelope"],
            "source_plan_version": plan.get("source_plan_version", "unversioned"),
        },
        "jurisdiction": dict(jurisdiction),
        "sheets": sheets,
        "coordination_status": "not_yet_clash_checked_in_native_host",
        "approval_required": True,
    }
