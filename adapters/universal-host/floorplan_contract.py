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


def _cross(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _point_on_segment(point: tuple[float, float], start: tuple[float, float], end: tuple[float, float]) -> bool:
    if abs(_cross(start, end, point)) > 1e-6:
        return False
    return (
        min(start[0], end[0]) - 1e-6 <= point[0] <= max(start[0], end[0]) + 1e-6
        and min(start[1], end[1]) - 1e-6 <= point[1] <= max(start[1], end[1]) + 1e-6
    )


def _segments_intersect(
    a: tuple[float, float], b: tuple[float, float],
    c: tuple[float, float], d: tuple[float, float],
) -> bool:
    o1, o2 = _cross(a, b, c), _cross(a, b, d)
    o3, o4 = _cross(c, d, a), _cross(c, d, b)
    if ((o1 > 1e-6 and o2 < -1e-6) or (o1 < -1e-6 and o2 > 1e-6)) and (
        (o3 > 1e-6 and o4 < -1e-6) or (o3 < -1e-6 and o4 > 1e-6)
    ):
        return True
    return (
        _point_on_segment(c, a, b) or _point_on_segment(d, a, b)
        or _point_on_segment(a, c, d) or _point_on_segment(b, c, d)
    )


def _segments_properly_cross(
    a: tuple[float, float], b: tuple[float, float],
    c: tuple[float, float], d: tuple[float, float],
) -> bool:
    o1, o2 = _cross(a, b, c), _cross(a, b, d)
    o3, o4 = _cross(c, d, a), _cross(c, d, b)
    return (
        ((o1 > 1e-6 and o2 < -1e-6) or (o1 < -1e-6 and o2 > 1e-6))
        and ((o3 > 1e-6 and o4 < -1e-6) or (o3 < -1e-6 and o4 > 1e-6))
    )


def _clean_boundary_polygon(
    raw: Any, width: float, depth: float,
) -> list[dict[str, float]] | None:
    if raw is None:
        return None
    if not isinstance(raw, list) or not 3 <= len(raw) <= 200:
        raise FloorPlanError("envelope.boundary_polygon_mm must contain 3 to 200 vertices.")
    points: list[tuple[float, float]] = []
    for index, point in enumerate(raw):
        if isinstance(point, Mapping):
            px = point.get("x_mm")
            py = point.get("y_mm")
        elif isinstance(point, (list, tuple)) and len(point) == 2:
            px, py = point
        else:
            raise FloorPlanError(
                f"envelope.boundary_polygon_mm[{index}] must be [x_mm, y_mm] or an object with x_mm/y_mm."
            )
        x = _number(px, f"envelope.boundary_polygon_mm[{index}].x_mm", 0, width)
        y = _number(py, f"envelope.boundary_polygon_mm[{index}].y_mm", 0, depth)
        points.append((x, y))
    if len(points) > 3 and points[0] == points[-1]:
        points.pop()
    if len(points) < 3:
        raise FloorPlanError("The building footprint polygon needs at least three distinct vertices.")
    if any(points[i] == points[(i + 1) % len(points)] for i in range(len(points))):
        raise FloorPlanError("The building footprint polygon cannot contain zero-length edges.")
    count = len(points)
    for i in range(count):
        a, b = points[i], points[(i + 1) % count]
        for j in range(i + 1, count):
            if j == i or j == (i + 1) % count or i == (j + 1) % count:
                continue
            c, d = points[j], points[(j + 1) % count]
            if _segments_intersect(a, b, c, d):
                raise FloorPlanError("The building footprint polygon must be simple and cannot self-intersect.")
    signed_twice_area = sum(
        points[i][0] * points[(i + 1) % count][1]
        - points[(i + 1) % count][0] * points[i][1]
        for i in range(count)
    )
    if abs(signed_twice_area) <= 1.0:
        raise FloorPlanError("The building footprint polygon must enclose a positive area.")
    if signed_twice_area < 0:
        points.reverse()
    return [{"x_mm": x, "y_mm": y} for x, y in points]


def _point_in_or_on_polygon(point: tuple[float, float], polygon: list[dict[str, float]]) -> bool:
    vertices = [(item["x_mm"], item["y_mm"]) for item in polygon]
    inside = False
    for index, start in enumerate(vertices):
        end = vertices[(index + 1) % len(vertices)]
        if _point_on_segment(point, start, end):
            return True
        x1, y1 = start
        x2, y2 = end
        if (y1 > point[1]) != (y2 > point[1]):
            crossing_x = x1 + (point[1] - y1) * (x2 - x1) / (y2 - y1)
            if crossing_x > point[0]:
                inside = not inside
    return inside


def _rect_inside_polygon(
    x: float, y: float, width: float, depth: float,
    polygon: list[dict[str, float]],
) -> bool:
    corners = [
        (x, y), (x + width, y), (x + width, y + depth), (x, y + depth),
    ]
    samples = corners + [
        ((corners[i][0] + corners[(i + 1) % 4][0]) / 2,
         (corners[i][1] + corners[(i + 1) % 4][1]) / 2)
        for i in range(4)
    ] + [(x + width / 2, y + depth / 2)]
    if not all(_point_in_or_on_polygon(point, polygon) for point in samples):
        return False
    boundary = [(item["x_mm"], item["y_mm"]) for item in polygon]
    rect_edges = [(corners[i], corners[(i + 1) % 4]) for i in range(4)]
    for a, b in rect_edges:
        for index, c in enumerate(boundary):
            d = boundary[(index + 1) % len(boundary)]
            if _segments_properly_cross(a, b, c, d):
                return False
    return True


def _segment_lies_on_polygon_edge(
    a: tuple[float, float], b: tuple[float, float], polygon: list[dict[str, float]],
) -> bool:
    vertices = [(item["x_mm"], item["y_mm"]) for item in polygon]
    return any(
        _point_on_segment(a, vertices[index], vertices[(index + 1) % len(vertices)])
        and _point_on_segment(b, vertices[index], vertices[(index + 1) % len(vertices)])
        for index in range(len(vertices))
    )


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
    boundary_polygon = _clean_boundary_polygon(envelope.get("boundary_polygon_mm"), width, depth)
    wall_height = _number(spec.get("wall_height_mm"), "wall_height_mm", 2_000, 10_000)
    plot = spec.get("plot")
    floor_plate = spec.get("floor_plate")
    cleaned_plot = None
    cleaned_floor_plate = None
    if plot is not None or floor_plate is not None:
        if not isinstance(plot, Mapping) or not isinstance(floor_plate, Mapping):
            raise FloorPlanError("plot and floor_plate must be supplied together for a site-fitted building.")
        plot_width = _number(plot.get("width_mm"), "plot.width_mm", 1_500, MAX_BUILDING_EDGE_MM)
        plot_depth = _number(plot.get("depth_mm"), "plot.depth_mm", 1_500, MAX_BUILDING_EDGE_MM)
        plate_x = _number(floor_plate.get("x_mm"), "floor_plate.x_mm", 0, MAX_BUILDING_EDGE_MM)
        plate_y = _number(floor_plate.get("y_mm"), "floor_plate.y_mm", 0, MAX_BUILDING_EDGE_MM)
        plate_width = _number(floor_plate.get("width_mm"), "floor_plate.width_mm", 1_500, MAX_BUILDING_EDGE_MM)
        plate_depth = _number(floor_plate.get("depth_mm"), "floor_plate.depth_mm", 1_500, MAX_BUILDING_EDGE_MM)
        if abs(plate_width - width) > 1.0 or abs(plate_depth - depth) > 1.0:
            raise FloorPlanError("The single-storey floor_plate width/depth must match the floor-plan envelope.")
        if plate_x + plate_width > plot_width + 1.0 or plate_y + plate_depth > plot_depth + 1.0:
            raise FloorPlanError("The building floor plate extends outside the measured plot boundary.")
        cleaned_plot = {"width_mm": plot_width, "depth_mm": plot_depth}
        cleaned_floor_plate = {
            "x_mm": plate_x, "y_mm": plate_y,
            "width_mm": plate_width, "depth_mm": plate_depth,
        }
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
        if boundary_polygon is not None and not _rect_inside_polygon(
            x, y, room_width, room_depth, boundary_polygon
        ):
            raise FloorPlanError(
                f"Room '{name}' lies outside or crosses the irregular building footprint boundary."
            )
        space_type = str(room.get("space_type", room.get("room_type", "room"))).strip().casefold() or "room"
        if len(space_type) > 40:
            raise FloorPlanError(f"rooms[{index}].space_type must contain 1 to 40 characters.")
        ensuite_for_room_id = room.get("ensuite_for_room_id")
        if ensuite_for_room_id is not None:
            ensuite_for_room_id = str(ensuite_for_room_id).strip()
            if not ensuite_for_room_id or ensuite_for_room_id == room_id:
                raise FloorPlanError(f"rooms[{index}].ensuite_for_room_id must reference a different bedroom room ID.")
            if space_type not in {"ensuite", "ensuite_bathroom"} and "ensuite" not in name.casefold():
                raise FloorPlanError(f"rooms[{index}].ensuite_for_room_id is only valid on an en-suite room.")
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
        if area_fields["target_area_m2"] is not None:
            target = area_fields["target_area_m2"]
            tolerance = max(0.25, target * 0.05)
            if abs(area_m2 - target) > tolerance:
                raise FloorPlanError(
                    f"Room '{name}' area is outside its requested target area tolerance."
                )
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
            "ensuite_for_room_id": ensuite_for_room_id,
            **({"grid_ref": {key: str(grid_ref[key]) for key in ("x_start", "x_end", "y_start", "y_end")}} if isinstance(grid_ref, Mapping) else {}),
        })

    room_lookup = {room["id"]: room for room in cleaned}
    for room in cleaned:
        served_bedroom_id = room.get("ensuite_for_room_id")
        if served_bedroom_id is None:
            continue
        served_bedroom = room_lookup.get(served_bedroom_id)
        if served_bedroom is None:
            raise FloorPlanError(
                f"En-suite '{room['name']}' references unknown bedroom '{served_bedroom_id}'."
            )
        if served_bedroom.get("space_type") not in {"bedroom", "master_bedroom"}:
            raise FloorPlanError(
                f"En-suite '{room['name']}' must reference a bedroom, not '{served_bedroom['name']}'."
            )

    for i, a in enumerate(cleaned):
        ra = a["rect"]
        for b in cleaned[i + 1:]:
            rb = b["rect"]
            overlap_x = min(ra["x_mm"] + ra["width_mm"], rb["x_mm"] + rb["width_mm"]) - max(ra["x_mm"], rb["x_mm"])
            overlap_y = min(ra["y_mm"] + ra["depth_mm"], rb["y_mm"] + rb["depth_mm"]) - max(ra["y_mm"], rb["y_mm"])
            if overlap_x > 1e-6 and overlap_y > 1e-6:
                raise FloorPlanError(f"Rooms '{a['name']}' and '{b['name']}' overlap.")

    # Resolve adjacency declarations to actual room boundaries. A room
    # relationship cannot be satisfied merely because two labels mention one
    # another; the rectangles must share a non-zero length edge.
    for room in cleaned:
        for reference in room["adjacent_to"]:
            matches = [
                candidate for candidate in cleaned
                if reference.casefold() in {
                    candidate["id"].casefold(), candidate["name"].casefold()
                }
            ]
            if not matches:
                raise FloorPlanError(
                    f"Room '{room['name']}' refers to unknown adjacent room '{reference}'."
                )
            if len(matches) > 1:
                raise FloorPlanError(
                    f"Room '{room['name']}' adjacency '{reference}' is ambiguous; use a unique room ID."
                )
            other = matches[0]
            if other["id"] == room["id"]:
                raise FloorPlanError(f"Room '{room['name']}' cannot be adjacent to itself.")
            a, b = room["rect"], other["rect"]
            overlap_x = min(a["x_mm"] + a["width_mm"], b["x_mm"] + b["width_mm"]) - max(a["x_mm"], b["x_mm"])
            overlap_y = min(a["y_mm"] + a["depth_mm"], b["y_mm"] + b["depth_mm"]) - max(a["y_mm"], b["y_mm"])
            vertical_touch = (
                abs((a["x_mm"] + a["width_mm"]) - b["x_mm"]) <= 1.0
                or abs((b["x_mm"] + b["width_mm"]) - a["x_mm"]) <= 1.0
            ) and overlap_y > 1.0
            horizontal_touch = (
                abs((a["y_mm"] + a["depth_mm"]) - b["y_mm"]) <= 1.0
                or abs((b["y_mm"] + b["depth_mm"]) - a["y_mm"]) <= 1.0
            ) and overlap_x > 1.0
            if not (vertical_touch or horizontal_touch):
                raise FloorPlanError(
                    f"Rooms '{room['name']}' and '{other['name']}' are declared adjacent but do not share a wall boundary."
                )

    openings = spec.get("openings", [])
    if not isinstance(openings, list) or len(openings) > 120:
        raise FloorPlanError("openings must be a list of at most 120 items.")
    cleaned_openings = []
    opening_ids = set()
    opening_intervals: dict[tuple[str, str, float], list[tuple[float, float, str]]] = {}
    room_by_id = {room["id"]: room for room in cleaned}
    for index, opening in enumerate(openings):
        if not isinstance(opening, Mapping):
            raise FloorPlanError(f"openings[{index}] must be an object.")
        kind = str(opening.get("kind", "")).casefold()
        if kind not in {"door", "window"}:
            raise FloorPlanError(f"openings[{index}].kind must be door or window.")
        default_preset = "Simple door" if kind == "door" else "Fixed"
        preset = str(opening.get("preset", default_preset)).strip()
        allowed_presets = (
            {"Simple door", "Glass door", "Sliding door"}
            if kind == "door"
            else {"Fixed", "Open 1-pane", "Open 2-pane", "Sash 2-pane",
                  "Sliding 2-pane", "Sliding 4-pane", "Awning", "Opening only"}
        )
        if preset not in allowed_presets:
            raise FloorPlanError(
                f"openings[{index}].preset '{preset}' is not a supported {kind} type."
            )
        opening_id = str(opening.get("id", f"opening-{index + 1}")).strip()
        if not opening_id or opening_id in opening_ids:
            raise FloorPlanError(f"openings[{index}].id must be non-empty and unique.")
        opening_ids.add(opening_id)
        room_id = str(opening.get("room_id", "")).strip()
        if room_id not in room_by_id:
            raise FloorPlanError(f"openings[{index}].room_id must reference an existing room.")
        wall = str(opening.get("wall", "")).casefold()
        if wall not in {"north", "south", "east", "west"}:
            raise FloorPlanError(f"openings[{index}].wall must be north, south, east or west.")
        width_mm = _number(opening.get("width_mm"), f"openings[{index}].width_mm", 300, 4_000)
        height_mm = _number(opening.get("height_mm"), f"openings[{index}].height_mm", 300, wall_height)
        sill_raw = opening.get("sill_height_mm", 0 if kind == "door" else None)
        if sill_raw is None:
            raise FloorPlanError(f"openings[{index}].sill_height_mm is required for a window.")
        sill_height_mm = _number(sill_raw, f"openings[{index}].sill_height_mm", 0, wall_height)
        if kind == "door" and sill_height_mm > 1e-6:
            raise FloorPlanError(f"openings[{index}] door sill_height_mm must be zero.")
        if sill_height_mm + height_mm > wall_height + 1e-6:
            raise FloorPlanError(f"openings[{index}] extends above the wall height.")
        room = room_by_id[room_id]
        rect = room["rect"]
        if wall in {"north", "south"}:
            edge_length = rect["width_mm"]
            edge_coordinate = rect["y_mm"] + (rect["depth_mm"] if wall == "north" else 0.0)
            axis = "horizontal"
        else:
            edge_length = rect["depth_mm"]
            edge_coordinate = rect["x_mm"] + (rect["width_mm"] if wall == "east" else 0.0)
            axis = "vertical"
        offset_mm = _number(
            opening.get("offset_mm"),
            f"openings[{index}].offset_mm",
            0,
            edge_length,
        )
        if offset_mm + width_mm > edge_length + 1e-6:
            raise FloorPlanError(
                f"Opening '{opening_id}' extends beyond the {wall} wall of room '{room['name']}'."
            )
        interval_key = (room_id, axis, round(edge_coordinate, 3))
        interval = (offset_mm, offset_mm + width_mm, opening_id)
        for existing_start, existing_end, existing_id in opening_intervals.get(interval_key, []):
            if min(interval[1], existing_end) - max(interval[0], existing_start) > 1e-6:
                raise FloorPlanError(
                    f"Openings '{opening_id}' and '{existing_id}' overlap on the same room wall."
                )
        opening_intervals.setdefault(interval_key, []).append(interval)
        cleaned_openings.append({
            "id": opening_id,
            "kind": kind,
            "preset": preset,
            "width_mm": width_mm,
            "height_mm": height_mm,
            "sill_height_mm": sill_height_mm,
            "room_id": room_id,
            "wall": wall,
            "offset_mm": offset_mm,
            "dimension_status": str(opening.get("dimension_status", "proposed")),
        })


    roof = spec.get("roof")
    cleaned_roof = None
    if roof is not None:
        if not isinstance(roof, Mapping):
            raise FloorPlanError("roof must be an object when supplied.")
        roof_type = str(roof.get("type", "")).strip().casefold()
        if roof_type not in {"flat", "gable", "hip", "shed", "mansard"}:
            raise FloorPlanError("roof.type must be flat, gable, hip, shed or mansard.")
        defaults = {"flat": 0.0, "gable": 30.0, "hip": 30.0, "shed": 30.0, "mansard": 30.0}
        try:
            pitch = float(roof.get("pitch_degrees", defaults[roof_type]))
            thickness = float(roof.get("thickness_mm", 150.0))
            overhang = float(roof.get("overhang_mm", 300.0))
        except (TypeError, ValueError) as exc:
            raise FloorPlanError("Roof pitch, thickness and overhang must be numeric.") from exc
        if not all(math.isfinite(value) for value in (pitch, thickness, overhang)):
            raise FloorPlanError("Roof pitch, thickness and overhang must be finite.")
        if (roof_type == "flat" and not 0 <= pitch <= 10) or (
            roof_type != "flat" and not 1 <= pitch <= 60
        ):
            raise FloorPlanError("Flat roofs accept 0–10 degrees; pitched roofs accept 1–60 degrees.")
        if not 50 <= thickness <= 500:
            raise FloorPlanError("Roof thickness must be between 50 and 500 mm.")
        if not 0 <= overhang <= 1500:
            raise FloorPlanError("Roof overhang must be between 0 and 1,500 mm.")
        ridge_direction = str(roof.get("ridge_direction", "x")).strip().casefold()
        if ridge_direction not in {"x", "y"}:
            raise FloorPlanError("roof.ridge_direction must be x or y.")
        cleaned_roof = {
            "type": roof_type,
            "pitch_degrees": pitch,
            "thickness_mm": thickness,
            "overhang_mm": overhang,
            "ridge_direction": ridge_direction,
        }

    return {
        "schema_version": SCHEMA_VERSION,
        "units": "mm",
        "building_name": str(spec.get("building_name", "NextAI Residential Plan"))[:120],
        "building_type": str(spec.get("building_type", "residential")),
        "storey_name": str(spec.get("storey_name", "Ground Floor"))[:80],
        "envelope": {
            "width_mm": width,
            "depth_mm": depth,
            **({"boundary_polygon_mm": boundary_polygon} if boundary_polygon is not None else {}),
        },
        "wall_height_mm": wall_height,
        "wall_thickness_mm": wall_thickness,
        **({"plot": cleaned_plot, "floor_plate": cleaned_floor_plate}
           if cleaned_plot is not None and cleaned_floor_plate is not None else {}),
        "rooms": cleaned,
        **({"grid": {
            "x_axes": [{"id": key, "coordinate_mm": value} for key, value in _clean_grid(spec.get("grid"), width, depth)["x_axes"].items()],
            "y_axes": [{"id": key, "coordinate_mm": value} for key, value in _clean_grid(spec.get("grid"), width, depth)["y_axes"].items()],
        }} if grid is not None else {}),
        "openings": cleaned_openings,
        "design_status": str(spec.get("design_status", "proposed")),
        **({"roof": cleaned_roof} if cleaned_roof is not None else {}),
    }


