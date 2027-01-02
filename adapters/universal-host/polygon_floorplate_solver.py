"""First-stage deterministic room allocation inside a simple polygon floorplate.

This is a constrained concept planner, not a polygon-wall constructor. It accepts
one straight-segment outer ring and places exact-area, axis-aligned rectangular
room/reserve zones wholly inside that measured perimeter. It never approximates
a concave perimeter with its bounding rectangle for area budgeting or placement.
Holes, multiple components, curved edges and non-rectangular room partitions are
rejected with an explicit capability boundary.
"""
from __future__ import annotations

import math
from typing import Any, Mapping

import area_aware_floorplan_solver as base


def _cross(a: tuple[float, float], b: tuple[float, float], c: tuple[float, float]) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_segment(point, start, end, tolerance: float = base.EPSILON_MM) -> bool:
    if abs(_cross(start, end, point)) > tolerance * max(1.0, math.dist(start, end)):
        return False
    return (
        min(start[0], end[0]) - tolerance <= point[0] <= max(start[0], end[0]) + tolerance
        and min(start[1], end[1]) - tolerance <= point[1] <= max(start[1], end[1]) + tolerance
    )


def _segments_intersect(a, b, c, d, tolerance: float = base.EPSILON_MM) -> bool:
    ab_c, ab_d = _cross(a, b, c), _cross(a, b, d)
    cd_a, cd_b = _cross(c, d, a), _cross(c, d, b)
    if (
        ((ab_c > tolerance and ab_d < -tolerance) or (ab_c < -tolerance and ab_d > tolerance))
        and ((cd_a > tolerance and cd_b < -tolerance) or (cd_a < -tolerance and cd_b > tolerance))
    ):
        return True
    return any(
        abs(value) <= tolerance and _on_segment(point, start, end, tolerance)
        for value, point, start, end in (
            (ab_c, c, a, b), (ab_d, d, a, b), (cd_a, a, c, d), (cd_b, b, c, d)
        )
    )


def _point_in_polygon(point: tuple[float, float], ring: list[tuple[float, float]]) -> bool:
    inside = False
    x, y = point
    for start, end in zip(ring, ring[1:] + ring[:1]):
        if _on_segment(point, start, end):
            return True
        x1, y1 = start
        x2, y2 = end
        if (y1 > y) != (y2 > y):
            crossing_x = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < crossing_x:
                inside = not inside
    return inside


def _area(ring: list[tuple[float, float]]) -> float:
    return abs(sum(
        a[0] * b[1] - b[0] * a[1]
        for a, b in zip(ring, ring[1:] + ring[:1])
    )) / 2.0


def _read_floorplate(geometry: Any):
    if not isinstance(geometry, Mapping) or geometry.get("kind") != "polygon":
        raise base.FloorplanSolveError(
            "floor_plate.geometry must be a canonical kind='polygon' geometry object."
        )
    components = geometry.get("components")
    if not isinstance(components, list) or len(components) != 1 or not isinstance(components[0], Mapping):
        raise base.FloorplanSolveError(
            "Polygonal floorplate packing currently requires exactly one polygon component."
        )
    component = components[0]
    holes = component.get("holes", [])
    if holes not in (None, []):
        raise base.FloorplanSolveError(
            "Polygonal floorplate packing does not yet support interior holes/voids; use the semantic v2 geometry path."
        )
    outer = component.get("outer_ring")
    if not isinstance(outer, Mapping) or outer.get("kind") != "linear":
        raise base.FloorplanSolveError(
            "Polygonal floorplate outer_ring must use straight linear segments in this solver version."
        )
    raw = outer.get("points")
    if not isinstance(raw, list) or len(raw) < 4:
        raise base.FloorplanSolveError("Polygonal floorplate requires at least four boundary points.")

    points = []
    for index, point in enumerate(raw):
        if not isinstance(point, (list, tuple)) or len(point) != 2:
            raise base.FloorplanSolveError(
                f"floor_plate.geometry.outer_ring.points[{index}] must be a 2D point."
            )
        points.append((
            base._number(point[0], f"floor_plate.geometry.outer_ring.points[{index}][0]"),
            base._number(point[1], f"floor_plate.geometry.outer_ring.points[{index}][1]"),
        ))
    if points[0] == points[-1]:
        points.pop()
    if len(set(points)) < 4:
        raise base.FloorplanSolveError("Polygonal floorplate requires at least four distinct vertices.")
    count = len(points)
    for index in range(count):
        if math.dist(points[index], points[(index + 1) % count]) <= base.EPSILON_MM:
            raise base.FloorplanSolveError("Polygonal floorplate contains a zero-length boundary edge.")
    for i in range(count):
        for j in range(i + 1, count):
            if j in {i, (i + 1) % count} or (j + 1) % count in {i, (i + 1) % count}:
                continue
            if _segments_intersect(points[i], points[(i + 1) % count],
                                   points[j], points[(j + 1) % count]):
                raise base.FloorplanSolveError(
                    "Polygonal floorplate boundary self-intersects or touches non-adjacent edges."
                )

    area_mm2 = _area(points)
    if area_mm2 < 1_500_000.0:
        raise base.FloorplanSolveError("Polygonal floorplate area must be at least 1.5 m².")
    min_x = min(point[0] for point in points)
    min_y = min(point[1] for point in points)
    max_x = max(point[0] for point in points)
    max_y = max(point[1] for point in points)
    width, depth = max_x - min_x, max_y - min_y
    if width < 1500.0 or depth < 1500.0:
        raise base.FloorplanSolveError(
            "Polygonal floorplate bounding dimensions must each be at least 1,500 mm."
        )
    normalized = [(x - min_x, y - min_y) for x, y in points]
    return normalized, width, depth, area_mm2 / 1_000_000.0, (min_x, min_y)


