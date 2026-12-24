"""Version-bound mapping from live UI controls to the exact native tool schemas.

A surface mapping is explicit: this module never guesses that a visible control
means a particular tool. A maintainer/host adapter must bind the captured control
identifier or exact command to a tool discovered in the same host session.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from typing import Any, Mapping, Sequence


class NativeUiSurfaceMappingError(ValueError):
    """Raised when a live UI element cannot be bound unambiguously to a native tool."""


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise NativeUiSurfaceMappingError(message)


def _canonical(value: Any) -> bytes:
    try:
        return json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise NativeUiSurfaceMappingError(f"Catalogue content must be JSON-safe: {exc}") from exc


def _sha256(value: Any) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _text(value: Any) -> str:
    return str(value or "").replace("\x00", "").strip()


def _flatten_autodesk(catalogue: Mapping[str, Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []

    def walk(item: Mapping[str, Any], tab: str, panel: str, depth: int = 0) -> None:
        if depth > 5:
            return
        surface_id = _text(item.get("id"))
        label = _text(item.get("text")) or _text(item.get("tooltip")) or surface_id
        command = _text(item.get("command_parameter"))
        if surface_id or label or command:
            result.append({
                "surface_id": surface_id,
                "surface_type": "ribbon_button",
                "label": label,
                "tooltip": _text(item.get("tooltip")),
                "panel_path": f"{tab} / {panel}",
                "native_command_identifier": command,
                "enabled": item.get("is_enabled") is True,
                "visible": item.get("is_visible") is True,
                "source_item": dict(item),
            })
        children = item.get("children")
        if isinstance(children, list):
            for child in children:
                if isinstance(child, Mapping):
                    walk(child, tab, panel, depth + 1)

    for tab in catalogue.get("tabs", []) if isinstance(catalogue.get("tabs"), list) else []:
        if not isinstance(tab, Mapping):
            continue
        tab_name = _text(tab.get("title")) or _text(tab.get("id")) or "Ribbon"
        for panel in tab.get("panels", []) if isinstance(tab.get("panels"), list) else []:
            if not isinstance(panel, Mapping):
                continue
            panel_name = _text(panel.get("title")) or _text(panel.get("id")) or "Panel"
            for item in panel.get("items", []) if isinstance(panel.get("items"), list) else []:
                if isinstance(item, Mapping):
                    walk(item, tab_name, panel_name)
    return result


def _flatten_freecad(catalogue: Mapping[str, Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    active_workbench = _text(catalogue.get("active_workbench")) or "FreeCAD"
    for toolbar in catalogue.get("toolbars", []) if isinstance(catalogue.get("toolbars"), list) else []:
        if not isinstance(toolbar, Mapping):
            continue
        toolbar_name = _text(toolbar.get("title")) or _text(toolbar.get("object_name")) or "Toolbar"
        for action in toolbar.get("actions", []) if isinstance(toolbar.get("actions"), list) else []:
            if not isinstance(action, Mapping):
                continue
            control_id = _text(action.get("object_name"))
            command = _text(action.get("command_data"))
            label = _text(action.get("text")) or _text(action.get("tooltip")) or control_id
            if not (control_id or command or label):
                continue
            result.append({
                "surface_id": control_id,
                "surface_type": "toolbar_action",
                "label": label,
                "tooltip": _text(action.get("tooltip")) or _text(action.get("status_tip")),
                "panel_path": f"{active_workbench} / {toolbar_name}",
                "native_command_identifier": command,
                "enabled": action.get("enabled") is True,
                "visible": action.get("visible") is True,
                "source_item": dict(action),
            })
    return result


def _flatten_bimcraft(catalogue: Mapping[str, Any]) -> list[dict[str, Any]]:
    result: list[dict[str, Any]] = []
    for tool in catalogue.get("mcp_tools", []) if isinstance(catalogue.get("mcp_tools"), list) else []:
        if not isinstance(tool, Mapping):
            continue
        name = _text(tool.get("name"))
        if not name:
            continue
        result.append({
            "surface_id": name,
            "surface_type": "mcp_tool",
            "label": name,
            "tooltip": _text(tool.get("description")),
            "panel_path": "BIMCraft live MCP tools",
            "native_command_identifier": name,
            "enabled": True,
            "visible": True,
            "source_item": dict(tool),
        })
    commands = catalogue.get("native_command_catalog")
    if isinstance(commands, Mapping):
        commands = commands.get("commands", commands.get("items", []))
    if isinstance(commands, list):
        for command in commands:
            if not isinstance(command, Mapping):
                continue
            command_id = _text(command.get("id")) or _text(command.get("name"))
            if not command_id:
                continue
            result.append({
                "surface_id": command_id,
                "surface_type": "mcp_command",
                "label": _text(command.get("label")) or _text(command.get("name")) or command_id,
                "tooltip": _text(command.get("description")),
                "panel_path": "BIMCraft live native command catalogue",
                "native_command_identifier": command_id,
                "enabled": command.get("enabled", True) is True,
                "visible": command.get("visible", True) is True,
                "source_item": dict(command),
            })
    return result


def observed_ui_surfaces(host_id: str, catalogue: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Flatten one real host's captured visible UI surface without inventing commands."""
    _require(catalogue.get("host_id") == host_id, "The raw UI catalogue must match the selected host.")
    _require(catalogue.get("read_only") is True or
             (isinstance(catalogue.get("discovery_source"), Mapping)
              and catalogue["discovery_source"].get("read_only") is True),
             "The raw catalogue must prove read-only live discovery.")
    _require(catalogue.get("actions_invoked") is False or
             (isinstance(catalogue.get("discovery_source"), Mapping)
              and catalogue["discovery_source"].get("actions_invoked") is False),
             "The raw catalogue must prove that no UI actions were invoked during discovery.")
    if host_id in ("autocad", "revit"):
        return _flatten_autodesk(catalogue)
    if host_id == "freecad":
        return _flatten_freecad(catalogue)
    if host_id == "bimcraft":
        return _flatten_bimcraft(catalogue)
    raise NativeUiSurfaceMappingError(f"Unsupported host: {host_id}")


