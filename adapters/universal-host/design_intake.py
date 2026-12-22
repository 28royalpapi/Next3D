"""Structured, conditional interview state for architectural/CAD/BIM design briefs.

The LLM extracts the user's answers and handles natural-language conversation.
These deterministic rules decide which information is still missing and prevent
a design from being called complete before a usable brief exists.
"""
from __future__ import annotations

from copy import deepcopy
import math
import re
from typing import Any, Mapping

from staircase_design import generate_staircase_options


ALLOWED_BRIEF_FIELDS = {
    "schema_version", "building_type", "building_form", "storeys", "space_program_mode",
    "residential_unit_count", "residential_unit_mix", "residential_unit_arrangement",
    "room_area_mode", "room_area_targets_m2",
    "commercial_office_count", "commercial_office_size_mode",
    "commercial_office_sizes_m2", "additional_spaces",
    "scale_mode", "plot_dimensions_mm", "site_dimensions_mm", "plot_area_m2", "plot_aspect_ratio", "plot_area_shape_approved", "plot_dimensions_status",
    "vertical_circulation", "roof_type", "services_requested",
    "jurisdiction", "road_edge", "north_rotation_degrees", "upper_floor_strategy", "floor_to_floor_height_mm",
    "level_vertical_dimensions", "level_floor_plates",
    "preferred_layout", "room_program", "floor_layout_mode", "grid_definition", "grid_room_allocations", "upper_floor_envelope_mm", "upper_floor_voids", "floor_to_ceiling_openings", "upper_floor_floor_plate_mm", "upper_floor_voids_confirmed", "floor_to_ceiling_openings_confirmed",
    "door_count", "window_count", "level_opening_counts", "opening_placement_mode", "opening_schedule",
    "building_floor_plate", "area_reserves_m2", "area_reallocation_proposals",
    "level_room_programs", "level_grid_layouts",
}

OPTIONAL_PROMPTS = {
    "road_edge": "Which side of the plot faces the access road: north, south, east or west?",
    "north_rotation_degrees": "What is north's rotation relative to the drawing's positive Y axis, in degrees?",
    "preferred_layout": "Do you prefer an open-plan arrangement or separate rooms?",
}


def _missing(value: Any) -> bool:
    return value is None or value == "" or value == []


def _valid_dimensions(value: Any) -> bool:
    if not isinstance(value, Mapping):
        return False
    try:
        width = float(value.get("width_mm", 0))
        depth = float(value.get("depth_mm", 0))
    except (TypeError, ValueError):
        return False
    return width > 0 and depth > 0


def _unit_mix_valid(brief: Mapping[str, Any]) -> bool:
    """Validate the core room counts for every dwelling type."""
    mix = brief.get("residential_unit_mix")
    count = brief.get("residential_unit_count")
    if not isinstance(mix, list) or not mix or not isinstance(count, int):
        return False
    total = 0
    for item in mix:
        if not isinstance(item, Mapping):
            return False
        try:
            quantity = int(item["quantity"])
            bedrooms = int(item["bedrooms"])
            bathrooms = int(item["bathrooms"])
            toilets = int(item["separate_toilets"])
        except (KeyError, TypeError, ValueError):
            return False
        if quantity < 1 or min(bedrooms, bathrooms, toilets) < 0:
            return False
        total += quantity
    return total == count


def _bedroom_labels(item: Mapping[str, Any]) -> list[str]:
    bedrooms = int(item.get("bedrooms", 0))
    masters = int(item.get("master_bedrooms", 0))
    labels = [f"Master Bedroom {index + 1}" for index in range(masters)]
    labels.extend(f"Bedroom {index + 1}" for index in range(masters, bedrooms))
    return labels


def _unit_room_breakdown_valid(brief: Mapping[str, Any]) -> bool:
    """Require named bedroom/en-suite relationships, not just an ensuite count."""
    mix = brief.get("residential_unit_mix")
    if not isinstance(mix, list) or not mix:
        return False
    for item in mix:
        if not isinstance(item, Mapping):
            return False
        try:
            bedrooms = int(item["bedrooms"])
            bathrooms = int(item["bathrooms"])
            masters = int(item["master_bedrooms"])
            ensuites = int(item["ensuite_bathrooms"])
            living_areas = int(item["living_areas"])
            kitchens = int(item["kitchens"])
        except (KeyError, TypeError, ValueError):
            return False
        if not (0 <= masters <= bedrooms and 0 <= ensuites <= bathrooms):
            return False
        if living_areas < 1 or kitchens < 1:
            return False
        ensuite_bedrooms = item.get("ensuite_bedrooms")
        if ensuites == 0:
            if ensuite_bedrooms not in (None, []):
                return False
        else:
            if not isinstance(ensuite_bedrooms, list) or len(ensuite_bedrooms) != ensuites:
                return False
            labels = {label.casefold() for label in _bedroom_labels(item)}
            selected = [str(value).strip().casefold() for value in ensuite_bedrooms]
            if any(value not in labels for value in selected) or len(set(selected)) != len(selected):
                return False
    return True


_RESIDENTIAL_ARRANGEMENTS = {
    "side_by_side", "front_and_rear", "mirrored_central_circulation",
    "courtyard", "user_defined",
}


def _unit_arrangement_valid(brief: Mapping[str, Any]) -> bool:
    arrangement = brief.get("residential_unit_arrangement")
    if not isinstance(arrangement, Mapping):
        return False
    pattern = str(arrangement.get("pattern", "")).strip().casefold()
    description = str(arrangement.get("description", "")).strip()
    if pattern not in _RESIDENTIAL_ARRANGEMENTS:
        return False
    if pattern == "user_defined" and len(description) < 8:
        return False
    if pattern == "front_and_rear" and not description:
        return False
    return True


def _residential_questions(brief: Mapping[str, Any]) -> dict[str, str] | None:
    if _missing(brief.get("residential_unit_count")):
        return {"field": "residential_unit_count",
                "question": "How many separate homes or apartments should this floor contain?"}
    if not _unit_mix_valid(brief):
        return {"field": "residential_unit_mix",
                "question": (
                    "Describe the mix of those homes. For each type, tell me how many units, "
                    "bedrooms per unit, bathrooms per unit and separate guest toilets per unit. "
                    "For example: two 2-bedroom apartments, each with 2 bathrooms and 1 separate WC."
                )}
    return None


def _custom_room_program_valid(brief: Mapping[str, Any]) -> bool:
    """Accept a variable user-authored named-space schedule, not a bedroom template."""
    spaces = brief.get("room_program")
    if not isinstance(spaces, list) or not 1 <= len(spaces) <= 500:
        return False
    names: set[str] = set()
    for item in spaces:
        name = str(item.get("name", "") if isinstance(item, Mapping) else item).strip()
        if not name or len(name) > 100 or name.casefold() in names:
            return False
        names.add(name.casefold())
        if isinstance(item, Mapping):
            kind = str(item.get("space_type", "room")).strip()
            if not kind or len(kind) > 40:
                return False
            for key in ("target_area_m2", "min_area_m2", "max_area_m2"):
                if item.get(key) is not None:
                    try:
                        number = float(item[key])
                    except (TypeError, ValueError):
                        return False
                    if not math.isfinite(number) or number <= 0:
                        return False
            if item.get("is_entry") is not None and not isinstance(item["is_entry"], bool):
                return False
    return True


def _custom_room_names(brief: Mapping[str, Any]) -> list[str]:
    spaces = brief.get("room_program", [])
    result = []
    for item in spaces if isinstance(spaces, list) else []:
        name = str(item.get("name", "") if isinstance(item, Mapping) else item).strip()
        if name:
            result.append(name)
    return result


def _valid_custom_grid_allocations(brief: Mapping[str, Any]) -> bool:
    """Validate complete grid allocations against the actual named room schedule.

    Allocation identifiers may be stable room IDs or exact room names. Axis
    references, footprint bounds, requested areas and explicit adjacency are
    checked before the designer is allowed to generate a plan.
    """
    allocations = brief.get("grid_room_allocations")
    if not isinstance(allocations, list) or not allocations:
        return False
    try:
        schedule = expected_room_schedule(brief)
    except (KeyError, TypeError, ValueError):
        return False
    if not schedule or len(allocations) != len(schedule):
        return False

    site = brief.get("site_dimensions_mm")
    if not isinstance(site, Mapping):
        return False
    try:
        width, depth = float(site["width_mm"]), float(site["depth_mm"])
    except (KeyError, TypeError, ValueError):
        return False
    if not all(math.isfinite(v) and v > 0 for v in (width, depth)):
        return False

    grid = brief.get("grid_definition")
    if not isinstance(grid, Mapping):
        return False
    axis_maps: dict[str, dict[str, float]] = {}
    for key, limit in (("x_axes", width), ("y_axes", depth)):
        axes = grid.get(key)
        if not isinstance(axes, list) or len(axes) < 2:
            return False
        mapping: dict[str, float] = {}
        coordinates: list[float] = []
        for axis in axes:
            if not isinstance(axis, Mapping):
                return False
            axis_id = str(axis.get("id", "")).strip()
            try:
                coordinate = float(axis["coordinate_mm"])
            except (KeyError, TypeError, ValueError):
                return False
            if (not axis_id or axis_id in mapping or not math.isfinite(coordinate)
                    or coordinate < 0 or coordinate > limit):
                return False
            mapping[axis_id] = coordinate
            coordinates.append(coordinate)
        if any(b <= a for a, b in zip(coordinates, coordinates[1:])):
            return False
        axis_maps[key] = mapping

    aliases: dict[str, str] = {}
    for index, item in enumerate(schedule):
        name = str(item.get("name", "")).strip()
        room_id = str(item.get("id", f"room-{index + 1}")).strip()
        if not name or not room_id:
            return False
        for alias in (name, room_id):
            folded = alias.casefold()
            if folded in aliases and aliases[folded] != room_id:
                return False
            aliases[folded] = room_id

    by_id: dict[str, dict[str, Any]] = {}
    for item in allocations:
        if not isinstance(item, Mapping):
            return False
        raw_id = str(item.get("room_id", item.get("room_name", item.get("name", "")))).strip()
        canonical = aliases.get(raw_id.casefold())
        if canonical is None or canonical in by_id:
            return False
        try:
            xs, xe = str(item["x_start"]).strip(), str(item["x_end"]).strip()
            ys, ye = str(item["y_start"]).strip(), str(item["y_end"]).strip()
            x1, x2 = axis_maps["x_axes"][xs], axis_maps["x_axes"][xe]
            y1, y2 = axis_maps["y_axes"][ys], axis_maps["y_axes"][ye]
        except (KeyError, TypeError):
            return False
        if x2 <= x1 or y2 <= y1:
            return False
        area = (x2 - x1) * (y2 - y1) / 1_000_000.0
        scheduled_room = next(
            (room for index, room in enumerate(schedule)
             if str(room.get("id", f"room-{index + 1}")).strip() == canonical),
            {},
        )
        for key in ("min_area_m2", "max_area_m2"):
            raw_bound = item.get(key, scheduled_room.get(key))
            if raw_bound is not None:
                try:
                    bound = float(raw_bound)
                except (TypeError, ValueError):
                    return False
                if not math.isfinite(bound) or bound <= 0:
                    return False
                if key == "min_area_m2" and area + 1e-6 < bound:
                    return False
                if key == "max_area_m2" and area - 1e-6 > bound:
                    return False
        target_raw = item.get("target_area_m2", scheduled_room.get("target_area_m2"))
        if target_raw is not None:
            try:
                target = float(target_raw)
            except (TypeError, ValueError):
                return False
            if not math.isfinite(target) or target <= 0:
                return False
            # Grid modules are discrete; a target area is accepted within 5%
            # or 0.25 m², whichever tolerance is larger.
            if abs(area - target) > max(0.25, target * 0.05):
                return False
        adjacent = item.get("adjacent_to", [])
        if not isinstance(adjacent, list):
            return False
        targets: list[str] = []
        for target in adjacent:
            target_id = aliases.get(str(target).strip().casefold())
            if target_id is None or target_id == canonical or target_id in targets:
                return False
            targets.append(target_id)
        by_id[canonical] = {
            "x": x1, "y": y1, "width": x2 - x1, "depth": y2 - y1,
            "adjacent": targets,
        }

    if set(by_id) != {str(item.get("id", f"room-{i + 1}")).strip()
                      for i, item in enumerate(schedule)}:
        return False

    # Room boxes partition the floor area. Reject every positive-area
    # intersection, even if neither room has declared adjacency.
    room_ids = list(by_id)
    for index, room_id in enumerate(room_ids):
        a = by_id[room_id]
        for other_id in room_ids[index + 1:]:
            b = by_id[other_id]
            overlap_x = min(a["x"] + a["width"], b["x"] + b["width"]) - max(a["x"], b["x"])
            overlap_y = min(a["y"] + a["depth"], b["y"] + b["depth"]) - max(a["y"], b["y"])
            if overlap_x > 1.0 and overlap_y > 1.0:
                return False

    # Every explicitly requested adjacency must have a real shared wall of
    # at least 900 mm. A name-only adjacency promise is not sufficient.
    for room_id, rect in by_id.items():
        a = rect
        for target_id in rect["adjacent"]:
            b = by_id[target_id]
            overlap_x = min(a["x"] + a["width"], b["x"] + b["width"]) - max(a["x"], b["x"])
            overlap_y = min(a["y"] + a["depth"], b["y"] + b["depth"]) - max(a["y"], b["y"])
            vertical_gap = min(abs(a["x"] + a["width"] - b["x"]), abs(b["x"] + b["width"] - a["x"]))
            horizontal_gap = min(abs(a["y"] + a["depth"] - b["y"]), abs(b["y"] + b["depth"] - a["y"]))
            if not ((vertical_gap <= 1.0 and overlap_y >= 900.0) or
                    (horizontal_gap <= 1.0 and overlap_x >= 900.0)):
                return False
    return True


