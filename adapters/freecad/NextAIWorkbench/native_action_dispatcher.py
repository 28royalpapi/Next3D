"""Live FreeCAD-native tools used by the shared standalone NextAI handoff."""
from __future__ import annotations

import hashlib
import json
import math
import uuid
from typing import Any, Mapping


SCHEMA_VERSION = "freecad-draft-api-1.1.0"
SESSION_ID = uuid.uuid4().hex


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")


def _tool(tool_id: str, schema: Mapping[str, Any], *, read_only: bool) -> dict[str, Any]:
    return {
        "host": "freecad",
        "tool_id": tool_id,
        "schema_version": SCHEMA_VERSION,
        "schema": dict(schema),
        "schema_sha256": hashlib.sha256(_canonical(schema)).hexdigest(),
        "read_only": read_only,
    }


def build_live_tools() -> list[dict[str, Any]]:
    """Return tools executable by this adapter, not inferred from toolbar labels."""
    line_schema = {
        "type": "object",
        "properties": {
            "start": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
            "end": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
            "units": {"type": "string", "enum": ["mm"]},
            "coordinate_system": {"type": "string", "enum": ["document_world"]},
            "label": {"type": "string", "minLength": 1, "maxLength": 120},
        },
        "required": ["start", "end", "units", "coordinate_system"],
        "additionalProperties": False,
    }
    modify_line_schema = {
        "type": "object",
        "properties": {
            "object_name": {"type": "string", "minLength": 1, "maxLength": 120},
            "start": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
            "end": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
            "units": {"type": "string", "enum": ["mm"]},
            "coordinate_system": {"type": "string", "enum": ["document_world"]},
        },
        "required": ["object_name", "start", "end", "units", "coordinate_system"],
        "additionalProperties": False,
    }
    polyline_schema = {
        "type": "object",
        "properties": {
            "points": {"type": "array", "items": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3}, "minItems": 2, "maxItems": 1000},
            "closed": {"type": "boolean"},
            "units": {"type": "string", "enum": ["mm"]},
            "coordinate_system": {"type": "string", "enum": ["document_world"]},
            "label": {"type": "string", "minLength": 1, "maxLength": 120},
        },
        "required": ["points", "closed", "units", "coordinate_system"],
        "additionalProperties": False,
    }
    circle_schema = {
        "type": "object",
        "properties": {
            "center": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
            "radius": {"type": "number", "exclusiveMinimum": 0, "maximum": 1000000},
            "units": {"type": "string", "enum": ["mm"]},
            "coordinate_system": {"type": "string", "enum": ["document_world"]},
            "label": {"type": "string", "minLength": 1, "maxLength": 120},
        },
        "required": ["center", "radius", "units", "coordinate_system"],
        "additionalProperties": False,
    }
    dimension_schema = {
        "type": "object",
        "properties": {
            "start": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
            "end": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
            "dimension_line_point": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
            "units": {"type": "string", "enum": ["mm"]},
            "coordinate_system": {"type": "string", "enum": ["document_world"]},
            "label": {"type": "string", "minLength": 1, "maxLength": 120},
        },
        "required": ["start", "end", "dimension_line_point", "units", "coordinate_system"],
        "additionalProperties": False,
    }
    floor_plan_schema = {
        "type": "object",
        "properties": {
            "floor_plan_json": {"type": "string", "minLength": 10, "maxLength": 1_000_000},
        },
        "required": ["floor_plan_json"],
        "additionalProperties": False,
    }
    stair_schema = {
        "type": "object",
        "properties": {
            "source_level_id": {"type": "string", "minLength": 1, "maxLength": 120},
            "upper_level_id": {"type": "string", "minLength": 1, "maxLength": 120},
            "stair_spec_json": {"type": "string", "minLength": 80, "maxLength": 100000},
        },
        "required": ["source_level_id", "upper_level_id", "stair_spec_json"],
        "additionalProperties": False,
    }
    mep_schema = {
        "type": "object",
        "properties": {
            "architectural_plan_json": {"type": "string", "minLength": 10, "maxLength": 1_000_000},
            "mep_drawing_json": {"type": "string", "minLength": 10, "maxLength": 1_000_000},
        },
        "required": ["architectural_plan_json", "mep_drawing_json"],
        "additionalProperties": False,
    }
    multi_storey_mep_schema = {
        "type": "object",
        "properties": {
            "mep_package_json": {"type": "string", "minLength": 100, "maxLength": 1_000_000},
        },
        "required": ["mep_package_json"],
        "additionalProperties": False,
    }
    undo_schema = {
        "type": "object",
        "properties": {
            "target_request_id": {"type": "string", "minLength": 32, "maxLength": 32, "pattern": "^[0-9a-f]{32}$"},
        },
        "required": ["target_request_id"],
        "additionalProperties": False,
    }
    inspect_schema = {
        "type": "object",
        "properties": {},
        "additionalProperties": False,
    }
    select_schema = {
        "type": "object",
        "properties": {
            "object_names": {
                "type": "array", "items": {"type": "string", "minLength": 1, "maxLength": 256},
                "minItems": 1, "maxItems": 500,
            },
        },
        "required": ["object_names"],
        "additionalProperties": False,
    }
    mechanical_part_schema = {
        "type": "object",
        "properties": {"part_spec_json": {"type": "string", "minLength": 20, "maxLength": 100000}},
        "required": ["part_spec_json"],
        "additionalProperties": False,
    }
    part_feature_schema = {
        "type": "object",
        "properties": {
            "operation": {"type": "string", "enum": [
                "extrude", "revolve", "boolean_union", "boolean_subtract",
                "boolean_intersect", "fillet", "chamfer"
            ]},
            "input_object_names": {
                "type": "array", "items": {"type": "string", "minLength": 1, "maxLength": 256},
                "minItems": 1, "maxItems": 50
            },
            "units": {"type": "string", "enum": ["mm"]},
            "coordinate_system": {"type": "string", "enum": ["document_world"]},
            "vector_mm": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
            "axis_origin_mm": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
            "axis_direction": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
            "angle_degrees": {"type": "number", "exclusiveMinimum": 0, "maximum": 360},
            "edge_indices": {
                "type": "array", "items": {"type": "integer", "minimum": 1},
                "minItems": 1, "maxItems": 5000
            },
            "radius_mm": {"type": "number", "exclusiveMinimum": 0},
            "distance_mm": {"type": "number", "exclusiveMinimum": 0},
            "label": {"type": "string", "maxLength": 120}
        },
        "required": ["operation", "input_object_names", "units", "coordinate_system"],
        "additionalProperties": False
    }
    mep_route_3d_schema = {
        "type": "object",
        "properties": {
            "route_kind": {"type": "string", "enum": ["pipe", "duct"]},
            "points_mm": {
                "type": "array", "items": {
                    "type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3
                }, "minItems": 2, "maxItems": 500
            },
            "outer_diameter_mm": {"type": "number", "minimum": 10, "maximum": 2000},
            "duct_width_mm": {"type": "number", "minimum": 50, "maximum": 4000},
            "duct_height_mm": {"type": "number", "minimum": 50, "maximum": 4000},
            "wall_thickness_mm": {"type": "number", "minimum": 0.5, "maximum": 100},
            "units": {"type": "string", "enum": ["mm"]},
            "coordinate_system": {"type": "string", "enum": ["document_world"]},
            "level_id": {"type": "string", "maxLength": 120},
            "system_ref": {"type": "string", "maxLength": 160},
            "label": {"type": "string", "minLength": 1, "maxLength": 120}
        },
        "required": ["route_kind", "points_mm", "wall_thickness_mm", "units", "coordinate_system", "label"],
        "allOf": [
            {"if": {"properties": {"route_kind": {"const": "pipe"}}, "required": ["route_kind"]},
             "then": {"required": ["outer_diameter_mm"]}},
            {"if": {"properties": {"route_kind": {"const": "duct"}}, "required": ["route_kind"]},
             "then": {"required": ["duct_width_mm", "duct_height_mm"]}}
        ],
        "additionalProperties": False
    }
    mep_route_clearance_schema = {
        "type": "object",
        "properties": {
            "route_id": {"type": "string", "minLength": 1, "maxLength": 120},
            "units": {"type": "string", "enum": ["mm"]},
            "coordinate_system": {"type": "string", "enum": ["document_world"]},
            "start_mm": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
            "end_mm": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
            "profile_width_mm": {"type": "number", "exclusiveMinimum": 0, "maximum": 10000},
            "profile_depth_mm": {"type": "number", "exclusiveMinimum": 0, "maximum": 10000},
            "additional_clearance_mm": {"type": "number", "minimum": 0, "maximum": 500},
            "allowed_endpoint_object_names": {
                "type": "array", "items": {"type": "string", "minLength": 1, "maxLength": 256},
                "minItems": 0, "maxItems": 2
            }
        },
        "required": [
            "route_id", "units", "coordinate_system", "start_mm", "end_mm",
            "profile_width_mm", "profile_depth_mm", "additional_clearance_mm",
            "allowed_endpoint_object_names"
        ],
        "additionalProperties": False
    }
    primitive_solid_schema = {
        "type": "object",
        "properties": {
            "primitive": {"type": "string", "enum": ["box", "cylinder", "cone", "sphere", "torus"]},
            "units": {"type": "string", "enum": ["mm"]},
            "coordinate_system": {"type": "string", "enum": ["document_world"]},
            "center_mm": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
            "base_center_mm": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
            "axis_mm": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
            "size_mm": {"type": "array", "items": {"type": "number", "exclusiveMinimum": 0}, "minItems": 3, "maxItems": 3},
            "radius_mm": {"type": "number", "exclusiveMinimum": 0, "maximum": 1000000},
            "height_mm": {"type": "number", "exclusiveMinimum": 0, "maximum": 1000000},
            "base_radius_mm": {"type": "number", "exclusiveMinimum": 0, "maximum": 1000000},
            "top_radius_mm": {"type": "number", "minimum": 0, "maximum": 1000000},
            "major_radius_mm": {"type": "number", "exclusiveMinimum": 0, "maximum": 1000000},
            "minor_radius_mm": {"type": "number", "exclusiveMinimum": 0, "maximum": 1000000},
            "label": {"type": "string", "maxLength": 120},
        },
        "required": ["primitive", "units", "coordinate_system"],
        "allOf": [
            {"if": {"properties": {"primitive": {"const": "box"}}, "required": ["primitive"]},
             "then": {"required": ["center_mm", "size_mm"]}},
            {"if": {"properties": {"primitive": {"const": "cylinder"}}, "required": ["primitive"]},
             "then": {"required": ["base_center_mm", "axis_mm", "radius_mm", "height_mm"]}},
            {"if": {"properties": {"primitive": {"const": "cone"}}, "required": ["primitive"]},
             "then": {"required": ["base_center_mm", "axis_mm", "base_radius_mm", "top_radius_mm", "height_mm"]}},
            {"if": {"properties": {"primitive": {"const": "sphere"}}, "required": ["primitive"]},
             "then": {"required": ["center_mm", "radius_mm"]}},
            {"if": {"properties": {"primitive": {"const": "torus"}}, "required": ["primitive"]},
             "then": {"required": ["center_mm", "axis_mm", "major_radius_mm", "minor_radius_mm"]}},
        ],
        "additionalProperties": False,
    }
    return [
        _tool("freecad.create_draft_line", line_schema, read_only=False),
        _tool("freecad.create_draft_wire", polyline_schema, read_only=False),
        _tool("freecad.create_draft_circle", circle_schema, read_only=False),
        _tool("freecad.create_draft_dimension", dimension_schema, read_only=False),
        _tool("freecad.modify_draft_line", modify_line_schema, read_only=False),
        _tool("freecad.create_floor_plan", floor_plan_schema, read_only=False),
        _tool("freecad.create_stair", stair_schema, read_only=False),
        _tool("freecad.create_mep_schematic", mep_schema, read_only=False),
        _tool("freecad.create_multistorey_mep_sheets", multi_storey_mep_schema, read_only=False),
        _tool("freecad.create_mechanical_part", mechanical_part_schema, read_only=False),
        _tool("freecad.create_mep_route_3d", mep_route_3d_schema, read_only=False),
        _tool("freecad.inspect_mep_route_clearance", mep_route_clearance_schema, read_only=True),
        _tool("freecad.create_primitive_solid", primitive_solid_schema, read_only=False),
        _tool("freecad.apply_part_feature", part_feature_schema, read_only=False),
        _tool("freecad.undo_native_action", undo_schema, read_only=False),
        _tool("freecad.inspect_document", inspect_schema, read_only=True),
        _tool("freecad.select_objects", select_schema, read_only=True),
    ]