def _rect_inside_polygon(rect: base.Rect, ring: list[tuple[float, float]]) -> bool:
    corners = [
        (rect.x_mm, rect.y_mm), (rect.right, rect.y_mm),
        (rect.right, rect.top), (rect.x_mm, rect.top),
    ]
    probes = corners + [
        ((corners[i][0] + corners[(i + 1) % 4][0]) / 2,
         (corners[i][1] + corners[(i + 1) % 4][1]) / 2)
        for i in range(4)
    ] + [(rect.x_mm + rect.width_mm / 2, rect.y_mm + rect.depth_mm / 2)]
    if not all(_point_in_polygon(point, ring) for point in probes):
        return False

    rect_edges = list(zip(corners, corners[1:] + corners[:1]))
    polygon_edges = list(zip(ring, ring[1:] + ring[:1]))
    for polygon_start, polygon_end in polygon_edges:
        for rect_start, rect_end in rect_edges:
            c1 = _cross(polygon_start, polygon_end, rect_start)
            c2 = _cross(polygon_start, polygon_end, rect_end)
            c3 = _cross(rect_start, rect_end, polygon_start)
            c4 = _cross(rect_start, rect_end, polygon_end)
            if c1 * c2 < -base.EPSILON_MM and c3 * c4 < -base.EPSILON_MM:
                return False
        if (
            rect.x_mm + base.EPSILON_MM < polygon_start[0] < rect.right - base.EPSILON_MM
            and rect.y_mm + base.EPSILON_MM < polygon_start[1] < rect.top - base.EPSILON_MM
        ):
            return False
    return True