def _valid_grid_room_allocations(brief: Mapping[str, Any]) -> bool:
    """Validate grid allocations for either guided or custom room schedules."""
    return _valid_custom_grid_allocations(brief)


def _commercial_questions(brief: Mapping[str, Any]) -> dict[str, str] | None:
    count = brief.get("commercial_office_count")
    if _missing(count) or not isinstance(count, int) or count < 1:
        return {"field": "commercial_office_count",
                "question": "How many offices should the commercial floor contain?"}
    mode = str(brief.get("commercial_office_size_mode", "")).casefold()
    if mode not in {"equal", "individual"}:
        return {"field": "commercial_office_size_mode",
                "question": "Should all offices be the same size, or should each office have its own specified size?"}
    if mode == "individual":
        sizes = brief.get("commercial_office_sizes_m2")
        if not isinstance(sizes, list) or len(sizes) != count:
            return {"field": "commercial_office_sizes_m2",
                    "question": f"Give the area in square metres for each of the {count} offices, in order."}
        try:
            if any(float(size) <= 0 for size in sizes):
                raise ValueError
        except (TypeError, ValueError):
            return {"field": "commercial_office_sizes_m2",
                    "question": "Each office size must be a positive area in square metres. Please list the sizes again."}
    return None



def _valid_level_vertical_dimensions(brief: Mapping[str, Any]) -> bool:
    """Require separate floor-to-floor, clear-height, slab and service-zone values."""
    try:
        storeys = int(brief.get("storeys", 1))
    except (TypeError, ValueError):
        return False
    levels = brief.get("level_vertical_dimensions")
    if not isinstance(levels, list) or len(levels) != storeys:
        return False
    seen: set[str] = set()
    for index, level in enumerate(levels):
        if not isinstance(level, Mapping):
            return False
        level_id = str(level.get("level_id", f"level-{index + 1}")).strip()
        if not level_id or level_id in seen:
            return False
        seen.add(level_id)
        try:
            floor_to_floor = float(level["floor_to_floor_height_mm"])
            clear_height = float(level["clear_ceiling_height_mm"])
            slab = float(level["slab_thickness_mm"])
            service_zone = float(level.get("ceiling_service_zone_mm", 0))
        except (KeyError, TypeError, ValueError):
            return False
        values = (floor_to_floor, clear_height, slab, service_zone)
        if any(not math.isfinite(value) for value in values):
            return False
        if floor_to_floor < 2000 or clear_height < 1800 or slab < 0 or service_zone < 0:
            return False
        if clear_height + slab + service_zone > floor_to_floor + 1e-6:
            return False
    first_floor_to_floor = float(levels[0]["floor_to_floor_height_mm"])
    existing = brief.get("floor_to_floor_height_mm")
    if existing is not None:
        try:
            if abs(float(existing) - first_floor_to_floor) > 1.0:
                return False
        except (TypeError, ValueError):
            return False
    return True


def _valid_single_floor_plate(brief: Mapping[str, Any]) -> bool:
    """Check a bungalow footprint's position within its separately measured plot."""
    plot = brief.get("plot_dimensions_mm")
    footprint = brief.get("site_dimensions_mm")
    plate = brief.get("building_floor_plate")
    if not all(isinstance(item, Mapping) for item in (plot, footprint, plate)):
        return False
    try:
        plot_width, plot_depth = float(plot["width_mm"]), float(plot["depth_mm"])
        width, depth = float(footprint["width_mm"]), float(footprint["depth_mm"])
        x, y = float(plate["x_mm"]), float(plate["y_mm"])
        plate_width = float(plate["width_mm"])
        plate_depth = float(plate["depth_mm"])
    except (KeyError, TypeError, ValueError):
        return False
    values = (plot_width, plot_depth, width, depth, x, y, plate_width, plate_depth)
    if not all(math.isfinite(value) for value in values):
        return False
    if min(plot_width, plot_depth, width, depth, plate_width, plate_depth) <= 0 or min(x, y) < 0:
        return False
    if abs(width - plate_width) > 1.0 or abs(depth - plate_depth) > 1.0:
        return False
    return x + width <= plot_width + 1.0 and y + depth <= plot_depth + 1.0


def _valid_level_floor_plates(brief: Mapping[str, Any]) -> bool:
    """Validate one independently positioned floor plate per storey."""
    try:
        storeys = int(brief.get("storeys", 1))
        site = brief.get("site_dimensions_mm")
        site_width = float(site["width_mm"])
        site_depth = float(site["depth_mm"])
    except (TypeError, ValueError, KeyError):
        return False
    plates = brief.get("level_floor_plates")
    if not isinstance(plates, list) or len(plates) != storeys:
        return False
    seen: set[str] = set()
    for index, plate in enumerate(plates):
        if not isinstance(plate, Mapping):
            return False
        level_id = str(plate.get("level_id", f"level-{index + 1}")).strip()
        if not level_id or level_id in seen:
            return False
        seen.add(level_id)
        try:
            x = float(plate.get("x_mm", 0))
            y = float(plate.get("y_mm", 0))
            width = float(plate["width_mm"])
            depth = float(plate["depth_mm"])
        except (KeyError, TypeError, ValueError):
            return False
        if any(not math.isfinite(value) for value in (x, y, width, depth)):
            return False
        if x < 0 or y < 0 or width <= 0 or depth <= 0:
            return False
        if x + width > site_width + 1e-6 or y + depth > site_depth + 1e-6:
            return False
    return True


def _provisional_plot_dimensions(brief: Mapping[str, Any]) -> dict[str, Any] | None:
    """Infer a proposed rectangle from land area only, after explicit shape approval."""
    if brief.get("plot_area_shape_approved") is not True:
        return None
    try:
        area = float(brief["plot_area_m2"])
        ratio = float(brief.get("plot_aspect_ratio", 1.0))
    except (KeyError, TypeError, ValueError):
        return None
    if not math.isfinite(area) or area <= 0 or not math.isfinite(ratio) or not 0.1 <= ratio <= 10:
        return None
    width_mm = math.sqrt(area * ratio) * 1000.0
    depth_mm = math.sqrt(area / ratio) * 1000.0
    if width_mm < 1500 or depth_mm < 1500 or width_mm > 100000 or depth_mm > 100000:
        return None
    return {
        "width_mm": round(width_mm, 3),
        "depth_mm": round(depth_mm, 3),
        "dimension_status": "proposed_from_area",
    }


_BRIEF_LIST_KEYS = {
    "room_program": ("id", None),
    "grid_room_allocations": ("room_id", None),
    "level_floor_plates": ("level_id", None),
    "level_vertical_dimensions": ("level_id", None),
    "level_room_programs": ("level_id", {"spaces": ("id", None)}),
    "level_grid_layouts": ("level_id", {
        "grid_definition": ("__mapping__", {
            "x_axes": ("id", None),
            "y_axes": ("id", None),
        }),
        "grid_room_allocations": ("room_id", None),
    }),
    "level_opening_counts": ("level_id", None),
    "opening_schedule": ("id", None),
}


def _merge_mapping(
    current: Mapping[str, Any],
    update: Mapping[str, Any],
    nested: Any = None,
) -> dict[str, Any]:
    result = deepcopy(dict(current))
    nested_rules = nested if isinstance(nested, Mapping) else {}
    for key, value in update.items():
        if value is None:
            continue
        rule = nested_rules.get(key)
        if rule:
            child_key, child_rules = rule
            if child_key == "__mapping__" and isinstance(value, Mapping):
                existing_child = result.get(key)
                if isinstance(existing_child, Mapping):
                    result[key] = _merge_mapping(existing_child, value, child_rules)
                else:
                    result[key] = deepcopy(dict(value))
            elif isinstance(value, list):
                result[key] = _merge_keyed_records(result.get(key, []), value, child_key, child_rules)
            elif isinstance(value, Mapping) and isinstance(result.get(key), Mapping):
                result[key] = _merge_mapping(result[key], value, child_rules)
            else:
                result[key] = deepcopy(value)
        elif isinstance(value, Mapping) and isinstance(result.get(key), Mapping):
            result[key] = _merge_mapping(result[key], value)
        else:
            result[key] = deepcopy(value)
    return result


def _merge_keyed_records(
    current: Any,
    updates: Any,
    key_name: str,
    nested: Any = None,
) -> list[dict[str, Any]]:
    """Merge partial model edits by stable IDs while retaining untouched rooms/levels."""
    existing = [deepcopy(dict(item)) for item in current if isinstance(item, Mapping)] if isinstance(current, list) else []
    incoming = [item for item in updates if isinstance(item, Mapping)] if isinstance(updates, list) else []
    positions: dict[str, int] = {}
    for index, item in enumerate(existing):
        key = str(item.get(key_name, "")).strip()
        if key:
            positions[key] = index

    for item in incoming:
        key = str(item.get(key_name, "")).strip()
        if not key:
            # Do not merge anonymous changes into a random existing room.
            # Preserve them as a new record; the validator will reject a
            # duplicate/missing ID before a native operation can be approved.
            existing.append(deepcopy(dict(item)))
            continue
        if key in positions:
            index = positions[key]
            existing[index] = _merge_mapping(existing[index], item, nested)
        else:
            positions[key] = len(existing)
            existing.append(deepcopy(dict(item)))
    return existing


def _merge_brief_value(key: str, current: Any, update: Any) -> Any:
    if isinstance(update, Mapping):
        if isinstance(current, Mapping):
            return _merge_mapping(current, update)
        return deepcopy(dict(update))
    if isinstance(update, list):
        rule = _BRIEF_LIST_KEYS.get(key)
        if rule:
            item_key, nested = rule
            return _merge_keyed_records(current, update, item_key, nested)
    return deepcopy(update)


def merge_confirmed_answers(
    current: Mapping[str, Any] | None,
    updates: Mapping[str, Any],
) -> dict[str, Any]:
    """Merge model-extracted answers without discarding confirmed user input."""
    result = deepcopy(dict(current or {}))
    for key, value in updates.items():
        if key in ALLOWED_BRIEF_FIELDS and value is not None:
            result[key] = _merge_brief_value(key, result.get(key), value)
    if not _valid_dimensions(result.get("plot_dimensions_mm")):
        provisional = _provisional_plot_dimensions(result)
        if provisional is not None:
            result["plot_dimensions_mm"] = {
                "width_mm": provisional["width_mm"],
                "depth_mm": provisional["depth_mm"],
            }
            result["plot_dimensions_status"] = "proposed_from_area"
    elif result.get("plot_dimensions_status") is None:
        result["plot_dimensions_status"] = "confirmed"
    return result