def build_native_ui_action_surface_catalogue(
    *,
    host_id: str,
    application_version: str,
    raw_capture: Mapping[str, Any],
    available_tools: Sequence[Mapping[str, Any]],
    explicit_bindings: Sequence[Mapping[str, Any]],
    live_runtime_verified: bool = False,
) -> dict[str, Any]:
    """Bind captured UI controls to live tool schemas using exact explicit selectors.

    Each binding must contain:
      - selector_kind: one of surface_id, native_command_identifier, label_exact
      - selector_value: exact captured value
      - native_tool_id: a tool already discovered in this process
      - tool_schema_version: that tool's exact active schema version

    A binding is refused when its selector is absent/ambiguous, the control is
    disabled/hidden, or the tool schema is not identical to the live discovered
    schema. No fuzzy text matching is used.
    """
    _require(host_id in ("autocad", "revit", "freecad", "bimcraft"), "Unsupported host ID.")
    _require(_text(application_version), "The active application version is required.")
    _require(raw_capture.get("application_version") == application_version,
             "The raw UI catalogue version does not match the active host version.")
    _require(live_runtime_verified is True,
             "Toolbar training requires explicit confirmation that the capture came from the active native application process.")
    captured_at = _text(raw_capture.get("captured_at_utc"))
    _require(captured_at, "The live UI capture timestamp is required.")
    available = _text(raw_capture.get("capture_status"))
    _require(not available or available.startswith("captured"),
             "A non-captured or failed UI inventory cannot be used for toolbar training.")

    surfaces = observed_ui_surfaces(host_id, raw_capture)
    tool_index: dict[tuple[str, str], Mapping[str, Any]] = {}
    for tool in available_tools:
        _require(tool.get("host") == host_id,
                 "Discovered tool host does not match the active application.")
        tool_id = _text(tool.get("tool_id"))
        version = _text(tool.get("schema_version"))
        schema = tool.get("schema")
        _require(tool_id and version and isinstance(schema, Mapping) and schema,
                 "Every discovered native tool must retain its exact versioned input schema.")
        key = (tool_id, version)
        _require(key not in tool_index, f"Duplicate native tool definition: {key}.")
        tool_index[key] = tool

    matched: list[dict[str, Any]] = []
    used_surface_ids: set[str] = set()
    for binding in explicit_bindings:
        _require(isinstance(binding, Mapping), "Every UI-to-tool binding must be an object.")
        selector_kind = _text(binding.get("selector_kind"))
        selector_value = _text(binding.get("selector_value"))
        _require(selector_kind in ("surface_id", "native_command_identifier", "label_exact"),
                 "UI selector kind must use an exact surface ID, command identifier or label.")
        _require(selector_value, "Exact UI selector value is required.")
        candidates = [
            item for item in surfaces
            if _text(item.get(selector_kind)) == selector_value
        ]
        _require(len(candidates) == 1,
                 f"Exact UI selector {selector_kind}={selector_value!r} resolved to {len(candidates)} controls.")
        surface = candidates[0]
        surface_id = _text(surface.get("surface_id")) or (
            host_id + ":" + _text(surface.get("panel_path")) + ":" + selector_kind + ":" + selector_value
        )
        _require(surface_id not in used_surface_ids,
                 f"UI surface {surface_id!r} was bound more than once.")
        _require(surface.get("visible") is True and surface.get("enabled") is True,
                 f"UI surface {surface_id!r} was not visible and enabled in the live application.")
        tool_id = _text(binding.get("native_tool_id"))
        schema_version = _text(binding.get("tool_schema_version"))
        key = (tool_id, schema_version)
        _require(key in tool_index,
                 f"UI surface {surface_id!r} maps to a tool that was not discovered live: {key}.")
        schema_hash = _sha256(dict(tool_index[key]["schema"]))
        matched.append({
            "surface_id": surface_id,
            "surface_type": _text(surface.get("surface_type")),
            "label": _text(surface.get("label")),
            "panel_path": _text(surface.get("panel_path")),
            "native_command_identifier": _text(surface.get("native_command_identifier")),
            "native_tool_id": tool_id,
            "tool_schema_version": schema_version,
            "input_schema_sha256": schema_hash,
            "visible": True,
            "enabled": True,
        })
        used_surface_ids.add(surface_id)

    _require(matched, "At least one explicit live UI surface-to-native-tool binding is required.")
    catalogue = {
        "schema_version": "nextai.native-ui-action-surface.v1",
        "host_id": host_id,
        "application_version": application_version,
        "captured_at_utc": captured_at,
        "source_capture_status": available or "captured",
        "source_catalogue_sha256": _text(raw_capture.get("catalogue_sha256")),
        "read_only": True,
        "actions_invoked": False,
        "discovery_source": {
            "live_runtime": True,
            "method": _text(raw_capture.get("discovery_source")) or host_id + " live UI/command discovery",
            "raw_capture_sha256": _sha256(dict(raw_capture)),
            "explicit_binding_count": len(matched),
        },
        "surface_items": matched,
    }
    catalogue["catalogue_sha256"] = _sha256(catalogue)
    return catalogue