def wall_segments(spec: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Return non-overlapping exterior and partition wall centre-lines.

    Room boxes may meet along only part of a wall (a T-junction). Merge
    overlapping/contiguous collinear intervals so the native host creates one
    wall rather than stacked or duplicate wall solids.
    """
    plan = validate_floor_plan(spec)
    width = plan["envelope"]["width_mm"]
    depth = plan["envelope"]["depth_mm"]
    boundary = plan["envelope"].get("boundary_polygon_mm") or [
        {"x_mm": 0.0, "y_mm": 0.0},
        {"x_mm": width, "y_mm": 0.0},
        {"x_mm": width, "y_mm": depth},
        {"x_mm": 0.0, "y_mm": depth},
    ]
    diagonal_exteriors: list[dict[str, Any]] = []
    raw: list[dict[str, Any]] = []

    def add(a: tuple[float, float], b: tuple[float, float], kind: str) -> None:
        x1, y1 = float(a[0]), float(a[1])
        x2, y2 = float(b[0]), float(b[1])
        if abs(x1 - x2) <= 1e-6 and abs(y1 - y2) <= 1e-6:
            return
        if abs(y1 - y2) <= 1e-6:
            orientation = "horizontal"
            coordinate = round((y1 + y2) / 2.0, 3)
            start_coordinate, end_coordinate = sorted((x1, x2))
        elif abs(x1 - x2) <= 1e-6:
            orientation = "vertical"
            coordinate = round((x1 + x2) / 2.0, 3)
            start_coordinate, end_coordinate = sorted((y1, y2))
        else:
            raise FloorPlanError("A room boundary produced a non-orthogonal wall segment.")
        raw.append({
            "orientation": orientation,
            "coordinate": coordinate,
            "start": round(start_coordinate, 3),
            "end": round(end_coordinate, 3),
            "kind": kind,
            "sequence": len(raw),
        })

    # The building footprint is one exterior polygon loop. Orthogonal
    # edges are normalised with the partition segments; diagonal edges are
    # retained as native line segments instead of being approximated as boxes.
    boundary_points = [(item["x_mm"], item["y_mm"]) for item in boundary]
    for index, start in enumerate(boundary_points):
        end = boundary_points[(index + 1) % len(boundary_points)]
        if abs(start[0] - end[0]) <= 1e-6 or abs(start[1] - end[1]) <= 1e-6:
            add(start, end, "exterior")
        else:
            diagonal_exteriors.append({
                "start_mm": [round(start[0], 3), round(start[1], 3)],
                "end_mm": [round(end[0], 3), round(end[1], 3)],
                "kind": "exterior",
            })

    # Room boundaries create interior partitions. Edges coincident with the
    # exterior envelope are deliberately omitted; they are already the outer
    # wall and must never be drawn a second time just inside the building.
    for room in plan["rooms"]:
        r = room["rect"]
        x, y = r["x_mm"], r["y_mm"]
        w, d = r["width_mm"], r["depth_mm"]
        edges = [
            ((x, y), (x + w, y)),
            ((x + w, y), (x + w, y + d)),
            ((x + w, y + d), (x, y + d)),
            ((x, y + d), (x, y)),
        ]
        for a, b in edges:
            on_perimeter = _segment_lies_on_polygon_edge(a, b, boundary)
            if not on_perimeter:
                add(a, b, "partition")

    grouped: dict[tuple[str, float], list[dict[str, Any]]] = {}
    for item in raw:
        grouped.setdefault(
            (item["orientation"], item["coordinate"]), []
        ).append(item)

    # Preserve exterior-first/native drawing order while normalising every
    # collinear group into disjoint intervals.
    groups = sorted(
        grouped.items(),
        key=lambda pair: min(item["sequence"] for item in pair[1]),
    )
    result: list[dict[str, Any]] = []
    for (orientation, coordinate), items in groups:
        items.sort(key=lambda item: (item["start"], item["end"]))
        merged: list[dict[str, Any]] = []
        for item in items:
            if not merged or item["start"] > merged[-1]["end"] + 1e-3:
                merged.append({
                    "start": item["start"],
                    "end": item["end"],
                    "kinds": {item["kind"]},
                })
            else:
                merged[-1]["end"] = max(merged[-1]["end"], item["end"])
                merged[-1]["kinds"].add(item["kind"])
        for interval in merged:
            if orientation == "horizontal":
                start_point = [interval["start"], coordinate]
                end_point = [interval["end"], coordinate]
            else:
                start_point = [coordinate, interval["start"]]
                end_point = [coordinate, interval["end"]]
            result.append({
                "start_mm": start_point,
                "end_mm": end_point,
                "kind": "exterior" if "exterior" in interval["kinds"] else "partition",
            })
    exterior_result = [item for item in result if item["kind"] == "exterior"]
    partition_result = [item for item in result if item["kind"] == "partition"]
    return exterior_result + diagonal_exteriors + partition_result


def _polygon_area_m2(boundary: list[dict[str, float]]) -> float:
    twice_area = sum(
        boundary[index]["x_mm"] * boundary[(index + 1) % len(boundary)]["y_mm"]
        - boundary[(index + 1) % len(boundary)]["x_mm"] * boundary[index]["y_mm"]
        for index in range(len(boundary))
    )
    return abs(twice_area) / 2_000_000.0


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
            _polygon_area_m2(plan["envelope"].get("boundary_polygon_mm") or [
                {"x_mm": 0.0, "y_mm": 0.0},
                {"x_mm": plan["envelope"]["width_mm"], "y_mm": 0.0},
                {"x_mm": plan["envelope"]["width_mm"], "y_mm": plan["envelope"]["depth_mm"]},
                {"x_mm": 0.0, "y_mm": plan["envelope"]["depth_mm"]},
            ]),
            3,
        ),
    }
