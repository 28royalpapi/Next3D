"""Live FreeCAD-native tools used by the shared standalone NextAI handoff."""
from __future__ import annotations

import hashlib
import json
import math
import uuid
from typing import Any, Mapping


SCHEMA_VERSION = "freecad-draft-api-1.0.0"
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
    mep_schema = {
        "type": "object",
        "properties": {
            "architectural_plan_json": {"type": "string", "minLength": 10, "maxLength": 1_000_000},
            "mep_drawing_json": {"type": "string", "minLength": 10, "maxLength": 1_000_000},
        },
        "required": ["architectural_plan_json", "mep_drawing_json"],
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
    return [
        _tool("freecad.create_draft_line", line_schema, read_only=False),
        _tool("freecad.create_draft_wire", polyline_schema, read_only=False),
        _tool("freecad.create_draft_circle", circle_schema, read_only=False),
        _tool("freecad.create_draft_dimension", dimension_schema, read_only=False),
        _tool("freecad.modify_draft_line", modify_line_schema, read_only=False),
        _tool("freecad.create_floor_plan", floor_plan_schema, read_only=False),
        _tool("freecad.create_mep_schematic", mep_schema, read_only=False),
        _tool("freecad.undo_native_action", undo_schema, read_only=False),
        _tool("freecad.inspect_document", inspect_schema, read_only=True),
    ]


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
            "freecad.create_draft_dimension", "freecad.create_floor_plan", "freecad.create_mep_schematic"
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
                             "native_type_matches": expected_type.lower() in persisted.TypeId.lower()
                             or tool_id == "freecad.create_draft_dimension"},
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