def _valid_level_room_programs(brief: Mapping[str, Any]) -> bool:
    try:
        storeys = int(brief.get("storeys", 1))
    except (TypeError, ValueError):
        return False
    levels = brief.get("level_room_programs")
    if not isinstance(levels, list) or len(levels) != storeys:
        return False
    ids = {
        str(item.get("level_id", "")).strip()
        for item in brief.get("level_floor_plates", [])
        if isinstance(item, Mapping)
    }
    seen_levels: set[str] = set()
    for level in levels:
        if not isinstance(level, Mapping):
            return False
        level_id = str(level.get("level_id", "")).strip()
        spaces = level.get("spaces")
        if not level_id or level_id in seen_levels or (ids and level_id not in ids):
            return False
        if not isinstance(spaces, list) or not 1 <= len(spaces) <= 500:
            return False
        seen_levels.add(level_id)
        names: set[str] = set()
        room_ids: set[str] = set()
        for index, space in enumerate(spaces):
            if not isinstance(space, Mapping):
                return False
            name = str(space.get("name", "")).strip()
            room_id = str(space.get("id", f"{level_id}-space-{index+1}")).strip()
            if not name or name.casefold() in names or not room_id or room_id in room_ids:
                return False
            names.add(name.casefold())
            room_ids.add(room_id)
            for key in ("target_area_m2", "min_area_m2", "max_area_m2"):
                if space.get(key) is not None:
                    try:
                        area = float(space[key])
                    except (TypeError, ValueError):
                        return False
                    if not math.isfinite(area) or area <= 0:
                        return False
        if ids and seen_levels != ids and len(seen_levels) == storeys:
            return False
    return len(seen_levels) == storeys and (not ids or seen_levels == ids)


def _valid_level_grid_layouts(brief: Mapping[str, Any]) -> bool:
    """Validate a separate local grid and non-overlapping room boxes for every storey."""
    try:
        storeys = int(brief.get("storeys", 1))
    except (TypeError, ValueError):
        return False
    if storeys <= 1:
        return True
    plates = brief.get("level_floor_plates")
    programs = brief.get("level_room_programs")
    layouts = brief.get("level_grid_layouts")
    if not all(isinstance(value, list) and len(value) == storeys
               for value in (plates, programs, layouts)):
        return False

    plate_by_id = {}
    for plate in plates:
        if not isinstance(plate, Mapping):
            return False
        level_id = str(plate.get("level_id", "")).strip()
        if not level_id or level_id in plate_by_id:
            return False
        plate_by_id[level_id] = plate

    program_by_id = {}
    for program in programs:
        if not isinstance(program, Mapping):
            return False
        level_id = str(program.get("level_id", "")).strip()
        if not level_id or level_id in program_by_id or not isinstance(program.get("spaces"), list):
            return False
        program_by_id[level_id] = program
    if set(plate_by_id) != set(program_by_id):
        return False

    layout_by_id = {}
    for layout in layouts:
        if not isinstance(layout, Mapping):
            return False
        level_id = str(layout.get("level_id", "")).strip()
        if not level_id or level_id in layout_by_id:
            return False
        layout_by_id[level_id] = layout
    if set(layout_by_id) != set(plate_by_id):
        return False

    # Each grid is local to its own floor plate (0,0), not to the plot or
    # another storey. This permits a smaller/setback upper level to have an
    # independent set of axis positions and room boundaries.
    for level_id, plate in plate_by_id.items():
        layout = layout_by_id[level_id]
        program = program_by_id[level_id]
        try:
            width = float(plate["width_mm"])
            depth = float(plate["depth_mm"])
        except (KeyError, TypeError, ValueError):
            return False
        if not all(math.isfinite(value) and value > 0 for value in (width, depth)):
            return False
        child = {
            "building_type": brief.get("building_type", "residential"),
            "space_program_mode": "custom",
            "room_program": program["spaces"],
            "site_dimensions_mm": {"width_mm": width, "depth_mm": depth},
            "grid_definition": layout.get("grid_definition"),
            "grid_room_allocations": layout.get("grid_room_allocations"),
        }
        if not _valid_custom_grid_allocations(child):
            return False
    return True


def _valid_level_opening_counts(brief: Mapping[str, Any]) -> bool:
    try:
        storeys = int(brief.get("storeys", 1))
    except (TypeError, ValueError):
        return False
    levels = brief.get("level_opening_counts")
    if not isinstance(levels, list) or len(levels) != storeys:
        return False
    expected_ids = {
        str(item.get("level_id", "")).strip()
        for item in brief.get("level_floor_plates", [])
        if isinstance(item, Mapping)
    }
    seen: set[str] = set()
    for level in levels:
        if not isinstance(level, Mapping):
            return False
        level_id = str(level.get("level_id", "")).strip()
        if not level_id or level_id in seen or (expected_ids and level_id not in expected_ids):
            return False
        seen.add(level_id)
        for key in ("door_count", "window_count"):
            value = level.get(key)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                return False
    return len(seen) == storeys and (not expected_ids or seen == expected_ids)


def _valid_opening_schedule(brief: Mapping[str, Any], storeys: int) -> bool:
    schedule = brief.get("opening_schedule")
    if not isinstance(schedule, list):
        return False

    expected_by_level: dict[str, dict[str, int]] = {}
    if storeys == 1:
        expected_doors = brief.get("door_count")
        expected_windows = brief.get("window_count")
        if (isinstance(expected_doors, bool) or not isinstance(expected_doors, int)
                or expected_doors < 0 or isinstance(expected_windows, bool)
                or not isinstance(expected_windows, int) or expected_windows < 0):
            return False
        level_id = "ground"
        plates = brief.get("level_floor_plates")
        if isinstance(plates, list) and plates:
            level_id = str(plates[0].get("level_id", "ground"))
        expected_by_level[level_id] = {
            "door": expected_doors, "window": expected_windows
        }
    else:
        counts = brief.get("level_opening_counts")
        if not isinstance(counts, list) or len(counts) != storeys:
            return False
        for item in counts:
            if not isinstance(item, Mapping):
                return False
            level_id = str(item.get("level_id", "")).strip()
            doors, windows = item.get("door_count"), item.get("window_count")
            if (not level_id or level_id in expected_by_level
                    or isinstance(doors, bool) or not isinstance(doors, int) or doors < 0
                    or isinstance(windows, bool) or not isinstance(windows, int) or windows < 0):
                return False
            expected_by_level[level_id] = {"door": doors, "window": windows}
        if len(expected_by_level) != storeys:
            return False

    expected_total = sum(values["door"] + values["window"] for values in expected_by_level.values())
    if expected_total != len(schedule) or expected_total > 120:
        return False

    room_ids_by_level: dict[str, set[str]] = {}
    if storeys == 1:
        try:
            rooms = expected_room_schedule(brief)
        except (KeyError, TypeError, ValueError):
            return False
        level_id = next(iter(expected_by_level))
        room_ids_by_level[level_id] = {
            str(room.get("id", "")).strip()
            for room in rooms if isinstance(room, Mapping) and str(room.get("id", "")).strip()
        }
        room_ids_by_level[level_id].update(
            str(room.get("name", "")).strip()
            for room in rooms if isinstance(room, Mapping) and str(room.get("name", "")).strip()
        )
    else:
        level_programs = brief.get("level_room_programs")
        if not isinstance(level_programs, list) or len(level_programs) != storeys:
            return False
        for level in level_programs:
            if not isinstance(level, Mapping):
                return False
            level_id = str(level.get("level_id", "")).strip()
            spaces = level.get("spaces")
            if level_id not in expected_by_level or not isinstance(spaces, list):
                return False
            room_ids = set()
            for index, room in enumerate(spaces):
                if not isinstance(room, Mapping):
                    return False
                room_id = str(room.get("id", f"{level_id}-space-{index + 1}")).strip()
                room_name = str(room.get("name", "")).strip()
                if not room_id or not room_name:
                    return False
                room_ids.update((room_id, room_name))
            room_ids_by_level[level_id] = room_ids

    door_presets = {"Simple door", "Glass door", "Sliding door"}
    window_presets = {
        "Fixed", "Open 1-pane", "Open 2-pane", "Sash 2-pane",
        "Sliding 2-pane", "Sliding 4-pane", "Awning", "Opening only",
    }
    actual_by_level = {
        level_id: {"door": 0, "window": 0}
        for level_id in expected_by_level
    }
    seen_ids: set[str] = set()
    for opening in schedule:
        if not isinstance(opening, Mapping):
            return False
        opening_id = str(opening.get("id", "")).strip()
        kind = str(opening.get("kind", "")).casefold()
        if not opening_id or opening_id in seen_ids or kind not in {"door", "window"}:
            return False
        seen_ids.add(opening_id)
        level_id = next(iter(expected_by_level)) if storeys == 1 else str(opening.get("level_id", "")).strip()
        if level_id not in expected_by_level:
            return False
        room_id = str(opening.get("room_id", "")).strip()
        if not room_id or room_id not in room_ids_by_level.get(level_id, set()):
            return False
        if str(opening.get("wall", "")).casefold() not in {"north", "south", "east", "west"}:
            return False
        preset = str(opening.get("preset", "")).strip()
        if preset not in (door_presets if kind == "door" else window_presets):
            return False
        try:
            offset = float(opening["offset_mm"])
            width = float(opening["width_mm"])
            height = float(opening["height_mm"])
            sill = float(opening.get("sill_height_mm", 0 if kind == "door" else -1))
        except (KeyError, TypeError, ValueError):
            return False
        if not all(math.isfinite(value) for value in (offset, width, height, sill)):
            return False
        if offset < 0 or width < 300 or width > 4000 or height < 300 or height > 10000 or sill < 0:
            return False
        if kind == "door" and sill != 0:
            return False
        if kind == "window" and "sill_height_mm" not in opening:
            return False
        actual_by_level[level_id][kind] += 1

    return actual_by_level == expected_by_level


_STOREY_NUMBERS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}


def explicit_storey_updates(
    user_text: str,
    updates: Mapping[str, Any],
    known_brief: Mapping[str, Any],
) -> dict[str, Any]:
    """Do not accept a model-inferred storey count without explicit user wording."""
    result = dict(updates)
    value = str(user_text or "").casefold()
    negative_bungalow = bool(
        re.search(r"\b(?:not|isn't|isnt|is not)\s+(?:a\s+)?bungalow\b", value)
    )
    bungalow_only = bool(
        re.search(r"\bbungalow\b", value)
        or re.search(r"\bground[- ]floor[- ]only\b", value)
        or re.search(r"\bsingle[- ]storey\b|\bone[- ]storey\b|\bone[- ]floor\b", value)
    )
    if bungalow_only and not negative_bungalow:
        result["building_form"] = "bungalow"
        result["storeys"] = 1
        return result

    words = "|".join(sorted(_STOREY_NUMBERS, key=len, reverse=True))
    match = re.search(
        r"\b(\d{1,2}|" + words + r")\s*(?:storeys?|stories|floors?|levels?)\b",
        value,
    )
    if match:
        token = match.group(1)
        result["storeys"] = int(token) if token.isdigit() else _STOREY_NUMBERS[token]
        if result["storeys"] > 1 and (
            negative_bungalow or "multi" in value or "duplex" in value
        ):
            result.setdefault("building_form", "multi-storey")
        return result
    if re.search(r"\bground\s+(?:and|to)\s+(?:first|1st)\s+floor\b", value):
        result["storeys"] = 2
        return result
    if negative_bungalow or re.search(r"\bmulti[- ]storey\b", value):
        result.pop("storeys", None)
        if negative_bungalow:
            result.setdefault("building_form", "multi-storey")
        return result

    # A model must not fill storeys=1 merely because the prompt mentioned a
    # ground floor or several apartments located on the ground floor.
    if "storeys" not in known_brief:
        result.pop("storeys", None)
    return result


def _residential_layout_questions(brief: Mapping[str, Any]) -> dict[str, str] | None:
    building_type = str(brief.get("building_type", "")).casefold()
    if building_type not in {"residential", "mixed_use"}:
        return None
    if str(brief.get("space_program_mode", "")).casefold() != "guided":
        return None
    if not _unit_room_breakdown_valid(brief):
        return {"field": "residential_unit_mix",
                "question": (
                    "For each apartment type, state the master-bedroom count, the number of en-suite and shared "
                    "bathrooms, living rooms and kitchens. Then name the exact bedrooms that should be en-suite, "
                    "for example [Master Bedroom 1] or [Master Bedroom 1, Bedroom 2]. I need to know which "
                    "bedroom owns each private bathroom."
                )}
    mix = brief.get("residential_unit_mix", [])
    if isinstance(mix, list) and any(
        str(item.get("dining_preference", "")).casefold() not in {"separate", "integrated", "none"}
        for item in mix if isinstance(item, Mapping)
    ):
        return {"field": "residential_unit_mix",
                "question": (
                    "For each apartment type, choose the dining arrangement: a separate dining room; "
                    "dining integrated into the sitting/living room; or no dining space. "
                    "Use separate, integrated or none. A dining room is not compulsory."
                )}
    if int(brief.get("residential_unit_count", 1) or 1) > 1 and not _unit_arrangement_valid(brief):
        return {"field": "residential_unit_arrangement",
                "question": (
                    "How should the apartments be arranged on this floor: side-by-side; one facing the access "
                    "road/front and the other facing the rear; mirrored around a shared central corridor/stair; "
                    "courtyard; or a custom arrangement? State which side faces the road and where shared circulation "
                    "should sit. I will keep each apartment's rooms grouped as its own unit."
                )}
    return None


