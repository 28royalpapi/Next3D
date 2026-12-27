"""Build a Phase 3 FreeCAD session manifest from the active application's live APIs.

Only visible, enabled QAction controls that are observed in the current live
FreeCAD workbench are exposed to Phase 3. The command-to-tool map is explicit;
there is no label similarity or documentation fallback.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from typing import Any, Mapping, Sequence


class FreeCADPhase3ManifestError(ValueError):
    """Raised when the active FreeCAD UI cannot be bound to executable tools."""


# Exact FreeCADGui command IDs -> reviewed NextAI typed native operations.
# A row is admitted only if the same command is present and enabled in a live
# QAction on the active workbench's current toolbar.
FREECAD_ACTION_TOOL_BINDINGS = {
    "Draft_Line": "create_draft_line",
    "Draft_Rectangle": "create_draft_rectangle",
    "Draft_Wire": "create_draft_wire",
    "Draft_Circle": "create_draft_circle",
    "Draft_Dimension": "create_draft_dimension",
    "Draft_Text": "create_draft_text",
    "Arch_Wall": "create_arch_wall",
    "Arch_Structure": "create_arch_structure",
    "Part_Box": "create_part_box",
    "Part_Cylinder": "create_part_cylinder",
    "Part_Sphere": "create_part_sphere",
    "Part_Cone": "create_part_cone",
    "PartDesign_Body": "create_partdesign_body",
    "PartDesign_Pad": "create_partdesign_pad",
    "PartDesign_Pocket": "create_partdesign_pocket",
    "PartDesign_Fillet": "fillet_edges",
    "PartDesign_Chamfer": "chamfer_edges",
    "Sketcher_CreateLine": "add_sketch_line",
    "Sketcher_CreateCircle": "add_sketch_circle",
    "Sketcher_CreatePolygon": "add_sketch_polygon",
}


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")


def _sha256(value: Any) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise FreeCADPhase3ManifestError(message)


def _action_index(native_ui_catalogue: Mapping[str, Any]) -> dict[str, list[dict[str, Any]]]:
    _require(native_ui_catalogue.get("host_id") == "freecad",
             "The live UI catalogue is not from FreeCAD.")
    _require(str(native_ui_catalogue.get("application_version") or "").strip(),
             "The live FreeCAD version is missing.")
    discovery = native_ui_catalogue.get("discovery_source") or {}
    _require(discovery.get("read_only") is True and discovery.get("actions_invoked") is False,
             "FreeCAD command discovery must be read-only.")
    _require(discovery.get("control_geometry") == "QToolBar.widgetForAction/mapTo(main_window)/visibleRegion",
             "FreeCAD live UI capture must include screenshot-relative widget geometry.")
    bounds = native_ui_catalogue.get("capture_bounds")
    _require(isinstance(bounds, Mapping), "FreeCAD main-window screenshot bounds are missing.")
    try:
        capture_width = int(bounds.get("width"))
        capture_height = int(bounds.get("height"))
    except (TypeError, ValueError):
        raise FreeCADPhase3ManifestError("FreeCAD main-window screenshot bounds are invalid.")
    _require(capture_width > 0 and capture_height > 0,
             "FreeCAD main-window screenshot bounds must be positive.")
    candidates: list[tuple[str, dict[str, Any], tuple[int, int, int, int]]] = []
    rect_owners: dict[tuple[int, int, int, int], set[str]] = {}
    for toolbar in native_ui_catalogue.get("toolbars", []):
        if not isinstance(toolbar, Mapping):
            continue
        if toolbar.get("visible") is not True or toolbar.get("enabled") is not True:
            continue
        toolbar_title = str(toolbar.get("title") or toolbar.get("object_name") or "Toolbar")
        for action in toolbar.get("actions", []):
            if not isinstance(action, Mapping):
                continue
            if action.get("visible") is not True or action.get("enabled") is not True:
                continue
            if action.get("control_fully_visible") is not True:
                continue
            rect = action.get("screen_rect")
            if not isinstance(rect, Mapping):
                continue
            try:
                x, y = int(rect.get("x")), int(rect.get("y"))
                width, height = int(rect.get("width")), int(rect.get("height"))
            except (TypeError, ValueError):
                continue
            if (x < 0 or y < 0 or width <= 0 or height <= 0
                    or x + width > capture_width or y + height > capture_height):
                continue

            # QAction.objectName is the command identity when present. Only
            # fall back to command_data when the action has no objectName;
            # never treat two differing strings on one button as two commands.
            command_id = str(action.get("object_name") or action.get("command_data") or "").strip()
            if not command_id:
                continue
            rect_key = (x, y, width, height)
            record = dict(action)
            record["_toolbar_title"] = toolbar_title
            candidates.append((command_id, record, rect_key))
            rect_owners.setdefault(rect_key, set()).add(command_id)

    # A split/dropdown button can expose more than one QAction over the same
    # pixels. Without a verified default-action distinction, that rectangle
    # is ambiguous and none of its commands is admitted as a visual target.
    ambiguous_rects = {
        rect for rect, command_ids in rect_owners.items()
        if len(command_ids) > 1
    }
    result: dict[str, list[dict[str, Any]]] = {}
    for command_id, record, rect_key in candidates:
        if rect_key in ambiguous_rects:
            continue
        result.setdefault(command_id, []).append(record)
    return result


def build_freecad_phase3_session_manifest(
    *,
    application_version: str,
    native_ui_catalogue: Mapping[str, Any],
    registry_tools: Sequence[Mapping[str, Any]],
    visual_source: Mapping[str, Any],
    tool_registry_schema_version: str = "1.0.0",
) -> dict[str, Any]:
    """Return the live tool schemas and exact visible surface bindings for capture.

    This function is called inside the running FreeCAD Python process. It does
    not execute a toolbar action or modify the document. The downstream Windows
    capture utility separately verifies process identity, screenshot, UIA
    automation ID and on-screen control rectangle.
    """
    version = str(application_version or "").strip()
    _require(version == str(native_ui_catalogue.get("application_version") or ""),
             "Tool manifest and UI catalogue must identify the same FreeCAD release.")
    _require(visual_source.get("source_type") == "native_application_session",
             "The workspace screenshot source must be classified as a native application session.")
    _require(visual_source.get("terms_reviewed") is True and
             visual_source.get("permission_status") == "granted",
             "Native application screenshot permission must be reviewed and granted.")
    _require(str(visual_source.get("license") or "").strip(),
             "The workspace screenshot source/license description is required.")

    tool_index: dict[str, dict[str, Any]] = {}
    for item in registry_tools:
        _require(isinstance(item, Mapping), "FreeCAD native registry tool entries must be objects.")
        name = str(item.get("name") or "").strip()
        schema = item.get("parameters")
        _require(name and isinstance(schema, Mapping) and schema,
                 "Every FreeCAD operation must publish its actual parameter schema.")
        _require(name not in tool_index, f"Duplicate FreeCAD tool registry entry: {name}.")
        tool_index[name] = dict(item)

    live_actions = _action_index(native_ui_catalogue)
    available_tools: dict[str, dict[str, Any]] = {}
    surface_bindings: list[dict[str, Any]] = []
    _require(str(tool_registry_schema_version).strip(), "The exact FreeCAD native tool-registry schema version is required.")
    schema_version = f"freecad-{version}-tool-registry-{tool_registry_schema_version}"

    for command_id, tool_name in FREECAD_ACTION_TOOL_BINDINGS.items():
        matches = live_actions.get(command_id, [])
        if not matches:
            continue
        _require(len(matches) == 1,
                 f"FreeCAD QAction {command_id!r} appears more than once in the active visible toolbars.")
        action = matches[0]
        tool = tool_index.get(tool_name)
        _require(tool is not None,
                 f"Live FreeCAD action {command_id!r} maps to missing registry tool {tool_name!r}.")
        tool_id = "freecad." + tool_name
        parameters = dict(tool["parameters"])
        available_tools[tool_id] = {
            "host": "freecad",
            "tool_id": tool_id,
            "schema_version": schema_version,
            "schema": parameters,
            "read_only": bool(tool.get("read_only", False)),
            "registry_name": tool_name,
        }
        object_name = str(action.get("object_name") or "").strip()
        action_text = str(action.get("text") or "").strip()
        tooltip = str(action.get("tooltip") or action.get("status_tip") or "").strip()
        # Qt QAction objectName and Windows UIA AutomationId are not
        # guaranteed to be identical. Use the exact visible label; duplicate
        # buttons are rejected by the capture utility rather than guessed.
        screen_rect = {
            key: int(action["screen_rect"][key])
            for key in ("x", "y", "width", "height")
        }
        locator = (
            {"name": action_text, "control_type": "Button", "screen_rect": screen_rect}
            if action_text
            else {"automation_id": object_name, "control_type": "Button", "screen_rect": screen_rect}
        )
        _require(bool(object_name or action_text),
                 f"Live FreeCAD action {command_id!r} has no exact UI Automation locator.")
        surface_bindings.append({
            "surface_id": "freecad:" + str(action.get("_toolbar_title") or "Toolbar") + ":" + command_id,
            "surface_type": "toolbar_action",
            "label": action_text or tooltip or command_id,
            "panel_path": [str(native_ui_catalogue.get("active_workbench") or "FreeCAD"),
                           str(action.get("_toolbar_title") or "Toolbar")],
            "native_command_identifier": str(action.get("command_data") or command_id),
            "native_tool_id": tool_id,
            "tool_schema_version": schema_version,
            "input_schema_sha256": _sha256(parameters),
            "screen_rect": screen_rect,
            "coordinate_space": "active_main_window_capture",
            "locator": locator,
        })

    _require(surface_bindings,
             "The active FreeCAD workbench has no visible, enabled toolbar actions with reviewed native tool bindings. Activate Draft, Sketcher, Part, PartDesign or Arch and capture that workbench separately.")
    return {
        "host_id": "freecad",
        "application_version": version,
        "expected_process_names": (["FreeCAD.exe"] if os.name == "nt" else (["FreeCAD"] if sys.platform == "darwin" else ["freecad"])),
        "available_tools": list(available_tools.values()),
        "surface_bindings": surface_bindings,
        "visual_source": dict(visual_source),
        "native_ui_catalogue_sha256": str(native_ui_catalogue.get("catalogue_sha256") or ""),
        "active_workbench": str(native_ui_catalogue.get("active_workbench") or ""),
        "captured_action_count": len(surface_bindings),
        "read_only": True,
        "actions_invoked": False,
    }
