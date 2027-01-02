"""Deterministic calibration and snapping for vision-extracted hand-drawn floor-plan strokes.

This module does not perform OCR or image segmentation. A multimodal intake model
(or a human trace) supplies vector observations tied to an immutable source image.
The module then performs scale calibration, optional perspective rectification,
endpoint clustering and near-orthogonal wall alignment. Output always requires
human review and is never an executable native action plan.
"""
from __future__ import annotations

from collections import defaultdict
from math import degrees, floor, hypot, isfinite, radians, tan
import re
from typing import Any, Mapping, Sequence


SCHEMA_VERSION = "nextai.sketch-geometry.v1"
MAX_STROKES = 250
MAX_TOTAL_POINTS = 4_000


class SketchReconstructionError(ValueError):
    """Raised when an observation is malformed or unsafe to normalise."""


class _UnionFind:
    def __init__(self, size: int) -> None:
        self.parent = list(range(size))
        self.rank = [0] * size

    def find(self, item: int) -> int:
        parent = self.parent[item]
        if parent != item:
            self.parent[item] = self.find(parent)
        return self.parent[item]

    def union(self, first: int, second: int) -> None:
        a = self.find(first)
        b = self.find(second)
        if a == b:
            return
        if self.rank[a] < self.rank[b]:
            a, b = b, a
        self.parent[b] = a
        if self.rank[a] == self.rank[b]:
            self.rank[a] += 1


def _number(value: Any, field: str, minimum: float = 0.0,
            maximum: float = 1.0e9) -> float:
    if isinstance(value, bool):
        raise SketchReconstructionError(f"{field} must be numeric, not boolean.")
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise SketchReconstructionError(f"{field} must be numeric.") from exc
    if not isfinite(result) or result < minimum or result > maximum:
        raise SketchReconstructionError(
            f"{field} must be finite and between {minimum:g} and {maximum:g}."
        )
    return result


def _point(value: Any, field: str) -> tuple[float, float]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)) or len(value) != 2:
        raise SketchReconstructionError(f"{field} must be [x, y].")
    return (_number(value[0], f"{field}[0]", -1.0e7, 1.0e7),
            _number(value[1], f"{field}[1]", -1.0e7, 1.0e7))


def _solve_linear(matrix: list[list[float]], values: list[float]) -> list[float]:
    """Solve a small dense system with partial pivoting."""
    n = len(values)
    augmented = [row[:] + [values[i]] for i, row in enumerate(matrix)]
    for column in range(n):
        pivot = max(range(column, n), key=lambda row: abs(augmented[row][column]))
        if abs(augmented[pivot][column]) < 1e-12:
            raise SketchReconstructionError("Perspective calibration points are degenerate.")
        augmented[column], augmented[pivot] = augmented[pivot], augmented[column]
        divisor = augmented[column][column]
        augmented[column] = [item / divisor for item in augmented[column]]
        for row in range(n):
            if row == column:
                continue
            factor = augmented[row][column]
            if factor:
                augmented[row] = [
                    augmented[row][index] - factor * augmented[column][index]
                    for index in range(n + 1)
                ]
    return [augmented[index][-1] for index in range(n)]


def _homography(source: Sequence[tuple[float, float]],
                target: Sequence[tuple[float, float]]) -> tuple[float, ...]:
    """Return an eight-parameter projective transform with h22 fixed to one."""
    matrix: list[list[float]] = []
    values: list[float] = []
    for (x, y), (u, v) in zip(source, target):
        matrix.append([x, y, 1.0, 0.0, 0.0, 0.0, -u * x, -u * y])
        values.append(u)
        matrix.append([0.0, 0.0, 0.0, x, y, 1.0, -v * x, -v * y])
        values.append(v)
    return tuple(_solve_linear(matrix, values) + [1.0])


def _project(point: tuple[float, float], transform: tuple[float, ...]) -> tuple[float, float]:
    x, y = point
    denominator = transform[6] * x + transform[7] * y + transform[8]
    if abs(denominator) < 1e-12:
        raise SketchReconstructionError("Perspective transform maps a point to infinity.")
    return ((transform[0] * x + transform[1] * y + transform[2]) / denominator,
            (transform[3] * x + transform[4] * y + transform[5]) / denominator)


