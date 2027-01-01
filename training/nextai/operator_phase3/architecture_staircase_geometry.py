"""Shared source selection for staircase-area rendering and semantic masks."""
from __future__ import annotations

from typing import Any

from shapely import wkt


def staircase_area_sources(
    semantic: dict[str, Any],
) -> list[tuple[dict[str, Any], str, Any]]:
    """Return unique, validated staircase-area geometries and their source kind.

    Explicit stair_areas are preferred. Room polygons whose source label is
    stairs or staircase are included when they describe a distinct area.
    Topologically equal geometries are emitted once, so the renderer and mask
    builder use exactly the same geometry set.
    """
    candidates: list[tuple[dict[str, Any], str]] = []
    explicit = semantic.get("stair_areas", []) or []
    rooms = semantic.get("rooms", []) or []
    if not isinstance(explicit, list) or not isinstance(rooms, list):
        raise ValueError("Staircase geometry sources must be lists.")

    candidates.extend((item, "explicit_stair_area") for item in explicit)
    candidates.extend(
        (item, "room_label_staircase")
        for item in rooms
        if str(item.get("room_label") or item.get("source_entity_subtype") or "")
        .strip()
        .casefold()
        in {"stairs", "staircase"}
    )

    unique: list[tuple[dict[str, Any], str, Any]] = []
    seen_geometries: list[Any] = []
    for entity, source_kind in candidates:
        if not isinstance(entity, dict) or not entity.get("source_wkt"):
            raise ValueError(f"Missing staircase source WKT for {source_kind}.")
        try:
            geometry = wkt.loads(str(entity["source_wkt"]))
        except Exception as exc:
            raise ValueError(f"Invalid staircase source WKT for {source_kind}.") from exc
        if geometry.is_empty or not geometry.is_valid:
            raise ValueError(f"Empty or invalid staircase geometry for {source_kind}.")
        if any(geometry.equals(existing) for existing in seen_geometries):
            continue
        seen_geometries.append(geometry)
        unique.append((entity, source_kind, geometry))
    return unique