def _vertical_circulation_question(brief: Mapping[str, Any]) -> dict[str, str] | None:
    """Ask the vertical-access questions before choosing the room layout method."""
    try:
        storeys = int(brief.get("storeys", 1))
    except (TypeError, ValueError):
        storeys = 1
    if storeys <= 1:
        return None
    vertical = brief.get("vertical_circulation")
    if not isinstance(vertical, Mapping) or not isinstance(vertical.get("stairs"), bool) or not isinstance(vertical.get("elevator"), bool):
        return {"field": "vertical_circulation",
                "question": "For this multi-storey building, should there be a staircase, a lift, or both? A lift can be included, but it does not replace the staircase. Which stair form would you prefer: straight, quarter-turn L, Nigerian dog-leg, open-well half-turn or spiral, and where should it sit?"}
    if vertical.get("stairs") is not True:
        return {"field": "vertical_circulation",
                "question": "A multi-storey building needs a staircase connecting its levels. A lift may be added as well, but it does not replace the staircase. Please confirm that stairs are required."}
    stair_type = str(vertical.get("stair_type", "")).casefold()
    if stair_type not in {"straight", "l", "l-shaped", "dog_leg", "dog-leg", "dogleg", "half_turn", "half-turn", "u", "u-shaped", "spiral"}:
        return {"field": "vertical_circulation",
                "question": "Choose the staircase form: straight, quarter-turn L, Nigerian dog-leg, open-well half-turn or spiral."}
    if _missing(vertical.get("stair_location")):
        return {"field": "vertical_circulation",
                "question": "Where should the staircase sit: centrally, along one side, near the entrance, or another position?"}
    stair_preference = str(vertical.get("stair_preference", "")).casefold()
    if stair_preference not in {"straight", "l", "l-shaped", "dog_leg", "dog-leg", "dogleg", "half_turn", "half-turn", "u", "u-shaped", "spiral"}:
        return {"field": "vertical_circulation",
                "question": "After comparing stair footprints and landings, choose one: straight, quarter-turn L, Nigerian dog-leg, open-well half-turn or spiral. Dog-leg and open-well half-turn are different designs."}
    if _missing(vertical.get("stair_width_mm")):
        return {"field": "vertical_circulation",
                "question": "What clear staircase width do you want? You may give a dimension, or ask me to propose one for your location and intended building use."}
    if _missing(brief.get("floor_to_floor_height_mm")):
        return {"field": "floor_to_floor_height_mm",
                "question": "What is the ground-floor-to-first-floor finished-level height? This is the floor-to-floor distance used for the stair risers; it is not the clear floor-to-ceiling height."}
    return None


