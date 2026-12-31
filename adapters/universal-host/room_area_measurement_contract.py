"""Shared validation for allocated and native net room-area receipts."""
from __future__ import annotations

import math
from typing import Any, Iterable, Mapping

MEASURED_STATUSES = {"verified_from_native_host", "boundary_derived_from_native_geometry"}
PENDING_STATUS = "pending_host_geometry_readback"
UNSUPPORTED_STATUS = "not_supported_for_this_host"


class RoomAreaMeasurementError(ValueError):
    """Raised when a receipt confuses allocated area with native net area."""


def validate_room_area_measurements(expected_room_ids: Iterable[str], measurements: Iterable[Mapping[str, Any]], host_id: str) -> dict[str, Any]:
    expected = [str(room_id).strip() for room_id in expected_room_ids]
    if not expected or any(not room_id for room_id in expected):
        raise RoomAreaMeasurementError("Expected room IDs must be non-empty.")
    if len(set(expected)) != len(expected):
        raise RoomAreaMeasurementError("Expected room IDs must be unique.")
    host = str(host_id).strip().casefold()
    if host not in {"autocad", "revit", "freecad", "bimcraft"}:
        raise RoomAreaMeasurementError("Unsupported native host_id.")
    by_room: dict[str, dict[str, Any]] = {}
    for raw in measurements:
        if not isinstance(raw, Mapping):
            raise RoomAreaMeasurementError("Each room-area measurement must be an object.")
        room_id = str(raw.get("room_id") or "").strip()
        if room_id not in expected:
            raise RoomAreaMeasurementError(f"Unknown room_id '{room_id}'.")
        if room_id in by_room:
            raise RoomAreaMeasurementError(f"Duplicate native area measurement for room '{room_id}'.")
        allocated = raw.get("allocated_rectangle_area_m2")
        if not isinstance(allocated, (int, float)) or not math.isfinite(float(allocated)) or float(allocated) <= 0:
            raise RoomAreaMeasurementError(f"Room '{room_id}' requires a positive allocated_rectangle_area_m2.")
        native = raw.get("native_net_area_m2")
        status = str(raw.get("native_net_area_status") or "")
        basis = str(raw.get("measurement_basis") or "").strip()
        native_id = str(raw.get("native_element_id") or "").strip()
        refs = raw.get("native_boundary_references") or []
        if not isinstance(refs, list) or any(not str(value).strip() for value in refs):
            raise RoomAreaMeasurementError(f"Room '{room_id}' has invalid native_boundary_references.")
        if status in MEASURED_STATUSES:
            if not isinstance(native, (int, float)) or not math.isfinite(float(native)) or float(native) <= 0:
                raise RoomAreaMeasurementError(f"Measured room '{room_id}' requires positive native_net_area_m2.")
            if not native_id or not refs or not basis:
                raise RoomAreaMeasurementError(f"Measured room '{room_id}' requires native identity, boundary references and basis.")
        elif status == PENDING_STATUS:
            if native is not None or not basis:
                raise RoomAreaMeasurementError(f"Pending room '{room_id}' must keep native_net_area_m2 null and state its basis.")
        elif status == UNSUPPORTED_STATUS:
            if native is not None or not basis or not str(raw.get("measurement_limitation") or "").strip():
                raise RoomAreaMeasurementError(f"Unsupported room '{room_id}' requires a limitation and null native area.")
        else:
            raise RoomAreaMeasurementError(f"Unknown native_net_area_status '{status}' for room '{room_id}'.")
        normalized = dict(raw)
        normalized.update({
            "host_id": host, "room_id": room_id,
            "allocated_rectangle_area_m2": round(float(allocated), 4),
            "native_net_area_m2": None if native is None else round(float(native), 4),
            "native_element_id": native_id or None,
            "native_boundary_references": [str(value) for value in refs],
        })
        by_room[room_id] = normalized
    missing = [room_id for room_id in expected if room_id not in by_room]
    if missing:
        raise RoomAreaMeasurementError("Missing one room-area measurement for: " + ", ".join(missing))
    ordered = [by_room[room_id] for room_id in expected]
    measured = sum(row["native_net_area_status"] in MEASURED_STATUSES for row in ordered)
    return {
        "schema_version": "nextai.room-area-measurement.v1", "host_id": host,
        "expected_room_count": len(expected), "measured_room_count": measured,
        "pending_room_count": sum(row["native_net_area_status"] == PENDING_STATUS for row in ordered),
        "unsupported_room_count": sum(row["native_net_area_status"] == UNSUPPORTED_STATUS for row in ordered),
        "status": "complete" if measured == len(expected) else "pending_native_room_area_readback",
        "room_area_measurements": ordered,
    }
