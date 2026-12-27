"""Host-neutral identity, capability routing and action-plan safety checks.

This is a small, dependency-free contract package shared by the native host adapters.
The CAD/BIM host remains the source of truth for its document and geometry.
"""
from __future__ import annotations

from dataclasses import dataclass
from threading import RLock
from typing import Any, Mapping
import json
import os
from pathlib import Path
import sys
import time
import uuid

SUPPORTED_HOSTS = {
    "autocad": "AutoCAD",
    "revit": "Autodesk Revit",
    "freecad": "FreeCAD",
    "nextcad": "NextCAD",
    "bimcraft": "BIMCraft",
    "nextbim": "Next BIM",
    "civil3d": "Autodesk Civil 3D",
}
VALID_OS = {"windows", "macos", "linux"}
VALID_RISK = {"read_only", "reversible_change", "project_change", "external_effect", "engineering_analysis"}


class HostContractError(ValueError):
    """A connector handshake or action plan violates the shared contract."""


@dataclass(frozen=True)
class HostIdentity:
    host_id: str
    product_name: str
    application_version: str
    adapter_id: str
    adapter_version: str
    operating_system: str
    api_version: str | None = None
    capability_profile: str | None = None

    def validate(self) -> None:
        if self.host_id not in SUPPORTED_HOSTS:
            raise HostContractError(f"Unsupported host_id: {self.host_id}")
        if not self.product_name.strip() or not self.application_version.strip():
            raise HostContractError("Host product and application version are required.")
        if not self.adapter_id.strip() or not self.adapter_version.strip():
            raise HostContractError("Adapter id and version are required.")
        if self.operating_system not in VALID_OS:
            raise HostContractError(f"Unsupported operating system: {self.operating_system}")

    def to_dict(self) -> dict[str, Any]:
        self.validate()
        return {
            "host_id": self.host_id,
            "product_name": self.product_name,
            "application_version": self.application_version,
            "adapter_id": self.adapter_id,
            "adapter_version": self.adapter_version,
            "api_version": self.api_version,
            "operating_system": self.operating_system,
            "capability_profile": self.capability_profile,
        }

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "HostIdentity":
        identity = cls(
            host_id=str(value.get("host_id", "")),
            product_name=str(value.get("product_name", "")),
            application_version=str(value.get("application_version", "")),
            adapter_id=str(value.get("adapter_id", "")),
            adapter_version=str(value.get("adapter_version", "")),
            api_version=value.get("api_version"),
            operating_system=str(value.get("operating_system", "")),
            capability_profile=value.get("capability_profile"),
        )
        identity.validate()
        return identity


@dataclass(frozen=True)
class HostCapability:
    id: str
    access: str
    status: str = "implemented"

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "HostCapability":
        capability = cls(
            id=str(value.get("id", "")),
            access=str(value.get("access", "")),
            status=str(value.get("status", "implemented")),
        )
        if not capability.id or capability.access not in {"observe", "create", "modify", "delete", "validate"}:
            raise HostContractError("Capability id/access is invalid.")
        if capability.status not in {"planned", "implemented", "tested", "released"}:
            raise HostContractError("Capability status is invalid.")
        return capability