def solve_polygon_floorplate(spec: Mapping[str, Any]) -> dict[str, Any]:
    plate = spec.get("floor_plate")
    if not isinstance(plate, Mapping):
        raise base.FloorplanSolveError("floor_plate.geometry is required for polygonal envelope packing.")
    ring, width, depth, floor_area_m2, source_origin = _read_floorplate(plate.get("geometry"))
    for key, actual in (("width_mm", width), ("depth_mm", depth)):
        if plate.get(key) is not None:
            declared = base._number(plate[key], f"floor_plate.{key}", minimum=1500.0)
            if abs(declared - actual) > 1.0:
                raise base.FloorplanSolveError(
                    f"floor_plate.{key} does not match the polygon's computed bounding dimension {actual:g} mm."
                )

    items, budget = base._prepare_items(spec, width, depth)
    bbox_area = width * depth / 1_000_000.0
    budget = dict(budget)
    budget["gross_floor_plate_area_m2"] = floor_area_m2
    budget["allocable_room_and_spatial_area_m2"] = floor_area_m2 - budget["distributed_reserve_area_m2"]
    budget["remaining_area_m2"] = floor_area_m2 - budget["room_target_area_m2"] - budget["reserved_area_total_m2"]
    if budget["remaining_area_m2"] < -0.001:
        return {
            "schema_version": base.SCHEMA_VERSION,
            "status": "AREA_BUDGET_EXCEEDED",
            "layout_kind": "polygonal_envelope_rectangular_space_allocations",
            "floor_plate": {"width_mm": width, "depth_mm": depth, "area_m2": round(floor_area_m2, 4)},
            "area_budget": budget,
            "placements": [],
            "automatic_room_resizing": False,
            "requires_user_approval_for_reallocation": True,
            "reason": "Room targets plus measured reserves exceed the measured polygonal gross floor area.",
        }

    entry_id = str(spec.get("entry_room_id") or "").strip()
    if not entry_id:
        entry_id = next((
            item["id"] for item in items if item["kind"] == "room"
            and any(token in (item["name"] + " " + item["space_type"]).casefold()
                    for token in ("entrance", "foyer", "entry", "lobby"))
        ), "")
    access_policy = base._load_solver_access_policy()
    access_width = base._number(
        spec.get("minimum_shared_wall_for_access_mm", access_policy["default_minimum_shared_wall_mm"]),
        "minimum_shared_wall_for_access_mm", minimum=1.0,
    )
    packing_items, ensuite_expansions = base._build_ensuite_packing_groups(items, access_width)
    orders = [
        sorted(packing_items, key=lambda item: (item["id"] != entry_id, -item["area_m2"], item["id"])),
        sorted(packing_items, key=lambda item: (item["id"] != entry_id,
               -max(item["base_width_mm"], item["base_depth_mm"]), item["id"])),
        sorted(packing_items, key=lambda item: (item["id"] != entry_id,
               0 if item["kind"] == "spatial_reserve" else 1, -item["area_m2"], item["id"])),
    ]
    packed_candidates = []
    for ordering in orders:
        packed = base._pack(
            ordering, width, depth, access_width,
            candidate_is_valid=lambda candidate: _rect_inside_polygon(candidate, ring),
        )
        if packed is None:
            continue
        placements = base._expand_ensuite_packing_groups(packed, ensuite_expansions)
        if not all(_rect_inside_polygon(rect, ring) for rect in placements.values()):
            continue

        adjacency = []
        access_ids = {
            item["id"] for item in items
            if item["kind"] == "room" or item.get("space_type") in {"stair", "lift", "corridor"}
        }
        graph = {item_id: set() for item_id in access_ids}
        for index, first in enumerate(items):
            for second in items[index + 1:]:
                shared = base._shared_wall(placements[first["id"]], placements[second["id"]])
                if shared >= access_width:
                    adjacency.append({
                        "space_a": first["id"], "space_b": second["id"],
                        "shared_wall_mm": round(shared, 3),
                    })
                    if first["id"] in graph and second["id"] in graph:
                        graph[first["id"]].add(second["id"])
                        graph[second["id"]].add(first["id"])

        required = []
        unmet = []
        by_id = {item["id"]: item for item in items}
        for item in items:
            for target_id in item["must_be_adjacent_to"]:
                if target_id not in by_id:
                    unmet.append({"space_id": item["id"], "missing_space_id": target_id,
                                  "reason": "referenced_space_not_found"})
                    continue
                shared = base._shared_wall(placements[item["id"]], placements[target_id])
                required.append({
                    "space_a": item["id"], "space_b": target_id,
                    "shared_wall_mm": round(shared, 3), "satisfied": shared >= access_width,
                })
                if shared < access_width:
                    unmet.append({"space_id": item["id"], "missing_space_id": target_id,
                                  "shared_wall_mm": round(shared, 3), "reason": "minimum_shared_wall_not_met"})

        reachable: set[str] = set()
        if entry_id in graph:
            pending = [entry_id]
            while pending:
                current = pending.pop()
                if current in reachable:
                    continue
                reachable.add(current)
                pending.extend(graph[current] - reachable)
        unreachable = sorted(set(graph) - reachable) if entry_id else sorted(graph)
        packed_candidates.append((
            (len(unmet), len(unreachable), -len(adjacency)),
            placements, adjacency, required, unmet, sorted(reachable), unreachable,
        ))

    if not packed_candidates:
        return {
            "schema_version": base.SCHEMA_VERSION,
            "status": "GEOMETRIC_PACKING_FAILED",
            "layout_kind": "polygonal_envelope_rectangular_space_allocations",
            "floor_plate": {
                "width_mm": width, "depth_mm": depth, "area_m2": round(floor_area_m2, 4),
                "geometry": {"kind": "polygon", "outer_ring_points_mm": ring},
                "source_origin_mm": list(source_origin),
            },
            "area_budget": budget,
            "placements": [],
            "automatic_room_resizing": False,
            "requires_user_approval_for_reallocation": True,
            "reason": "No deterministic arrangement of exact target-area room zones fits wholly inside the polygonal perimeter.",
        }

    score, placements, adjacency, required, unmet, reachable, unreachable = min(
        packed_candidates, key=lambda item: item[0]
    )
    item_by_id = {item["id"]: item for item in items}
    records = []
    for item_id, rect in sorted(placements.items()):
        item = item_by_id[item_id]
        records.append({
            "id": item_id, "name": item["name"], "kind": item["kind"], "space_type": item["space_type"],
            "x_mm": round(rect.x_mm, 3), "y_mm": round(rect.y_mm, 3),
            "width_mm": round(rect.width_mm, 3), "depth_mm": round(rect.depth_mm, 3),
            "area_m2": round(rect.area_m2, 4), "target_area_m2": item["area_m2"],
            "target_area_source": item.get("area_source"), "room_profile_id": item.get("profile_id"),
            "recommended_area_range_m2": item.get("recommended_area_range_m2"),
            "area_guideline_warning": item.get("area_guideline_warning"),
            "preferred_clear_dimensions_mm": item.get("preferred_clear_dimensions_mm"),
            "furniture_equipment": item.get("furniture_equipment", []),
            "layout_guidance": item.get("layout_guidance", []),
            "clearance_targets": item.get("clearance_targets", []),
            "profile_relationships": item.get("profile_relationships", {}),
            "opening_guidance": item.get("opening_guidance", {}),
            "service_requirements": item.get("service_requirements", []),
            "quality_checks": item.get("quality_checks", []),
            "actual_aspect_ratio": round(rect.width_mm / rect.depth_mm, 4),
            "placement_geometry": {"kind": "polygon", "rectangular_allocation_boundary_mm": [
                [rect.x_mm, rect.y_mm], [rect.right, rect.y_mm],
                [rect.right, rect.top], [rect.x_mm, rect.top], [rect.x_mm, rect.y_mm],
            ]},
        })

    packed_area = sum(item["area_m2"] for item in items)
    budget_result = {
        **{key: round(value, 4) if isinstance(value, (int, float)) else value
           for key, value in budget.items() if key != "distributed_reserves_m2"},
        "distributed_reserves_m2": budget["distributed_reserves_m2"],
        "geometric_remainder_after_placed_rooms_and_zones_m2": round(floor_area_m2 - packed_area, 4),
        "bounding_box_area_m2": round(bbox_area, 4),
    }
    return {
        "schema_version": base.SCHEMA_VERSION,
        "status": "POLYGONAL_CONCEPT_LAYOUT_REQUIRES_GEOMETRY_REVIEW",
        "layout_kind": "polygonal_envelope_rectangular_space_allocations",
        "floor_plate": {
            "width_mm": width, "depth_mm": depth, "area_m2": round(floor_area_m2, 4),
            "geometry": {"kind": "polygon", "outer_ring_points_mm": ring},
            "source_origin_mm": list(source_origin),
        },
        "area_budget": budget_result,
        "placements": records,
        "adjacency": adjacency,
        "required_adjacency_checks": required,
        "unmet_required_adjacencies": unmet,
        "entry_access": {
            "entry_room_id": entry_id or None,
            "reachable_space_ids": reachable,
            "unreachable_space_ids": unreachable,
            "external_entry_and_door_not_constructed": True,
        },
        "workspace_target": "Next3D_internal_architectural_workspace",
        "external_cad_bim_execution": False,
        "workspace_status": "POLYGONAL_LAYOUT_PREVIEW_ONLY",
        "native_wall_topology_status": "NOT_CONSTRUCTED_FOR_POLYGONAL_PERIMETER",
        "native_floor_plan_contract": None,
        "native_wall_segments": [],
        "automatic_window_placement_status": "NOT_RUN_FOR_POLYGONAL_PERIMETER",
        "automatic_room_resizing": False,
        "requires_user_approval_for_reallocation": True,
        "needs_architectural_review": True,
        "scope_limitations": [
            "A measured simple polygon with straight edges constrains the layout; exact-area axis-aligned rectangular rooms and spatial reserves are placed wholly inside it.",
            "Interior holes/atriums, multiple polygon components, curved perimeter edges and non-rectangular room partitions are not solved by this first polygon allocation mode.",
            "Perimeter walls, internal wall topology, doors, windows, schedules and construction sheets are not generated by this conceptual packer.",
            "A non-compensatory architectural geometry/quality review and explicit v2 workspace construction remain required before this candidate is treated as a building design.",
        ],
    }
