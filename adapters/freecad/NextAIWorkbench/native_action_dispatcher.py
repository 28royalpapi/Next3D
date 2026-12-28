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
    inspect_schema = {
        "type": "object",
        "properties": {},
        "additionalProperties": False,
    }
    return [
        _tool("freecad.create_draft_line", line_schema, read_only=False),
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