def _prepare_transform(observation: Mapping[str, Any]) -> tuple[Any, float, float, str]:
    page = observation.get("page")
    if not isinstance(page, Mapping):
        raise SketchReconstructionError("page metadata is required.")
    width_px = _number(page.get("width_px"), "page.width_px", 1, 100_000)
    height_px = _number(page.get("height_px"), "page.height_px", 1, 100_000)

    rectification = observation.get("rectification")
    if isinstance(rectification, Mapping):
        if rectification.get("confirmed_by_user") is not True:
            raise SketchReconstructionError(
                "Perspective rectification must be confirmed by the user."
            )
        raw_quad = rectification.get("image_quad_px")
        if not isinstance(raw_quad, Sequence) or len(raw_quad) != 4:
            raise SketchReconstructionError(
                "rectification.image_quad_px must contain four ordered page corners."
            )
        source = [_point(item, f"rectification.image_quad_px[{index}]")
                  for index, item in enumerate(raw_quad)]
        target_width = _number(rectification.get("target_width_units"),
                               "rectification.target_width_units", 1, 1.0e7)
        target_height = _number(rectification.get("target_height_units"),
                                "rectification.target_height_units", 1, 1.0e7)
        if rectification.get("aspect_ratio_confirmed_by_user") is not True:
            raise SketchReconstructionError(
                "The rectified page aspect ratio must be confirmed by the user."
            )
        target = [(0.0, 0.0), (target_width, 0.0),
                  (target_width, target_height), (0.0, target_height)]
        transform = _homography(source, target)
        return transform, target_width, target_height, "user_confirmed_four_corner_rectification"

    if page.get("perspective_corrected") is not True:
        raise SketchReconstructionError(
            "The sketch is not marked perspective-corrected. Supply four confirmed page "
            "corners and a confirmed page aspect ratio before using a scale calibration."
        )
    return None, width_px, height_px, "orthographic_scan_or_user_rectified_image"


def _to_plane(point: tuple[float, float], transform: Any) -> tuple[float, float]:
    return point if transform is None else _project(point, transform)


def _cluster_points(points: Sequence[tuple[float, float]],
                    tolerance: float) -> tuple[list[tuple[float, float]], list[int]]:
    """Merge points within tolerance using a spatial hash; return vertices and point IDs."""
    union = _UnionFind(len(points))
    buckets: dict[tuple[int, int], list[int]] = defaultdict(list)
    for index, (x, y) in enumerate(points):
        cell = (floor(x / tolerance), floor(y / tolerance))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for other in buckets.get((cell[0] + dx, cell[1] + dy), []):
                    if hypot(x - points[other][0], y - points[other][1]) <= tolerance:
                        union.union(index, other)
        buckets[cell].append(index)

    members: dict[int, list[int]] = defaultdict(list)
    for index in range(len(points)):
        members[union.find(index)].append(index)
    ordered_roots = sorted(members, key=lambda root: min(members[root]))
    root_to_vertex = {root: index for index, root in enumerate(ordered_roots)}
    point_ids = [root_to_vertex[union.find(index)] for index in range(len(points))]
    vertices = []
    for root in ordered_roots:
        group = members[root]
        vertices.append((
            sum(points[index][0] for index in group) / len(group),
            sum(points[index][1] for index in group) / len(group),
        ))
    return vertices, point_ids


def _snap_axis(vertices: list[tuple[float, float]],
               edges: Sequence[tuple[int, int]],
               angle_tolerance_degrees: float) -> tuple[list[tuple[float, float]], int, int]:
    x_union = _UnionFind(len(vertices))
    y_union = _UnionFind(len(vertices))
    tangent = tan(radians(angle_tolerance_degrees))
    horizontal = 0
    vertical = 0
    for first, second in edges:
        x1, y1 = vertices[first]
        x2, y2 = vertices[second]
        dx = abs(x2 - x1)
        dy = abs(y2 - y1)
        if dx < 1e-9 and dy < 1e-9:
            continue
        if dy <= tangent * max(dx, 1e-9):
            y_union.union(first, second)
            horizontal += 1
        elif dx <= tangent * max(dy, 1e-9):
            x_union.union(first, second)
            vertical += 1

    x_groups: dict[int, list[int]] = defaultdict(list)
    y_groups: dict[int, list[int]] = defaultdict(list)
    for index, (x, y) in enumerate(vertices):
        x_groups[x_union.find(index)].append(index)
        y_groups[y_union.find(index)].append(index)
    snapped = []
    for index, (x, y) in enumerate(vertices):
        xs = x_groups[x_union.find(index)]
        ys = y_groups[y_union.find(index)]
        mean_x = sum(vertices[item][0] for item in xs) / len(xs)
        mean_y = sum(vertices[item][1] for item in ys) / len(ys)
        snapped.append((mean_x, mean_y))
    return snapped, horizontal, vertical


