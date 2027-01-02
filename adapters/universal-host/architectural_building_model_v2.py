"""Validation for NextAI's additive semantic architectural building model v2.

The v2 contract keeps v1 intact while introducing polygon/multipolygon and
curve-chain boundaries, coordinate-frame transforms, semantic spaces, walls,
hosted openings and multi-building site geometry. This validates geometry and
internal relationships only; it does not certify codes or host capabilities.
"""
from __future__ import annotations

import math
from bisect import bisect_right
from typing import Any, Mapping, Sequence


SCHEMA_VERSION = "nextai.architectural-building-model.v2"
_EPS = 1e-8
_MAX_POINTS_PER_RING = 20000
_MAX_SEGMENTS_PER_CURVE = 10000


class ArchitecturalBuildingModelError(ValueError):
    """Raised when v2 architectural geometry or semantic relationships are invalid."""


def _number(value: Any, field: str, *, positive: bool = False,
            minimum: float | None = None, maximum: float | None = None) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ArchitecturalBuildingModelError(f"{field} must be numeric.")
    result = float(value)
    if not math.isfinite(result):
        raise ArchitecturalBuildingModelError(f"{field} must be finite.")
    if positive and result <= 0:
        raise ArchitecturalBuildingModelError(f"{field} must be positive.")
    if minimum is not None and result < minimum - _EPS:
        raise ArchitecturalBuildingModelError(f"{field} must be at least {minimum:g}.")
    if maximum is not None and result > maximum + _EPS:
        raise ArchitecturalBuildingModelError(f"{field} must not exceed {maximum:g}.")
    return result


def _point2(value: Any, field: str) -> tuple[float, float]:
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        raise ArchitecturalBuildingModelError(f"{field} must be a 2D point.")
    return (_number(value[0], field + "[0]"), _number(value[1], field + "[1]"))


def _dist(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])


def _lerp(a: tuple[float, float], b: tuple[float, float], t: float) -> tuple[float, float]:
    return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)


def _point_line_distance(p, a, b) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    if length2 <= _EPS:
        return _dist(p, a)
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2))
    projection = (a[0] + t * dx, a[1] + t * dy)
    return _dist(p, projection)


def _flatten_bezier(control_points, tolerance: float) -> list[tuple[float, float]]:
    output = [control_points[0]]

    def recurse(p0, p1, p2, p3, depth: int) -> None:
        flatness = max(_point_line_distance(p1, p0, p3),
                       _point_line_distance(p2, p0, p3))
        if flatness <= tolerance or depth >= 22:
            output.append(p3)
            return
        p01, p12, p23 = _lerp(p0, p1, 0.5), _lerp(p1, p2, 0.5), _lerp(p2, p3, 0.5)
        p012, p123 = _lerp(p01, p12, 0.5), _lerp(p12, p23, 0.5)
        mid = _lerp(p012, p123, 0.5)
        recurse(p0, p01, p012, mid, depth + 1)
        recurse(mid, p123, p23, p3, depth + 1)

    recurse(*control_points, 0)
    return output


def _nurbs_point(u: float, degree: int, control_points, knots, weights):
    count = len(control_points) - 1
    if u >= knots[count + 1]:
        span = count
    elif u <= knots[degree]:
        span = degree
    else:
        low, high = degree, count + 1
        span = (low + high) // 2
        while u < knots[span] or u >= knots[span + 1]:
            if u < knots[span]:
                high = span
            else:
                low = span
            span = (low + high) // 2
    work = []
    for j in range(degree + 1):
        index = span - degree + j
        weight = weights[index]
        point = control_points[index]
        work.append([point[0] * weight, point[1] * weight, weight])
    for r in range(1, degree + 1):
        for j in range(degree, r - 1, -1):
            i = span - degree + j
            denominator = knots[i + degree + 1 - r] - knots[i]
            alpha = 0.0 if abs(denominator) <= _EPS else (u - knots[i]) / denominator
            work[j] = [
                (1.0 - alpha) * work[j - 1][axis] + alpha * work[j][axis]
                for axis in range(3)
            ]
    xw, yw, weight = work[degree]
    if weight <= _EPS:
        raise ArchitecturalBuildingModelError("NURBS evaluation produced a zero rational weight.")
    return (xw / weight, yw / weight)


def _flatten_nurbs(segment: Mapping[str, Any], tolerance: float, field: str):
    degree = segment.get("degree")
    if isinstance(degree, bool) or not isinstance(degree, int) or not 1 <= degree <= 15:
        raise ArchitecturalBuildingModelError(f"{field}.degree must be an integer from 1 to 15.")
    raw_points = segment.get("control_points_mm")
    if not isinstance(raw_points, list) or len(raw_points) < degree + 1:
        raise ArchitecturalBuildingModelError(f"{field}.control_points_mm must contain at least degree + 1 points.")
    points = [_point2(point, f"{field}.control_points_mm[{i}]") for i, point in enumerate(raw_points)]
    knots_raw = segment.get("knots")
    expected_knot_count = len(points) + degree + 1
    if not isinstance(knots_raw, list) or len(knots_raw) != expected_knot_count:
        raise ArchitecturalBuildingModelError(
            f"{field}.knots must contain len(control_points_mm) + degree + 1 values."
        )
    knots = [_number(value, f"{field}.knots[{i}]") for i, value in enumerate(knots_raw)]
    if any(knots[i] > knots[i + 1] for i in range(len(knots) - 1)):
        raise ArchitecturalBuildingModelError(f"{field}.knots must be non-decreasing.")
    domain_start, domain_end = knots[degree], knots[len(points)]
    if domain_end <= domain_start:
        raise ArchitecturalBuildingModelError(f"{field}.knots have an empty NURBS parameter domain.")
    raw_weights = segment.get("weights")
    if raw_weights is None:
        weights = [1.0] * len(points)
    else:
        if not isinstance(raw_weights, list) or len(raw_weights) != len(points):
            raise ArchitecturalBuildingModelError(f"{field}.weights must match the control point count.")
        weights = [_number(value, f"{field}.weights[{i}]", positive=True)
                   for i, value in enumerate(raw_weights)]

    def evaluate(u):
        return _nurbs_point(u, degree, points, knots, weights)

    knot_breaks = sorted({domain_start, domain_end, *(
        value for value in knots[degree + 1:len(points)]
        if domain_start < value < domain_end
    )})
    output = [evaluate(knot_breaks[0])]

    def subdivide(u0, p0, u1, p1, depth):
        q1u = u0 + (u1 - u0) * 0.25
        midu = (u0 + u1) * 0.5
        q3u = u0 + (u1 - u0) * 0.75
        q1, mid, q3 = evaluate(q1u), evaluate(midu), evaluate(q3u)
        flatness = max(
            _point_line_distance(q1, p0, p1),
            _point_line_distance(mid, p0, p1),
            _point_line_distance(q3, p0, p1),
        )
        if flatness <= tolerance or depth >= 22:
            output.append(p1)
            return
        subdivide(u0, p0, midu, mid, depth + 1)
        subdivide(midu, mid, u1, p1, depth + 1)

    for start, end in zip(knot_breaks, knot_breaks[1:]):
        if end - start <= _EPS:
            continue
        p0, p1 = evaluate(start), evaluate(end)
        if _dist(output[-1], p0) > tolerance:
            raise ArchitecturalBuildingModelError(f"{field} NURBS knot spans are disconnected.")
        subdivide(start, p0, end, p1, 0)
        if len(output) > _MAX_POINTS_PER_RING:
            raise ArchitecturalBuildingModelError(f"{field} exceeds the maximum flattened point count.")
    return output


