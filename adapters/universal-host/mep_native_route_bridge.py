"""Compile verified multi-storey risers into live Revit native MEP route actions.

This bridge never invents Revit ElementIds or connector references. It requires the
read-only catalogue from the active Revit document, a user/host supplied rigid
coordinate registration, and an Opening/Floor inventory from that same document.
The output is an approval-gated action payload for the existing
revit.create_mep_route tool; it is not itself a native execution receipt.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Mapping, Sequence

from mep_riser_contract import MEPRiserError, validate_mep_riser_routes


class MEPNativeRouteBridgeError(ValueError):
    """A riser cannot safely compile to the active native host."""


_ROUTE_KIND_BY_SERVICE = {
    "plumbing": {"pipe"},
    "mechanical": {"duct"},
    "electrical": {"conduit", "cable_tray"},
}
_DOMAIN_BY_ROUTE_KIND = {
    "pipe": "DomainPiping",
    "duct": "DomainHvac",
    "conduit": "DomainCableTrayConduit",
    "cable_tray": "DomainCableTrayConduit",
}
_CATALOGUE_BY_ROUTE_KIND = {
    "pipe": ("pipe_types", "PipingSystemType"),
    "duct": ("duct_types", "MechanicalSystemType"),
    "conduit": ("conduit_types", None),
    "cable_tray": ("cable_tray_types", None),
}


def _finite(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise MEPNativeRouteBridgeError(f"{label} must be a finite number.")
    result = float(value)
    if not math.isfinite(result):
        raise MEPNativeRouteBridgeError(f"{label} must be a finite number.")
    return result


def _point(value: Any, label: str) -> tuple[float, float, float]:
    if not isinstance(value, (list, tuple)) or len(value) != 3:
        raise MEPNativeRouteBridgeError(f"{label} must be [x, y, z] millimetres.")
    return tuple(_finite(part, f"{label}[{index}]") for index, part in enumerate(value))


def _bounds(value: Any, label: str) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    if not isinstance(value, Mapping):
        raise MEPNativeRouteBridgeError(f"{label} must contain min_mm and max_mm.")
    low = _point(value.get("min_mm"), label + ".min_mm")
    high = _point(value.get("max_mm"), label + ".max_mm")
    if any(high[i] <= low[i] for i in range(3)):
        raise MEPNativeRouteBridgeError(f"{label} must have positive 3D extents.")
    return low, high


def _rigid_xy_transform(matrix: Any) -> tuple[tuple[float, ...], ...]:
    if not isinstance(matrix, (list, tuple)) or len(matrix) != 4:
        raise MEPNativeRouteBridgeError("A 4x4 building-to-Revit coordinate transform is required.")
    rows = []
    for row_index, row in enumerate(matrix):
        if not isinstance(row, (list, tuple)) or len(row) != 4:
            raise MEPNativeRouteBridgeError("The coordinate transform must be a 4x4 matrix.")
        rows.append(tuple(_finite(v, f"coordinate_transform[{row_index}]") for v in row))
    if any(abs(rows[3][i] - expected) > 1e-9
           for i, expected in enumerate((0.0, 0.0, 0.0, 1.0))):
        raise MEPNativeRouteBridgeError("The coordinate transform must be affine with final row [0,0,0,1].")
    rotation = tuple(tuple(rows[i][j] for j in range(3)) for i in range(3))
    for i in range(3):
        for j in range(3):
            dot = sum(rotation[k][i] * rotation[k][j] for k in range(3))
            if abs(dot - (1.0 if i == j else 0.0)) > 1e-6:
                raise MEPNativeRouteBridgeError("The coordinate transform rotation must be orthonormal.")
    determinant = (
        rotation[0][0] * (rotation[1][1] * rotation[2][2] - rotation[1][2] * rotation[2][1])
        - rotation[0][1] * (rotation[1][0] * rotation[2][2] - rotation[1][2] * rotation[2][0])
        + rotation[0][2] * (rotation[1][0] * rotation[2][1] - rotation[1][1] * rotation[2][0])
    )
    if abs(determinant - 1.0) > 1e-6:
        raise MEPNativeRouteBridgeError("The coordinate transform must not reflect or scale the building model.")
    # Riser routes remain vertical in Revit's project internal coordinate frame.
    if any(abs(rotation[i][2] - expected) > 1e-6
           for i, expected in enumerate((0.0, 0.0, 1.0))) or \
       any(abs(rotation[2][i] - expected) > 1e-6
           for i, expected in enumerate((0.0, 0.0, 1.0))):
        raise MEPNativeRouteBridgeError("The coordinate transform must preserve the vertical Z axis.")
    return tuple(rows)


def _transform(point: Sequence[float], matrix: Sequence[Sequence[float]]) -> list[float]:
    return [
        round(sum(matrix[i][j] * point[j] for j in range(3)) + matrix[i][3], 6)
        for i in range(3)
    ]


def _inside_polygon(point: tuple[float, float], polygon: Sequence[tuple[float, float]]) -> bool:
    inside = False
    x, y = point
    for index, first in enumerate(polygon):
        second = polygon[(index + 1) % len(polygon)]
        x1, y1 = first
        x2, y2 = second
        cross = (x - x1) * (y2 - y1) - (y - y1) * (x2 - x1)
        if abs(cross) <= 1e-6 and min(x1, x2) - 1e-6 <= x <= max(x1, x2) + 1e-6 and \
           min(y1, y2) - 1e-6 <= y <= max(y1, y2) + 1e-6:
            return True
        if (y1 > y) != (y2 > y):
            at_x = (x2 - x1) * (y - y1) / (y2 - y1) + x1
            if x < at_x:
                inside = not inside
    return inside


def _opening_polygon(opening: Mapping[str, Any]) -> list[tuple[float, float]]:
    raw = opening.get("boundary_points_mm")
    if not isinstance(raw, list) or len(raw) < 3:
        raise MEPNativeRouteBridgeError("The selected Revit Opening has no complete boundary polygon.")
    points = []
    for index, item in enumerate(raw):
        if not isinstance(item, (list, tuple)) or len(item) not in (2, 3):
            raise MEPNativeRouteBridgeError(f"Opening boundary point {index} must contain X/Y or X/Y/Z.")
        x = _finite(item[0], "opening.boundary_points_mm.X")
        y = _finite(item[1], "opening.boundary_points_mm.Y")
        if not points or math.hypot(x - points[-1][0], y - points[-1][1]) > 0.01:
            points.append((x, y))
    if len(points) > 2 and math.hypot(points[0][0] - points[-1][0], points[0][1] - points[-1][1]) <= 0.01:
        points.pop()
    if len(points) < 3:
        raise MEPNativeRouteBridgeError("The selected Revit Opening boundary is degenerate.")
    return points


def _contains_profile(
    opening: Mapping[str, Any],
    center: tuple[float, float, float],
    width_mm: float,
    depth_mm: float,
    label: str,
) -> bool:
    polygon = _opening_polygon(opening)
    half_w, half_d = width_mm / 2.0, depth_mm / 2.0
    corners = (
        (center[0] - half_w, center[1] - half_d),
        (center[0] + half_w, center[1] - half_d),
        (center[0] + half_w, center[1] + half_d),
        (center[0] - half_w, center[1] + half_d),
    )
    if not all(_inside_polygon(point, polygon) for point in corners):
        raise MEPNativeRouteBridgeError(
            f"{label} does not contain the full route profile; shaft/slab clearance is insufficient."
        )
    return True


def validate_revit_riser_openings(
    route: Mapping[str, Any],
    route_binding: Mapping[str, Any],
    opening_inventory: Mapping[str, Any],
    *,
    profile_width_mm: float,
    profile_depth_mm: float,
) -> dict[str, Any]:
    """Require an identified native Revit Opening and verify every crossed slab.

    Revit Opening boundaries are taken from the live project inventory. Every
    Floor whose bounding box is crossed by the riser must either host a matching
    penetration Opening or be spanned by the same verified vertical Opening.
    The inventory is current-document only; linked models must be absent.
    """
    if opening_inventory.get("host_id") != "revit" or opening_inventory.get("read_only") is not True:
        raise MEPNativeRouteBridgeError("A read-only Opening/Floor inventory from the active Revit host is required.")
    document_id = str(opening_inventory.get("document_id", "")).strip()
    if not document_id or not str(opening_inventory.get("host_version", "")).strip():
        raise MEPNativeRouteBridgeError("The Revit Opening inventory must identify its active document and version.")
    if opening_inventory.get("openings_truncated") is not False or opening_inventory.get("floors_truncated") is not False:
        raise MEPNativeRouteBridgeError("A truncated Revit Opening/Floor inventory cannot clear a riser.")
    if int(opening_inventory.get("linked_model_count", -1)) != 0:
        raise MEPNativeRouteBridgeError("Revit linked models are present or not fully inspected; riser clearance remains blocked.")

    openings = opening_inventory.get("openings")
    floors = opening_inventory.get("floors")
    if not isinstance(openings, list) or not isinstance(floors, list):
        raise MEPNativeRouteBridgeError("The Revit inventory must include openings and floors arrays.")

    shaft_element_id = str(route_binding.get("shaft_opening_element_id", "")).strip()
    shaft_unique_id = str(route_binding.get("shaft_opening_unique_id", "")).strip()
    if not shaft_element_id or not shaft_unique_id:
        raise MEPNativeRouteBridgeError("Each riser requires an exact native Revit shaft Opening ElementId and UniqueId.")
    shaft_matches = [
        item for item in openings
        if isinstance(item, Mapping)
        and str(item.get("element_id", "")) == shaft_element_id
        and str(item.get("unique_id", "")) == shaft_unique_id
    ]
    if len(shaft_matches) != 1:
        raise MEPNativeRouteBridgeError("The specified shaft Opening is absent or ambiguous in the active Revit project.")
    shaft = shaft_matches[0]

    start = _point(route.get("start_point_mm"), "route.start_point_mm")
    end = _point(route.get("end_point_mm"), "route.end_point_mm")
    shaft_min, shaft_max = _bounds(shaft.get("bounding_box_mm"), "shaft Opening bounding_box_mm")
    if shaft_min[2] > start[2] + 2.0 or shaft_max[2] < end[2] - 2.0:
        raise MEPNativeRouteBridgeError("The native shaft Opening does not span the complete riser vertical extent.")
    _contains_profile(shaft, start, profile_width_mm, profile_depth_mm, "Native shaft Opening")

    crossing_floor_receipts = []
    for index, floor in enumerate(floors):
        if not isinstance(floor, Mapping):
            raise MEPNativeRouteBridgeError(f"Revit floors[{index}] is malformed.")
        floor_min, floor_max = _bounds(floor.get("bounding_box_mm"), f"floors[{index}].bounding_box_mm")
        horizontal_overlap = not (
            start[0] + profile_width_mm / 2.0 < floor_min[0] or
            start[0] - profile_width_mm / 2.0 > floor_max[0] or
            start[1] + profile_depth_mm / 2.0 < floor_min[1] or
            start[1] - profile_depth_mm / 2.0 > floor_max[1]
        )
        vertical_overlap = floor_max[2] > start[2] + 1.0 and floor_min[2] < end[2] - 1.0
        if not horizontal_overlap or not vertical_overlap:
            continue

        hosted_openings = [
            item for item in openings
            if isinstance(item, Mapping)
            and str(item.get("host_element_id", "")) == str(floor.get("element_id", ""))
            and str(item.get("host_unique_id", "")) == str(floor.get("unique_id", ""))
        ]
        # A spanning shaft object alone is not accepted as proof that each
        # actual floor slab has a hosted penetration. Each intersected Floor
        # must expose its own exact, host-bound Opening in the live inventory.
        covering = []
        for opening in hosted_openings:
            try:
                low, high = _bounds(opening.get("bounding_box_mm"), "slab Opening bounding_box_mm")
                if low[2] <= floor_max[2] + 2.0 and high[2] >= floor_min[2] - 2.0:
                    _contains_profile(
                        opening, start, profile_width_mm, profile_depth_mm,
                        "Slab penetration Opening for floor " + str(floor.get("element_id", "")),
                    )
                    covering.append(opening)
            except MEPNativeRouteBridgeError:
                continue
        if not covering:
            raise MEPNativeRouteBridgeError(
                "Riser intersects Revit floor " + str(floor.get("element_id", "")) +
                " without a verified hosted penetration or spanning shaft Opening."
            )
        selected = covering[0]
        crossing_floor_receipts.append({
            "floor_element_id": str(floor.get("element_id", "")),
            "floor_unique_id": str(floor.get("unique_id", "")),
            "opening_element_id": str(selected.get("element_id", "")),
            "opening_unique_id": str(selected.get("unique_id", "")),
            "opening_host_element_id": str(selected.get("host_element_id", "")),
        })

    if not crossing_floor_receipts:
        raise MEPNativeRouteBridgeError("No crossed Revit slab was found; the required shaft/slab coordination evidence is incomplete.")
    return {
        "status": "clearance_verified",
        "host_id": "revit",
        "host_version": str(opening_inventory["host_version"]),
        "document_id": document_id,
        "route_id": str(route.get("route_id", "")),
        "shaft_opening_element_id": shaft_element_id,
        "shaft_opening_unique_id": shaft_unique_id,
        "slab_penetration_count": len(crossing_floor_receipts),
        "slab_penetrations": crossing_floor_receipts,
        "profile_envelope_mm": {"width_mm": profile_width_mm, "depth_mm": profile_depth_mm},
        "linked_models_inspected": 0,
        "engineering_design_performed": False,
        "full_model_clash_detection_performed": False,
    }


def _items_by_id(catalogue: Mapping[str, Any], key: str) -> dict[str, Mapping[str, Any]]:
    raw = catalogue.get(key)
    if not isinstance(raw, list):
        raise MEPNativeRouteBridgeError(f"The active Revit catalogue is missing {key}.")
    result = {}
    for item in raw:
        if not isinstance(item, Mapping):
            raise MEPNativeRouteBridgeError(f"The active Revit {key} contains a malformed record.")
        element_id = str(item.get("id", "")).strip()
        if not element_id or element_id in result:
            raise MEPNativeRouteBridgeError(f"The active Revit {key} contains duplicate or empty IDs.")
        result[element_id] = item
    return result


def _connector_descriptor(
    descriptor: Any,
    catalogue_connectors: Mapping[tuple[str, str, int], Mapping[str, Any]],
    route_kind: str,
    label: str,
    expected_route_point: Sequence[float],
) -> dict[str, Any]:
    if not isinstance(descriptor, Mapping):
        raise MEPNativeRouteBridgeError(f"{label} must be an exact connector descriptor from Revit.")
    try:
        element_id = str(descriptor["element_id"])
        unique_id = str(descriptor["element_unique_id"])
        connector_id = int(descriptor["connector_id"])
        expected_origin = _point(descriptor["expected_origin_mm"], label + ".expected_origin_mm")
        expected_basis = _point(descriptor["expected_basis_z"], label + ".expected_basis_z")
    except (KeyError, TypeError, ValueError) as exc:
        raise MEPNativeRouteBridgeError(f"{label} is missing an exact live Revit connector reference.") from exc
    key = (element_id, unique_id, connector_id)
    live = catalogue_connectors.get(key)
    if live is None:
        raise MEPNativeRouteBridgeError(f"{label} is not present in the live Revit connector inventory.")
    if live.get("is_connected") is not False:
        raise MEPNativeRouteBridgeError(f"{label} is already connected or its connection state is unknown.")
    if live.get("connector_type") != "End" or live.get("domain") != _DOMAIN_BY_ROUTE_KIND[route_kind]:
        raise MEPNativeRouteBridgeError(f"{label} is not a physical end connector in the required Revit MEP domain.")
    live_origin = _point(live.get("origin_mm"), label + ".live_origin_mm")
    live_basis = _point(live.get("expected_basis_z"), label + ".live_basis_z")
    if math.dist(expected_origin, live_origin) > 0.01 or math.dist(expected_basis, live_basis) > 1e-6:
        raise MEPNativeRouteBridgeError(f"{label} changed since the live Revit connector inventory was read.")
    if math.dist(live_origin, expected_route_point) > 2.0:
        raise MEPNativeRouteBridgeError(f"{label} does not coincide with the registered riser endpoint within 2 mm.")
    return {
        "element_id": element_id,
        "element_unique_id": unique_id,
        "connector_id": connector_id,
        "expected_origin_mm": list(expected_origin),
        "expected_basis_z": list(expected_basis),
    }



def _require_live_tool(
    context: Mapping[str, Any], tool_id: str, host_id: str
) -> Mapping[str, Any]:
    tools = context.get("live_tools")
    if not isinstance(tools, list):
        raise MEPNativeRouteBridgeError(f"{host_id} requires its current live native tool catalogue.")
    matches = [item for item in tools if isinstance(item, Mapping) and item.get("tool_id") == tool_id]
    if len(matches) != 1:
        raise MEPNativeRouteBridgeError(
            f"{host_id} must advertise exactly one live {tool_id} action in the active document."
        )
    tool = matches[0]
    if tool.get("host_id", host_id) != host_id or tool.get("read_only") is not False:
        raise MEPNativeRouteBridgeError(f"{host_id} {tool_id} is not an active writable native action.")
    schema = tool.get("schema") or tool.get("input_schema")
    if not isinstance(schema, Mapping) or schema.get("type") != "object":
        raise MEPNativeRouteBridgeError(f"{host_id} {tool_id} has no live object input schema.")
    schema_hash = str(tool.get("schema_sha256", "")).strip().lower()
    if len(schema_hash) != 64 or any(character not in "0123456789abcdef" for character in schema_hash):
        raise MEPNativeRouteBridgeError(f"{host_id} {tool_id} live schema hash is missing or malformed.")
    return tool


def _require_exact_host_clearance_receipt(
    host_context: Mapping[str, Any],
    *,
    host_id: str,
    host_version: str,
    document_id: str,
    route_id: str,
    start: Sequence[float],
    end: Sequence[float],
    profile_width_mm: float,
    profile_depth_mm: float,
    additional_clearance_mm: float,
    allowed_endpoint_object_names: Sequence[str] = (),
    allowed_endpoint_handles: Sequence[str] = (),
) -> Mapping[str, Any]:
    receipts = host_context.get("route_clearance_receipts_by_route_id")
    if not isinstance(receipts, Mapping) or route_id not in receipts:
        raise MEPNativeRouteBridgeError(
            f"{host_id} route '{route_id}' requires a current native geometry-clearance receipt from its active document."
        )
    receipt = receipts[route_id]
    if (not isinstance(receipt, Mapping) or receipt.get("host_id") != host_id
            or receipt.get("host_version") != host_version or receipt.get("document_id") != document_id
            or receipt.get("route_id") != route_id or receipt.get("status") != "clear"
            or receipt.get("verified") is not True or receipt.get("read_only") is not True):
        raise MEPNativeRouteBridgeError(
            f"{host_id} route '{route_id}' clearance receipt is not a verified clear inspection from the exact active document/version."
        )
    if (receipt.get("obstruction_count") != 0 or receipt.get("inspection_error_count", 0) != 0
            or receipt.get("object_inventory_truncated") is not False
            or receipt.get("linked_object_count") != 0):
        raise MEPNativeRouteBridgeError(
            f"{host_id} route '{route_id}' clearance receipt contains clashes, errors, truncation or unresolved links."
        )
    for field, expected in (
        ("start_mm", start), ("end_mm", end), ("profile_width_mm", profile_width_mm),
        ("profile_depth_mm", profile_depth_mm), ("additional_clearance_mm", additional_clearance_mm),
    ):
        actual = receipt.get(field)
        if isinstance(expected, (list, tuple)):
            actual_point = _point(actual, f"{host_id}.{route_id}.{field}")
            if any(abs(actual_point[i] - float(expected[i])) > 0.001 for i in range(3)):
                raise MEPNativeRouteBridgeError(
                    f"{host_id} route '{route_id}' clearance receipt {field} does not match the requested native route."
                )
        elif isinstance(actual, bool) or not isinstance(actual, (int, float)) or not math.isfinite(float(actual)) or abs(float(actual) - float(expected)) > 0.001:
            raise MEPNativeRouteBridgeError(
                f"{host_id} route '{route_id}' clearance receipt {field} does not match the requested native route."
            )
    if list(receipt.get("allowed_endpoint_object_names", [])) != list(allowed_endpoint_object_names):
        raise MEPNativeRouteBridgeError(
            f"{host_id} route '{route_id}' clearance receipt excluded different endpoint objects than the approved route binding."
        )
    if list(receipt.get("allowed_endpoint_handles", [])) != list(allowed_endpoint_handles):
        raise MEPNativeRouteBridgeError(
            f"{host_id} route '{route_id}' clearance receipt excluded different endpoint handles than the approved route binding."
        )
    return receipt


def build_freecad_mep_route_clearance_inspection_requests(
    building_stack: Mapping[str, Any],
    riser_routes: Sequence[Mapping[str, Any]],
    *,
    host_context: Mapping[str, Any],
) -> dict[str, Any]:
    """Build read-only FreeCAD Part-boolean inspection requests before route creation."""
    if not isinstance(host_context, Mapping) or host_context.get("host_id") != "freecad":
        raise MEPNativeRouteBridgeError("A live FreeCAD host context is required to build route clearance requests.")
    host_version = str(host_context.get("host_version", "")).strip()
    document_id = str(host_context.get("document_id", "")).strip()
    if not host_version or not document_id or host_context.get("read_only") is not True:
        raise MEPNativeRouteBridgeError("The FreeCAD clearance request requires an identified read-only active document.")
    validate_mep_riser_routes(building_stack, riser_routes)
    bindings = host_context.get("route_bindings_by_route_id")
    route_ids = {str(route.get("route_id", "")) for route in riser_routes}
    if not isinstance(bindings, Mapping) or set(bindings) != route_ids:
        raise MEPNativeRouteBridgeError("FreeCAD clearance request requires exactly one route binding per submitted riser.")
    tools = host_context.get("live_tools")
    matches = [item for item in tools or [] if isinstance(item, Mapping)
        and item.get("tool_id") == "freecad.inspect_mep_route_clearance"]
    if len(matches) != 1:
        raise MEPNativeRouteBridgeError("The active FreeCAD tool catalogue must advertise exactly one route clearance inspector.")
    tool = matches[0]
    schema = tool.get("schema")
    digest = str(tool.get("schema_sha256", "")).strip().lower()
    if (tool.get("read_only") is not True or not isinstance(schema, Mapping) or schema.get("type") != "object"
            or len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest)):
        raise MEPNativeRouteBridgeError("The live FreeCAD route-clearance inspector is not a complete read-only typed tool.")
    required = {"route_id", "units", "coordinate_system", "start_mm", "end_mm",
        "profile_width_mm", "profile_depth_mm", "additional_clearance_mm", "allowed_endpoint_object_names"}
    props = schema.get("properties", {})
    if not isinstance(props, Mapping) or not required.issubset(props):
        raise MEPNativeRouteBridgeError("The live FreeCAD route-clearance schema does not match the reviewed contract.")
    matrix = _rigid_xy_transform(host_context.get("coordinate_transform_matrix_mm"))
    requests = []
    for route in riser_routes:
        route_id = str(route["route_id"])
        service = str(route["service"]).casefold()
        binding = bindings[route_id]
        kind = str(binding.get("route_kind", "")).casefold()
        if kind not in _ROUTE_KIND_BY_SERVICE.get(service, set()) or kind not in {"pipe", "duct"}:
            raise MEPNativeRouteBridgeError(f"FreeCAD route '{route_id}' requires a compatible pipe or duct route kind.")
        if kind == "pipe":
            width = depth = _finite(binding.get("outer_diameter_mm"), route_id + ".outer_diameter_mm")
            if not 10 <= width <= 2000:
                raise MEPNativeRouteBridgeError("FreeCAD pipe diameter must be between 10 and 2000 mm.")
        else:
            width = _finite(binding.get("duct_width_mm"), route_id + ".duct_width_mm")
            depth = _finite(binding.get("duct_height_mm"), route_id + ".duct_height_mm")
            if not 50 <= width <= 4000 or not 50 <= depth <= 4000:
                raise MEPNativeRouteBridgeError("FreeCAD duct dimensions must each be between 50 and 4000 mm.")
        clearance = _finite(binding.get("additional_clearance_mm", 0.0), route_id + ".additional_clearance_mm")
        if not 0 <= clearance <= 500:
            raise MEPNativeRouteBridgeError("FreeCAD additional clearance must be between 0 and 500 mm.")
        allowed = binding.get("allowed_endpoint_object_names", [])
        if not isinstance(allowed, list) or len(allowed) > 2 or any(not isinstance(x, str) or not x.strip() for x in allowed) or len(set(allowed)) != len(allowed):
            raise MEPNativeRouteBridgeError("FreeCAD endpoint object names must be at most two unique exact document names.")
        start = _transform(route["start_point_mm"], matrix)
        end = _transform(route["end_point_mm"], matrix)
        requests.append({
            "tool_id": "freecad.inspect_mep_route_clearance", "schema_sha256": digest,
            "host_id": "freecad", "host_version": host_version, "document_id": document_id,
            "read_only": True,
            "arguments": {
                "route_id": route_id, "units": "mm", "coordinate_system": "document_world",
                "start_mm": start, "end_mm": end, "profile_width_mm": width,
                "profile_depth_mm": depth, "additional_clearance_mm": clearance,
                "allowed_endpoint_object_names": list(allowed),
            },
        })
    return {
        "schema_version": "1.0.0", "status": "ready_for_read_only_host_inspection",
        "host_id": "freecad", "host_version": host_version, "document_id": document_id,
        "request_count": len(requests), "requests": requests,
        "native_mutation_performed": False, "clearance_verified": False,
    }


def build_autocad_mep_route_clearance_inspection_requests(
    building_stack: Mapping[str, Any],
    riser_routes: Sequence[Mapping[str, Any]],
    *,
    host_context: Mapping[str, Any],
) -> dict[str, Any]:
    """Build read-only AutoCAD Solid3d interference requests before route creation."""
    if not isinstance(host_context, Mapping) or host_context.get("host_id") != "autocad":
        raise MEPNativeRouteBridgeError("A live AutoCAD host context is required to build riser clearance requests.")
    host_version = str(host_context.get("host_version", "")).strip()
    document_id = str(host_context.get("document_id", "")).strip()
    if not host_version or not document_id or host_context.get("read_only") is not True:
        raise MEPNativeRouteBridgeError("AutoCAD clearance requests require an identified read-only active drawing.")
    validate_mep_riser_routes(building_stack, riser_routes)
    bindings = host_context.get("route_bindings_by_route_id")
    route_ids = {str(route.get("route_id", "")) for route in riser_routes}
    if not isinstance(bindings, Mapping) or set(bindings) != route_ids:
        raise MEPNativeRouteBridgeError("AutoCAD clearance requests require exactly one binding per riser route.")
    tools = host_context.get("live_tools")
    matches = [item for item in tools or [] if isinstance(item, Mapping)
        and item.get("tool_id") == "autocad.inspect_mep_riser_clearance"]
    if len(matches) != 1:
        raise MEPNativeRouteBridgeError("The active AutoCAD tool inventory must contain exactly one MEP route clearance inspector.")
    tool = matches[0]
    schema = tool.get("schema")
    digest = str(tool.get("schema_sha256", "")).strip().lower()
    if (tool.get("read_only") is not True or not isinstance(schema, Mapping) or schema.get("type") != "object"
            or len(digest) != 64 or any(ch not in "0123456789abcdef" for ch in digest)):
        raise MEPNativeRouteBridgeError("AutoCAD route clearance tool is not a complete read-only live schema.")
    required = {"route_id", "start_mm", "end_mm", "profile_width_mm", "profile_depth_mm",
        "additional_clearance_mm", "allowed_endpoint_handles", "units", "coordinate_system"}
    if not isinstance(schema.get("properties"), Mapping) or not required.issubset(schema["properties"]):
        raise MEPNativeRouteBridgeError("AutoCAD route clearance schema differs from the reviewed native contract.")
    matrix = _rigid_xy_transform(host_context.get("coordinate_transform_matrix_mm"))
    requests = []
    for route in riser_routes:
        route_id = str(route["route_id"])
        service = str(route["service"]).casefold()
        binding = bindings[route_id]
        if not isinstance(binding, Mapping):
            raise MEPNativeRouteBridgeError(f"AutoCAD route binding '{route_id}' must be an object.")
        kind = str(binding.get("route_kind", "")).casefold()
        if kind not in _ROUTE_KIND_BY_SERVICE.get(service, set()) or kind not in {"pipe", "duct", "conduit"}:
            raise MEPNativeRouteBridgeError(f"AutoCAD route '{route_id}' has an incompatible route kind.")
        if kind in {"pipe", "conduit"}:
            width = depth = _finite(binding.get("outer_diameter_mm"), route_id + ".outer_diameter_mm")
            if not 10 <= width <= 2000:
                raise MEPNativeRouteBridgeError("AutoCAD pipe/conduit diameter must be between 10 and 2000 mm.")
        else:
            width = _finite(binding.get("duct_width_mm"), route_id + ".duct_width_mm")
            depth = _finite(binding.get("duct_height_mm"), route_id + ".duct_height_mm")
            if not 50 <= width <= 5000 or not 50 <= depth <= 5000:
                raise MEPNativeRouteBridgeError("AutoCAD duct dimensions must each be between 50 and 5000 mm.")
        clearance = _finite(binding.get("additional_clearance_mm", 0.0), route_id + ".additional_clearance_mm")
        if not 0 <= clearance <= 500:
            raise MEPNativeRouteBridgeError("AutoCAD additional clearance must be between 0 and 500 mm.")
        handles = binding.get("allowed_endpoint_handles", [])
        if (not isinstance(handles, list) or len(handles) > 2
                or any(not isinstance(value, str) or not value.strip()
                       or any(char not in "0123456789abcdefABCDEF" for char in value)
                       for value in handles)
                or len(set(value.upper() for value in handles)) != len(handles)):
            raise MEPNativeRouteBridgeError("AutoCAD endpoint handles must be at most two unique hexadecimal handles.")
        start = _transform(route["start_point_mm"], matrix)
        end = _transform(route["end_point_mm"], matrix)
        requests.append({
            "tool_id": "autocad.inspect_mep_riser_clearance", "schema_sha256": digest,
            "host_id": "autocad", "host_version": host_version, "document_id": document_id,
            "read_only": True,
            "arguments": {"route_id": route_id, "start_mm": start, "end_mm": end,
                "profile_width_mm": width, "profile_depth_mm": depth,
                "additional_clearance_mm": clearance, "allowed_endpoint_handles": handles,
                "units": "mm", "coordinate_system": "world"},
        })
    return {
        "schema_version": "1.0.0", "status": "ready_for_read_only_host_inspection",
        "host_id": "autocad", "host_version": host_version, "document_id": document_id,
        "request_count": len(requests), "requests": requests,
        "native_mutation_performed": False, "clearance_verified": False,
    }


def compile_host_mep_riser_geometry_actions(
    building_stack: Mapping[str, Any],
    riser_routes: Sequence[Mapping[str, Any]],
    *,
    host_id: str,
    host_context: Mapping[str, Any],
) -> dict[str, Any]:
    """Compile validated risers to each non-Revit host's real editable geometry action.

    FreeCAD and AutoCAD currently create 3D geometry without native MEP
    connector graphs. BIMCraft's live pipe/duct commands create native run
    objects but its current typed contract does not expose verified connector
    topology. These are returned as geometry proposals only, never promoted
    to connected-network evidence.
    """
    host = str(host_id).strip().casefold()
    if host not in {"freecad", "autocad", "bimcraft"}:
        raise MEPNativeRouteBridgeError("The geometry-only host compiler supports FreeCAD, AutoCAD and BIMCraft.")
    if host == "bimcraft":
        raise MEPNativeRouteBridgeError(
            "BIMCraft exposes native pipe/duct creation commands but the pinned live connector contract does not expose "
            "a read-only 3D geometry-interference inspector. Riser mutation is blocked until the active BIMCraft project "
            "can return a verified, complete clearance receipt for the exact route envelope."
        )
    if not isinstance(host_context, Mapping) or host_context.get("host_id") != host:
        raise MEPNativeRouteBridgeError(f"{host} requires a host context from its own live connector session.")
    if host_context.get("read_only") is not True or host_context.get("catalogue_truncated") is not False:
        raise MEPNativeRouteBridgeError(f"{host} host context must be complete and read-only before action compilation.")
    host_version = str(host_context.get("host_version", "")).strip()
    document_id = str(host_context.get("document_id", "")).strip()
    if not host_version or not document_id:
        raise MEPNativeRouteBridgeError(f"{host} host context must identify the active application version and document.")
    if not riser_routes:
        raise MEPNativeRouteBridgeError("At least one validated riser route is required.")
    try:
        validate_mep_riser_routes(building_stack, riser_routes)
    except MEPRiserError as exc:
        raise MEPNativeRouteBridgeError(str(exc)) from exc

    bindings = host_context.get("route_bindings_by_route_id")
    route_ids = {str(route.get("route_id", "")) for route in riser_routes}
    if not isinstance(bindings, Mapping) or set(bindings) != route_ids:
        raise MEPNativeRouteBridgeError(f"{host} requires exactly one native geometry binding for each riser route.")

    actions = []
    limitations = {
        "freecad": [
            "FreeCAD creates a native Part::Feature compound of hollow pipe/duct segment solids, not an Arch/BIM MEP system with connectors.",
            "Elbows, tees, reducers, valves, equipment, hangers, network connectivity, service sizing and clash verification are not performed by this action.",
        ],
        "autocad": [
            "AutoCAD creates one hollow 3DSOLID riser, not an AutoCAD MEP system object with native connectors.",
            "Fittings, branches, system connectivity, service sizing and cross-discipline host clash verification are not performed by this action.",
        ],
        "bimcraft": [
            "BIMCraft pipe/duct commands create native run elements; the current live contract does not expose a verified connector graph or native fitting receipt.",
            "Electrical wire is a 2D command in the pinned local contract and is not accepted as a 3D cross-storey riser route.",
            "Network topology, service sizing, flow/pressure calculations and host-wide clash verification are not performed by this action.",
        ],
    }[host]

    matrix = _rigid_xy_transform(host_context.get("coordinate_transform_matrix_mm"))
    for route in riser_routes:
        route_id = str(route["route_id"])
        service = str(route["service"]).casefold()
        binding = bindings[route_id]
        if not isinstance(binding, Mapping):
            raise MEPNativeRouteBridgeError(f"{host} route binding '{route_id}' must be an object.")
        kind_by_service = {
            "plumbing": {"pipe"},
            "mechanical": {"duct"},
            "electrical": {"conduit"},
        }
        route_kind = str(binding.get("route_kind", "")).casefold()
        if route_kind not in kind_by_service[service]:
            raise MEPNativeRouteBridgeError(
                f"{host} route '{route_id}' kind '{route_kind}' is incompatible with {service} service."
            )
        start = _transform(route["start_point_mm"], matrix)
        end = _transform(route["end_point_mm"], matrix)
        if math.dist(start[:2], end[:2]) > 0.01 or end[2] <= start[2]:
            raise MEPNativeRouteBridgeError(f"{host} route '{route_id}' must remain vertical and ascending after coordinate registration.")

        if host == "freecad":
            tool_id = "freecad.create_mep_route_3d"
            tool = _require_live_tool(host_context, tool_id, host)
            props = tool["schema"].get("properties", {})
            required_props = {"route_kind", "points_mm", "wall_thickness_mm", "units", "coordinate_system", "label"}
            if (not required_props.issubset(props)
                    or props["route_kind"].get("enum") != ["pipe", "duct"]
                    or props["coordinate_system"].get("enum") != ["document_world"]):
                raise MEPNativeRouteBridgeError("The live FreeCAD 3D MEP route schema no longer matches the reviewed tool contract.")
            wall = _finite(binding.get("wall_thickness_mm"), route_id + ".wall_thickness_mm")
            if not 0.5 <= wall <= 100:
                raise MEPNativeRouteBridgeError("FreeCAD route wall thickness must be between 0.5 and 100 mm.")
            args: dict[str, Any] = {
                "route_kind": route_kind, "points_mm": [start, end],
                "wall_thickness_mm": wall, "units": "mm",
                "coordinate_system": "document_world", "label": route_id,
            }
            if route_kind == "pipe":
                size = _finite(binding.get("outer_diameter_mm"), route_id + ".outer_diameter_mm")
                if not 10 <= size <= 2000:
                    raise MEPNativeRouteBridgeError("FreeCAD pipe outer diameter must be between 10 and 2000 mm.")
                args["outer_diameter_mm"] = size
                profile_width = profile_depth = size
            else:
                width = _finite(binding.get("duct_width_mm"), route_id + ".duct_width_mm")
                height = _finite(binding.get("duct_height_mm"), route_id + ".duct_height_mm")
                if not 50 <= width <= 4000 or not 50 <= height <= 4000:
                    raise MEPNativeRouteBridgeError("FreeCAD duct dimensions must each be between 50 and 4000 mm.")
                args.update({"duct_width_mm": width, "duct_height_mm": height})
                profile_width, profile_depth = width, height
            additional_clearance = _finite(binding.get("additional_clearance_mm", 0.0), route_id + ".additional_clearance_mm")
            if not 0 <= additional_clearance <= 500:
                raise MEPNativeRouteBridgeError("FreeCAD additional clearance must be between 0 and 500 mm.")
            allowed_endpoint_names = binding.get("allowed_endpoint_object_names", [])
            if not isinstance(allowed_endpoint_names, list) or len(allowed_endpoint_names) > 2 or any(not isinstance(name, str) or not name.strip() for name in allowed_endpoint_names) or len(set(allowed_endpoint_names)) != len(allowed_endpoint_names):
                raise MEPNativeRouteBridgeError("FreeCAD endpoint object bindings must be zero to two unique exact active-document object names.")
            _require_exact_host_clearance_receipt(
                host_context, host_id=host, host_version=host_version, document_id=document_id,
                route_id=route_id, start=start, end=end, profile_width_mm=profile_width,
                profile_depth_mm=profile_depth, additional_clearance_mm=additional_clearance,
                allowed_endpoint_object_names=allowed_endpoint_names,
            )
            level_id = str(binding.get("level_id", "")).strip()
            if level_id:
                args["level_id"] = level_id
            system_ref = str(binding.get("system_ref", "")).strip()
            if system_ref:
                args["system_ref"] = system_ref

        elif host == "autocad":
            tool_id = "autocad.create_mep_riser_solid"
            tool = _require_live_tool(host_context, tool_id, host)
            props = tool["schema"].get("properties", {})
            required_props = {"route_kind", "start_mm", "end_mm", "wall_thickness_mm", "units", "coordinate_system", "label"}
            if (not required_props.issubset(props)
                    or props["route_kind"].get("enum") != ["pipe", "duct", "conduit"]
                    or props["coordinate_system"].get("enum") != ["world"]):
                raise MEPNativeRouteBridgeError("The live AutoCAD hollow MEP riser schema no longer matches the reviewed tool contract.")
            wall = _finite(binding.get("wall_thickness_mm"), route_id + ".wall_thickness_mm")
            if not 0.5 <= wall <= 100:
                raise MEPNativeRouteBridgeError("AutoCAD riser wall thickness must be between 0.5 and 100 mm.")
            args = {
                "route_kind": route_kind, "start_mm": start, "end_mm": end,
                "wall_thickness_mm": wall, "units": "mm",
                "coordinate_system": "world", "label": route_id,
            }
            if route_kind in {"pipe", "conduit"}:
                diameter = _finite(binding.get("outer_diameter_mm"), route_id + ".outer_diameter_mm")
                if not 10 <= diameter <= 2000:
                    raise MEPNativeRouteBridgeError("AutoCAD pipe/conduit outer diameter must be between 10 and 2000 mm.")
                args["outer_diameter_mm"] = diameter
                profile_width = profile_depth = diameter
            else:
                width = _finite(binding.get("duct_width_mm"), route_id + ".duct_width_mm")
                height = _finite(binding.get("duct_height_mm"), route_id + ".duct_height_mm")
                if not 50 <= width <= 5000 or not 50 <= height <= 5000:
                    raise MEPNativeRouteBridgeError("AutoCAD duct dimensions must each be between 50 and 5000 mm.")
                args.update({"duct_width_mm": width, "duct_height_mm": height})
                profile_width, profile_depth = width, height
            clearance = _finite(binding.get("additional_clearance_mm", 0.0), route_id + ".additional_clearance_mm")
            if not 0 <= clearance <= 500:
                raise MEPNativeRouteBridgeError("AutoCAD additional clearance must be between 0 and 500 mm.")
            handles = binding.get("allowed_endpoint_handles", [])
            if (not isinstance(handles, list) or len(handles) > 2
                    or any(not isinstance(value, str) or not value.strip()
                           or any(char not in "0123456789abcdefABCDEF" for char in value)
                           for value in handles)
                    or len(set(value.upper() for value in handles)) != len(handles)):
                raise MEPNativeRouteBridgeError("AutoCAD endpoint handles must be at most two unique hexadecimal handles.")
            _require_exact_host_clearance_receipt(
                host_context, host_id=host, host_version=host_version, document_id=document_id,
                route_id=route_id, start=start, end=end, profile_width_mm=profile_width,
                profile_depth_mm=profile_depth, additional_clearance_mm=clearance,
                allowed_endpoint_handles=handles,
            )

        else:
            if route_kind != "pipe" and route_kind != "duct":
                raise MEPNativeRouteBridgeError("BIMCraft's live 3D riser path supports pipe and duct only; wire remains 2D.")
            tool_id = "bimcraft.execute"
            tool = _require_live_tool(host_context, tool_id, host)
            command_id = route_kind
            commands = host_context.get("command_catalogue")
            if not isinstance(commands, list):
                raise MEPNativeRouteBridgeError("BIMCraft requires the current live list_commands response.")
            matches = [item for item in commands if isinstance(item, Mapping) and item.get("id") == command_id]
            if len(matches) != 1:
                raise MEPNativeRouteBridgeError(f"BIMCraft live command catalogue must contain exactly one {command_id} command.")
            command = matches[0]
            if command.get("registration_kind") != "edit" or command.get("undoable") is not True:
                raise MEPNativeRouteBridgeError(f"BIMCraft {command_id} is not registered as an undoable native edit.")
            registry_path = Path(__file__).with_name("bimcraft-mep-command-contracts.v1.json")
            try:
                registry = json.loads(registry_path.read_text(encoding="utf-8"))
                contract_properties = registry["commands"][command_id]["parameter_schema"]["properties"]
            except (OSError, ValueError, KeyError, TypeError) as exc:
                raise MEPNativeRouteBridgeError(
                    "The source-pinned local BIMCraft MEP parameter contract is missing or invalid."
                ) from exc
            if not isinstance(contract_properties, Mapping):
                raise MEPNativeRouteBridgeError("The source-pinned BIMCraft parameter schema is malformed.")
            raw_description = command.get("parameters") or command.get("params_doc") or command.get("params") or ""
            description_text = raw_description if isinstance(raw_description, str) else json.dumps(raw_description, sort_keys=True)
            normalized_description = description_text.replace(" ", "").lower()
            required_description_tokens = set(contract_properties)
            required_description_tokens.add("points")
            if any(token.lower() not in description_text.lower() for token in required_description_tokens):
                raise MEPNativeRouteBridgeError(
                    f"BIMCraft {command_id} live command description no longer documents the full pinned local parameter contract."
                )
            if "[[x,y]" not in normalized_description or "[[x,y,z]" not in normalized_description:
                raise MEPNativeRouteBridgeError(
                    f"BIMCraft {command_id} live description must document both supported 2D and 3D point forms."
                )
            type_inventory_doc = str(host_context.get("mep_type_inventory_document_id", "")).strip()
            if type_inventory_doc != document_id:
                raise MEPNativeRouteBridgeError(
                    "BIMCraft MEP type inventory must be tied to the same active document as the live command catalogue."
                )
            if not isinstance(tool["schema"].get("properties"), Mapping) or not {"command", "params"}.issubset(tool["schema"]["properties"]):
                raise MEPNativeRouteBridgeError("BIMCraft live execute tool is not the exact command/params surface.")
            type_names = host_context.get("mep_type_names_by_service", {})
            if not isinstance(type_names, Mapping):
                raise MEPNativeRouteBridgeError("BIMCraft requires a read-only MEP type-name inventory by service.")
            type_name = str(binding.get("type_name", "")).strip()
            available_names = type_names.get(service)
            if not type_name or not isinstance(available_names, list) or type_name not in available_names:
                raise MEPNativeRouteBridgeError(f"BIMCraft {service} type must be selected from the active project's read-only type inventory.")
            size = str(binding.get("size", "")).strip()
            if not size:
                raise MEPNativeRouteBridgeError(f"BIMCraft route '{route_id}' requires an explicit nominal size specification; NextAI does not size it.")
            params = {"points": [start, end], "type": type_name, "size": size}
            system = str(binding.get("system", "")).strip()
            if system:
                available_systems = host_context.get("system_names_by_service", {})
                if not isinstance(available_systems, Mapping) or system not in available_systems.get(service, []):
                    raise MEPNativeRouteBridgeError(f"BIMCraft system '{system}' is not in the active project's system inventory.")
                params["system"] = system
            for key in params:
                if key not in description_text:
                    raise MEPNativeRouteBridgeError(
                        f"BIMCraft live {command_id} command description no longer documents parameter '{key}'."
                    )
            args = {"command": command_id, "params": params}

        actions.append({
            "tool_id": tool_id,
            "route_id": route_id,
            "arguments": args,
            "schema_sha256": str(tool["schema_sha256"]),
            "required_preconditions": {
                "host_id": host,
                "host_version": host_version,
                "document_id": document_id,
                "explicit_local_user_approval_required": True,
                "network_connectivity_verified": False,
                "engineering_design_performed": False,
                "clash_detection_verified": False,
            },
        })

    return {
        "schema_version": "1.0.0",
        "status": "ready_for_explicit_approval",
        "host_id": host,
        "host_version": host_version,
        "document_id": document_id,
        "route_count": len(actions),
        "actions": actions,
        "geometry_only": True,
        "network_connectivity_verified": False,
        "engineering_design_performed": False,
        "clash_detection_verified": False,
        "native_execution_performed": False,
        "limitations": limitations,
    }



def compile_revit_mep_junction_actions(
    network_topology: Mapping[str, Any],
    *,
    revit_mep_catalogue: Mapping[str, Any],
    route_creation_receipts: Sequence[Mapping[str, Any]],
    fitting_bindings_by_junction_id: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any]:
    """Compile reviewed tee nodes into exact live Revit NewTeeFitting actions."""
    from mep_network_coordination import (
        MEPNetworkCoordinationError,
        validate_mep_network_topology,
    )

    if revit_mep_catalogue.get("host_id") != "revit" or revit_mep_catalogue.get("read_only") is not True:
        raise MEPNativeRouteBridgeError("A read-only live Revit type/connector catalogue is required for tee compilation.")
    document_id = str(revit_mep_catalogue.get("document_id", "")).strip()
    host_version = str(revit_mep_catalogue.get("host_version", "")).strip()
    if not document_id or not host_version or revit_mep_catalogue.get("mep_connector_inventory_truncated") is not False:
        raise MEPNativeRouteBridgeError("The active Revit connector inventory is missing, truncated or unidentified.")
    try:
        topology = validate_mep_network_topology(
            network_topology["routes"], network_topology["junctions"]
        )
    except (MEPNetworkCoordinationError, KeyError, TypeError) as exc:
        raise MEPNativeRouteBridgeError(f"MEP topology is not valid for native Revit fitting compilation: {exc}") from exc

    junctions = network_topology["junctions"]
    non_terminal = {
        str(item["node_id"]): item
        for item in junctions
        if str(item.get("fitting_type", "")).casefold() != "terminal"
    }
    if not non_terminal:
        return {
            "schema_version": "1.0.0", "status": "no_fittings_required",
            "host_id": "revit", "document_id": document_id, "host_version": host_version,
            "actions": [], "native_execution_performed": False,
        }
    if set(fitting_bindings_by_junction_id) != set(non_terminal):
        raise MEPNativeRouteBridgeError("Every non-terminal MEP junction requires exactly one live Revit fitting binding.")
    unsupported = sorted(
        node_id for node_id, junction in non_terminal.items()
        if str(junction.get("fitting_type", "")).casefold() != "tee"
    )
    if unsupported:
        raise MEPNativeRouteBridgeError(
            "The current Revit native branch action supports tee fittings only; explicit native actions are still required for "
            + ", ".join(unsupported) + "."
        )

    created_route_owner_ids = set()
    if not route_creation_receipts:
        raise MEPNativeRouteBridgeError(
            "Revit tee compilation must follow successful native route creation and use those exact action receipts."
        )
    for receipt in route_creation_receipts:
        if (not isinstance(receipt, Mapping) or receipt.get("host_id") != "revit"
                or receipt.get("document_id") != document_id or receipt.get("host_version") != host_version
                or receipt.get("status") != "succeeded" or receipt.get("verified") is not True):
            raise MEPNativeRouteBridgeError(
                "Every Revit route receipt must be verified and belong to the same active project/version before tee creation."
            )
        object_ids = receipt.get("native_object_ids")
        if not isinstance(object_ids, list) or not object_ids:
            raise MEPNativeRouteBridgeError("A verified Revit route receipt must expose exact native_object_ids.")
        for value in object_ids:
            element_id = str(value).strip()
            if not element_id or element_id in created_route_owner_ids:
                raise MEPNativeRouteBridgeError("Revit route receipt ElementIds must be unique and non-empty.")
            created_route_owner_ids.add(element_id)

    connectors = {}
    rows = revit_mep_catalogue.get("mep_connector_inventory")
    if not isinstance(rows, list):
        raise MEPNativeRouteBridgeError("The active Revit physical connector inventory is absent.")
    for row in rows:
        if not isinstance(row, Mapping):
            raise MEPNativeRouteBridgeError("The Revit physical connector inventory contains a malformed row.")
        key = (
            str(row.get("owner_element_id", "")),
            str(row.get("owner_unique_id", "")),
            int(row.get("connector_id", -1)),
        )
        if key in connectors:
            raise MEPNativeRouteBridgeError("The Revit physical connector inventory contains duplicate identities.")
        connectors[key] = row

    service_to_kind = {"plumbing": "pipe", "mechanical": "duct"}
    actions = []
    for node_id, junction in non_terminal.items():
        binding = fitting_bindings_by_junction_id[node_id]
        if not isinstance(binding, Mapping):
            raise MEPNativeRouteBridgeError(f"Revit tee binding '{node_id}' must be an object.")
        if binding.get("coordinate_system") != "project_internal_origin":
            raise MEPNativeRouteBridgeError(
                f"Revit tee '{node_id}' connector descriptors must use the active project's internal-origin coordinate system."
            )
        service = str(junction.get("service", "")).casefold()
        route_kind = str(binding.get("route_kind", "")).casefold()
        if service not in service_to_kind or route_kind != service_to_kind[service]:
            raise MEPNativeRouteBridgeError(
                f"Revit native tee supports only plumbing/Pipe or mechanical/Duct at junction '{node_id}'."
            )
        center = _point(binding.get("center_mm"), node_id + ".center_mm")
        start = _connector_descriptor(
            binding.get("run_start"), connectors, route_kind, node_id + ".run_start", center
        )
        end = _connector_descriptor(
            binding.get("run_end"), connectors, route_kind, node_id + ".run_end", center
        )
        branch = _connector_descriptor(
            binding.get("branch"), connectors, route_kind, node_id + ".branch", center
        )
        owner_ids = {
            start["element_id"], end["element_id"], branch["element_id"]
        }
        if not owner_ids.issubset(created_route_owner_ids):
            raise MEPNativeRouteBridgeError(
                f"Revit tee '{node_id}' connector owners must come from the verified route-creation receipts supplied for this package."
            )
        if len(owner_ids) != 3:
            raise MEPNativeRouteBridgeError(
                f"Revit tee '{node_id}' requires three distinct native pipe/duct owners."
            )
        actions.append({
            "tool_id": "revit.create_mep_tee",
            "junction_id": node_id,
            "arguments": {
                "route_kind": route_kind,
                "run_start": start,
                "run_end": end,
                "branch": branch,
                "units": "mm",
            },
            "source_reference": str(junction.get("source_reference", "")),
            "native_fitting_reference": str(junction.get("native_fitting_reference", "")),
            "required_preconditions": {
                "host_id": "revit",
                "host_version": host_version,
                "document_id": document_id,
                "three_exact_live_physical_connectors_required": True,
                "local_approval_required": True,
            },
        })
    return {
        "schema_version": "1.0.0",
        "status": "ready_for_explicit_approval",
        "host_id": "revit",
        "host_version": host_version,
        "document_id": document_id,
        "topology_status": topology["status"],
        "junction_count": len(actions),
        "actions": actions,
        "native_execution_performed": False,
        "network_connectivity_verified": False,
    }


def build_revit_mep_network_inspection_arguments(
    *,
    revit_mep_catalogue: Mapping[str, Any],
    route_creation_receipts: Sequence[Mapping[str, Any]],
    fitting_creation_receipts: Sequence[Mapping[str, Any]],
    terminal_element_ids: Sequence[str],
    permitted_open_end_connectors: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Bind the read-only Revit component audit to exact post-creation action receipts."""
    if revit_mep_catalogue.get("host_id") != "revit" or revit_mep_catalogue.get("read_only") is not True:
        raise MEPNativeRouteBridgeError("A read-only Revit connector catalogue is required for post-creation network audit.")
    document_id = str(revit_mep_catalogue.get("document_id", "")).strip()
    host_version = str(revit_mep_catalogue.get("host_version", "")).strip()
    if not document_id or not host_version or revit_mep_catalogue.get("mep_connector_inventory_truncated") is not False:
        raise MEPNativeRouteBridgeError("The post-creation network audit requires a complete active Revit connector catalogue.")

    expected = set()
    for receipt in list(route_creation_receipts) + list(fitting_creation_receipts):
        if (not isinstance(receipt, Mapping) or receipt.get("host_id") != "revit"
                or receipt.get("document_id") != document_id
                or receipt.get("host_version") != host_version
                or receipt.get("status") != "succeeded" or receipt.get("verified") is not True):
            raise MEPNativeRouteBridgeError("Every Revit route/fitting audit input must be a verified successful receipt from the same active project/version.")
        ids = receipt.get("native_object_ids")
        if not isinstance(ids, list) or not ids:
            raise MEPNativeRouteBridgeError("A verified Revit route/fitting receipt must expose native_object_ids.")
        for value in ids:
            element_id = str(value).strip()
            if not element_id or element_id in expected:
                raise MEPNativeRouteBridgeError("Created Revit MEP component ElementIds must be unique and non-empty.")
            expected.add(element_id)

    catalogue_rows = revit_mep_catalogue.get("mep_connector_inventory")
    if not isinstance(catalogue_rows, list):
        raise MEPNativeRouteBridgeError("The fresh post-creation Revit physical connector inventory is absent.")
    catalogue_ids = set()
    connector_identity_set = set()
    for row in catalogue_rows:
        if not isinstance(row, Mapping):
            raise MEPNativeRouteBridgeError("The fresh Revit connector inventory contains a malformed row.")
        owner_id = str(row.get("owner_element_id", ""))
        owner_unique_id = str(row.get("owner_unique_id", ""))
        connector_id = int(row.get("connector_id", -1))
        identity = (owner_id, owner_unique_id, connector_id)
        if not owner_id or not owner_unique_id or connector_id < 0 or identity in connector_identity_set:
            raise MEPNativeRouteBridgeError("The fresh Revit connector inventory contains empty or duplicate identities.")
        connector_identity_set.add(identity)
        catalogue_ids.add(owner_id)
    if not expected.issubset(catalogue_ids):
        missing_created = sorted(expected - catalogue_ids)
        raise MEPNativeRouteBridgeError(
            "The fresh post-creation connector inventory does not contain every receipt-bound network element: "
            + ", ".join(missing_created) + "."
        )
    terminal_ids = {str(value).strip() for value in terminal_element_ids}
    if not terminal_ids or "" in terminal_ids or len(terminal_ids) != len(terminal_element_ids):
        raise MEPNativeRouteBridgeError("At least one unique exact Revit terminal ElementId is required to seed the network audit.")
    if not terminal_ids.issubset(catalogue_ids):
        raise MEPNativeRouteBridgeError("Every terminal seed must be present in the active Revit physical connector inventory.")
    if terminal_ids & expected:
        raise MEPNativeRouteBridgeError("Created route/fitting IDs cannot also be declared as pre-existing terminal seed IDs.")
    expected.update(terminal_ids)

    connector_rows = {}
    for row in revit_mep_catalogue.get("mep_connector_inventory", []):
        if not isinstance(row, Mapping):
            continue
        key = (
            str(row.get("owner_element_id", "")),
            str(row.get("owner_unique_id", "")),
            int(row.get("connector_id", -1)),
        )
        connector_rows[key] = row
    permitted = []
    seen = set()
    for descriptor in permitted_open_end_connectors:
        if not isinstance(descriptor, Mapping):
            raise MEPNativeRouteBridgeError("Each permitted open terminal connector must be an exact Revit connector descriptor.")
        key = (
            str(descriptor.get("element_id", "")),
            str(descriptor.get("element_unique_id", "")),
            int(descriptor.get("connector_id", -1)),
        )
        row = connector_rows.get(key)
        if row is None or row.get("is_connected") is not False or row.get("connector_type") != "End":
            raise MEPNativeRouteBridgeError("A permitted open endpoint is absent, connected or no longer a physical End connector.")
        if key in seen:
            raise MEPNativeRouteBridgeError("Permitted open terminal connector identities must be unique.")
        seen.add(key)
        permitted.append({
            "element_id": key[0],
            "element_unique_id": key[1],
            "connector_id": key[2],
        })

    return {
        "seed_element_ids": sorted(terminal_ids),
        "expected_component_element_ids": sorted(expected),
        "permitted_open_end_connectors": permitted,
    }