def next_required_question(brief: Mapping[str, Any]) -> dict[str, str] | None:
    """Return one conditional interview question, never a generic all-fields questionnaire."""
    for key, question in (
        ("building_type", "Is this a residential, commercial, industrial, mixed-use or another type of building?"),
        ("building_form", "What form should it take: detached house, bungalow, duplex, apartment block, office block, shop, warehouse or another form?"),
        ("storeys", "Is this a bungalow (ground floor only), or a multi-storey building? If multi-storey, how many storeys?"),
    ):
        if _missing(brief.get(key)):
            return {"field": key, "question": question}

    building_type = str(brief.get("building_type", "")).casefold()
    space_program_mode = str(brief.get("space_program_mode", "")).casefold()
    if space_program_mode not in {"guided", "custom"}:
        return {"field": "space_program_mode",
                "question": (
                    "Would you like a guided room schedule (bedroom/office counts), or a custom layout? "
                    "In custom mode you can name any number of spaces—rooms, halls, stair cores, offices, "
                    "voids, terraces or service areas—and assign each to grid lines individually. "
                    "Answer guided or custom."
                )}

    if space_program_mode == "custom":
        if not _custom_room_program_valid(brief):
            return {"field": "room_program",
                    "question": (
                        "List the spaces you want on this floor using a distinct name for each one. "
                        "You do not have to use a bedroom template. You may name rooms, corridors, "
                        "stair cores, shafts, voids, offices, patios or other zones, and include an "
                        "optional target/minimum/maximum area in square metres for each."
                    )}
    else:
        if building_type in {"residential", "mixed_use"}:
            question = _residential_questions(brief)
            if question:
                return question
            question = _residential_layout_questions(brief)
            if question:
                return question
        if building_type in {"commercial", "mixed_use"}:
            question = _commercial_questions(brief)
            if question:
                return question
        if building_type in {"industrial", "other"} and not _custom_room_program_valid(brief):
            return {"field": "room_program",
                    "question": "List the principal spaces, production or work areas, support rooms and the quantity of each."}

    if _missing(brief.get("room_area_mode")):
        return {"field": "room_area_mode",
                "question": (
                    "For room sizes, should I propose sensible starting areas in square metres for every space, "
                    "or will you give me the exact m² targets for the living room, kitchen, bedrooms, bathrooms "
                    "and other rooms? Answer default or custom. Default areas are conceptual proposals, not "
                    "statutory minimums; you can resize any room later."
                )}
    room_area_mode = str(brief.get("room_area_mode", "")).casefold()
    if room_area_mode not in {"default", "custom"}:
        return {"field": "room_area_mode",
                "question": "Choose default (NextAI proposes room areas in m²) or custom (you specify each room's target m²)."}
    if room_area_mode == "custom":
        area_schedule = expected_room_schedule({**brief, "room_area_mode": "custom"})
        area_targets = brief.get("room_area_targets_m2", {})
        missing_target_names = [
            str(item.get("name", item.get("id", "unnamed space")))
            for item in area_schedule
            if item.get("target_area_m2") is None
        ]
        if missing_target_names:
            names = ", ".join(missing_target_names[:12])
            suffix = " and other spaces" if len(missing_target_names) > 12 else ""
            return {"field": "room_area_targets_m2",
                    "question": (
                        "Give a target area in m² for each of these rooms, using the exact room name or stable ID: "
                        + names + suffix + ". You may also put target_area_m2 directly in a custom room record."
                    )}

    if _missing(brief.get("scale_mode")):
        return {"field": "scale_mode",
                "question": "Should I design to actual plot/building dimensions, or prepare a clearly marked schematic proposal?"}

    mode = str(brief.get("scale_mode", "")).casefold()
    if mode in {"scaled", "to_scale", "site_fitted", "dimensioned"}:
        if not _valid_dimensions(brief.get("plot_dimensions_mm")):
            area = brief.get("plot_area_m2")
            if area is not None:
                try:
                    area_value = float(area)
                    ratio_value = float(brief.get("plot_aspect_ratio", 1.0))
                except (TypeError, ValueError):
                    area_value, ratio_value = 0.0, 0.0
                if (not math.isfinite(area_value) or area_value <= 0 or
                        not math.isfinite(ratio_value) or not 0.1 <= ratio_value <= 10):
                    return {"field": "plot_area_m2",
                            "question": "Give a positive land area in square metres and, optionally, a width/depth aspect ratio between 0.1 and 10."}
                proposed = _provisional_plot_dimensions({**brief, "plot_area_shape_approved": True})
                if proposed is None:
                    return {"field": "plot_dimensions_mm",
                            "question": "This plot area would produce dimensions outside the supported envelope. Please supply the actual plot width and depth."}
                if brief.get("plot_area_shape_approved") is not True:
                    return {"field": "plot_area_shape_approved",
                            "question": (
                                f"You supplied {area_value:g} m² but not the land shape. I can propose a "
                                f"rectangular plot of {proposed['width_mm']/1000:.2f} m × "
                                f"{proposed['depth_mm']/1000:.2f} m (aspect ratio {ratio_value:g}:1). "
                                "This is an assumption, not a survey. Approve this provisional shape, "
                                "give a different aspect ratio, or provide the measured width and depth."
                            )}
            return {"field": "plot_dimensions_mm",
                    "question": "What is the actual land/plot size (width × depth)? Give the units; I will normalise the values to millimetres."}
        if not _valid_dimensions(brief.get("site_dimensions_mm")):
            return {"field": "site_dimensions_mm",
                    "question": "What building footprint should fit inside that plot (width × depth)? Give the units; I will normalise the values to millimetres and keep it separate from the land boundary."}
    else:
        if not _valid_dimensions(brief.get("plot_dimensions_mm")):
            return {"field": "plot_dimensions_mm",
                    "question": "What approximate land/plot width × depth should the schematic fit inside? Give metres or millimetres; these are provisional site dimensions, not a survey."}
        if not _valid_dimensions(brief.get("site_dimensions_mm")):
            return {"field": "site_dimensions_mm",
                    "question": "What approximate building footprint width × depth should fit inside that plot? Give metres or millimetres; these are proposed, not surveyed."}

    vertical_question = _vertical_circulation_question(brief)
    if vertical_question:
        return vertical_question

    try:
        layout_storeys = int(brief.get("storeys", 1))
    except (TypeError, ValueError):
        layout_storeys = 1
    layout_mode = str(brief.get("floor_layout_mode", "")).casefold()
    if _missing(brief.get("floor_layout_mode")):
        question = (
            "How would you like to define the room arrangement: room-by-room dimensions, "
            "or by allocating spaces between site grid lines (for example, axes A–B and 1–3)?"
        )
        if layout_storeys > 1:
            question += (
                " For a multi-storey building, each floor must have its own independent grid. "
                "You may give room dimensions and I will derive that floor's grid coordinates, "
                "but the final allocations will be validated as local non-overlapping boxes."
            )
        return {"field": "floor_layout_mode", "question": question}
    # Room-by-room and grid-based input are both supported for multi-storey work.
    # Room-by-room dimensions/areas are later converted to independent level-local
    # native room boxes; explicit grids remain available when the user prefers them.
    if layout_mode in {"grid", "grid_based", "site_grid", "grid_allocation"} and layout_storeys == 1:
        if _missing(brief.get("grid_definition")):
            return {"field": "grid_definition",
                    "question": "Define labelled X and Y grid axes with measured coordinates in millimetres, measured from the lower-left origin of the approved building floor footprint (X=0, Y=0). Do not mix plot-boundary coordinates with floor-local coordinates. Example X: A=0, B=5000, C=10000; Y: 1=0, 2=4000, 3=8000."}
        if not _valid_grid_room_allocations(brief):
            return {"field": "grid_room_allocations",
                    "question": (
                        "For every named space, assign a rectangular grid box: its X start/end and Y start/end axes. "
                        "You may also specify adjacent_to using the other space names or IDs. For example, "
                        "Dog-leg Stair Core: X B–C, Y 2–3, adjacent_to [Living Room, Bedroom 1]. "
                        "The stair core must physically share a wall with every space you name. "
                        "Each named space must appear exactly once."
                    )}
        if space_program_mode != "custom" and not _valid_grid_room_allocations(brief):
            return {"field": "grid_room_allocations",
                    "question": "For each requested room, specify the start/end X and Y grid axes it occupies, including every named room."}
    elif layout_mode not in {"grid", "grid_based", "site_grid", "grid_allocation",
                                         "room_by_room", "dimensions", "freeform"}:
        return {"field": "floor_layout_mode",
                "question": "Choose room_by_room dimensions or grid_based allocation so I know how to interpret the room locations."}

    try:
        storeys = int(brief.get("storeys", 1))
    except (TypeError, ValueError):
        storeys = 1
    form = str(brief.get("building_form", "")).casefold()
    multiple_units = int(brief.get("residential_unit_count", 1) or 1) > 1 or int(
        brief.get("commercial_office_count", 1) or 1
    ) > 1
    # The building's storey form is explicitly confirmed above. Multiple
    # apartments on one ground floor do not automatically make a building
    # multi-storey and must not silently force stairs.
    needs_vertical = storeys > 1
    vertical = brief.get("vertical_circulation")
    has_vertical_answer = isinstance(vertical, Mapping) and isinstance(
        vertical.get("stairs"), bool
    ) and isinstance(vertical.get("elevator"), bool)
    if needs_vertical and not has_vertical_answer:
        return {"field": "vertical_circulation",
                "question": "Should this building have a staircase, a lift, both or neither? If it has a staircase, should it be straight, L-shaped, Nigerian dog-leg, open-well half-turn or spiral, and where should it sit?"}
    if storeys > 1 and vertical.get("stairs") is not True:
        return {"field": "vertical_circulation",
                "question": "A multi-storey architectural building needs a staircase connecting its levels. A lift may be added as well, but it does not replace the staircase. Please confirm that stairs are required."}
    if isinstance(vertical, Mapping) and vertical.get("stairs") is True:
        if _missing(vertical.get("stair_type")) or str(vertical.get("stair_type")).casefold() not in {
            "straight", "l", "l-shaped", "dog_leg", "dog-leg", "dogleg",
            "half_turn", "half-turn", "u", "u-shaped", "spiral"
        }:
            return {"field": "vertical_circulation",
                    "question": "Choose a staircase form: straight, quarter-turn L, Nigerian dog-leg, open-well half-turn or spiral."}
        if _missing(vertical.get("stair_location")):
            return {"field": "vertical_circulation",
                    "question": "Where should the staircase be located: centrally, along one side, near the entrance or somewhere else?"}
        if _missing(vertical.get("stair_preference")) or str(vertical.get("stair_preference")).casefold() not in {
            "straight", "l", "l-shaped", "dog_leg", "dog-leg", "dogleg",
            "half_turn", "half-turn", "u", "u-shaped", "spiral"
        }:
            return {"field": "vertical_circulation",
                    "question": "After comparing the proposed footprints and landings, choose straight, quarter-turn L, Nigerian dog-leg, open-well half-turn or spiral. Dog-leg and open-well half-turn are separate alternatives."}
        if _missing(vertical.get("stair_width_mm")):
            return {"field": "vertical_circulation",
                    "question": "Do you have a required clear staircase width? If not, may I propose a width based on the applicable building regulations for your jurisdiction?"}
        if _missing(brief.get("floor_to_floor_height_mm")):
            return {"field": "floor_to_floor_height_mm",
                    "question": "What is the ground-floor-to-first-floor finished-level height? This is the floor-to-floor distance used to calculate staircase risers; it is not the clear floor-to-ceiling height."}

    if _missing(brief.get("level_vertical_dimensions")) or not _valid_level_vertical_dimensions(brief):
        return {"field": "level_vertical_dimensions",
                "question": (
                    "Give the vertical dimensions for each storey separately: floor-to-floor height, "
                    "clear floor-to-ceiling height, slab thickness and any ceiling/services zone. "
                    "For example, the ground floor may have a 4,800 mm floor-to-floor height and "
                    "4,300 mm clear ceiling, while the first floor may have a 3,300 mm floor-to-floor "
                    "height and 3,000 mm clear ceiling. These are different measurements."
                )}

    residential_layout_question = _residential_layout_questions(brief)
    if residential_layout_question:
        return residential_layout_question

    if storeys > 1 and (_missing(brief.get("level_floor_plates")) or not _valid_level_floor_plates(brief)):
        return {"field": "level_floor_plates",
                "question": (
                    "Define the footprint of each floor plate separately relative to the building plot: "
                    "x/y offset, width and depth. The upper floor may be smaller, shifted or stepped back; "
                    "do not assume it matches the ground floor. Keep the stair arrival/opening coordinated."
                )}

    if storeys > 1 and _missing(brief.get("upper_floor_strategy")):
        return {"field": "upper_floor_strategy",
                "question": (
                    "How should the upper floor be designed: duplicate the approved ground floor and edit it; "
                    "create a new room arrangement within its footprint; or design an independent upper-floor "
                    "layout with a different/setback footprint? The rooms can be completely different."
                )}

    if storeys > 1 and brief.get("upper_floor_voids_confirmed") is not True:
        return {"field": "upper_floor_voids",
                "question": (
                    "Will any ground-floor spaces be double-height or open to the first floor? "
                    "If yes, identify each open-to-below area by its room and grid/dimension rectangle. "
                    "If no, confirm an empty list. These areas have no first-floor slab and are not ordinary rooms."
                )}

    if brief.get("floor_to_ceiling_openings_confirmed") is not True:
        return {"field": "floor_to_ceiling_openings",
                "question": (
                    "Do you want any floor-to-ceiling windows, glazed doors or curtain-wall sections? "
                    "If yes, specify the level, wall, opening width, sill height and opening height. "
                    "This applies even to a single-storey building. If none are required, confirm an empty list. "
                    "Do not treat a double-height void as a window."
                )}

    # Every floor owns its own named room programme. A ground-floor
    # schedule must never be silently copied to an upper level.
    if storeys > 1 and not _valid_level_room_programs(brief):
        return {"field": "level_room_programs",
                "question": (
                    "List the spaces separately for every storey, using each confirmed level ID. "
                    "For each level, provide every room/office/hall/stair-core name and optional target "
                    "area in square metres. The upper floor may have a different room programme; "
                    "do not copy the ground floor unless you explicitly want it repeated."
                )}

    # Every storey gets its own local grid and room-box schedule. The grid
    # origin is the lower-left of that storey's own floor plate; never reuse
    # ground-floor coordinates for a smaller/setback upper floor by accident.
    if storeys > 1 and not _valid_level_grid_layouts(brief):
        if layout_mode in {"grid", "grid_based", "site_grid", "grid_allocation"}:
            question_text = (
                "Define a separate grid and room-box allocation for every storey using its confirmed level ID. "
                "Each level needs its own X/Y axes from 0,0 to that floor plate's width/depth, and every named "
                "room must be assigned to start/end axes. Never reuse ground-floor grid coordinates for a smaller upper floor."
            )
        else:
            question_text = (
                "For each storey, give the requested room sizes in square metres and any exact width/depth dimensions "
                "you already know. I will derive a separate, floor-local room-box layout and check room areas, non-overlap, "
                "adjacency and remaining area before showing the plan for approval. These room-boxes are space allocations, "
                "not separate closed wall boxes. The floor plate has one four-sided external perimeter; adjoining rooms "
                "share one internal partition, drawn only once. Never draw nested room rectangles inside the outer boundary. "
                "The upper floor may have a smaller footprint and a different layout."
            )
        return {"field": "level_grid_layouts", "question": question_text}

    # Openings are scheduled explicitly by count. Proposed positions/dimensions
    # require the user's permission; exact schedules are checked before native creation.
    if storeys > 1:
        if not _valid_level_opening_counts(brief):
            return {"field": "level_opening_counts",
                    "question": (
                        "Give the number of doors and windows on each storey separately, including zero where none are wanted. "
                        "Use the confirmed level IDs, for example ground: 8 doors and 10 windows; first: 6 doors and 8 windows."
                    )}
    else:
        for key, question in (
            ("door_count", "How many doors should the bungalow have? Zero is allowed if that is intentional."),
            ("window_count", "How many windows should the bungalow have? Zero is allowed if that is intentional."),
        ):
            value = brief.get(key)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                return {"field": key, "question": question}

    placement_mode = str(brief.get("opening_placement_mode", "")).casefold()
    if placement_mode not in {"specified", "proposed"}:
        return {"field": "opening_placement_mode",
                "question": (
                    "Do you already know the type, size and exact wall position of each door/window, "
                    "or may NextAI propose suitable placements and dimensions for your approval?"
                )}
    if placement_mode == "specified" and not _valid_opening_schedule(brief, storeys):
        return {"field": "opening_schedule",
                "question": (
                    "List each opening with its level, room ID/name, kind (door/window), native preset, "
                    "wall side, wall offset, width and height in millimetres; give a sill height for every window. "
                    "For doors use Simple door, Glass door or Sliding door. For windows use Fixed, Open 1-pane, "
                    "Open 2-pane, Sash 2-pane, Sliding 2-pane, Sliding 4-pane, Awning or Opening only. "
                    "A door sill is zero. Include exactly the confirmed number of doors and windows."
                )}

    if _missing(brief.get("roof_type")):
        return {"field": "roof_type",
                "question": "What roof form do you want: flat, gable, hip, shed, mansard or another type?"}

    if _missing(brief.get("services_requested")):
        return {"field": "services_requested",
                "question": "Would you like architectural drawings only, or should I also prepare electrical, mechanical (HVAC/ventilation) and plumbing layouts from the approved floor plan? You can select any combination."}

    services = brief.get("services_requested")
    mep_services = {"electrical", "mechanical", "plumbing"}
    if isinstance(services, list) and mep_services.intersection(
        str(item).casefold() for item in services
    ) and _missing(brief.get("jurisdiction")):
        return {"field": "jurisdiction",
                "question": "Which country/state and applicable building-services standards should govern the electrical, mechanical and plumbing layouts?"}

    # After the plot, room programme, vertical dimensions and service choices
    # are known, position the single-storey building plate on its plot.
    if storeys == 1 and not _valid_single_floor_plate(brief):
        return {"field": "building_floor_plate",
                "question": (
                    "The plot and building footprint are separate. Position the building footprint "
                    "inside the plot by giving its X/Y offset from the left/front plot boundaries, plus the "
                    "building floor-plate width and depth in millimetres. The width/depth must match the "
                    "footprint already supplied and must remain inside the plot. Give X=0/Y=0 only if the "
                    "building is intentionally flush to those boundaries. For a schematic, mark these values proposed."
                )}

    return None


def _rect_from_grid_reference(room: Mapping[str, Any], grid: Mapping[str, Any]) -> dict[str, float] | None:
    reference = room.get("grid_ref")
    if not isinstance(reference, Mapping):
        rect = room.get("rect")
        if not isinstance(rect, Mapping):
            return None
        try:
            return {
                "x_mm": float(rect["x_mm"]),
                "y_mm": float(rect["y_mm"]),
                "width_mm": float(rect["width_mm"]),
                "depth_mm": float(rect["depth_mm"]),
            }
        except (KeyError, TypeError, ValueError):
            return None

    try:
        x_axes = {str(item["id"]): float(item["coordinate_mm"]) for item in grid["x_axes"]}
        y_axes = {str(item["id"]): float(item["coordinate_mm"]) for item in grid["y_axes"]}
        x1, x2 = x_axes[str(reference["x_start"])], x_axes[str(reference["x_end"])]
        y1, y2 = y_axes[str(reference["y_start"])], y_axes[str(reference["y_end"])]
    except (KeyError, TypeError, ValueError):
        return None
    return {"x_mm": x1, "y_mm": y1, "width_mm": x2 - x1, "depth_mm": y2 - y1}


def _same_number(actual: Any, expected: Any, tolerance: float = 1.0) -> bool:
    try:
        a, b = float(actual), float(expected)
    except (TypeError, ValueError):
        return False
    return math.isfinite(a) and math.isfinite(b) and abs(a - b) <= tolerance


def _compare_rooms_to_schedule(
    floor_plan: Mapping[str, Any],
    expected_rooms: list[Mapping[str, Any]],
    expected_rectangles: Mapping[str, Mapping[str, float]] | None = None,
) -> str | None:
    rooms = floor_plan.get("rooms")
    if not isinstance(rooms, list) or len(rooms) != len(expected_rooms):
        return "The proposed native floor plan does not contain exactly the confirmed room/space count."
    expected_by_id = {
        str(room.get("id", "")).strip(): room
        for room in expected_rooms
        if isinstance(room, Mapping)
    }
    if len(expected_by_id) != len(expected_rooms) or "" in expected_by_id:
        return "The confirmed room schedule contains a missing or duplicate stable room ID."

    actual_by_id = {}
    for room in rooms:
        if not isinstance(room, Mapping):
            return "The proposed floor plan contains a malformed room entry."
        room_id = str(room.get("id", "")).strip()
        if not room_id or room_id in actual_by_id:
            return "The proposed floor plan contains a missing or duplicate room ID."
        actual_by_id[room_id] = room
    if set(actual_by_id) != set(expected_by_id):
        return "The proposed floor plan changed or omitted one or more confirmed room IDs."

    grid = floor_plan.get("grid", {})
    if not isinstance(grid, Mapping):
        return "The proposed floor plan grid is malformed."
    for room_id, expected in expected_by_id.items():
        actual = actual_by_id[room_id]
        expected_name = str(expected.get("name", "")).strip()
        if str(actual.get("name", "")).strip() != expected_name:
            return f"Room '{room_id}' was renamed without the user's instruction."
        if expected_rectangles is not None:
            expected_rect = expected_rectangles.get(room_id)
            actual_rect = _rect_from_grid_reference(actual, grid)
            if expected_rect is None or actual_rect is None:
                return f"Room '{expected_name}' is missing its confirmed grid box."
            for key in ("x_mm", "y_mm", "width_mm", "depth_mm"):
                if not _same_number(actual_rect.get(key), expected_rect.get(key)):
                    return f"Room '{expected_name}' does not occupy its confirmed grid box."
    return None


