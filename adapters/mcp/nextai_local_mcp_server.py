#!/usr/bin/env python3
"""Local-only NextAI MCP server for the four native CAD/BIM hosts.

Transport: MCP stdio (newline-delimited JSON-RPC). No HTTP listener, cloud
service, API key, telemetry or network request is created by this server.

Write path: request_native_action validates the exact active host/tool/schema
and writes a local proposal. NextAI Desktop must display a Windows approval
dialog before that proposal is converted into the existing native action queue.
This server never executes CAD/BIM commands itself.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import uuid
from typing import Any, Mapping


SUPPORTED_HOSTS = ("autocad", "revit", "freecad", "bimcraft")
SUPPORTED_PROTOCOL_VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26")
SERVER_NAME = "nextai-local-workspace"
SERVER_VERSION = "0.1.0"
MAX_LINE_BYTES = 1_000_000
MAX_ARGUMENT_BYTES = 64 * 1024

UNIVERSAL_HOST = Path(__file__).resolve().parents[1] / "universal-host"
if str(UNIVERSAL_HOST) not in sys.path:
    sys.path.insert(0, str(UNIVERSAL_HOST))

try:
    import host_handoff
    from nextai_host_core import _schema_error
except ImportError as exc:  # Fail closed instead of advertising an empty fake tool server.
    raise RuntimeError(
        "NextAI local MCP cannot load the shared native host handoff contracts: " + str(exc)
    ) from exc


def _nextai_local_root() -> Path:
    return host_handoff.root_dir().parent


def _mcp_root() -> Path:
    return _nextai_local_root() / "mcp"


def _canonical_sha256(value: Any) -> str:
    encoded = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _json_result(value: Any, *, is_error: bool = False) -> dict[str, Any]:
    text_value = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)
    return {
        "content": [{"type": "text", "text": text_value}],
        "structuredContent": value,
        "isError": is_error,
    }


def _tool_definitions() -> list[dict[str, Any]]:
    host_enum = list(SUPPORTED_HOSTS)
    return [
        {
            "name": "nextai.workspace_status",
            "title": "Inspect NextAI workspace",
            "description": (
                "Read the local connection status for AutoCAD, Revit, FreeCAD and BIMCraft. "
                "Returns only hosts with a recent native connector heartbeat."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            },
            "annotations": {
                "readOnlyHint": True,
                "destructiveHint": False,
                "idempotentHint": True,
                "openWorldHint": False,
            },
        },
        {
            "name": "nextai.list_native_tools",
            "title": "List live native CAD/BIM tools",
            "description": (
                "Return the exact typed tool IDs, input schemas and SHA-256 hashes advertised "
                "by a currently connected native host. It does not infer tools from toolbar labels."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "host": {"type": "string", "enum": host_enum},
                },
                "required": ["host"],
                "additionalProperties": False,
            },
            "annotations": {
                "readOnlyHint": True,
                "destructiveHint": False,
                "idempotentHint": True,
                "openWorldHint": False,
            },
        },
        {
            "name": "nextai.request_native_action",
            "title": "Request a native CAD/BIM action for local approval",
            "description": (
                "Propose one action using an exact live native tool ID, schema hash and argument object. "
                "The proposal is written to the local Windows approval queue. NextAI Desktop must show "
                "the operation to the user and receive an explicit Yes before it enters the host action "
                "queue. This tool does not itself edit the drawing or model."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "host": {"type": "string", "enum": host_enum},
                    "tool_id": {"type": "string", "minLength": 1, "maxLength": 240},
                    "schema_hash": {
                        "type": "string",
                        "pattern": "^[a-fA-F0-9]{64}$",
                    },
                    "arguments": {"type": "object"},
                    "action_summary": {"type": "string", "minLength": 1, "maxLength": 800},
                },
                "required": ["host", "tool_id", "schema_hash", "arguments", "action_summary"],
                "additionalProperties": False,
            },
            "annotations": {
                "readOnlyHint": False,
                "destructiveHint": False,
                "idempotentHint": False,
                "openWorldHint": False,
            },
        },
        {
            "name": "nextai.action_status",
            "title": "Check a proposed native action",
            "description": (
                "Check whether a proposal is waiting for local approval, rejected, queued to a native "
                "host, or completed with a native execution receipt."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "request_id": {
                        "type": "string",
                        "pattern": "^[a-fA-F0-9]{32}$",
                    },
                },
                "required": ["request_id"],
                "additionalProperties": False,
            },
            "annotations": {
                "readOnlyHint": True,
                "destructiveHint": False,
                "idempotentHint": True,
                "openWorldHint": False,
            },
        },
        {
            "name": "nextai.recent_native_receipts",
            "title": "Read recent native execution receipts",
            "description": (
                "Read a bounded list of recent receipts produced by the connected native host adapters. "
                "A queued proposal is not a native execution receipt."
            ),
            "inputSchema": {
                "type": "object",
                "properties": {
                    "host": {"type": "string", "enum": host_enum},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 20},
                },
                "required": ["host"],
                "additionalProperties": False,
            },
            "annotations": {
                "readOnlyHint": True,
                "destructiveHint": False,
                "idempotentHint": True,
                "openWorldHint": False,
            },
        },
    ]


def _read_native_receipt(native_request_id: str) -> dict[str, Any] | None:
    if not isinstance(native_request_id, str) or len(native_request_id) != 32:
        return None
    return host_handoff.read_native_action_result(native_request_id)


def _workspace_status() -> dict[str, Any]:
    hosts: list[dict[str, Any]] = []
    for host in SUPPORTED_HOSTS:
        status = host_handoff.connector_status(host, max_age_seconds=30)
        if status is None:
            hosts.append({
                "host_id": host,
                "connected": False,
                "status": "offline_or_stale",
            })
            continue
        tools = status.get("available_native_tools")
        tools = tools if isinstance(tools, list) else []
        hosts.append({
            "host_id": host,
            "connected": True,
            "product_name": status.get("product_name", host),
            "application_version": status.get("application_version", ""),
            "document_id": status.get("document_id", ""),
            "session_id": status.get("session_id", ""),
            "tool_count": len(tools),
            "last_seen_utc": status.get("last_seen_utc", ""),
        })
    return {
        "workspace": "NextAI local Windows workspace",
        "transport": "stdio",
        "cloud_dependency": False,
        "hosts": hosts,
        "note": (
            "The MCP process is local. Native geometry is changed only by the selected host adapter "
            "after the Windows user approves a proposal in NextAI Desktop."
        ),
    }


def _list_native_tools(host: str) -> dict[str, Any]:
    if host not in SUPPORTED_HOSTS:
        raise ValueError("Unsupported host.")
    status = host_handoff.connector_status(host, max_age_seconds=30)
    if status is None:
        return {
            "host_id": host,
            "connected": False,
            "status": "offline_or_stale",
            "tools": [],
        }
    raw_tools = status.get("available_native_tools")
    raw_tools = raw_tools if isinstance(raw_tools, list) else []
    tools: list[dict[str, Any]] = []
    for item in raw_tools:
        if not isinstance(item, Mapping):
            continue
        tool_id = str(item.get("tool_id") or "")
        schema = item.get("schema")
        schema_hash = str(item.get("schema_sha256") or "")
        if (
            not tool_id.startswith(host + ".")
            or not isinstance(schema, Mapping)
            or len(schema_hash) != 64
            or _canonical_sha256(schema) != schema_hash.lower()
        ):
            continue
        tools.append({
            "tool_id": tool_id,
            "description": str(item.get("description") or ""),
            "schema_version": str(item.get("schema_version") or ""),
            "schema_sha256": schema_hash,
            "read_only": item.get("read_only") is True,
            "schema": dict(schema),
        })
    return {
        "host_id": host,
        "connected": True,
        "product_name": status.get("product_name", host),
        "application_version": status.get("application_version", ""),
        "document_id": status.get("document_id", ""),
        "session_id": status.get("session_id", ""),
        "tool_count": len(tools),
        "tools": tools,
    }


def _atomic_write_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    payload = json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)
    with temp_path.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        temp_path.replace(path)
    except Exception:
        try:
            temp_path.unlink(missing_ok=True)
        except Exception:
            pass
        raise


def _request_native_action(arguments: Mapping[str, Any]) -> dict[str, Any]:
    host = str(arguments.get("host") or "").strip().lower()
    if host not in SUPPORTED_HOSTS:
        raise ValueError("host must be one of AutoCAD, Revit, FreeCAD or BIMCraft.")

    tool_id = str(arguments.get("tool_id") or "").strip()
    schema_hash = str(arguments.get("schema_hash") or "").strip().lower()
    action_summary = str(arguments.get("action_summary") or "").strip()
    action_args = arguments.get("arguments")

    if not tool_id.startswith(host + "."):
        raise ValueError("The tool_id must be namespaced for the selected host.")
    if len(schema_hash) != 64 or any(char not in "0123456789abcdef" for char in schema_hash):
        raise ValueError("schema_hash must be a 64-character SHA-256.")
    if not isinstance(action_args, Mapping):
        raise ValueError("arguments must be a JSON object.")
    if len(action_summary) < 1 or len(action_summary) > 800:
        raise ValueError("action_summary must contain between 1 and 800 characters.")
    if len(json.dumps(action_args, ensure_ascii=False).encode("utf-8")) > MAX_ARGUMENT_BYTES:
        raise ValueError("Native action arguments exceed the 64 KB limit.")

    status = host_handoff.connector_status(host, max_age_seconds=30)
    if status is None:
        raise RuntimeError("The selected native host is offline or its connector heartbeat is stale.")

    tool_list = status.get("available_native_tools")
    if not isinstance(tool_list, list):
        raise RuntimeError("The selected native host has not published its live tool registry.")

    selected: Mapping[str, Any] | None = None
    for tool in tool_list:
        if isinstance(tool, Mapping) and tool.get("tool_id") == tool_id:
            selected = tool
            break
    if selected is None or selected.get("host") != host:
        raise RuntimeError("The exact native tool is not advertised by the selected live host.")

    schema = selected.get("schema")
    if not isinstance(schema, Mapping):
        raise RuntimeError("The live native tool has no JSON input schema.")
    actual_hash = _canonical_sha256(schema)
    if actual_hash != schema_hash or str(selected.get("schema_sha256") or "").lower() != actual_hash:
        raise RuntimeError("The live native tool schema hash does not match. Refresh capabilities and plan again.")

    validation_error = _schema_error(dict(action_args), schema)
    if validation_error:
        raise ValueError("Native action arguments failed live schema validation: " + validation_error)

    request_id = uuid.uuid4().hex
    request = {
        "schema_version": "nextai.mcp-action-proposal.v1",
        "request_id": request_id,
        "host_id": host,
        "application_version": str(status.get("application_version") or ""),
        "document_id": str(status.get("document_id") or ""),
        "session_id": str(status.get("session_id") or ""),
        "tool_id": tool_id,
        "schema_hash": actual_hash,
        "arguments": dict(action_args),
        "action_summary": action_summary,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "state": "awaiting_local_approval",
        "approval_boundary": "NextAI Desktop Windows approval dialog",
    }
    pending = _mcp_root() / "pending" / (request_id + ".json")
    _atomic_write_json(pending, request)
    return {
        "request_id": request_id,
        "status": "awaiting_local_approval",
        "host_id": host,
        "tool_id": tool_id,
        "message": (
            "Proposal saved locally. No native action has been queued or executed. "
            "NextAI Desktop must display the proposal and the Windows user must approve it."
        ),
    }


def _action_status(request_id: str) -> dict[str, Any]:
    if len(request_id) != 32 or any(char not in "0123456789abcdef" for char in request_id.lower()):
        raise ValueError("request_id must be a 32-character hexadecimal identifier.")
    request_id = request_id.lower()
    results = _mcp_root() / "results"
    result_path = results / (request_id + ".json")
    if result_path.is_file():
        proposal_result = json.loads(result_path.read_text(encoding="utf-8"))
        native_request_id = str(proposal_result.get("native_request_id") or "")
        if native_request_id:
            receipt = _read_native_receipt(native_request_id)
            if receipt is not None:
                return {
                    "request_id": request_id,
                    "status": "native_receipt_available",
                    "proposal_result": proposal_result,
                    "native_receipt": receipt,
                }
            return {
                "request_id": request_id,
                "status": "queued_or_processing_in_native_host",
                "proposal_result": proposal_result,
                "native_request_id": native_request_id,
            }
        return {"request_id": request_id, **proposal_result}

    for folder, status in (
        (_mcp_root() / "pending", "awaiting_local_approval"),
        (_mcp_root() / "processing", "approval_dialog_open"),
    ):
        if (folder / (request_id + ".json")).is_file():
            return {"request_id": request_id, "status": status}
    return {"request_id": request_id, "status": "not_found_or_expired"}


def _recent_native_receipts(host: str, limit: int) -> dict[str, Any]:
    if host not in SUPPORTED_HOSTS:
        raise ValueError("Unsupported host.")
    if not 1 <= limit <= 20:
        raise ValueError("limit must be between 1 and 20.")
    results = host_handoff.root_dir() / "native-actions" / "results"
    receipts: list[dict[str, Any]] = []
    if results.is_dir():
        paths = sorted(results.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)
        for path in paths:
            if len(receipts) >= limit:
                break
            try:
                value = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            request = value.get("request", {}) if isinstance(value, dict) else {}
            result = value.get("result", {}) if isinstance(value, dict) else {}
            if request.get("host_id") == host or result.get("host_id") == host:
                receipts.append(value)
    return {"host_id": host, "count": len(receipts), "receipts": receipts}


def call_tool(name: str, arguments: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(arguments, Mapping):
        raise ValueError("Tool arguments must be a JSON object.")
    if name == "nextai.workspace_status":
        return _workspace_status()
    if name == "nextai.list_native_tools":
        return _list_native_tools(str(arguments.get("host") or "").strip().lower())
    if name == "nextai.request_native_action":
        return _request_native_action(arguments)
    if name == "nextai.action_status":
        return _action_status(str(arguments.get("request_id") or ""))
    if name == "nextai.recent_native_receipts":
        return _recent_native_receipts(
            str(arguments.get("host") or "").strip().lower(),
            int(arguments.get("limit", 10)),
        )
    raise KeyError("Unknown NextAI MCP tool: " + name)


def _handle_message(message: Any) -> dict[str, Any] | None:
    if not isinstance(message, Mapping):
        return {
            "jsonrpc": "2.0", "id": None,
            "error": {"code": -32600, "message": "Invalid JSON-RPC message."},
        }
    method = message.get("method")
    request_id = message.get("id")
    params = message.get("params") if isinstance(message.get("params"), Mapping) else {}

    # Notifications have no response.
    if method == "notifications/initialized":
        return None

    if method == "initialize":
        requested = str(params.get("protocolVersion") or SUPPORTED_PROTOCOL_VERSIONS[0])
        protocol = requested if requested in SUPPORTED_PROTOCOL_VERSIONS else SUPPORTED_PROTOCOL_VERSIONS[0]
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "protocolVersion": protocol,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                "instructions": (
                    "NextAI is a local-first Windows CAD/BIM operator. Use live host tools only. "
                    "Native writes require explicit approval in the local NextAI Desktop application."
                ),
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": request_id, "result": {}}

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {"tools": _tool_definitions()},
        }

    if method == "tools/call":
        tool_name = str(params.get("name") or "")
        arguments = params.get("arguments") or {}
        try:
            value = call_tool(tool_name, arguments)
            return {"jsonrpc": "2.0", "id": request_id, "result": _json_result(value)}
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": _json_result(
                    {"error": exc.__class__.__name__, "message": str(exc)},
                    is_error=True,
                ),
            }

    if isinstance(method, str) and method.startswith("notifications/"):
        return None

    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": -32601, "message": "Method not found: " + str(method)},
    }


def serve_stdio() -> None:
    """Run one JSON-RPC message per line. stdout is reserved for MCP messages."""
    for raw in sys.stdin.buffer:
        if len(raw) > MAX_LINE_BYTES:
            response = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "MCP request exceeds the 1 MB message limit."},
            }
            sys.stdout.write(json.dumps(response, separators=(",", ":"), ensure_ascii=False) + "\n")
            sys.stdout.flush()
            continue
        try:
            message = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            response = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "Parse error."},
            }
        else:
            response = _handle_message(message)
        if response is not None:
            sys.stdout.write(json.dumps(response, separators=(",", ":"), ensure_ascii=False, allow_nan=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    try:
        serve_stdio()
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        # MCP stdout must remain machine-readable; diagnostics go to stderr only.
        sys.stderr.write("NextAI local MCP stopped: " + str(exc) + "\n")
        raise
