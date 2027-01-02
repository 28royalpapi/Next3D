#!/usr/bin/env python3
"""Create review-only 2D views from pinned IFC geometry.

This tool does not create training labels or claim native CAD execution. The
outputs are model-derived visual candidates requiring human visual review.
"""

from __future__ import annotations

import argparse
import json
import math
import re
import tempfile
import sys
import urllib.parse
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable

SCRIPT_DIRECTORY = str(Path(__file__).resolve().parent)
if SCRIPT_DIRECTORY not in sys.path:
    sys.path.insert(0, SCRIPT_DIRECTORY)

from audit_ifc_source_models import download_source, sha256_bytes, verify_expected_sha256


ARCHITECTURE_TYPES = {
    "IfcSpace", "IfcWall", "IfcWallStandardCase", "IfcDoor", "IfcWindow",
    "IfcOpeningElement", "IfcStair", "IfcStairFlight", "IfcSlab", "IfcColumn",
    "IfcBeam", "IfcCovering", "IfcRoof",
}
MEP_TYPES = {
    "IfcFlowSegment", "IfcFlowFitting", "IfcFlowController",
    "IfcFlowTerminal", "IfcEnergyConversionDevice",
}
TARGET_STOREYS = {"level 1", "level 2"}
GEOMETRY_EPSILON = 1e-8


def _unique_points(points: Iterable[tuple[float, float, float]], digits: int = 8):
    found: dict[tuple[float, float, float], tuple[float, float, float]] = {}
    for point in points:
        key = tuple(round(float(value), digits) for value in point)
        found[key] = tuple(float(value) for value in point)
    return list(found.values())


def triangle_plane_intersection(
    triangle: list[tuple[float, float, float]],
    plane_z: float,
) -> tuple[tuple[float, float], tuple[float, float]] | None:
    """Return the farthest XY segment where a triangle intersects a Z plane."""
    intersections: list[tuple[float, float, float]] = []
    for index in range(3):
        first = triangle[index]
        second = triangle[(index + 1) % 3]
        d1 = first[2] - plane_z
        d2 = second[2] - plane_z
        if abs(d1) <= GEOMETRY_EPSILON and abs(d2) <= GEOMETRY_EPSILON:
            intersections.extend((first, second))
        elif abs(d1) <= GEOMETRY_EPSILON:
            intersections.append(first)
        elif abs(d2) <= GEOMETRY_EPSILON:
            intersections.append(second)
        elif d1 * d2 < 0:
            ratio = (plane_z - first[2]) / (second[2] - first[2])
            intersections.append(tuple(
                first[axis] + ratio * (second[axis] - first[axis])
                for axis in range(3)
            ))
    unique = _unique_points(intersections)
    if len(unique) < 2:
        return None
    best = None
    best_distance = 0.0
    for i, first in enumerate(unique):
        for second in unique[i + 1:]:
            distance = (first[0] - second[0]) ** 2 + (first[1] - second[1]) ** 2
            if distance > best_distance:
                best_distance = distance
                best = ((first[0], first[1]), (second[0], second[1]))
    return best if best_distance > GEOMETRY_EPSILON else None


def _projected_footprint_segments(
    vertices: list[tuple[float, float, float]],
    faces: list[int],
    simplify_tolerance_m: float = 0.002,
) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    """Return simplified XY footprint boundaries for one IFC component.

    The mesh is projected to XY, polygonal facets are unioned, and only the
    resulting exterior/interior boundaries are retained. This removes most
    internal tessellation edges that made service plan views unreadable.
    """
    try:
        from shapely.geometry import Polygon
        from shapely.ops import unary_union
    except ImportError as exc:
        raise RuntimeError("Shapely 2.x is required for MEP footprint projection") from exc

    polygons = []
    for offset in range(0, len(faces), 3):
        triangle = [
            vertices[faces[offset]],
            vertices[faces[offset + 1]],
            vertices[faces[offset + 2]],
        ]
        coords = [(point[0], point[1]) for point in triangle]
        polygon = Polygon(coords)
        if not polygon.is_empty and polygon.area > GEOMETRY_EPSILON:
            polygons.append(polygon)
    if not polygons:
        return []

    footprint = unary_union(polygons)
    if simplify_tolerance_m > 0:
        footprint = footprint.simplify(simplify_tolerance_m, preserve_topology=True)
    boundary = footprint.boundary
    lines = list(boundary.geoms) if hasattr(boundary, "geoms") else [boundary]
    segments = []
    for line in lines:
        coords = list(line.coords)
        for first, second in zip(coords, coords[1:]):
            if math.hypot(first[0] - second[0], first[1] - second[1]) > GEOMETRY_EPSILON:
                segments.append(((first[0], first[1]), (second[0], second[1])))
    return segments


def _entity_segments(
    vertices: list[tuple[float, float, float]],
    faces: list[int],
    mode: str,
    plane_z: float | None,
) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    if mode == "footprint":
        return _projected_footprint_segments(vertices, faces)
    segments = []
    for offset in range(0, len(faces), 3):
        triangle = [
            vertices[faces[offset]],
            vertices[faces[offset + 1]],
            vertices[faces[offset + 2]],
        ]
        if mode == "section":
            if plane_z is None:
                raise ValueError("section mode requires plane_z")
            segment = triangle_plane_intersection(triangle, plane_z)
            if segment:
                segments.append(segment)
        else:
            # Legacy raw XY edge projection, retained for diagnostic testing.
            for i in range(3):
                a, b = triangle[i], triangle[(i + 1) % 3]
                if math.hypot(a[0] - b[0], a[1] - b[1]) > GEOMETRY_EPSILON:
                    segments.append(((a[0], a[1]), (b[0], b[1])))
    return segments


