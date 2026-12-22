"""Deterministic area-aware conceptual room placement for rectangular floor plates.

This solver creates non-overlapping room/reserve rectangles from explicit m² targets,
checks the total area budget, keeps distributed wall/structure allowances distinct
from spatial reserve zones, checks shared-wall access and returns exact coordinates.

It is a concept-layout generator, not a code-compliance checker or construction-ready
architectural design engine. Openings, wall build-ups, structure, daylight, fire/life
safety, accessibility and MEP routing still require host-native coordination/review.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, asdict
from typing import Any, Iterable, Mapping

from floorplan_contract import (
    FloorPlanError, _clean_boundary_polygon, _polygon_area_m2, _rect_inside_polygon,
    validate_floor_plan, wall_segments as build_wall_segments,
)

SCHEMA_VERSION = "nextai.area-aware-floorplan-layout.v1"
EPSILON_MM = 1e-6
DEFAULT_MIN_ACCESS_MM = 900.0
DEFAULT_MIN_ROOM_EDGE_MM = 900.0

ROOM_ASPECTS = {
    "living": 1.60, "sitting": 1.60, "lounge": 1.55, "family": 1.55,
    "dining": 1.40, "kitchen": 1.45, "bedroom": 1.25, "master": 1.35,
    "bath": 1.00, "toilet": 1.00, "wc": 1.00, "ensuite": 1.05,
    "pantry": 1.20, "store": 1.10, "storage": 1.10, "utility": 1.20,
    "study": 1.30, "office": 1.35, "laundry": 1.20, "gym": 1.45,
    "foyer": 1.40, "entrance": 1.40, "lobby": 1.50, "corridor": 2.50,
    "hall": 2.00,
}

SPATIAL_RESERVE_ASPECTS = {
    "stair": 1.45, "lift": 1.00, "circulation": 2.40,
    "corridor": 2.60, "shaft": 1.00, "service": 1.20, "core": 1.40,
}
DISTRIBUTED_RESERVE_TOKENS = ("wall", "partition", "structure", "column", "finish", "tolerance")


class FloorplanSolveError(ValueError):
    """Raised when a floorplan request is structurally invalid."""


class FloorplanGeometryFitError(FloorplanSolveError):
    """Raised when a valid room/reserve target cannot fit the stated footprint."""


@dataclass(frozen=True)
class Rect:
    x_mm: float
    y_mm: float
    width_mm: float
    depth_mm: float

    @property
    def right(self) -> float:
        return self.x_mm + self.width_mm

    @property
    def top(self) -> float:
        return self.y_mm + self.depth_mm

    @property
    def area_m2(self) -> float:
        return self.width_mm * self.depth_mm / 1_000_000.0


def _number(value: Any, label: str, *, minimum: float = 0.0) -> float:
    if isinstance(value, bool):
        raise FloorplanSolveError(f"{label} must be a number, not a boolean.")
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise FloorplanSolveError(f"{label} must be numeric.") from exc
    if not math.isfinite(result) or result < minimum:
        raise FloorplanSolveError(f"{label} must be finite and at least {minimum}.")
    return result


def _slug(value: str) -> str:
    value = re.sub(r"[^a-zA-Z0-9_-]+", "_", value.strip().lower()).strip("_")
    if not value:
        raise FloorplanSolveError("Room/reserve identifiers cannot be blank.")
    return value[:64]


def _aspect_for(name: str, room_type: str | None = None) -> float:
    text = f"{room_type or ''} {name}".lower()
    matches = [(token, ratio) for token, ratio in ROOM_ASPECTS.items() if token in text]
    if not matches:
        return 1.30
    return sorted(matches, key=lambda item: len(item[0]), reverse=True)[0][1]


def _reserve_aspect(name: str) -> float | None:
    lowered = name.lower()
    if any(token in lowered for token in DISTRIBUTED_RESERVE_TOKENS):
        return None
    matches = [(token, ratio) for token, ratio in SPATIAL_RESERVE_ASPECTS.items() if token in lowered]
    return sorted(matches, key=lambda item: len(item[0]), reverse=True)[0][1] if matches else None


def _make_dimensions(area_m2: float, aspect: float, max_width: float, max_depth: float,
                     minimum_width: float = 0.0, minimum_depth: float = 0.0) -> tuple[float, float]:
    area_mm2 = area_m2 * 1_000_000.0
    width = math.sqrt(area_mm2 * aspect)
    depth = area_mm2 / width
    options = [(width, depth), (depth, width)]
    feasible = [
        (w, d) for w, d in options
        if w <= max_width + EPSILON_MM and d <= max_depth + EPSILON_MM
        and w + EPSILON_MM >= minimum_width and d + EPSILON_MM >= minimum_depth
    ]
    if not feasible:
        raise FloorplanGeometryFitError(
            f"Area {area_m2:g} m² with preferred aspect {aspect:g} cannot satisfy the "
            f"floorplate/minimum dimensions ({minimum_width:g} x {minimum_depth:g} mm)."
        )
    # Keep the orientation closest to the requested aspect ratio.
    return min(feasible, key=lambda pair: abs(math.log((pair[0] / pair[1]) / aspect)))


def _intersects(a: Rect, b: Rect) -> bool:
    return not (
        a.right <= b.x_mm + EPSILON_MM or b.right <= a.x_mm + EPSILON_MM
        or a.top <= b.y_mm + EPSILON_MM or b.top <= a.y_mm + EPSILON_MM
    )


def _split_free_rectangle(free: Rect, used: Rect) -> list[Rect]:
    if not _intersects(free, used):
        return [free]
    result: list[Rect] = []
    if used.x_mm > free.x_mm + EPSILON_MM:
        result.append(Rect(free.x_mm, free.y_mm, used.x_mm - free.x_mm, free.depth_mm))
    if used.right < free.right - EPSILON_MM:
        result.append(Rect(used.right, free.y_mm, free.right - used.right, free.depth_mm))
    if used.y_mm > free.y_mm + EPSILON_MM:
        result.append(Rect(free.x_mm, free.y_mm, free.width_mm, used.y_mm - free.y_mm))
    if used.top < free.top - EPSILON_MM:
        result.append(Rect(free.x_mm, used.top, free.width_mm, free.top - used.top))
    return [item for item in result if item.width_mm > EPSILON_MM and item.depth_mm > EPSILON_MM]


def _prune_free_rectangles(rectangles: list[Rect]) -> list[Rect]:
    unique: list[Rect] = []
    for rect in rectangles:
        if any(
            abs(rect.x_mm - old.x_mm) < EPSILON_MM
            and abs(rect.y_mm - old.y_mm) < EPSILON_MM
            and abs(rect.width_mm - old.width_mm) < EPSILON_MM
            and abs(rect.depth_mm - old.depth_mm) < EPSILON_MM
            for old in unique
        ):
            continue
        unique.append(rect)
    keep = []
    for i, rect in enumerate(unique):
        contained = False
        for j, other in enumerate(unique):
            if i == j:
                continue
            if (
                rect.x_mm >= other.x_mm - EPSILON_MM
                and rect.y_mm >= other.y_mm - EPSILON_MM
                and rect.right <= other.right + EPSILON_MM
                and rect.top <= other.top + EPSILON_MM
            ):
                contained = True
                break
        if not contained:
            keep.append(rect)
    return keep


def _polygon_scanline_intervals(
    polygon: list[dict[str, float]], y_mm: float,
) -> list[tuple[float, float]]:
    intersections = []
    vertices = [(point["x_mm"], point["y_mm"]) for point in polygon]
    for index, first in enumerate(vertices):
        second = vertices[(index + 1) % len(vertices)]
        y1, y2 = first[1], second[1]
        # Half-open crossing rule avoids counting a polygon vertex twice.
        if (y1 <= y_mm < y2) or (y2 <= y_mm < y1):
            x = first[0] + (y_mm - y1) * (second[0] - first[0]) / (y2 - y1)
            intersections.append(x)
    intersections.sort()
    return [
        (intersections[index], intersections[index + 1])
        for index in range(0, len(intersections) - 1, 2)
        if intersections[index + 1] - intersections[index] > EPSILON_MM
    ]


def _polygon_candidate_positions(
    free_area: Rect,
    candidate_width: float,
    candidate_depth: float,
    polygon: list[dict[str, float]],
) -> list[tuple[float, float]]:
    """Generate deterministic axis-aligned room candidates inside a polygon."""
    x_values = {free_area.x_mm, free_area.right - candidate_width}
    y_values = {free_area.y_mm, free_area.top - candidate_depth}
    vertices = [(point["x_mm"], point["y_mm"]) for point in polygon]
    for x, y in vertices:
        x_values.update((x, x - candidate_width))
        y_values.update((y, y - candidate_depth))

    candidates: set[tuple[float, float]] = set()
    polygon_top = max(point["y_mm"] for point in polygon)
    for y in sorted(y_values):
        if y < free_area.y_mm - EPSILON_MM or y + candidate_depth > free_area.top + EPSILON_MM:
            continue
        if y < -EPSILON_MM or y + candidate_depth > polygon_top + EPSILON_MM:
            continue
        sample_offset = min(0.1, candidate_depth / 100.0)
        lower_intervals = _polygon_scanline_intervals(polygon, y + sample_offset)
        upper_intervals = _polygon_scanline_intervals(polygon, y + candidate_depth - sample_offset)
        for lower_left, lower_right in lower_intervals:
            for upper_left, upper_right in upper_intervals:
                left = max(lower_left, upper_left, free_area.x_mm)
                right = min(lower_right, upper_right, free_area.right)
                if right - left >= candidate_width - EPSILON_MM:
                    x_values.update((left, right - candidate_width))
        for x in sorted(x_values):
            if x < free_area.x_mm - EPSILON_MM or x + candidate_width > free_area.right + EPSILON_MM:
                continue
            if _rect_inside_polygon(x, y, candidate_width, candidate_depth, polygon):
                candidates.add((round(x, 6), round(y, 6)))
    return sorted(candidates, key=lambda point: (point[1], point[0]))


def _pack(
    items: list[dict[str, Any]],
    width: float,
    depth: float,
    boundary_polygon: list[dict[str, float]] | None = None,
) -> dict[str, Rect] | None:
    free = [Rect(0.0, 0.0, width, depth)]
    placed: dict[str, Rect] = {}
    for item in items:
        w, d = item["base_width_mm"], item["base_depth_mm"]
        candidates = []
        for free_index, area in enumerate(free):
            for candidate_width, candidate_depth, rotated in ((w, d, False), (d, w, True)):
                if candidate_width > area.width_mm + EPSILON_MM or candidate_depth > area.depth_mm + EPSILON_MM:
                    continue
                if boundary_polygon is None:
                    positions = [(area.x_mm, area.y_mm)]
                else:
                    positions = _polygon_candidate_positions(
                        area, candidate_width, candidate_depth, boundary_polygon
                    )
                for x, y in positions:
                    leftover_w = area.width_mm - candidate_width
                    leftover_d = area.depth_mm - candidate_depth
                    short_fit = min(leftover_w, leftover_d)
                    long_fit = max(leftover_w, leftover_d)
                    candidates.append((
                        short_fit, long_fit, y, x, rotated,
                        free_index, candidate_width, candidate_depth,
                    ))
        if not candidates:
            return None
        choice = min(candidates)
        _, _, y, x, _, _, candidate_width, candidate_depth = choice
        used = Rect(x, y, candidate_width, candidate_depth)
        placed[item["id"]] = used
        new_free: list[Rect] = []
        for area in free:
            new_free.extend(_split_free_rectangle(area, used))
        free = _prune_free_rectangles(new_free)
    return placed


def _shared_wall(a: Rect, b: Rect) -> float:
    vertical_overlap = max(0.0, min(a.top, b.top) - max(a.y_mm, b.y_mm))
    horizontal_overlap = max(0.0, min(a.right, b.right) - max(a.x_mm, b.x_mm))
    if abs(a.right - b.x_mm) <= EPSILON_MM or abs(b.right - a.x_mm) <= EPSILON_MM:
        return vertical_overlap
    if abs(a.top - b.y_mm) <= EPSILON_MM or abs(b.top - a.y_mm) <= EPSILON_MM:
        return horizontal_overlap
    return 0.0


def _touches_side(rect: Rect, width: float, depth: float, side: str) -> bool:
    side = side.lower()
    return {
        "south": abs(rect.y_mm) <= EPSILON_MM,
        "north": abs(rect.top - depth) <= EPSILON_MM,
        "west": abs(rect.x_mm) <= EPSILON_MM,
        "east": abs(rect.right - width) <= EPSILON_MM,
    }.get(side, False)


def _prepare_items(
    spec: Mapping[str, Any], width: float, depth: float, footprint_area_m2: float | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    room_program = spec.get("room_program")
    reserves = spec.get("area_reserves_m2", {})
    if not isinstance(room_program, list) or not room_program:
        raise FloorplanSolveError("room_program must contain at least one room.")
    if not isinstance(reserves, Mapping):
        raise FloorplanSolveError("area_reserves_m2 must be a named mapping of measured reserve areas.")

    rooms: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, room in enumerate(room_program):
        if not isinstance(room, Mapping):
            raise FloorplanSolveError(f"room_program[{index}] must be an object.")
        name = str(room.get("name") or room.get("id") or "").strip()
        room_id = str(room.get("id") or _slug(name))
        if not name or not room_id or room_id in seen:
            raise FloorplanSolveError(f"Room at index {index} needs a unique ID and name.")
        seen.add(room_id)
        area = _number(room.get("target_area_m2"), f"{room_id}.target_area_m2", minimum=0.01)
        aspect = _number(room.get("preferred_aspect_ratio", _aspect_for(name, room.get("room_type"))),
                         f"{room_id}.preferred_aspect_ratio", minimum=0.2)
        min_room_edge = _number(
            spec.get("minimum_room_edge_mm", DEFAULT_MIN_ROOM_EDGE_MM),
            "minimum_room_edge_mm", minimum=1.0,
        )
        min_width = _number(room.get("minimum_width_mm", min_room_edge), f"{room_id}.minimum_width_mm")
        min_depth = _number(room.get("minimum_depth_mm", min_room_edge), f"{room_id}.minimum_depth_mm")
        base_width, base_depth = _make_dimensions(area, aspect, width, depth, min_width, min_depth)
        rooms.append({
            "id": room_id, "name": name, "kind": "room", "space_type": str(room.get("room_type") or "room"),
            "area_m2": area, "preferred_aspect_ratio": aspect,
            "base_width_mm": base_width, "base_depth_mm": base_depth,
            "must_be_adjacent_to": list(room.get("must_be_adjacent_to") or []),
        })

    spatial_zones = []
    distributed_reserves = {}
    for name, raw_area in reserves.items():
        reserve_name = str(name).strip()
        if not reserve_name:
            raise FloorplanSolveError("Reserve names cannot be blank.")
        area = _number(raw_area, f"area_reserves_m2.{reserve_name}")
        if area <= 0:
            continue
        aspect = _reserve_aspect(reserve_name)
        if aspect is None:
            distributed_reserves[reserve_name] = area
            continue
        zone_id = "reserve_" + _slug(reserve_name)
        if zone_id in seen:
            raise FloorplanSolveError(f"Reserve ID conflicts with room ID: {zone_id}")
        base_width, base_depth = _make_dimensions(area, aspect, width, depth)
        tokens = reserve_name.lower()
        space_type = (
            "stair" if "stair" in tokens else "lift" if "lift" in tokens else
            "corridor" if "circulation" in tokens or "corridor" in tokens else
            "shaft" if "shaft" in tokens else "service"
        )
        spatial_zones.append({
            "id": zone_id, "name": reserve_name, "kind": "spatial_reserve",
            "space_type": space_type, "area_m2": area,
            "preferred_aspect_ratio": aspect,
            "base_width_mm": base_width, "base_depth_mm": base_depth,
            "must_be_adjacent_to": [],
        })

    room_area = sum(item["area_m2"] for item in rooms)
    reserve_area = sum(_number(v, f"area_reserves_m2.{k}") for k, v in reserves.items())
    gross = footprint_area_m2 if footprint_area_m2 is not None else width * depth / 1_000_000.0
    remaining = gross - room_area - reserve_area
    return rooms + spatial_zones, {
        "gross_floor_plate_area_m2": gross,
        "room_target_area_m2": room_area,
        "reserved_area_total_m2": reserve_area,
        "spatial_reserve_area_m2": sum(item["area_m2"] for item in spatial_zones),
        "distributed_reserve_area_m2": sum(distributed_reserves.values()),
        "distributed_reserves_m2": distributed_reserves,
        "allocable_room_and_spatial_area_m2": gross - sum(distributed_reserves.values()),
        "remaining_area_m2": remaining,
    }


def solve_floorplan(spec: Mapping[str, Any]) -> dict[str, Any]:
    """Create a non-overlapping rectangular concept layout from a measured room schedule."""
    if not isinstance(spec, Mapping):
        raise FloorplanSolveError("Floorplan request must be an object.")
    plate = spec.get("floor_plate")
    if not isinstance(plate, Mapping):
        raise FloorplanSolveError("floor_plate with width_mm and depth_mm is required.")
    width = _number(plate.get("width_mm"), "floor_plate.width_mm", minimum=1500.0)
    depth = _number(plate.get("depth_mm"), "floor_plate.depth_mm", minimum=1500.0)
    try:
        boundary_polygon = _clean_boundary_polygon(
            plate.get("boundary_polygon_mm"), width, depth
        )
    except FloorPlanError as exc:
        raise FloorplanSolveError(f"Invalid irregular floor-plate boundary: {exc}") from exc
    footprint_area = _polygon_area_m2(boundary_polygon) if boundary_polygon else None
    try:
        items, budget = _prepare_items(spec, width, depth, footprint_area)
    except FloorplanGeometryFitError as exc:
        return {
            "schema_version": SCHEMA_VERSION,
            "status": "GEOMETRIC_PACKING_FAILED",
            "floor_plate": {"width_mm": width, "depth_mm": depth},
            "area_budget": None,
            "placements": [],
            "automatic_room_resizing": False,
            "requires_user_approval_for_reallocation": True,
            "reason": str(exc),
        }
    if budget["remaining_area_m2"] < -0.001:
        return {
            "schema_version": SCHEMA_VERSION,
            "status": "AREA_BUDGET_EXCEEDED",
            "floor_plate": {"width_mm": width, "depth_mm": depth},
            "area_budget": budget,
            "placements": [],
            "automatic_room_resizing": False,
            "requires_user_approval_for_reallocation": True,
            "reason": "Room targets plus measured reserves exceed the gross floorplate area.",
        }

    entry_id = str(spec.get("entry_room_id") or "").strip()
    if not entry_id:
        for item in items:
            if item["kind"] != "room":
                continue
            label = (item["name"] + " " + item["space_type"]).lower()
            if any(token in label for token in ("entrance", "foyer", "entry", "lobby")):
                entry_id = item["id"]
                break
    entry_side = str(spec.get("entry_side") or "south").lower()
    if entry_side not in {"south", "north", "east", "west"}:
        raise FloorplanSolveError("entry_side must be south, north, east or west.")
    access_width = _number(spec.get("minimum_shared_wall_for_access_mm", DEFAULT_MIN_ACCESS_MM),
                           "minimum_shared_wall_for_access_mm", minimum=1.0)

    # Try several deterministic placement orders; select the best accessible result.
    orderings = [
        sorted(items, key=lambda item: (item["id"] != entry_id, -item["area_m2"], item["id"])),
        sorted(items, key=lambda item: (item["id"] != entry_id,
                                       -max(item["base_width_mm"], item["base_depth_mm"]), item["id"])),
        sorted(items, key=lambda item: (
            item["id"] != entry_id,
            0 if item["kind"] == "spatial_reserve" else 1,
            -item["area_m2"], item["id"]
        )),
    ]
    candidates = []
    for ordering in orderings:
        placements = _pack(ordering, width, depth, boundary_polygon)
        if placements is None:
            continue
        adjacency = []
        # Shafts and service-only zones consume measured area, but are not
        # occupiable rooms that need a 900 mm shared-wall access path.
        access_space_ids = {
            item["id"] for item in items
            if item["kind"] == "room" or item.get("space_type") in {"stair", "lift", "corridor"}
        }
        graph = {space_id: set() for space_id in access_space_ids}
        for i, first in enumerate(items):
            for second in items[i + 1:]:
                shared = _shared_wall(placements[first["id"]], placements[second["id"]])
                if shared >= access_width:
                    adjacency.append({
                        "space_a": first["id"], "space_b": second["id"],
                        "shared_wall_mm": round(shared, 3),
                    })
                    if first["id"] in graph and second["id"] in graph:
                        graph[first["id"]].add(second["id"])
                        graph[second["id"]].add(first["id"])
        required_pairs = []
        missing_required = []
        by_id = {item["id"]: item for item in items}
        for item in items:
            for other_id in item["must_be_adjacent_to"]:
                if other_id not in by_id:
                    missing_required.append({"space_id": item["id"], "missing_space_id": other_id,
                                             "reason": "referenced_space_not_found"})
                    continue
                pair = _shared_wall(placements[item["id"]], placements[other_id])
                required_pairs.append({"space_a": item["id"], "space_b": other_id,
                                       "shared_wall_mm": round(pair, 3),
                                       "satisfied": pair >= access_width})
                if pair < access_width:
                    missing_required.append({"space_id": item["id"], "missing_space_id": other_id,
                                             "shared_wall_mm": round(pair, 3),
                                             "reason": "minimum_shared_wall_not_met"})
        entry_touches = (
            entry_id in placements and _touches_side(placements[entry_id], width, depth, entry_side)
        )
        reachable = set()
        if entry_id in graph:
            pending = [entry_id]
            while pending:
                current = pending.pop()
                if current in reachable:
                    continue
                reachable.add(current)
                pending.extend(graph[current] - reachable)
        unreachable = sorted(set(graph) - reachable) if entry_id else sorted(graph)
        score = (
            len(missing_required),
            0 if entry_touches else 1,
            len(unreachable),
            -len(adjacency),
            len(placements),
        )
        candidates.append((score, placements, adjacency, required_pairs, missing_required,
                           entry_touches, sorted(reachable), unreachable))

    if not candidates:
        return {
            "schema_version": SCHEMA_VERSION,
            "status": "GEOMETRIC_PACKING_FAILED",
            "floor_plate": {"width_mm": width, "depth_mm": depth},
            "area_budget": budget,
            "placements": [],
            "automatic_room_resizing": False,
            "reason": "The individual room/reserve rectangles do not fit the stated footprint and minimum dimensions.",
        }

    score, placements, adjacency, required_pairs, missing_required, entry_touches, reachable, unreachable = min(
        candidates, key=lambda item: item[0]
    )
    placement_records = []
    item_by_id = {item["id"]: item for item in items}
    for item_id, rect in sorted(placements.items()):
        item = item_by_id[item_id]
        placement_records.append({
            "id": item_id, "name": item["name"], "kind": item["kind"],
            "space_type": item["space_type"],
            "x_mm": round(rect.x_mm, 3), "y_mm": round(rect.y_mm, 3),
            "width_mm": round(rect.width_mm, 3), "depth_mm": round(rect.depth_mm, 3),
            "area_m2": round(rect.area_m2, 4),
            "target_area_m2": item["area_m2"],
            "actual_aspect_ratio": round(rect.width_mm / rect.depth_mm, 4),
        })
    required_ok = not missing_required
    all_reachable = bool(entry_id) and not unreachable
    status = "PASS" if required_ok and all_reachable and entry_touches else "CONCEPT_LAYOUT_REQUIRES_REVIEW"
    packed_area = sum(item["area_m2"] for item in items)
    geometric_remainder = budget["gross_floor_plate_area_m2"] - packed_area

    # Room rectangles are space allocations, not independently closed wall boxes.
    # Validate them against the shared host-neutral floor-plan contract and emit
    # its single external perimeter plus deduplicated shared internal partitions.
    native_plan_input = {
        "schema_version": "1.0.0",
        "units": "mm",
        "building_name": str(spec.get("building_name") or "NextAI Area-Aware Floor Plan"),
        "building_type": str(spec.get("building_type") or "residential"),
        "storey_name": str(spec.get("storey_name") or "Ground Floor"),
        "envelope": {
            "width_mm": width, "depth_mm": depth,
            **({"boundary_polygon_mm": boundary_polygon} if boundary_polygon else {}),
        },
        "wall_height_mm": spec.get("wall_height_mm", 3000),
        "wall_thickness_mm": spec.get("wall_thickness_mm", 200),
        "rooms": [
            {
                "id": item["id"],
                "name": item["name"],
                "space_type": item["space_type"],
                "is_entry": item["id"] == entry_id,
                "target_area_m2": item["area_m2"],
                "rect": {
                    "x_mm": placements[item["id"]].x_mm,
                    "y_mm": placements[item["id"]].y_mm,
                    "width_mm": placements[item["id"]].width_mm,
                    "depth_mm": placements[item["id"]].depth_mm,
                },
                "dimension_status": "proposed",
            }
            for item in items
        ],
        "openings": list(spec.get("openings") or []),
    }
    try:
        native_plan = validate_floor_plan(native_plan_input)
        native_walls = build_wall_segments(native_plan)
    except FloorPlanError as exc:
        return {
            "schema_version": SCHEMA_VERSION,
            "status": "NATIVE_WALL_TOPOLOGY_FAILED",
            "floor_plate": {"width_mm": width, "depth_mm": depth},
            "area_budget": budget,
            "placements": placement_records,
            "automatic_room_resizing": False,
            "reason": f"The shared host-native floor-plan contract rejected the proposed layout: {exc}",
        }

    exterior_wall_count = sum(item["kind"] == "exterior" for item in native_walls)
    expected_exterior_edges = len(boundary_polygon) if boundary_polygon else 4
    if exterior_wall_count != expected_exterior_edges:
        return {
            "schema_version": SCHEMA_VERSION,
            "status": "NATIVE_WALL_TOPOLOGY_FAILED",
            "floor_plate": {"width_mm": width, "depth_mm": depth},
            "area_budget": budget,
            "placements": placement_records,
            "automatic_room_resizing": False,
            "reason": f"Expected one external perimeter with {expected_exterior_edges} boundary edges; produced {exterior_wall_count} exterior segments.",
        }

    return {
        "schema_version": SCHEMA_VERSION,
        "status": status,
        "layout_kind": "polygon_constrained_rectangular_rooms" if boundary_polygon else "rectangular_concept_layout",
        "floor_plate": {
            "width_mm": width, "depth_mm": depth, "entry_side": entry_side,
            **({"boundary_polygon_mm": boundary_polygon} if boundary_polygon else {}),
        },
        "area_budget": {
            **{key: round(value, 4) if isinstance(value, (int, float)) else value
               for key, value in budget.items() if key != "distributed_reserves_m2"},
            "distributed_reserves_m2": budget["distributed_reserves_m2"],
            "unallocated_after_all_room_and_reserve_targets_m2": round(budget["remaining_area_m2"], 4),
            "geometric_remainder_after_placed_rooms_and_zones_m2": round(geometric_remainder, 4),
        },
        "placements": placement_records,
        "native_floor_plan_contract": native_plan,
        "native_wall_segments": native_walls,
        "wall_topology": {
            "external_wall_segment_count": exterior_wall_count,
            "internal_partition_segment_count": sum(item["kind"] == "partition" for item in native_walls),
            "room_rectangles_are_space_bounds_not_closed_wall_boxes": True,
            "one_external_envelope_only": True,
            "shared_internal_boundaries_are_deduplicated": True,
            "geometry_rule": (
                "Build the supplied external polygon perimeter once. Create interior partitions "
                "only on room-space boundaries inside the footprint, and emit each shared "
                "collinear boundary once. Never draw a closed wall rectangle around every room."
            ),
        },
        "native_floor_plan_status": (
            "READY_FOR_HOST_APPROVAL" if status == "PASS" else "PREVIEW_ONLY_REVIEW_REQUIRED"
        ),
        "shared_wall_adjacencies": adjacency,
        "required_adjacency_checks": required_pairs,
        "entry_access": {
            "entry_room_id": entry_id or None, "entry_side": entry_side,
            "entry_touches_requested_exterior_edge": bool(entry_touches),
            "all_placed_spaces_reachable_through_shared_walls": bool(all_reachable),
            "reachable_space_ids": reachable, "unreachable_space_ids": unreachable,
            "minimum_shared_wall_for_access_mm": access_width,
        },
        "unmet_required_adjacencies": missing_required,
        "automatic_room_resizing": False,
        "requires_user_approval_for_reallocation": True,
        "needs_architectural_review": True,
        "scope_limitations": [
            "Room and spatial-reserve zones remain axis-aligned rectangles constrained to the supplied polygon footprint; diagonal boundary wedges may remain unallocated and need architectural review.",
            "Room and spatial-reserve rectangles are conceptual placement zones, not wall-centreline construction geometry.",
            "Distributed wall/partition/structure reserves are counted in area but are not represented as room-shaped objects.",
            "Door openings, door swings, windows, daylight, fire escape, accessibility, structure and MEP routing are not validated by this packer.",
            "A PASS means the rectangular area/adjacency/access tests passed; it is not a code-compliance or construction approval.",
        ],
    }