def _schema_error(value: Any, schema: Mapping[str, Any], path: str = "$") -> str | None:
    """Validate the JSON Schema subset used by live native CAD/BIM tool inputs.

    The broker intentionally supports a bounded, deterministic subset rather than
    evaluating arbitrary schema code or remote references.
    """
    if not isinstance(schema, Mapping):
        return f"{path}: input schema must be an object."
    expected = schema.get("type")
    if expected is not None:
        allowed_types = expected if isinstance(expected, list) else [expected]
        def matches(kind: str) -> bool:
            if kind == "object":
                return isinstance(value, Mapping)
            if kind == "array":
                return isinstance(value, list)
            if kind == "string":
                return isinstance(value, str)
            if kind == "boolean":
                return isinstance(value, bool)
            if kind == "integer":
                return isinstance(value, int) and not isinstance(value, bool)
            if kind == "number":
                return isinstance(value, (int, float)) and not isinstance(value, bool)
            if kind == "null":
                return value is None
            return False
        if not any(matches(str(kind)) for kind in allowed_types):
            return f"{path}: expected JSON type {allowed_types}, received {type(value).__name__}."

    if "enum" in schema and value not in schema["enum"]:
        return f"{path}: value is not one of the allowed enum values."

    if isinstance(value, Mapping):
        properties = schema.get("properties") or {}
        required = schema.get("required") or []
        if not isinstance(properties, Mapping) or not isinstance(required, list):
            return f"{path}: object schema properties/required are malformed."
        missing = [key for key in required if key not in value]
        if missing:
            return f"{path}: missing required properties {missing}."
        for key, item in value.items():
            child_schema = properties.get(key)
            if child_schema is None:
                additional = schema.get("additionalProperties", True)
                if additional is False:
                    return f"{path}.{key}: additional property is not allowed."
                if isinstance(additional, Mapping):
                    error = _schema_error(item, additional, f"{path}.{key}")
                    if error:
                        return error
                continue
            error = _schema_error(item, child_schema, f"{path}.{key}")
            if error:
                return error
        if len(value) < int(schema.get("minProperties", 0)):
            return f"{path}: object has fewer than minProperties."
        if "maxProperties" in schema and len(value) > int(schema["maxProperties"]):
            return f"{path}: object has more than maxProperties."

    if isinstance(value, list):
        if len(value) < int(schema.get("minItems", 0)):
            return f"{path}: array has fewer than minItems."
        if "maxItems" in schema and len(value) > int(schema["maxItems"]):
            return f"{path}: array has more than maxItems."
        if schema.get("uniqueItems") is True:
            canonical = [json.dumps(item, sort_keys=True, separators=(",", ":"), ensure_ascii=False) for item in value]
            if len(canonical) != len(set(canonical)):
                return f"{path}: array items must be unique."
        item_schema = schema.get("items")
        if item_schema is not None:
            for index, item in enumerate(value):
                error = _schema_error(item, item_schema, f"{path}[{index}]")
                if error:
                    return error

    if isinstance(value, str):
        if len(value) < int(schema.get("minLength", 0)):
            return f"{path}: string is shorter than minLength."
        if "maxLength" in schema and len(value) > int(schema["maxLength"]):
            return f"{path}: string is longer than maxLength."
        pattern = schema.get("pattern")
        if pattern is not None and re.search(str(pattern), value) is None:
            return f"{path}: string does not match the required pattern."

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            return f"{path}: value is below minimum."
        if "maximum" in schema and value > schema["maximum"]:
            return f"{path}: value is above maximum."
        if isinstance(schema.get("exclusiveMinimum"), (int, float)) and value <= schema["exclusiveMinimum"]:
            return f"{path}: value is not above exclusiveMinimum."
        if isinstance(schema.get("exclusiveMaximum"), (int, float)) and value >= schema["exclusiveMaximum"]:
            return f"{path}: value is not below exclusiveMaximum."
        if schema.get("exclusiveMinimum") is True and "minimum" in schema and value <= schema["minimum"]:
            return f"{path}: value is not above exclusive minimum."
        if schema.get("exclusiveMaximum") is True and "maximum" in schema and value >= schema["maximum"]:
            return f"{path}: value is not below exclusive maximum."

    return None