def build_revit_riser_clearance_inspection_arguments(
    riser_routes: Sequence[Mapping[str, Any]],
    *,
    route_bindings_by_route_id: Mapping[str, Mapping[str, Any]],
    coordinate_transform_matrix_mm: Sequence[Sequence[float]],
    additional_clearance_mm: float = 0.0,
) -> dict[str, Any]:
    """Create arguments for the read-only active-document Revit solid-clearance scan."""
    matrix = _rigid_xy_transform(coordinate_transform_matrix_mm)
    additional_clearance = _finite(additional_clearance_mm, "additional_clearance_mm")
    if additional_clearance < 0 or additional_clearance > 500:
        raise MEPNativeRouteBridgeError("additional_clearance_mm must be between 0 and 500 mm.")
    if not riser_routes or set(route_bindings_by_route_id) != {
        str(route.get("route_id", "")) for route in riser_routes
    }:
        raise MEPNativeRouteBridgeError("Every riser requires one exact route binding before Revit clash inspection.")
    compiled = []
    for route in riser_routes:
        route_id = str(route["route_id"])
        binding = route_bindings_by_route_id[route_id]
        route_kind = str(binding.get("route_kind", "")).casefold()
        service = str(route.get("service", "")).casefold()
        if route_kind not in _ROUTE_KIND_BY_SERVICE.get(service, set()):
            raise MEPNativeRouteBridgeError(f"Route '{route_id}' has an incompatible Revit route_kind.")
        if route_kind in {"pipe", "conduit"}:
            diameter = _finite(binding.get("diameter_mm"), route_id + ".diameter_mm")
            if not 6 <= diameter <= 2000:
                raise MEPNativeRouteBridgeError("Revit pipe/conduit diameter must be between 6 and 2000 mm.")
            width = depth = diameter
        else:
            width = _finite(binding.get("width_mm"), route_id + ".width_mm")
            depth = _finite(binding.get("height_mm"), route_id + ".height_mm")
            if not 50 <= width <= 5000 or not 50 <= depth <= 5000:
                raise MEPNativeRouteBridgeError("Revit duct/cable tray dimensions must each be between 50 and 5000 mm.")
        start = _transform(route["start_point_mm"], matrix)
        end = _transform(route["end_point_mm"], matrix)
        if abs(start[0] - end[0]) > 0.01 or abs(start[1] - end[1]) > 0.01 or end[2] <= start[2]:
            raise MEPNativeRouteBridgeError("Registered Revit route points are not vertically aligned and ascending.")
        allowed = []
        for label in ("start_connection", "end_connection"):
            descriptor = binding.get(label)
            if not isinstance(descriptor, Mapping):
                raise MEPNativeRouteBridgeError(f"Route '{route_id}' requires exact {label} owner identity for clash inspection.")
            owner_id = str(descriptor.get("element_id", "")).strip()
            owner_unique_id = str(descriptor.get("element_unique_id", "")).strip()
            if not owner_id or not owner_unique_id:
                raise MEPNativeRouteBridgeError(f"Route '{route_id}' {label} requires ElementId and UniqueId.")
            allowed.append({"element_id": owner_id, "element_unique_id": owner_unique_id})
        if allowed[0] == allowed[1]:
            raise MEPNativeRouteBridgeError(f"Route '{route_id}' cannot use the same owner at both endpoints.")
        compiled.append({
            "route_id": route_id,
            "start_mm": start,
            "end_mm": end,
            "profile_width_mm": width,
            "profile_depth_mm": depth,
            "additional_clearance_mm": additional_clearance,
            "allowed_endpoint_elements": allowed,
        })
    return {"routes": compiled}


