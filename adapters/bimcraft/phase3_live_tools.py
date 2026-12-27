"""Create strict Phase 3 tool bindings from a live BIMCraft MCP session.

Only native commands returned by the active project's list_commands catalogue
and carrying an explicit, typed parameter schema are executable training tools.
The MCP script tool is used internally by execute_atomic; arbitrary script text
is never exposed to the model.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Mapping, Sequence


class BIMCraftPhase3ManifestError(ValueError):
    """Raised when live BIMCraft command/tool schemas cannot be trusted."""


FORBIDDEN_NATIVE_COMMANDS = {
    "new_model", "open", "save", "undo", "redo", "script",
    "pyaddin_save", "pyaddin_run", "pyaddin_button",
}
FORBIDDEN_COMMAND_PARTS = ("python", "shell", "script", "macro", "eval", "exec")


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


def _command_records(value: Any) -> list[dict[str, Any]]:
    """Extract unique native command records while preserving their live metadata."""
    found: dict[str, dict[str, Any]] = {}

    def visit(item: Any) -> None:
        if isinstance(item, Mapping):
            command_id = item.get("id")
            if isinstance(command_id, str) and command_id.strip() and any(
                key in item for key in ("params", "parameters", "params_doc", "label", "description")
            ):
                command_id = command_id.strip()
                prior = found.get(command_id)
                current = dict(item)
                if prior is not None and prior != current:
                    raise BIMCraftPhase3ManifestError(
                        f"Live BIMCraft command {command_id!r} has conflicting catalogue definitions."
                    )
                found[command_id] = current
            for child in item.values():
                visit(child)
        elif isinstance(item, list):
            for child in item:
                visit(child)

    visit(value)
    return [found[key] for key in sorted(found)]


def _normalise_type(value: Any) -> str | None:
    raw = str(value or "").strip().casefold()
    mapping = {
        "str": "string", "string": "string", "text": "string", "path": "string",
        "bool": "boolean", "boolean": "boolean",
        "int": "integer", "integer": "integer",
        "float": "number", "double": "number", "number": "number",
        "object": "object", "json": "object", "map": "object",
        "array": "array", "list": "array",
    }
    return mapping.get(raw)


def _schema_is_fully_typed(schema: Any) -> bool:
    """Require a concrete type at every parameter leaf; do not infer from prose."""
    if not isinstance(schema, Mapping):
        return False
    kind = schema.get("type")
    if kind == "object":
        properties = schema.get("properties")
        if not isinstance(properties, Mapping):
            return False
        return all(_schema_is_fully_typed(item) for item in properties.values())
    if kind == "array":
        return _schema_is_fully_typed(schema.get("items"))
    return kind in {"string", "boolean", "integer", "number"}


def _parameter_schema(command: Mapping[str, Any]) -> dict[str, Any] | None:
    """Return a trusted object schema only when the live command describes types."""
    for key in ("inputSchema", "input_schema", "schema", "parameters"):
        candidate = command.get(key)
        if isinstance(candidate, Mapping) and candidate.get("type") == "object":
            return dict(candidate) if _schema_is_fully_typed(candidate) else None

    params = command.get("params")
    if isinstance(params, Mapping) and params.get("type") == "object":
        return dict(params) if _schema_is_fully_typed(params) else None

    properties: dict[str, Any] = {}
    required: list[str] = []
    if isinstance(params, list):
        for entry in params:
            if not isinstance(entry, Mapping):
                return None
            name = str(entry.get("name") or entry.get("id") or "").strip()
            kind = _normalise_type(entry.get("type") or entry.get("value_type"))
            if not name or not kind or name in properties:
                return None
            prop: dict[str, Any] = {"type": kind}
            if kind == "array":
                item_definition = entry.get("items") or entry.get("item_type")
                if isinstance(item_definition, str):
                    item_type = _normalise_type(item_definition)
                    if item_type:
                        prop["items"] = {"type": item_type}
                elif isinstance(item_definition, Mapping):
                    prop["items"] = dict(item_definition)
                if not _schema_is_fully_typed(prop.get("items")):
                    return None
            elif kind == "object":
                object_schema = entry.get("schema")
                if isinstance(object_schema, Mapping) and object_schema.get("type") == "object":
                    prop = dict(object_schema)
                else:
                    return None
            description = entry.get("description") or entry.get("doc")
            if isinstance(description, str) and description.strip():
                prop["description"] = description.strip()[:500]
            if "enum" in entry and isinstance(entry["enum"], list):
                prop["enum"] = list(entry["enum"])
            if "default" not in entry and entry.get("required", True) is True:
                required.append(name)
            properties[name] = prop
        return {
            "type": "object",
            "properties": properties,
            "required": required,
            "additionalProperties": False,
        }

    # An explicitly empty parameter list is evidence for a no-argument command.
    if params == []:
        return {"type": "object", "properties": {}, "required": [], "additionalProperties": False}
    return None


def _safe_tool_suffix(command_id: str) -> str:
    suffix = re.sub(r"[^a-zA-Z0-9]+", "_", command_id).strip("_").lower()
    _require(suffix, f"BIMCraft command {command_id!r} cannot form a stable tool ID.")
    return suffix[:100]


def build_bimcraft_phase3_session_manifest(
    *,
    live_surface: Mapping[str, Any],
    privacy_review: Mapping[str, Any],
    expected_process_names: Sequence[str] = ("BIMCraft.exe", "bimcraft.exe"),
) -> dict[str, Any]:
    """Map one live BIMCraft project's command catalogue to typed Phase 3 tools."""
    _require(live_surface.get("host_id") == "bimcraft",
             "The source surface is not from BIMCraft.")
    _require(live_surface.get("read_only") is True and live_surface.get("actions_invoked") is False,
             "BIMCraft discovery must be read-only.")
    discovery = live_surface.get("discovery_source") or {}
    _require(isinstance(discovery, Mapping) and
             discovery.get("read_only") is True and
             discovery.get("actions_invoked") is False,
             "BIMCraft discovery must explicitly identify the live read-only MCP source.")
    server = live_surface.get("server") or {}
    server_version = str(server.get("version") or server.get("server_version") or "").strip()
    protocol_version = str(live_surface.get("protocol_version") or "").strip()
    _require(server_version and protocol_version,
             "The actual BIMCraft MCP serverInfo version and negotiated protocol are required.")

    tools = live_surface.get("mcp_tools")
    _require(isinstance(tools, list) and tools,
             "BIMCraft live MCP tools/list result is missing.")
    mcp_tool_map = {
        str(item.get("name") or ""): item
        for item in tools if isinstance(item, Mapping)
    }
    _require("script" in mcp_tool_map,
             "The active BIMCraft MCP server does not advertise the approved atomic execution tool.")
    script_schema = mcp_tool_map["script"].get("input_schema")
    _require(isinstance(script_schema, Mapping) and script_schema,
             "The live BIMCraft script tool inputSchema is missing.")
    command_catalogue = live_surface.get("native_command_catalog")
    _require(command_catalogue is not None,
             "BIMCraft list_commands did not return a native command catalogue.")
    command_records = _command_records(command_catalogue)
    _require(command_records, "The live BIMCraft list_commands catalogue has no structured native commands.")
    command_catalogue_sha256 = _sha256(command_catalogue)

    blocked = set(str(item).casefold() for item in FORBIDDEN_NATIVE_COMMANDS)
    blocked_parts = tuple(item.casefold() for item in FORBIDDEN_COMMAND_PARTS)
    schema_version = f"bimcraft-{server_version}-mcp-{protocol_version}-{command_catalogue_sha256[:12]}"
    available_tools: list[dict[str, Any]] = []
    surface_bindings: list[dict[str, Any]] = []
    rejected: list[dict[str, str]] = []
    seen_tool_ids: set[str] = set()

    for command in command_records:
        command_id = str(command.get("id") or "")
        folded = command_id.casefold()
        if folded in blocked or any(part in folded for part in blocked_parts):
            rejected.append({"command_id": command_id, "reason": "project lifecycle, scripting or code-execution command"})
            continue
        schema = _parameter_schema(command)
        if schema is None:
            rejected.append({"command_id": command_id, "reason": "no trustworthy typed native parameter schema in live list_commands"})
            continue
        tool_id = "bimcraft.command." + _safe_tool_suffix(command_id)
        _require(tool_id not in seen_tool_ids,
                 f"Two live BIMCraft commands normalize to the same tool ID: {tool_id}")
        seen_tool_ids.add(tool_id)
        schema_sha256 = _sha256(schema)
        available_tools.append({
            "host": "bimcraft",
            "tool_id": tool_id,
            "schema_version": schema_version,
            "schema": schema,
            "schema_sha256": schema_sha256,
            "read_only": False,
            "native_command_identifier": command_id,
            "executor": "BIMCraftMCPClient.execute_phase3_native_tool",
            "mcp_mutation_tool": "script",
        })
        label = str(command.get("label") or command.get("title") or command_id).strip()
        surface_bindings.append({
            "surface_id": "bimcraft.command." + _safe_tool_suffix(command_id),
            "surface_type": "mcp_command",
            "label": label,
            "panel_path": ["BIMCraft", "Live native command catalogue"],
            "native_command_identifier": command_id,
            "native_tool_id": tool_id,
            "tool_schema_version": schema_version,
            "input_schema_sha256": schema_sha256,
            "visible": True,
            "enabled": True,
        })

    _require(available_tools,
             "BIMCraft exposed no native commands with explicit typed parameters; do not infer parameter types from prose docs.")
    _require(isinstance(privacy_review, Mapping),
             "An explicit BIMCraft workspace privacy review is required.")
    _require(privacy_review.get("contains_personal_data") is False or
             privacy_review.get("redaction_status") == "complete",
             "BIMCraft project/window data must be absent of personal data or completely redacted.")
    _require(privacy_review.get("permission_status") == "granted",
             "Permission to use the active BIMCraft workspace for internal Phase 3 capture has not been granted.")
    _require(str(privacy_review.get("license") or "").strip(),
             "The BIMCraft workspace source/permission description is required.")

    # The native command catalogue is the MCP command surface. Preserve the
    # separately advertised script tool schema for audit and connector validation.
    return {
        "host_id": "bimcraft",
        "application_version": server_version,
        "expected_process_names": list(expected_process_names),
        "available_tools": available_tools,
        "surface_bindings": surface_bindings,
        "visual_source": {
            "source_type": "native_application_session",
            "terms_reviewed": True,
            "permission_status": "granted",
            "license": str(privacy_review["license"]),
            "source_uri": str(live_surface.get("project_uri") or ""),
        },
        "privacy": dict(privacy_review),
        "protocol_version": protocol_version,
        "script_mcp_schema_sha256": _sha256(script_schema),
        "native_command_catalogue_sha256": command_catalogue_sha256,
        "captured_command_count": len(command_records),
        "admitted_command_count": len(available_tools),
        "rejected_commands": rejected,
        "read_only_discovery": True,
        "actions_invoked": False,
    }