def _deduplicate_segments(segments):
    unique = {}
    for first, second in segments:
        a = (round(first[0], 6), round(first[1], 6))
        b = (round(second[0], 6), round(second[1], 6))
        if a == b:
            continue
        key = tuple(sorted((a, b)))
        unique[key] = (key[0], key[1])
    return list(unique.values())


def _source_project_slug(candidate: dict[str, Any]) -> str:
    parts = urllib.parse.urlparse(candidate.get("source_page_url", "")).path.strip("/").split("/")
    try:
        return parts[parts.index("projects") + 1]
    except (ValueError, IndexError) as exc:
        raise ValueError(f"Invalid source_page_url for candidate {candidate.get('id')}") from exc


def _load_model(ifcopenshell, path: Path):
    model = ifcopenshell.open(str(path))
    return model


def _storey_assignments(model, selected_storeys: set[str] | None = None):
    assigned: dict[int, list[Any]] = defaultdict(list)
    storeys = {}
    target_names = {name.casefold() for name in selected_storeys} if selected_storeys else TARGET_STOREYS
    for storey in model.by_type("IfcBuildingStorey"):
        name = (storey.Name or "").strip()
        if name.casefold() not in target_names:
            continue
        storeys[storey.id()] = storey
    # IFC2X3 commonly decomposes a storey into IfcSpace objects via
    # IfcRelAggregates, while contained building elements use
    # IfcRelContainedInSpatialStructure. Collect both relationships.
    for relation in model.by_type("IfcRelAggregates"):
        storey = relation.RelatingObject
        if storey and storey.id() in storeys:
            assigned[storey.id()].extend(list(relation.RelatedObjects or []))
    for relation in model.by_type("IfcRelContainedInSpatialStructure"):
        storey = relation.RelatingStructure
        if storey and storey.id() in storeys:
            assigned[storey.id()].extend(list(relation.RelatedElements or []))
    for storey_id in assigned:
        assigned[storey_id] = list({item.id(): item for item in assigned[storey_id]}.values())
    return storeys, assigned


def _safe_by_type(model, entity_type: str):
    try:
        return model.by_type(entity_type)
    except RuntimeError:
        # Some named IFC entities are schema-specific (e.g. IfcDistributionSystem
        # is not defined in IFC2X3; its system grouping uses IfcSystem).
        return []


def _distribution_system_catalogue(model):
    """Summarise schema-supported IFC system groups and port relationships."""
    groups = defaultdict(list)
    for relation in _safe_by_type(model, "IfcRelAssignsToGroup"):
        group = getattr(relation, "RelatingGroup", None)
        if group is not None:
            groups[group.id()].extend(list(getattr(relation, "RelatedObjects", None) or []))

    system_type_used = None
    systems_found = []
    for candidate_type in ("IfcDistributionSystem", "IfcSystem"):
        systems_found = _safe_by_type(model, candidate_type)
        if systems_found:
            system_type_used = candidate_type
            break
    if system_type_used is None:
        # An empty collection may be valid. Report the most specific type
        # supported by this file's schema rather than failing extraction.
        schema = str(getattr(model, "schema", "")).upper()
        system_type_used = "IfcSystem" if schema.startswith("IFC2X3") else "IfcDistributionSystem"
        systems_found = _safe_by_type(model, system_type_used)

    systems = []
    for system in systems_found:
        members = {member.id(): member for member in groups.get(system.id(), [])}
        type_counts = defaultdict(int)
        for member in members.values():
            try:
                type_counts[member.is_a()] += 1
            except Exception:
                type_counts["Unknown"] += 1
        systems.append({
            "step_id": system.id(),
            "entity_type": system_type_used,
            "name": getattr(system, "Name", None),
            "long_name": getattr(system, "LongName", None),
            "description": getattr(system, "Description", None),
            "object_type": getattr(system, "ObjectType", None),
            "predefined_type": str(getattr(system, "PredefinedType", None)),
            "assigned_member_count": len(members),
            "assigned_member_type_counts": dict(sorted(type_counts.items())),
        })

    connect_ports = _safe_by_type(model, "IfcRelConnectsPorts")
    port_to_element = _safe_by_type(model, "IfcRelConnectsPortToElement")
    return {
        "system_entity_type": system_type_used,
        "distribution_system_count": len(systems),
        "systems": sorted(systems, key=lambda item: (item["name"] or "", item["step_id"])),
        "port_connection_relationship_count": len(connect_ports),
        "port_to_element_relationship_count": len(port_to_element),
        "not_a_connectivity_certification": (
            "Counts reflect IFC relationships only; they do not prove flow continuity, "
            "system completeness, sizing, hydraulic balance or engineering correctness."
        ),
    }


