"""Host-neutral MEP schematic drawing generator for an approved architectural plan.

Creates explicit device symbols, route polylines, layer definitions and an SVG
drawing preview. It does not calculate cable/protection sizes, HVAC loads or
duct sizes, pipe sizes/gradients, or jurisdictional compliance. The generated
geometry is a coordinated schematic proposal pending discipline review.
"""
from __future__ import annotations

from html import escape
import math
from typing import Any, Mapping, Sequence

from floorplan_contract import validate_floor_plan, FloorPlanError


SUPPORTED = {"electrical", "mechanical", "plumbing"}
DEVICE_KINDS = {
    "electrical": {
        "lighting_point", "socket_outlet", "switch", "distribution_board", "special_load"
    },
    "mechanical": {
        "supply_grille", "return_grille", "extract_grille", "fan_coil",
        "split_unit", "outdoor_unit", "mechanical_fan", "air_terminal"
    },
    "plumbing": {
        "wc", "wash_basin", "shower", "bath", "kitchen_sink", "floor_drain",
        "water_heater", "cold_water_point", "hot_water_point", "soil_stack",
        "waste_stack", "vent_stack", "cleanout", "water_tank", "pump"
    },
}
ROUTE_KINDS = {
    "electrical": {"lighting_circuit", "power_circuit", "containment"},
    "mechanical": {"supply_duct", "return_duct", "extract_duct", "refrigerant_pair"},
    "plumbing": {"cold_water", "hot_water", "soil", "waste", "vent", "rainwater"},
}
LAYER_NAMES = {
    "electrical": ("E-LIGHTING", "E-POWER", "E-CONTAINMENT"),
    "mechanical": ("M-SUPPLY-DUCT", "M-RETURN-DUCT", "M-EXTRACT-DUCT", "M-REFRIGERANT", "M-EQUIPMENT"),
    "plumbing": ("P-COLD-WATER", "P-HOT-WATER", "P-SOIL", "P-WASTE", "P-VENT", "P-RAINWATER", "P-FIXTURES"),
}


class MEPDrawingError(ValueError):
    pass


