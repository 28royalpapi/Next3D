"""NextAI connector for BIMCraft's documented loopback MCP bridge.

This connects through the official BIMCraft CLI to the already-open desktop project.
It never opens or replaces that project. Writes are restricted to command IDs found in
BIMCraft's live command catalogue, are dry-run first, and require explicit approval.
"""
from __future__ import annotations

import base64
import hashlib
import json
import struct
from datetime import datetime, timezone
import os
from pathlib import Path
import platform
import queue
import shutil
import subprocess
import threading
import time
from typing import Any, Mapping
import sys
from urllib.request import Request, urlopen

_UNIVERSAL_HOST = Path(__file__).resolve().parents[1] / "universal-host"
if str(_UNIVERSAL_HOST) not in sys.path:
    sys.path.insert(0, str(_UNIVERSAL_HOST))
from host_version_support import HostVersionError, resolve_bimcraft
from nextai_host_core import HostIdentity, broker_token
from workspace_publisher import WorkspacePublisher


class BIMCraftMCPError(RuntimeError):
    """The BIMCraft MCP connection or a validated operation failed."""


READ_ONLY_TOOLS = {"desktop_context", "inspect_model", "list_commands", "query_elements", "schedule", "render"}
MUTATING_TOOLS = {"execute", "script", "save"}
FORBIDDEN_COMMANDS = {"new_model", "open", "save", "undo", "redo", "script", "pyaddin_save", "pyaddin_run", "pyaddin_button"}
MCP_PROTOCOL_VERSION = "2025-06-18"
BROKER_URL = "http://127.0.0.1:8020"
BROKER_CAPABILITIES = [
    {"id": "bimcraft.observe_workspace", "access": "observe", "status": "implemented"},
    {"id": "bimcraft.execute_atomic", "access": "modify", "status": "implemented"},
]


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
        # MCP uses one ordered stdout stream. Serialize the complete request/response
        # exchange so concurrent callers cannot consume one another's JSON-RPC replies.
        self._request_lock = threading.RLock()
        self._request_id = 0
        self._tools: dict[str, dict[str, Any]] = {}
        self._observing_workspace = False
        self._workspace_publisher = None
        self._host_identity = None
        self._broker_error = ""
        self._observation_stop = threading.Event()
        self._observation_thread: threading.Thread | None = None
        self._observation_interval = 1.5
        self._last_render_monotonic = 0.0
        self._render_interval_seconds = 3.0
        self._last_viewport_image = None
        self._last_viewport_image_monotonic = 0.0
        self._last_observed_document: dict[str, str] | None = None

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
        self._register_with_broker(server_version, negotiated_protocol)
        try:
            self.observe_workspace()
        except Exception as exc:
            # Observation is auxiliary: never tear down the live BIMCraft MCP session
            # merely because a local broker is starting or temporarily unavailable.
            self._broker_error = str(exc)
        self._start_workspace_observer()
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
        # A single JSON-RPC response queue cannot safely be read by concurrent callers.
        # Hold this lock through the matching response, not just while writing stdin.
        with self._request_lock:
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
        result = _structured_content(self._request("tools/call", {"name": name, "arguments": dict(arguments or {})}))
        if not getattr(self, "_observing_workspace", False) and name in {"desktop_context", "inspect_model", "query_elements", "render", "schedule"}:
            try:
                self.observe_workspace()
            except Exception as exc:
                self._broker_error = str(exc)
        return result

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
        result = _structured_content(self._request("tools/call", {"name": name, "arguments": dict(arguments)}))
        if name == "script" and arguments.get("dry_run") is False and not getattr(self, "_observing_workspace", False):
            try:
                self.observe_workspace()
            except Exception as exc:
                self._broker_error = str(exc)
        return result

    def desktop_context(self) -> Any:
        return self.call_tool("desktop_context")

    @staticmethod
    def _image_dimensions(image_bytes: bytes, mime_type: str) -> tuple[int, int] | None:
        """Read image dimensions from a bounded PNG/JPEG header without Pillow."""
        if mime_type == "image/png":
            if len(image_bytes) < 24 or image_bytes[:8] != b"\x89PNG\r\n\x1a\n":
                return None
            if image_bytes[12:16] != b"IHDR":
                return None
            width, height = struct.unpack(">II", image_bytes[16:24])
            return int(width), int(height)

        if mime_type in {"image/jpeg", "image/jpg"}:
            if len(image_bytes) < 4 or image_bytes[:2] != b"\xff\xd8":
                return None
            offset = 2
            frame_markers = {
                0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF,
            }
            while offset + 4 <= len(image_bytes):
                if image_bytes[offset] != 0xFF:
                    offset += 1
                    continue
                while offset < len(image_bytes) and image_bytes[offset] == 0xFF:
                    offset += 1
                if offset >= len(image_bytes):
                    break
                marker = image_bytes[offset]
                offset += 1
                if marker in {0xD8, 0xD9, 0x01} or 0xD0 <= marker <= 0xD7:
                    continue
                if offset + 2 > len(image_bytes):
                    break
                segment_length = struct.unpack(">H", image_bytes[offset:offset + 2])[0]
                if segment_length < 2 or offset + segment_length > len(image_bytes):
                    break
                if marker in frame_markers and segment_length >= 7:
                    height, width = struct.unpack(">HH", image_bytes[offset + 3:offset + 7])
                    return int(width), int(height)
                offset += segment_length
        return None

    def _capture_rendered_viewport(self) -> tuple[dict[str, Any] | None, str]:
        """Capture BIMCraft's active project view only when the live schema permits {}.

        A required render argument is never guessed. The structured native model
        observation remains available even when a viewport image cannot be read.
        """
        if "render" not in READ_ONLY_TOOLS:
            return None, "render_not_read_allowlisted"
        render_tool = self._tools.get("render") if isinstance(self._tools, dict) else None
        if not isinstance(render_tool, dict):
            return None, "render_tool_not_advertised"
        schema = render_tool.get("inputSchema") or render_tool.get("input_schema")
        if not isinstance(schema, dict) or schema.get("type") not in {None, "object"}:
            return None, "render_schema_unavailable"
        required = schema.get("required") or []
        if not isinstance(required, list) or required:
            return None, "render_requires_live_parameters"

        now = time.monotonic()
        last = float(getattr(self, "_last_render_monotonic", 0.0))
        interval = max(1.0, min(float(getattr(self, "_render_interval_seconds", 3.0)), 30.0))
        if now - last < interval:
            cached = getattr(self, "_last_viewport_image", None)
            cached_at = float(getattr(self, "_last_viewport_image_monotonic", 0.0))
            if cached is not None and now - cached_at <= 6.0:
                return cached, "cached"
            return None, "render_rate_limited"
        self._last_render_monotonic = now

        try:
            response = self._request("tools/call", {"name": "render", "arguments": {}})
            if not isinstance(response, dict) or response.get("isError") is True:
                return None, "render_call_failed"
            blocks = response.get("content")
            if not isinstance(blocks, list):
                blocks = []
            structured = response.get("structuredContent")
            if isinstance(structured, dict):
                blocks = blocks + [structured]

            for block in blocks:
                if not isinstance(block, dict):
                    continue
                if block.get("type") not in {"image", None}:
                    continue
                mime_type = str(block.get("mimeType") or block.get("mime_type") or "").lower()
                encoded = block.get("data") or block.get("data_base64")
                if isinstance(encoded, str) and encoded.startswith("data:"):
                    header, separator, payload = encoded.partition(",")
                    if not separator:
                        continue
                    mime_type = header[5:].split(";", 1)[0].lower() or mime_type
                    encoded = payload
                if mime_type not in {"image/png", "image/jpeg", "image/jpg"} or not isinstance(encoded, str):
                    continue
                try:
                    image_bytes = base64.b64decode(encoded, validate=True)
                except (ValueError, base64.binascii.Error):
                    continue
                if not image_bytes or len(image_bytes) > 225_000:
                    continue
                dimensions = self._image_dimensions(image_bytes, mime_type)
                if dimensions is None:
                    continue
                width, height = dimensions
                if not (160 <= width <= 1600 and 120 <= height <= 1200):
                    continue
                normalized_mime = "image/jpeg" if mime_type == "image/jpg" else mime_type
                image = {
                    "mime_type": normalized_mime,
                    "data_base64": encoded,
                    "width": width,
                    "height": height,
                    "source": "BIMCraft native MCP render tool",
                    "captured_at": datetime.now(timezone.utc).isoformat(),
                }
                self._last_viewport_image = image
                self._last_viewport_image_monotonic = time.monotonic()
                return image, "captured"
            return None, "render_returned_no_supported_image"
        except Exception:
            # Viewport capture is supplemental. Preserve the semantic snapshot
            # when rendering is unavailable or the desktop app is busy.
            return None, "render_capture_failed"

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

    @staticmethod
    def _operating_system() -> str:
        raw = platform.system().casefold()
        if raw.startswith("win"):
            return "windows"
        if raw == "darwin":
            return "macos"
        if raw == "linux":
            return "linux"
        raise BIMCraftMCPError(f"Unsupported operating system for the native broker: {raw or 'unknown'}")

    def _register_with_broker(self, server_version: str | None = None, protocol: str | None = None) -> bool:
        version = str(server_version or getattr(getattr(self, "compatibility", None), "detected_version", "") or "")
        if not version:
            self._broker_error = "BIMCraft server version is not available."
            return False
        try:
            identity = HostIdentity(
                host_id="bimcraft",
                product_name="BIMCraft",
                application_version=version,
                adapter_id="nextai-bimcraft-mcp",
                adapter_version="0.1.0",
                operating_system=self._operating_system(),
                api_version=str(protocol or MCP_PROTOCOL_VERSION),
                capability_profile="bimcraft-mcp",
            )
            payload = json.dumps(
                {"host": identity.to_dict(), "capabilities": BROKER_CAPABILITIES},
                ensure_ascii=False,
                separators=(",", ":"),
                allow_nan=False,
            ).encode("utf-8")
            request = Request(
                BROKER_URL + "/v1/hosts/register",
                data=payload,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": "Bearer " + broker_token(),
                },
                method="POST",
            )
            with urlopen(request, timeout=1.5) as response:
                receipt = json.loads(response.read(128_000).decode("utf-8"))
            if not isinstance(receipt, dict) or not isinstance(receipt.get("session"), dict):
                raise BIMCraftMCPError("The local broker did not return a BIMCraft host-registration receipt.")
            self._host_identity = identity
            self._workspace_publisher = WorkspacePublisher("bimcraft", broker=BROKER_URL)
            self._broker_error = ""
            return True
        except Exception as exc:
            self._workspace_publisher = None
            self._broker_error = str(exc)
            return False

    @staticmethod
    def _record_native_close_marker(
        host_id: str,
        application_version: str,
        document_id: str,
        native_file_path: str,
        close_event: str,
    ) -> bool:
        """Write the shared local-only close marker consumed by the .NET L3 verifier."""
        try:
            host = str(host_id).strip().lower()
            if host not in {"autocad", "revit", "freecad", "bimcraft"}:
                return False
            if not document_id or not native_file_path or not os.path.isfile(native_file_path):
                return False
            version = str(application_version or "").strip()
            if host == "freecad" and version.startswith("26.3"):
                version = "26.3"
            elif host == "bimcraft" and version.startswith("0.12"):
                version = "0.12"
            local = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
            root = Path(local) / "NextAI" / "operator-traces" / "lifecycle" / "closed"
            project_hash = hashlib.sha256((host + "|" + document_id).encode("utf-8")).hexdigest()
            path_hash = hashlib.sha256(os.path.abspath(native_file_path).upper().encode("utf-8")).hexdigest()
            marker = {
                "schema_version": "nextai-native-document-close-marker.v1",
                "host_id": host,
                "application_version": version,
                "project_id_hash": project_hash,
                "native_file_path_sha256": path_hash,
                "close_confirmed": True,
                "close_event": close_event,
                "source_type": "native_host_close_event",
                "synthetic": False,
                "closed_at_utc": datetime.now(timezone.utc).isoformat(),
            }
            target = root / host / (project_hash + ".json")
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary = target.with_suffix(".tmp")
            temporary.write_text(json.dumps(marker, sort_keys=True), encoding="utf-8")
            os.replace(str(temporary), str(target))
            return True
        except Exception:
            return False

    @staticmethod
    def _first_mapping(value: Any, *keys: str) -> dict[str, Any]:
        if isinstance(value, dict):
            for key in keys:
                nested = value.get(key)
                if isinstance(nested, dict):
                    return nested
            return value
        return {}

    @staticmethod
    def _stable_object_id(item: Mapping[str, Any]) -> str:
        for key in ("uid", "id", "element_id", "elementId", "uuid", "guid", "handle"):
            value = item.get(key)
            if isinstance(value, (str, int)) and str(value).strip():
                return str(value).strip()
        return ""

    def observe_workspace(self) -> dict[str, Any]:
        """Publish the already-open BIMCraft document after every meaningful MCP interaction.

        This reads the active desktop document; it never opens, replaces, saves or creates a
        project. Stable native object identity is mandatory—names alone are not IDs.
        """
        if getattr(self, "_observing_workspace", False):
            return {"status": "observation_in_progress"}
        self._observing_workspace = True
        try:
            desktop = self.desktop_context()
            desktop_map = self._first_mapping(desktop, "context", "desktop")

            # A close marker is emitted only when the live desktop context
            # explicitly reports a null active project while the MCP connection
            # is still healthy. Connector exit/reconnect is not a document close.
            document_raw = None
            explicit_null_document = False
            for key in ("document", "active_document", "project"):
                if key not in desktop_map:
                    continue
                candidate = desktop_map[key]
                if isinstance(candidate, dict):
                    document_raw = candidate
                    break
                if candidate is None:
                    explicit_null_document = True

            if not isinstance(document_raw, dict):
                previous = getattr(self, "_last_observed_document", None)
                if explicit_null_document and isinstance(previous, dict):
                    self._record_native_close_marker(
                        "bimcraft",
                        previous.get("application_version", ""),
                        previous.get("id", ""),
                        previous.get("path", ""),
                        "BIMCraft.desktop_context.active_document_null",
                    )
                    self._last_observed_document = None
                    return {
                        "status": "document_closed",
                        "native_object_count": 0,
                        "close_event": "desktop_context.active_document_null",
                    }
                self._broker_error = "BIMCraft desktop_context did not provide a stable active-document ID and name."
                return {
                    "status": "document_identity_unavailable",
                    "native_object_count": 0,
                    "reason": self._broker_error,
                }

            inspected = self.inspect_model()
            model_map = self._first_mapping(inspected, "model", "project")
            document_id = next(
                (
                    str(document_raw.get(key)).strip()
                    for key in ("id", "document_id", "uid", "uuid", "guid")
                    if document_raw.get(key) is not None and str(document_raw.get(key)).strip()
                ),
                "",
            )
            document_name = next(
                (
                    str(document_raw.get(key)).strip()
                    for key in ("name", "title", "label")
                    if document_raw.get(key) is not None and str(document_raw.get(key)).strip()
                ),
                "",
            )
            document = {}
            if document_id:
                document["id"] = document_id
            if document_name:
                document["name"] = document_name
            document_path = document_raw.get("path") or document_raw.get("file")
            if document_path is not None:
                document["path"] = str(document_path)
            if document_raw.get("dirty") is not None:
                document["dirty"] = bool(document_raw.get("dirty"))
            elif document_raw.get("modified") is not None:
                document["dirty"] = bool(document_raw.get("modified"))
            if not document_id or not document_name:
                self._broker_error = "BIMCraft desktop_context did not provide a stable active-document ID and name."
                return {
                    "status": "document_identity_unavailable",
                    "native_object_count": 0,
                    "reason": self._broker_error,
                }

            raw_objects = model_map.get("objects")
            if not isinstance(raw_objects, list):
                raw_objects = model_map.get("elements")
            if not isinstance(raw_objects, list) and isinstance(inspected, list):
                raw_objects = inspected
            if not isinstance(raw_objects, list):
                raw_objects = []
            objects = []
            for raw in raw_objects[:3000]:
                if not isinstance(raw, dict):
                    continue
                object_id = self._stable_object_id(raw)
                if not object_id:
                    continue
                item = {"id": object_id}
                for source_key, target_key in (
                    ("name", "name"), ("label", "label"), ("type", "type"),
                    ("type_name", "type"), ("category", "category"), ("level", "level"),
                    ("level_id", "level_id"), ("host_id", "host_id"), ("parent_id", "parent_id"),
                    ("bounds", "bounds"), ("bounding_box", "bounds"), ("location", "location"),
                    ("position", "location"), ("parameters", "parameters"), ("properties", "properties"),
                    ("relationships", "relationships"),
                ):
                    value = raw.get(source_key)
                    if value is not None and target_key not in item:
                        item[target_key] = value
                objects.append(item)

            active_view = desktop_map.get("active_view") or desktop_map.get("view") or model_map.get("active_view") or {}
            selection = desktop_map.get("selection") or desktop_map.get("selected_elements") or []
            units = desktop_map.get("units") or model_map.get("units") or {}
            coordinate_system = desktop_map.get("coordinate_system") or model_map.get("coordinate_system") or {}
            object_count = model_map.get("object_count", model_map.get("element_count", len(objects)))
            try:
                object_count = max(int(object_count), len(objects))
            except (TypeError, ValueError):
                object_count = len(objects)

            version = str(
                getattr(getattr(self, "compatibility", None), "detected_version", "")
                or getattr(getattr(self, "_host_identity", None), "application_version", "")
                or "unknown"
            )
            viewport_image, viewport_status = self._capture_rendered_viewport()
            snapshot = {
                "application_name": "BIMCraft",
                "application_version": version,
                "document": document,
                "active_view": active_view if isinstance(active_view, dict) else {},
                "selection": selection if isinstance(selection, list) else [],
                "units": units if isinstance(units, dict) else {},
                "coordinate_system": coordinate_system if isinstance(coordinate_system, dict) else {},
                "active_command": str(desktop_map.get("active_command") or ""),
                "objects": objects,
                "object_count": object_count,
                "workspace_summary": {
                    "source": "BIMCraft live MCP desktop_context + inspect_model + render",
                    "observed_at": time.time(),
                    "stable_native_objects": len(objects),
                    "viewport_capture_status": viewport_status,
                },
            }
            if viewport_image is not None:
                snapshot["viewport_image"] = viewport_image
            publisher = getattr(self, "_workspace_publisher", None)
            if publisher is None:
                registered = self._register_with_broker(version, MCP_PROTOCOL_VERSION)
                publisher = getattr(self, "_workspace_publisher", None) if registered else None
            if publisher is None:
                return {
                    "status": "broker_unavailable",
                    "native_object_count": len(objects),
                    "reason": getattr(self, "_broker_error", "The local workspace broker is unavailable."),
                }
            receipt = publisher.publish(snapshot)
            self._last_observed_document = {
                "id": document_id,
                "name": document_name,
                "path": str(document.get("path") or ""),
                "application_version": version,
            }
            self._broker_error = ""
            return {
                "status": "observed",
                "native_object_count": len(objects),
                "reported_object_count": object_count,
                "observation": receipt,
            }
        finally:
            self._observing_workspace = False

    def _start_workspace_observer(self) -> None:
        """Continuously observe manual BIMCraft desktop edits while this MCP session is open."""
        thread = getattr(self, "_observation_thread", None)
        if thread is not None and thread.is_alive():
            return
        stop = getattr(self, "_observation_stop", None)
        if stop is None:
            self._observation_stop = threading.Event()
            stop = self._observation_stop
        stop.clear()
        interval = max(0.75, min(float(getattr(self, "_observation_interval", 1.5)), 10.0))
        self._observation_thread = threading.Thread(
            target=self._workspace_observer_loop,
            args=(interval,),
            name="nextai-bimcraft-live-observer",
            daemon=True,
        )
        self._observation_thread.start()

    def _workspace_observer_loop(self, interval: float) -> None:
        """Poll desktop context through the same serialized MCP request/response queue.

        _request_lock is held for the complete JSON-RPC round-trip, so this background
        observer can never consume a reply belonging to a user-triggered command.
        """
        stop = getattr(self, "_observation_stop", None)
        if stop is None:
            return
        while not stop.wait(interval):
            process = getattr(self, "_process", None)
            if process is None or process.poll() is not None:
                return
            try:
                self.observe_workspace()
            except Exception as exc:
                self._broker_error = str(exc)

    def close(self) -> None:
        stop = getattr(self, "_observation_stop", None)
        if stop is not None:
            stop.set()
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