def _segment_points(segment: Mapping[str, Any], tolerance: float, field: str) -> list[tuple[float, float]]:
    kind = segment.get("kind")
    if kind == "line":
        start = _point2(segment.get("start_mm"), field + ".start_mm")
        end = _point2(segment.get("end_mm"), field + ".end_mm")
        if _dist(start, end) <= _EPS:
            raise ArchitecturalBuildingModelError(f"{field} is a zero-length line.")
        return [start, end]
    if kind == "arc":
        center = _point2(segment.get("center_mm"), field + ".center_mm")
        radius = _number(segment.get("radius_mm"), field + ".radius_mm", positive=True)
        start_deg = _number(segment.get("start_angle_degrees"), field + ".start_angle_degrees")
        sweep_deg = _number(segment.get("sweep_angle_degrees"), field + ".sweep_angle_degrees")
        if abs(sweep_deg) <= _EPS or abs(sweep_deg) > 360 + _EPS:
            raise ArchitecturalBuildingModelError(f"{field}.sweep_angle_degrees must be non-zero and at most 360 degrees.")
        if tolerance >= 2 * radius:
            max_step = math.pi
        else:
            max_step = 2.0 * math.acos(max(-1.0, min(1.0, 1.0 - tolerance / radius)))
        if max_step <= _EPS:
            max_step = math.radians(0.25)
        count = max(1, int(math.ceil(math.radians(abs(sweep_deg)) / max_step)))
        if count > _MAX_POINTS_PER_RING:
            raise ArchitecturalBuildingModelError(f"{field} arc needs too many samples for the declared tolerance.")
        start = math.radians(start_deg)
        sweep = math.radians(sweep_deg)
        return [
            (center[0] + radius * math.cos(start + sweep * i / count),
             center[1] + radius * math.sin(start + sweep * i / count))
            for i in range(count + 1)
        ]
    if kind == "cubic_bezier":
        raw = segment.get("control_points_mm")
        if not isinstance(raw, list) or len(raw) != 4:
            raise ArchitecturalBuildingModelError(f"{field}.control_points_mm must contain four points.")
        controls = [_point2(point, f"{field}.control_points_mm[{i}]") for i, point in enumerate(raw)]
        return _flatten_bezier(controls, tolerance)
    if kind == "nurbs":
        return _flatten_nurbs(segment, tolerance, field)
    raise ArchitecturalBuildingModelError(f"{field}.kind '{kind}' is not supported by the v2 geometry validator.")


def _flatten_ring(ring: Mapping[str, Any], tolerance: float, field: str) -> list[tuple[float, float]]:
    if not isinstance(ring, Mapping):
        raise ArchitecturalBuildingModelError(f"{field} must be an object.")
    kind = ring.get("kind")
    if kind == "linear":
        raw = ring.get("points")
        if not isinstance(raw, list) or len(raw) < 3:
            raise ArchitecturalBuildingModelError(f"{field}.points must contain at least three points.")
        points = [_point2(point, f"{field}.points[{i}]") for i, point in enumerate(raw)]
        if _dist(points[0], points[-1]) <= tolerance:
            points[-1] = points[0]
        else:
            points.append(points[0])
    elif kind == "curve_chain":
        segments = ring.get("segments")
        if not isinstance(segments, list) or not segments or len(segments) > _MAX_SEGMENTS_PER_CURVE:
            raise ArchitecturalBuildingModelError(f"{field}.segments must contain 1 to {_MAX_SEGMENTS_PER_CURVE} segments.")
        points: list[tuple[float, float]] = []
        previous_end = None
        for index, segment in enumerate(segments):
            if not isinstance(segment, Mapping):
                raise ArchitecturalBuildingModelError(f"{field}.segments[{index}] must be an object.")
            samples = _segment_points(segment, tolerance, f"{field}.segments[{index}]")
            if previous_end is not None and _dist(previous_end, samples[0]) > tolerance:
                raise ArchitecturalBuildingModelError(
                    f"{field}.segments[{index}] is disconnected from the preceding curve segment."
                )
            if points:
                points.extend(samples[1:])
            else:
                points.extend(samples)
            previous_end = samples[-1]
            if len(points) > _MAX_POINTS_PER_RING:
                raise ArchitecturalBuildingModelError(f"{field} exceeds the maximum flattened point count.")
        if _dist(points[0], points[-1]) > tolerance:
            raise ArchitecturalBuildingModelError(f"{field} curve chain is not closed.")
        points[-1] = points[0]
    else:
        raise ArchitecturalBuildingModelError(f"{field}.kind must be linear or curve_chain.")
    if len(points) < 4:
        raise ArchitecturalBuildingModelError(f"{field} must contain at least three distinct boundary vertices.")
    if len(points) > _MAX_POINTS_PER_RING + 1:
        raise ArchitecturalBuildingModelError(f"{field} exceeds the maximum flattened point count.")
    if any(_dist(points[i], points[i + 1]) <= _EPS for i in range(len(points) - 1)):
        raise ArchitecturalBuildingModelError(f"{field} contains a zero-length edge.")
    _ensure_simple_ring(points, tolerance, field)
    if abs(_signed_area(points)) <= tolerance * tolerance:
        raise ArchitecturalBuildingModelError(f"{field} has zero or unresolved area at the declared tolerance.")
    return points


def _signed_area(ring: Sequence[tuple[float, float]]) -> float:
    return 0.5 * sum(
        ring[i][0] * ring[i + 1][1] - ring[i + 1][0] * ring[i][1]
        for i in range(len(ring) - 1)
    )


def _orientation(a, b, c) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _on_segment(p, a, b, tolerance: float = 1e-7) -> bool:
    return (
        min(a[0], b[0]) - tolerance <= p[0] <= max(a[0], b[0]) + tolerance
        and min(a[1], b[1]) - tolerance <= p[1] <= max(a[1], b[1]) + tolerance
        and abs(_orientation(a, b, p)) <= tolerance * max(1.0, _dist(a, b))
    )