def _validate_native_tool_catalogue(host_id: str, tools_raw: Any) -> list[dict[str, Any]]:
    if not isinstance(tools_raw, list) or not tools_raw:
        raise HostContractError("A Phase 3 host must publish its live executable native tool schemas.")
    tools: list[dict[str, Any]] = []
    seen: set[str] = set()
    forbidden_fragments = ("run_shell", "shell.", "execute_code", "execute_python", "python.exec", "arbitrary_code")
    for item in tools_raw:
        if not isinstance(item, Mapping):
            raise HostContractError("Every native tool definition must be an object.")
        tool_id = str(item.get("tool_id") or "")
        schema_version = str(item.get("schema_version") or "")
        schema = item.get("schema")
        if not tool_id.startswith(host_id + ".") or not schema_version:
            raise HostContractError("Native tools require a host-prefixed tool_id and exact schema_version.")
        if any(fragment in tool_id.casefold() for fragment in forbidden_fragments):
            raise HostContractError(f"Unsafe arbitrary-code tool is not allowed: {tool_id}")
        if item.get("host") != host_id or not isinstance(schema, Mapping) or not schema:
            raise HostContractError(f"Native tool {tool_id!r} has no valid live host input schema.")
        if tool_id in seen:
            raise HostContractError(f"Duplicate native tool identifier: {tool_id}")
        seen.add(tool_id)
        if schema.get("type") not in ("object", None):
            raise HostContractError(f"Native tool {tool_id!r} arguments must use an object schema.")
        if not isinstance(schema.get("properties", {}), Mapping) or not isinstance(schema.get("required", []), list):
            raise HostContractError(f"Native tool {tool_id!r} schema properties/required are malformed.")
        entry = dict(item)
        entry["schema_sha256"] = __import__("hashlib").sha256(
            json.dumps(schema, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":"), allow_nan=False).encode("utf-8")
        ).hexdigest()
        tools.append(entry)
    return tools


class HostSessionRegistry:
    """In-memory registry for currently connected, native application sessions."""

    def __init__(self) -> None:
        self._lock = RLock()
        self._sessions: dict[str, dict[str, Any]] = {}

    def register(self, hello: Mapping[str, Any]) -> dict[str, Any]:
        identity = HostIdentity.from_mapping(hello.get("host") or {})
        capabilities_raw = hello.get("capabilities")
        if not isinstance(capabilities_raw, list) or not capabilities_raw:
            raise HostContractError("A host must publish at least one capability.")
        capabilities = [HostCapability.from_mapping(item) for item in capabilities_raw]
        ids = [item.id for item in capabilities]
        if len(ids) != len(set(ids)):
            raise HostContractError("Duplicate capability identifiers are not allowed.")
        # UI inventories are observations, never executable capabilities.
        native_ui_catalog = hello.get("native_ui_catalog")
        if native_ui_catalog is not None:
            if not isinstance(native_ui_catalog, Mapping):
                raise HostContractError("native_ui_catalog must be an object when supplied.")
            if str(native_ui_catalog.get("host_id", "")) != identity.host_id:
                raise HostContractError("native_ui_catalog host_id must match the active host.")
            discovery = native_ui_catalog.get("discovery_source")
            if not isinstance(discovery, Mapping) or discovery.get("read_only") is not True:
                raise HostContractError("native_ui_catalog must declare read-only discovery.")
            if discovery.get("actions_invoked") is not False:
                raise HostContractError("UI discovery must not invoke toolbar or menu actions.")
        native_command_catalog = hello.get("native_command_catalog")
        if native_command_catalog is not None and not isinstance(native_command_catalog, (dict, list)):
            raise HostContractError("native_command_catalog must be an object or list.")
        session_id = uuid.uuid4().hex
        session = {
            "session_id": session_id,
            "host": identity.to_dict(),
            "capabilities": [item.__dict__ for item in capabilities],
            "native_ui_catalog": dict(native_ui_catalog) if isinstance(native_ui_catalog, Mapping) else None,
            "native_command_catalog": native_command_catalog,
            "connected_at": time.time(),
            "last_seen": time.time(),
        }
        with self._lock:
            self._sessions[identity.host_id] = session
        return self._public_session(session)

    def heartbeat(self, host_id: str) -> dict[str, Any]:
        with self._lock:
            session = self._sessions.get(host_id)
            if session is None:
                raise HostContractError(f"No active connector for {host_id}.")
            session["last_seen"] = time.time()
            return self._public_session(session)

    def get(self, host_id: str) -> dict[str, Any] | None:
        with self._lock:
            session = self._sessions.get(host_id)
            return self._public_session(session) if session else None

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            return [self._public_session(item) for item in self._sessions.values()]

    @staticmethod
    def _public_session(session: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "session_id": session["session_id"],
            "host": dict(session["host"]),
            "capabilities": [dict(item) for item in session["capabilities"]],
            "native_ui_catalog": session.get("native_ui_catalog"),
            "native_command_catalog": session.get("native_command_catalog"),
            "connected_at": session["connected_at"],
            "last_seen": session["last_seen"],
        }


