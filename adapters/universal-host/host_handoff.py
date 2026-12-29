"""Per-user handoff between standalone NextAI and native CAD/BIM add-ins."""
from __future__ import annotations
from datetime import datetime, timezone
import json, os, uuid
from math import isfinite
from pathlib import Path
from typing import Any, Mapping, Sequence
import hashlib

SUPPORTED_HOSTS = {"autocad", "revit", "freecad", "bimcraft"}
HANDOFF_SCHEMA = "1.0.0"

class HandoffError(ValueError):
    pass

def root_dir() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / "NextAI" / "handoff"

def _host(host_id: str) -> str:
    value = str(host_id or "").strip().casefold()
    if value not in SUPPORTED_HOSTS:
        raise HandoffError(f"Unsupported NextAI host: {host_id!r}")
    return value

def _write_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    temp.write_text(json.dumps(dict(value), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, path)

def write_connector_status(host_id: str, product_name: str, application_version: str,
                           adapter_id: str, adapter_version: str, connected: bool = True,
                           native_ui_catalog: Mapping[str, Any] | None = None,
                           available_native_tools: Sequence[Mapping[str, Any]] | None = None,
                           document_id: str = "", session_id: str | None = None,
                           native_viewport: Mapping[str, Any] | None = None) -> dict:
    host = _host(host_id)
    if native_ui_catalog is not None:
        if not isinstance(native_ui_catalog, Mapping):
            raise HandoffError("native_ui_catalog must be an object when supplied.")
        if str(native_ui_catalog.get("host_id", "")) != host:
            raise HandoffError("native_ui_catalog host_id must match the active host.")
        discovery = native_ui_catalog.get("discovery_source")
        if not isinstance(discovery, Mapping) or discovery.get("read_only") is not True:
            raise HandoffError("native_ui_catalog must declare read-only discovery.")
        if discovery.get("actions_invoked") is not False:
            raise HandoffError("UI inventory capture must not invoke toolbar or menu actions.")
    if native_viewport is not None:
        if not isinstance(native_viewport, Mapping):
            raise HandoffError("native_viewport must be an object when supplied.")
        if str(native_viewport.get("host_id", "")) != host:
            raise HandoffError("native_viewport host_id must match the active host.")
        if str(native_viewport.get("document_id", "")) != str(document_id):
            raise HandoffError("native_viewport document_id must match the active document.")
        if str(native_viewport.get("session_id", "")) != str(session_id or ""):
            raise HandoffError("native_viewport session_id must match the connector session.")
        if native_viewport.get("window_kind") != "viewport_child":
            raise HandoffError("Only a viewport_child HWND can be published; application frames are forbidden.")
        if native_viewport.get("is_verified_viewport") is not True:
            raise HandoffError("native_viewport must be explicitly verified by the host adapter.")
        if native_viewport.get("visible") is not True:
            raise HandoffError("Only a visible active viewport may be published.")
        if not isinstance(native_viewport.get("process_id"), int) or int(native_viewport["process_id"]) != os.getpid():
            raise HandoffError("native_viewport process_id must equal the owning host process.")
        handle = native_viewport.get("window_handle")
        if not isinstance(handle, (str, int)) or not str(handle).strip():
            raise HandoffError("native_viewport requires a non-empty HWND.")
    status = {
        "schema_version": HANDOFF_SCHEMA, "host_id": host,
        "product_name": str(product_name)[:120], "application_version": str(application_version)[:80],
        "adapter_id": str(adapter_id)[:120], "adapter_version": str(adapter_version)[:80],
        "operating_system": "windows", "status": "connected" if connected else "disconnected",
        "native_ui_catalog": dict(native_ui_catalog) if connected and native_ui_catalog is not None else None,
        "available_native_tools": [dict(tool) for tool in available_native_tools] if connected and available_native_tools is not None else None,
        "document_id": str(document_id) if connected else "",
        "session_id": (str(session_id) if session_id else f"{host}:{adapter_id}:{application_version}:{os.getpid()}") if connected else "",
        "native_viewport": dict(native_viewport) if connected and native_viewport is not None else None,
        "last_seen_utc": datetime.now(timezone.utc).isoformat(),
    }
    _write_json(root_dir() / "connectors" / f"{host}.json", status)
    return status

def connector_status(host_id: str, max_age_seconds: int = 20) -> dict | None:
    host = _host(host_id)
    path = root_dir() / "connectors" / f"{host}.json"
    try:
        status = json.loads(path.read_text(encoding="utf-8"))
        seen = datetime.fromisoformat(str(status["last_seen_utc"]).replace("Z", "+00:00"))
        age = (datetime.now(timezone.utc) - seen).total_seconds()
        if status.get("schema_version") != HANDOFF_SCHEMA or status.get("host_id") != host:
            return None
        if status.get("status") != "connected" or age < 0 or age > max_age_seconds:
            return None
        return status
    except (OSError, ValueError, KeyError, TypeError):
        return None

def publish_approved_floor_plan(host_id: str, floor_plan: Mapping[str, Any]) -> dict:
    host = _host(host_id)
    if not isinstance(floor_plan, Mapping) or floor_plan.get("schema_version") != "1.0.0":
        raise HandoffError("The approved floor plan must use schema_version 1.0.0.")
    core = Path(__file__).resolve().parent
    if str(core) not in os.sys.path:
        os.sys.path.insert(0, str(core))
    from floorplan_contract import validate_floor_plan
    cleaned = validate_floor_plan(floor_plan)
    request_id = uuid.uuid4().hex
    envelope = {
        "schema_version": HANDOFF_SCHEMA, "request_id": request_id, "host_id": host,
        "created_at_utc": datetime.now(timezone.utc).isoformat(), "approved_by_user": True,
        "operation": "create_floor_plan", "floor_plan": cleaned, "state": "queued",
    }
    path = root_dir() / "pending" / host / f"{request_id}.json"
    _write_json(path, envelope)
    return {"request_id": request_id, "host_id": host, "status": "queued", "path": str(path)}

def publish_approved_multistorey_building(host_id: str, building_spec: Mapping[str, Any]) -> dict:
    """Queue a complete FreeCAD multi-storey proposal with independently validated per-level openings."""
    host = _host(host_id)
    if host != "freecad":
        raise HandoffError("Native multi-storey handoff is currently implemented only for the FreeCAD connector.")
    if not isinstance(building_spec, Mapping):
        raise HandoffError("A multi-storey building specification is required.")
    core = Path(__file__).resolve().parent
    if str(core) not in os.sys.path:
        os.sys.path.insert(0, str(core))
    from building_level_stack import assemble_level_stack, BuildingLevelError
    from floorplan_contract import validate_floor_plan, FloorPlanError

    roof = building_spec.get("roof")
    if roof is not None:
        if not isinstance(roof, Mapping):
            raise HandoffError("The roof specification must be an object.")
        roof_type = str(roof.get("type", "")).strip().casefold()
        if roof_type not in {"flat", "gable", "hip", "shed", "mansard"}:
            raise HandoffError("Roof type must be flat, gable, hip, shed or mansard.")
        try:
            pitch = float(roof.get("pitch_degrees", 0.0 if roof_type == "flat" else 30.0))
            thickness = float(roof.get("thickness_mm", 150.0))
            overhang = float(roof.get("overhang_mm", 300.0))
        except (TypeError, ValueError):
            raise HandoffError("Roof pitch, thickness and overhang must be numeric.")
        if not all(isfinite(value) for value in (pitch, thickness, overhang)):
            raise HandoffError("Roof pitch, thickness and overhang must be finite.")
        if (roof_type == "flat" and not 0 <= pitch <= 10) or (
            roof_type != "flat" and not 1 <= pitch <= 60
        ):
            raise HandoffError("Flat roof pitch must be 0–10 degrees; pitched roof angle must be 1–60 degrees.")
        if not 50 <= thickness <= 500 or not 0 <= overhang <= 1500:
            raise HandoffError("Roof thickness must be 50–500 mm and overhang 0–1,500 mm.")
        if str(roof.get("ridge_direction", "x")).strip().casefold() not in {"x", "y"}:
            raise HandoffError("Roof ridge_direction must be x or y.")

    plot = building_spec.get("plot")
    levels = building_spec.get("levels")
    voids = building_spec.get("voids", [])
    try:
        stack = assemble_level_stack(plot=plot, levels=levels, voids=voids)
        if not isinstance(levels, list) or len(levels) < 2:
            raise HandoffError("A multi-storey building requires at least two independently defined levels.")
        for source, coordinated in zip(levels, stack["levels"]):
            plan = validate_floor_plan(source.get("floor_plan", {}))
            plate = coordinated["floor_plate"]
            if (abs(plan["envelope"]["width_mm"] - plate["width_mm"]) > 1.0 or
                    abs(plan["envelope"]["depth_mm"] - plate["depth_mm"]) > 1.0):
                raise HandoffError(
                    "Level '" + coordinated["level_name"] +
                    "' floor-plan dimensions must match its independent floor plate."
                )
            # validate_floor_plan validates each level's opening IDs, dimensions,
            # wall side, offsets, room references and overlapping intervals. The
            # FreeCAD native builder creates the hosted Arch objects per level.
        staircases = building_spec.get("staircases")
        if not isinstance(staircases, list) or len(staircases) != len(levels) - 1:
            raise HandoffError("Provide one confirmed staircase transition for every adjacent pair of storeys.")
        for index, stair in enumerate(staircases):
            if not isinstance(stair, Mapping):
                raise HandoffError("Every staircase transition must be an object.")
            source_id = str(stair.get("source_level_id", "")).strip()
            upper_id = str(stair.get("upper_level_id", "")).strip()
            if source_id != str(levels[index].get("level_id", "")) or upper_id != str(levels[index + 1].get("level_id", "")):
                raise HandoffError("Each staircase must connect consecutive levels in the declared building order.")
            if str(stair.get("type", "")).casefold() not in {"straight", "dog_leg", "half_turn"}:
                raise HandoffError("Native FreeCAD multi-storey stairs currently support straight, dog_leg and half_turn.")
            for key in ("clear_width_mm", "tread_depth_mm", "landing_depth_mm"):
                try:
                    if not isfinite(float(stair[key])) or float(stair[key]) <= 0:
                        raise ValueError
                except (KeyError, TypeError, ValueError):
                    raise HandoffError("Every staircase needs positive clear width, tread depth and landing depth.")
            rect = stair.get("stairwell_rect")
            if not isinstance(rect, Mapping):
                raise HandoffError("Every staircase requires a confirmed stairwell_rect in plot coordinates.")
            try:
                x, y = float(rect["x_mm"]), float(rect["y_mm"])
                width, depth = float(rect["width_mm"]), float(rect["depth_mm"])
            except (KeyError, TypeError, ValueError):
                raise HandoffError("A staircase stairwell_rect has invalid coordinates or dimensions.")
            if not all(isfinite(value) for value in (x, y, width, depth)) or min(x, y) < 0 or min(width, depth) <= 0:
                raise HandoffError("A staircase stairwell_rect must have a non-negative origin and positive dimensions.")
            for level in stack["levels"][index:index + 2]:
                plate = level["floor_plate"]
                if (x < plate["x_mm"] - 1e-6 or y < plate["y_mm"] - 1e-6 or
                        x + width > plate["x_mm"] + plate["width_mm"] + 1e-6 or
                        y + depth > plate["y_mm"] + plate["depth_mm"] + 1e-6):
                    raise HandoffError("The stairwell opening must fit within both connected floor plates.")
            from staircase_design import generate_staircase_options, StaircaseDesignError
            floor_height = (
                stack["levels"][index + 1]["finished_floor_elevation_mm"]
                - stack["levels"][index]["finished_floor_elevation_mm"]
            )
            try:
                stair_options = generate_staircase_options(
                    floor_height,
                    clear_width_mm=float(stair["clear_width_mm"]),
                    tread_depth_mm=float(stair["tread_depth_mm"]),
                    landing_depth_mm=float(stair["landing_depth_mm"]),
                    dog_leg_newel_gap_mm=float(stair.get("dog_leg_newel_gap_mm", 150)),
                    half_turn_open_well_mm=float(stair.get("half_turn_open_well_mm", 600)),
                    include_types=[str(stair["type"]).casefold()],
                )["options"]
            except (StaircaseDesignError, TypeError, ValueError) as exc:
                raise HandoffError("Staircase geometry preflight failed: " + str(exc)) from exc
            if not stair_options:
                raise HandoffError("No viable native staircase geometry was returned.")
            footprint = stair_options[0]["footprint_mm"]
            if width + 1e-6 < footprint["width_mm"] or depth + 1e-6 < footprint["depth_mm"]:
                raise HandoffError(
                    "The confirmed stairwell rectangle is smaller than the calculated native staircase footprint."
                )
            for void in stack["voids"]:
                if void["upper_level_id"] == upper_id:
                    vr = void["rect"]
                    ox = min(x + width, vr["x_mm"] + vr["width_mm"]) - max(x, vr["x_mm"])
                    oy = min(y + depth, vr["y_mm"] + vr["depth_mm"]) - max(y, vr["y_mm"])
                    if ox > 1e-6 and oy > 1e-6:
                        raise HandoffError("A staircase opening overlaps an open-to-below void.")

    except (BuildingLevelError, FloorPlanError, KeyError, TypeError, ValueError) as exc:
        raise HandoffError("Multi-storey building validation failed: " + str(exc)) from exc

    request_id = uuid.uuid4().hex
    envelope = {
        "schema_version": HANDOFF_SCHEMA, "request_id": request_id, "host_id": host,
        "created_at_utc": datetime.now(timezone.utc).isoformat(), "approved_by_user": True,
        "operation": "create_multistorey_building",
        "building_spec": dict(building_spec), "state": "queued",
    }
    path = root_dir() / "pending" / host / f"{request_id}.json"
    _write_json(path, envelope)
    return {"request_id": request_id, "host_id": host, "status": "queued", "path": str(path)}



def publish_approved_multistorey_mep(
    host_id: str, building_spec: Mapping[str, Any], requested_services: list[str],
    briefs_by_level: Mapping[str, Mapping[str, Any]],
    architectural_approvals_by_level: Mapping[str, bool],
) -> dict:
    """Prepare and queue separately approved MEP sheets for an existing native FreeCAD building."""
    host = _host(host_id)
    if host != "freecad":
        raise HandoffError("Native multi-storey MEP sheet creation is currently implemented only for FreeCAD.")
    if not isinstance(building_spec, Mapping):
        raise HandoffError("The approved multi-storey architectural building specification is required.")
    levels = building_spec.get("levels")
    if not isinstance(levels, list) or len(levels) < 2:
        raise HandoffError("Multi-storey MEP requires at least two individually designed storeys.")
    level_ids = [str(level.get("level_id", "")).strip() for level in levels if isinstance(level, Mapping)]
    if len(level_ids) != len(levels) or any(not item for item in level_ids) or len(set(level_ids)) != len(level_ids):
        raise HandoffError("Every MEP storey must have a unique level_id.")
    expected = set(level_ids)
    if not isinstance(architectural_approvals_by_level, Mapping) or set(architectural_approvals_by_level) != expected:
        raise HandoffError("Explicit architectural approval is required for every storey before MEP generation.")
    if any(architectural_approvals_by_level[key] is not True for key in level_ids):
        raise HandoffError("One or more architectural storey plans has not been approved.")
    if not isinstance(briefs_by_level, Mapping) or set(briefs_by_level) != expected:
        raise HandoffError("An independent MEP brief and design basis is required for every storey.")

    core = Path(__file__).resolve().parent
    if str(core) not in os.sys.path:
        os.sys.path.insert(0, str(core))
    from building_level_stack import assemble_level_stack, BuildingLevelError
    from multistorey_mep import generate_multistorey_mep_auto_layout, MultiStoreyMEPError
    try:
        stack = assemble_level_stack(
            plot=building_spec.get("plot"),
            levels=levels,
            voids=building_spec.get("voids", []),
        )
        plans = {str(level["level_id"]): level.get("floor_plan") for level in levels}
        package = generate_multistorey_mep_auto_layout(
            stack,
            architectural_plans_by_level=plans,
            architectural_approvals_by_level=architectural_approvals_by_level,
            requested_services=requested_services,
            briefs_by_level=briefs_by_level,
        )
    except (BuildingLevelError, MultiStoreyMEPError, KeyError, TypeError, ValueError) as exc:
        raise HandoffError("Multi-storey MEP proposal validation failed: " + str(exc)) from exc
    if package.get("approval_required_before_native_host_write") is not True:
        raise HandoffError("The MEP proposal did not preserve the separate native-write approval gate.")

    request_id = uuid.uuid4().hex
    envelope = {
        "schema_version": HANDOFF_SCHEMA,
        "request_id": request_id,
        "host_id": host,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "approved_by_user": True,
        "mep_approved_by_user": True,
        "operation": "create_multistorey_mep_sheets",
        "architectural_building_spec": dict(building_spec),
        "mep_package": package,
        "state": "queued",
    }
    path = root_dir() / "pending" / host / f"{request_id}.json"
    _write_json(path, envelope)
    return {
        "request_id": request_id,
        "host_id": host,
        "status": "queued",
        "level_count": package["level_count"],
        "sheet_count": package["sheet_count"],
        "path": str(path),
    }



def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True,
        separators=(",", ":"), allow_nan=False,
    ).encode("utf-8")