def _segments_intersect(a, b, c, d, tolerance: float = 1e-7) -> bool:
    o1, o2 = _orientation(a, b, c), _orientation(a, b, d)
    o3, o4 = _orientation(c, d, a), _orientation(c, d, b)
    if ((o1 > tolerance and o2 < -tolerance) or (o1 < -tolerance and o2 > tolerance)) and (
        (o3 > tolerance and o4 < -tolerance) or (o3 < -tolerance and o4 > tolerance)
    ):
        return True
    return any((
        abs(o1) <= tolerance and _on_segment(c, a, b, tolerance),
        abs(o2) <= tolerance and _on_segment(d, a, b, tolerance),
        abs(o3) <= tolerance and _on_segment(a, c, d, tolerance),
        abs(o4) <= tolerance and _on_segment(b, c, d, tolerance),
    ))


def _ensure_simple_ring(points, tolerance: float, field: str) -> None:
    segments = []
    for index in range(len(points) - 1):
        a, b = points[index], points[index + 1]
        segments.append((min(a[0], b[0]), max(a[0], b[0]),
                         min(a[1], b[1]), max(a[1], b[1]), index, a, b))
    segments.sort(key=lambda item: item[0])
    count = len(segments)
    for i, current in enumerate(segments):
        min_x, max_x, min_y, max_y, index, a, b = current
        j = i + 1
        while j < count and segments[j][0] <= max_x + tolerance:
            other = segments[j]
            other_index = other[4]
            adjacent = (
                abs(index - other_index) <= 1
                or {index, other_index} == {0, count - 1}
            )
            if not adjacent and not (
                other[2] > max_y + tolerance or other[3] < min_y - tolerance
            ):
                if _segments_intersect(a, b, other[5], other[6], tolerance):
                    raise ArchitecturalBuildingModelError(
                        f"{field} self-intersects between boundary segments {index} and {other_index}."
                    )
            j += 1


def _point_location(point, ring, tolerance: float = 1e-7) -> int:
    """Return 1 inside, 0 on boundary, -1 outside."""
    x, y = point
    inside = False
    for i in range(len(ring) - 1):
        a, b = ring[i], ring[i + 1]
        if _on_segment(point, a, b, tolerance):
            return 0
        if (a[1] > y) != (b[1] > y):
            x_cross = (b[0] - a[0]) * (y - a[1]) / (b[1] - a[1]) + a[0]
            if x < x_cross:
                inside = not inside
    return 1 if inside else -1


def _candidate_segment_pairs(a, b, tolerance: float):
    """Yield bbox-overlapping boundary segment pairs in X-sorted order."""
    b_segments = []
    for j in range(len(b) - 1):
        c, d = b[j], b[j + 1]
        b_segments.append((
            min(c[0], d[0]), max(c[0], d[0]),
            min(c[1], d[1]), max(c[1], d[1]), j, c, d
        ))
    b_segments.sort(key=lambda item: item[0])
    starts = [item[0] for item in b_segments]
    for i in range(len(a) - 1):
        p, q = a[i], a[i + 1]
        aminx, amaxx = min(p[0], q[0]), max(p[0], q[0])
        aminy, amaxy = min(p[1], q[1]), max(p[1], q[1])
        stop = bisect_right(starts, amaxx + tolerance)
        for item in b_segments[:stop]:
            bminx, bmaxx, bminy, bmaxy, j, c, d = item
            if bmaxx < aminx - tolerance or bmaxy < aminy - tolerance or bminy > amaxy + tolerance:
                continue
            yield i, j, p, q, c, d


def _rings_intersect(a, b, tolerance: float = 1e-7) -> bool:
    return any(
        _segments_intersect(p, q, c, d, tolerance)
        for _, _, p, q, c, d in _candidate_segment_pairs(a, b, tolerance)
    )


def _transform_point(point, matrix):
    x, y, z = point
    return (
        matrix[0] * x + matrix[1] * y + matrix[2] * z + matrix[3],
        matrix[4] * x + matrix[5] * y + matrix[6] * z + matrix[7],
        matrix[8] * x + matrix[9] * y + matrix[10] * z + matrix[11],
    )


def _matrix_is_rigid(matrix, field: str) -> None:
    if not isinstance(matrix, list) or len(matrix) != 16:
        raise ArchitecturalBuildingModelError(f"{field} must be a 4x4 row-major transform.")
    values = [_number(v, f"{field}[{i}]") for i, v in enumerate(matrix)]
    if any(abs(a - b) > 1e-7 for a, b in zip(values[12:16], [0.0, 0.0, 0.0, 1.0])):
        raise ArchitecturalBuildingModelError(f"{field} must be an affine homogeneous transform.")
    # The 3x3 rotation basis must preserve length; scaling/shear requires a
    # separately declared model tolerance and is intentionally blocked in v2.0.
    columns = [(values[i], values[4 + i], values[8 + i]) for i in range(3)]
    for i in range(3):
        length = math.sqrt(sum(v * v for v in columns[i]))
        if abs(length - 1.0) > 1e-6:
            raise ArchitecturalBuildingModelError(f"{field} must not scale coordinates.")
        for j in range(i + 1, 3):
            dot = sum(columns[i][k] * columns[j][k] for k in range(3))
            if abs(dot) > 1e-6:
                raise ArchitecturalBuildingModelError(f"{field} must not shear coordinates.")


def _frame_to_site(frame_id: str, site_frame_id: str, frames: Mapping[str, Mapping[str, Any]]):
    chain = []
    current = frame_id
    seen = set()
    while current != site_frame_id:
        if current in seen:
            raise ArchitecturalBuildingModelError("Coordinate-frame parent cycle detected.")
        seen.add(current)
        frame = frames.get(current)
        if frame is None:
            raise ArchitecturalBuildingModelError(f"Unknown coordinate frame '{current}'.")
        parent = frame.get("parent_frame_id")
        matrix = frame.get("transform_to_parent")
        if not isinstance(parent, str) or not parent:
            raise ArchitecturalBuildingModelError(
                f"Coordinate frame '{current}' does not connect to site frame '{site_frame_id}'."
            )
        _matrix_is_rigid(matrix, f"coordinate_frame[{current}].transform_to_parent")
        chain.append(matrix)
        current = parent
    return chain


def _to_site(point, chain):
    x, y, z = point
    for matrix in chain:
        x, y, z = _transform_point((x, y, z), matrix)
    return (x, y, z)


def _ring_area(ring) -> float:
    return abs(_signed_area(ring))