def detect_embedded_host(environ: Mapping[str, str] | None = None) -> str | None:
    """Identify the active host from a native connector marker or FreeCAD runtime.

    AutoCAD and Revit add-ins set NEXTAI_HOST_ID in their own process. FreeCAD can also
    be detected by its embedded Python modules. We intentionally do not guess from
    executable names or from a drawing file extension.
    """
    env = environ if environ is not None else os.environ
    marker = env.get("NEXTAI_HOST_ID", "").strip().casefold()
    if marker in SUPPORTED_HOSTS:
        return marker
    if "FreeCAD" in sys.modules and "FreeCADGui" in sys.modules:
        return "freecad"
    return None


def validate_action_plan(plan: Mapping[str, Any], session: Mapping[str, Any]) -> None:
    """Reject cross-host, unknown-tool, unapproved or arbitrary-code action plans."""
    if plan.get("schema_version") != "2.0.0":
        raise HostContractError("Only host-neutral action-plan schema 2.0.0 is accepted.")
    target = plan.get("host") or {}
    identity = session.get("host") or {}
    for key in ("host_id", "application_version", "adapter_id", "adapter_version", "operating_system"):
        if str(target.get(key, "")) != str(identity.get(key, "")):
            raise HostContractError(f"Action plan host {key} does not match the active connector.")
    steps = plan.get("steps")
    if not isinstance(steps, list) or not steps:
        raise HostContractError("Action plan must contain at least one step.")
    capabilities = {str(item["id"]): item for item in session.get("capabilities", [])}
    for step in steps:
        tool = str(step.get("tool", ""))
        if tool in {"execute_code", "execute_python", "run_shell", "shell", "python.exec"} or "code" in tool:
            raise HostContractError("Arbitrary code and shell execution are not host capabilities.")
        capability = capabilities.get(tool)
        if capability is None:
            raise HostContractError(f"Host does not advertise capability: {tool}")
        if capability.get("status") not in {"implemented", "tested", "released"}:
            raise HostContractError(f"Capability is not executable: {tool}")
        if not isinstance(step.get("arguments"), dict):
            raise HostContractError(f"Tool arguments must be an object: {tool}")
        risk = step.get("risk")
        if risk not in VALID_RISK:
            raise HostContractError(f"Invalid risk class for {tool}: {risk}")
        if risk != "read_only" and plan.get("approved_by_user") is not True:
            raise HostContractError(f"User approval is required before executing {tool}.")
        if risk != "read_only" and step.get("confirmation") not in {"before_step", "before_plan_execution"}:
            raise HostContractError(f"Mutation step {tool} must carry an explicit confirmation policy.")


def broker_token() -> str:
    """Load the per-user local broker token without generating or logging secrets."""
    token = os.environ.get("NEXTAI_BROKER_TOKEN", "").strip()
    if token:
        if len(token) < 32:
            raise HostContractError("NEXTAI_BROKER_TOKEN must contain at least 32 characters.")
        return token
    local_app_data = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share"))
    path = local_app_data / "NextAI" / "broker.token"
    if not path.is_file():
        raise FileNotFoundError(f"NextAI local broker token is missing: {path}")
    token = path.read_text(encoding="utf-8").strip()
    if len(token) < 32:
        raise HostContractError("The installed NextAI broker token is invalid.")
    return token