def _distribution_system_members(model, system_id: int | str) -> dict[str, Any]:
    """Resolve one exact IFC system and its group members/connectivity graph.

    IFC relationship counts describe the source model only. They are not a
    certification of flow continuity, equipment connection, sizing or design.
    """
    if isinstance(system_id, bool):
        raise ValueError("IFC system selection must be a positive STEP entity id.")
    try:
        requested_id = int(system_id)
    except (TypeError, ValueError) as exc:
        raise ValueError("IFC system selection must be a positive STEP entity id.") from exc
    if requested_id <= 0:
        raise ValueError("IFC system selection must be a positive STEP entity id.")

    system_type_used = None
    systems_found = []
    for candidate_type in ("IfcDistributionSystem", "IfcSystem"):
        systems_found = _safe_by_type(model, candidate_type)
        if systems_found:
            system_type_used = candidate_type
            break
    if system_type_used is None:
        raise ValueError("The selected IFC schema exposes no IfcDistributionSystem/IfcSystem entities.")

    matches = [system for system in systems_found if int(system.id()) == requested_id]
    if len(matches) != 1:
        raise ValueError(
            f"Expected exactly one IFC system with STEP id {requested_id}; found {len(matches)}."
        )
    system = matches[0]

    members_by_id: dict[int, Any] = {}
    for relation in _safe_by_type(model, "IfcRelAssignsToGroup"):
        group = getattr(relation, "RelatingGroup", None)
        if group is None or int(group.id()) != requested_id:
            continue
        for member in list(getattr(relation, "RelatedObjects", None) or []):
            members_by_id[int(member.id())] = member

    member_ids = set(members_by_id)
    # Diagnose source-level containment for every product in the named IFC group.
    # This is essential when a group contains many members but the selected
    # Level 1/Level 2 views contain only one product: do not infer the missing
    # elements onto a storey or relax the exact containment filter.
    storey_names_by_id: dict[int, str] = {}
    for storey in _safe_by_type(model, "IfcBuildingStorey"):
        try:
            storey_names_by_id[int(storey.id())] = (
                str(getattr(storey, "Name", None) or "").strip()
                or f"IfcBuildingStorey STEP {int(storey.id())}"
            )
        except (AttributeError, TypeError, ValueError):
            continue
    member_ids_by_storey: dict[str, set[int]] = defaultdict(set)
    for relation in _safe_by_type(model, "IfcRelContainedInSpatialStructure"):
        structure = getattr(relation, "RelatingStructure", None)
        if structure is None:
            continue
        try:
            structure_id = int(structure.id())
            storey_name = storey_names_by_id.get(structure_id)
            if storey_name is None:
                continue
            for member in list(getattr(relation, "RelatedElements", None) or []):
                member_id = int(member.id())
                if member_id in member_ids and _is_mep_product(members_by_id[member_id]):
                    member_ids_by_storey[storey_name].add(member_id)
        except (AttributeError, TypeError, ValueError):
            continue
    system_mep_member_ids = {
        entity_id for entity_id, member in members_by_id.items()
        if _is_mep_product(member)
    }
    contained_system_mep_ids = set().union(*member_ids_by_storey.values()) if member_ids_by_storey else set()
    member_storey_containment_counts = {
        name: len(ids) for name, ids in sorted(member_ids_by_storey.items())
    }
    ports = {
        entity_id for entity_id, member in members_by_id.items()
        if getattr(member, "is_a", lambda: "")() == "IfcDistributionPort"
    }
    parent = {entity_id: entity_id for entity_id in member_ids}
    component_size = {entity_id: 1 for entity_id in member_ids}

    def find(entity_id: int) -> int:
        while parent[entity_id] != entity_id:
            parent[entity_id] = parent[parent[entity_id]]
            entity_id = parent[entity_id]
        return entity_id

    def union(first: Any, second: Any) -> bool:
        if first is None or second is None:
            return False
        try:
            a, b = int(first.id()), int(second.id())
        except (AttributeError, TypeError, ValueError):
            return False
        if a not in parent or b not in parent:
            return False
        root_a, root_b = find(a), find(b)
        if root_a == root_b:
            return False
        if component_size[root_a] < component_size[root_b]:
            root_a, root_b = root_b, root_a
        parent[root_b] = root_a
        component_size[root_a] += component_size[root_b]
        return True

    port_port_edges = 0
    for relation in _safe_by_type(model, "IfcRelConnectsPorts"):
        first = getattr(relation, "RelatingPort", None)
        second = getattr(relation, "RelatedPort", None)
        if first is not None and second is not None:
            try:
                if int(first.id()) in ports and int(second.id()) in ports:
                    port_port_edges += 1
                    union(first, second)
            except (AttributeError, TypeError, ValueError):
                continue

    port_to_element_edges = 0
    for relation in _safe_by_type(model, "IfcRelConnectsPortToElement"):
        port = getattr(relation, "RelatingPort", None)
        element = getattr(relation, "RelatedElement", None)
        if port is not None and element is not None:
            try:
                if int(port.id()) in ports and int(element.id()) in member_ids:
                    port_to_element_edges += 1
                    union(port, element)
            except (AttributeError, TypeError, ValueError):
                continue

    roots = {find(entity_id) for entity_id in member_ids}
    type_counts: dict[str, int] = defaultdict(int)
    for member in members_by_id.values():
        try:
            type_counts[member.is_a()] += 1
        except Exception:
            type_counts["Unknown"] += 1
    return {
        "system": system,
        "system_id": requested_id,
        "system_entity_type": system_type_used,
        "members": list(members_by_id.values()),
        "member_ids": member_ids,
        "member_entity_type_counts": dict(sorted(type_counts.items())),
        "system_mep_member_count": len(system_mep_member_ids),
        "member_storey_containment_counts": member_storey_containment_counts,
        "system_mep_members_with_storey_containment_count": len(contained_system_mep_ids),
        "system_mep_members_without_storey_containment_count": len(system_mep_member_ids - contained_system_mep_ids),
        "system_port_count": len(ports),
        "connected_port_pair_count": port_port_edges,
        "port_to_element_relation_count": port_to_element_edges,
        "connectivity_graph_node_count": len(member_ids),
        "connectivity_graph_edge_count": port_port_edges + port_to_element_edges,
        "connectivity_graph_component_count": len(roots),
        "connectivity_graph_largest_component_node_count": max(component_size.values(), default=0),
        "connectivity_scope": (
            "IFC group membership and port relationships within this named system only; "
            "not a certification of flow continuity, network completeness, sizing, balancing or engineering correctness."
        ),
    }


