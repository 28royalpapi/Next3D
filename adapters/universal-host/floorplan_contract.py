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


SANITARY_SPACE_TYPES = {
    "bath", "bathroom", "toilet", "wc", "ensuite", "ensuite_bathroom",
}
NON_ROOM_SPACE_TYPES = {
    "void", "stairwell", "stair", "corridor", "circulation", "hall",
    "shaft", "closet", "store", "storage", "plant", "service",
}
ALLOWED_PRIVACY_STRATEGIES = {
    "high_sill", "obscure_glazing", "high_sill_and_obscure_glazing",
    "external_privacy_screen",
}


def _residential_window_policy(
    rooms: list[dict[str, Any]],
    openings: list[dict[str, Any]],
    window_exceptions: list[dict[str, Any]],
) -> dict[str, Any]:
    """Audit Next3D's residential window preference without claiming code compliance."""
    exterior_windows_by_room: dict[str, list[dict[str, Any]]] = {}
    for opening in openings:
        if opening.get("kind") == "window" and opening.get("wall_boundary_context") == "exterior_envelope":
            exterior_windows_by_room.setdefault(str(opening["room_id"]), []).append(opening)

    missing_exterior_windows: list[dict[str, str]] = []
    missing_bathroom_privacy: list[dict[str, str]] = []
    approved_exceptions: list[dict[str, str]] = []
    exception_by_room: dict[str, dict[str, Any]] = {}

    room_by_id = {str(room["id"]): room for room in rooms}
    rooms_by_name: dict[str, list[dict[str, Any]]] = {}
    for room in rooms:
        rooms_by_name.setdefault(str(room["name"]).casefold(), []).append(room)

    for exception in window_exceptions:
        room_id = str(exception.get("room_id") or "").strip()
        room_name = str(exception.get("room_name") or "").strip()
        if room_id:
            room = room_by_id.get(room_id)
            if room is None:
                raise FloorPlanError("window_exceptions refers to unknown room_id '" + room_id + "'.")
            if room_name and room_name.casefold() != str(room["name"]).casefold():
                raise FloorPlanError("window_exceptions room_id and room_name refer to different rooms.")
        else:
            matches = rooms_by_name.get(room_name.casefold(), [])
            if len(matches) != 1:
                raise FloorPlanError(
                    "window_exceptions room_name must resolve to exactly one room; use room_id when names repeat."
                )
            room = matches[0]
            room_id = str(room["id"])
        if room_id in exception_by_room:
            raise FloorPlanError("A room may have only one approved window exception: " + room_id)
        exception_by_room[room_id] = exception

    required_room_count = 0
    for room in rooms:
        room_id = str(room["id"])
        space_type = str(room.get("space_type") or "room").casefold()
        name = str(room.get("name") or "")
        lowered_name = name.casefold()
        sanitary = (
            space_type in SANITARY_SPACE_TYPES
            or any(token in lowered_name for token in ("bathroom", "toilet", "ensuite", " en-suite", " wc"))
        )
        non_room = (
            space_type in NON_ROOM_SPACE_TYPES
            or any(token in lowered_name for token in ("stairwell", "corridor", "circulation", "store room", "storage", "shaft", "void"))
        )
        if non_room:
            continue
        required_room_count += 1
        windows = exterior_windows_by_room.get(room_id, [])
        exception = room.get("window_exception") or exception_by_room.get(room_id)
        exception_approved = (
            isinstance(exception, Mapping)
            and exception.get("explicit_user_approval") is True
            and len(str(exception.get("reason") or "").strip()) >= 8
            and len(str(exception.get("ventilation_or_daylight_basis_reference") or "").strip()) >= 3
        )
        if not windows and exception_approved:
            approved_exceptions.append({
                "room_id": room_id,
                "room_name": name,
                "reason": str(exception["reason"]).strip(),
                "basis_reference": str(exception["ventilation_or_daylight_basis_reference"]).strip(),
            })
            continue
        if not windows:
            missing_exterior_windows.append({
                "room_id": room_id,
                "room_name": name,
                "space_type": space_type,
                "required_action": "place an exterior window or record an explicitly approved, evidenced alternative",
            })
            continue
        if sanitary and not any(
            window.get("privacy_strategy") in ALLOWED_PRIVACY_STRATEGIES
            for window in windows
        ):
            missing_bathroom_privacy.append({
                "room_id": room_id,
                "room_name": name,
                "required_action": "select a high-sill, obscure-glazing or external-screen privacy treatment",
            })

    status = (
        "requires_window_or_exception_resolution"
        if missing_exterior_windows
        else "requires_bathroom_privacy_decision"
        if missing_bathroom_privacy
        else "complete"
    )
    return {
        "policy_id": "next3d.residential-window-policy.v1",
        "policy_role": "design_preference_and_completeness_audit_not_building_code_certification",
        "status": status,
        "required_room_count": required_room_count,
        "habitable_and_enclosed_rooms_missing_exterior_windows": missing_exterior_windows,
        "sanitary_rooms_missing_privacy_strategy": missing_bathroom_privacy,
        "approved_no_window_exceptions": approved_exceptions,
        "bathroom_window_size_basis": "user_selected_or_verified_local_design_requirement; no universal size is assumed",
        "bathroom_privacy_strategies": sorted(ALLOWED_PRIVACY_STRATEGIES),
        "native_mutation_permitted": False,
    }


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
        space_type = str(room.get("space_type", room.get("room_type", "room"))).strip().casefold() or "room"
        if len(space_type) > 40:
            raise FloorPlanError(f"rooms[{index}].space_type must contain 1 to 40 characters.")
        ensuite_for_room_id = room.get("ensuite_for_room_id")
        is_ensuite_room = (
            space_type in {"ensuite", "ensuite_bathroom"}
            or "ensuite" in name.casefold()
        )
        if is_ensuite_room and ensuite_for_room_id is None:
            raise FloorPlanError(
                f"En-suite '{name}' must explicitly identify its served bedroom."
            )
        if ensuite_for_room_id is not None:
            ensuite_for_room_id = str(ensuite_for_room_id).strip()
            if not ensuite_for_room_id or ensuite_for_room_id == room_id:
                raise FloorPlanError(f"rooms[{index}].ensuite_for_room_id must reference a different bedroom room ID.")
            if not is_ensuite_room:
                raise FloorPlanError(f"rooms[{index}].ensuite_for_room_id is only valid on an en-suite room.")
        adjacent_to = room.get("adjacent_to", [])
        if not isinstance(adjacent_to, list) or any(not str(value).strip() for value in adjacent_to):
            raise FloorPlanError(f"rooms[{index}].adjacent_to must be an array of names or IDs.")
        if len({str(value).casefold() for value in adjacent_to}) != len(adjacent_to):
            raise FloorPlanError(f"rooms[{index}].adjacent_to contains duplicate references.")
        raw_wall_sides = room.get("wall_sides")
        if raw_wall_sides is not None:
            if not isinstance(raw_wall_sides, list):
                raise FloorPlanError(f"rooms[{index}].wall_sides must be an array of north/south/east/west sides.")
            wall_sides = [str(value).strip().casefold() for value in raw_wall_sides]
            if any(value not in {"north", "south", "east", "west"} for value in wall_sides):
                raise FloorPlanError(f"rooms[{index}].wall_sides contains an unsupported side.")
            if len(set(wall_sides)) != len(wall_sides):
                raise FloorPlanError(f"rooms[{index}].wall_sides contains duplicate sides.")
        else:
            wall_sides = None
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
        layout_area_m2 = round(area_m2, 3)
        window_exception = room.get("window_exception")
        if window_exception is not None and not isinstance(window_exception, Mapping):
            raise FloorPlanError(f"rooms[{index}].window_exception must be an object.")
        cleaned.append({
            "id": room_id,
            "name": name,
            "space_type": space_type,
            "is_entry": is_entry,
            "adjacent_to": [str(value).strip() for value in adjacent_to],
            "wall_sides": wall_sides,
            "target_area_m2": area_fields["target_area_m2"],
            "min_area_m2": area_fields["min_area_m2"],
            "max_area_m2": area_fields["max_area_m2"],
            "area_m2": layout_area_m2,
            "area_label_text": f"{name} — {layout_area_m2:.2f} m²",
            "area_measurement_basis": "rectangular_room_space_allocation_area",
            "native_net_room_area_m2": None,
            "native_net_area_status": "pending_host_room_geometry_readback",
            "window_exception": dict(window_exception) if isinstance(window_exception, Mapping) else None,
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
        er, br = room["rect"], served_bedroom["rect"]
        overlap_x = min(er["x_mm"] + er["width_mm"], br["x_mm"] + br["width_mm"]) - max(er["x_mm"], br["x_mm"])
        overlap_y = min(er["y_mm"] + er["depth_mm"], br["y_mm"] + br["depth_mm"]) - max(er["y_mm"], br["y_mm"])
        shares_wall = (
            (abs(er["x_mm"] + er["width_mm"] - br["x_mm"]) <= 1.0
             or abs(br["x_mm"] + br["width_mm"] - er["x_mm"]) <= 1.0) and overlap_y > 1.0
        ) or (
            (abs(er["y_mm"] + er["depth_mm"] - br["y_mm"]) <= 1.0
             or abs(br["y_mm"] + br["depth_mm"] - er["y_mm"]) <= 1.0) and overlap_x > 1.0
        )
        if not shares_wall:
            raise FloorPlanError(
                f"En-suite '{room['name']}' must share a physical wall with its served bedroom."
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

    window_exceptions = spec.get("window_exceptions", [])
    if not isinstance(window_exceptions, list) or len(window_exceptions) > 500:
        raise FloorPlanError("window_exceptions must be an array of at most 500 approved room exceptions.")
    cleaned_window_exceptions: list[dict[str, Any]] = []
    for index, exception in enumerate(window_exceptions):
        if not isinstance(exception, Mapping):
            raise FloorPlanError(f"window_exceptions[{index}] must be an object.")
        room_id = str(exception.get("room_id") or "").strip()
        room_name = str(exception.get("room_name") or "").strip()
        approved = exception.get("explicit_user_approval") is True
        reason = str(exception.get("reason") or "").strip()
        basis = str(exception.get("ventilation_or_daylight_basis_reference") or "").strip()
        if not (room_id or room_name) or not approved or len(reason) < 8 or len(basis) < 3:
            raise FloorPlanError(
                f"window_exceptions[{index}] requires a room ID/name, explicit_user_approval=true, "
                "a reason and ventilation_or_daylight_basis_reference."
            )
        cleaned_window_exceptions.append({
            **({"room_id": room_id} if room_id else {}),
            **({"room_name": room_name} if room_name else {}),
            "explicit_user_approval": True,
            "reason": reason,
            "ventilation_or_daylight_basis_reference": basis,
        })

    openings = spec.get("openings", [])
    if not isinstance(openings, list) or len(openings) > 120:
        raise FloorPlanError("openings must be a list of at most 120 items.")
    cleaned_openings = []
    opening_ids = set()
    opening_intervals: dict[tuple[str, float], list[tuple[float, float, str]]] = {}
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
        privacy_strategy = opening.get("privacy_strategy")
        if privacy_strategy is not None:
            privacy_strategy = str(privacy_strategy).strip().casefold()
            if privacy_strategy not in ALLOWED_PRIVACY_STRATEGIES:
                raise FloorPlanError(
                    f"openings[{index}].privacy_strategy must be one of "
                    + ", ".join(sorted(ALLOWED_PRIVACY_STRATEGIES)) + "."
                )
        if kind == "door" and privacy_strategy is not None:
            raise FloorPlanError(f"openings[{index}] privacy_strategy is only valid for windows.")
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
        # Openings belong to physical wall geometry, not to a room-side label.
        # Two adjacent rooms can describe opposite faces of the same wall; keying
        # by room_id would allow a door on one face to overlap a window on the other.
        wall_origin = rect["x_mm"] if axis == "horizontal" else rect["y_mm"]
        global_start = wall_origin + offset_mm
        interval_key = (axis, round(edge_coordinate, 3))
        interval = (global_start, global_start + width_mm, opening_id)

        # Resolve the opposite side of the actual wall segment. A room-side
        # label alone is not sufficient evidence that an opening has a valid
        # destination or faces the exterior of the building.
        global_end = global_start + width_mm
        adjacent_room_ids: list[str] = []
        for other in cleaned:
            if other["id"] == room_id:
                continue
            other_rect = other["rect"]
            if axis == "horizontal":
                opposite_edge = (
                    other_rect["y_mm"] == edge_coordinate
                    if wall == "north"
                    else other_rect["y_mm"] + other_rect["depth_mm"] == edge_coordinate
                )
                other_start = other_rect["x_mm"]
                other_end = other_start + other_rect["width_mm"]
            else:
                opposite_edge = (
                    other_rect["x_mm"] == edge_coordinate
                    if wall == "east"
                    else other_rect["x_mm"] + other_rect["width_mm"] == edge_coordinate
                )
                other_start = other_rect["y_mm"]
                other_end = other_start + other_rect["depth_mm"]
            if (
                opposite_edge
                and min(global_end, other_end) - max(global_start, other_start) > 1e-6
            ):
                adjacent_room_ids.append(other["id"])

        fully_hosted_adjacent_rooms = []
        for adjacent_id in adjacent_room_ids:
            other = room_by_id[adjacent_id]["rect"]
            other_start = other["x_mm"] if axis == "horizontal" else other["y_mm"]
            other_length = other["width_mm"] if axis == "horizontal" else other["depth_mm"]
            if global_start >= other_start - 1e-6 and global_end <= other_start + other_length + 1e-6:
                fully_hosted_adjacent_rooms.append(adjacent_id)

        at_exterior_envelope = (
            (wall == "south" and abs(edge_coordinate) <= 1e-6)
            or (wall == "north" and abs(edge_coordinate - depth) <= 1e-6)
            or (wall == "west" and abs(edge_coordinate) <= 1e-6)
            or (wall == "east" and abs(edge_coordinate - width) <= 1e-6)
        )
        requested_destination = str(opening.get("destination_room_id") or "").strip()
        placement_context = str(opening.get("placement_context", "")).strip().casefold()

        if at_exterior_envelope:
            if requested_destination:
                raise FloorPlanError(
                    f"Opening '{opening_id}' is on the exterior envelope and cannot target an internal room."
                )
            if placement_context not in {"", "exterior"}:
                raise FloorPlanError(
                    f"Opening '{opening_id}' placement_context conflicts with its exterior wall geometry."
                )
            boundary_context = "exterior_envelope"
            destination_room_id = None
        elif adjacent_room_ids:
            if len(fully_hosted_adjacent_rooms) != 1:
                raise FloorPlanError(
                    f"Opening '{opening_id}' must fit entirely on one physically adjacent room wall segment."
                )
            adjacent_id = fully_hosted_adjacent_rooms[0]
            if kind == "door":
                if requested_destination != adjacent_id:
                    raise FloorPlanError(
                        f"Internal door '{opening_id}' must name its actual adjacent destination_room_id '{adjacent_id}'."
                    )
                if placement_context not in {"", "internal_door"}:
                    raise FloorPlanError(
                        f"Internal door '{opening_id}' has an incompatible placement_context."
                    )
                boundary_context = "shared_room_boundary"
                destination_room_id = adjacent_id
            else:
                if (
                    requested_destination != adjacent_id
                    or placement_context != "internal_glazing"
                    or opening.get("explicit_user_approval") is not True
                ):
                    raise FloorPlanError(
                        f"Window '{opening_id}' on an internal shared wall requires destination_room_id "
                        "for the adjacent room, placement_context='internal_glazing' and explicit_user_approval=true."
                    )
                boundary_context = "approved_internal_glazing"
                destination_room_id = adjacent_id
        else:
            raise FloorPlanError(
                f"Opening '{opening_id}' is on neither the exterior envelope nor a confirmed adjacent room boundary; "
                "an unassigned interior wall cannot be treated as an exterior opening."
            )

        for existing_start, existing_end, existing_id in opening_intervals.get(interval_key, []):
            if min(interval[1], existing_end) - max(interval[0], existing_start) > 1e-6:
                raise FloorPlanError(
                    f"Openings '{opening_id}' and '{existing_id}' overlap on the same physical wall; "
                    "door and window openings cannot occupy the same wall interval."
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
            "wall_boundary_context": boundary_context,
            "adjacent_room_ids": sorted(adjacent_room_ids),
            "destination_room_id": destination_room_id,
            "internal_glazing_approved": (
                kind == "window" and boundary_context == "approved_internal_glazing"
            ),
            "privacy_strategy": privacy_strategy,
            "placement_source": str(opening.get("placement_source") or "user_supplied"),
        })

    # An en-suite is an actual access relationship, not a room label.
    for ensuite in cleaned:
        bedroom_id = ensuite.get("ensuite_for_room_id")
        if bedroom_id is None:
            continue
        has_door = any(
            opening["kind"] == "door" and (
                (opening["room_id"] == ensuite["id"] and opening["destination_room_id"] == bedroom_id)
                or (opening["room_id"] == bedroom_id and opening["destination_room_id"] == ensuite["id"])
            )
            for opening in cleaned_openings
        )
        if not has_door:
            raise FloorPlanError(
                f"En-suite '{ensuite['name']}' requires a real internal door opening to its served bedroom."
            )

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

    building_type = str(spec.get("building_type", "residential")).strip().casefold()
    residential_window_policy = (
        _residential_window_policy(cleaned, cleaned_openings, cleaned_window_exceptions)
        if building_type in {"residential", "mixed_use", "mixed-use"}
        else {
            "policy_id": "next3d.residential-window-policy.v1",
            "status": "not_applicable",
            "policy_role": "design_preference_and_completeness_audit_not_building_code_certification",
            "native_mutation_permitted": False,
        }
    )

    return {
        "schema_version": SCHEMA_VERSION,
        "units": "mm",
        "building_name": str(spec.get("building_name", "NextAI Residential Plan"))[:120],
        "building_type": str(spec.get("building_type", "residential")),
        "storey_name": str(spec.get("storey_name", "Ground Floor"))[:80],
        "envelope": {"width_mm": width, "depth_mm": depth},
        "wall_height_mm": wall_height,
        "wall_thickness_mm": wall_thickness,
        **({"plot": cleaned_plot, "floor_plate": cleaned_floor_plate}
           if cleaned_plot is not None and cleaned_floor_plate is not None else {}),
        "rooms": cleaned,
        "window_exceptions": cleaned_window_exceptions,
        "residential_window_policy": residential_window_policy,
        **({"grid": {
            "x_axes": [{"id": key, "coordinate_mm": value} for key, value in _clean_grid(spec.get("grid"), width, depth)["x_axes"].items()],
            "y_axes": [{"id": key, "coordinate_mm": value} for key, value in _clean_grid(spec.get("grid"), width, depth)["y_axes"].items()],
        }} if grid is not None else {}),
        "openings": cleaned_openings,
        "design_status": str(spec.get("design_status", "proposed")),
        **({"roof": cleaned_roof} if cleaned_roof is not None else {}),
    }


def validate_room_circulation(
    plan: Mapping[str, Any],
    *,
    require_exterior_entry: bool = True,
    entry_room_must_contain: str | None = None,
) -> dict[str, Any]:
    """Require every room to be reachable through real internal door openings.

    Ground floors require an exterior entrance door in the room marked
    is_entry. Upper floors may use a named stair hall as their circulation
    root; the building-level evaluator verifies the inter-storey stair link.
    """
    rooms = plan.get("rooms")
    openings = plan.get("openings")
    if not isinstance(rooms, list) or not rooms:
        raise FloorPlanError("Circulation validation requires at least one validated room.")
    if not isinstance(openings, list):
        raise FloorPlanError("Circulation validation requires a validated opening schedule.")

    room_by_id = {
        str(room.get("id", "")): room for room in rooms if isinstance(room, Mapping)
    }
    if len(room_by_id) != len(rooms) or "" in room_by_id:
        raise FloorPlanError("Circulation validation found missing or duplicate room IDs.")

    entry_rooms = [
        room for room in rooms
        if isinstance(room, Mapping) and room.get("is_entry") is True
    ]
    if len(entry_rooms) != 1:
        raise FloorPlanError(
            "Every evaluated floor must mark exactly one is_entry room as its circulation root."
        )
    entry = entry_rooms[0]
    entry_id = str(entry["id"])
    if entry_room_must_contain:
        searchable = (entry_id + " " + str(entry.get("name", ""))).casefold()
        if entry_room_must_contain.casefold() not in searchable:
            raise FloorPlanError(
                f"The circulation root must be the {entry_room_must_contain!r} room on this floor."
            )

    exterior_entry_doors = [
        str(opening.get("id", ""))
        for opening in openings
        if isinstance(opening, Mapping)
        and opening.get("kind") == "door"
        and opening.get("room_id") == entry_id
        and opening.get("wall_boundary_context") == "exterior_envelope"
    ]
    if require_exterior_entry and not exterior_entry_doors:
        raise FloorPlanError(
            "The is_entry room must have at least one door opening to the exterior envelope."
        )

    graph: dict[str, set[str]] = {room_id: set() for room_id in room_by_id}
    internal_door_ids: list[str] = []
    for opening in openings:
        if not isinstance(opening, Mapping) or opening.get("kind") != "door":
            continue
        if opening.get("wall_boundary_context") != "shared_room_boundary":
            continue
        source_id = str(opening.get("room_id", ""))
        destination_id = str(opening.get("destination_room_id", ""))
        if source_id not in graph or destination_id not in graph or source_id == destination_id:
            raise FloorPlanError("An internal circulation door does not connect two distinct validated rooms.")
        graph[source_id].add(destination_id)
        graph[destination_id].add(source_id)
        internal_door_ids.append(str(opening.get("id", "")))

    visited: set[str] = set()
    pending = [entry_id]
    while pending:
        room_id = pending.pop()
        if room_id in visited:
            continue
        visited.add(room_id)
        pending.extend(sorted(graph[room_id] - visited, reverse=True))

    unreachable = sorted(set(room_by_id) - visited)
    if unreachable:
        names = [str(room_by_id[key].get("name") or key) for key in unreachable]
        raise FloorPlanError(
            "Rooms are not reachable from the confirmed circulation entry through internal doors: "
            + ", ".join(names)
        )

    return {
        "status": "PASS",
        "entry_room_id": entry_id,
        "entry_room_name": str(entry.get("name") or entry_id),
        "requires_exterior_entry": require_exterior_entry,
        "exterior_entry_door_ids": exterior_entry_doors,
        "internal_door_edge_count": len(internal_door_ids),
        "reachable_room_count": len(visited),
        "room_count": len(room_by_id),
        "reachable_room_ids": sorted(visited),
        "unreachable_room_ids": [],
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

    # The building envelope is the single exterior loop.
    add((0, 0), (width, 0), "exterior")
    add((width, 0), (width, depth), "exterior")
    add((width, depth), (0, depth), "exterior")
    add((0, depth), (0, 0), "exterior")

    # Interior partitions are not automatic closed boxes around room rectangles.
    # If both adjacent rooms omit wall_sides, keep their genuine shared boundary as
    # a partition. Once either room provides an explicit wall_sides list, the
    # shared boundary is built only when at least one room requests that side.
    # Unshared interior edges are built only when explicitly requested. Doors and
    # windows always require their host wall, even when wall_sides omits it.
    rooms = plan["rooms"]
    requested_wall_sides: dict[str, set[str]] = {
        room["id"]: set(room.get("wall_sides") or []) for room in rooms
    }
    opening_wall_sides: dict[str, set[str]] = {room["id"]: set() for room in rooms}
    for opening in plan.get("openings", []):
        room_id = str(opening.get("room_id") or "")
        side = str(opening.get("wall") or "").casefold()
        if room_id in opening_wall_sides and side in {"north", "south", "east", "west"}:
            opening_wall_sides[room_id].add(side)

    def edge_for(room: Mapping[str, Any], side: str) -> tuple[tuple[float, float], tuple[float, float]]:
        rect = room["rect"]
        x, y = rect["x_mm"], rect["y_mm"]
        w, d = rect["width_mm"], rect["depth_mm"]
        if side == "south":
            return (x, y), (x + w, y)
        if side == "east":
            return (x + w, y), (x + w, y + d)
        if side == "north":
            return (x + w, y + d), (x, y + d)
        return (x, y + d), (x, y)

    def add_internal_edge(room: Mapping[str, Any], side: str) -> None:
        a, b = edge_for(room, side)
        on_perimeter = (
            (abs(a[1]) < 1e-6 and abs(b[1]) < 1e-6)
            or (abs(a[0] - width) < 1e-6 and abs(b[0] - width) < 1e-6)
            or (abs(a[1] - depth) < 1e-6 and abs(b[1] - depth) < 1e-6)
            or (abs(a[0]) < 1e-6 and abs(b[0]) < 1e-6)
        )
        if not on_perimeter:
            add(a, b, "partition")

    # Explicit room wall sides may also define a wall where no neighbouring
    # named space is present (for example, a room facing an unprogrammed lobby).
    for room in rooms:
        if room.get("wall_sides") is not None:
            for side in sorted(requested_wall_sides[room["id"]]):
                add_internal_edge(room, side)

    # Derive the shared portions of adjacent spaces, not the unused remainder
    # of a longer room edge. This removes stray free-standing wall extensions.
    for index, first in enumerate(rooms):
        a = first["rect"]
        ax0, ay0 = a["x_mm"], a["y_mm"]
        ax1, ay1 = ax0 + a["width_mm"], ay0 + a["depth_mm"]
        for second in rooms[index + 1:]:
            b = second["rect"]
            bx0, by0 = b["x_mm"], b["y_mm"]
            bx1, by1 = bx0 + b["width_mm"], by0 + b["depth_mm"]
            overlap_y = min(ay1, by1) - max(ay0, by0)
            overlap_x = min(ax1, bx1) - max(ax0, bx0)
            side_pair: tuple[str, str] | None = None
            if overlap_y > 1.0 and abs(ax1 - bx0) <= 1.0:
                side_pair = ("east", "west")
            elif overlap_y > 1.0 and abs(bx1 - ax0) <= 1.0:
                side_pair = ("west", "east")
            elif overlap_x > 1.0 and abs(ay1 - by0) <= 1.0:
                side_pair = ("north", "south")
            elif overlap_x > 1.0 and abs(by1 - ay0) <= 1.0:
                side_pair = ("south", "north")
            if side_pair is None:
                continue
            first_side, second_side = side_pair
            explicit_on_either_side = (
                first.get("wall_sides") is not None
                or second.get("wall_sides") is not None
            )
            requested_by_plan = (
                first_side in requested_wall_sides[first["id"]]
                or second_side in requested_wall_sides[second["id"]]
            )
            required_by_opening = (
                first_side in opening_wall_sides[first["id"]]
                or second_side in opening_wall_sides[second["id"]]
            )
            if explicit_on_either_side and not (requested_by_plan or required_by_opening):
                continue
            if first_side in {"east", "west"}:
                x = (ax1 + bx0) / 2.0 if first_side == "east" else (bx1 + ax0) / 2.0
                add((x, max(ay0, by0)), (x, min(ay1, by1)), "partition")
            else:
                y = (ay1 + by0) / 2.0 if first_side == "north" else (by1 + ay0) / 2.0
                add((max(ax0, bx0), y), (min(ax1, bx1), y), "partition")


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
    return result


def plan_metrics(spec: Mapping[str, Any]) -> dict[str, Any]:
    plan = validate_floor_plan(spec)
    rooms = plan["rooms"]
    areas = {room["id"]: room["area_m2"] for room in rooms}
    room_area_schedule = [
        {
            "room_id": room["id"],
            "room_name": room["name"],
            "area_m2": room["area_m2"],
            "area_label_text": room["area_label_text"],
            "area_measurement_basis": room["area_measurement_basis"],
            "native_net_room_area_m2": room["native_net_room_area_m2"],
            "native_net_area_status": room["native_net_area_status"],
        }
        for room in rooms
    ]
    return {
        "room_count": len(rooms),
        "wall_segment_count": len(wall_segments(plan)),
        "room_areas_m2": areas,
        "room_area_schedule": room_area_schedule,
        "room_area_measurement_basis": "rectangular_room_space_allocation_area; not yet native net room area",
        "residential_window_policy": plan["residential_window_policy"],
        "total_room_area_m2": round(sum(areas.values()), 3),
        "envelope_area_m2": round(
            plan["envelope"]["width_mm"] * plan["envelope"]["depth_mm"] / 1_000_000, 3
        ),
    }