def validate_multistorey_mep_package(package: Mapping[str, Any]) -> dict[str, Any]:
    """Validate complete level-by-discipline coverage before any FreeCAD document write."""
    if not isinstance(package, Mapping):
        raise ValueError("The multi-storey MEP package must be a JSON object.")
    if package.get("schema_version") != "1.0.0" or package.get("drawing_type") != "multi_storey_mep_sheet_package":
        raise ValueError("Unsupported multi-storey MEP package schema or drawing_type.")
    if package.get("approval_required_before_native_host_write") is not True:
        raise PermissionError("The multi-storey MEP package must preserve its separate host-write approval gate.")
    if package.get("construction_approved") is not False or package.get("engineering_compliance_certified") is not False:
        raise ValueError("A schematic MEP package cannot claim construction approval or engineering certification.")

    allowed = {"electrical", "mechanical", "plumbing"}
    raw_services = package.get("requested_services")
    if not isinstance(raw_services, list) or not raw_services:
        raise ValueError("The multi-storey MEP package must list one or more requested services.")
    services = [str(item).strip().casefold() for item in raw_services]
    if len(set(services)) != len(services) or any(item not in allowed for item in services):
        raise ValueError("The multi-storey MEP package contains duplicate or unsupported requested services.")

    levels = package.get("drawings_by_level")
    if not isinstance(levels, list) or len(levels) < 2:
        raise ValueError("The native multi-storey MEP tool requires at least two explicitly identified storeys.")
    level_ids: list[str] = []
    level_names: dict[str, str] = {}
    level_plates: dict[str, Mapping[str, Any]] = {}
    level_elevations: dict[str, float] = {}
    level_floor_to_floor: dict[str, float] = {}
    for index, level in enumerate(levels):
        if not isinstance(level, Mapping):
            raise ValueError(f"drawings_by_level[{index}] must be an object.")
        level_id = str(level.get("level_id") or "").strip()
        level_name = str(level.get("level_name") or "").strip()
        if not level_id or level_id in level_ids:
            raise ValueError("Every MEP storey must have a unique, non-empty level_id.")
        if not level_name or level_name in level_names.values():
            raise ValueError("Every MEP storey must have a unique, non-empty level_name.")
        level_ids.append(level_id)
        level_names[level_id] = level_name
        plate = level.get("floor_plate")
        if not isinstance(plate, Mapping):
            raise ValueError(f"Storey '{level_id}' is missing its floor_plate metadata.")
        for key in ("x_mm", "y_mm", "width_mm", "depth_mm"):
            value = plate.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
                raise ValueError(f"Storey '{level_id}' floor_plate.{key} must be a finite number.")
        if float(plate["width_mm"]) <= 0 or float(plate["depth_mm"]) <= 0:
            raise ValueError(f"Storey '{level_id}' floor-plate width and depth must be positive.")
        numeric_level_fields = {
            "finished_floor_elevation_mm": level.get("finished_floor_elevation_mm"),
            "floor_to_floor_height_mm": level.get("floor_to_floor_height_mm"),
            "clear_ceiling_height_mm": level.get("clear_ceiling_height_mm"),
            "ceiling_service_zone_mm": level.get("ceiling_service_zone_mm", 0),
            "slab_thickness_mm": level.get("slab_thickness_mm"),
        }
        for field, value in numeric_level_fields.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
                raise ValueError(f"Storey '{level_id}' {field} must be a finite number.")
            if field != "finished_floor_elevation_mm" and float(value) < 0:
                raise ValueError(f"Storey '{level_id}' {field} must be non-negative.")
        elevation = float(numeric_level_fields["finished_floor_elevation_mm"])
        floor_to_floor = float(numeric_level_fields["floor_to_floor_height_mm"])
        clear_height = float(numeric_level_fields["clear_ceiling_height_mm"])
        service_zone = float(numeric_level_fields["ceiling_service_zone_mm"])
        slab_thickness = float(numeric_level_fields["slab_thickness_mm"])
        if floor_to_floor <= 0 or clear_height <= 0 or slab_thickness <= 0:
            raise ValueError(f"Storey '{level_id}' floor-to-floor, clear-ceiling and slab dimensions must be positive.")
        if clear_height + service_zone + slab_thickness > floor_to_floor + 0.01:
            raise ValueError(
                f"Storey '{level_id}' clear ceiling, service zone and slab exceed its floor-to-floor height."
            )
        if index > 0:
            previous_id = level_ids[index - 1]
            expected_elevation = level_elevations[previous_id] + level_floor_to_floor[previous_id]
            if abs(elevation - expected_elevation) > 1.0:
                raise ValueError(
                    f"Storey '{level_id}' elevation is vertically inconsistent; expected {expected_elevation:g} mm."
                )
        level_plates[level_id] = plate
        level_elevations[level_id] = elevation
        level_floor_to_floor[level_id] = floor_to_floor

    if package.get("level_count") != len(level_ids):
        raise ValueError("The package level_count does not match its explicit drawings_by_level entries.")

    sheets = package.get("sheets")
    if not isinstance(sheets, list) or not sheets:
        raise ValueError("The multi-storey MEP package contains no native sheet proposals.")
    if package.get("sheet_count") != len(sheets):
        raise ValueError("The package sheet_count does not match its sheet list.")

    sheets_by_pair: dict[tuple[str, str], Mapping[str, Any]] = {}
    sheet_ids: set[str] = set()
    for index, sheet in enumerate(sheets):
        if not isinstance(sheet, Mapping):
            raise ValueError(f"sheets[{index}] must be an object.")
        sheet_id = str(sheet.get("sheet_id") or "").strip()
        level_id = str(sheet.get("level_id") or "").strip()
        discipline = str(sheet.get("discipline") or "").strip().casefold()
        if not sheet_id or sheet_id in sheet_ids:
            raise ValueError("Every native MEP sheet must have a unique, non-empty sheet_id.")
        if level_id not in level_ids or discipline not in services:
            raise ValueError(f"Sheet '{sheet_id}' references an unknown storey or unrequested discipline.")
        pair = (level_id, discipline)
        if pair in sheets_by_pair:
            raise ValueError(f"Duplicate MEP sheet for storey '{level_id}' and discipline '{discipline}'.")
        drawing = sheet.get("drawing")
        architectural_plan = sheet.get("architectural_plan")
        if not isinstance(drawing, Mapping) or not isinstance(architectural_plan, Mapping):
            raise ValueError(f"Sheet '{sheet_id}' must retain its MEP drawing and approved architectural plan.")
        if drawing.get("services") != [discipline]:
            raise ValueError(f"Sheet '{sheet_id}' must contain exactly its labelled discipline.")
        if sheet.get("coordinate_space") != "floor_local":
            raise ValueError(f"Sheet '{sheet_id}' must preserve its explicit floor-local coordinate system.")
        if str(sheet.get("level_name") or "").strip() != level_names[level_id]:
            raise ValueError(f"Sheet '{sheet_id}' level_name differs from its approved building-level metadata.")
        sheet_elevation = sheet.get("finished_floor_elevation_mm")
        if isinstance(sheet_elevation, bool) or not isinstance(sheet_elevation, (int, float)) or not math.isfinite(float(sheet_elevation)):
            raise ValueError(f"Sheet '{sheet_id}' finished_floor_elevation_mm must be a finite number.")
        if abs(float(sheet_elevation) - level_elevations[level_id]) > 0.01:
            raise ValueError(f"Sheet '{sheet_id}' finished-floor elevation differs from its approved building-level datum.")
        sheet_plate = sheet.get("floor_plate")
        if not isinstance(sheet_plate, Mapping):
            raise ValueError(f"Sheet '{sheet_id}' is missing its floor_plate metadata.")
        level_plate = level_plates[level_id]
        for key in ("x_mm", "y_mm", "width_mm", "depth_mm"):
            value = sheet_plate.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
                raise ValueError(f"Sheet '{sheet_id}' floor_plate.{key} must be a finite number.")
            if abs(float(value) - float(level_plate[key])) > 1.0:
                raise ValueError(f"Sheet '{sheet_id}' floor-plate {key} differs from its building-level metadata.")
        sheet_ids.add(sheet_id)
        sheets_by_pair[pair] = sheet

    expected_pairs = {(level_id, service) for level_id in level_ids for service in services}
    missing_pairs = sorted(expected_pairs - set(sheets_by_pair))
    extra_pairs = sorted(set(sheets_by_pair) - expected_pairs)
    if missing_pairs or extra_pairs:
        raise ValueError(
            "Multi-storey MEP discipline coverage must be complete for every storey; "
            f"missing={missing_pairs}, unexpected={extra_pairs}."
        )

    for level in levels:
        level_id = str(level["level_id"])
        level_sheets = level.get("sheets")
        if not isinstance(level_sheets, list):
            raise ValueError(f"Storey '{level_id}' must publish its per-discipline sheet index.")
        indexed_pairs = set()
        for item in level_sheets:
            if not isinstance(item, Mapping):
                raise ValueError(f"Storey '{level_id}' contains a malformed sheet index entry.")
            discipline = str(item.get("discipline") or "").strip().casefold()
            sheet_id = str(item.get("sheet_id") or "").strip()
            if discipline not in services or (level_id, discipline) in indexed_pairs:
                raise ValueError(f"Storey '{level_id}' has duplicate or unrequested discipline index entries.")
            actual_sheet = sheets_by_pair.get((level_id, discipline))
            if actual_sheet is None or actual_sheet.get("sheet_id") != sheet_id:
                raise ValueError(f"Storey '{level_id}' sheet index does not match the top-level MEP sheets.")
            indexed_pairs.add((level_id, discipline))
        if indexed_pairs != {(level_id, service) for service in services}:
            raise ValueError(f"Storey '{level_id}' is missing one or more requested discipline sheet-index entries.")

    return {
        "level_ids": level_ids,
        "level_names": level_names,
        "level_elevations": level_elevations,
        "level_floor_to_floor": level_floor_to_floor,
        "requested_services": services,
        "expected_sheet_count": len(expected_pairs),
        "sheets_by_pair": sheets_by_pair,
    }


def _build_controlled_mechanical_seed(App, Part, spec: Mapping[str, Any]):
    drawing_id = str(spec.get("drawing_id") or "")
    geometry = spec.get("geometry")
    if not isinstance(geometry, Mapping):
        raise ValueError("Mechanical part geometry must be an object.")

    def positive(value, label):
        if isinstance(value, bool):
            raise ValueError(label + " must be positive and finite.")
        number = float(value)
        if not math.isfinite(number) or number <= 0:
            raise ValueError(label + " must be positive and finite.")
        return number

    if drawing_id == "MCH-001":
        x = positive(geometry.get("overall_x"), "overall_x")
        y = positive(geometry.get("overall_y"), "overall_y")
        z = positive(geometry.get("overall_z"), "overall_z")
        base_t = positive(geometry.get("base_thickness"), "base_thickness")
        web_t = positive(geometry.get("web_thickness"), "web_thickness")
        web_h = positive(geometry.get("web_height_above_base"), "web_height_above_base")
        holes, slots = geometry.get("web_holes"), geometry.get("base_slots")
        if abs(base_t + web_h - z) > 1e-6 or web_t >= y:
            raise ValueError("Bracket height or web thickness is inconsistent.")
        if not isinstance(holes, Mapping) or not isinstance(slots, Mapping):
            raise ValueError("Bracket web_holes and base_slots are required.")
        if holes.get("type") != "through" or holes.get("axis") != "Y" or int(holes.get("count", 0)) != 2:
            raise ValueError("Only the controlled two-hole transverse web pattern is supported.")
        if slots.get("type") != "obround_through" or slots.get("axis") != "Z" or slots.get("orientation") != "X" or int(slots.get("count", 0)) != 2:
            raise ValueError("Only the controlled two-slot through-base pattern is supported.")
        hole_d = positive(holes.get("diameter"), "web hole diameter")
        hole_z = positive(holes.get("centre_z_from_underside"), "web hole Z")
        hole_xs, slot_xs = holes.get("centres_x_from_left"), slots.get("centres_x_from_left")
        if not isinstance(hole_xs, list) or len(hole_xs) != 2 or not isinstance(slot_xs, list) or len(slot_xs) != 2:
            raise ValueError("Exactly two web-hole and slot centre coordinates are required.")
        slot_len = positive(slots.get("overall_length"), "slot overall_length")
        slot_w = positive(slots.get("width"), "slot width")
        slot_y = positive(slots.get("centre_y_from_front"), "slot centre_y")
        if slot_w >= slot_len or slot_y - slot_w / 2 < 0 or slot_y + slot_w / 2 > y:
            raise ValueError("Obround slot dimensions lie outside the base plate.")

        shape = Part.makeBox(x, y, base_t).fuse(
            Part.makeBox(x, web_t, web_h, App.Vector(0, 0, base_t))
        )
        for cx in hole_xs:
            cx = float(cx)
            if not math.isfinite(cx) or cx - hole_d / 2 < 0 or cx + hole_d / 2 > x or hole_z - hole_d / 2 < base_t or hole_z + hole_d / 2 > z:
                raise ValueError("A web hole lies outside the web envelope.")
            cutter = Part.makeCylinder(
                hole_d / 2, web_t + 2,
                App.Vector(cx, -1, hole_z), App.Vector(0, 1, 0)
            )
            shape = shape.cut(cutter)

        radius = slot_w / 2
        spacing = slot_len - slot_w
        for cx in slot_xs:
            cx = float(cx)
            if not math.isfinite(cx) or cx - slot_len / 2 < 0 or cx + slot_len / 2 > x:
                raise ValueError("An obround slot lies outside the base plate.")
            left, right = cx - spacing / 2, cx + spacing / 2
            cutter = Part.makeBox(
                spacing, slot_w, base_t + 2,
                App.Vector(left, slot_y - radius, -1)
            )
            cutter = cutter.fuse(Part.makeCylinder(
                radius, base_t + 2, App.Vector(left, slot_y, -1), App.Vector(0, 0, 1)
            ))
            cutter = cutter.fuse(Part.makeCylinder(
                radius, base_t + 2, App.Vector(right, slot_y, -1), App.Vector(0, 0, 1)
            ))
            shape = shape.cut(cutter)
        expected_volume = (
            x * y * base_t + x * web_t * web_h
            - 2 * math.pi * (hole_d / 2) ** 2 * web_t
            - 2 * (((slot_len - slot_w) * slot_w + math.pi * (slot_w / 2) ** 2) * base_t)
        )
        return shape, (x, y, z), "MCH-001 L-shaped mounting bracket", None, expected_volume

    if drawing_id == "MCH-002":
        total = positive(geometry.get("overall_length"), "overall_length")
        segments, keyway = geometry.get("segments_from_left"), geometry.get("keyway")
        if not isinstance(segments, list) or len(segments) != 4 or not isinstance(keyway, Mapping):
            raise ValueError("The controlled shaft requires four segments and one keyway.")
        shape, cursor, key_segment = None, 0.0, None
        for segment in segments:
            if not isinstance(segment, Mapping):
                raise ValueError("Malformed shaft segment.")
            length = positive(segment.get("length"), "segment length")
            diameter = positive(segment.get("diameter"), "segment diameter")
            cylinder = Part.makeCylinder(
                diameter / 2, length, App.Vector(cursor, 0, 0), App.Vector(1, 0, 0)
            )
            shape = cylinder if shape is None else shape.fuse(cylinder)
            if segment.get("feature") == "central_body_with_keyway":
                key_segment = (cursor, length, diameter)
            cursor += length
        if abs(cursor - total) > 1e-6 or key_segment is None:
            raise ValueError("Shaft lengths must equal overall_length and identify the keyway body.")
        kw = positive(keyway.get("width"), "keyway width")
        kl = positive(keyway.get("length"), "keyway length")
        kd = positive(keyway.get("depth"), "keyway depth")
        start, body_len, body_d = key_segment
        if kl > body_len or kw >= body_d or kd >= body_d / 2:
            raise ValueError("The specified keyway does not fit the central shaft body.")
        key_x = start + (body_len - kl) / 2
        cutter = Part.makeBox(
            kl, kw, kd + 0.1,
            App.Vector(key_x, -kw / 2, body_d / 2 - kd)
        )
        shape = shape.cut(cutter)
        max_d = max(float(segment["diameter"]) for segment in segments)
        shaft_volume = sum(
            math.pi * (float(segment["diameter"]) / 2) ** 2 * float(segment["length"])
            for segment in segments
        )
        half_width = kw / 2
        radius = body_d / 2
        key_removed_volume = kl * (
            half_width * math.sqrt(radius * radius - half_width * half_width)
            + radius * radius * math.asin(half_width / radius)
            - kw * (radius - kd)
        )
        expected_volume = shaft_volume - key_removed_volume
        thread = geometry.get("thread")
        thread_note = thread.get("designation") if isinstance(thread, Mapping) else None
        return shape, (total, max_d, max_d), "MCH-002 stepped shaft with keyway", thread_note, expected_volume

    raise ValueError("Unsupported controlled mechanical drawing_id. Supported seeds are MCH-001 and MCH-002.")