def _validate_geometry(value: Any, field: str, tolerance: float):
    if not isinstance(value, Mapping):
        raise ArchitecturalBuildingModelError(f"{field} must be a geometry object.")
    kind = value.get("kind")
    components = value.get("components")
    if kind not in {"polygon", "multipolygon"}:
        raise ArchitecturalBuildingModelError(f"{field}.kind must be polygon or multipolygon.")
    if not isinstance(components, list) or not components:
        raise ArchitecturalBuildingModelError(f"{field}.components must contain at least one polygon component.")
    if kind == "polygon" and len(components) != 1:
        raise ArchitecturalBuildingModelError(f"{field}.kind polygon must contain exactly one component.")
    flattened = []
    total_area = 0.0
    for ci, component in enumerate(components):
        cfield = f"{field}.components[{ci}]"
        if not isinstance(component, Mapping):
            raise ArchitecturalBuildingModelError(f"{cfield} must be an object.")
        outer = _flatten_ring(component.get("outer_ring"), tolerance, cfield + ".outer_ring")
        holes_raw = component.get("holes", [])
        if not isinstance(holes_raw, list):
            raise ArchitecturalBuildingModelError(f"{cfield}.holes must be an array.")
        holes = []
        for hi, hole_raw in enumerate(holes_raw):
            hole = _flatten_ring(hole_raw, tolerance, f"{cfield}.holes[{hi}]")
            if _rings_intersect(outer, hole, tolerance):
                raise ArchitecturalBuildingModelError(f"{cfield}.holes[{hi}] touches or crosses its outer boundary.")
            loc = _point_location(hole[0], outer, tolerance)
            if loc != 1:
                raise ArchitecturalBuildingModelError(f"{cfield}.holes[{hi}] is not strictly inside the outer boundary.")
            if any(
                _rings_intersect(hole, previous, tolerance)
                or _point_location(hole[0], previous, tolerance) >= 0
                or _point_location(previous[0], hole, tolerance) >= 0
                for previous in holes
            ):
                raise ArchitecturalBuildingModelError(f"{cfield}.holes[{hi}] overlaps or nests within another hole.")
            holes.append(hole)
        area = _ring_area(outer) - sum(_ring_area(hole) for hole in holes)
        if area <= tolerance * tolerance:
            raise ArchitecturalBuildingModelError(f"{cfield} has non-positive net area.")
        flattened.append({"outer": outer, "holes": holes, "area_mm2": area})
        total_area += area
    for i, current in enumerate(flattened):
        for j in range(i + 1, len(flattened)):
            other = flattened[j]
            if _rings_intersect(current["outer"], other["outer"], tolerance):
                raise ArchitecturalBuildingModelError(f"{field} contains overlapping/touching polygon components.")
            if _point_location(current["outer"][0], other["outer"], tolerance) >= 0 or \
               _point_location(other["outer"][0], current["outer"], tolerance) >= 0:
                raise ArchitecturalBuildingModelError(f"{field} contains nested/overlapping polygon components.")
    return flattened, total_area


def _geometry_to_site(components, transform_chain):
    converted = []
    for component in components:
        def cvt(ring):
            return [_to_site((p[0], p[1], 0.0), transform_chain)[:2] for p in ring]
        outer = cvt(component["outer"])
        holes = [cvt(hole) for hole in component["holes"]]
        converted.append({"outer": outer, "holes": holes, "area_mm2": _ring_area(outer) - sum(_ring_area(h) for h in holes)})
    return converted


def _proper_segments_cross(a, b, c, d, tolerance: float) -> bool:
    o1, o2 = _orientation(a, b, c), _orientation(a, b, d)
    o3, o4 = _orientation(c, d, a), _orientation(c, d, b)
    scale = max(1.0, _dist(a, b), _dist(c, d))
    threshold = tolerance * scale
    return ((o1 > threshold and o2 < -threshold) or (o1 < -threshold and o2 > threshold)) and (
        (o3 > threshold and o4 < -threshold) or (o3 < -threshold and o4 > threshold)
    )


def _rings_properly_cross(a, b, tolerance: float) -> bool:
    return any(
        _proper_segments_cross(p, q, c, d, tolerance)
        for _, _, p, q, c, d in _candidate_segment_pairs(a, b, tolerance)
    )


def _geometry_contains(outer_components, inner_components, tolerance: float, field: str) -> None:
    for component_index, inner in enumerate(inner_components):
        contained = False
        for outer in outer_components:
            # Boundary sharing (for example an exterior room wall on the floor
            # plate perimeter) is valid. Proper crossings and points outside
            # the parent are not.
            vertices_inside = all(
                _point_location(point, outer["outer"], tolerance) >= 0
                for point in inner["outer"][:-1]
            )
            edge_midpoints_inside = all(
                _point_location(
                    ((inner["outer"][i][0] + inner["outer"][i + 1][0]) / 2.0,
                     (inner["outer"][i][1] + inner["outer"][i + 1][1]) / 2.0),
                    outer["outer"], tolerance
                ) >= 0
                for i in range(len(inner["outer"]) - 1)
            )
            no_cross = not _rings_properly_cross(inner["outer"], outer["outer"], tolerance)
            inner_not_in_hole = all(
                all(_point_location(point, hole, tolerance) == -1
                    for hole in outer["holes"])
                for point in inner["outer"][:-1]
            )
            hole_boundaries_clear = all(
                not _rings_intersect(inner["outer"], hole, tolerance)
                for hole in outer["holes"]
            )
            if vertices_inside and edge_midpoints_inside and no_cross and inner_not_in_hole and hole_boundaries_clear:
                contained = True
                break
        if not contained:
            raise ArchitecturalBuildingModelError(
                f"{field} polygon component {component_index} is not contained in its parent geometry."
            )


def _point_in_component(point, component, tolerance: float) -> bool:
    return (
        _point_location(point, component["outer"], tolerance) == 1
        and all(_point_location(point, hole, tolerance) == -1 for hole in component["holes"])
    )


def _interior_samples(ring):
    points = ring[:-1] if len(ring) > 1 and _dist(ring[0], ring[-1]) <= 1e-7 else ring
    if len(points) < 3:
        return
    centre = (
        sum(point[0] for point in points) / len(points),
        sum(point[1] for point in points) / len(points),
    )
    yield centre
    count = len(points)
    for index, point in enumerate(points):
        following = points[(index + 1) % count]
        midpoint = ((point[0] + following[0]) / 2.0, (point[1] + following[1]) / 2.0)
        yield (
            midpoint[0] * 0.999999 + centre[0] * 0.000001,
            midpoint[1] * 0.999999 + centre[1] * 0.000001,
        )


