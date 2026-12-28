"""General-purpose named-space grid allocator for NextAI architectural plans.

This is a host-neutral geometric contract. It resolves user-labelled site grid
references into proposed millimetre rectangles, verifies requested adjacency,
and checks circulation connectivity before any CAD/BIM host is asked to create
native objects. It does not calculate planning setbacks or certify code compliance.
"""
from __future__ import annotations

from collections import deque
import math
from typing import Any, Mapping

SCHEMA_VERSION = "1.0.0"
MAX_SPACES = 500
MIN_CLEAR_ACCESS_MM = 900.0
AREA_TARGET_WARNING_RATIO = 0.15
NON_OCCUPIABLE_TYPES = {"void", "open_to_below", "shaft", "lightwell", "atrium_void"}


class GridLayoutError(ValueError):
    """The named-space grid layout is geometrically inconsistent."""


def _finite(value: Any, name: str, *, minimum: float = 0.0, maximum: float = 100_000.0) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise GridLayoutError(f"{name} must be a number.")
    result = float(value)
    if not math.isfinite(result) or result < minimum or result > maximum:
        raise GridLayoutError(f"{name} must be between {minimum:g} and {maximum:g}.")
    return result


def rectangle_from_area(area_m2: float, aspect_ratio: float = 1.0) -> dict[str, Any]:
    """Make a clearly provisional rectangle when only total plot area is known.

    aspect_ratio is width/depth. The default square is a convenience proposal,
    never a survey fact; callers must preserve the returned assumption marker.
    """
    area = _finite(area_m2, "plot_area_m2", minimum=1e-6, maximum=1_000_000_000) 
    ratio = _finite(aspect_ratio, "aspect_ratio", minimum=0.1, maximum=10.0)
    depth_m = math.sqrt(area / ratio)
    width_m = area / depth_m
    return {
        "width_mm": round(width_m * 1000.0, 3),
        "depth_mm": round(depth_m * 1000.0, 3),
        "area_m2": round(area, 3),
        "dimension_status": "proposed_from_area",
        "assumption": "Rectangular plot; width/depth ratio supplied or provisionally assumed.",
    }


def _axes(grid: Mapping[str, Any], axis_name: str, origin: float, length: float) -> dict[str, float]:
    axes = grid.get(axis_name)
    if not isinstance(axes, list) or len(axes) < 2:
        raise GridLayoutError(f"grid.{axis_name} must contain at least two labelled axes.")
    result: dict[str, float] = {}
    previous = -math.inf
    for index, axis in enumerate(axes):
        if not isinstance(axis, Mapping):
            raise GridLayoutError(f"grid.{axis_name}[{index}] must be an object.")
        label = str(axis.get("id", "")).strip()
        if not label or label in result:
            raise GridLayoutError(f"grid.{axis_name}[{index}].id must be unique and non-empty.")
        coordinate = _finite(axis.get("coordinate_mm"), f"grid.{axis_name}[{index}].coordinate_mm")
        if coordinate <= previous:
            raise GridLayoutError(f"grid.{axis_name} coordinates must be strictly increasing.")
        if coordinate < origin - 1e-6 or coordinate > origin + length + 1e-6:
            raise GridLayoutError(f"Grid axis '{label}' lies outside the declared buildable footprint.")
        result[label] = coordinate
        previous = coordinate
    return result


def _rect_for_ref(reference: Mapping[str, Any], x_axes: Mapping[str, float], y_axes: Mapping[str, float],
                  footprint: Mapping[str, float], index: int) -> dict[str, float]:
    keys = ("x_start", "x_end", "y_start", "y_end")
    labels = {key: str(reference.get(key, "")).strip() for key in keys}
    if any(not value for value in labels.values()):
        raise GridLayoutError(f"spaces[{index}].grid_ref needs x_start, x_end, y_start and y_end.")
    try:
        x1, x2 = x_axes[labels["x_start"]], x_axes[labels["x_end"]]
        y1, y2 = y_axes[labels["y_start"]], y_axes[labels["y_end"]]
    except KeyError as exc:
        raise GridLayoutError(f"spaces[{index}] references an undefined grid axis '{exc.args[0]}'.") from exc
    if x2 <= x1 or y2 <= y1:
        raise GridLayoutError(f"spaces[{index}] grid end axes must be after start axes.")
    local_x = x1 - footprint["x_mm"]
    local_y = y1 - footprint["y_mm"]
    width = x2 - x1
    depth = y2 - y1
    if local_x < -1e-6 or local_y < -1e-6 or local_x + width > footprint["width_mm"] + 1e-6 or local_y + depth > footprint["depth_mm"] + 1e-6:
        raise GridLayoutError(f"spaces[{index}] lies outside the buildable footprint.")
    return {"x_mm": round(local_x, 3), "y_mm": round(local_y, 3),
            "width_mm": round(width, 3), "depth_mm": round(depth, 3)}