def _crosses(first: tuple[float, float], second: tuple[float, float],
             third: tuple[float, float], fourth: tuple[float, float]) -> bool:
    def orient(a: tuple[float, float], b: tuple[float, float],
               c: tuple[float, float]) -> float:
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    epsilon = 1e-7
    return (orient(first, second, third) * orient(first, second, fourth) < -epsilon and
            orient(third, fourth, first) * orient(third, fourth, second) < -epsilon)


def reconstruct_sketch_geometry(observation: Mapping[str, Any]) -> dict[str, Any]:
    """Convert visual stroke observations into a calibrated, snapped, review-only graph."""
    if not isinstance(observation, Mapping):
        raise SketchReconstructionError("The sketch observation must be a JSON object.")
    if observation.get("schema_version") != "nextai.sketch-observation.v1":
        raise SketchReconstructionError("Unsupported sketch-observation schema_version.")

    source = observation.get("source_image")
    if not isinstance(source, Mapping):
        raise SketchReconstructionError("source_image provenance is required.")
    source_hash = str(source.get("sha256") or "").lower()
    if not re.fullmatch(r"[0-9a-f]{64}", source_hash):
        raise SketchReconstructionError("source_image.sha256 must be a 64-character SHA-256.")
    source_path = str(source.get("path") or "")
    if not source_path:
        raise SketchReconstructionError("source_image.path is required.")

    transform, plane_width, plane_height, transform_method = _prepare_transform(observation)

    calibration = observation.get("calibration")
    if not isinstance(calibration, Mapping):
        raise SketchReconstructionError("A user-confirmed scale calibration is required.")
    dimension = calibration.get("known_dimension")
    if not isinstance(dimension, Mapping) or dimension.get("confirmed_by_user") is not True:
        raise SketchReconstructionError(
            "A written or user-confirmed reference dimension is required before coordinates can be expressed in mm."
        )
    start = _to_plane(_point(dimension.get("start_px"), "calibration.known_dimension.start_px"), transform)
    end = _to_plane(_point(dimension.get("end_px"), "calibration.known_dimension.end_px"), transform)
    length_mm = _number(dimension.get("length_mm"), "calibration.known_dimension.length_mm", 1, 1.0e7)
    reference_distance = hypot(end[0] - start[0], end[1] - start[1])
    if reference_distance < 1e-9:
        raise SketchReconstructionError("The known-dimension reference endpoints must be distinct.")
    mm_per_unit = length_mm / reference_distance

    options = observation.get("options", {})
    if not isinstance(options, Mapping):
        raise SketchReconstructionError("options must be an object.")
    snap_tolerance_mm = _number(options.get("snap_tolerance_mm", 25.0),
                                "options.snap_tolerance_mm", 1.0, 200.0)
    angle_tolerance = _number(options.get("orthogonal_snap_degrees", 7.0),
                              "options.orthogonal_snap_degrees", 0.5, 20.0)

    strokes = observation.get("strokes")
    if not isinstance(strokes, Sequence) or isinstance(strokes, (str, bytes)) or not strokes:
        raise SketchReconstructionError("At least one visual stroke is required.")
    if len(strokes) > MAX_STROKES:
        raise SketchReconstructionError(f"At most {MAX_STROKES} strokes are accepted.")

    plane_points: list[tuple[float, float]] = []
    auxiliary_strokes: list[dict[str, Any]] = []
    raw_edges: list[dict[str, Any]] = []
    warnings: list[str] = []
    total_points = 0
    for stroke_index, stroke in enumerate(strokes):
        if not isinstance(stroke, Mapping):
            raise SketchReconstructionError(f"strokes[{stroke_index}] must be an object.")
        stroke_id = str(stroke.get("id") or f"stroke-{stroke_index + 1}")
        role = str(stroke.get("role") or "")
        if role not in {"wall_centerline", "opening", "door", "window", "dimension", "annotation", "room_label", "other"}:
            raise SketchReconstructionError(
                f"strokes[{stroke_index}].role must identify the observed geometry or annotation type."
            )
        confidence = _number(stroke.get("confidence", 0.0),
                             f"strokes[{stroke_index}].confidence", 0.0, 1.0)
        points = stroke.get("points_px")
        if not isinstance(points, Sequence) or isinstance(points, (str, bytes)) or len(points) < 2:
            warnings.append(f"{stroke_id}: fewer than two points; stroke omitted.")
            continue
        total_points += len(points)
        if total_points > MAX_TOTAL_POINTS:
            raise SketchReconstructionError(
                f"Combined stroke point count exceeds the limit of {MAX_TOTAL_POINTS}."
            )
        transformed_points = []
        for point_index, raw in enumerate(points):
            px = _point(raw, f"strokes[{stroke_index}].points_px[{point_index}]")
            x, y = _to_plane(px, transform)
            # Source images use a top-left origin; model geometry uses a lower-left origin.
            y_up = plane_height - y
            transformed_points.append((x * mm_per_unit, y_up * mm_per_unit))
        if role == "wall_centerline":
            point_start = len(plane_points)
            plane_points.extend(transformed_points)
            for offset in range(len(points) - 1):
                raw_edges.append({
                    "first_point": point_start + offset,
                    "second_point": point_start + offset + 1,
                    "stroke_id": stroke_id,
                    "confidence": confidence,
                })
        else:
            auxiliary_strokes.append({
                "id": stroke_id,
                "role": role,
                "visual_confidence": confidence,
                "points_mm": [
                    {"x_mm": round(point[0], 2), "y_mm": round(point[1], 2)}
                    for point in transformed_points
                ],
                "requires_human_host_or_dimension_assignment": True,
            })
        if confidence < 0.75:
            warnings.append(f"{stroke_id}: visual confidence is below 0.75 and requires review.")

    if not raw_edges:
        raise SketchReconstructionError("No wall_centerline stroke with at least two points was supplied.")

    tolerance = snap_tolerance_mm
    vertices, point_vertex_ids = _cluster_points(plane_points, tolerance)
    pre_snap_edges = [
        (point_vertex_ids[item["first_point"]], point_vertex_ids[item["second_point"]])
        for item in raw_edges
    ]
    vertices, horizontal_count, vertical_count = _snap_axis(vertices, pre_snap_edges, angle_tolerance)

    edges: list[dict[str, Any]] = []
    edge_keys: set[tuple[int, int]] = set()
    duplicate_edge_count = 0
    adjacency: dict[int, set[int]] = defaultdict(set)
    for item, (first, second) in zip(raw_edges, pre_snap_edges):
        if first == second or hypot(
            vertices[first][0] - vertices[second][0],
            vertices[first][1] - vertices[second][1]
        ) < 0.5:
            warnings.append(f"{item['stroke_id']}: collapsed or sub-0.5 mm wall segment; inspect source trace.")
            continue
        key = tuple(sorted((first, second)))
        if key in edge_keys:
            duplicate_edge_count += 1
            continue
        edge_keys.add(key)
        adjacency[first].add(second)
        adjacency[second].add(first)
        edges.append({
            "id": f"wall-segment-{len(edges) + 1}",
            "start_vertex_id": f"v{first + 1}",
            "end_vertex_id": f"v{second + 1}",
            "source_stroke_id": item["stroke_id"],
            "visual_confidence": item["confidence"],
            "length_mm": round(hypot(
                vertices[first][0] - vertices[second][0],
                vertices[first][1] - vertices[second][1]
            ), 2),
        })

    used_vertices = sorted(adjacency)
    visited: set[int] = set()
    components = 0
    for vertex in used_vertices:
        if vertex in visited:
            continue
        components += 1
        stack = [vertex]
        visited.add(vertex)
        while stack:
            current = stack.pop()
            for neighbour in adjacency[current]:
                if neighbour not in visited:
                    visited.add(neighbour)
                    stack.append(neighbour)

    dangling = [f"v{vertex + 1}" for vertex in used_vertices if len(adjacency[vertex]) == 1]
    crossings: list[tuple[str, str]] = []
    edge_pairs = [(int(edge["start_vertex_id"][1:]) - 1,
                   int(edge["end_vertex_id"][1:]) - 1, edge["id"]) for edge in edges]
    for index, (a, b, first_id) in enumerate(edge_pairs):
        for c, d, second_id in edge_pairs[index + 1:]:
            if len({a, b, c, d}) < 4:
                continue
            if _crosses(vertices[a], vertices[b], vertices[c], vertices[d]):
                crossings.append((first_id, second_id))

    confirmed_spec = observation.get("confirmed_specification", {})
    if not isinstance(confirmed_spec, Mapping):
        raise SketchReconstructionError("confirmed_specification must be an object.")
    wall_thickness = confirmed_spec.get("wall_thickness_mm")
    wall_thickness_confirmed = confirmed_spec.get("wall_thickness_confirmed_by_user") is True
    if wall_thickness is not None and wall_thickness_confirmed:
        wall_thickness = _number(wall_thickness, "confirmed_specification.wall_thickness_mm", 50, 1_000)
    else:
        wall_thickness = None
        warnings.append("Wall thickness is not confirmed; native wall creation must wait for clarification.")

    if duplicate_edge_count:
        warnings.append(f"{duplicate_edge_count} duplicate wall segment(s) were removed.")
    if crossings:
        warnings.append(f"{len(crossings)} unresolved geometric crossing(s) require topology review.")
    if dangling:
        warnings.append(f"{len(dangling)} dangling wall endpoint(s) require opening/connection review.")
    if components > 1:
        warnings.append(f"Wall geometry has {components} disconnected component(s).")

    output_vertices = [
        {"id": f"v{index + 1}", "x_mm": round(point[0], 2), "y_mm": round(point[1], 2)}
        for index, point in enumerate(vertices)
    ]
    return {
        "schema_version": SCHEMA_VERSION,
        "source_image": {"path": source_path, "sha256": source_hash},
        "calibration": {
            "status": "user_confirmed",
            "method": transform_method,
            "reference_length_mm": round(length_mm, 3),
            "reference_dimension_text": str(dimension.get("dimension_text") or ""),
            "millimetres_per_plane_unit": round(mm_per_unit, 9),
            "drawing_units": "mm",
            "origin": "lower_left",
        },
        "snap": {
            "endpoint_tolerance_mm": snap_tolerance_mm,
            "orthogonal_angle_tolerance_degrees": angle_tolerance,
            "endpoints_clustered": len(plane_points) - len(vertices),
            "horizontal_segments_aligned": horizontal_count,
            "vertical_segments_aligned": vertical_count,
            "duplicate_segments_removed": duplicate_edge_count,
        },
        "vertices": output_vertices,
        "wall_centerline_segments": edges,
        "auxiliary_strokes": auxiliary_strokes,
        "topology": {
            "connected_components": components,
            "dangling_endpoint_vertex_ids": dangling,
            "unresolved_crossings": [
                {"first_segment_id": first, "second_segment_id": second}
                for first, second in crossings
            ],
        },
        "confirmed_specification": {
            "wall_thickness_mm": wall_thickness,
            "wall_thickness_confirmed_by_user": wall_thickness_confirmed,
        },
        "warnings": sorted(set(warnings)),
        "requires_human_review": True,
        "mutation_permitted": False,
        "native_action_plan_ready": False,
        "next_required_steps": [
            "Review the overlay of snapped wall centrelines against the original sketch.",
            "Confirm the external footprint, rooms, room names and room adjacency.",
            "Confirm wall thickness, storey/level and wall heights.",
            "Locate doors and windows and confirm each opening's host wall and dimensions.",
            "Resolve every dangling endpoint, crossing and low-confidence stroke.",
            "Only then build the host-neutral floor_plan_contract and map it to the chosen host's live typed tools.",
        ],
    }