def _components_overlap(a_components, b_components, tolerance: float) -> bool:
    for a in a_components:
        for b in b_components:
            if _rings_properly_cross(a["outer"], b["outer"], tolerance):
                return True
            # Both samples must be in the actual source area and target area.
            # A ring's centroid may lie in its own hole; treating it as filled
            # falsely reports a field wholly inside a courtyard/stadium void.
            if any(
                _point_in_component(point, a, tolerance)
                and _point_in_component(point, b, tolerance)
                for point in _interior_samples(a["outer"])
            ):
                return True
            if any(
                _point_in_component(point, b, tolerance)
                and _point_in_component(point, a, tolerance)
                for point in _interior_samples(b["outer"])
            ):
                return True
    return False


def _shared_boundary_length(a_components, b_components, tolerance: float) -> float:
    total = 0.0
    for a in a_components:
        for b in b_components:
            for i in range(len(a["outer"]) - 1):
                p1, p2 = a["outer"][i], a["outer"][i + 1]
                dx, dy = p2[0] - p1[0], p2[1] - p1[1]
                length = math.hypot(dx, dy)
                if length <= tolerance:
                    continue
                for j in range(len(b["outer"]) - 1):
                    q1, q2 = b["outer"][j], b["outer"][j + 1]
                    if abs(_orientation(p1, p2, q1)) > tolerance * length or \
                       abs(_orientation(p1, p2, q2)) > tolerance * length:
                        continue
                    ux, uy = dx / length, dy / length
                    p0 = 0.0
                    q0 = (q1[0] - p1[0]) * ux + (q1[1] - p1[1]) * uy
                    qend = (q2[0] - p1[0]) * ux + (q2[1] - p1[1]) * uy
                    low = max(min(p0, length), min(q0, qend))
                    high = min(max(p0, length), max(q0, qend))
                    if high - low > tolerance:
                        total += high - low
    return total


def _flatten_path(path: Any, tolerance: float, field: str) -> list[tuple[float, float]]:
    if not isinstance(path, Mapping) or not isinstance(path.get("segments"), list):
        raise ArchitecturalBuildingModelError(f"{field} must be a curvePath with segments.")
    segments = path["segments"]
    if not segments or len(segments) > _MAX_SEGMENTS_PER_CURVE:
        raise ArchitecturalBuildingModelError(f"{field}.segments is empty or exceeds the supported count.")
    points = []
    previous = None
    for index, segment in enumerate(segments):
        samples = _segment_points(segment, tolerance, f"{field}.segments[{index}]")
        if previous is not None and _dist(previous, samples[0]) > tolerance:
            raise ArchitecturalBuildingModelError(f"{field}.segments[{index}] is disconnected from the previous segment.")
        points.extend(samples if not points else samples[1:])
        previous = samples[-1]
        if len(points) > _MAX_POINTS_PER_RING:
            raise ArchitecturalBuildingModelError(f"{field} exceeds the flattened point limit.")
    if path.get("closed") is True:
        if _dist(points[0], points[-1]) > tolerance:
            raise ArchitecturalBuildingModelError(f"{field} is marked closed but its endpoints do not meet.")
        points[-1] = points[0]
        _ensure_simple_ring(points, tolerance, field)
    elif _dist(points[0], points[-1]) <= tolerance:
        raise ArchitecturalBuildingModelError(f"{field} is marked open but its endpoints coincide.")
    return points


def _path_length(points) -> float:
    return sum(_dist(points[i], points[i + 1]) for i in range(len(points) - 1))


def _unique_id(value: Any, field: str, ids: set[str]) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ArchitecturalBuildingModelError(f"{field} must be a non-empty stable ID.")
    identifier = value.strip()
    if identifier in ids:
        raise ArchitecturalBuildingModelError(f"Duplicate architectural object ID: {identifier}.")
    ids.add(identifier)
    return identifier