def _system_mep_products(storey_products: list[Any], system_member_ids: set[int]) -> list[Any]:
    """Return only storey-contained MEP products assigned to one selected IFC system."""
    selected = []
    for product in storey_products:
        try:
            entity_id = int(product.id())
        except (AttributeError, TypeError, ValueError):
            continue
        if entity_id in system_member_ids and _is_mep_product(product):
            selected.append(product)
    return selected


def _system_slug(name: str | None, system_id: int) -> str:
    value = re.sub(r"[^a-z0-9]+", "-", (name or "").casefold()).strip("-")
    return (value[:48].strip("-") or f"system-{system_id}")


def _is_mep_product(product) -> bool:
    """Match IFC4 MEP subclasses, not only generic IFC2X3 flow entity names."""
    try:
        exact_type = product.is_a()
    except Exception:
        return False
    if exact_type in MEP_TYPES:
        return True
    # Pipe/duct segments, fittings, valves, pumps, air terminals and
    # space-heating equipment are specialised subclasses of these bases.
    for base_type in ("IfcDistributionElement", "IfcDistributionControlElement"):
        try:
            if product.is_a(base_type):
                return True
        except (TypeError, RuntimeError):
            continue
    return False


def _elevation_to_metres(elevation: float | None, unit_scale: float) -> float:
    return float(elevation or 0.0) * float(unit_scale)


def _view_status(segments: list[Any]) -> str:
    return "RENDERED_REVIEW_CANDIDATE" if segments else "NO_RENDERABLE_GEOMETRY"


def _segments_xy_bounds_m(segments: list[Any]) -> list[float] | None:
    """Return model-world XY bounds in SI metres for cross-discipline registration review."""
    points = [point for segment in segments for point in segment]
    if not points:
        return None
    xs = [float(point[0]) for point in points]
    ys = [float(point[1]) for point in points]
    return [min(xs), min(ys), max(xs), max(ys)]


def _segment_endpoint_bounds_containment(
    segments: list[Any],
    bounds: list[float] | None,
    tolerance_m: float = 0.0,
) -> float | None:
    """Return the fraction of segment endpoints inside another model's XY bounds."""
    if not segments or not bounds or len(bounds) != 4:
        return None
    min_x, min_y, max_x, max_y = (float(value) for value in bounds)
    endpoints = [point for segment in segments for point in segment]
    inside = sum(
        1 for x, y in endpoints
        if min_x - tolerance_m <= float(x) <= max_x + tolerance_m
        and min_y - tolerance_m <= float(y) <= max_y + tolerance_m
    )
    return inside / len(endpoints) if endpoints else None


def _resolve_view_mode(discipline: str, override: str | None = None) -> str:
    """Choose section or XY-footprint projection from explicit source geometry evidence."""
    if override is not None:
        if override not in {"section", "footprint"}:
            raise ValueError(f"Unsupported IFC review view mode: {override}")
        if override == "section" and discipline != "architecture":
            raise ValueError("Horizontal section mode is currently reserved for architecture inputs")
        return override
    return "section" if discipline == "architecture" else "footprint"


