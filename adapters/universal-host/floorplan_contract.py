"""Host-neutral residential floor-plan specification and geometry checks.

Coordinates are millimetres from the lower-left building-envelope origin.
Host adapters translate this contract into their own native drawing/BIM objects.
"""
from __future__ import annotations

from typing import Any, Mapping
import math

SCHEMA_VERSION = "1.0.0"
MAX_ROOMS = 500
MIN_ROOM_EDGE_MM = 900.0
MAX_BUILDING_EDGE_MM = 100_000.0


class FloorPlanError(ValueError):
    pass


def _number(value: Any, name: str, minimum: float, maximum: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise FloorPlanError(f"{name} must be a number.")
    result = float(value)
    if not math.isfinite(result) or not minimum <= result <= maximum:
        raise FloorPlanError(f"{name} must be between {minimum:g} and {maximum:g} mm.")
    return result


def _clean_grid(grid: Any, width: float, depth: float) -> dict[str, dict[str, float]] | None:
    if grid is None:
        return None
    if not isinstance(grid, Mapping):
        raise FloorPlanError("grid must be an object with x_axes and y_axes.")
    result: dict[str, dict[str, float]] = {}
    for name, limit in (("x_axes", width), ("y_axes", depth)):
        axes = grid.get(name)
        if not isinstance(axes, list) or len(axes) < 2:
            raise FloorPlanError(f"grid.{name} must contain at least two labelled axes.")
        cleaned: dict[str, float] = {}
        positions: list[float] = []
        for index, axis in enumerate(axes):
            if not isinstance(axis, Mapping):
                raise FloorPlanError(f"grid.{name}[{index}] must be an object.")
            axis_id = str(axis.get("id", "")).strip()
            if not axis_id or axis_id in cleaned:
                raise FloorPlanError(f"grid.{name}[{index}].id must be non-empty and unique.")
            offset = _number(axis.get("coordinate_mm"), f"grid.{name}[{index}].coordinate_mm", 0, limit)
            cleaned[axis_id] = offset
            positions.append(offset)
        if any(b <= a for a, b in zip(positions, positions[1:])):
            raise FloorPlanError(f"grid.{name} coordinates must be strictly increasing.")
        result[name] = cleaned
    return result


def _grid_room_rectangle(grid: dict[str, dict[str, float]], reference: Mapping[str, Any], index: int) -> dict[str, float]:
    required = ("x_start", "x_end", "y_start", "y_end")
    if any(not str(reference.get(key, "")).strip() for key in required):
        raise FloorPlanError(f"rooms[{index}].grid_ref must provide x_start, x_end, y_start and y_end.")
    x_axes, y_axes = grid["x_axes"], grid["y_axes"]
    try:
        x1, x2 = x_axes[str(reference["x_start"])], x_axes[str(reference["x_end"])]
        y1, y2 = y_axes[str(reference["y_start"])], y_axes[str(reference["y_end"])]
    except KeyError as exc:
        raise FloorPlanError(f"rooms[{index}].grid_ref refers to an undefined grid axis: {exc.args[0]}.") from exc
    if x2 <= x1 or y2 <= y1:
        raise FloorPlanError(f"rooms[{index}].grid_ref end axes must be after start axes.")
    return {"x_mm": x1, "y_mm": y1, "width_mm": x2 - x1, "depth_mm": y2 - y1}


def validate_floor_plan(spec: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(spec, Mapping) or spec.get("schema_version") != SCHEMA_VERSION:
        raise FloorPlanError(f"Floor-plan schema_version must be {SCHEMA_VERSION}.")
    if spec.get("units") != "mm":
        raise FloorPlanError("Floor-plan coordinates and dimensions must be explicitly supplied in millimetres.")
    envelope = spec.get("envelope")
    if not isinstance(envelope, Mapping):
        raise FloorPlanError("A building envelope is required.")
    width = _number(envelope.get("width_mm"), "envelope.width_mm", 1_500, MAX_BUILDING_EDGE_MM)
    depth = _number(envelope.get("depth_mm"), "envelope.depth_mm", 1_500, MAX_BUILDING_EDGE_MM)
    wall_height = _number(spec.get("wall_height_mm"), "wall_height_mm", 2_000, 10_000)
    wall_thickness = _number(spec.get("wall_thickness_mm"), "wall_thickness_mm", 50, 1_000)
    grid = _clean_grid(spec.get("grid"), width, depth)
    rooms = spec.get("rooms")
    if not isinstance(rooms, list) or not 1 <= len(rooms) <= MAX_ROOMS:
        raise FloorPlanError(f"rooms must be a list containing 1 to {MAX_ROOMS} rooms.")

    cleaned = []
    ids = set()
    for index, room in enumerate(rooms):
        if not isinstance(room, Mapping):
            raise FloorPlanError(f"rooms[{index}] must be an object.")
        room_id = str(room.get("id", f"room-{index + 1}")).strip()
        name = str(room.get("name", "")).strip()
        if not room_id or room_id in ids:
            raise FloorPlanError(f"rooms[{index}].id must be non-empty and unique.")
        ids.add(room_id)
        if not name or len(name) > 80:
            raise FloorPlanError(f"rooms[{index}].name must contain 1 to 80 characters.")
        rect = room.get("rect")
        grid_ref = room.get("grid_ref")
        if rect is None and isinstance(grid_ref, Mapping):
            if grid is None:
                raise FloorPlanError(f"rooms[{index}].grid_ref requires a top-level grid definition.")
            rect = _grid_room_rectangle(grid, grid_ref, index)
        if not isinstance(rect, Mapping):
            raise FloorPlanError(f"rooms[{index}] requires rect or grid_ref geometry.")
        x = _number(rect.get("x_mm"), f"rooms[{index}].rect.x_mm", 0, width)
        y = _number(rect.get("y_mm"), f"rooms[{index}].rect.y_mm", 0, depth)
        room_width = _number(rect.get("width_mm"), f"rooms[{index}].rect.width_mm", MIN_ROOM_EDGE_MM, width)
        room_depth = _number(rect.get("depth_mm"), f"rooms[{index}].rect.depth_mm", MIN_ROOM_EDGE_MM, depth)
        if grid_ref is not None:
            if not isinstance(grid_ref, Mapping) or grid is None:
                raise FloorPlanError(f"rooms[{index}].grid_ref must be an object and requires a top-level grid.")
            resolved = _grid_room_rectangle(grid, grid_ref, index)
            for key, value in resolved.items():
                if abs(float(rect.get(key, value)) - value) > 1.0:
                    raise FloorPlanError(f"rooms[{index}] rect disagrees with its grid_ref by more than 1 mm.")
        if x + room_width > width + 1e-6 or y + room_depth > depth + 1e-6:
            raise FloorPlanError(f"Room '{name}' extends outside the building envelope.")
        space_type = str(room.get("space_type", room.get("room_type", "room"))).strip().casefold() or "room"
        if len(space_type) > 40:
            raise FloorPlanError(f"rooms[{index}].space_type must contain 1 to 40 characters.")
        adjacent_to = room.get("adjacent_to", [])
        if not isinstance(adjacent_to, list) or any(not str(value).strip() for value in adjacent_to):
            raise FloorPlanError(f"rooms[{index}].adjacent_to must be an array of names or IDs.")
        if len({str(value).casefold() for value in adjacent_to}) != len(adjacent_to):
            raise FloorPlanError(f"rooms[{index}].adjacent_to contains duplicate references.")
        is_entry = room.get("is_entry", False)
        if not isinstance(is_entry, bool):
            raise FloorPlanError(f"rooms[{index}].is_entry must be boolean.")
        area_m2 = room_width * room_depth / 1_000_000
        area_fields: dict[str, float | None] = {}
        for key in ("target_area_m2", "min_area_m2", "max_area_m2"):
            raw = room.get(key)
            if raw is None:
                area_fields[key] = None
                continue
            value = _number(raw, f"rooms[{index}].{key}", 0.01, 1_000_000)
            area_fields[key] = value
        if area_fields["min_area_m2"] is not None and area_m2 + 1e-6 < area_fields["min_area_m2"]:
            raise FloorPlanError(f"Room '{name}' is below its requested minimum area.")
        if area_fields["max_area_m2"] is not None and area_m2 - 1e-6 > area_fields["max_area_m2"]:
            raise FloorPlanError(f"Room '{name}' exceeds its requested maximum area.")
        if (area_fields["min_area_m2"] is not None and area_fields["max_area_m2"] is not None and
                area_fields["min_area_m2"] > area_fields["max_area_m2"]):
            raise FloorPlanError(f"Room '{name}' has min_area_m2 greater than max_area_m2.")
        cleaned.append({
            "id": room_id,
            "name": name,
            "space_type": space_type,
            "is_entry": is_entry,
            "adjacent_to": [str(value).strip() for value in adjacent_to],
            "target_area_m2": area_fields["target_area_m2"],
            "min_area_m2": area_fields["min_area_m2"],
            "max_area_m2": area_fields["max_area_m2"],
            "rect": {"x_mm": x, "y_mm": y, "width_mm": room_width, "depth_mm": room_depth},
            "dimension_status": str(room.get("dimension_status", "proposed")),
            **({"grid_ref": {key: str(grid_ref[key]) for key in ("x_start", "x_end", "y_start", "y_end")}} if isinstance(grid_ref, Mapping) else {}),
        })

    for i, a in enumerate(cleaned):
        ra = a["rect"]
        for b in cleaned[i + 1:]:
            rb = b["rect"]
            overlap_x = min(ra["x_mm"] + ra["width_mm"], rb["x_mm"] + rb["width_mm"]) - max(ra["x_mm"], rb["x_mm"])
            overlap_y = min(ra["y_mm"] + ra["depth_mm"], rb["y_mm"] + rb["depth_mm"]) - max(ra["y_mm"], rb["y_mm"])
            if overlap_x > 1e-6 and overlap_y > 1e-6:
                raise FloorPlanError(f"Rooms '{a['name']}' and '{b['name']}' overlap.")

    openings = spec.get("openings", [])
    if not isinstance(openings, list) or len(openings) > 120:
        raise FloorPlanError("openings must be a list of at most 120 items.")
    cleaned_openings = []
    for index, opening in enumerate(openings):
        if not isinstance(opening, Mapping):
            raise FloorPlanError(f"openings[{index}] must be an object.")
        kind = str(opening.get("kind", "")).casefold()
        if kind not in {"door", "window"}:
            raise FloorPlanError(f"openings[{index}].kind must be door or window.")
        width_mm = _number(opening.get("width_mm"), f"openings[{index}].width_mm", 300, 4_000)
        cleaned_openings.append({
            "id": str(opening.get("id", f"opening-{index + 1}")),
            "kind": kind,
            "width_mm": width_mm,
            "room_id": str(opening.get("room_id", "")),
            "wall": str(opening.get("wall", "")).casefold(),
            "offset_mm": _number(opening.get("offset_mm", 0), f"openings[{index}].offset_mm", 0, max(width, depth)),
            "dimension_status": str(opening.get("dimension_status", "proposed")),
        })

    return {
        "schema_version": SCHEMA_VERSION,
        "units": "mm",
        "building_name": str(spec.get("building_name", "NextAI Residential Plan"))[:120],
        "building_type": str(spec.get("building_type", "residential")),
        "storey_name": str(spec.get("storey_name", "Ground Floor"))[:80],
        "envelope": {"width_mm": width, "depth_mm": depth},
        "wall_height_mm": wall_height,
        "wall_thickness_mm": wall_thickness,
        "rooms": cleaned,
        **({"grid": {
            "x_axes": [{"id": key, "coordinate_mm": value} for key, value in _clean_grid(spec.get("grid"), width, depth)["x_axes"].items()],
            "y_axes": [{"id": key, "coordinate_mm": value} for key, value in _clean_grid(spec.get("grid"), width, depth)["y_axes"].items()],
        }} if grid is not None else {}),
        "openings": cleaned_openings,
        "design_status": str(spec.get("design_status", "proposed")),
    }


def wall_segments(spec: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Return unique exterior and partition wall centre-lines for the approved rectangles."""
    plan = validate_floor_plan(spec)
    width = plan["envelope"]["width_mm"]
    depth = plan["envelope"]["depth_mm"]
    segments: dict[tuple[int, int, int, int], dict[str, Any]] = {}

    def add(a: tuple[float, float], b: tuple[float, float], kind: str) -> None:
        p1 = (round(a[0], 3), round(a[1], 3))
        p2 = (round(b[0], 3), round(b[1], 3))
        if p1 == p2:
            return
        ordered = sorted((p1, p2))
        key = tuple(round(v * 1000) for point in ordered for v in point)
        segments.setdefault(key, {"start_mm": list(p1), "end_mm": list(p2), "kind": kind})

    # Exterior envelope is a continuous loop.
    add((0, 0), (width, 0), "exterior")
    add((width, 0), (width, depth), "exterior")
    add((width, depth), (0, depth), "exterior")
    add((0, depth), (0, 0), "exterior")

    # Room boundaries create editable interior partitions. Perimeter-coincident
    # edges are already represented by the exterior loop.
    for room in plan["rooms"]:
        r = room["rect"]
        x, y, w, d = r["x_mm"], r["y_mm"], r["width_mm"], r["depth_mm"]
        edges = [
            ((x, y), (x + w, y)),
            ((x + w, y), (x + w, y + d)),
            ((x + w, y + d), (x, y + d)),
            ((x, y + d), (x, y)),
        ]
        for a, b in edges:
            on_perimeter = (
                (abs(a[1]) < 1e-6 and abs(b[1]) < 1e-6)
                or (abs(a[0] - width) < 1e-6 and abs(b[0] - width) < 1e-6)
                or (abs(a[1] - depth) < 1e-6 and abs(b[1] - depth) < 1e-6)
                or (abs(a[0]) < 1e-6 and abs(b[0]) < 1e-6)
            )
            if not on_perimeter:
                add(a, b, "partition")
    return list(segments.values())


def plan_metrics(spec: Mapping[str, Any]) -> dict[str, Any]:
    plan = validate_floor_plan(spec)
    rooms = plan["rooms"]
    areas = {
        room["id"]: round(room["rect"]["width_mm"] * room["rect"]["depth_mm"] / 1_000_000, 3)
        for room in rooms
    }
    return {
        "room_count": len(rooms),
        "wall_segment_count": len(wall_segments(plan)),
        "room_areas_m2": areas,
        "total_room_area_m2": round(sum(areas.values()), 3),
        "envelope_area_m2": round(
            plan["envelope"]["width_mm"] * plan["envelope"]["depth_mm"] / 1_000_000, 3
        ),
    }