def _finite(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise MEPDrawingError(f"{label} must be a numeric millimetre coordinate.")
    number = float(value)
    if not math.isfinite(number):
        raise MEPDrawingError(f"{label} must be finite.")
    return number


def _point(value: Any, label: str, width: float, depth: float) -> dict[str, float]:
    if not isinstance(value, Mapping):
        raise MEPDrawingError(f"{label} must contain x_mm and y_mm.")
    x = _finite(value.get("x_mm"), label + ".x_mm")
    y = _finite(value.get("y_mm"), label + ".y_mm")
    if not 0 <= x <= width or not 0 <= y <= depth:
        raise MEPDrawingError(f"{label} lies outside the building envelope.")
    return {"x_mm": x, "y_mm": y}


def _inside_room(point: Mapping[str, float], room: Mapping[str, Any]) -> bool:
    rect = room["rect"]
    return (
        rect["x_mm"] - 1e-6 <= point["x_mm"] <= rect["x_mm"] + rect["width_mm"] + 1e-6
        and rect["y_mm"] - 1e-6 <= point["y_mm"] <= rect["y_mm"] + rect["depth_mm"] + 1e-6
    )


def generate_mep_drawing(
    architectural_plan: Mapping[str, Any],
    *,
    architectural_plan_approved: bool,
    requested_services: Sequence[str],
    brief: Mapping[str, Any],
    synthetic_reference_mode: bool = False,
) -> dict[str, Any]:
    """Generate 2D schematic MEP geometry from explicit schedules and route paths.

    Device locations are never guessed: each one must be supplied by the
    approved MEP brief. Routes are polylines supplied by the design brief.
    """
    if not isinstance(synthetic_reference_mode, bool):
        raise MEPDrawingError("synthetic_reference_mode must be boolean.")
    synthetic_plan = (
        architectural_plan.get("synthetic_reference") is True
        and architectural_plan.get("training_only") is True
    )
    if architectural_plan_approved is not True and not (synthetic_reference_mode and synthetic_plan):
        raise MEPDrawingError("Approve the architectural floor plan before generating MEP drawings.")
    if synthetic_reference_mode and not synthetic_plan:
        raise MEPDrawingError("Synthetic reference mode requires an explicitly flagged synthetic training-only architectural plan.")
    try:
        plan = validate_floor_plan(architectural_plan)
    except FloorPlanError as exc:
        raise MEPDrawingError("Architectural plan is invalid: " + str(exc)) from exc

    # Preserve only the two pre-validated synthetic-mode flags after schema normalization.
    if synthetic_reference_mode:
        plan["synthetic_reference"] = True
        plan["training_only"] = True

    services = sorted({str(item).casefold() for item in requested_services})
    if not services or not set(services).issubset(SUPPORTED):
        raise MEPDrawingError("Choose one or more of electrical, mechanical or plumbing.")
    if not isinstance(brief, Mapping):
        raise MEPDrawingError("An explicit MEP design brief is required.")
    jurisdiction = str(brief.get("jurisdiction", "")).strip()
    standards = brief.get("standards")
    if not jurisdiction or not isinstance(standards, Mapping):
        raise MEPDrawingError("State the project jurisdiction and applicable discipline standards.")
    for service in services:
        if not str(standards.get(service, "")).strip():
            raise MEPDrawingError(f"Provide the applicable standard/design basis for {service}.")

    width = plan["envelope"]["width_mm"]
    depth = plan["envelope"]["depth_mm"]
    room_map = {room["id"]: room for room in plan["rooms"]}
    elements: list[dict[str, Any]] = []
    routes: list[dict[str, Any]] = []
    used_ids: set[str] = set()
    by_device: dict[str, dict[str, Any]] = {}

    for service in services:
        section = brief.get(service)
        if not isinstance(section, Mapping):
            raise MEPDrawingError(f"The {service} schedule is missing.")
        devices = section.get("devices")
        service_routes = section.get("routes", [])
        if not isinstance(devices, list) or not devices:
            raise MEPDrawingError(f"The {service} schedule must contain at least one explicitly located device.")
        if not isinstance(service_routes, list):
            raise MEPDrawingError(f"{service}.routes must be a list.")

        for index, raw in enumerate(devices):
            if not isinstance(raw, Mapping):
                raise MEPDrawingError(f"{service}.devices[{index}] must be an object.")
            device_id = str(raw.get("id", "")).strip()
            kind = str(raw.get("kind", "")).casefold()
            room_id = str(raw.get("room_id", "")).strip()
            if not device_id or device_id in used_ids:
                raise MEPDrawingError(f"MEP element IDs must be non-empty and globally unique: '{device_id}'.")
            if kind not in DEVICE_KINDS[service]:
                raise MEPDrawingError(f"Unsupported {service} device kind '{kind}'.")
            if room_id not in room_map:
                raise MEPDrawingError(f"Device '{device_id}' refers to an unknown architectural room.")
            point = _point(raw, f"{service}.devices[{index}]", width, depth)
            if not _inside_room(point, room_map[room_id]):
                raise MEPDrawingError(f"Device '{device_id}' is not inside its assigned room '{room_id}'.")
            item = {
                "id": device_id,
                "discipline": service,
                "element_type": "device",
                "kind": kind,
                "room_id": room_id,
                **point,
                "label": str(raw.get("label", kind.replace("_", " ").title()))[:80],
                "annotation": str(raw.get("annotation", ""))[:120],
                "dimension_status": "proposed",
                "source": "explicit_mep_schedule",
            }
            elements.append(item)
            used_ids.add(device_id)
            by_device[device_id] = item

        for index, raw in enumerate(service_routes):
            if not isinstance(raw, Mapping):
                raise MEPDrawingError(f"{service}.routes[{index}] must be an object.")
            route_id = str(raw.get("id", "")).strip()
            kind = str(raw.get("kind", "")).casefold()
            if not route_id or route_id in used_ids:
                raise MEPDrawingError(f"MEP route IDs must be non-empty and globally unique: '{route_id}'.")
            if kind not in ROUTE_KINDS[service]:
                raise MEPDrawingError(f"Unsupported {service} route kind '{kind}'.")
            raw_points = raw.get("points")
            if not isinstance(raw_points, list) or len(raw_points) < 2:
                raise MEPDrawingError(f"Route '{route_id}' needs at least two explicit coordinate points.")
            points = [_point(point, f"{service}.routes[{index}].points[{j}]", width, depth)
                      for j, point in enumerate(raw_points)]
            from_id = str(raw.get("from_device_id", "")).strip()
            to_id = str(raw.get("to_device_id", "")).strip()
            for endpoint_id, position in ((from_id, points[0]), (to_id, points[-1])):
                if endpoint_id:
                    endpoint = by_device.get(endpoint_id)
                    if endpoint is None or endpoint["discipline"] != service:
                        raise MEPDrawingError(f"Route '{route_id}' references an unknown {service} endpoint '{endpoint_id}'.")
                    if (abs(endpoint["x_mm"] - position["x_mm"]) > 1.0 or
                            abs(endpoint["y_mm"] - position["y_mm"]) > 1.0):
                        raise MEPDrawingError(f"Route '{route_id}' endpoint does not coincide with device '{endpoint_id}'.")
            routes.append({
                "id": route_id,
                "discipline": service,
                "element_type": "route",
                "kind": kind,
                "points": points,
                "from_device_id": from_id or None,
                "to_device_id": to_id or None,
                "label": str(raw.get("label", kind.replace("_", " ").title()))[:80],
                "dimension_status": "proposed",
                "source": "explicit_mep_route",
            })
            used_ids.add(route_id)

    layers = []
    for service in services:
        for layer in LAYER_NAMES[service]:
            layers.append({
                "id": layer,
                "discipline": service,
                "linework_status": "schematic",
                "host_layer_name": layer,
            })

    return {
        "schema_version": "1.0.0",
        "drawing_type": "coordinated_mep_floor_plan",
        "units": "mm",
        "building_name": plan["building_name"],
        "storey_name": plan["storey_name"],
        "envelope": dict(plan["envelope"]),
        "jurisdiction": jurisdiction,
        "standards": {service: str(standards[service]).strip() for service in services},
        "room_reference": [{"id": room["id"], "name": room["name"], "rect": room["rect"]}
                           for room in plan["rooms"]],
        "services": services,
        "layers": layers,
        "elements": elements,
        "routes": routes,
        "approval_required": True,
        "synthetic_reference_mode": synthetic_reference_mode,
        "engineering_validation": {
            "status": "not_performed",
            "required_before_construction": True,
            "excluded_calculations": [
                "electrical demand, cable sizing, voltage drop, protection and earthing",
                "HVAC thermal loads, ventilation rates, duct sizing and equipment selection",
                "water demand, pipe sizing, drainage gradients, venting and stack sizing",
                "jurisdictional compliance and coordination clash review",
            ],
        },
    }


def render_mep_svg(architectural_plan: Mapping[str, Any], drawing: Mapping[str, Any]) -> str:
    """Render the generated MEP layers as an SVG plan sheet preview."""
    plan = validate_floor_plan(architectural_plan)
    if drawing.get("units") != "mm":
        raise MEPDrawingError("MEP SVG preview requires millimetre geometry.")
    width = float(drawing["envelope"]["width_mm"])
    depth = float(drawing["envelope"]["depth_mm"])
    scale = min(1100 / width, 760 / depth)
    pad = 50
    canvas_width = width * scale + pad * 2
    canvas_height = depth * scale + pad * 2
    def xy(point: Mapping[str, Any]) -> tuple[float, float]:
        return pad + float(point["x_mm"]) * scale, pad + (depth - float(point["y_mm"])) * scale
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{canvas_width:.1f}" height="{canvas_height:.1f}" viewBox="0 0 {canvas_width:.1f} {canvas_height:.1f}">',
        '<rect width="100%" height="100%" fill="white"/>',
        '<g fill="none" stroke="#333" stroke-width="2">',
        f'<rect x="{pad}" y="{pad}" width="{width * scale:.2f}" height="{depth * scale:.2f}"/>',
        '</g>',
    ]
    for room in plan["rooms"]:
        r = room["rect"]
        x, y = xy({"x_mm": r["x_mm"], "y_mm": r["y_mm"] + r["depth_mm"]})
        parts.append(
            f'<rect x="{x:.2f}" y="{y:.2f}" width="{r["width_mm"] * scale:.2f}" '
            f'height="{r["depth_mm"] * scale:.2f}" fill="none" stroke="#888" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{x + 4:.2f}" y="{y + 13:.2f}" font-size="10" fill="#555">'
            f'{escape(room["name"])}</text>'
        )
    for route in drawing.get("routes", []):
        coords = [xy(point) for point in route["points"]]
        points = " ".join(f"{x:.2f},{y:.2f}" for x, y in coords)
        parts.append(
            f'<polyline points="{points}" fill="none" stroke="#111" stroke-width="2" '
            f'stroke-dasharray="6 3" data-discipline="{escape(route["discipline"])}" '
            f'data-kind="{escape(route["kind"])}"/>'
        )
        parts.append(
            f'<text x="{coords[0][0] + 4:.2f}" y="{coords[0][1] - 4:.2f}" '
            f'font-size="9" fill="#111">{escape(route["id"])}</text>'
        )
    for element in drawing.get("elements", []):
        x, y = xy(element)
        parts.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="5" fill="white" stroke="#111" stroke-width="2"/>')
        parts.append(
            f'<text x="{x + 7:.2f}" y="{y - 7:.2f}" font-size="9" fill="#111">'
            f'{escape(element["id"])}</text>'
        )
    parts.append('</svg>')
    return "".join(parts)