def _point(vector_type, values: Any):
    if not isinstance(values, list) or len(values) != 3:
        raise ValueError("FreeCAD points must contain exactly three coordinates in millimetres.")
    coordinates = [float(value) for value in values]
    if not all(math.isfinite(value) for value in coordinates):
        raise ValueError("FreeCAD coordinates must be finite numbers.")
    return vector_type(*coordinates)


def execute_native_action(App, envelope: Mapping[str, Any]) -> dict[str, Any]:
    """Execute one approved, schema-validated action in FreeCAD's embedded GUI process."""
    request_id = str(envelope.get("request_id") or "")
    operation_id = str(envelope.get("operation_id") or "")
    document_id = str(envelope.get("document_id") or "")
    tool_id = str(envelope.get("tool_id") or "")
    doc = App.ActiveDocument
    if doc is None:
        raise RuntimeError("Open a FreeCAD document before executing a native action.")
    if doc.Name != document_id:
        raise RuntimeError("The active FreeCAD document changed after approval. Refresh the host context.")
    arguments = envelope.get("arguments")
    if not isinstance(arguments, Mapping):
        raise ValueError("FreeCAD native action arguments must be an object.")

    if tool_id == "freecad.modify_draft_line":
        object_name = str(arguments.get("object_name") or "")
        obj = doc.getObject(object_name)
        if obj is None:
            raise ValueError("The requested FreeCAD object does not exist in the active document.")
        if not all(name in getattr(obj, "PropertiesList", []) for name in ("Start", "End")):
            raise ValueError("The target object is not a native Draft line with editable Start/End properties.")
        if arguments.get("units") != "mm" or arguments.get("coordinate_system") != "document_world":
            raise ValueError("FreeCAD Draft line coordinates must be millimetres in document world coordinates.")
        start = _point(App.Vector, arguments.get("start"))
        end = _point(App.Vector, arguments.get("end"))
        if (end - start).Length <= 1e-9:
            raise ValueError("A FreeCAD Draft line must have non-zero length.")
        previous_start = obj.Start
        previous_end = obj.End
        doc.openTransaction("NextAI: modify native Draft line")
        try:
            obj.Start = start
            obj.End = end
            doc.recompute()
            if obj.Shape.isNull() or not obj.Shape.isValid() or len(obj.Shape.Edges) != 1:
                raise RuntimeError("FreeCAD modified Draft line failed native geometry validation.")
            doc.commitTransaction()
        except Exception:
            doc.abortTransaction()
            doc.recompute()
            raise
        persisted = doc.getObject(object_name)
        if persisted is None or (persisted.Start - start).Length > 1e-7 or (persisted.End - end).Length > 1e-7:
            raise RuntimeError("FreeCAD could not verify the modified Draft line endpoints.")
        return {
            "request_id": request_id,
            "operation_id": operation_id,
            "host_id": "freecad",
            "host_version": ".".join(str(part) for part in App.Version()),
            "document_id": doc.Name,
            "tool_id": tool_id,
            "status": "succeeded",
            "verified": True,
            "native_operation": "FreeCAD native Draft line Start/End property modification in committed document transaction",
            "native_object_ids": [persisted.Name],
            "previous_geometry_mm": {
                "start": [previous_start.x, previous_start.y, previous_start.z],
                "end": [previous_end.x, previous_end.y, previous_end.z],
            },
            "geometry": {
                "start_mm": [persisted.Start.x, persisted.Start.y, persisted.Start.z],
                "end_mm": [persisted.End.x, persisted.End.y, persisted.End.z],
                "length_mm": float(persisted.Shape.Length),
            },
            "verification": {"object_read_back": True, "shape_valid": True, "endpoints_match": True},
            "saved": False,
            "save_reopen": "not_performed",
        }

    if tool_id == "freecad.apply_part_feature":
        import Part
        if arguments.get("units") != "mm" or arguments.get("coordinate_system") != "document_world":
            raise ValueError("FreeCAD part features require millimetres in document world coordinates.")
        operation = str(arguments.get("operation") or "")
        raw_names = arguments.get("input_object_names")
        if not isinstance(raw_names, list) or not raw_names or len(raw_names) > 50:
            raise ValueError("A FreeCAD part feature requires 1 to 50 input object names.")
        if len(set(str(name) for name in raw_names)) != len(raw_names):
            raise ValueError("FreeCAD part feature input object names must be unique.")
        inputs = []
        for raw_name in raw_names:
            name = str(raw_name).strip()
            obj = doc.getObject(name)
            shape = getattr(obj, "Shape", None) if obj is not None else None
            if shape is None or shape.isNull() or not shape.isValid():
                raise ValueError("Feature input is not a valid native FreeCAD Shape: " + name)
            inputs.append((obj, shape.copy()))
        if operation in {"boolean_union", "boolean_subtract", "boolean_intersect"} and len(inputs) < 2:
            raise ValueError("Boolean operations require at least two native shape inputs.")
        if operation in {"boolean_subtract", "boolean_intersect"} and len(inputs) != 2:
            raise ValueError(operation + " currently requires exactly two native shape inputs.")
        if operation in {"extrude", "revolve", "fillet", "chamfer"} and len(inputs) != 1:
            raise ValueError(operation + " requires exactly one native shape input.")

        if operation == "extrude":
            vector = _point(App.Vector, arguments.get("vector_mm"))
            if vector.Length <= 1e-9:
                raise ValueError("Extrusion vector must have non-zero length.")
            result_shape = inputs[0][1].extrude(vector)
        elif operation == "revolve":
            origin = _point(App.Vector, arguments.get("axis_origin_mm"))
            axis = _point(App.Vector, arguments.get("axis_direction"))
            angle = float(arguments.get("angle_degrees") or 0)
            if not math.isfinite(angle) or angle <= 0 or angle > 360 or axis.Length <= 1e-9:
                raise ValueError("Revolve requires a finite angle in (0,360] degrees and a non-zero axis.")
            result_shape = inputs[0][1].revolve(origin, axis, angle)
        elif operation == "boolean_union":
            result_shape = inputs[0][1]
            for _obj, tool_shape in inputs[1:]:
                result_shape = result_shape.fuse(tool_shape)
        elif operation == "boolean_subtract":
            result_shape = inputs[0][1].cut(inputs[1][1])
        elif operation == "boolean_intersect":
            result_shape = inputs[0][1].common(inputs[1][1])
        elif operation in {"fillet", "chamfer"}:
            raw_edges = arguments.get("edge_indices")
            if not isinstance(raw_edges, list) or not raw_edges:
                raise ValueError(operation + " requires a non-empty list of one-based native edge indices.")
            source = inputs[0][1]
            edges = source.Edges
            indices = []
            for raw_index in raw_edges:
                if isinstance(raw_index, bool) or not isinstance(raw_index, int) or raw_index < 1 or raw_index > len(edges):
                    raise ValueError("Feature edge index is outside the input shape edge list.")
                indices.append(raw_index)
            if len(set(indices)) != len(indices):
                raise ValueError("Feature edge indices must be unique.")
            selected_edges = [edges[index - 1] for index in indices]
            amount_name = "radius_mm" if operation == "fillet" else "distance_mm"
            amount = arguments.get(amount_name)
            if isinstance(amount, bool):
                raise ValueError(amount_name + " must be a positive finite number.")
            try:
                amount = float(amount)
            except (TypeError, ValueError):
                raise ValueError(amount_name + " must be a positive finite number.")
            if not math.isfinite(amount) or amount <= 0:
                raise ValueError(amount_name + " must be a positive finite number.")
            result_shape = source.makeFillet(amount, selected_edges) if operation == "fillet" else source.makeChamfer(amount, selected_edges)
        else:
            raise ValueError("Unsupported FreeCAD native part feature operation: " + operation)

        if result_shape.isNull() or not result_shape.isValid() or len(result_shape.Solids) < 1 or float(result_shape.Volume) <= 0:
            raise RuntimeError("FreeCAD feature result is not a valid positive-volume solid: " + operation)
        result_shape = result_shape.removeSplitter()
        if result_shape.isNull() or not result_shape.isValid() or len(result_shape.Solids) < 1:
            raise RuntimeError("FreeCAD refined feature result is invalid or contains no solid.")

        expected_name = "NextAI_" + operation.title().replace("_", "")
        label = str(arguments.get("label") or ("NextAI " + operation.replace("_", " ")))[:120]
        input_names = [obj.Name for obj, _shape in inputs]
        input_volume = [float(shape.Volume) for _obj, shape in inputs]
        result_volume = float(result_shape.Volume)
        result_bound = result_shape.BoundBox
        doc.openTransaction("NextAI: apply native Part feature")
        try:
            feature = doc.addObject("Part::Feature", expected_name)
            feature.Label = label
            feature.Shape = result_shape
            feature.addProperty("App::PropertyString", "NextAIFeatureOperation", "NextAI")
            feature.NextAIFeatureOperation = operation
            feature.addProperty("App::PropertyString", "NextAIInputObjectNamesJSON", "NextAI")
            feature.NextAIInputObjectNamesJSON = json.dumps(input_names, ensure_ascii=False)
            feature.addProperty("App::PropertyString", "NextAIFeatureParametersJSON", "NextAI")
            feature.NextAIFeatureParametersJSON = json.dumps(dict(arguments), ensure_ascii=False, sort_keys=True)
            doc.recompute()
            persisted = doc.getObject(feature.Name)
            if (persisted is None or persisted.Shape.isNull() or not persisted.Shape.isValid()
                    or len(persisted.Shape.Solids) < 1):
                raise RuntimeError("FreeCAD native Part feature failed persisted shape validation.")
            persisted_volume = float(persisted.Shape.Volume)
            if not math.isfinite(persisted_volume) or persisted_volume <= 0:
                raise RuntimeError("FreeCAD native Part feature returned an invalid persisted volume.")
            persisted_bound = persisted.Shape.BoundBox
            persisted_bounds = (
                float(persisted_bound.XLength), float(persisted_bound.YLength), float(persisted_bound.ZLength)
            )
            if any(not math.isfinite(value) or value <= 0 for value in persisted_bounds):
                raise RuntimeError("FreeCAD native Part feature returned invalid persisted bounds.")
            doc.commitTransaction()
        except Exception:
            doc.abortTransaction()
            doc.recompute()
            raise

        return {
            "request_id": request_id, "operation_id": operation_id, "host_id": "freecad",
            "host_version": ".".join(str(part) for part in App.Version()),
            "document_id": doc.Name, "tool_id": tool_id, "status": "succeeded", "verified": True,
            "native_operation": "FreeCAD Part native " + operation + " feature with committed document read-back",
            "native_object_ids": [persisted.Name],
            "native_objects": [{"name": persisted.Name, "label": persisted.Label, "type_id": persisted.TypeId}],
            "geometry": {
                "operation": operation, "units": "mm",
                "input_object_names": input_names, "input_volumes_mm3": input_volume,
                "bounding_box_mm": {"x": persisted_bounds[0], "y": persisted_bounds[1], "z": persisted_bounds[2]},
                "volume_mm3": persisted_volume,
                "solid_count": len(persisted.Shape.Solids),
                "face_count": len(persisted.Shape.Faces),
                "edge_count": len(persisted.Shape.Edges)
            },
            "verification": {
                "native_object_read_back": True, "shape_valid": True,
                "positive_volume": True, "positive_extents": True
            },
            "saved": False, "save_reopen": "not_performed",
        }

    if tool_id == "freecad.inspect_mep_route_clearance":
        import Part
        if arguments.get("units") != "mm" or arguments.get("coordinate_system") != "document_world":
            raise ValueError("FreeCAD route clearance inspection requires millimetres in document-world coordinates.")
        route_id = str(arguments.get("route_id") or "").strip()
        if not route_id or len(route_id) > 120:
            raise ValueError("FreeCAD route clearance inspection requires a stable route_id.")
        start = _point(App.Vector, arguments.get("start_mm"))
        end = _point(App.Vector, arguments.get("end_mm"))
        if abs(start.x - end.x) > 0.1 or abs(start.y - end.y) > 0.1 or end.z <= start.z + 0.1:
            raise ValueError("FreeCAD route clearance currently inspects ascending, vertically aligned risers only.")

        def positive(name: str, minimum: float = 0.0, maximum: float = 10000.0) -> float:
            raw = arguments.get(name)
            if isinstance(raw, bool):
                raise ValueError(name + " must be a finite number.")
            try:
                value = float(raw)
            except (TypeError, ValueError):
                raise ValueError(name + " must be a finite number.")
            if not math.isfinite(value) or value <= minimum or value > maximum:
                raise ValueError(name + " is outside its permitted finite range.")
            return value

        width = positive("profile_width_mm")
        depth = positive("profile_depth_mm")
        raw_clearance = arguments.get("additional_clearance_mm")
        if isinstance(raw_clearance, bool):
            raise ValueError("additional_clearance_mm must be finite.")
        try:
            additional_clearance = float(raw_clearance)
        except (TypeError, ValueError):
            raise ValueError("additional_clearance_mm must be finite.")
        if not math.isfinite(additional_clearance) or additional_clearance < 0 or additional_clearance > 500:
            raise ValueError("additional_clearance_mm must be between 0 and 500 mm.")

        raw_allowed = arguments.get("allowed_endpoint_object_names")
        if not isinstance(raw_allowed, list) or len(raw_allowed) > 2:
            raise ValueError("Allowed endpoint objects must contain at most two exact native object names.")
        allowed_names = [str(value).strip() for value in raw_allowed]
        if any(not name for name in allowed_names) or len(set(allowed_names)) != len(allowed_names):
            raise ValueError("Allowed endpoint object names must be unique and non-empty.")
        for name in allowed_names:
            if doc.getObject(name) is None:
                raise ValueError("An allowed FreeCAD endpoint object is absent from the active document: " + name)

        half_width = width / 2.0 + additional_clearance
        half_depth = depth / 2.0 + additional_clearance
        scan_origin = App.Vector(start.x - half_width, start.y - half_depth, start.z)
        envelope = Part.makeBox(width + 2.0 * additional_clearance,
                                depth + 2.0 * additional_clearance,
                                end.z - start.z, scan_origin)
        if envelope.isNull() or not envelope.isValid() or not envelope.Solids or float(envelope.Volume) <= 0:
            raise RuntimeError("FreeCAD could not create a valid route-envelope solid.")

        all_objects = sorted(list(doc.Objects), key=lambda item: str(getattr(item, "Name", "")))
        scan_limit = 5000
        truncated = len(all_objects) > scan_limit
        scanned_objects = all_objects[:scan_limit]
        allowed_rows, linked_objects, obstructions, inspection_errors = [], [], [], []
        candidate_shape_count = 0
        for obj in scanned_objects:
            name = str(getattr(obj, "Name", ""))
            type_id = str(getattr(obj, "TypeId", ""))
            if name in allowed_names:
                allowed_rows.append({"name": name, "label": str(getattr(obj, "Label", "")), "type_id": type_id})
                continue
            if type_id.startswith("App::Link") or hasattr(obj, "LinkedObject"):
                linked_objects.append({"name": name, "label": str(getattr(obj, "Label", "")), "type_id": type_id})
                continue
            shape = getattr(obj, "Shape", None)
            if shape is None:
                continue
            try:
                if shape.isNull():
                    continue
                if not shape.isValid():
                    inspection_errors.append({"object_name": name, "type_id": type_id,
                        "error": "Source document shape is invalid; inspection is incomplete."})
                    continue
                candidate_shape_count += 1
                bounds = shape.BoundBox
                if (bounds.XMax < scan_origin.x or bounds.XMin > scan_origin.x + width + 2 * additional_clearance or
                    bounds.YMax < scan_origin.y or bounds.YMin > scan_origin.y + depth + 2 * additional_clearance or
                    bounds.ZMax < start.z or bounds.ZMin > end.z):
                    continue
                common = shape.common(envelope)
                if common is None or common.isNull():
                    continue
                if not common.isValid():
                    inspection_errors.append({"object_name": name, "type_id": type_id,
                        "error": "Boolean intersection returned invalid geometry; inspection is incomplete."})
                    continue
                common_volume = float(common.Volume)
                common_area = float(common.Area)
                if not math.isfinite(common_volume) or not math.isfinite(common_area):
                    inspection_errors.append({"object_name": name, "type_id": type_id,
                        "error": "Boolean intersection returned non-finite measures; inspection is incomplete."})
                    continue
                if common_volume > 1e-6 or common_area > 1e-4:
                    obstructions.append({
                        "object_name": name, "label": str(getattr(obj, "Label", "")), "type_id": type_id,
                        "intersection_volume_mm3": common_volume, "intersection_area_mm2": common_area,
                    })
            except Exception as exc:
                inspection_errors.append({"object_name": name, "type_id": type_id,
                    "error": "Native B-rep intersection failed: " + str(exc)[:500]})

        clear = not obstructions and not inspection_errors and not linked_objects and not truncated
        return {
            "request_id": request_id, "operation_id": operation_id,
            "host_id": "freecad", "host_version": ".".join(str(part) for part in App.Version()),
            "document_id": doc.Name, "tool_id": tool_id,
            "status": "clear" if clear else "obstructed_or_incomplete",
            "verified": bool(clear), "read_only": True,
            "inspection_method": "FreeCAD Part.Shape.common against a conservative vertical route-envelope solid",
            "route_id": route_id,
            "start_mm": [start.x, start.y, start.z], "end_mm": [end.x, end.y, end.z],
            "profile_width_mm": width, "profile_depth_mm": depth,
            "additional_clearance_mm": additional_clearance,
            "allowed_endpoint_object_names": allowed_names, "allowed_endpoint_objects": allowed_rows,
            "candidate_shape_count": candidate_shape_count,
            "obstruction_count": len(obstructions), "obstructions": obstructions,
            "inspection_error_count": len(inspection_errors), "inspection_errors": inspection_errors,
            "linked_object_count": len(linked_objects), "linked_objects": linked_objects,
            "object_inventory_truncated": truncated, "object_inventory_count": len(all_objects),
            "scan_limit": scan_limit, "full_building_clash_detection_performed": False,
            "limitations": [
                "Only B-rep shapes in the active FreeCAD document are inspected; external linked documents are not resolved.",
                "This checks one conservative vertical route envelope, not every fitting, support, access zone or full-building clash.",
                "It does not create MEP connector networks, calculate flow/pressure or verify code compliance."
            ],
            "saved": False, "save_reopen": "not_performed",
        }

    if tool_id == "freecad.create_mep_route_3d":
        import Part
        if arguments.get("units") != "mm" or arguments.get("coordinate_system") != "document_world":
            raise ValueError("FreeCAD 3D MEP routes require millimetres in document-world coordinates.")
        route_kind = str(arguments.get("route_kind") or "").casefold()
        if route_kind not in {"pipe", "duct"}:
            raise ValueError("The native 3D route tool supports pipe or duct only.")
        raw_points = arguments.get("points_mm")
        if not isinstance(raw_points, list) or len(raw_points) < 2 or len(raw_points) > 500:
            raise ValueError("A native 3D MEP route requires 2 to 500 explicit 3D points.")
        points = []
        for index, raw_point in enumerate(raw_points):
            if not isinstance(raw_point, (list, tuple)) or len(raw_point) != 3:
                raise ValueError("MEP route point %s must contain exactly X, Y and Z millimetres." % index)
            if any(isinstance(value, bool) for value in raw_point):
                raise ValueError("MEP route coordinates cannot be booleans.")
            point = App.Vector(*(float(value) for value in raw_point))
            if not all(math.isfinite(float(value)) for value in (point.x, point.y, point.z)):
                raise ValueError("MEP route coordinates must be finite.")
            points.append(point)
        wall_thickness = float(arguments.get("wall_thickness_mm"))
        if not math.isfinite(wall_thickness) or wall_thickness <= 0 or wall_thickness > 100:
            raise ValueError("MEP route wall_thickness_mm must be finite and between 0 and 100 mm.")
        level_id = str(arguments.get("level_id") or "")[:120]
        system_ref = str(arguments.get("system_ref") or "")[:160]
        label = str(arguments.get("label") or ("NextAI " + route_kind.title() + " route"))[:120]

        if route_kind == "pipe":
            outer_diameter = float(arguments.get("outer_diameter_mm"))
            if not math.isfinite(outer_diameter) or outer_diameter < 10 or outer_diameter > 2000:
                raise ValueError("Pipe outer diameter must be between 10 and 2000 mm.")
            outer_radius = outer_diameter / 2.0
            inner_radius = outer_radius - wall_thickness
            if inner_radius <= 0:
                raise ValueError("Pipe wall thickness must be smaller than its outer radius.")
            expected_section_area = math.pi * (outer_radius ** 2 - inner_radius ** 2)
        else:
            duct_width = float(arguments.get("duct_width_mm"))
            duct_height = float(arguments.get("duct_height_mm"))
            if (not math.isfinite(duct_width) or not math.isfinite(duct_height)
                    or duct_width < 50 or duct_width > 4000 or duct_height < 50 or duct_height > 4000):
                raise ValueError("Duct width and height must each be between 50 and 4000 mm.")
            inner_width = duct_width - 2 * wall_thickness
            inner_height = duct_height - 2 * wall_thickness
            if inner_width <= 0 or inner_height <= 0:
                raise ValueError("Duct wall thickness leaves no positive internal opening.")
            expected_section_area = duct_width * duct_height - inner_width * inner_height

        segment_shapes = []
        expected_segment_volumes = []
        segment_lengths = []
        total_length = 0.0
        for index in range(len(points) - 1):
            start_point = points[index]
            end_point = points[index + 1]
            vector = end_point.sub(start_point)
            length = float(vector.Length)
            if not math.isfinite(length) or length <= 0.1:
                raise ValueError("MEP route segment %s is zero-length or shorter than 0.1 mm." % index)
            direction = vector / length
            if route_kind == "pipe":
                outer_edge = Part.makeCircle(outer_radius, start_point, direction)
                inner_edge = Part.makeCircle(inner_radius, start_point, direction)
                profile = Part.Face([Part.Wire([outer_edge]), Part.Wire([inner_edge])])
            else:
                reference = App.Vector(0, 0, 1) if abs(direction.dot(App.Vector(0, 0, 1))) < 0.95 else App.Vector(1, 0, 0)
                x_axis = direction.cross(reference)
                if x_axis.Length <= 1e-9:
                    raise ValueError("Unable to construct the local duct section frame at segment %s." % index)
                x_axis.normalize()
                y_axis = direction.cross(x_axis)
                y_axis.normalize()

                def rectangle_wire(width, height):
                    half_w, half_h = width / 2.0, height / 2.0
                    corners = [
                        start_point - x_axis * half_w - y_axis * half_h,
                        start_point + x_axis * half_w - y_axis * half_h,
                        start_point + x_axis * half_w + y_axis * half_h,
                        start_point - x_axis * half_w + y_axis * half_h,
                    ]
                    return Part.makePolygon(corners + [corners[0]])

                outer_wire = rectangle_wire(duct_width, duct_height)
                inner_wire = rectangle_wire(inner_width, inner_height)
                profile = Part.Face([outer_wire, inner_wire])

            if profile.isNull() or not profile.isValid() or float(profile.Area) <= 0:
                raise RuntimeError("FreeCAD could not construct a valid hollow MEP profile for segment %s." % index)
            segment = profile.extrude(vector)
            if segment.isNull() or not segment.isValid() or len(segment.Solids) != 1 or float(segment.Volume) <= 0:
                raise RuntimeError("FreeCAD did not create exactly one valid hollow MEP segment at index %s." % index)
            expected_volume = expected_section_area * length
            measured_volume = float(segment.Volume)
            if abs(measured_volume - expected_volume) > max(0.01, expected_volume * 1e-5):
                raise RuntimeError("FreeCAD MEP segment failed its analytic hollow-section volume check.")
            segment_shapes.append(segment)
            expected_segment_volumes.append(expected_volume)
            segment_lengths.append(length)
            total_length += length

        compound = Part.makeCompound(segment_shapes)
        if compound.isNull() or not compound.isValid() or len(compound.Solids) != len(segment_shapes):
            raise RuntimeError("FreeCAD MEP route compound failed native solid-count or shape-validity checks.")
        expected_total_volume = sum(expected_segment_volumes)
        if abs(float(compound.Volume) - expected_total_volume) > max(0.01, expected_total_volume * 1e-5):
            raise RuntimeError("FreeCAD MEP compound volume differs from the sum of its validated route segments.")
        bound = compound.BoundBox
        bounds_mm = (float(bound.XLength), float(bound.YLength), float(bound.ZLength))
        if any(not math.isfinite(value) or value <= 0 for value in bounds_mm):
            raise RuntimeError("FreeCAD MEP route returned invalid bounding extents.")

        doc.openTransaction("NextAI: create 3D native MEP route segments")
        try:
            route_object = doc.addObject("Part::Feature", "NextAI_MEPRoute")
            route_object.Label = label
            route_object.Shape = compound
            route_object.addProperty("App::PropertyString", "NextAIRouteKind", "NextAI")
            route_object.NextAIRouteKind = route_kind
            route_object.addProperty("App::PropertyString", "NextAILevelId", "NextAI")
            route_object.NextAILevelId = level_id
            route_object.addProperty("App::PropertyString", "NextAISystemRef", "NextAI")
            route_object.NextAISystemRef = system_ref
            route_object.addProperty("App::PropertyString", "NextAIUnits", "NextAI")
            route_object.NextAIUnits = "mm"
            route_object.addProperty("App::PropertyString", "NextAIRoutePointsJSON", "NextAI")
            route_object.NextAIRoutePointsJSON = json.dumps(
                [[float(point.x), float(point.y), float(point.z)] for point in points],
                ensure_ascii=False, separators=(",", ":")
            )
            route_object.addProperty("App::PropertyString", "NextAIWallThicknessMm", "NextAI")
            route_object.NextAIWallThicknessMm = str(wall_thickness)
            doc.recompute()
            persisted = doc.getObject(route_object.Name)
            if (persisted is None or persisted.Shape.isNull() or not persisted.Shape.isValid()
                    or len(persisted.Shape.Solids) != len(segment_shapes)):
                raise RuntimeError("FreeCAD could not read back the complete native MEP route compound.")
            actual_volume = float(persisted.Shape.Volume)
            if not math.isfinite(actual_volume) or abs(actual_volume - expected_total_volume) > max(0.01, expected_total_volume * 1e-5):
                raise RuntimeError("Persisted FreeCAD MEP route volume differs from its analytic segment volumes.")
            persisted_bound = persisted.Shape.BoundBox
            persisted_bounds = (
                float(persisted_bound.XLength), float(persisted_bound.YLength), float(persisted_bound.ZLength)
            )
            if any(not math.isfinite(value) or value <= 0 for value in persisted_bounds):
                raise RuntimeError("Persisted FreeCAD MEP route has invalid extents.")
            doc.commitTransaction()
        except Exception:
            doc.abortTransaction()
            doc.recompute()
            raise

        return {
            "request_id": request_id, "operation_id": operation_id, "host_id": "freecad",
            "host_version": ".".join(str(part) for part in App.Version()),
            "document_id": doc.Name, "tool_id": tool_id, "status": "succeeded", "verified": True,
            "native_operation": "FreeCAD Part hollow pipe/duct cross-sections extruded along explicit 3D route segments",
            "native_object_ids": [persisted.Name],
            "native_objects": [{"name": persisted.Name, "label": persisted.Label, "type_id": persisted.TypeId}],
            "geometry": {
                "route_kind": route_kind, "units": "mm", "level_id": level_id,
                "segment_count": len(segment_shapes), "segment_lengths_mm": segment_lengths,
                "total_centerline_length_mm": total_length,
                "outer_diameter_mm": outer_diameter if route_kind == "pipe" else None,
                "duct_width_mm": duct_width if route_kind == "duct" else None,
                "duct_height_mm": duct_height if route_kind == "duct" else None,
                "wall_thickness_mm": wall_thickness, "volume_mm3": actual_volume,
                "bounding_box_mm": {"x": persisted_bounds[0], "y": persisted_bounds[1], "z": persisted_bounds[2]}
            },
            "verification": {
                "native_object_read_back": True, "valid_hollow_segments": True,
                "segment_count_matches": len(persisted.Shape.Solids) == len(segment_shapes),
                "analytic_section_volume_match": True, "persisted_positive_extents": True
            },
            "limitations": [
                "Each straight segment is a separate solid inside one Part compound; elbows, reducers, tees, valves, hangers and equipment are not generated.",
                "The route has no verified network connectivity, hydraulic/airflow/electrical sizing, clash analysis or code compliance.",
                "This is geometric 3D pipe/duct representation, not a native FreeCAD Arch/BIM MEP system object."
            ],
            "saved": False, "save_reopen": "not_performed",
        }

    if tool_id == "freecad.create_primitive_solid":
        import Part
        if arguments.get("units") != "mm" or arguments.get("coordinate_system") != "document_world":
            raise ValueError("FreeCAD primitive solids require millimetres in document world coordinates.")
        primitive = str(arguments.get("primitive") or "")
        label = str(arguments.get("label") or ("NextAI " + primitive.title()))[:120]

        def positive(name: str, allow_zero: bool = False) -> float:
            value = arguments.get(name)
            if isinstance(value, bool):
                raise ValueError(name + " must be a finite numeric value.")
            try:
                number = float(value)
            except (TypeError, ValueError):
                raise ValueError(name + " must be a finite numeric value.")
            if not math.isfinite(number) or (number < 0 if allow_zero else number <= 0):
                raise ValueError(name + " must be finite and " + ("non-negative." if allow_zero else "positive."))
            return number

        def axis_vector(name: str):
            vector = _point(App.Vector, arguments.get(name))
            length = float(vector.Length)
            if not math.isfinite(length) or length <= 1e-9:
                raise ValueError(name + " cannot be the zero vector.")
            return vector / length

        expected_volume = 0.0
        if primitive == "box":
            center = _point(App.Vector, arguments.get("center_mm"))
            size = _point(App.Vector, arguments.get("size_mm"))
            if min(size.x, size.y, size.z) <= 0:
                raise ValueError("Box dimensions must all be positive.")
            corner = center - App.Vector(size.x / 2.0, size.y / 2.0, size.z / 2.0)
            shape = Part.makeBox(size.x, size.y, size.z, corner)
            expected_volume = size.x * size.y * size.z
        elif primitive == "cylinder":
            base = _point(App.Vector, arguments.get("base_center_mm"))
            axis = axis_vector("axis_mm")
            radius = positive("radius_mm")
            height = positive("height_mm")
            shape = Part.makeCylinder(radius, height, base, axis)
            expected_volume = math.pi * radius * radius * height
        elif primitive == "cone":
            base = _point(App.Vector, arguments.get("base_center_mm"))
            axis = axis_vector("axis_mm")
            base_radius = positive("base_radius_mm")
            top_radius = positive("top_radius_mm", allow_zero=True)
            height = positive("height_mm")
            if top_radius >= base_radius:
                raise ValueError("Cone top radius must be smaller than its base radius.")
            shape = Part.makeCone(base_radius, top_radius, height, base, axis)
            expected_volume = math.pi * height * (
                base_radius * base_radius + base_radius * top_radius + top_radius * top_radius
            ) / 3.0
        elif primitive == "sphere":
            center = _point(App.Vector, arguments.get("center_mm"))
            radius = positive("radius_mm")
            shape = Part.makeSphere(radius, center)
            expected_volume = 4.0 * math.pi * radius ** 3 / 3.0
        elif primitive == "torus":
            center = _point(App.Vector, arguments.get("center_mm"))
            axis = axis_vector("axis_mm")
            major = positive("major_radius_mm")
            minor = positive("minor_radius_mm")
            if minor >= major:
                raise ValueError("A torus tube radius must be smaller than its major radius.")
            shape = Part.makeTorus(major, minor, center, axis)
            expected_volume = 2.0 * math.pi * math.pi * major * minor * minor
        else:
            raise ValueError("Unsupported FreeCAD 3D primitive: " + primitive)

        if shape.isNull() or not shape.isValid() or len(shape.Solids) != 1 or shape.Volume <= 0:
            raise RuntimeError("FreeCAD primitive did not create one valid positive-volume B-rep solid.")
        measured_volume = float(shape.Volume)
        if abs(measured_volume - expected_volume) > max(0.01, expected_volume * 1e-5):
            raise RuntimeError("FreeCAD primitive volume failed its analytic check: " + json.dumps({
                "primitive": primitive, "expected_mm3": expected_volume, "actual_mm3": measured_volume
            }))
        bound = shape.BoundBox
        expected_bounds = (float(bound.XLength), float(bound.YLength), float(bound.ZLength))
        if any(not math.isfinite(value) or value <= 0 for value in expected_bounds):
            raise RuntimeError("FreeCAD primitive returned invalid geometric extents.")

        doc.openTransaction("NextAI: create native 3D primitive")
        try:
            feature = doc.addObject("Part::Feature", "NextAI_PrimitiveSolid")
            feature.Label = label
            feature.Shape = shape
            feature.addProperty("App::PropertyString", "NextAIPrimitiveKind", "NextAI")
            feature.NextAIPrimitiveKind = primitive
            feature.addProperty("App::PropertyString", "NextAIUnits", "NextAI")
            feature.NextAIUnits = "mm"
            doc.recompute()
            persisted = doc.getObject(feature.Name)
            if persisted is None or persisted.Shape.isNull() or not persisted.Shape.isValid() or len(persisted.Shape.Solids) != 1:
                raise RuntimeError("FreeCAD could not read back one valid native Part::Feature solid.")
            actual_volume = float(persisted.Shape.Volume)
            actual_bound = persisted.Shape.BoundBox
            actual_bounds = (float(actual_bound.XLength), float(actual_bound.YLength), float(actual_bound.ZLength))
            if abs(actual_volume - expected_volume) > max(0.01, expected_volume * 1e-5):
                raise RuntimeError("Persisted FreeCAD primitive volume differs from its analytic dimensions.")
            if any(not math.isfinite(value) or value <= 0 for value in actual_bounds):
                raise RuntimeError("Persisted FreeCAD primitive bounds are invalid.")
            doc.commitTransaction()
        except Exception:
            doc.abortTransaction()
            doc.recompute()
            raise

        return {
            "request_id": request_id, "operation_id": operation_id, "host_id": "freecad",
            "host_version": ".".join(str(part) for part in App.Version()),
            "document_id": doc.Name, "tool_id": tool_id, "status": "succeeded", "verified": True,
            "native_operation": "FreeCAD Part B-rep primitive creation in committed document transaction",
            "native_object_ids": [persisted.Name],
            "native_objects": [{"name": persisted.Name, "label": persisted.Label, "type_id": persisted.TypeId}],
            "geometry": {
                "primitive": primitive, "units": "mm",
                "bounding_box_mm": {"x": actual_bounds[0], "y": actual_bounds[1], "z": actual_bounds[2]},
                "volume_mm3": actual_volume, "expected_volume_mm3": expected_volume, "shape_valid": True
            },
            "verification": {
                "native_object_read_back": True, "single_valid_solid": True,
                "analytic_volume_match": True, "persisted_positive_extents": True
            },
            "limitations": [
                "This creates one native Part::Feature solid; no parametric sketch/feature tree is inferred.",
                "Each subsequent Boolean, pattern or modification remains a separately validated native action."
            ],
            "saved": False, "save_reopen": "not_performed",
        }

    if tool_id == "freecad.create_mechanical_part":
        raw_spec = arguments.get("part_spec_json")
        if not isinstance(raw_spec, str) or len(raw_spec) < 20:
            raise ValueError("part_spec_json must contain a controlled dimensioned mechanical-part specification.")
        spec = json.loads(raw_spec)
        import Part
        doc.openTransaction("NextAI: create native mechanical part")
        try:
            shape, expected, label, thread_note, expected_volume = _build_controlled_mechanical_seed(App, Part, spec)
            shape = shape.removeSplitter()
            if shape.isNull() or not shape.isValid() or len(shape.Solids) != 1 or shape.Volume <= 0:
                raise RuntimeError("FreeCAD Boolean result is invalid or is not one positive-volume solid.")
            if abs(float(shape.Volume) - expected_volume) > max(0.01, expected_volume * 1e-5):
                raise RuntimeError("FreeCAD B-rep volume differs from the analytic feature specification: " +
                                   json.dumps({"expected_mm3": expected_volume, "actual_mm3": float(shape.Volume)}))
            bound = shape.BoundBox
            actual = (float(bound.XLength), float(bound.YLength), float(bound.ZLength))
            if any(abs(a - e) > 1e-5 for a, e in zip(actual, expected)):
                raise RuntimeError("Mechanical-part bounding box mismatch: " +
                                   json.dumps({"expected_mm": expected, "actual_mm": actual}))
            feature = doc.addObject("Part::Feature", "NextAI_MechanicalPart")
            feature.Label = label
            feature.Shape = shape
            feature.addProperty("App::PropertyString", "NextAIReferenceId", "NextAI")
            feature.NextAIReferenceId = str(spec.get("reference_group_id") or spec.get("drawing_id") or "")
            feature.addProperty("App::PropertyString", "NextAISpecJSON", "NextAI")
            feature.NextAISpecJSON = json.dumps(spec, ensure_ascii=False, sort_keys=True)
            feature.addProperty("App::PropertyString", "NextAIThreadRepresentation", "NextAI")
            feature.NextAIThreadRepresentation = (
                "nominal cylinder; no helical thread generated" if thread_note else "not applicable"
            )
            doc.recompute()
            persisted = doc.getObject(feature.Name)
            if persisted is None or persisted.Shape.isNull() or not persisted.Shape.isValid() or len(persisted.Shape.Solids) != 1:
                raise RuntimeError("Native Part::Feature failed FreeCAD read-back validation.")
            bb = persisted.Shape.BoundBox
            measured = (float(bb.XLength), float(bb.YLength), float(bb.ZLength))
            if any(abs(a - e) > 1e-5 for a, e in zip(measured, expected)):
                raise RuntimeError("Native Part::Feature dimensions changed after recompute.")
            if abs(float(persisted.Shape.Volume) - expected_volume) > max(0.01, expected_volume * 1e-5):
                raise RuntimeError("Native Part::Feature volume changed after recompute.")
            doc.commitTransaction()
        except Exception:
            doc.abortTransaction()
            doc.recompute()
            raise
        return {
            "request_id": request_id, "operation_id": operation_id, "host_id": "freecad",
            "host_version": ".".join(str(part) for part in App.Version()), "document_id": doc.Name,
            "tool_id": tool_id, "status": "succeeded", "verified": True,
            "native_operation": "FreeCAD Part workbench B-rep Boolean construction in a committed document transaction",
            "native_object_ids": [persisted.Name],
            "native_objects": [{"name": persisted.Name, "label": persisted.Label, "type_id": persisted.TypeId}],
            "geometry": {"drawing_id": spec.get("drawing_id"), "units": "mm",
                         "bounding_box_mm": {"x": measured[0], "y": measured[1], "z": measured[2]},
                         "solid_count": len(persisted.Shape.Solids), "volume_mm3": float(persisted.Shape.Volume),
                         "expected_volume_mm3": expected_volume,
                         "shape_valid": bool(persisted.Shape.isValid()), "thread_designation": thread_note,
                         "thread_geometry": "not_generated" if thread_note else "not_applicable"},
            "verification": {"native_object_read_back": True, "single_valid_solid": True,
                             "bounding_box_matches_spec": True, "dimensions_measured_after_recompute": True,
                             "volume_matches_analytic_feature_spec": True},
            "limitations": ["Controlled seed geometry only; not load-rated or release-for-manufacture.",
                            "Material, fits, tolerances, finish and manufacturing process are not inferred.",
                            "Thread designation is metadata; helical thread geometry is not generated."],
            "saved": False, "save_reopen": "not_performed",
        }

    if tool_id == "freecad.create_floor_plan":
        floor_plan_json = arguments.get("floor_plan_json")
        if not isinstance(floor_plan_json, str) or len(floor_plan_json) < 10:
            raise ValueError("FreeCAD floor_plan_json must be a non-empty floor-plan contract string.")
        spec = json.loads(floor_plan_json)
        from floorplan_builder import build_floor_plan, build_multistorey_building
        levels = spec.get("levels")
        level_stack = spec.get("level_stack")
        multi = ((isinstance(levels, list) and len(levels) > 1) or
                 (isinstance(level_stack, Mapping) and
                  isinstance(level_stack.get("levels"), list) and len(level_stack["levels"]) > 1))
        builder_receipt = (build_multistorey_building(spec, user_approved=True)
                           if multi else build_floor_plan(spec, user_approved=True))
        doc.recompute()

        object_names: set[str] = set()
        def collect(value: Any, key: str = "") -> None:
            if isinstance(value, Mapping):
                for child_key, child_value in value.items():
                    collect(child_value, str(child_key))
            elif isinstance(value, (list, tuple)):
                if key.endswith("_objects") or key in {
                    "stair_objects", "slab_objects", "roof_objects", "native_objects",
                    "dimension_objects", "room_labels", "wall_objects", "space_objects",
                    "opening_objects", "elevation_views"
                }:
                    for item in value:
                        if isinstance(item, str):
                            object_names.add(item)
                        else:
                            collect(item, key)
                else:
                    for item in value:
                        collect(item, key)
            elif isinstance(value, str) and key in {
                "building_part", "floor_slab", "elevation_page", "elevation_template"
            }:
                object_names.add(value)

        collect(builder_receipt)
        native_objects = []
        for name in sorted(object_names):
            obj = doc.getObject(name)
            if obj is None:
                raise RuntimeError("FreeCAD floor-plan builder returned missing native object " + name)
            native_objects.append({"name": obj.Name, "label": obj.Label, "type_id": obj.TypeId})
        if not native_objects:
            raise RuntimeError("FreeCAD floor-plan builder returned no verifiable native document objects.")
        return {
            "request_id": request_id,
            "operation_id": operation_id,
            "host_id": "freecad",
            "host_version": ".".join(str(part) for part in App.Version()),
            "document_id": doc.Name,
            "tool_id": tool_id,
            "status": "succeeded",
            "verified": True,
            "native_operation": (
                "NextAI FreeCAD native Arch/Draft floor-plan builder transaction"
                if not multi else
                "NextAI FreeCAD coordinated multi-storey Arch/Part building builder transaction"
            ),
            "native_object_ids": [item["name"] for item in native_objects],
            "native_objects": native_objects,
            "builder_receipt": builder_receipt,
            "verification": {
                "native_objects_read_back": len(native_objects),
                "document_recomputed": True,
                "builder_status": builder_receipt.get("status"),
            },
            "saved": bool(doc.FileName) and not bool(getattr(doc, "Modified", False)),
            "save_reopen": "not_performed",
        }

    if tool_id == "freecad.create_stair":
        import Part
        source_level_id = str(arguments.get("source_level_id") or "").strip()
        upper_level_id = str(arguments.get("upper_level_id") or "").strip()
        raw_spec = arguments.get("stair_spec_json")
        if not source_level_id or not upper_level_id or source_level_id == upper_level_id:
            raise ValueError("A native stair requires two distinct adjacent level IDs.")
        if not isinstance(raw_spec, str) or len(raw_spec) < 80:
            raise ValueError("stair_spec_json must contain the approved stair geometry and opening specification.")
        stair_spec = json.loads(raw_spec)
        if not isinstance(stair_spec, Mapping):
            raise ValueError("stair_spec_json must decode to an object.")
        doc = App.ActiveDocument
        if doc is None:
            raise RuntimeError("Create or open the native multi-storey building document before adding a stair.")

        required_level_properties = {
            "NextAILevelId", "NextAILevelName", "NextAIFinishedFloorElevationMM",
            "NextAILevelOrder", "NextAIFloorPlateXMM", "NextAIFloorPlateYMM",
            "NextAIFloorPlateWidthMM", "NextAIFloorPlateDepthMM",
        }
        anchors = {}
        for obj in doc.Objects:
            properties = set(getattr(obj, "PropertiesList", []))
            if not required_level_properties.issubset(properties):
                continue
            level_id = str(getattr(obj, "NextAILevelId", "")).strip()
            if level_id in {source_level_id, upper_level_id}:
                anchors.setdefault(level_id, []).append(obj)
        for level_id in (source_level_id, upper_level_id):
            if len(anchors.get(level_id, [])) != 1:
                raise ValueError(
                    "The active document must contain exactly one verified NextAI floor-level anchor for "
                    + level_id + ". Build the multi-storey building first."
                )
        source_anchor = anchors[source_level_id][0]
        upper_anchor = anchors[upper_level_id][0]
        if int(upper_anchor.NextAILevelOrder) != int(source_anchor.NextAILevelOrder) + 1:
            raise ValueError("The selected stair levels must be adjacent in the verified building level stack.")

        def level_from_anchor(anchor):
            return {
                "level_id": str(anchor.NextAILevelId),
                "level_name": str(anchor.NextAILevelName),
                "finished_floor_elevation_mm": float(anchor.NextAIFinishedFloorElevationMM),
                "floor_plate": {
                    "x_mm": float(anchor.NextAIFloorPlateXMM),
                    "y_mm": float(anchor.NextAIFloorPlateYMM),
                    "width_mm": float(anchor.NextAIFloorPlateWidthMM),
                    "depth_mm": float(anchor.NextAIFloorPlateDepthMM),
                },
            }
        source_level = level_from_anchor(source_anchor)
        upper_level = level_from_anchor(upper_anchor)
        if not all(math.isfinite(value) for level in (source_level, upper_level)
                   for value in (level["finished_floor_elevation_mm"], *level["floor_plate"].values())):
            raise ValueError("Verified floor-level anchor dimensions and elevations must be finite.")

        def verified_level_slab(level):
            candidates = []
            for obj in doc.Objects:
                properties = set(getattr(obj, "PropertiesList", []))
                if not {"NextAILevelId", "NextAIFinishedFloorElevationMM", "NextAIOpeningsJSON", "NextAIOpeningCount", "NextAIObjectKind"}.issubset(properties):
                    continue
                if str(getattr(obj, "NextAILevelId", "")).strip() != level["level_id"]:
                    continue
                if str(getattr(obj, "NextAIObjectKind", "")) != "floor_slab":
                    continue
                candidates.append(obj)
            if len(candidates) != 1:
                raise ValueError("Each selected stair level must have exactly one native verified floor slab.")
            slab = candidates[0]
            shape = getattr(slab, "Shape", None)
            if shape is None or shape.isNull() or not shape.isValid() or len(shape.Solids) != 1:
                raise ValueError("Selected floor slab is not one valid native solid.")
            bounds = shape.BoundBox
            plate = level["floor_plate"]
            if (abs(float(bounds.XMin) - plate["x_mm"]) > 1.0 or
                abs(float(bounds.YMin) - plate["y_mm"]) > 1.0 or
                abs(float(bounds.XLength) - plate["width_mm"]) > 1.0 or
                abs(float(bounds.YLength) - plate["depth_mm"]) > 1.0 or
                abs(float(bounds.ZMax) - level["finished_floor_elevation_mm"]) > 1.0):
                raise ValueError("Native floor slab bounds do not match the verified level anchor datums.")
            try:
                openings = json.loads(str(slab.NextAIOpeningsJSON))
            except (TypeError, ValueError) as exc:
                raise ValueError("Native floor slab opening schedule is not valid JSON.") from exc
            if not isinstance(openings, list) or int(slab.NextAIOpeningCount) != len(openings):
                raise ValueError("Native floor slab opening schedule/count metadata is inconsistent.")
            return slab, openings

        _source_slab, _source_openings = verified_level_slab(source_level)
        _upper_slab, upper_openings = verified_level_slab(upper_level)
        requested_opening = stair_spec.get("slab_opening_rect", stair_spec.get("stairwell_rect"))
        if not isinstance(requested_opening, Mapping):
            raise ValueError("A confirmed slab_opening_rect is required for the native stair.")
        def same_rect(left, right):
            keys = ("x_mm", "y_mm", "width_mm", "depth_mm")
            try:
                return all(abs(float(left[key]) - float(right[key])) <= 1.0 for key in keys)
            except (KeyError, TypeError, ValueError):
                return False
        if not any(same_rect(requested_opening, opening) for opening in upper_openings if isinstance(opening, Mapping)):
            raise ValueError("The approved stair opening does not match an actual native upper-slab void.")
        upper_bounds = _upper_slab.Shape.BoundBox
        opening_x = float(requested_opening["x_mm"])
        opening_y = float(requested_opening["y_mm"])
        opening_width = float(requested_opening["width_mm"])
        opening_depth = float(requested_opening["depth_mm"])
        margin = min(opening_width, opening_depth) * 0.1
        sample_xy = (
            (opening_x + margin, opening_y + margin),
            (opening_x + opening_width - margin, opening_y + margin),
            (opening_x + margin, opening_y + opening_depth - margin),
            (opening_x + opening_width - margin, opening_y + opening_depth - margin),
            (opening_x + opening_width / 2.0, opening_y + opening_depth / 2.0),
        )
        sample_z = (
            float(upper_bounds.ZMin) + float(upper_bounds.ZLength) * 0.25,
            float(upper_bounds.ZMin) + float(upper_bounds.ZLength) * 0.50,
            float(upper_bounds.ZMin) + float(upper_bounds.ZLength) * 0.75,
        )
        for sample_x, sample_y in sample_xy:
            for sample_elevation in sample_z:
                if _upper_slab.Shape.isInside(App.Vector(sample_x, sample_y, sample_elevation), 1e-6, True):
                    raise ValueError("The requested stair opening is not a through-void in the native upper slab.")

        from floorplan_builder import _create_native_staircase, NativeBuildingError
        before = {obj.Name for obj in doc.Objects}
        doc.openTransaction("NextAI: create approved native 3D staircase")
        try:
            created, stair_receipt = _create_native_staircase(
                App, Part, doc, stair_spec=stair_spec,
                source_level=source_level, upper_level=upper_level,
            )
            doc.recompute()
            native_objects = []
            for item in created:
                persisted = doc.getObject(item.Name)
                if (persisted is None or getattr(persisted, "Shape", None) is None or
                    persisted.Shape.isNull() or not persisted.Shape.isValid() or
                    float(persisted.Shape.Volume) <= 0):
                    raise RuntimeError("FreeCAD failed post-commit stair solid read-back.")
                native_objects.append({
                    "name": persisted.Name, "label": persisted.Label,
                    "type_id": persisted.TypeId, "volume_mm3": float(persisted.Shape.Volume),
                    "shape_valid": True,
                })
            if stair_receipt.get("top_elevation_matches_upper_floor") is not True:
                raise RuntimeError("Native stair did not verify its upper-floor elevation.")
            expected_stair_objects = 3 if stair_spec.get("type") in {"dog_leg", "half_turn"} else 1
            if len(native_objects) != expected_stair_objects:
                raise RuntimeError("Native stair object count does not match the requested stair arrangement.")
            if stair_spec.get("type") in {"dog_leg", "half_turn"} and stair_receipt.get("landing_geometry_continuity_verified") is not True:
                raise RuntimeError("Native half-turn stair did not verify both physical landing interfaces.")
            doc.commitTransaction()
        except Exception:
            doc.abortTransaction()
            doc.recompute()
            raise

        return {
            "request_id": request_id, "operation_id": operation_id, "host_id": "freecad",
            "host_version": ".".join(str(part) for part in App.Version()),
            "document_id": doc.Name, "tool_id": tool_id, "status": "succeeded", "verified": True,
            "native_operation": "FreeCAD native 3D stair flights and landing solids",
            "native_object_ids": [item["name"] for item in native_objects],
            "native_objects": native_objects,
            "source_level_id": source_level_id, "upper_level_id": upper_level_id,
            "geometry": stair_receipt,
            "verification": {
                "native_object_read_back": True,
                "all_solids_valid": all(item["shape_valid"] for item in native_objects),
                "landing_geometry_continuity_verified": stair_receipt.get("landing_geometry_continuity_verified", False),
                "top_elevation_matches_upper_floor": stair_receipt.get("top_elevation_matches_upper_floor") is True,
            },
            "engineering_validation": "not_performed",
            "code_compliance": "not_checked",
            "saved": False, "save_reopen": "not_performed",
        }

    if tool_id == "freecad.create_mep_schematic":
        architectural_json = arguments.get("architectural_plan_json")
        mep_json = arguments.get("mep_drawing_json")
        if not isinstance(architectural_json, str) or not isinstance(mep_json, str):
            raise ValueError("FreeCAD MEP action requires architectural_plan_json and mep_drawing_json strings.")
        architectural_plan = json.loads(architectural_json)
        mep_drawing = json.loads(mep_json)
        from mep_native_builder import build_native_mep_schematic
        mep_receipt = build_native_mep_schematic(
            architectural_plan, mep_drawing, user_approved=True
        )
        doc.recompute()
        native_objects = []
        for name in mep_receipt.get("native_objects", []):
            obj = doc.getObject(str(name))
            if obj is None:
                raise RuntimeError("FreeCAD did not retain native MEP object " + str(name))
            shape = getattr(obj, "Shape", None)
            if shape is None or shape.isNull() or not shape.isValid():
                raise RuntimeError("FreeCAD native MEP object failed geometry verification: " + obj.Label)
            native_objects.append({
                "name": obj.Name, "label": obj.Label, "type_id": obj.TypeId,
                "shape_valid": True,
            })
        if not native_objects:
            raise RuntimeError("FreeCAD MEP builder returned no verifiable native objects.")
        return {
            "request_id": request_id,
            "operation_id": operation_id,
            "host_id": "freecad",
            "host_version": ".".join(str(part) for part in App.Version()),
            "document_id": doc.Name,
            "tool_id": tool_id,
            "status": "succeeded",
            "verified": True,
            "native_operation": "NextAI FreeCAD native editable MEP schematic builder transaction",
            "native_object_ids": [item["name"] for item in native_objects],
            "native_objects": native_objects,
            "builder_receipt": mep_receipt,
            "verification": {
                "native_objects_read_back": len(native_objects),
                "shapes_valid": True,
                "engineering_validation": "not_performed",
            },
            "saved": bool(doc.FileName) and not bool(getattr(doc, "Modified", False)),
            "save_reopen": "not_performed",
            "limitations": [
                "This is an editable schematic MEP model, not a calculated or code-compliant installation design."
            ],
        }

    if tool_id == "freecad.create_multistorey_mep_sheets":
        raw_package = arguments.get("mep_package_json")
        if not isinstance(raw_package, str) or len(raw_package) < 100:
            raise ValueError("mep_package_json must contain a complete approved multi-storey MEP sheet package.")
        mep_package = json.loads(raw_package)
        package_validation = validate_multistorey_mep_package(mep_package)
        expected_level_ids = set(package_validation["level_ids"])
        document_level_anchors: dict[str, list[dict[str, Any]]] = {}
        for obj in doc.Objects:
            properties = set(getattr(obj, "PropertiesList", []))
            if not {
                "NextAILevelId", "NextAILevelName", "NextAIFinishedFloorElevationMM"
            }.issubset(properties):
                continue
            level_id = str(getattr(obj, "NextAILevelId", "")).strip()
            if not level_id:
                continue
            try:
                elevation = float(getattr(obj, "NextAIFinishedFloorElevationMM"))
            except (TypeError, ValueError):
                continue
            if not math.isfinite(elevation):
                continue
            document_level_anchors.setdefault(level_id, []).append({
                "name": str(getattr(obj, "NextAILevelName", "")),
                "elevation_mm": elevation,
                "object_name": str(obj.Name),
                "type_id": str(obj.TypeId),
            })
        missing_levels = []
        for level_id in sorted(expected_level_ids):
            expected_name = package_validation["level_names"][level_id]
            expected_elevation = package_validation["level_elevations"][level_id]
            matching_anchors = [
                anchor for anchor in document_level_anchors.get(level_id, [])
                if anchor["name"] == expected_name
                and abs(anchor["elevation_mm"] - expected_elevation) <= 0.01
            ]
            # The architecture builder stamps both the BuildingPart and the
            # corresponding floor slab. Requiring two anchors proves this is
            # not merely an unrelated object carrying a copied level ID.
            if len(matching_anchors) < 2:
                missing_levels.append(level_id)
        if missing_levels:
            raise RuntimeError(
                "The active FreeCAD document does not contain matching native storey anchors and floor slabs "
                "with the approved level IDs, names and finished-floor elevations: "
                + ", ".join(missing_levels)
                + ". Create and verify the architecture in this document before submitting its MEP package."
            )
        before_names = {obj.Name for obj in doc.Objects}
        from mep_native_builder import build_native_multistorey_mep_sheets
        mep_receipt = build_native_multistorey_mep_sheets(
            mep_package, user_approved=True
        )
        doc.recompute()

        new_objects = [obj for obj in doc.Objects if obj.Name not in before_names]
        if not new_objects:
            raise RuntimeError("FreeCAD multi-storey MEP builder returned without creating native document objects.")
        sheet_receipts = mep_receipt.get("sheets", [])
        expected_sheet_count = int(package_validation["expected_sheet_count"])
        if (mep_receipt.get("status") != "succeeded"
                or mep_receipt.get("sheet_count") != expected_sheet_count
                or len(sheet_receipts) != expected_sheet_count
                or expected_sheet_count == 0):
            raise RuntimeError("FreeCAD multi-storey MEP builder did not return one successful receipt for every requested sheet.")

        receipt_object_names = []
        receipt_sheet_ids = set()
        expected_sheets = package_validation["sheets_by_pair"]
        for sheet in sheet_receipts:
            if not isinstance(sheet, Mapping) or not sheet.get("sheet_id") or not sheet.get("native_objects"):
                raise RuntimeError("A FreeCAD multi-storey MEP sheet has no stable ID or native object receipt.")
            sheet_id = str(sheet["sheet_id"])
            level_id = str(sheet.get("level_id") or "")
            discipline = str(sheet.get("discipline") or "").casefold()
            expected_sheet = expected_sheets.get((level_id, discipline))
            if (expected_sheet is None or expected_sheet.get("sheet_id") != sheet_id
                    or sheet_id in receipt_sheet_ids):
                raise RuntimeError("FreeCAD MEP builder receipt does not match a unique approved storey/discipline sheet.")
            receipt_elevation = sheet.get("finished_floor_elevation_mm")
            if (str(sheet.get("level_name") or "") != package_validation["level_names"][level_id]
                    or isinstance(receipt_elevation, bool)
                    or not isinstance(receipt_elevation, (int, float))
                    or not math.isfinite(float(receipt_elevation))
                    or abs(float(receipt_elevation) - package_validation["level_elevations"][level_id]) > 0.01):
                raise RuntimeError("FreeCAD MEP sheet receipt has the wrong storey name or finished-floor elevation.")
            receipt_sheet_ids.add(sheet_id)
            receipt_object_names.extend((str(name), level_id, discipline) for name in sheet.get("native_objects", []))
        if (not receipt_object_names
                or len({item[0] for item in receipt_object_names}) != len(receipt_object_names)
                or receipt_sheet_ids != {str(sheet.get("sheet_id")) for sheet in mep_package.get("sheets", [])}):
            raise RuntimeError("FreeCAD multi-storey MEP receipts contain missing sheets, missing objects or duplicate object references.")

        native_objects = []
        for name, expected_level_id, expected_discipline in receipt_object_names:
            obj = doc.getObject(name)
            if obj is None or obj.Name in before_names:
                raise RuntimeError("FreeCAD did not retain a newly created native MEP object " + str(name))
            properties = set(getattr(obj, "PropertiesList", []))
            if ("NextAILevelId" not in properties
                    or str(getattr(obj, "NextAILevelId", "")) != expected_level_id
                    or "NextAIDiscipline" not in properties
                    or str(getattr(obj, "NextAIDiscipline", "")).casefold() != expected_discipline):
                raise RuntimeError("FreeCAD MEP native object is missing or has incorrect storey/discipline identity: " + obj.Label)
            shape = getattr(obj, "Shape", None)
            shape_present = shape is not None
            shape_valid = None
            if shape_present:
                shape_valid = not shape.isNull() and shape.isValid()
                if not shape_valid:
                    raise RuntimeError("FreeCAD multi-storey MEP object failed geometry verification: " + obj.Label)
            native_objects.append({
                "name": obj.Name, "label": obj.Label, "type_id": obj.TypeId,
                "level_id": expected_level_id, "discipline": expected_discipline,
                "shape_present": shape_present,
                "shape_valid": shape_valid,
            })
        if len({item["name"] for item in native_objects}) != len(native_objects):
            raise RuntimeError("FreeCAD multi-storey MEP verification did not return unique native objects.")
        if not any(item["shape_present"] and item["shape_valid"] is True for item in native_objects):
            raise RuntimeError("FreeCAD multi-storey MEP package returned no verified native geometric shapes.")

        return {
            "request_id": request_id,
            "operation_id": operation_id,
            "host_id": "freecad",
            "host_version": ".".join(str(part) for part in App.Version()),
            "document_id": doc.Name,
            "tool_id": tool_id,
            "status": "succeeded",
            "verified": True,
            "native_operation": "NextAI FreeCAD native coordinated multi-storey MEP sheet builder transaction",
            "native_object_ids": [item["name"] for item in native_objects],
            "native_objects": native_objects,
            "builder_receipt": mep_receipt,
            "requested_level_ids": package_validation["level_ids"],
            "requested_services": package_validation["requested_services"],
            "verification": {
                "native_objects_read_back": len(native_objects),
                "sheet_receipts_verified": len(sheet_receipts),
                "expected_level_discipline_sheet_count": expected_sheet_count,
                "document_level_ids_verified": sorted(expected_level_ids),
                "document_level_anchor_counts": {
                    level_id: len([
                        anchor for anchor in document_level_anchors.get(level_id, [])
                        if anchor["name"] == package_validation["level_names"][level_id]
                        and abs(anchor["elevation_mm"] - package_validation["level_elevations"][level_id]) <= 0.01
                    ])
                    for level_id in sorted(expected_level_ids)
                },
                "document_level_datum_verified": True,
                "all_requested_level_discipline_pairs_present": receipt_sheet_ids == {
                    str(sheet.get("sheet_id")) for sheet in mep_package.get("sheets", [])
                },
                "all_native_objects_have_matching_level_and_discipline_identity": all(
                    bool(item["level_id"]) and bool(item["discipline"]) for item in native_objects
                ),
                "native_objects_with_shapes": sum(1 for item in native_objects if item["shape_present"]),
                "native_shapes_validated": sum(1 for item in native_objects if item["shape_valid"] is True),
                "all_present_native_shapes_valid": all(
                    item["shape_valid"] is not False for item in native_objects
                ),
                "engineering_validation": "not_performed",
            },
            "saved": bool(doc.FileName) and not bool(getattr(doc, "Modified", False)),
            "save_reopen": "not_performed",
            "limitations": [
                "This action creates editable per-storey MEP schematics at coordinated storey elevations and offsets.",
                "It does not perform engineering sizing, connected-system calculations, clash detection or code compliance.",
            ],
        }

    if tool_id == "freecad.undo_native_action":
        from host_handoff import read_native_action_result
        target_request_id = str(arguments.get("target_request_id") or "")
        target = read_native_action_result(target_request_id)
        if not isinstance(target, Mapping) or not isinstance(target.get("request"), Mapping) or not isinstance(target.get("result"), Mapping):
            raise ValueError("The target FreeCAD action receipt was not found.")
        target_request = target["request"]
        target_result = target["result"]
        if (target_request.get("host_id") != "freecad"
                or target_result.get("host_id") != "freecad"
                or target_result.get("document_id") != doc.Name
                or target_result.get("status") != "succeeded"
                or target_result.get("verified") is not True):
            raise ValueError("Only a verified successful action in the active FreeCAD document can be undone.")
        target_tool = str(target_result.get("tool_id") or "")
        object_ids = [str(name) for name in target_result.get("native_object_ids", [])]
        if not object_ids:
            raise ValueError("The target FreeCAD receipt contains no native object names.")

        if target_tool == "freecad.modify_draft_line":
            if len(object_ids) != 1:
                raise ValueError("The target FreeCAD edit receipt must identify exactly one native Draft line.")
            obj = doc.getObject(object_ids[0])
            previous = target_result.get("previous_geometry_mm")
            if obj is None or not isinstance(previous, Mapping):
                raise ValueError("The target FreeCAD Draft line or its previous geometry is unavailable.")
            if not all(name in getattr(obj, "PropertiesList", []) for name in ("Start", "End")):
                raise ValueError("The target object is no longer an editable native Draft line.")
            previous_start = _point(App.Vector, previous.get("start"))
            previous_end = _point(App.Vector, previous.get("end"))
            doc.openTransaction("NextAI: undo native Draft line edit")
            try:
                obj.Start = previous_start
                obj.End = previous_end
                doc.recompute()
                if obj.Shape.isNull() or not obj.Shape.isValid():
                    raise RuntimeError("Restored FreeCAD Draft line geometry is invalid.")
                doc.commitTransaction()
            except Exception:
                doc.abortTransaction()
                doc.recompute()
                raise
            restored = doc.getObject(object_ids[0])
            if restored is None or (restored.Start - previous_start).Length > 1e-7 or (restored.End - previous_end).Length > 1e-7:
                raise RuntimeError("FreeCAD could not verify restoration of the previous Draft line geometry.")
        elif target_tool in {
            "freecad.create_draft_line", "freecad.create_draft_wire", "freecad.create_draft_circle",
            "freecad.create_draft_dimension", "freecad.create_floor_plan", "freecad.create_stair", "freecad.create_mep_schematic",
            "freecad.create_multistorey_mep_sheets", "freecad.create_mechanical_part",
            "freecad.create_primitive_solid",
            "freecad.create_mep_route_3d",
            "freecad.apply_part_feature"
        }:
            existing_names = [name for name in object_ids if doc.getObject(name) is not None]
            if not existing_names:
                raise ValueError("The target FreeCAD native objects no longer exist in this document.")
            doc.openTransaction("NextAI: undo native object creation")
            try:
                for name in reversed(existing_names):
                    doc.removeObject(name)
                doc.recompute()
                doc.commitTransaction()
            except Exception:
                doc.abortTransaction()
                doc.recompute()
                raise
            remaining = [name for name in existing_names if doc.getObject(name) is not None]
            if remaining:
                raise RuntimeError("FreeCAD did not remove all native objects from the target operation: " + ", ".join(remaining))
        else:
            raise ValueError("Undo is not implemented for target FreeCAD action type " + target_tool + ".")

        return {
            "request_id": request_id,
            "operation_id": operation_id,
            "host_id": "freecad",
            "host_version": ".".join(str(part) for part in App.Version()),
            "document_id": doc.Name,
            "tool_id": tool_id,
            "status": "succeeded",
            "verified": True,
            "native_operation": "FreeCAD document transaction reversing a previously verified NextAI native action",
            "native_object_ids": object_ids,
            "undo_of_request_id": target_request_id,
            "verification": {"target_action_reversed": True, "affected_native_objects": len(object_ids)},
            "saved": False,
            "save_reopen": "not_performed",
        }

    if tool_id == "freecad.select_objects":
        import FreeCADGui as Gui
        raw_names = arguments.get("object_names")
        if not isinstance(raw_names, list) or not raw_names or len(raw_names) > 500:
            raise ValueError("FreeCAD selection requires 1 to 500 native document object names.")
        selected_names: list[str] = []
        for raw_name in raw_names:
            name = str(raw_name).strip()
            if not name or doc.getObject(name) is None:
                raise ValueError("FreeCAD native object does not exist in the active document: " + name)
            selected_names.append(name)
        Gui.Selection.clearSelection()
        for name in selected_names:
            Gui.Selection.addSelection(doc.Name, name)
        return {
            "request_id": request_id,
            "operation_id": operation_id,
            "host_id": "freecad",
            "host_version": ".".join(str(part) for part in App.Version()),
            "document_id": doc.Name,
            "tool_id": tool_id,
            "status": "succeeded",
            "verified": True,
            "native_operation": "FreeCADGui.Selection on verified active-document object names",
            "native_object_ids": selected_names,
            "selection_only": True,
            "saved": bool(doc.FileName) and not bool(getattr(doc, "Modified", False)),
            "save_reopen": "not_performed",
        }

    if tool_id == "freecad.inspect_document":
        objects = [
            {"name": obj.Name, "label": obj.Label, "type_id": obj.TypeId}
            for obj in doc.Objects
        ]
        return {
            "request_id": request_id,
            "operation_id": operation_id,
            "host_id": "freecad",
            "host_version": ".".join(str(part) for part in App.Version()),
            "document_id": doc.Name,
            "tool_id": tool_id,
            "status": "succeeded",
            "verified": True,
            "native_operation": "FreeCAD Document.Objects read-only inspection",
            "native_object_ids": [],
            "document": {"name": doc.Name, "label": doc.Label, "file_name": doc.FileName,
                         "object_count": len(objects)},
            "objects": objects,
            "saved": bool(doc.FileName) and not bool(getattr(doc, "Modified", False)),
            "save_reopen": "not_performed",
        }

    if tool_id in {"freecad.create_draft_wire", "freecad.create_draft_circle", "freecad.create_draft_dimension"}:
        import FreeCADGui  # noqa: F401 - confirms the action is running in the GUI process
        import Draft
        if arguments.get("units") != "mm" or arguments.get("coordinate_system") != "document_world":
            raise ValueError("FreeCAD Draft geometry coordinates must be millimetres in document world coordinates.")
        doc.openTransaction("NextAI: create native Draft geometry")
        obj = None
        try:
            if tool_id == "freecad.create_draft_wire":
                raw_points = arguments.get("points")
                closed = arguments.get("closed")
                if not isinstance(raw_points, list) or not isinstance(closed, bool):
                    raise ValueError("Draft polyline requires a points array and boolean closed flag.")
                if len(raw_points) < (3 if closed else 2) or len(raw_points) > 1000:
                    raise ValueError("Draft polyline vertex count is outside the supported range.")
                points = [_point(App.Vector, point) for point in raw_points]
                if any((points[index] - points[index - 1]).Length <= 1e-7 for index in range(1, len(points))):
                    raise ValueError("Draft polyline cannot contain consecutive duplicate vertices.")
                obj = Draft.make_wire(points, closed=closed, face=False)
                expected_edges = len(points) if closed else len(points) - 1
                geometry = {
                    "vertex_count": len(points),
                    "closed": closed,
                    "expected_edge_count": expected_edges,
                }
                expected_type = "Wire"
            elif tool_id == "freecad.create_draft_circle":
                center = _point(App.Vector, arguments.get("center"))
                radius = float(arguments.get("radius"))
                if not math.isfinite(radius) or radius <= 0:
                    raise ValueError("Draft circle radius must be positive and finite.")
                placement = App.Placement(center, App.Rotation())
                obj = Draft.make_circle(radius, placement=placement, face=False)
                geometry = {
                    "center_mm": [center.x, center.y, center.z],
                    "radius_mm": radius,
                }
                expected_edges = 1
                expected_type = "Circle"
            else:
                start = _point(App.Vector, arguments.get("start"))
                end = _point(App.Vector, arguments.get("end"))
                position = _point(App.Vector, arguments.get("dimension_line_point"))
                if (end - start).Length <= 1e-7:
                    raise ValueError("Draft dimension requires two different measurement points.")
                obj = Draft.make_dimension(start, end, position)
                geometry = {
                    "start_mm": [start.x, start.y, start.z],
                    "end_mm": [end.x, end.y, end.z],
                    "dimension_line_point_mm": [position.x, position.y, position.z],
                    "measured_length_mm": (end - start).Length,
                }
                expected_edges = None
                expected_type = "Dimension"

            if obj is None or obj.Document != doc:
                raise RuntimeError("FreeCAD did not create the requested native Draft object.")
            if arguments.get("label"):
                obj.Label = str(arguments["label"])[:120]
            doc.recompute()
            shape = getattr(obj, "Shape", None)
            if tool_id != "freecad.create_draft_dimension":
                if shape is None or shape.isNull() or not shape.isValid():
                    raise RuntimeError("The native Draft object's resulting shape is invalid.")
                if len(shape.Edges) != expected_edges:
                    raise RuntimeError("The native Draft object's edge count does not match its requested geometry.")
            doc.commitTransaction()
        except Exception:
            doc.abortTransaction()
            doc.recompute()
            raise

        persisted = doc.getObject(obj.Name)
        if persisted is None:
            raise RuntimeError("FreeCAD committed the Draft operation but could not read the native object back.")
        shape = getattr(persisted, "Shape", None)
        shape_valid = bool(shape is not None and not shape.isNull() and shape.isValid())
        if tool_id != "freecad.create_draft_dimension" and not shape_valid:
            raise RuntimeError("FreeCAD native Draft geometry failed post-commit read-back verification.")
        geometry["measured_shape_length_mm"] = float(shape.Length) if shape_valid else None
        return {
            "request_id": request_id,
            "operation_id": operation_id,
            "host_id": "freecad",
            "host_version": ".".join(str(part) for part in App.Version()),
            "document_id": doc.Name,
            "tool_id": tool_id,
            "status": "succeeded",
            "verified": True,
            "native_operation": {
                "freecad.create_draft_wire": "Draft.make_wire native Draft Wire",
                "freecad.create_draft_circle": "Draft.make_circle native Draft Circle",
                "freecad.create_draft_dimension": "Draft.make_dimension native Draft Dimension",
            }[tool_id],
            "native_object_ids": [persisted.Name],
            "native_objects": [{"name": persisted.Name, "label": persisted.Label, "type_id": persisted.TypeId}],
            "transaction": {"committed": True, "transaction_name": "NextAI: create native Draft geometry"},
            "geometry": geometry,
            "verification": {"object_read_back": True, "shape_valid": shape_valid,
                             "native_draft_api_used": True, "native_object_type_id": persisted.TypeId},
            "saved": False,
            "save_reopen": "not_performed",
        }

    if tool_id != "freecad.create_draft_line":
        raise ValueError("FreeCAD does not implement the requested live tool: " + tool_id)
    if arguments.get("units") != "mm" or arguments.get("coordinate_system") != "document_world":
        raise ValueError("FreeCAD Draft line coordinates must be millimetres in document world coordinates.")

    import FreeCADGui  # noqa: F401 - confirms this dispatcher is running in GUI context
    import Draft
    start = _point(App.Vector, arguments.get("start"))
    end = _point(App.Vector, arguments.get("end"))
    length = (end - start).Length
    if length <= 1e-9:
        raise ValueError("A FreeCAD Draft line must have non-zero length.")
    label = str(arguments.get("label") or "NextAI Draft Line")[:120]

    doc.openTransaction("NextAI: create native Draft line")
    try:
        obj = Draft.make_line(start, end)
        obj.Label = label
        doc.recompute()
        if obj is None or obj.Document != doc or obj.Shape.isNull() or not obj.Shape.isValid():
            raise RuntimeError("FreeCAD did not produce a valid native Draft line.")
        if len(obj.Shape.Edges) != 1:
            raise RuntimeError("FreeCAD Draft line did not contain exactly one native edge.")
        doc.commitTransaction()
    except Exception:
        doc.abortTransaction()
        raise

    persisted = doc.getObject(obj.Name)
    if persisted is None or persisted.Shape.isNull() or not persisted.Shape.isValid():
        raise RuntimeError("FreeCAD committed the operation but could not read the native Draft object back.")
    measured = float(persisted.Shape.Length)
    if abs(measured - length) > max(1e-6, length * 1e-9):
        raise RuntimeError("FreeCAD native Draft line length verification failed.")

    return {
        "request_id": request_id,
        "operation_id": operation_id,
        "host_id": "freecad",
        "host_version": ".".join(str(part) for part in App.Version()),
        "document_id": doc.Name,
        "tool_id": tool_id,
        "status": "succeeded",
        "verified": True,
        "native_operation": "Draft.make_line in the active FreeCAD document transaction",
        "native_object_ids": [persisted.Name],
        "native_objects": [{
            "name": persisted.Name,
            "label": persisted.Label,
            "type_id": persisted.TypeId,
        }],
        "transaction": {"committed": True, "transaction_name": "NextAI: create native Draft line"},
        "geometry": {
            "start_mm": [start.x, start.y, start.z],
            "end_mm": [end.x, end.y, end.z],
            "length_mm": measured,
        },
        "verification": {"object_read_back": True, "shape_valid": True, "measured_length_matches": True},
        "saved": False,
        "save_reopen": "not_performed",
    }
