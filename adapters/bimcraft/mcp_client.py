"""NextAI connector for BIMCraft's documented loopback MCP bridge.

This connects through the official BIMCraft CLI to the already-open desktop project.
It never opens or replaces that project. Writes are restricted to command IDs found in
BIMCraft's live command catalogue, are dry-run first, and require explicit approval.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import threading
import time
import uuid
from typing import Any, Mapping
import sys

_UNIVERSAL_HOST = Path(__file__).resolve().parents[1] / "universal-host"
if str(_UNIVERSAL_HOST) not in sys.path:
    sys.path.insert(0, str(_UNIVERSAL_HOST))
from host_version_support import HostVersionError, resolve_bimcraft
from nextai_host_core import _schema_error
from phase3_live_tools import build_bimcraft_phase3_session_manifest


class BIMCraftMCPError(RuntimeError):
    """The BIMCraft MCP connection or a validated operation failed."""


READ_ONLY_TOOLS = {"desktop_context", "inspect_model", "list_commands", "query_elements", "schedule", "render"}
MUTATING_TOOLS = {"execute", "script", "save"}
FORBIDDEN_COMMANDS = {"new_model", "open", "save", "undo", "redo", "script", "pyaddin_save", "pyaddin_run", "pyaddin_button"}
MCP_PROTOCOL_VERSION = "2025-06-18"


def _structured_content(result: Mapping[str, Any]) -> Any:
    if result.get("isError") is True:
        raise BIMCraftMCPError(f"BIMCraft MCP tool failed: {result!r}")
    if "structuredContent" in result:
        return result["structuredContent"]
    content = result.get("content")
    if isinstance(content, list):
        texts = [item.get("text", "") for item in content if isinstance(item, dict) and item.get("type") == "text"]
        if len(texts) == 1:
            try:
                return json.loads(texts[0])
            except json.JSONDecodeError:
                return texts[0]
        if texts:
            return texts
    return result


def _command_ids(value: Any) -> set[str]:
    """Extract only records that look like entries in list_commands' command catalogue."""
    found: set[str] = set()
    if isinstance(value, dict):
        command_id = value.get("id")
        if isinstance(command_id, str) and command_id and any(
            key in value for key in ("params", "params_doc", "parameters", "label", "shortcut", "description")
        ):
            found.add(command_id)
        for nested in value.values():
            found.update(_command_ids(nested))
    elif isinstance(value, list):
        for nested in value:
            found.update(_command_ids(nested))
    return found