def _rectangles_from_allocations(
    rooms: list[Mapping[str, Any]],
    grid: Mapping[str, Any],
    allocations: list[Mapping[str, Any]],
) -> dict[str, dict[str, float]] | None:
    aliases = {}
    for index, room in enumerate(rooms):
        room_id = str(room.get("id", f"room-{index + 1}")).strip()
        room_name = str(room.get("name", "")).strip()
        aliases[room_id.casefold()] = room_id
        aliases[room_name.casefold()] = room_id
    try:
        x_axes = {str(item["id"]): float(item["coordinate_mm"]) for item in grid["x_axes"]}
        y_axes = {str(item["id"]): float(item["coordinate_mm"]) for item in grid["y_axes"]}
    except (KeyError, TypeError, ValueError):
        return None
    result = {}
    for item in allocations:
        if not isinstance(item, Mapping):
            return None
        room_id = aliases.get(str(item.get("room_id", item.get("room_name", ""))).strip().casefold())
        if not room_id or room_id in result:
            return None
        try:
            x1, x2 = x_axes[str(item["x_start"])], x_axes[str(item["x_end"])]
            y1, y2 = y_axes[str(item["y_start"])], y_axes[str(item["y_end"])]
        except (KeyError, TypeError):
            return None
        if x2 <= x1 or y2 <= y1:
            return None
        result[room_id] = {
            "x_mm": x1, "y_mm": y1,
            "width_mm": x2 - x1, "depth_mm": y2 - y1,
        }
    return result


def validate_architectural_plan_against_brief(
    brief: Mapping[str, Any],
    proposed_plan: Any,
) -> dict[str, Any]:
    """Refuse a native building plan that contradicts confirmed interview answers."""
    try:
        storeys = int(brief.get("storeys", 0))
    except (TypeError, ValueError):
        return {"valid": False, "reason": "The confirmed brief has no valid storey count."}
    if storeys < 1:
        return {"valid": False, "reason": "The bungalow/multi-storey decision is not confirmed."}
    if not isinstance(proposed_plan, list) or len(proposed_plan) != 1:
        return {"valid": False, "reason": "A complete building request must be one semantic native building operation, not disconnected primitive edits."}

    step = proposed_plan[0]
    if not isinstance(step, Mapping) or not isinstance(step.get("args"), Mapping):
        return {"valid": False, "reason": "The proposed native building operation is malformed."}
    args = step["args"]
    expected_tool = "queue_architectural_floor_plan" if storeys == 1 else "queue_multistorey_building"
    if step.get("tool") != expected_tool:
        return {"valid": False, "reason": f"This brief requires {expected_tool} because it has {storeys} storey/stories."}

    if storeys == 1:
        floor = args.get("floor_plan")
        if not isinstance(floor, Mapping):
            return {"valid": False, "reason": "The bungalow operation is missing its floor_plan."}
        expected_envelope = brief.get("site_dimensions_mm")
        envelope = floor.get("envelope")
        if not isinstance(expected_envelope, Mapping) or not isinstance(envelope, Mapping):
            return {"valid": False, "reason": "The bungalow building footprint has not been preserved."}
        for key in ("width_mm", "depth_mm"):
            if not _same_number(envelope.get(key), expected_envelope.get(key)):
                return {"valid": False, "reason": "The proposed bungalow footprint differs from the confirmed building footprint."}
        expected_plot = brief.get("plot_dimensions_mm")
        expected_plate = brief.get("building_floor_plate")
        actual_plot = floor.get("plot")
        actual_plate = floor.get("floor_plate")
        if not all(isinstance(value, Mapping) for value in (expected_plot, expected_plate, actual_plot, actual_plate)):
            return {"valid": False, "reason": "The bungalow plan is missing the separate plot boundary or positioned building floor plate."}
        for key in ("width_mm", "depth_mm"):
            if not _same_number(actual_plot.get(key), expected_plot.get(key)):
                return {"valid": False, "reason": "The bungalow plan changed the confirmed plot dimensions."}
        for key in ("x_mm", "y_mm", "width_mm", "depth_mm"):
            if not _same_number(actual_plate.get(key), expected_plate.get(key)):
                return {"valid": False, "reason": "The bungalow plan changed the confirmed building position/setbacks or floor-plate dimensions."}
        expected_rooms = expected_room_schedule(brief)
        expected_rectangles = None
        if str(brief.get("floor_layout_mode", "")).casefold() in {"grid", "grid_based", "site_grid", "grid_allocation"}:
            grid = brief.get("grid_definition")
            allocations = brief.get("grid_room_allocations")
            if not isinstance(grid, Mapping) or not isinstance(allocations, list):
                return {"valid": False, "reason": "The confirmed room grid is missing from the brief."}
            expected_rectangles = _rectangles_from_allocations(expected_rooms, grid, allocations)
            if expected_rectangles is None:
                return {"valid": False, "reason": "The confirmed room grid cannot be resolved into rectangles."}
            if floor.get("grid") != grid:
                return {"valid": False, "reason": "The bungalow plan changed the confirmed X/Y grid axes."}
        error = _compare_rooms_to_schedule(floor, expected_rooms, expected_rectangles)
        if error:
            return {"valid": False, "reason": error}
        roof = floor.get("roof")
        if not isinstance(roof, Mapping) or str(roof.get("type", "")).casefold() != str(brief.get("roof_type", "")).casefold():
            return {"valid": False, "reason": "The proposed bungalow roof type differs from the confirmed roof selection."}
        counts = {
            "door": sum(1 for item in floor.get("openings", []) if isinstance(item, Mapping) and item.get("kind") == "door"),
            "window": sum(1 for item in floor.get("openings", []) if isinstance(item, Mapping) and item.get("kind") == "window"),
        }
        if counts != {"door": brief.get("door_count"), "window": brief.get("window_count")}:
            return {"valid": False, "reason": "The proposed bungalow door/window counts differ from the confirmed counts."}
        if str(brief.get("opening_placement_mode", "")).casefold() == "proposed":
            if any(not isinstance(item, Mapping) or str(item.get("dimension_status", "")).casefold() != "proposed"
                   for item in floor.get("openings", [])):
                return {"valid": False, "reason": "Every proposed bungalow door/window must be labelled proposed for the user to review."}
        if str(brief.get("opening_placement_mode", "")).casefold() == "specified":
            schedule = brief.get("opening_schedule", [])
            actual = floor.get("openings", [])
            by_id = {str(item.get("id", "")): item for item in actual if isinstance(item, Mapping)}
            if len(by_id) != len(schedule):
                return {"valid": False, "reason": "The proposed bungalow opening schedule omitted a confirmed door or window."}
            for expected in schedule:
                item = by_id.get(str(expected.get("id", "")))
                if item is None:
                    return {"valid": False, "reason": "The proposed bungalow opening schedule changed a confirmed opening ID."}
                for key in ("kind", "preset", "room_id", "wall", "offset_mm", "width_mm", "height_mm", "sill_height_mm"):
                    if key in {"kind", "preset", "room_id", "wall"}:
                        if str(item.get(key, "")).casefold() != str(expected.get(key, "")).casefold():
                            return {"valid": False, "reason": f"The proposed opening '{expected.get('id')}' differs from its confirmed {key}."}
                    elif not _same_number(item.get(key), expected.get(key), tolerance=0.1):
                        return {"valid": False, "reason": f"The proposed opening '{expected.get('id')}' differs from its confirmed {key}."}
    else:
        building = args.get("building_spec")
        if not isinstance(building, Mapping):
            return {"valid": False, "reason": "The multi-storey operation is missing building_spec."}
        expected_plot = brief.get("plot_dimensions_mm")
        actual_plot = building.get("plot")
        if not isinstance(expected_plot, Mapping) or not isinstance(actual_plot, Mapping):
            return {"valid": False, "reason": "The multi-storey plan is missing the separately confirmed plot boundary."}
        for key in ("width_mm", "depth_mm"):
            if not _same_number(actual_plot.get(key), expected_plot.get(key)):
                return {"valid": False, "reason": "The proposed plot boundary differs from the confirmed land dimensions."}
        levels = building.get("levels")
        plates = brief.get("level_floor_plates")
        programs = brief.get("level_room_programs")
        layouts = brief.get("level_grid_layouts")
        if not all(isinstance(value, list) and len(value) == storeys for value in (levels, plates, programs)):
            return {"valid": False, "reason": "The multi-storey plan does not preserve every confirmed floor."}
        level_by_id = {str(item.get("level_id", "")): item for item in levels if isinstance(item, Mapping)}
        plate_by_id = {str(item.get("level_id", "")): item for item in plates if isinstance(item, Mapping)}
        program_by_id = {str(item.get("level_id", "")): item for item in programs if isinstance(item, Mapping)}
        if set(level_by_id) != set(plate_by_id) or set(level_by_id) != set(program_by_id):
            return {"valid": False, "reason": "The proposed plan changed the confirmed floor IDs."}
        if len(level_by_id) != storeys:
            return {"valid": False, "reason": "The proposed plan contains duplicate storey IDs."}
        vertical_dimensions = {
            str(item.get("level_id", "")): item
            for item in brief.get("level_vertical_dimensions", [])
            if isinstance(item, Mapping)
        }
        for level_id, source in level_by_id.items():
            plate = plate_by_id[level_id]
            expected_vertical = vertical_dimensions.get(level_id)
            if expected_vertical is None:
                return {"valid": False, "reason": f"Storey '{level_id}' has no confirmed vertical dimensions."}
            for actual_key, expected_key in (
                ("floor_to_floor_height_mm", "floor_to_floor_height_mm"),
                ("clear_ceiling_height_mm", "clear_ceiling_height_mm"),
                ("slab_thickness_mm", "slab_thickness_mm"),
                ("ceiling_service_zone_mm", "ceiling_service_zone_mm"),
            ):
                if not _same_number(source.get(actual_key, 0), expected_vertical.get(expected_key, 0)):
                    return {"valid": False, "reason": f"Storey '{level_id}' changed its confirmed {expected_key}."}
            planned_plate = source.get("floor_plate")
            if not isinstance(planned_plate, Mapping):
                return {"valid": False, "reason": f"Storey '{level_id}' is missing its independent floor plate."}
            for key in ("x_mm", "y_mm", "width_mm", "depth_mm"):
                if not _same_number(planned_plate.get(key), plate.get(key)):
                    return {"valid": False, "reason": f"Storey '{level_id}' differs from its confirmed floor-plate/setback dimensions."}
            floor = source.get("floor_plan")
            if not isinstance(floor, Mapping):
                return {"valid": False, "reason": f"Storey '{level_id}' is missing its native floor plan."}
            envelope = floor.get("envelope")
            if not isinstance(envelope, Mapping) or not _same_number(envelope.get("width_mm"), plate.get("width_mm")) or not _same_number(envelope.get("depth_mm"), plate.get("depth_mm")):
                return {"valid": False, "reason": f"Storey '{level_id}' room grid does not fit its own floor plate."}
            if isinstance(layouts, list):
                layout = next((item for item in layouts if isinstance(item, Mapping) and str(item.get("level_id", "")) == level_id), None)
            else:
                layout = None
            expected_rooms = program_by_id[level_id].get("spaces", [])
            expected_rectangles = None
            if layout is not None:
                grid = layout.get("grid_definition")
                allocations = layout.get("grid_room_allocations")
                if not isinstance(grid, Mapping) or not isinstance(allocations, list):
                    return {"valid": False, "reason": f"Storey '{level_id}' has an incomplete independent room grid."}
                expected_rectangles = _rectangles_from_allocations(expected_rooms, grid, allocations)
                if expected_rectangles is None or floor.get("grid") != grid:
                    return {"valid": False, "reason": f"Storey '{level_id}' changed or omitted its confirmed local grid."}
            error = _compare_rooms_to_schedule(floor, expected_rooms, expected_rectangles)
            if error:
                return {"valid": False, "reason": f"Storey '{level_id}': {error}"}

        roof = building.get("roof")
        if not isinstance(roof, Mapping) or str(roof.get("type", "")).casefold() != str(brief.get("roof_type", "")).casefold():
            return {"valid": False, "reason": "The multi-storey roof differs from the confirmed roof type."}
        staircases = building.get("staircases")
        if not isinstance(staircases, list) or len(staircases) != storeys - 1:
            return {"valid": False, "reason": "The native building plan needs one staircase connecting each adjacent storey."}
        vertical = brief.get("vertical_circulation", {})
        selected_type = str(vertical.get("stair_type", "")).casefold() if isinstance(vertical, Mapping) else ""
        type_aliases = {"dog-leg": "dog_leg", "dogleg": "dog_leg", "u": "dog_leg", "u-shaped": "dog_leg",
                        "half-turn": "half_turn", "half_turn": "half_turn", "open-well half-turn": "half_turn",
                        "l-shaped": "straight", "l": "straight"}
        selected_type = type_aliases.get(selected_type, selected_type)
        for stair in staircases:
            if selected_type and str(stair.get("type", "")).casefold() != selected_type:
                return {"valid": False, "reason": "The proposed staircase type differs from the confirmed staircase choice."}
        counts_by_level = {
            str(item.get("level_id", "")): (int(item.get("door_count", 0)), int(item.get("window_count", 0)))
            for item in brief.get("level_opening_counts", []) if isinstance(item, Mapping)
        }
        actual_openings_by_id = {}
        for level_id, source in level_by_id.items():
            openings = source.get("floor_plan", {}).get("openings", [])
            actual = (
                sum(1 for item in openings if isinstance(item, Mapping) and item.get("kind") == "door"),
                sum(1 for item in openings if isinstance(item, Mapping) and item.get("kind") == "window"),
            )
            if actual != counts_by_level.get(level_id):
                return {"valid": False, "reason": f"Storey '{level_id}' does not have its confirmed door/window counts."}
            for opening in openings:
                if not isinstance(opening, Mapping):
                    return {"valid": False, "reason": f"Storey '{level_id}' contains a malformed opening."}
                opening_id = str(opening.get("id", ""))
                if not opening_id or opening_id in actual_openings_by_id:
                    return {"valid": False, "reason": "The proposed building contains a missing or duplicate opening ID."}
                actual_openings_by_id[opening_id] = (level_id, opening)

        if str(brief.get("opening_placement_mode", "")).casefold() == "specified":
            expected_openings = brief.get("opening_schedule", [])
            if len(actual_openings_by_id) != len(expected_openings):
                return {"valid": False, "reason": "The multi-storey plan omitted a confirmed door or window."}
            for expected in expected_openings:
                if not isinstance(expected, Mapping):
                    return {"valid": False, "reason": "The confirmed multi-storey opening schedule is malformed."}
                item_pair = actual_openings_by_id.get(str(expected.get("id", "")))
                if item_pair is None:
                    return {"valid": False, "reason": "The multi-storey plan changed a confirmed opening ID."}
                level_id, item = item_pair
                if level_id != str(expected.get("level_id", "")):
                    return {"valid": False, "reason": f"Opening '{expected.get('id')}' was moved to another storey."}
                for key in ("kind", "preset", "room_id", "wall", "offset_mm", "width_mm", "height_mm", "sill_height_mm"):
                    if key in {"kind", "preset", "room_id", "wall"}:
                        if str(item.get(key, "")).casefold() != str(expected.get(key, "")).casefold():
                            return {"valid": False, "reason": f"Opening '{expected.get('id')}' differs from its confirmed {key}."}
                    elif not _same_number(item.get(key), expected.get(key), tolerance=0.1):
                        return {"valid": False, "reason": f"Opening '{expected.get('id')}' differs from its confirmed {key}."}
        elif str(brief.get("opening_placement_mode", "")).casefold() == "proposed":
            if any(str(item.get("dimension_status", "")).casefold() != "proposed"
                   for _, item in actual_openings_by_id.values()):
                return {"valid": False, "reason": "Proposed multi-storey openings must be clearly marked as proposed for user review."}
    return {"valid": True, "reason": ""}
