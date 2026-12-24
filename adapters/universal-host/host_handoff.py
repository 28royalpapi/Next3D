"""Per-user handoff between standalone NextAI and native CAD/BIM add-ins."""
from __future__ import annotations
from datetime import datetime, timezone
import json, os, uuid
from math import isfinite
from pathlib import Path
from typing import Any, Mapping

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
                           native_ui_catalog: Mapping[str, Any] | None = None) -> dict:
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
    status = {
        "schema_version": HANDOFF_SCHEMA, "host_id": host,
        "product_name": str(product_name)[:120], "application_version": str(application_version)[:80],
        "adapter_id": str(adapter_id)[:120], "adapter_version": str(adapter_version)[:80],
        "operating_system": "windows", "status": "connected" if connected else "disconnected",
        "native_ui_catalog": dict(native_ui_catalog) if connected and native_ui_catalog is not None else None,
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