def _geometry_for_storey(
    ifcopenshell,
    model,
    products,
    storey,
    discipline: str,
    length_unit_scale: float,
    view_mode_override: str | None = None,
):
    settings = ifcopenshell.geom.settings()
    settings.set(settings.USE_WORLD_COORDS, True)
    settings.set(settings.CONVERT_BACK_UNITS, False)
    plane_z = _elevation_to_metres(storey.Elevation, length_unit_scale) + 1.0
    mode = _resolve_view_mode(discipline, view_mode_override)
    accepted_types = ARCHITECTURE_TYPES if discipline == "architecture" else MEP_TYPES
    line_segments = []
    space_labels = []
    geometry_success = 0
    geometry_skipped = []
    element_type_counts: dict[str, int] = defaultdict(int)

    for product in products:
        try:
            type_name = product.is_a()
        except Exception:
            continue
        if discipline == "architecture":
            accepted = type_name in accepted_types
        else:
            accepted = _is_mep_product(product)
        if not accepted:
            continue
        element_type_counts[type_name] += 1
        try:
            shape = ifcopenshell.geom.create_shape(settings, product)
            raw_vertices = list(shape.geometry.verts)
            raw_faces = list(shape.geometry.faces)
            if len(raw_vertices) < 9 or len(raw_faces) < 3:
                geometry_skipped.append({"step_id": product.id(), "ifc_type": type_name, "reason": "empty_tessellation"})
                continue
            vertices = [
                (float(raw_vertices[i]), float(raw_vertices[i + 1]), float(raw_vertices[i + 2]))
                for i in range(0, len(raw_vertices), 3)
            ]
            segments = _entity_segments(vertices, raw_faces, mode, plane_z if mode == "section" else None)
            if segments:
                line_segments.extend(segments)
                geometry_success += 1
            else:
                geometry_skipped.append({"step_id": product.id(), "ifc_type": type_name, "reason": "no_intersection_or_projection"})
            if type_name == "IfcSpace":
                min_x = min(point[0] for point in vertices)
                max_x = max(point[0] for point in vertices)
                min_y = min(point[1] for point in vertices)
                max_y = max(point[1] for point in vertices)
                name = (getattr(product, "LongName", None) or product.Name or "").strip()
                if name and max_x > min_x and max_y > min_y:
                    space_labels.append({
                        "name": name,
                        "x": (min_x + max_x) / 2,
                        "y": (min_y + max_y) / 2,
                        "bbox_xy_m": [min_x, min_y, max_x, max_y],
                    })
        except Exception as exc:
            geometry_skipped.append({
                "step_id": product.id(),
                "ifc_type": type_name,
                "reason": f"geometry_error:{type(exc).__name__}:{str(exc)[:240]}",
            })

    return {
        "mode": mode,
        "plane_z_m": plane_z if mode == "section" else None,
        "segments": _deduplicate_segments(line_segments),
        "space_labels": space_labels,
        "geometry_success_count": geometry_success,
        "geometry_skipped": geometry_skipped,
        "assigned_product_count": len(products),
        "accepted_product_type_counts": dict(sorted(element_type_counts.items())),
    }


def _render_view(
    output_png: Path,
    output_svg: Path,
    *,
    title: str,
    discipline: str,
    storey_name: str,
    elevation_m: float,
    source_sha256: str,
    segments,
    labels,
    background_segments=None,
    background_sha256: str | None = None,
):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.collections import LineCollection

    if not segments:
        raise RuntimeError(f"No projected geometry was generated for {discipline}/{storey_name}")
    output_png.parent.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(14, 10), dpi=180)
    if background_segments:
        ax.add_collection(LineCollection(
            background_segments, colors="#b8b8b8", linewidths=0.38, alpha=0.8, zorder=1
        ))
    ax.add_collection(LineCollection(segments, colors="#1f77b4", linewidths=0.68, zorder=2))
    for label in labels:
        ax.text(label["x"], label["y"], label["name"], fontsize=5.0,
                horizontalalignment="center", verticalalignment="center")
    visible_segments = list(segments)
    if background_segments:
        visible_segments.extend(background_segments)
    all_x = [p[0] for segment in visible_segments for p in segment]
    all_y = [p[1] for segment in visible_segments for p in segment]
    min_x, max_x = min(all_x), max(all_x)
    min_y, max_y = min(all_y), max(all_y)
    pad_x = max((max_x - min_x) * 0.05, 0.25)
    pad_y = max((max_y - min_y) * 0.05, 0.25)
    ax.set_xlim(min_x - pad_x, max_x + pad_x)
    ax.set_ylim(min_y - pad_y, max_y + pad_y)
    ax.set_aspect("equal", adjustable="box")
    ax.set_xlabel("X (metres)")
    ax.set_ylabel("Y (metres)")
    ax.set_title(
        f"{title}\n{discipline.upper()} — {storey_name} ({elevation_m:.3f} m storey elevation)"
    )
    ax.grid(True, linewidth=0.25, alpha=0.35)
    fig.text(
        0.5, 0.015,
        (
            f"MODEL-DERIVED REVIEW VIEW — NOT A CONSTRUCTION DRAWING — SOURCE SHA-256 {source_sha256}"
            + (f" — ARCHITECTURE CONTEXT SHA-256 {background_sha256}" if background_segments and background_sha256 else "")
        ),
        ha="center", fontsize=7,
    )
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    fig.savefig(output_png, dpi=180)
    fig.savefig(output_svg)
    plt.close(fig)