def _shared_boundary(a: Mapping[str, float], b: Mapping[str, float]) -> dict[str, float] | None:
    overlap_x = min(a["x_mm"] + a["width_mm"], b["x_mm"] + b["width_mm"]) - max(a["x_mm"], b["x_mm"])
    overlap_y = min(a["y_mm"] + a["depth_mm"], b["y_mm"] + b["depth_mm"]) - max(a["y_mm"], b["y_mm"])
    eps = 1.0
    if overlap_y >= MIN_CLEAR_ACCESS_MM:
        if abs(a["x_mm"] + a["width_mm"] - b["x_mm"]) <= eps:
            return {"orientation": "vertical", "length_mm": overlap_y,
                    "x_mm": (a["x_mm"] + a["width_mm"] + b["x_mm"]) / 2,
                    "y_mm": max(a["y_mm"], b["y_mm"]) + overlap_y / 2}
        if abs(b["x_mm"] + b["width_mm"] - a["x_mm"]) <= eps:
            return {"orientation": "vertical", "length_mm": overlap_y,
                    "x_mm": (b["x_mm"] + b["width_mm"] + a["x_mm"]) / 2,
                    "y_mm": max(a["y_mm"], b["y_mm"]) + overlap_y / 2}
    if overlap_x >= MIN_CLEAR_ACCESS_MM:
        if abs(a["y_mm"] + a["depth_mm"] - b["y_mm"]) <= eps:
            return {"orientation": "horizontal", "length_mm": overlap_x,
                    "x_mm": max(a["x_mm"], b["x_mm"]) + overlap_x / 2,
                    "y_mm": (a["y_mm"] + a["depth_mm"] + b["y_mm"]) / 2}
        if abs(b["y_mm"] + b["depth_mm"] - a["y_mm"]) <= eps:
            return {"orientation": "horizontal", "length_mm": overlap_x,
                    "x_mm": max(a["x_mm"], b["x_mm"]) + overlap_x / 2,
                    "y_mm": (b["y_mm"] + b["depth_mm"] + a["y_mm"]) / 2}
    return None