def validate_architectural_building_model_v2(spec: Mapping[str, Any]) -> dict[str, Any]:
    """Validate a v2 semantic building model; this is not code or host acceptance."""
    if not isinstance(spec, Mapping) or spec.get("schema_version") != SCHEMA_VERSION:
        raise ArchitecturalBuildingModelError(f"schema_version must be {SCHEMA_VERSION}.")
    if spec.get("units") != "mm":
        raise ArchitecturalBuildingModelError("v2 geometry must use millimetres.")
    if spec.get("mutation_permitted") is not False:
        raise ArchitecturalBuildingModelError("Architectural design intent never authorises native mutation.")
    tolerance = _number(spec.get("geometry_tolerance_mm"), "geometry_tolerance_mm", positive=True)
    project = spec.get("project")
    if not isinstance(project, Mapping) or not str(project.get("id", "")).strip():
        raise ArchitecturalBuildingModelError("project identity is required.")
    site = spec.get("site")
    if not isinstance(site, Mapping):
        raise ArchitecturalBuildingModelError("site is required.")
    site_id = _unique_id(site.get("id"), "site.id", set())
    frame_items = spec.get("coordinate_frames")
    if not isinstance(frame_items, list) or not frame_items:
        raise ArchitecturalBuildingModelError("coordinate_frames must contain a site frame.")
    frames: dict[str, Mapping[str, Any]] = {}
    frame_ids: set[str] = set()
    for index, frame in enumerate(frame_items):
        if not isinstance(frame, Mapping):
            raise ArchitecturalBuildingModelError(f"coordinate_frames[{index}] must be an object.")
        identifier = _unique_id(frame.get("id"), f"coordinate_frames[{index}].id", frame_ids)
        frames[identifier] = frame
    site_frame_id = str(site.get("coordinate_frame_id", "")).strip()
    if site_frame_id not in frames:
        raise ArchitecturalBuildingModelError("site.coordinate_frame_id must reference a declared coordinate frame.")
    site_frame = frames[site_frame_id]
    if site_frame.get("parent_frame_id") not in (None, ""):
        raise ArchitecturalBuildingModelError("The site coordinate frame must be a root frame.")
    if site_frame.get("transform_to_parent") is not None:
        raise ArchitecturalBuildingModelError("The site root coordinate frame cannot have a parent transform.")

    for frame_id, frame in frames.items():
        axes = []
        for axis_name in ("x_axis", "y_axis", "z_axis"):
            raw_axis = frame.get(axis_name)
            if not isinstance(raw_axis, list) or len(raw_axis) != 3:
                raise ArchitecturalBuildingModelError(f"coordinate_frame[{frame_id}].{axis_name} must be a 3D unit vector.")
            axis = tuple(_number(value, f"coordinate_frame[{frame_id}].{axis_name}") for value in raw_axis)
            length = math.sqrt(sum(value * value for value in axis))
            if abs(length - 1.0) > 1e-6:
                raise ArchitecturalBuildingModelError(f"coordinate_frame[{frame_id}].{axis_name} must have unit length.")
            axes.append(axis)
        for i in range(3):
            for j in range(i + 1, 3):
                if abs(sum(axes[i][k] * axes[j][k] for k in range(3))) > 1e-6:
                    raise ArchitecturalBuildingModelError(f"coordinate_frame[{frame_id}] axes must be orthogonal.")
        origin = frame.get("origin_mm")
        if not isinstance(origin, list) or len(origin) != 3:
            raise ArchitecturalBuildingModelError(f"coordinate_frame[{frame_id}].origin_mm must be a 3D point.")
        for oi, coordinate in enumerate(origin):
            _number(coordinate, f"coordinate_frame[{frame_id}].origin_mm[{oi}]")
    frame_chains = {
        identifier: _frame_to_site(identifier, site_frame_id, frames)
        for identifier in frames
    }

    site_geometry_local, _ = _validate_geometry(site.get("boundary"), "site.boundary", tolerance)
    site_chain = frame_chains[site_frame_id]
    site_geometry = _geometry_to_site(site_geometry_local, site_chain)

    ids = {site_id}
    building_ids: set[str] = set()
    building_summaries = []
    buildings = spec.get("buildings")
    if not isinstance(buildings, list) or not buildings:
        raise ArchitecturalBuildingModelError("At least one building is required.")
    for bi, building in enumerate(buildings):
        bfield = f"buildings[{bi}]"
        if not isinstance(building, Mapping):
            raise ArchitecturalBuildingModelError(f"{bfield} must be an object.")
        building_id = _unique_id(building.get("id"), bfield + ".id", ids)
        building_ids.add(building_id)
        if building.get("site_id") != site_id:
            raise ArchitecturalBuildingModelError(f"{bfield}.site_id must reference the declared site.")
        building_frame = str(building.get("coordinate_frame_id", "")).strip()
        if building_frame not in frames:
            raise ArchitecturalBuildingModelError(f"{bfield}.coordinate_frame_id is unknown.")
        footprint_local, _ = _validate_geometry(building.get("footprint"), bfield + ".footprint", tolerance)
        footprint_site = _geometry_to_site(footprint_local, frame_chains[building_frame])
        _geometry_contains(site_geometry, footprint_site, tolerance, bfield + ".footprint")
        grids = building.get("grids", [])
        if not isinstance(grids, list):
            raise ArchitecturalBuildingModelError(f"{bfield}.grids must be an array.")
        grid_ids = set()
        for gi, grid in enumerate(grids):
            gfield = f"{bfield}.grids[{gi}]"
            if not isinstance(grid, Mapping):
                raise ArchitecturalBuildingModelError(f"{gfield} must be an object.")
            grid_id = str(grid.get("id", "")).strip()
            if not grid_id or grid_id in grid_ids:
                raise ArchitecturalBuildingModelError(f"{gfield}.id must be non-empty and unique within the building.")
            grid_ids.add(grid_id)
            grid_frame = str(grid.get("coordinate_frame_id", "")).strip()
            if grid_frame not in frames:
                raise ArchitecturalBuildingModelError(f"{gfield}.coordinate_frame_id is unknown.")
            _point2(grid.get("origin_mm"), gfield + ".origin_mm")
            axes = grid.get("axes")
            if not isinstance(axes, list):
                raise ArchitecturalBuildingModelError(f"{gfield}.axes must be an array.")
            axis_ids = set()
            for ai, axis in enumerate(axes):
                afield = f"{gfield}.axes[{ai}]"
                if not isinstance(axis, Mapping):
                    raise ArchitecturalBuildingModelError(f"{afield} must be an object.")
                axis_id = str(axis.get("id", "")).strip()
                if not axis_id or axis_id in axis_ids:
                    raise ArchitecturalBuildingModelError(f"{afield}.id must be non-empty and unique.")
                axis_ids.add(axis_id)
                _number(axis.get("coordinate"), afield + ".coordinate")
                if axis.get("axis_kind") not in {"x", "y", "radial_angle", "radial_radius", "freeform_curve"}:
                    raise ArchitecturalBuildingModelError(f"{afield}.axis_kind is unsupported.")
                if axis.get("axis_kind") == "freeform_curve":
                    _flatten_ring(axis.get("geometry"), tolerance, afield + ".geometry")
            if grid.get("kind") in {"orthogonal", "rotated", "skewed"}:
                x_axis = _point2(grid.get("x_axis_vector"), gfield + ".x_axis_vector")
                y_axis = _point2(grid.get("y_axis_vector"), gfield + ".y_axis_vector")
                cross = x_axis[0] * y_axis[1] - x_axis[1] * y_axis[0]
                if math.hypot(*x_axis) <= _EPS or math.hypot(*y_axis) <= _EPS or abs(cross) <= _EPS:
                    raise ArchitecturalBuildingModelError(f"{gfield} basis vectors must be non-zero and non-parallel.")
                dot = x_axis[0] * y_axis[0] + x_axis[1] * y_axis[1]
                if grid.get("kind") in {"orthogonal", "rotated"} and abs(dot) > 1e-6 * math.hypot(*x_axis) * math.hypot(*y_axis):
                    raise ArchitecturalBuildingModelError(f"{gfield} requires perpendicular grid basis vectors.")
            elif grid.get("kind") == "radial":
                kinds = {axis.get("axis_kind") for axis in axes}
                if not {"radial_angle", "radial_radius"}.issubset(kinds):
                    raise ArchitecturalBuildingModelError(f"{gfield} radial grids require angle and radius axes.")
        levels = building.get("levels")
        if not isinstance(levels, list) or not levels:
            raise ArchitecturalBuildingModelError(f"{bfield}.levels must contain at least one level.")
        building_void_ids = {
            str(void.get("id", "")).strip()
            for candidate_level in levels
            if isinstance(candidate_level, Mapping)
            for void in (candidate_level.get("voids", []) if isinstance(candidate_level.get("voids", []), list) else [])
            if isinstance(void, Mapping) and str(void.get("id", "")).strip()
        }
        level_lookup: dict[str, Mapping[str, Any]] = {}
        level_geometry_site = {}
        previous_elevation = None
        for li, level in enumerate(levels):
            lfield = f"{bfield}.levels[{li}]"
            if not isinstance(level, Mapping):
                raise ArchitecturalBuildingModelError(f"{lfield} must be an object.")
            level_id = _unique_id(level.get("id"), lfield + ".id", ids)
            if level_id in level_lookup:
                raise ArchitecturalBuildingModelError(f"{bfield} level ID is duplicated.")
            level_lookup[level_id] = level
            level_frame = str(level.get("coordinate_frame_id", "")).strip()
            if level_frame not in frames:
                raise ArchitecturalBuildingModelError(f"{lfield}.coordinate_frame_id is unknown.")
            elevation = _number(level.get("elevation_mm"), lfield + ".elevation_mm")
            if previous_elevation is not None and elevation <= previous_elevation + tolerance:
                raise ArchitecturalBuildingModelError(f"{bfield}.levels must be ordered by strictly increasing elevation.")
            previous_elevation = elevation
            plate_local, _ = _validate_geometry(level.get("floor_plate"), lfield + ".floor_plate", tolerance)
            plate_site = _geometry_to_site(plate_local, frame_chains[level_frame])
            _geometry_contains(footprint_site, plate_site, tolerance, lfield + ".floor_plate")
            level_geometry_site[level_id] = plate_site
        # Validate each level's spaces, walls, openings, voids and vertical routes.
        for li, level in enumerate(levels):
            lfield = f"{bfield}.levels[{li}]"
            level_id = str(level.get("id"))
            level_frame = str(level.get("coordinate_frame_id"))
            chain = frame_chains[level_frame]
            plate_site = level_geometry_site[level_id]
            spaces = level.get("spaces", [])
            walls = level.get("walls", [])
            openings = level.get("openings", [])
            voids = level.get("voids", [])
            routes = level.get("vertical_routes", [])
            for key, values in (("spaces", spaces), ("walls", walls), ("openings", openings), ("voids", voids), ("vertical_routes", routes)):
                if not isinstance(values, list):
                    raise ArchitecturalBuildingModelError(f"{lfield}.{key} must be an array.")
            space_lookup = {}
            space_geometry_site = {}
            for si, space in enumerate(spaces):
                sfield = f"{lfield}.spaces[{si}]"
                if not isinstance(space, Mapping):
                    raise ArchitecturalBuildingModelError(f"{sfield} must be an object.")
                space_id = _unique_id(space.get("id"), sfield + ".id", ids)
                geom_local, area_local = _validate_geometry(space.get("geometry"), sfield + ".geometry", tolerance)
                geom_site = _geometry_to_site(geom_local, chain)
                _geometry_contains(plate_site, geom_site, tolerance, sfield + ".geometry")
                area_site = sum(component["area_mm2"] for component in geom_site) / 1_000_000.0
                minimum = space.get("minimum_area_m2")
                maximum = space.get("maximum_area_m2")
                target = space.get("target_area_m2")
                if minimum is not None and area_site + 1e-7 < _number(minimum, sfield + ".minimum_area_m2", positive=True):
                    raise ArchitecturalBuildingModelError(f"{sfield} is below its minimum area.")
                if maximum is not None and area_site - 1e-7 > _number(maximum, sfield + ".maximum_area_m2", positive=True):
                    raise ArchitecturalBuildingModelError(f"{sfield} exceeds its maximum area.")
                if target is not None:
                    target_value = _number(target, sfield + ".target_area_m2", positive=True)
                    if abs(area_site - target_value) > max(0.05, target_value * 0.05):
                        raise ArchitecturalBuildingModelError(f"{sfield} is outside its target area tolerance.")
                space_lookup[space_id] = space
                space_geometry_site[space_id] = geom_site
                for other_id, other_geom in space_geometry_site.items():
                    if other_id == space_id:
                        continue
                    if _components_overlap(geom_site, other_geom, tolerance):
                        raise ArchitecturalBuildingModelError(
                            f"Spaces '{other_id}' and '{space_id}' overlap on level '{level_id}'."
                        )
            space_ids = set(space_lookup)
            wall_lookup = {}
            wall_paths_site = {}
            for wi, wall in enumerate(walls):
                wfield = f"{lfield}.walls[{wi}]"
                if not isinstance(wall, Mapping):
                    raise ArchitecturalBuildingModelError(f"{wfield} must be an object.")
                wall_id = _unique_id(wall.get("id"), wfield + ".id", ids)
                local_path = _flatten_path(wall.get("geometry"), tolerance, wfield + ".geometry")
                site_path3 = [_to_site((point[0], point[1], 0.0), chain) for point in local_path]
                site_path = [(point[0], point[1]) for point in site_path3]
                if wall.get("closed") is True and _dist(site_path[0], site_path[-1]) > tolerance:
                    raise ArchitecturalBuildingModelError(f"{wfield} is declared closed but does not close.")
                host_spaces = wall.get("host_space_ids", [])
                if not isinstance(host_spaces, list) or not set(host_spaces).issubset(space_ids):
                    raise ArchitecturalBuildingModelError(f"{wfield}.host_space_ids references an unknown level space.")
                if any(
                    not any(
                        _point_location(point, plate["outer"], tolerance) >= 0
                        and all(_point_location(point, hole, tolerance) == -1 for hole in plate["holes"])
                        for plate in plate_site
                    )
                    for point in site_path
                ):
                    raise ArchitecturalBuildingModelError(f"{wfield}.geometry extends outside its level floor plate.")
                wall_lookup[wall_id] = wall
                wall_paths_site[wall_id] = site_path
            for si, space in enumerate(spaces):
                for wall_id in space.get("boundary_wall_ids", []):
                    if wall_id not in wall_lookup:
                        raise ArchitecturalBuildingModelError(
                            f"{lfield}.spaces[{si}] references unknown boundary wall '{wall_id}'."
                        )
                for neighbour in space.get("adjacent_to", []):
                    if neighbour not in space_ids:
                        raise ArchitecturalBuildingModelError(
                            f"{lfield}.spaces[{si}] has unknown adjacency target '{neighbour}'."
                        )
                    if _shared_boundary_length(space_geometry_site[str(space["id"])],
                                               space_geometry_site[neighbour], tolerance) <= tolerance:
                        raise ArchitecturalBuildingModelError(
                            f"{lfield}.spaces[{si}] declares adjacency to '{neighbour}' without a shared physical boundary."
                        )
                for neighbour in space.get("separated_from", []):
                    if neighbour not in space_ids:
                        raise ArchitecturalBuildingModelError(
                            f"{lfield}.spaces[{si}] has unknown separation target '{neighbour}'."
                        )
                    if _shared_boundary_length(space_geometry_site[str(space["id"])],
                                               space_geometry_site[neighbour], tolerance) > tolerance:
                        raise ArchitecturalBuildingModelError(
                            f"{lfield}.spaces[{si}] declares separation from '{neighbour}' but shares a physical boundary."
                        )
            opening_intervals: dict[str, list[tuple[float, float, str]]] = {}

            for si, space in enumerate(spaces):
                for neighbour in space.get("adjacent_to", []):
                    reverse = next((item for item in spaces if str(item.get("id")) == neighbour), None)
                    if reverse is None or str(space.get("id")) not in reverse.get("adjacent_to", []):
                        raise ArchitecturalBuildingModelError(
                            f"{lfield}.spaces[{si}] adjacency to '{neighbour}' must be reciprocal."
                        )
                for neighbour in space.get("separated_from", []):
                    reverse = next((item for item in spaces if str(item.get("id")) == neighbour), None)
                    if reverse is None or str(space.get("id")) not in reverse.get("separated_from", []):
                        raise ArchitecturalBuildingModelError(
                            f"{lfield}.spaces[{si}] separation from '{neighbour}' must be reciprocal."
                        )

            for oi, opening in enumerate(openings):
                ofield = f"{lfield}.openings[{oi}]"
                if not isinstance(opening, Mapping):
                    raise ArchitecturalBuildingModelError(f"{ofield} must be an object.")
                _unique_id(opening.get("id"), ofield + ".id", ids)
                host = str(opening.get("host_wall_id", "")).strip()
                if host not in wall_paths_site:
                    raise ArchitecturalBuildingModelError(f"{ofield}.host_wall_id does not resolve to a wall on the same level.")
                station = _number(opening.get("station_mm"), ofield + ".station_mm", minimum=0)
                width = _number(opening.get("width_mm"), ofield + ".width_mm", positive=True)
                if station + width > _path_length(wall_paths_site[host]) + tolerance:
                    raise ArchitecturalBuildingModelError(f"{ofield} extends beyond its host wall path.")
                opening_intervals.setdefault(host, []).append((station, station + width, str(opening.get("id"))))
                height = _number(opening.get("height_mm"), ofield + ".height_mm", positive=True)
                if opening.get("kind") == "window":
                    sill = _number(opening.get("sill_height_mm", 0), ofield + ".sill_height_mm", minimum=0)
                    if sill + height > float(wall_lookup[host]["height_mm"]) + tolerance:
                        raise ArchitecturalBuildingModelError(f"{ofield} exceeds its host wall height.")
            for host_id, intervals in opening_intervals.items():
                intervals.sort()
                for previous, current in zip(intervals, intervals[1:]):
                    if current[0] < previous[1] - tolerance:
                        raise ArchitecturalBuildingModelError(
                            f"Openings '{previous[2]}' and '{current[2]}' overlap on host wall '{host_id}'."
                        )
            void_geometry_site = {}
            for vi, void in enumerate(voids):
                vfield = f"{lfield}.voids[{vi}]"
                if not isinstance(void, Mapping):
                    raise ArchitecturalBuildingModelError(f"{vfield} must be an object.")
                void_id = _unique_id(void.get("id"), vfield + ".id", ids)
                geometry_local, _ = _validate_geometry(void.get("geometry"), vfield + ".geometry", tolerance)
                geometry_site = _geometry_to_site(geometry_local, chain)
                _geometry_contains(plate_site, geometry_site, tolerance, vfield + ".geometry")
                if any(_components_overlap(geometry_site, occupied, tolerance)
                       for occupied in space_geometry_site.values()):
                    raise ArchitecturalBuildingModelError(f"{vfield} overlaps an occupied room/space.")
                void_geometry_site[void_id] = geometry_site
            route_ids = set()
            for ri, route in enumerate(routes):
                rfield = f"{lfield}.vertical_routes[{ri}]"
                if not isinstance(route, Mapping):
                    raise ArchitecturalBuildingModelError(f"{rfield} must be an object.")
                route_id = _unique_id(route.get("id"), rfield + ".id", ids)
                route_ids.add(route_id)
                if route.get("lower_level_id") not in level_lookup or route.get("upper_level_id") not in level_lookup:
                    raise ArchitecturalBuildingModelError(f"{rfield} must reference two levels in its building.")
                lower = level_lookup[route["lower_level_id"]]
                upper = level_lookup[route["upper_level_id"]]
                if float(lower["elevation_mm"]) >= float(upper["elevation_mm"]):
                    raise ArchitecturalBuildingModelError(f"{rfield} lower level must be below upper level.")
                route_geometry_local, _ = _validate_geometry(route.get("footprint"), rfield + ".footprint", tolerance)
                route_geometry_site = _geometry_to_site(route_geometry_local, chain)
                _geometry_contains(level_geometry_site[route["lower_level_id"]], route_geometry_site, tolerance, rfield + ".footprint on lower level")
                _geometry_contains(level_geometry_site[route["upper_level_id"]], route_geometry_site, tolerance, rfield + ".footprint on upper level")
                if route.get("stairwell_void_id") is not None and route["stairwell_void_id"] not in building_void_ids:
                    raise ArchitecturalBuildingModelError(f"{rfield}.stairwell_void_id does not resolve to a void on a level of this building.")
                _number(route.get("clear_width_mm"), rfield + ".clear_width_mm", positive=True)
        level_summaries = []
        for level in levels:
            level_frame_id = str(level.get("coordinate_frame_id"))
            level_summaries.append({
                "level_id": str(level.get("id")),
                "name": str(level.get("name", "")),
                "space_count": len(level.get("spaces", [])),
                "space_areas_m2": {
                    str(space["id"]): round(
                        sum(component["area_mm2"] for component in _geometry_to_site(
                            _validate_geometry(space["geometry"], "summary.space.geometry", tolerance)[0],
                            frame_chains[level_frame_id]
                        )) / 1_000_000.0, 6
                    )
                    for space in level.get("spaces", [])
                },
                "grid_count": len(building.get("grids", [])),
            })
        building_summaries.append({
            "building_id": building_id,
            "level_count": len(levels),
            "coordinate_frame_id": building_frame,
            "levels": level_summaries,
        })
    uncertainty = spec.get("uncertainty_register")
    if not isinstance(uncertainty, list):
        raise ArchitecturalBuildingModelError("uncertainty_register must be an array.")
    unknowns = [item for item in uncertainty if isinstance(item, Mapping) and item.get("status") in {"unknown", "assumed"}]
    disposition = spec.get("planning_disposition")
    if unknowns and disposition != "requires_clarification":
        raise ArchitecturalBuildingModelError("Unknown/assumed inputs require clarification before design proposal.")
    if not unknowns and disposition != "actions_proposed":
        raise ArchitecturalBuildingModelError("requires_clarification needs unknown/assumed uncertainty items.")
    return {
        "schema_version": SCHEMA_VERSION,
        "units": "mm",
        "project_id": str(project["id"]),
        "site_id": site_id,
        "building_count": len(building_summaries),
        "buildings": building_summaries,
        "geometry_tolerance_mm": tolerance,
        "planning_disposition": disposition,
        "mutation_permitted": False,
        "native_execution_status": "NOT_EXECUTED",
        "code_compliance_status": "NOT_ASSESSED",
    }