def _schema_sha256(schema: Mapping[str, Any]) -> str:
    return hashlib.sha256(_canonical(schema)).hexdigest()


def publish_approved_native_action(host_id: str, application_version: str, document_id: str,
                                   tool_id: str, schema_hash: str,
                                   arguments: Mapping[str, Any],
                                   idempotency_key: str | None = None) -> dict:
    """Queue an approved action with durable, cross-process duplicate protection."""
    host = _host(host_id)
    status = connector_status(host, max_age_seconds=30)
    if status is None:
        raise HandoffError("The target native application is not connected or its heartbeat is stale.")
    if status.get("application_version") != application_version:
        raise HandoffError("The connected host version changed; refresh the live tool catalogue.")
    if status.get("document_id") != document_id:
        raise HandoffError("The active native document changed; refresh the host context.")
    tools = status.get("available_native_tools")
    if not isinstance(tools, list):
        raise HandoffError("The connected host has not published live executable native tools.")
    tool = next((item for item in tools if isinstance(item, Mapping)
                 and item.get("tool_id") == tool_id), None)
    if tool is None or tool.get("host") != host:
        raise HandoffError(f"The active host does not advertise native tool {tool_id!r}.")
    schema = tool.get("schema")
    if not isinstance(schema, Mapping):
        raise HandoffError("The advertised native tool has no JSON input schema.")
    actual_hash = _schema_sha256(schema)
    if actual_hash != schema_hash or tool.get("schema_sha256") != actual_hash:
        raise HandoffError("The native tool schema changed after planning; refresh the live tool catalogue.")
    if not isinstance(arguments, Mapping):
        raise HandoffError("Native tool arguments must be an object.")
    from nextai_host_core import _schema_error
    error = _schema_error(dict(arguments), schema)
    if error:
        raise HandoffError("Native action arguments failed live schema validation: " + error)

    read_only = tool.get("read_only") is True
    key = (idempotency_key or uuid.uuid4().hex).strip().lower()
    if len(key) != 32 or any(char not in "0123456789abcdef" for char in key):
        raise HandoffError("Native action idempotency_key must be a 32-character hexadecimal token.")

    fingerprint_payload = {
        "host": host,
        "host_version": application_version,
        "session_id": status.get("session_id", ""),
        "document_id": document_id,
        "tool_id": tool_id,
        "schema_hash": actual_hash,
        "arguments": dict(arguments),
    }
    payload_hash = hashlib.sha256(_canonical(fingerprint_payload)).hexdigest()
    request_id = uuid.uuid4().hex
    envelope = {
        "schema_version": "nextai.native-action.v1",
        "request_id": request_id,
        "operation_id": uuid.uuid4().hex,
        "session_id": status.get("session_id", ""),
        "host_id": host,
        "host_version": application_version,
        "document_id": document_id,
        "tool_id": tool_id,
        "schema_hash": actual_hash,
        "arguments": dict(arguments),
        "approval_required": not read_only,
        "approval_status": "not_required" if read_only else "approved",
        "idempotency_key": key,
        "payload_hash": payload_hash,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "state": "queued",
    }

    native_root = root_dir() / "native-actions"
    idempotency_dir = native_root / "idempotency" / host
    idempotency_dir.mkdir(parents=True, exist_ok=True)
    record_path = idempotency_dir / f"{key}.json"
    envelope_json = json.dumps(envelope, ensure_ascii=False, indent=2, allow_nan=False)
    try:
        descriptor = os.open(str(record_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        try:
            existing = json.loads(record_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise HandoffError("The persisted idempotency record is unreadable; refusing an unsafe retry.") from exc
        if existing.get("payload_hash") != payload_hash:
            raise HandoffError(
                "This idempotency key was already used for a different native action. "
                "Create a new action approval for a distinct operation."
            )
        original_id = str(existing.get("request_id") or "")
        if len(original_id) != 32 or any(char not in "0123456789abcdef" for char in original_id):
            raise HandoffError("The persisted idempotency record contains an invalid request ID.")
        result_path = native_root / "results" / f"{original_id}.json"
        processing_path = native_root / "processing" / host / f"{original_id}.json"
        pending_path = native_root / "pending" / host / f"{original_id}.json"
        if not result_path.exists() and not processing_path.exists() and not pending_path.exists():
            _write_json(pending_path, existing)
        return {
            "request_id": original_id, "host_id": host, "tool_id": tool_id,
            "status": "deduplicated", "path": str(pending_path),
            "idempotency_key": key,
        }

    with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
        stream.write(envelope_json)
        stream.flush()
        os.fsync(stream.fileno())

    pending = native_root / "pending" / host / f"{request_id}.json"
    _write_json(pending, envelope)
    return {
        "request_id": request_id, "host_id": host, "tool_id": tool_id,
        "status": "queued", "path": str(pending), "idempotency_key": key,
    }

def claim_next_native_action(host_id: str, application_version: str,
                             document_id: str, session_id: str) -> tuple[dict, Path] | None:
    """Claim only a fresh action addressed to this exact host process and document."""
    host = _host(host_id)
    status = connector_status(host, max_age_seconds=30)
    if status is None:
        return None
    if (status.get("application_version") != application_version
            or status.get("document_id") != document_id
            or status.get("session_id") != session_id):
        return None
    pending = root_dir() / "native-actions" / "pending" / host
    processing = root_dir() / "native-actions" / "processing" / host
    if not pending.is_dir():
        return None
    processing.mkdir(parents=True, exist_ok=True)
    for path in sorted(pending.glob("*.json")):
        target = processing / path.name
        try:
            os.replace(path, target)
        except OSError:
            continue
        value: dict[str, Any] | None = None
        try:
            value = json.loads(target.read_text(encoding="utf-8"))
            if (value.get("schema_version") != "nextai.native-action.v1"
                    or value.get("host_id") != host
                    or value.get("host_version") != application_version
                    or value.get("document_id") != document_id
                    or value.get("session_id") != session_id
                    or value.get("approval_status") not in {"approved", "not_required"}
                    or (value.get("approval_required") is True and value.get("approval_status") != "approved")):
                raise HandoffError("Native action is stale, unapproved or addressed to another host/document.")
            tools = status.get("available_native_tools")
            tool = next((item for item in (tools or []) if isinstance(item, Mapping)
                         and item.get("tool_id") == value.get("tool_id")), None)
            if tool is None or tool.get("host") != host or tool.get("schema_sha256") != value.get("schema_hash"):
                raise HandoffError("Native action no longer matches the host's live tool registry.")
            from nextai_host_core import _schema_error
            error = _schema_error(value.get("arguments"), tool.get("schema") or {})
            if error:
                raise HandoffError("Native action arguments failed live schema validation: " + error)
            return value, target
        except Exception as exc:
            # Return a rejection result for valid envelopes so the assistant can
            # explain why a request was not executed instead of timing out silently.
            if isinstance(value, dict):
                request_id = str(value.get("request_id") or "")
                operation_id = str(value.get("operation_id") or "")
                if (len(request_id) == 32 and all(c in "0123456789abcdef" for c in request_id)
                        and operation_id):
                    _write_json(root_dir() / "native-actions" / "results" / f"{request_id}.json", {
                        "schema_version": "nextai.native-action-receipt.v1",
                        "request": value,
                        "result": {
                            "request_id": request_id,
                            "operation_id": operation_id,
                            "host_id": host,
                            "status": "rejected",
                            "verified": False,
                            "native_operation": "not_executed",
                            "native_object_ids": [],
                            "error": str(exc),
                            "saved": False,
                            "save_reopen": "not_performed",
                        },
                        "completed_at": datetime.now(timezone.utc).isoformat(),
                    })
            target.unlink(missing_ok=True)
            raise
    return None


def read_native_action_result(request_id: str) -> dict[str, Any] | None:
    """Read a completed local native action receipt without changing it."""
    if (not isinstance(request_id, str) or len(request_id) != 32
            or any(c not in "0123456789abcdef" for c in request_id)):
        return None
    path = root_dir() / "native-actions" / "results" / f"{request_id}.json"
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    return value if isinstance(value, dict) else None


def complete_native_action(envelope: Mapping[str, Any], processing_path: Path,
                           result: Mapping[str, Any]) -> dict:
    request_id = str(envelope.get("request_id", ""))
    host = _host(str(envelope.get("host_id", "")))
    if len(request_id) != 32 or any(c not in "0123456789abcdef" for c in request_id):
        raise HandoffError("Invalid native action request id.")
    if (result.get("request_id") != request_id or result.get("host_id") != host
            or result.get("operation_id") != envelope.get("operation_id")):
        raise HandoffError("Native execution receipt identity does not match the queued request/operation.")
    status = result.get("status")
    if status not in {"succeeded", "failed", "rejected"}:
        raise HandoffError("Native execution receipt status must be succeeded, failed or rejected.")
    if status == "succeeded":
        if result.get("verified") is not True or not str(result.get("native_operation") or "").strip():
            raise HandoffError("A native success receipt must identify and verify the actual host operation.")
        if envelope.get("approval_required") is True:
            object_ids = result.get("native_object_ids")
            if not isinstance(object_ids, list) or not object_ids:
                raise HandoffError("A mutating native success receipt must contain native object identifiers.")
    payload = {
        "schema_version": "nextai.native-action-receipt.v1",
        "request": dict(envelope),
        "result": dict(result),
        "completed_at": datetime.now(timezone.utc).isoformat(),
    }
    _write_json(root_dir() / "native-actions" / "results" / f"{request_id}.json", payload)
    processing_path.unlink(missing_ok=True)
    return payload


def claim_next_floor_plan(host_id: str, operations: tuple[str, ...] = ("create_floor_plan",)) -> tuple[dict, Path] | None:
    host = _host(host_id)
    pending, processing = root_dir() / "pending" / host, root_dir() / "processing" / host
    if not pending.is_dir():
        return None
    processing.mkdir(parents=True, exist_ok=True)
    for path in sorted(pending.glob("*.json")):
        target = processing / path.name
        try:
            os.replace(path, target)
        except OSError:
            continue
        try:
            value = json.loads(target.read_text(encoding="utf-8"))
            if (value.get("schema_version") != HANDOFF_SCHEMA or value.get("host_id") != host
                    or value.get("approved_by_user") is not True
                    or value.get("operation") not in set(operations)):
                raise HandoffError("Pending plan failed the native approval contract.")
            return value, target
        except Exception:
            target.unlink(missing_ok=True)
            raise
    return None

def complete_floor_plan(envelope: Mapping[str, Any], processing_path: Path, result: Mapping[str, Any]) -> dict:
    request_id = str(envelope.get("request_id", ""))
    if len(request_id) != 32 or any(c not in "0123456789abcdef" for c in request_id):
        raise HandoffError("Invalid native handoff request id.")
    payload = {
        "schema_version": HANDOFF_SCHEMA, "request_id": request_id,
        "host_id": str(envelope.get("host_id", "")),
        "completed_at_utc": datetime.now(timezone.utc).isoformat(), "result": dict(result),
    }
    _write_json(root_dir() / "results" / f"{request_id}.json", payload)
    processing_path.unlink(missing_ok=True)
    return payload