def compile_revit_mep_riser_actions(
    building_stack: Mapping[str, Any],
    riser_routes: Sequence[Mapping[str, Any]],
    *,
    revit_mep_catalogue: Mapping[str, Any],
    level_element_ids_by_building_level_id: Mapping[str, str],
    route_bindings_by_route_id: Mapping[str, Mapping[str, Any]],
    coordinate_transform_matrix_mm: Sequence[Sequence[float]],
    opening_inventory: Mapping[str, Any],
    route_clearance_scan: Mapping[str, Any],
    additional_clearance_mm: float = 0.0,
) -> dict[str, Any]:
    """Compile each reviewed riser into an approval-gated native Revit route action."""
    if not riser_routes:
        raise MEPNativeRouteBridgeError("At least one validated riser route is required for native Revit compilation.")
    try:
        validated = validate_mep_riser_routes(building_stack, riser_routes)
    except MEPRiserError as exc:
        raise MEPNativeRouteBridgeError(str(exc)) from exc

    if revit_mep_catalogue.get("host_id") != "revit" or revit_mep_catalogue.get("read_only") is not True:
        raise MEPNativeRouteBridgeError("A read-only live Revit MEP type/connector catalogue is required.")
    document_id = str(revit_mep_catalogue.get("document_id", "")).strip()
    host_version = str(revit_mep_catalogue.get("host_version", "")).strip()
    if not document_id or not host_version:
        raise MEPNativeRouteBridgeError("The live Revit catalogue must identify its active project and host version.")
    if revit_mep_catalogue.get("mep_connector_inventory_truncated") is not False:
        raise MEPNativeRouteBridgeError("A truncated Revit connector inventory cannot authorize route compilation.")
    if opening_inventory.get("document_id") != document_id or opening_inventory.get("host_version") != host_version:
        raise MEPNativeRouteBridgeError("The Revit Opening inventory and MEP type catalogue are from different host sessions/documents.")
    if opening_inventory.get("linked_model_count") != 0:
        raise MEPNativeRouteBridgeError("Linked Revit models have not been coordinated; riser action compilation is blocked.")
    if (not isinstance(route_clearance_scan, Mapping)
            or route_clearance_scan.get("host_id") != "revit"
            or route_clearance_scan.get("read_only") is not True
            or route_clearance_scan.get("document_id") != document_id
            or route_clearance_scan.get("host_version") != host_version
            or route_clearance_scan.get("status") != "clear"
            or route_clearance_scan.get("linked_model_count") != 0
            or route_clearance_scan.get("linked_model_geometry_inspected") is not False):
        raise MEPNativeRouteBridgeError(
            "A clear, read-only Revit solid-intersection inspection from the same active document/version is required."
        )
    scan_routes = route_clearance_scan.get("routes")
    if not isinstance(scan_routes, list) or route_clearance_scan.get("route_count") != len(riser_routes):
        raise MEPNativeRouteBridgeError("The Revit clearance scan is incomplete or has a mismatched route count.")
    scan_by_id = {}
    for row in scan_routes:
        if not isinstance(row, Mapping):
            raise MEPNativeRouteBridgeError("The Revit clearance scan contains a malformed route result.")
        route_id = str(row.get("route_id", ""))
        if not route_id or route_id in scan_by_id:
            raise MEPNativeRouteBridgeError("The Revit clearance scan route IDs must be unique and non-empty.")
        if (row.get("status") != "clear" or row.get("obstruction_count") != 0
                or row.get("obstruction_inventory_truncated") is not False):
            raise MEPNativeRouteBridgeError(
                f"Revit route '{route_id}' has a detected obstruction or incomplete solid-intersection scan."
            )
        ignored_ids = row.get("ignored_endpoint_element_ids")
        if not isinstance(ignored_ids, list) or len(ignored_ids) != 2:
            raise MEPNativeRouteBridgeError(
                f"Revit route '{route_id}' clearance scan must identify exactly two allowed endpoint owners."
            )
        scan_by_id[route_id] = row
    if set(scan_by_id) != {str(route.get("route_id", "")) for route in riser_routes}:
        raise MEPNativeRouteBridgeError("The Revit clearance scan does not cover exactly the submitted riser routes.")

    matrix = _rigid_xy_transform(coordinate_transform_matrix_mm)
    levels = _items_by_id(revit_mep_catalogue, "levels")
    if set(level_element_ids_by_building_level_id) != {
        str(level.get("level_id", "")) for level in building_stack.get("levels", [])
    }:
        raise MEPNativeRouteBridgeError("Every building level requires exactly one explicit active Revit Level mapping.")
    native_level_map = {}
    for building_level_id, native_id in level_element_ids_by_building_level_id.items():
        native_id = str(native_id)
        if native_id not in levels:
            raise MEPNativeRouteBridgeError(
                f"Building level '{building_level_id}' maps to a Revit Level absent from the active project catalogue."
            )
        native_level_map[str(building_level_id)] = native_id

    connector_rows = revit_mep_catalogue.get("mep_connector_inventory")
    if not isinstance(connector_rows, list):
        raise MEPNativeRouteBridgeError("The live Revit connector inventory is missing.")
    connectors = {}
    for row in connector_rows:
        if not isinstance(row, Mapping):
            raise MEPNativeRouteBridgeError("The live Revit connector inventory contains a malformed row.")
        key = (str(row.get("owner_element_id", "")), str(row.get("owner_unique_id", "")), int(row.get("connector_id", -1)))
        if key in connectors:
            raise MEPNativeRouteBridgeError("The live Revit connector inventory contains duplicate connector identities.")
        connectors[key] = row

    if not isinstance(route_bindings_by_route_id, Mapping) or set(route_bindings_by_route_id) != {
        str(route.get("route_id", "")) for route in riser_routes
    }:
        raise MEPNativeRouteBridgeError("Every riser requires exactly one explicit Revit route binding.")
    additional_clearance = _finite(additional_clearance_mm, "additional_clearance_mm")
    if additional_clearance < 0 or additional_clearance > 500:
        raise MEPNativeRouteBridgeError("additional_clearance_mm must be between 0 and 500 mm.")

    actions = []
    clearance_receipts = []
    for route in riser_routes:
        route_id = str(route["route_id"])
        binding = route_bindings_by_route_id[route_id]
        if not isinstance(binding, Mapping):
            raise MEPNativeRouteBridgeError(f"Route binding for '{route_id}' must be an object.")
        if str(binding.get("shaft_id", "")).strip() != str(route.get("shaft_id", "")).strip():
            raise MEPNativeRouteBridgeError(f"Route '{route_id}' Revit binding must preserve its exact source shaft_id.")
        route_kind = str(binding.get("route_kind", "")).casefold()
        service = str(route["service"]).casefold()
        if route_kind not in _ROUTE_KIND_BY_SERVICE[service]:
            raise MEPNativeRouteBridgeError(
                f"Revit route kind '{route_kind}' is not compatible with '{service}' service."
            )
        curve_catalogue_key, system_class = _CATALOGUE_BY_ROUTE_KIND[route_kind]
        curve_types = _items_by_id(revit_mep_catalogue, curve_catalogue_key)
        curve_type_id = str(binding.get("curve_type_id", ""))
        if curve_type_id not in curve_types:
            raise MEPNativeRouteBridgeError(f"Route '{route_id}' curve_type_id is not from the active Revit catalogue.")
        system_type_id = None
        if system_class:
            systems_key = "pipe_system_types" if route_kind == "pipe" else "mechanical_system_types"
            systems = _items_by_id(revit_mep_catalogue, systems_key)
            system_type_id = str(binding.get("system_type_id", ""))
            if system_type_id not in systems:
                raise MEPNativeRouteBridgeError(f"Route '{route_id}' system_type_id is not from the active Revit catalogue.")
        segment_level_id = str(binding.get("segment_level_id", ""))
        if segment_level_id not in levels:
            raise MEPNativeRouteBridgeError(f"Route '{route_id}' segment_level_id is not a live Revit Level ElementId.")
        # The segment's native reference level must correspond to one of the two
        # building levels joined by this riser; the route itself remains 3D.
        permitted_segment_levels = {
            native_level_map[str(route["from_level_id"])],
            native_level_map[str(route["to_level_id"])],
        }
        if segment_level_id not in permitted_segment_levels:
            raise MEPNativeRouteBridgeError(f"Route '{route_id}' segment_level_id must map to one of its connected building levels.")

        if route_kind in {"pipe", "conduit"}:
            diameter = _finite(binding.get("diameter_mm"), route_id + ".diameter_mm")
            if not 6 <= diameter <= 2000:
                raise MEPNativeRouteBridgeError("Revit pipe/conduit diameter must be between 6 and 2000 mm.")
            profile_width = profile_depth = diameter + 2.0 * additional_clearance
            size_arguments = {"diameter_mm": diameter}
        else:
            width = _finite(binding.get("width_mm"), route_id + ".width_mm")
            height = _finite(binding.get("height_mm"), route_id + ".height_mm")
            if not 50 <= width <= 5000 or not 50 <= height <= 5000:
                raise MEPNativeRouteBridgeError("Revit duct/cable tray dimensions must each be between 50 and 5000 mm.")
            profile_width = width + 2.0 * additional_clearance
            profile_depth = height + 2.0 * additional_clearance
            size_arguments = {"width_mm": width, "height_mm": height}

        start = _transform(route["start_point_mm"], matrix)
        end = _transform(route["end_point_mm"], matrix)
        registered_route = dict(route)
        registered_route["start_point_mm"] = start
        registered_route["end_point_mm"] = end
        opening_receipt = validate_revit_riser_openings(
            registered_route, binding, opening_inventory,
            profile_width_mm=profile_width, profile_depth_mm=profile_depth,
        )
        clearance_receipts.append(opening_receipt)
        if abs(start[0] - end[0]) > 0.01 or abs(start[1] - end[1]) > 0.01 or end[2] <= start[2]:
            raise MEPNativeRouteBridgeError("Registered Revit route points are not vertically aligned and ascending.")
        start_connection = _connector_descriptor(
            binding.get("start_connection"), connectors, route_kind, route_id + ".start_connection", start
        )
        end_connection = _connector_descriptor(
            binding.get("end_connection"), connectors, route_kind, route_id + ".end_connection", end
        )
        expected_endpoint_ids = sorted({
            start_connection["element_id"], end_connection["element_id"]
        })
        if sorted(str(value) for value in scan_by_id[route_id]["ignored_endpoint_element_ids"]) != expected_endpoint_ids:
            raise MEPNativeRouteBridgeError(
                f"Revit route '{route_id}' clearance scan excluded different endpoint owners than the exact live connectors."
            )
        scan_row = scan_by_id[route_id]
        expected_scan_width = diameter if route_kind in {"pipe", "conduit"} else width
        expected_scan_depth = diameter if route_kind in {"pipe", "conduit"} else height
        expected_scan = {
            "start_mm": start,
            "end_mm": end,
            "profile_width_mm": expected_scan_width,
            "profile_depth_mm": expected_scan_depth,
            "additional_clearance_mm": additional_clearance,
        }
        for field, expected_value in expected_scan.items():
            actual_value = scan_row.get(field)
            if isinstance(expected_value, list):
                try:
                    actual_point = _point(actual_value, f"clearance_scan.{route_id}.{field}")
                except MEPNativeRouteBridgeError as exc:
                    raise MEPNativeRouteBridgeError(
                        f"Revit route '{route_id}' clearance scan is missing its exact inspected {field}."
                    ) from exc
                if any(abs(actual_point[index] - expected_value[index]) > 0.001 for index in range(3)):
                    raise MEPNativeRouteBridgeError(
                        f"Revit route '{route_id}' clearance scan {field} does not match the requested native route."
                    )
            elif isinstance(actual_value, bool) or not isinstance(actual_value, (int, float)) or \
                    not math.isfinite(float(actual_value)) or abs(float(actual_value) - float(expected_value)) > 0.001:
                raise MEPNativeRouteBridgeError(
                    f"Revit route '{route_id}' clearance scan {field} does not match the requested native route."
                )
        if (start_connection["element_unique_id"], start_connection["connector_id"]) == (
            end_connection["element_unique_id"], end_connection["connector_id"]
        ):
            raise MEPNativeRouteBridgeError("A riser cannot connect both ends to the same physical connector.")

        arguments = {
            "route_kind": route_kind,
            "system_type_id": system_type_id,
            "curve_type_id": curve_type_id,
            "level_id": segment_level_id,
            "segment_level_ids": [segment_level_id],
            "points_mm": [start, end],
            "start_connection": start_connection,
            "end_connection": end_connection,
            **size_arguments,
            "units": "mm",
            "coordinate_system": "project_internal_origin",
            "label": route_id,
        }
        actions.append({
            "tool_id": "revit.create_mep_route",
            "route_id": route_id,
            "arguments": arguments,
            "required_preconditions": {
                "host_id": "revit",
                "document_id": document_id,
                "host_version": host_version,
                "opening_clearance_receipt_status": "clearance_verified",
                "explicit_local_user_approval_required": True,
            },
        })

    return {
        "schema_version": "1.0.0",
        "status": "ready_for_explicit_approval",
        "host_id": "revit",
        "host_version": host_version,
        "document_id": document_id,
        "native_tool": "revit.create_mep_route",
        "route_count": len(actions),
        "actions": actions,
        "opening_clearance_receipts": clearance_receipts,
        "native_execution_performed": False,
        "engineering_design_performed": False,
        "full_building_network_graph_verified": False,
        "construction_approved": False,
    }
