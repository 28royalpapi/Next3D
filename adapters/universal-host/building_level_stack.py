"""Host-neutral vertical coordination for independently shaped building storeys.

This module separates plot extents, floor-plate footprints, finished-floor datums,
clear room heights, slabs, service zones and open-to-below voids. It does not
perform structural design or assert code compliance.
"""
from __future__ import annotations

from math import isfinite
from typing import Any, Mapping


class BuildingLevelError(ValueError):
    pass


def _number(value: Any, label: str, *, minimum: float = 0.0) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError) as exc:
        raise BuildingLevelError(f"{label} must be numeric.") from exc
    if not isfinite(result) or result < minimum:
        raise BuildingLevelError(f"{label} must be finite and at least {minimum:g} mm.")
    return result


def assemble_level_stack(
    *,
    plot: Mapping[str, Any],
    levels: list[Mapping[str, Any]],
    voids: list[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Validate and coordinate one independently positioned plate per level.

    Each level provides level_id, level_name, floor_plate{x_mm,y_mm,width_mm,depth_mm},
    floor_to_floor_height_mm, clear_ceiling_height_mm, slab_thickness_mm and
    optional ceiling_service_zone_mm. floor_to_floor_height_mm is the rise from
    this level's finished floor to the next level's finished floor (or roof datum
    for the top level). A double-height room is represented by a void on the
    level above; its volume is not counted as a normal room on that upper level.
    """
    if not isinstance(levels, list) or not levels or len(levels) > 100:
        raise BuildingLevelError("Provide between 1 and 100 building levels.")
    plot_w = _number(plot.get("width_mm"), "Plot width", minimum=1)
    plot_d = _number(plot.get("depth_mm"), "Plot depth", minimum=1)
    seen: set[str] = set()
    coordinated: list[dict[str, Any]] = []
    z_datum = 0.0

    for index, source in enumerate(levels):
        if not isinstance(source, Mapping):
            raise BuildingLevelError(f"Level {index + 1} must be an object.")
        level_id = str(source.get("level_id", "")).strip()
        if not level_id or level_id in seen:
            raise BuildingLevelError("Every level requires a unique, non-empty level_id.")
        seen.add(level_id)
        plate = source.get("floor_plate")
        if not isinstance(plate, Mapping):
            raise BuildingLevelError(f"Level '{level_id}' requires its own floor_plate.")
        x = _number(plate.get("x_mm", 0), f"{level_id} plate X")
        y = _number(plate.get("y_mm", 0), f"{level_id} plate Y")
        width = _number(plate.get("width_mm"), f"{level_id} plate width", minimum=1)
        depth = _number(plate.get("depth_mm"), f"{level_id} plate depth", minimum=1)
        if x + width > plot_w + 1e-6 or y + depth > plot_d + 1e-6:
            raise BuildingLevelError(f"Level '{level_id}' floor plate extends beyond the plot boundary.")

        f2f = _number(source.get("floor_to_floor_height_mm"), f"{level_id} floor-to-floor height", minimum=2000)
        clear = _number(source.get("clear_ceiling_height_mm"), f"{level_id} clear ceiling height", minimum=1800)
        slab = _number(source.get("slab_thickness_mm"), f"{level_id} slab thickness")
        service = _number(source.get("ceiling_service_zone_mm", 0), f"{level_id} ceiling service zone")
        if clear + slab + service > f2f + 1e-6:
            raise BuildingLevelError(
                f"Level '{level_id}' clear height + slab + service zone exceeds its floor-to-floor height."
            )
        coordinated.append({
            "level_id": level_id,
            "level_name": str(source.get("level_name") or level_id),
            "sequence": index,
            "finished_floor_elevation_mm": round(z_datum, 3),
            "floor_to_floor_height_mm": f2f,
            "clear_ceiling_height_mm": clear,
            "slab_thickness_mm": slab,
            "ceiling_service_zone_mm": service,
            "floor_plate": {
                "x_mm": x, "y_mm": y,
                "width_mm": width, "depth_mm": depth,
            },
            "plate_area_m2": round(width * depth / 1_000_000, 3),
        })
        z_datum += f2f

    level_ids = {level["level_id"] for level in coordinated}
    normalized_voids: list[dict[str, Any]] = []
    for item in voids or []:
        if not isinstance(item, Mapping):
            raise BuildingLevelError("Each open-to-below void must be an object.")
        void_id = str(item.get("id", "")).strip()
        upper_level_id = str(item.get("upper_level_id", "")).strip()
        source_level_id = str(item.get("source_level_id", "")).strip()
        if not void_id or any(v["id"] == void_id for v in normalized_voids):
            raise BuildingLevelError("Every void requires a unique, non-empty id.")
        if upper_level_id not in level_ids or source_level_id not in level_ids:
            raise BuildingLevelError(f"Void '{void_id}' must reference existing source and upper levels.")
        if coordinated.index(next(v for v in coordinated if v["level_id"] == upper_level_id)) <= coordinated.index(next(v for v in coordinated if v["level_id"] == source_level_id)):
            raise BuildingLevelError(f"Void '{void_id}' must open from a lower level into a higher level.")
        rect = item.get("rect")
        if not isinstance(rect, Mapping):
            raise BuildingLevelError(f"Void '{void_id}' requires a rectangle.")
        x = _number(rect.get("x_mm"), f"{void_id} X")
        y = _number(rect.get("y_mm"), f"{void_id} Y")
        width = _number(rect.get("width_mm"), f"{void_id} width", minimum=1)
        depth = _number(rect.get("depth_mm"), f"{void_id} depth", minimum=1)
        upper_plate = next(v["floor_plate"] for v in coordinated if v["level_id"] == upper_level_id)
        if (x < upper_plate["x_mm"] - 1e-6 or y < upper_plate["y_mm"] - 1e-6 or
            x + width > upper_plate["x_mm"] + upper_plate["width_mm"] + 1e-6 or
            y + depth > upper_plate["y_mm"] + upper_plate["depth_mm"] + 1e-6):
            raise BuildingLevelError(f"Void '{void_id}' must lie within the upper level's floor plate.")
        normalized_voids.append({
            "id": void_id, "source_level_id": source_level_id,
            "upper_level_id": upper_level_id,
            "kind": "open_to_below",
            "rect": {"x_mm": x, "y_mm": y, "width_mm": width, "depth_mm": depth},
        })

    return {
        "schema_version": "1.0.0",
        "units": "mm",
        "plot": {"width_mm": plot_w, "depth_mm": plot_d},
        "levels": coordinated,
        "voids": normalized_voids,
        "total_height_to_top_level_datum_mm": round(z_datum, 3),
        "approval_required": True,
        "structural_design_included": False,
    }
