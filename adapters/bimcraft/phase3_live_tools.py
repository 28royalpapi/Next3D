"""Build a Phase 3 BIMCraft manifest from the live desktop/MCP session.

BIMCraft exposes menu-panel controls in its desktop UI and native commands
through its local MCP bridge. This module joins the exact visible control
identity to the live execute input schema and the matching command ID
returned by list_commands. It does not invoke commands or modify a project.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
from typing import Any, Mapping, Sequence

_UNIVERSAL_HOST = Path(__file__).resolve().parents[1] / "universal-host"
if str(_UNIVERSAL_HOST) not in sys.path:
    sys.path.insert(0, str(_UNIVERSAL_HOST))

from host_version_support import HostVersionError, resolve_bimcraft  # noqa: E402


class BIMCraftPhase3ManifestError(ValueError):
    """The live BIMCraft UI/MCP surface cannot be mapped safely."""


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")


def _sha256(value: Any) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise BIMCraftPhase3ManifestError(message)


def _command_index(command_catalogue: Sequence[Mapping[str, Any]]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for index, value in enumerate(command_catalogue):
        _require(isinstance(value, Mapping),
                 f"BIMCraft native command {index} is not an object.")
        command_id = str(value.get("id") or "").strip()
        label = str(value.get("label") or "").strip()
        menu = str(value.get("menu") or "").strip()
        params = str(value.get("params") or "").strip()
        _require(command_id and label and params,
                 f"BIMCraft native command {index} is missing its ID, label or parameter contract.")
        _require(command_id not in result,
                 f"Duplicate BIMCraft native command identifier: {command_id}.")
        result[command_id] = dict(value)
    return result


def build_bimcraft_phase3_session_manifest(
    *,
    server_version: str,
    protocol_version: str,
    mcp_tools: Sequence[Mapping[str, Any]],
    command_catalogue: Sequence[Mapping[str, Any]],
    visible_controls: Sequence[Mapping[str, Any]],
    visual_source: Mapping[str, Any],
    capture_bounds: Mapping[str, int],
) -> dict[str, Any]:
    """Bind observed BIMCraft panel items to live MCP tools and command IDs.

    visible_controls must be captured from the current application window and
    provide a screenshot-relative rectangle for every clickable item. The
    command ID and label must exactly match the live list_commands response.
    Only MCP schemas returned by the active tools/list response are admitted.
    """
    tool_index: dict[str, dict[str, Any]] = {}
    for value in mcp_tools:
        _require(isinstance(value, Mapping), "BIMCraft MCP tool entry is not an object.")
        name = str(value.get("name") or "").strip()
        schema = value.get("inputSchema")
        _require(name and isinstance(schema, Mapping),
                 "Every BIMCraft MCP tool must publish its inputSchema.")
        _require(name not in tool_index, f"Duplicate BIMCraft MCP tool: {name}.")
        tool_index[name] = dict(value)

    try:
        compatibility = resolve_bimcraft(
            str(server_version),
            str(protocol_version),
            list(tool_index),
        )
    except HostVersionError as exc:
        raise BIMCraftPhase3ManifestError(
            f"Unsupported live BIMCraft release or MCP capability set: {exc}"
        ) from exc

    execute = tool_index.get("execute")
    _require(execute is not None,
             "The live BIMCraft MCP session does not expose the native execute tool.")
    execute_schema = dict(execute["inputSchema"])
    properties = execute_schema.get("properties") or {}
    _require(
        isinstance(properties.get("command"), Mapping)
        and properties["command"].get("type") == "string"
        and isinstance(properties.get("params"), Mapping)
        and properties["params"].get("type") == "object",
        "The live BIMCraft execute schema does not match the expected command/params contract."
    )

    commands = _command_index(command_catalogue)
    _require(visible_controls, "No visible BIMCraft panel controls were supplied.")
    try:
        width = int(capture_bounds.get("width"))
        height = int(capture_bounds.get("height"))
    except (TypeError, ValueError):
        raise BIMCraftPhase3ManifestError("BIMCraft screenshot bounds are missing or invalid.")
    _require(width >= 512 and height >= 512,
             "BIMCraft screenshot bounds must be at least 512 x 512 pixels.")

    schema_version = str(protocol_version).strip()
    schema_hash = _sha256(execute_schema)
    surfaces: list[dict[str, Any]] = []
    available_tools: dict[str, dict[str, Any]] = {}

    for index, control_value in enumerate(visible_controls):
        _require(isinstance(control_value, Mapping),
                 f"Visible BIMCraft control {index} is not an object.")
        control = dict(control_value)
        command_id = str(control.get("command_id") or "").strip()
        command = commands.get(command_id)
        _require(command is not None,
                 f"Visible BIMCraft control {index} cites a command absent from live list_commands: {command_id!r}.")
        label = str(control.get("label") or "").strip()
        _require(label == command["label"],
                 f"Visible BIMCraft control {command_id!r} label differs from the live native command catalogue.")
        _require(control.get("visible") is True and control.get("enabled") is True,
                 f"BIMCraft control {command_id!r} is hidden or disabled.")
        _require(control.get("control_fully_visible") is True,
                 f"BIMCraft control {command_id!r} is clipped or only partially visible.")

        rect = control.get("screen_rect")
        _require(isinstance(rect, Mapping),
                 f"BIMCraft control {command_id!r} is missing its screenshot-relative rectangle.")
        try:
            x, y = int(rect.get("x")), int(rect.get("y"))
            rect_width, rect_height = int(rect.get("width")), int(rect.get("height"))
        except (TypeError, ValueError):
            raise BIMCraftPhase3ManifestError(
                f"BIMCraft control {command_id!r} has an invalid screen rectangle."
            )
        _require(
            x >= 0 and y >= 0 and rect_width > 0 and rect_height > 0
            and x + rect_width <= width and y + rect_height <= height,
            f"BIMCraft control {command_id!r} falls outside the captured application window."
        )

        menu_path = [part.strip() for part in str(command.get("menu") or "Tools").split(">") if part.strip()]
        _require(menu_path, f"BIMCraft command {command_id!r} has no usable menu path.")
        surface_id = "bimcraft:" + ":".join(menu_path) + ":" + command_id
        _require(surface_id not in {item["surface_id"] for item in surfaces},
                 f"Duplicate BIMCraft visible surface: {surface_id}.")
        surfaces.append({
            "surface_id": surface_id,
            "surface_type": "menu_item",
            "label": label,
            "panel_path": ["Tools", *menu_path],
            "native_command_identifier": command_id,
            "native_tool_id": "bimcraft.execute",
            "tool_schema_version": schema_version,
            "input_schema_sha256": schema_hash,
            "screen_rect": {
                "x": x, "y": y, "width": rect_width, "height": rect_height,
            },
            "coordinate_space": "active_window_capture",
            "native_command_parameter_contract": str(command["params"]),
            "locator": {
                "name": label,
                "control_type": str(control.get("control_type") or "Button"),
                "screen_rect": {
                    "x": x, "y": y, "width": rect_width, "height": rect_height,
                },
            },
        })
        available_tools["bimcraft.execute"] = {
            "host": "bimcraft",
            "tool_id": "bimcraft.execute",
            "schema_version": schema_version,
            "schema": execute_schema,
            "read_only": False,
            "registry_name": "execute",
        }

    _require(visual_source.get("source_type") == "native_application_session",
             "BIMCraft screenshot source must be a native application session.")
    _require(visual_source.get("terms_reviewed") is True
             and visual_source.get("permission_status") == "granted"
             and str(visual_source.get("license") or "").strip(),
             "BIMCraft screenshot permission and license metadata must be recorded.")

    return {
        "host_id": "bimcraft",
        "application_version": str(server_version),
        "mcp_protocol_version": str(protocol_version),
        "compatibility": compatibility.to_dict(),
        "available_tools": list(available_tools.values()),
        "surface_bindings": surfaces,
        "visual_source": dict(visual_source),
        "read_only": True,
        "actions_invoked": False,
    }