_DEFAULT_ROOM_AREAS_M2 = {
    "master_bedroom": 20.0,
    "bedroom": 14.0,
    "living": 26.0,
    "living_dining": 32.0,
    "kitchen": 14.0,
    "dining": 14.0,
    "ensuite": 5.0,
    "bathroom": 5.0,
    "guest_wc": 2.5,
    "foyer": 6.0,
    "office": 12.0,
    "study": 12.0,
    "pantry": 4.0,
    "laundry": 5.0,
    "store": 4.0,
    "corridor": 5.0,
}


def _default_room_area_m2(space: Mapping[str, Any]) -> float:
    """Provisional concept area only; these values are not code minima."""
    kind = str(space.get("space_type", "")).casefold()
    name = str(space.get("name", "")).casefold()
    if kind in _DEFAULT_ROOM_AREAS_M2:
        return _DEFAULT_ROOM_AREAS_M2[kind]
    if "en-suite" in name or "ensuite" in name:
        return _DEFAULT_ROOM_AREAS_M2["ensuite"]
    if "master bedroom" in name:
        return _DEFAULT_ROOM_AREAS_M2["master_bedroom"]
    if "bedroom" in name:
        return _DEFAULT_ROOM_AREAS_M2["bedroom"]
    if "sitting / dining" in name or "living / dining" in name:
        return _DEFAULT_ROOM_AREAS_M2["living_dining"]
    if "sitting" in name or "living" in name or "lounge" in name:
        return _DEFAULT_ROOM_AREAS_M2["living"]
    if "dining" in name:
        return _DEFAULT_ROOM_AREAS_M2["dining"]
    if "kitchen" in name:
        return _DEFAULT_ROOM_AREAS_M2["kitchen"]
    if "bathroom" in name or "bath" in name:
        return _DEFAULT_ROOM_AREAS_M2["bathroom"]
    if "guest wc" in name or name.endswith(" wc") or name == "wc":
        return _DEFAULT_ROOM_AREAS_M2["guest_wc"]
    if "foyer" in name or "entrance" in name:
        return _DEFAULT_ROOM_AREAS_M2["foyer"]
    if "office" in name:
        return _DEFAULT_ROOM_AREAS_M2["office"]
    if "study" in name:
        return _DEFAULT_ROOM_AREAS_M2["study"]
    if "pantry" in name:
        return _DEFAULT_ROOM_AREAS_M2["pantry"]
    if "laundry" in name:
        return _DEFAULT_ROOM_AREAS_M2["laundry"]
    if "store" in name:
        return _DEFAULT_ROOM_AREAS_M2["store"]
    if "corridor" in name or "hallway" in name:
        return _DEFAULT_ROOM_AREAS_M2["corridor"]
    return 10.0


def _apply_room_area_mode(
    schedule: list[dict[str, Any]],
    brief: Mapping[str, Any],
) -> list[dict[str, Any]]:
    mode = str(brief.get("room_area_mode", "")).casefold()
    if mode not in {"default", "custom"}:
        return schedule
    targets = brief.get("room_area_targets_m2", {})
    result: list[dict[str, Any]] = []
    for original in schedule:
        item = dict(original)
        target = item.get("target_area_m2")
        if target is None and mode == "custom" and isinstance(targets, Mapping):
            for key in (str(item.get("id", "")), str(item.get("name", ""))):
                if key and key in targets:
                    target = targets[key]
                    break
        if target is None and mode == "default":
            target = _default_room_area_m2(item)
            item["area_basis"] = "proposed_conceptual_default_not_code_minimum"
            item["dimension_status"] = "proposed_default"
        if target is not None:
            try:
                numeric = float(target)
            except (TypeError, ValueError):
                numeric = 0.0
            if math.isfinite(numeric) and numeric > 0:
                item["target_area_m2"] = numeric
        result.append(item)
    return result