def build_atomic_command_script(steps: list[Mapping[str, Any]], command_ids: set[str]) -> str:
    if not steps:
        raise BIMCraftMCPError("An atomic BIMCraft command batch cannot be empty.")
    lines: list[str] = []
    for step in steps:
        command = step.get("command")
        params = step.get("params", {})
        if not isinstance(command, str) or not command or command not in command_ids:
            raise BIMCraftMCPError(f"Command is not present in the live BIMCraft catalogue: {command!r}")
        if command in FORBIDDEN_COMMANDS:
            raise BIMCraftMCPError(f"Project lifecycle or script command is forbidden in a generated model batch: {command}")
        if not isinstance(params, Mapping):
            raise BIMCraftMCPError(f"Parameters for {command} must be a JSON object.")
        try:
            encoded = json.dumps(dict(params), ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise BIMCraftMCPError(f"Parameters for {command} are not valid JSON: {exc}") from exc
        lines.append(f"{command} {encoded}")
    return "\n".join(lines)


class BIMCraftMCPClient:
    """Minimal MCP stdio client for the user's already-open BIMCraft window."""

    def __init__(
        self,
        executable: str | Path | None = None,
        *,
        read_only: bool = False,
        timeout: float = 20.0,
        protocol_version: str = MCP_PROTOCOL_VERSION,
    ) -> None:
        candidate = str(executable or os.environ.get("BIMCRAFT_CLI", "")).strip()
        if not candidate:
            candidate = shutil.which("bimcraft-cli") or ""
        if not candidate:
            raise BIMCraftMCPError("Set BIMCRAFT_CLI to the installed bimcraft-cli executable.")
        self.executable = candidate
        self.read_only = read_only
        self.timeout = timeout
        self.protocol_version = protocol_version
        self._process: subprocess.Popen[str] | None = None
        self._lines: queue.Queue[str | None] = queue.Queue()
        self._reader: threading.Thread | None = None
        self._write_lock = threading.Lock()
        self._request_id = 0
        self._tools: dict[str, dict[str, Any]] = {}

    def start(self) -> dict[str, Any]:
        if self._process is not None:
            raise BIMCraftMCPError("BIMCraft MCP client is already started.")
        args = [self.executable, "mcp", "--connect"]
        if self.read_only:
            args.append("--read-only")
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        try:
            self._process = subprocess.Popen(
                args,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                encoding="utf-8",
                bufsize=1,
                creationflags=creationflags,
            )
        except OSError as exc:
            raise BIMCraftMCPError(f"Could not start BIMCraft's local MCP connector: {exc}") from exc
        self._reader = threading.Thread(target=self._read_stdout, name="nextai-bimcraft-mcp", daemon=True)
        self._reader.start()
        initialized = self._request("initialize", {
            "protocolVersion": self.protocol_version,
            "capabilities": {},
            "clientInfo": {"name": "NextAI", "version": "0.1.0"},
        })
        self._notify("notifications/initialized", {})
        self._tools = self._load_tools()
        server = initialized.get("serverInfo") or {}
        self.server_info = dict(server)
        server_version = str(server.get("version") or "").strip()
        negotiated_protocol = str(initialized.get("protocolVersion") or "").strip()
        if not server_version:
            self.close()
            raise BIMCraftMCPError("BIMCraft did not publish its native server version; compatibility cannot be verified.")
        try:
            self.compatibility = resolve_bimcraft(
                server_version,
                negotiated_protocol,
                list(self._tools),
            )
        except HostVersionError as exc:
            self.close()
            raise BIMCraftMCPError(f"This BIMCraft release is not compatible with the current NextAI adapter: {exc}") from exc
        return {
            "status": "connected",
            "server": server,
            "protocol_version": negotiated_protocol,
            "compatibility": self.compatibility.to_dict(),
            "read_only": self.read_only,
            "tools": sorted(self._tools),
        }

    def _read_stdout(self) -> None:
        assert self._process is not None and self._process.stdout is not None
        try:
            for line in self._process.stdout:
                self._lines.put(line.rstrip("\r\n"))
        finally:
            self._lines.put(None)

    def _send(self, payload: Mapping[str, Any]) -> None:
        if self._process is None or self._process.stdin is None or self._process.poll() is not None:
            raise BIMCraftMCPError("BIMCraft MCP process is not running.")
        raw = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        with self._write_lock:
            self._process.stdin.write(raw + "\n")
            self._process.stdin.flush()

    def _request(self, method: str, params: Mapping[str, Any]) -> dict[str, Any]:
        self._request_id += 1
        request_id = self._request_id
        self._send({"jsonrpc": "2.0", "id": request_id, "method": method, "params": dict(params)})
        deadline = time.monotonic() + self.timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise BIMCraftMCPError(f"Timed out waiting for BIMCraft MCP method {method}.")
            try:
                line = self._lines.get(timeout=remaining)
            except queue.Empty as exc:
                raise BIMCraftMCPError(f"Timed out waiting for BIMCraft MCP method {method}.") from exc
            if line is None:
                code = self._process.poll() if self._process else "closed"
                raise BIMCraftMCPError(f"BIMCraft MCP connection closed (exit={code}) during {method}.")
            try:
                message = json.loads(line)
            except json.JSONDecodeError as exc:
                raise BIMCraftMCPError("BIMCraft MCP emitted a non-JSON stdout line; refusing to continue.") from exc
            if not isinstance(message, dict):
                continue
            if message.get("id") != request_id:
                if "method" in message and "id" in message:
                    self._send({
                        "jsonrpc": "2.0",
                        "id": message["id"],
                        "error": {"code": -32601, "message": "NextAI does not expose server-side methods."},
                    })
                continue
            if "error" in message:
                raise BIMCraftMCPError(f"BIMCraft MCP {method} error: {message['error']}")
            result = message.get("result")
            if not isinstance(result, dict):
                raise BIMCraftMCPError(f"BIMCraft MCP {method} returned an invalid result.")
            return result

    def _notify(self, method: str, params: Mapping[str, Any]) -> None:
        self._send({"jsonrpc": "2.0", "method": method, "params": dict(params)})

    def _load_tools(self) -> dict[str, dict[str, Any]]:
        result = self._request("tools/list", {})
        tools = result.get("tools")
        if not isinstance(tools, list):
            raise BIMCraftMCPError("BIMCraft MCP did not publish a tools catalogue.")
        mapped = {
            item["name"]: item
            for item in tools
            if isinstance(item, dict) and isinstance(item.get("name"), str)
        }
        if not mapped:
            raise BIMCraftMCPError("BIMCraft MCP returned an empty tools catalogue.")
        return mapped

    def refresh_tools(self) -> list[dict[str, Any]]:
        self._tools = self._load_tools()
        return list(self._tools.values())

    def call_tool(
        self,
        name: str,
        arguments: Mapping[str, Any] | None = None,
        *,
        approved: bool = False,
    ) -> Any:
        if name in MUTATING_TOOLS:
            raise BIMCraftMCPError(
                "Direct mutation calls are disabled. Use execute_atomic to discover allowed commands, "
                "review a dry-run and then execute the approved atomic batch."
            )
        if name not in self._tools:
            raise BIMCraftMCPError(f"BIMCraft did not advertise MCP tool {name!r}.")
        if self.read_only and name not in READ_ONLY_TOOLS:
            raise BIMCraftMCPError("This BIMCraft MCP connection is read-only.")
        if name not in READ_ONLY_TOOLS:
            raise BIMCraftMCPError(f"MCP tool {name!r} is not in NextAI's reviewed read allow-list.")
        result = self._request("tools/call", {"name": name, "arguments": dict(arguments or {})})
        return _structured_content(result)

    def inspect_model(self) -> Any:
        return self.call_tool("inspect_model")

    def list_commands(self, filter_text: str | None = None) -> Any:
        args = {"filter": filter_text} if filter_text else {}
        return self.call_tool("list_commands", args)

    def _call_mutating_tool(self, name: str, arguments: Mapping[str, Any]) -> Any:
        if name not in self._tools or name not in MUTATING_TOOLS:
            raise BIMCraftMCPError(f"BIMCraft did not advertise reviewed mutation tool {name!r}.")
        if self.read_only:
            raise BIMCraftMCPError("This BIMCraft MCP connection is read-only.")
        result = self._request("tools/call", {"name": name, "arguments": dict(arguments)})
        return _structured_content(result)

    def desktop_context(self) -> Any:
        return self.call_tool("desktop_context")

    def capture_live_surface(self) -> dict[str, Any]:
        """Capture live MCP tools, native commands and project state without mutation."""
        if self._process is None or self._process.poll() is not None:
            raise BIMCraftMCPError("BIMCraft must be connected to its live desktop process.")
        tools = [
            {
                "name": item.get("name"),
                "description": item.get("description", ""),
                "input_schema": item.get("inputSchema", {}),
            }
            for item in self._tools.values()
        ]
        return {
            "schema_version": "1.0.0",
            "host_id": "bimcraft",
            "server": dict(getattr(self, "server_info", {}) or {}),
            "protocol_version": self.protocol_version,
            "read_only": True,
            "actions_invoked": False,
            "discovery_source": {
                "mcp_tools": "live MCP tools/list",
                "native_commands": "live BIMCraft list_commands",
                "project_state": "live BIMCraft inspect_model",
                "read_only": True,
                "actions_invoked": False,
            },
            "mcp_tools": tools,
            "native_command_catalog": self.list_commands(),
            "project_snapshot": self.inspect_model(),
        }

    def build_phase3_session_manifest(
        self,
        *,
        privacy_review: Mapping[str, Any],
        expected_process_names: tuple[str, ...] = ("BIMCraft.exe", "bimcraft.exe"),
    ) -> dict[str, Any]:
        """Build a strict Phase 3 manifest from the active live BIMCraft session."""
        live_surface = self.capture_live_surface()
        return build_bimcraft_phase3_session_manifest(
            live_surface=live_surface,
            privacy_review=privacy_review,
            expected_process_names=expected_process_names,
        )

    def execute_phase3_native_tool(
        self,
        *,
        tool_id: str,
        tool_schema_version: str,
        arguments: Mapping[str, Any],
        approved: bool,
        session_manifest: Mapping[str, Any],
        native_ui_catalogue: Mapping[str, Any],
    ) -> Any:
        """Execute one exact live BIMCraft native command via the atomic MCP path.

        A fresh list_commands/tools/list snapshot is taken immediately before
        execution. If the command catalogue, server version or typed parameter
        schema changed since the model saw it, the operation is rejected.
        """
        if not approved:
            return {
                "status": "awaiting_user_approval",
                "native_tool_id": tool_id,
                "tool_schema_version": tool_schema_version,
                "changes_made": False,
            }
        if self.read_only:
            raise BIMCraftMCPError("This BIMCraft MCP connection is read-only.")

        privacy = session_manifest.get("privacy")
        if not isinstance(privacy, Mapping):
            raise BIMCraftMCPError("The Phase 3 BIMCraft session manifest has no privacy review.")
        current = self.build_phase3_session_manifest(privacy_review=privacy)
        if current.get("application_version") != session_manifest.get("application_version") or (
            current.get("protocol_version") != session_manifest.get("protocol_version") or
            current.get("native_command_catalogue_sha256") != session_manifest.get("native_command_catalogue_sha256") or
            current.get("script_mcp_schema_sha256") != session_manifest.get("script_mcp_schema_sha256")
        ):
            raise BIMCraftMCPError("BIMCraft server or native command catalogue changed; refresh the tool list before execution.")

        entries = {
            str(item.get("tool_id") or ""): item
            for item in current.get("available_tools", [])
        }
        tool = entries.get(tool_id)
        if tool is None:
            raise BIMCraftMCPError(f"The active BIMCraft session does not expose native tool {tool_id!r}.")
        if str(tool.get("schema_version") or "") != tool_schema_version:
            raise BIMCraftMCPError("The BIMCraft native command schema version changed; replan the operation.")
        if not isinstance(arguments, Mapping):
            raise BIMCraftMCPError("BIMCraft native command arguments must be an object.")
        schema_error = _schema_error(dict(arguments), tool["schema"])
        if schema_error:
            raise BIMCraftMCPError(f"Invalid arguments for {tool_id}: {schema_error}")

        if not isinstance(native_ui_catalogue, Mapping):
            raise BIMCraftMCPError("A normalized live UI/MCP surface catalogue is required to execute a positive Phase 3 action.")
        if (
            native_ui_catalogue.get("schema_version") != "nextai.native-ui-action-surface.v1" or
            native_ui_catalogue.get("host_id") != "bimcraft" or
            str(native_ui_catalogue.get("application_version") or "") != str(current["application_version"]) or
            native_ui_catalogue.get("read_only") is not True or
            native_ui_catalogue.get("actions_invoked") is not False or
            not isinstance(native_ui_catalogue.get("discovery_source"), Mapping) or
            native_ui_catalogue["discovery_source"].get("live_runtime") is not True
        ):
            raise BIMCraftMCPError("The normalized BIMCraft UI catalogue is stale, untrusted or from a different host version.")
        surface_binding = next(
            (item for item in session_manifest.get("surface_bindings", [])
             if item.get("native_tool_id") == tool_id),
            None,
        )
        surface_id = str(surface_binding.get("surface_id") or "") if isinstance(surface_binding, Mapping) else ""
        _require_binding = (
            isinstance(surface_binding, Mapping) and
            surface_binding.get("surface_id") == surface_id and
            surface_binding.get("tool_schema_version") == tool_schema_version and
            surface_binding.get("input_schema_sha256") == tool["schema_sha256"]
        )
        if not _require_binding:
            raise BIMCraftMCPError("The native tool does not match the command surface in the approved BIMCraft session manifest.")
        catalogue_payload = {
            key: value for key, value in native_ui_catalogue.items()
            if key != "catalogue_sha256"
        }
        expected_catalogue_sha256 = hashlib.sha256(
            json.dumps(catalogue_payload, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":"), allow_nan=False).encode("utf-8")
        ).hexdigest()
        if native_ui_catalogue.get("catalogue_sha256") != expected_catalogue_sha256:
            raise BIMCraftMCPError("The normalized BIMCraft UI catalogue fingerprint does not match its content.")
        live_surfaces = {
            str(item.get("surface_id") or ""): item
            for item in native_ui_catalogue.get("surface_items", [])
            if isinstance(item, Mapping)
        }
        live_surface = live_surfaces.get(surface_id)
        if (
            live_surface is None or
            live_surface.get("visible") is not True or
            live_surface.get("enabled") is not True or
            live_surface.get("surface_type") != "mcp_command" or
            live_surface.get("native_tool_id") != tool_id or
            live_surface.get("tool_schema_version") != tool_schema_version or
            live_surface.get("input_schema_sha256") != tool["schema_sha256"]
        ):
            raise BIMCraftMCPError("The selected BIMCraft command is not present as an enabled surface in the captured live catalogue.")

        command_id = str(tool.get("native_command_identifier") or "")
        before = self.inspect_model()
        result = self.execute_atomic(
            [{"command": command_id, "params": dict(arguments)}],
            approved=True,
        )
        after = self.inspect_model()
        changed = json.dumps(before, ensure_ascii=False, sort_keys=True) != json.dumps(
            after, ensure_ascii=False, sort_keys=True
        )
        execution_id = uuid.uuid4().hex
        return {
            "status": "succeeded" if changed else "execution_unverified_no_observable_change",
            "native_tool_id": tool_id,
            "tool_schema_version": tool_schema_version,
            "native_command_identifier": command_id,
            "execution_id": execution_id,
            "transaction_id": execution_id,
            "native_execution_result": result,
            "before_state": before,
            "after_state": after,
            "before_state_sha256": hashlib.sha256(
                json.dumps(before, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest(),
            "after_state_sha256": hashlib.sha256(
                json.dumps(after, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
            ).hexdigest(),
            "observable_model_change": changed,
            "ui_surface_ref": {
                "surface_id": surface_id,
                "surface_type": live_surface.get("surface_type"),
                "label": live_surface.get("label"),
                "panel_path": live_surface.get("panel_path"),
                "native_command_identifier": command_id,
                "native_tool_id": tool_id,
                "tool_schema_version": tool_schema_version,
                "input_schema_sha256": tool["schema_sha256"],
                "catalogue_sha256": native_ui_catalogue.get("catalogue_sha256"),
            },
        }

    def execute_atomic(
        self,
        steps: list[Mapping[str, Any]],
        *,
        approved: bool = False,
    ) -> Any:
        catalogue = self.list_commands()
        command_ids = _command_ids(catalogue)
        if not command_ids:
            raise BIMCraftMCPError(
                "The live BIMCraft command catalogue could not be parsed into typed command IDs; no changes were made."
            )
        script = build_atomic_command_script(steps, command_ids)
        preview = self._call_mutating_tool("script", {"text": script, "atomic": True, "dry_run": True})
        if not approved:
            return {"status": "awaiting_user_approval", "dry_run": preview, "atomic": True}
        if self.read_only:
            raise BIMCraftMCPError("This BIMCraft MCP connection is read-only.")
        return self._call_mutating_tool("script", {"text": script, "atomic": True, "dry_run": False})

    def close(self) -> None:
        process = self._process
        self._process = None
        if process is None:
            return
        try:
            if process.stdin:
                process.stdin.close()
        except OSError:
            pass
        try:
            process.terminate()
            process.wait(timeout=2)
        except Exception:
            try:
                process.kill()
            except OSError:
                pass

    def __enter__(self) -> "BIMCraftMCPClient":
        self.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()