def validate_grid_space_layout(spec: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(spec, Mapping) or spec.get("schema_version") != SCHEMA_VERSION:
        raise GridLayoutError(f"schema_version must be {SCHEMA_VERSION}.")
    plot = spec.get("plot")
    if not isinstance(plot, Mapping):
        raise GridLayoutError("plot must define width_mm/depth_mm or area_m2.")
    if "area_m2" in plot and ("width_mm" not in plot or "depth_mm" not in plot):
        proposed = rectangle_from_area(plot["area_m2"], plot.get("aspect_ratio", 1.0))
        plot_width = proposed["width_mm"]
        plot_depth = proposed["depth_mm"]
        plot_status = proposed["dimension_status"]
        plot_assumption = proposed["assumption"]
    else:
        plot_width = _finite(plot.get("width_mm"), "plot.width_mm", minimum=1500)
        plot_depth = _finite(plot.get("depth_mm"), "plot.depth_mm", minimum=1500)
        plot_status = str(plot.get("dimension_status", "confirmed"))
        plot_assumption = None
    footprint = spec.get("buildable_footprint")
    if not isinstance(footprint, Mapping):
        raise GridLayoutError("buildable_footprint is required separately from the land boundary.")
    fx = _finite(footprint.get("x_mm", 0), "buildable_footprint.x_mm")
    fy = _finite(footprint.get("y_mm", 0), "buildable_footprint.y_mm")
    fw = _finite(footprint.get("width_mm"), "buildable_footprint.width_mm", minimum=1500)
    fd = _finite(footprint.get("depth_mm"), "buildable_footprint.depth_mm", minimum=1500)
    if fx + fw > plot_width + 1e-6 or fy + fd > plot_depth + 1e-6:
        raise GridLayoutError("The buildable footprint extends outside the plot boundary.")
    clean_footprint = {"x_mm": fx, "y_mm": fy, "width_mm": fw, "depth_mm": fd}

    grid = spec.get("grid")
    if not isinstance(grid, Mapping):
        raise GridLayoutError("grid is required; define labelled X and Y axes in plot coordinates.")
    x_axes = _axes(grid, "x_axes", fx, fw)
    y_axes = _axes(grid, "y_axes", fy, fd)
    spaces = spec.get("spaces")
    if not isinstance(spaces, list) or not 1 <= len(spaces) <= MAX_SPACES:
        raise GridLayoutError(f"spaces must contain between 1 and {MAX_SPACES} named zones.")

    ids: set[str] = set()
    names: set[str] = set()
    cleaned: list[dict[str, Any]] = []
    aliases: dict[str, str] = {}
    for index, space in enumerate(spaces):
        if not isinstance(space, Mapping):
            raise GridLayoutError(f"spaces[{index}] must be an object.")
        space_id = str(space.get("id", "")).strip()
        name = str(space.get("name", "")).strip()
        if not space_id or space_id in ids:
            raise GridLayoutError(f"spaces[{index}].id must be unique and non-empty.")
        if not name or len(name) > 100 or name.casefold() in names:
            raise GridLayoutError(f"spaces[{index}].name must be unique and contain 1 to 100 characters.")
        ids.add(space_id)
        names.add(name.casefold())
        aliases[space_id.casefold()] = space_id
        aliases[name.casefold()] = space_id
        ref = space.get("grid_ref")
        if not isinstance(ref, Mapping):
            raise GridLayoutError(f"space '{name}' requires a labelled grid_ref.")
        rect = _rect_for_ref(ref, x_axes, y_axes, clean_footprint, index)
        area = rect["width_mm"] * rect["depth_mm"] / 1_000_000
        kind = str(space.get("space_type", "room")).strip().casefold() or "room"
        if len(kind) > 40:
            raise GridLayoutError(f"space '{name}' has an invalid space_type.")
        target_area = None
        if space.get("target_area_m2") is not None:
            target_area = _finite(space["target_area_m2"], f"spaces[{index}].target_area_m2", minimum=0.01, maximum=1_000_000)
        minimum_area = None
        if space.get("min_area_m2") is not None:
            minimum_area = _finite(space["min_area_m2"], f"spaces[{index}].min_area_m2", minimum=0.01, maximum=1_000_000)
            if area + 1e-6 < minimum_area:
                raise GridLayoutError(f"space '{name}' is {area:.2f} m²; it is below the requested minimum of {minimum_area:.2f} m².")
        maximum_area = None
        if space.get("max_area_m2") is not None:
            maximum_area = _finite(space["max_area_m2"], f"spaces[{index}].max_area_m2", minimum=0.01, maximum=1_000_000)
            if area - 1e-6 > maximum_area:
                raise GridLayoutError(f"space '{name}' is {area:.2f} m²; it exceeds the requested maximum of {maximum_area:.2f} m².")
        if minimum_area is not None and maximum_area is not None and minimum_area > maximum_area:
            raise GridLayoutError(f"space '{name}' has min_area_m2 greater than max_area_m2.")
        adjacent_raw = space.get("adjacent_to", [])
        if not isinstance(adjacent_raw, list):
            raise GridLayoutError(f"space '{name}'.adjacent_to must be an array of space names or IDs.")
        adjacent = [str(value).strip() for value in adjacent_raw]
        if any(not value for value in adjacent) or len({value.casefold() for value in adjacent}) != len(adjacent):
            raise GridLayoutError(f"space '{name}' has empty or duplicate adjacent_to references.")
        is_entry = space.get("is_entry", False)
        if not isinstance(is_entry, bool):
            raise GridLayoutError(f"space '{name}'.is_entry must be boolean.")
        cleaned.append({
            "id": space_id, "name": name, "space_type": kind, "rect": rect,
            "area_m2": round(area, 3), "target_area_m2": target_area,
            "min_area_m2": minimum_area, "max_area_m2": maximum_area,
            "adjacent_to": adjacent, "is_entry": is_entry,
        })

    for index, a in enumerate(cleaned):
        ra = a["rect"]
        for b in cleaned[index + 1:]:
            rb = b["rect"]
            overlap_x = min(ra["x_mm"] + ra["width_mm"], rb["x_mm"] + rb["width_mm"]) - max(ra["x_mm"], rb["x_mm"])
            overlap_y = min(ra["y_mm"] + ra["depth_mm"], rb["y_mm"] + rb["depth_mm"]) - max(ra["y_mm"], rb["y_mm"])
            if overlap_x > 1e-6 and overlap_y > 1e-6:
                raise GridLayoutError(f"Named spaces '{a['name']}' and '{b['name']}' overlap.")

    requested_pairs: set[tuple[str, str]] = set()
    for space in cleaned:
        for reference in space["adjacent_to"]:
            target_id = aliases.get(reference.casefold())
            if target_id is None:
                raise GridLayoutError(f"space '{space['name']}' references unknown adjacent space '{reference}'.")
            if target_id == space["id"]:
                raise GridLayoutError(f"space '{space['name']}' cannot be adjacent to itself.")
            requested_pairs.add(tuple(sorted((space["id"], target_id))))

    graph: dict[str, set[str]] = {space["id"]: set() for space in cleaned}
    door_connections: list[dict[str, Any]] = []
    by_id = {space["id"]: space for space in cleaned}
    for i, a in enumerate(cleaned):
        for b in cleaned[i + 1:]:
            pair = tuple(sorted((a["id"], b["id"])))
            boundary = _shared_boundary(a["rect"], b["rect"])
            if pair in requested_pairs and boundary is None:
                raise GridLayoutError(
                    f"Requested adjacency '{a['name']}' ↔ '{b['name']}' is not physically possible: they do not share a wall with at least {MIN_CLEAR_ACCESS_MM:.0f} mm clear length."
                )
            if boundary is not None and (not requested_pairs or pair in requested_pairs):
                graph[a["id"]].add(b["id"])
                graph[b["id"]].add(a["id"])
                door_connections.append({"from": a["id"], "to": b["id"], **boundary})

    entry_candidates = [
        item for item in cleaned
        if item["is_entry"] or item["space_type"] == "foyer" or
        any(token in item["name"].casefold() for token in ("foyer", "entrance", "entry"))
    ]
    if not entry_candidates:
        entry_candidates = [
            item for item in cleaned
            if abs(item["rect"]["y_mm"]) <= 1.0
        ]
    if not entry_candidates:
        raise GridLayoutError("Mark one space as is_entry=true or place an entrance/foyer on the buildable footprint's south edge.")
    entry = entry_candidates[0]
    occupiable = {
        item["id"] for item in cleaned
        if item["space_type"] not in NON_OCCUPIABLE_TYPES
    }
    reached = {entry["id"]}
    queue = deque([entry["id"]])
    while queue:
        current = queue.popleft()
        for neighbour in graph[current]:
            if neighbour not in reached:
                reached.add(neighbour)
                queue.append(neighbour)
    unreachable = sorted(by_id[item]["name"] for item in occupiable - reached)
    if unreachable:
        raise GridLayoutError("The following spaces have no verified access path from the entry: " + ", ".join(unreachable))

    warnings: list[str] = []
    for item in cleaned:
        target = item["target_area_m2"]
        if target is not None and abs(item["area_m2"] - target) / target > AREA_TARGET_WARNING_RATIO:
            warnings.append(
                f"'{item['name']}' is {item['area_m2']:.2f} m² versus target {target:.2f} m²; review the grid allocation."
            )
    output = {
        "schema_version": SCHEMA_VERSION,
        "units": "mm",
        "plot": {
            "width_mm": plot_width, "depth_mm": plot_depth,
            "area_m2": round(plot_width * plot_depth / 1_000_000, 3),
            "dimension_status": plot_status,
            **({"assumption": plot_assumption} if plot_assumption else {}),
        },
        "buildable_footprint": clean_footprint,
        "grid": {
            "x_axes": [{"id": key, "coordinate_mm": value} for key, value in x_axes.items()],
            "y_axes": [{"id": key, "coordinate_mm": value} for key, value in y_axes.items()],
        },
        "spaces": cleaned,
        "circulation": {
            "entry_space_id": entry["id"],
            "reachable_space_count": len(reached & occupiable),
            "occupiable_space_count": len(occupiable),
            "all_spaces_reachable": not unreachable,
            "door_connection_candidates": door_connections,
            "native_doors_created": False,
        },
        "warnings": warnings,
        "design_status": "proposed",
        "requires_user_approval": True,
        "regulatory_compliance": "not_assessed",
    }
    return output