def expected_room_schedule(brief: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Expand guided counts or preserve a custom named-space schedule."""
    schedule: list[dict[str, Any]] = []
    if str(brief.get("space_program_mode", "")).casefold() == "custom":
        for index, item in enumerate(brief.get("room_program", [])):
            if isinstance(item, Mapping):
                row = dict(item)
                row.setdefault("id", f"custom-space-{index + 1}")
                row["name"] = str(row.get("name", "")).strip()
                schedule.append(row)
            else:
                name = str(item).strip()
                if name:
                    schedule.append({"id": f"custom-space-{index + 1}", "name": name, "space_type": "room"})
        return _apply_room_area_mode(schedule, brief)
    unit_number = 0
    mix = brief.get("residential_unit_mix", [])
    if isinstance(mix, list):
        for item in mix:
            if not isinstance(item, Mapping):
                continue
            for _ in range(int(item.get("quantity", 0))):
                unit_number += 1
                label = str(item.get("unit_label") or f"Apartment {unit_number}")
                bedrooms = int(item.get("bedrooms", 0))
                masters = int(item.get("master_bedrooms", 0))
                bedroom_ids: dict[str, str] = {}
                for index in range(masters):
                    bedroom_id = f"unit-{unit_number}-master-bedroom-{index+1}"
                    bedroom_name = f"{label} — Master Bedroom {index+1}"
                    schedule.append({"id": bedroom_id, "name": bedroom_name, "unit": unit_number})
                    bedroom_ids[f"master bedroom {index+1}"] = bedroom_id
                for index in range(masters, bedrooms):
                    bedroom_id = f"unit-{unit_number}-bedroom-{index+1}"
                    bedroom_name = f"{label} — Bedroom {index+1}"
                    schedule.append({"id": bedroom_id, "name": bedroom_name, "unit": unit_number})
                    bedroom_ids[f"bedroom {index+1}"] = bedroom_id
                bathrooms = int(item.get("bathrooms", 0))
                ensuites = int(item.get("ensuite_bathrooms", 0))
                selected_ensuite_bedrooms = [
                    str(value).strip().casefold()
                    for value in item.get("ensuite_bedrooms", [])
                ]
                if len(selected_ensuite_bedrooms) == ensuites:
                    for index, bedroom_label in enumerate(selected_ensuite_bedrooms):
                        attached_to = bedroom_ids[bedroom_label]
                        schedule.append({
                            "id": f"unit-{unit_number}-ensuite-{index+1}",
                            "name": f"{label} — {bedroom_label.title()} En-suite",
                            "space_type": "ensuite",
                            "unit": unit_number,
                            "attached_to": attached_to,
                        })
                else:
                    # Legacy previews may describe the count before bedroom ownership
                    # is confirmed. The interview blocks native creation until the
                    # selected bedroom links are supplied.
                    for index in range(ensuites):
                        schedule.append({
                            "id": f"unit-{unit_number}-ensuite-{index+1}",
                            "name": f"{label} — En-suite Bathroom {index+1}",
                            "space_type": "ensuite",
                            "unit": unit_number,
                        })
                for index in range(bathrooms - ensuites):
                    schedule.append({"id": f"unit-{unit_number}-shared-bathroom-{index+1}",
                                     "name": f"{label} — Shared Bathroom {index+1}", "unit": unit_number})
                for index in range(int(item.get("separate_toilets", 0))):
                    schedule.append({"id": f"unit-{unit_number}-wc-{index+1}",
                                     "name": f"{label} — Guest WC {index+1}", "unit": unit_number})
                dining_preference = str(item.get("dining_preference", "none")).casefold()
                for index in range(int(item.get("living_areas", 1))):
                    integrated_dining = dining_preference == "integrated" and index == 0
                    schedule.append({
                        "id": f"unit-{unit_number}-living-{index+1}",
                        "name": f"{label} — Sitting / Dining Room" if integrated_dining else f"{label} — Sitting Room {index+1}",
                        "space_type": "living_dining" if integrated_dining else "living",
                        "included_uses": ["living", "dining"] if integrated_dining else ["living"],
                        "unit": unit_number,
                    })
                if dining_preference == "separate":
                    schedule.append({
                        "id": f"unit-{unit_number}-dining",
                        "name": f"{label} — Dining Room",
                        "space_type": "dining",
                        "unit": unit_number,
                    })
                for index in range(int(item.get("kitchens", 1))):
                    schedule.append({"id": f"unit-{unit_number}-kitchen-{index+1}",
                                     "name": f"{label} — Kitchen {index+1}", "space_type": "kitchen", "unit": unit_number})

    office_count = brief.get("commercial_office_count", 0)
    if isinstance(office_count, int):
        sizes = brief.get("commercial_office_sizes_m2", [])
        for index in range(office_count):
            row: dict[str, Any] = {"id": f"office-{index+1}", "name": f"Office {index+1}"}
            if isinstance(sizes, list) and len(sizes) == office_count:
                row["area_m2"] = float(sizes[index])
            schedule.append(row)

    additional = brief.get("additional_spaces", [])
    if isinstance(additional, list):
        for index, name in enumerate(additional):
            clean = str(name).strip()
            if clean:
                schedule.append({"id": f"additional-{index+1}", "name": clean})

    return _apply_room_area_mode(schedule, brief)


def _area_m2_from_mm(width_mm: float, depth_mm: float) -> float:
    return (width_mm * depth_mm) / 1_000_000.0


def _floor_area_budget(
    *,
    level_id: str,
    plate: Mapping[str, Any] | None,
    program: list[Mapping[str, Any]],
    grid: Mapping[str, Any] | None = None,
    allocations: list[Mapping[str, Any]] | None = None,
) -> dict[str, Any] | None:
    if not isinstance(plate, Mapping):
        return None
    try:
        width = float(plate.get("width_mm", 0))
        depth = float(plate.get("depth_mm", 0))
    except (TypeError, ValueError):
        return None
    if not all(math.isfinite(value) and value > 0 for value in (width, depth)):
        return None
    gross = _area_m2_from_mm(width, depth)

    # These are measured/reserved areas supplied by the designer, not guessed
    # percentages. Keeping them separate prevents the model from treating gross
    # floorplate residual as usable room area.
    raw_reserves = plate.get("area_reserves_m2", {})
    if not isinstance(raw_reserves, Mapping):
        return {
            "level_id": level_id,
            "status": "area_reserve_information_invalid",
            "gross_floor_plate_area_m2": round(gross, 3),
            "note": "area_reserves_m2 must be a named map of non-negative areas.",
            "automatic_room_expansion": False,
        }
    reserves: dict[str, float] = {}
    for name, raw_area in raw_reserves.items():
        try:
            area = float(raw_area)
        except (TypeError, ValueError):
            area = -1.0
        if not str(name).strip() or not math.isfinite(area) or area < 0:
            return {
                "level_id": level_id,
                "status": "area_reserve_information_invalid",
                "gross_floor_plate_area_m2": round(gross, 3),
                "note": f"Invalid reserved area for {name!r}; use a non-negative measured m² value.",
                "automatic_room_expansion": False,
            }
        reserves[str(name)] = area
    reserved_total = sum(reserves.values())
    allocable = gross - reserved_total
    target_values: list[float] = []
    for item in program:
        if not isinstance(item, Mapping):
            target_values = []
            break
        raw = item.get("target_area_m2")
        if raw is None:
            target_values = []
            break
        try:
            area = float(raw)
        except (TypeError, ValueError):
            target_values = []
            break
        if not math.isfinite(area) or area <= 0:
            target_values = []
            break
        target_values.append(area)

    allocated_area = None
    if isinstance(grid, Mapping) and isinstance(allocations, list):
        try:
            xs = {str(item["id"]): float(item["coordinate_mm"]) for item in grid["x_axes"]}
            ys = {str(item["id"]): float(item["coordinate_mm"]) for item in grid["y_axes"]}
            boxes = []
            for item in allocations:
                x1, x2 = xs[str(item["x_start"])], xs[str(item["x_end"])]
                y1, y2 = ys[str(item["y_start"])], ys[str(item["y_end"])]
                if x2 <= x1 or y2 <= y1:
                    raise ValueError("invalid grid box")
                boxes.append(_area_m2_from_mm(x2 - x1, y2 - y1))
            allocated_area = sum(boxes)
        except (KeyError, TypeError, ValueError):
            allocated_area = None

    target_total = sum(target_values) if target_values and len(target_values) == len(program) else None
    basis = "grid_allocations" if allocated_area is not None else (
        "room_targets" if target_total is not None else "gross_floor_plate_only"
    )
    used = allocated_area if allocated_area is not None else target_total
    remaining = None if used is None else allocable - used
    tolerance = max(0.5, gross * 0.005)
    if reserved_total > gross + tolerance:
        suggestions = []
        status = "area_reserves_exceed_floorplate"
        remaining = allocable - (used or 0.0)
    elif remaining is None:
        suggestions: list[str] = []
        status = "room_areas_needed"
    elif remaining < -tolerance:
        suggestions = []
        status = "over_allocated"
    elif remaining <= tolerance:
        suggestions = []
        remaining = max(0.0, remaining)
        status = "allocated"
    else:
        suggestions = [
            "shared circulation or a wider corridor",
            "storage, linen, pantry or utility space",
            "a lift shaft if the user wants a lift",
            "a more useful entrance or lobby",
            "enlarge one chosen room only after the user selects which room",
        ]
        status = "user_decision_required"
    return {
        "level_id": level_id,
        "basis": basis,
        "gross_floor_plate_area_m2": round(gross, 3),
        "area_reserves_m2": {name: round(value, 3) for name, value in reserves.items()},
        "reserved_area_total_m2": round(reserved_total, 3),
        "allocable_floor_area_m2": round(allocable, 3),
        "target_room_area_m2": None if target_total is None else round(target_total, 3),
        "allocated_room_box_area_m2": None if allocated_area is None else round(allocated_area, 3),
        "remaining_area_m2": None if remaining is None else round(remaining, 3),
        "status": status,
        "suggestions": suggestions,
        "automatic_room_expansion": False,
        "note": (
            "Remaining area is the measured allocable area after only the named area_reserves_m2 have been deducted. "
            "It is not certified net usable area or code compliance. Add measured wall, structure, circulation, stair, shaft and service allowances; do not invent them."
        ),
    }


def evaluate_room_area_reallocation(
    budget: Mapping[str, Any],
    room_area_adjustments_m2: Mapping[str, Any],
) -> dict[str, Any]:
    """Calculate whether user-proposed room area changes fit the remaining storey budget.

    Positive values consume remaining area; negative values release it. No room is
    resized automatically. A returned proposal is a calculation for user approval.
    """
    if not isinstance(budget, Mapping) or not isinstance(room_area_adjustments_m2, Mapping) or not room_area_adjustments_m2:
        raise ValueError("A valid floor-area budget and at least one named room adjustment are required.")
    remaining = budget.get("remaining_area_m2")
    if isinstance(remaining, bool) or not isinstance(remaining, (int, float)) or not math.isfinite(float(remaining)):
        raise ValueError("The floor-area balance is unavailable; confirm all room target areas first.")
    changes: dict[str, float] = {}
    for room_id, raw_change in room_area_adjustments_m2.items():
        try:
            change = float(raw_change)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Area adjustment for {room_id!r} must be numeric m².") from exc
        if not str(room_id).strip() or not math.isfinite(change):
            raise ValueError(f"Area adjustment for {room_id!r} must have a name and finite m² value.")
        changes[str(room_id)] = change
    total_change = sum(changes.values())
    residual = float(remaining) - total_change
    tolerance = 0.001
    within = residual >= -tolerance
    return {
        "level_id": budget.get("level_id"),
        "status": "within_area_budget" if within else "exceeds_available_area",
        "starting_remaining_area_m2": round(float(remaining), 3),
        "room_area_adjustments_m2": {key: round(value, 3) for key, value in changes.items()},
        "net_area_change_m2": round(total_change, 3),
        "remaining_area_after_changes_m2": round(max(0.0, residual), 3) if within else round(residual, 3),
        "area_deficit_m2": 0.0 if within else round(-residual, 3),
        "automatic_room_expansion": False,
        "requires_user_approval": True,
    }


def floor_area_budgets(brief: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Calculate per-storey unused area without automatically enlarging rooms."""
    try:
        storeys = int(brief.get("storeys", 1))
    except (TypeError, ValueError):
        storeys = 1
    results: list[dict[str, Any]] = []
    if storeys > 1:
        plates = brief.get("level_floor_plates")
        programs = brief.get("level_room_programs")
        layouts = brief.get("level_grid_layouts")
        if not all(isinstance(value, list) for value in (plates, programs)):
            return results
        for plate in plates:
            if not isinstance(plate, Mapping):
                continue
            level_id = str(plate.get("level_id", ""))
            program_row = next(
                (item for item in programs if isinstance(item, Mapping)
                 and str(item.get("level_id", "")) == level_id),
                None,
            )
            layout_row = next(
                (item for item in layouts if isinstance(item, Mapping)
                 and str(item.get("level_id", "")) == level_id),
                None,
            ) if isinstance(layouts, list) else None
            program = program_row.get("spaces", []) if isinstance(program_row, Mapping) else []
            results_for_level = _floor_area_budget(
                level_id=level_id,
                plate=plate,
                program=program if isinstance(program, list) else [],
                grid=layout_row.get("grid_definition") if isinstance(layout_row, Mapping) else None,
                allocations=layout_row.get("grid_room_allocations") if isinstance(layout_row, Mapping) else None,
            )
            if results_for_level:
                results.append(results_for_level)
        return results

    plate = brief.get("building_floor_plate")
    if not isinstance(plate, Mapping):
        plate = brief.get("site_dimensions_mm")
    if not isinstance(plate, Mapping):
        return results
    if "x_mm" in plate or "y_mm" in plate:
        normalized_plate = {
            "width_mm": plate.get("width_mm"),
            "depth_mm": plate.get("depth_mm"),
            "area_reserves_m2": plate.get("area_reserves_m2", brief.get("area_reserves_m2", {})),
        }
    else:
        normalized_plate = dict(plate)
        normalized_plate.setdefault("area_reserves_m2", brief.get("area_reserves_m2", {}))
    program = brief.get("room_program", [])
    if str(brief.get("space_program_mode", "")).casefold() != "custom":
        program = expected_room_schedule(brief)
    if not isinstance(program, list):
        program = []
    budget = _floor_area_budget(
        level_id="ground",
        plate=normalized_plate,
        program=program,
        grid=brief.get("grid_definition"),
        allocations=brief.get("grid_room_allocations"),
    )
    if budget:
        results.append(budget)
    return results


def intake_status(brief: Mapping[str, Any]) -> dict[str, Any]:
    question = next_required_question(brief)
    vertical = brief.get("vertical_circulation")
    staircase_options = None
    if isinstance(vertical, Mapping) and vertical.get("stairs") is True:
        floor_height = brief.get("floor_to_floor_height_mm")
        levels = brief.get("level_vertical_dimensions")
        if floor_height is None and isinstance(levels, list) and levels:
            floor_height = levels[0].get("floor_to_floor_height_mm") if isinstance(levels[0], Mapping) else None
        stair_width = vertical.get("stair_width_mm")
        if isinstance(floor_height, (int, float)) and isinstance(stair_width, (int, float)):
            staircase_options = generate_staircase_options(
                floor_height, clear_width_mm=stair_width
            )
    budgets = floor_area_budgets(brief)
    proposals = brief.get("area_reallocation_proposals", [])
    reallocation_checks = []
    if isinstance(proposals, list):
        for proposal in proposals:
            if not isinstance(proposal, Mapping):
                continue
            level_id = str(proposal.get("level_id", "ground"))
            budget = next((item for item in budgets if str(item.get("level_id")) == level_id), None)
            if budget is None:
                reallocation_checks.append({"level_id": level_id, "status": "floor_area_budget_missing"})
                continue
            changes = proposal.get("room_area_adjustments_m2")
            try:
                reallocation_checks.append(evaluate_room_area_reallocation(budget, changes))
            except ValueError as exc:
                reallocation_checks.append({"level_id": level_id, "status": "invalid_reallocation_proposal", "error": str(exc)})
    return {
        "complete": question is None,
        "next_question": question,
        "confirmed_fields": sorted(key for key, value in brief.items() if value not in (None, "", [])),
        "optional_fields": sorted(OPTIONAL_PROMPTS),
        "expected_space_count": len(expected_room_schedule(brief)),
        "allow_proposed_dimensions": bool(brief.get("allow_proposed_dimensions", False)),
        "staircase_options": staircase_options,
        "floor_area_budgets": budgets,
        "area_reallocation_checks": reallocation_checks,
    }


def require_layout_approval(plan: Mapping[str, Any]) -> None:
    """A generated layout is a proposal until a person approves its dimensions and arrangement."""
    if plan.get("layout_approved_by_user") is not True:
        raise ValueError("The proposed room arrangement and dimensions require user approval before native modelling.")