def extract_views(registry: dict[str, Any], candidate_id: str, output: Path) -> dict[str, Any]:
    try:
        import ifcopenshell
        import ifcopenshell.geom
    except ImportError as exc:
        raise RuntimeError("IfcOpenShell 0.9.x is required for raw IFC geometry extraction") from exc

    candidate = next((item for item in registry.get("candidates", [])
                      if item.get("id") == candidate_id), None)
    if not candidate:
        raise ValueError(f"Candidate not found: {candidate_id}")
    project_slug = _source_project_slug(candidate)
    revision = candidate.get("source_revision")
    if not revision:
        raise ValueError(f"Candidate {candidate_id} has no immutable source revision")

    results = []
    system_views = []
    source_model_summaries = []
    architecture_segments_by_storey: dict[str, list[Any]] = {}
    architecture_sha256_by_storey: dict[str, str] = {}
    with tempfile.TemporaryDirectory(prefix="nextai-ifc-views-") as temp_dir:
        temp = Path(temp_dir)
        for source_model in candidate.get("source_models", []):
            file_name = source_model["file"]
            source_url = (
                "https://huggingface.co/datasets/ifc-bench/ifc-bench/resolve/"
                f"{urllib.parse.quote(revision, safe='')}/projects/{urllib.parse.quote(project_slug, safe='')}/"
                f"{urllib.parse.quote(file_name, safe='')}"
            )
            raw = download_source(source_url, int(source_model["bytes"]))
            source_digest = verify_expected_sha256(raw, source_model.get("sha256"), file_name)
            local_path = temp / file_name
            local_path.write_bytes(raw)
            source_discipline = source_model.get("discipline", "mep")
            geometry_discipline = "architecture" if source_discipline == "architecture" else "mep"
            if source_discipline == "architecture":
                display_discipline = "architecture"
            elif source_discipline == "combined_mep":
                display_discipline = "mep"
            else:
                display_discipline = f"mep-{source_discipline}"
            selected_storeys = candidate.get("target_storeys_by_file", {}).get(file_name)
            selected_storey_names = set(selected_storeys) if selected_storeys else None
            model = _load_model(ifcopenshell, local_path)
            from ifcopenshell.util.unit import calculate_unit_scale
            length_unit_scale = float(calculate_unit_scale(model))
            storeys, assignments = _storey_assignments(model, selected_storey_names)
            source_model_summary = {
                "file": file_name,
                "discipline": source_discipline,
                "source_sha256": source_digest,
                "ifc_schema": getattr(model, "schema", None),
                "storey_names": sorted(
                    (getattr(storey, "Name", None) or "") for storey in storeys.values()
                ),
            }
            if source_discipline != "architecture":
                source_model_summary["distribution_systems"] = _distribution_system_catalogue(model)
            source_model_summaries.append(source_model_summary)

            # Optional, explicit system STEP ids are pinned in the source registry.
            # This keeps the broad discipline views intact while adding focused
            # single-system diagnostics for sources with usable IFC group semantics.
            selected_systems = []
            for configured_id in candidate.get("system_view_ids_by_file", {}).get(file_name, []):
                selected_systems.append(_distribution_system_members(model, configured_id))

            for storey_id, storey in sorted(storeys.items(), key=lambda item: float(item[1].Elevation or 0.0)):
                products = assignments.get(storey_id, [])
                if not products:
                    continue
                view_mode_override = candidate.get("view_mode_by_file", {}).get(file_name)
                detail = _geometry_for_storey(
                    ifcopenshell, model, products, storey, geometry_discipline,
                    length_unit_scale, view_mode_override=view_mode_override,
                )
                if source_discipline == "architecture" and detail["segments"]:
                    architecture_segments_by_storey[storey.Name] = detail["segments"]
                    architecture_sha256_by_storey[storey.Name] = source_digest
                background_segments = None
                background_sha256 = None
                context_containment = None
                context_status = "NOT_REQUESTED"
                if candidate.get("architecture_context_overlay") and source_discipline != "architecture":
                    background_segments = architecture_segments_by_storey.get(storey.Name)
                    background_sha256 = architecture_sha256_by_storey.get(storey.Name)
                    if background_segments:
                        context_tolerance = float(candidate.get("context_alignment_tolerance_m", 1.0))
                        context_bounds = _segments_xy_bounds_m(background_segments)
                        context_containment = _segment_endpoint_bounds_containment(
                            detail["segments"], context_bounds, context_tolerance
                        )
                        context_status = "RENDERED_DIAGNOSTIC_OVERLAY"
                    else:
                        context_status = "ARCHITECTURE_CONTEXT_UNAVAILABLE_FOR_STOREY"
                image_stem = f"{display_discipline}-{storey.Name.strip().lower().replace(' ', '-')}"
                png_path = output / f"{image_stem}.png"
                svg_path = output / f"{image_stem}.svg"
                view_status = _view_status(detail["segments"])
                renderable = view_status == "RENDERED_REVIEW_CANDIDATE"
                if renderable:
                    _render_view(
                        png_path, svg_path,
                        title=f"IFC-Bench {candidate_id.removeprefix('ifc-bench-').replace('-', ' ').title()} — source model view candidate",
                        discipline=display_discipline,
                        storey_name=storey.Name.strip(),
                        elevation_m=_elevation_to_metres(storey.Elevation, length_unit_scale),
                        source_sha256=source_digest,
                        segments=detail["segments"],
                        labels=detail["space_labels"] if geometry_discipline == "architecture" else [],
                    )
                    if background_segments:
                        context_png_path = output / f"{image_stem}-with-architecture-context.png"
                        context_svg_path = output / f"{image_stem}-with-architecture-context.svg"
                        _render_view(
                            context_png_path, context_svg_path,
                            title=f"IFC-Bench {candidate_id.removeprefix('ifc-bench-').replace('-', ' ').title()} — {display_discipline} with architecture context",
                            discipline=display_discipline,
                            storey_name=storey.Name.strip(),
                            elevation_m=_elevation_to_metres(storey.Elevation, length_unit_scale),
                            source_sha256=source_digest,
                            segments=detail["segments"],
                            labels=[],
                            background_segments=background_segments,
                            background_sha256=background_sha256,
                        )
                    else:
                        context_png_path = None
                        context_svg_path = None
                else:
                    context_png_path = None
                    context_svg_path = None
                results.append({
                    "file": file_name,
                    "discipline": display_discipline,
                    "source_discipline": source_discipline,
                    "source_sha256": source_digest,
                    "ifc_schema": getattr(model, "schema", None),
                    "storey": storey.Name,
                    "storey_elevation_m": _elevation_to_metres(storey.Elevation, length_unit_scale),
                    "view_mode": detail["mode"],
                    "cut_plane_z_m": detail["plane_z_m"],
                    "view_png": png_path.name if renderable else None,
                    "view_svg": svg_path.name if renderable else None,
                    "view_status": view_status,
                    "context_view_png": context_png_path.name if context_png_path else None,
                    "context_view_svg": context_svg_path.name if context_svg_path else None,
                    "architecture_context_sha256": background_sha256,
                    "architecture_context_status": context_status,
                    "architecture_context_endpoint_containment_fraction": context_containment,
                    "segment_count": len(detail["segments"]),
                    "xy_bounds_m": _segments_xy_bounds_m(detail["segments"]),
                    "coordinate_frame": "IFC_WORLD_COORDINATES_SI_METRES",
                    "geometry_success_count": detail["geometry_success_count"],
                    "assigned_product_count": detail["assigned_product_count"],
                    "accepted_product_type_counts": detail["accepted_product_type_counts"],
                    "geometry_skipped_count": len(detail["geometry_skipped"]),
                    "geometry_skipped_sample": detail["geometry_skipped"][:50],
                    "room_labels": detail["space_labels"] if geometry_discipline == "architecture" else [],
                    "training_eligible": False,
                    "review_status": "PENDING_HUMAN_VISUAL_REVIEW",
                })

                for selected_system in selected_systems:
                    system = selected_system["system"]
                    system_id = selected_system["system_id"]
                    system_name = getattr(system, "Name", None) or f"System {system_id}"
                    system_object_type = getattr(system, "ObjectType", None)
                    system_products = _system_mep_products(
                        products, selected_system["member_ids"]
                    )
                    system_slug = _system_slug(system_name, system_id)
                    storey_slug = storey.Name.strip().lower().replace(" ", "-")
                    image_stem = f"mep-system-{system_id}-{system_slug}-{storey_slug}"
                    system_record = {
                        "file": file_name,
                        "discipline": display_discipline,
                        "source_discipline": source_discipline,
                        "source_sha256": source_digest,
                        "ifc_schema": getattr(model, "schema", None),
                        "system_id": system_id,
                        "system_entity_type": selected_system["system_entity_type"],
                        "system_name": system_name,
                        "system_object_type": system_object_type,
                        "system_member_count": len(selected_system["members"]),
                        "system_member_entity_type_counts": selected_system["member_entity_type_counts"],
                        "system_mep_member_count": selected_system["system_mep_member_count"],
                        "member_storey_containment_counts": selected_system["member_storey_containment_counts"],
                        "system_mep_members_with_storey_containment_count": selected_system["system_mep_members_with_storey_containment_count"],
                        "system_mep_members_without_storey_containment_count": selected_system["system_mep_members_without_storey_containment_count"],
                        "system_port_count": selected_system["system_port_count"],
                        "connected_port_pair_count": selected_system["connected_port_pair_count"],
                        "port_to_element_relation_count": selected_system["port_to_element_relation_count"],
                        "connectivity_graph_node_count": selected_system["connectivity_graph_node_count"],
                        "connectivity_graph_edge_count": selected_system["connectivity_graph_edge_count"],
                        "connectivity_graph_component_count": selected_system["connectivity_graph_component_count"],
                        "connectivity_graph_largest_component_node_count": selected_system["connectivity_graph_largest_component_node_count"],
                        "connectivity_scope": selected_system["connectivity_scope"],
                        "storey": storey.Name,
                        "storey_elevation_m": _elevation_to_metres(storey.Elevation, length_unit_scale),
                        "system_storey_mep_product_count": len(system_products),
                        "view_mode": None,
                        "segment_count": 0,
                        "xy_bounds_m": None,
                        "view_png": None,
                        "view_svg": None,
                        "context_view_png": None,
                        "context_view_svg": None,
                        "view_status": "NO_SYSTEM_MEMBERS_ON_STOREY" if not system_products else "PENDING_GEOMETRY",
                        "geometry_success_count": 0,
                        "geometry_skipped_count": 0,
                        "accepted_product_type_counts": {},
                        "coordinate_frame": "IFC_WORLD_COORDINATES_SI_METRES",
                        "training_eligible": False,
                        "review_status": "PENDING_HUMAN_VISUAL_REVIEW",
                    }
                    if system_products:
                        system_detail = _geometry_for_storey(
                            ifcopenshell, model, system_products, storey, "mep",
                            length_unit_scale,
                            view_mode_override=candidate.get("view_mode_by_file", {}).get(file_name),
                        )
                        system_record.update({
                            "view_mode": system_detail["mode"],
                            "segment_count": len(system_detail["segments"]),
                            "xy_bounds_m": _segments_xy_bounds_m(system_detail["segments"]),
                            "geometry_success_count": system_detail["geometry_success_count"],
                            "geometry_skipped_count": len(system_detail["geometry_skipped"]),
                            "geometry_skipped_sample": system_detail["geometry_skipped"][:30],
                            "accepted_product_type_counts": system_detail["accepted_product_type_counts"],
                        })
                        system_renderable = bool(system_detail["segments"])
                        system_record["view_status"] = (
                            "RENDERED_SYSTEM_REVIEW_CANDIDATE"
                            if system_renderable else "NO_RENDERABLE_SYSTEM_GEOMETRY"
                        )
                        if system_renderable:
                            system_discipline = f"mep-system-{system_id}"
                            system_png = output / f"{image_stem}.png"
                            system_svg = output / f"{image_stem}.svg"
                            _render_view(
                                system_png, system_svg,
                                title=(
                                    f"IFC system {system_name} ({system_object_type or 'type not stated'}) "
                                    f"— source system {system_id}"
                                ),
                                discipline=system_discipline,
                                storey_name=storey.Name.strip(),
                                elevation_m=_elevation_to_metres(storey.Elevation, length_unit_scale),
                                source_sha256=source_digest,
                                segments=system_detail["segments"],
                                labels=[],
                            )
                            system_record["view_png"] = system_png.name
                            system_record["view_svg"] = system_svg.name
                            if candidate.get("architecture_context_overlay") and source_discipline != "architecture":
                                system_background = architecture_segments_by_storey.get(storey.Name)
                                system_background_sha = architecture_sha256_by_storey.get(storey.Name)
                                if system_background:
                                    context_png = output / f"{image_stem}-with-architecture-context.png"
                                    context_svg = output / f"{image_stem}-with-architecture-context.svg"
                                    _render_view(
                                        context_png, context_svg,
                                        title=(
                                            f"IFC system {system_name} with architecture context "
                                            f"— source system {system_id}"
                                        ),
                                        discipline=system_discipline,
                                        storey_name=storey.Name.strip(),
                                        elevation_m=_elevation_to_metres(storey.Elevation, length_unit_scale),
                                        source_sha256=source_digest,
                                        segments=system_detail["segments"],
                                        labels=[],
                                        background_segments=system_background,
                                        background_sha256=system_background_sha,
                                    )
                                    system_record["context_view_png"] = context_png.name
                                    system_record["context_view_svg"] = context_svg.name
                                    system_record["architecture_context_sha256"] = system_background_sha
                                    system_record["architecture_context_status"] = "RENDERED_DIAGNOSTIC_OVERLAY"
                    system_views.append(system_record)

    rendered_view_count = sum(1 for view in results if view.get("view_status") == "RENDERED_REVIEW_CANDIDATE")
    nonrenderable_view_count = sum(1 for view in results if view.get("view_status") == "NO_RENDERABLE_GEOMETRY")
    report = {
        "schema_version": "nextai.phase3.ifc-view-extraction.v1",
        "candidate_id": candidate_id,
        "source_revision": revision,
        "ifcopenshell_version": ifcopenshell.version,
        "status": (
            "MODEL_DERIVED_VIEWS_GENERATED_REVIEW_REQUIRED"
            if nonrenderable_view_count == 0
            else "PARTIAL_MODEL_DERIVED_VIEWS_WITH_NONRENDERABLE_STOREYS"
        ),
        "rendered_view_count": rendered_view_count,
        "nonrenderable_view_count": nonrenderable_view_count,
        "source_models": source_model_summaries,
        "views": results,
        "system_views": system_views,
        "system_view_count": len(system_views),
        "rendered_system_view_count": sum(
            1 for view in system_views if view.get("view_status") == "RENDERED_SYSTEM_REVIEW_CANDIDATE"
        ),
        "positive_training_eligible": False,
        "not_proven": [
            "The generated views are projections of model geometry and are not the source author's original 2D drawing sheets.",
            "A view's geometric projection does not establish engineering correctness, connected-system function or code compliance.",
            "No user visual approval, independent native reconstruction or action-plan human review has occurred.",
        ],
    }
    output.mkdir(parents=True, exist_ok=True)
    (output / "view-extraction-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--candidate-id", required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    registry = json.loads(args.registry.read_text(encoding="utf-8"))
    result = extract_views(registry, args.candidate_id, args.output_dir)
    print(json.dumps({
        "candidate_id": result["candidate_id"],
        "ifcopenshell_version": result["ifcopenshell_version"],
        "view_count": len(result["views"]),
        "system_view_count": len(result.get("system_views", [])),
        "rendered_system_view_count": result.get("rendered_system_view_count", 0),
        "system_views": [
            {
                "file": view["file"],
                "system_id": view["system_id"],
                "system_name": view["system_name"],
                "storey": view["storey"],
                "status": view["view_status"],
                "segments": view["segment_count"],
                "png": view["view_png"],
                "context_view_png": view.get("context_view_png"),
            }
            for view in result.get("system_views", [])
        ],
        "views": [
            {
                "discipline": view["discipline"],
                "storey": view["storey"],
                "view_mode": view["view_mode"],
                "segments": view["segment_count"],
                "geometry_success_count": view["geometry_success_count"],
                "geometry_skipped_count": view["geometry_skipped_count"],
                "png": view["view_png"],
                "svg": view["view_svg"],
                "view_status": view["view_status"],
                "context_view_png": view.get("context_view_png"),
                "architecture_context_status": view.get("architecture_context_status"),
                "architecture_context_endpoint_containment_fraction": view.get("architecture_context_endpoint_containment_fraction"),
            }
            for view in result["views"]
        ],
        "positive_training_eligible": False,
        "output_dir": str(args.output_dir),
    }, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
