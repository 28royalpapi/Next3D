"""Deterministic area-aware conceptual room placement for rectangular floor plates.

This solver creates non-overlapping room/reserve rectangles from explicit m² targets,
checks the total area budget, keeps distributed wall/structure allowances distinct
from spatial reserve zones, checks shared-wall access and returns exact coordinates.

It is a concept-layout generator, not a code-compliance checker or construction-ready
architectural design engine. Openings, wall build-ups, structure, daylight, fire/life
safety, accessibility and MEP routing still require internal Next3D review and
separate source-verified specialist checks.
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, asdict
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Mapping

from floorplan_contract import FloorPlanError, validate_floor_plan, wall_segments as build_wall_segments

SCHEMA_VERSION = "nextai.area-aware-floorplan-layout.v1"
EPSILON_MM = 1e-6

SPACE_PROFILE_CATALOGUE_PATH = (
    Path(__file__).resolve().parents[2]
    / "architecture" / "space-program" / "residential-and-workplace-room-profiles.v1.json"
)

# Room proportions, reserve-zone geometry and distributed reserve categories
# are all declared in the versioned Next3D space-programme catalogue.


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


@lru_cache(maxsize=1)
def _load_space_profiles() -> tuple[dict[str, dict[str, Any]], dict[str, str], dict[str, Any]]:
    try:
        catalogue = json.loads(SPACE_PROFILE_CATALOGUE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise FloorplanSolveError(f"Next3D room-profile catalogue is unavailable or invalid: {exc}") from exc
    if catalogue.get("schema_version") != "nextai.architectural-space-program-catalogue.v1":
        raise FloorplanSolveError("Unsupported Next3D room-profile catalogue schema.")
    profiles: dict[str, dict[str, Any]] = {}
    aliases: dict[str, str] = {}
    for profile in catalogue.get("profiles", []):
        profile_id = str(profile.get("profile_id") or "").strip()
        if not profile_id or profile_id in profiles:
            raise FloorplanSolveError("Room profile IDs must be non-empty and unique.")
        profiles[profile_id] = profile
        for alias in [profile_id, *profile.get("aliases", [])]:
            key = str(alias).strip().casefold()
            if key:
                aliases.setdefault(key, profile_id)
    if not profiles:
        raise FloorplanSolveError("The Next3D room-profile catalogue contains no profiles.")
    for profile_id, profile in profiles.items():
        minimums = profile.get("solver_minimum_clear_dimensions_mm")
        if not isinstance(minimums, Mapping):
            raise FloorplanSolveError(
                f"Next3D room profile '{profile_id}' has no solver_minimum_clear_dimensions_mm."
            )
        for key in ("width", "depth"):
            _number(minimums.get(key), f"{profile_id}.solver_minimum_clear_dimensions_mm.{key}", minimum=1.0)
    policy = catalogue.get("solver_access_policy")
    if not isinstance(policy, Mapping) or policy.get("schema_version") != "nextai.architectural-solver-access-policy.v1":
        raise FloorplanSolveError("The versioned Next3D solver access policy is missing or invalid.")
    if policy.get("statutory") is not False or policy.get("requires_project_confirmation") is not True:
        raise FloorplanSolveError("Next3D solver access policy must remain non-statutory and user-confirmed.")
    _number(policy.get("default_minimum_shared_wall_mm"),
            "solver_access_policy.default_minimum_shared_wall_mm", minimum=1.0)
    _number(policy.get("default_ensuite_door_width_mm"),
            "solver_access_policy.default_ensuite_door_width_mm", minimum=1.0)
    window_policy = catalogue.get("solver_window_placement_policy")
    if not isinstance(window_policy, Mapping) or window_policy.get("schema_version") != "nextai.architectural-solver-window-placement-policy.v1":
        raise FloorplanSolveError("The versioned Next3D solver window-placement policy is missing or invalid.")
    if window_policy.get("statutory") is not False or window_policy.get("requires_project_confirmation") is not True:
        raise FloorplanSolveError("Next3D solver window-placement policy must remain non-statutory and user-confirmed.")
    for key in ("default_corner_clearance_mm", "default_window_to_opening_clearance_mm"):
        _number(window_policy.get(key), "solver_window_placement_policy." + key, minimum=0.0)
    for profile_id, profile in profiles.items():
        proposal = profile.get("solver_window_proposal")
        if proposal is not None:
            if not isinstance(proposal, Mapping):
                raise FloorplanSolveError(f"Next3D room profile '{profile_id}' has an invalid solver_window_proposal.")
            if proposal.get("dimension_status") != "proposed" or proposal.get("value_status") != "legacy_draft_design_proposal_unreviewed":
                raise FloorplanSolveError(f"Next3D room profile '{profile_id}' window proposal must remain an unreviewed proposal.")
            if proposal.get("statutory") is not False or proposal.get("requires_project_confirmation") is not True:
                raise FloorplanSolveError(f"Next3D room profile '{profile_id}' window proposal must remain non-statutory and user-confirmed.")
            for key in ("width_mm", "height_mm"):
                _number(proposal.get(key), f"{profile_id}.solver_window_proposal.{key}", minimum=1.0)
            _number(proposal.get("sill_height_mm"), f"{profile_id}.solver_window_proposal.sill_height_mm", minimum=0.0)
            if not str(proposal.get("preset") or "").strip():
                raise FloorplanSolveError(f"Next3D room profile '{profile_id}' window proposal requires a preset.")
    return profiles, aliases, catalogue


def _load_solver_access_policy() -> dict[str, Any]:
    _, _, catalogue = _load_space_profiles()
    policy = catalogue["solver_access_policy"]
    return dict(policy)


def _resolve_space_profile(value: Any) -> dict[str, Any] | None:
    if value is None:
        return None
    profiles, aliases, _ = _load_space_profiles()
    key = str(value).strip().casefold()
    profile_id = aliases.get(key)
    return profiles.get(profile_id) if profile_id else None


def _aspect_for(name: str, room_type: str | None = None) -> float:
    profile = _resolve_space_profile(room_type) or _resolve_space_profile(name)
    if profile is None:
        raise FloorplanSolveError(
            f"'{name}' has no registered Next3D space profile. Supply a versioned profile "
            "or an explicit project-approved preferred_aspect_ratio."
        )
    return float(profile["preferred_aspect_ratio"])


def _resolve_reserve_definition(name: str) -> dict[str, Any] | None:
    _, _, catalogue = _load_space_profiles()
    key = str(name).strip().casefold()
    if not key:
        return None
    for profile in catalogue.get("reserve_profiles", []):
        keys = {str(profile.get("profile_id", "")).casefold()}
        keys.update(str(alias).strip().casefold() for alias in profile.get("aliases", []))
        if key in keys:
            return {**profile, "catalogue_kind": "spatial_zone"}
    for category in catalogue.get("distributed_reserve_categories", []):
        keys = {str(category.get("category_id", "")).casefold()}
        keys.update(str(alias).strip().casefold() for alias in category.get("aliases", []))
        if key in keys:
            return {**category, "catalogue_kind": "distributed_allowance"}
    return None


def _make_dimensions(area_m2: float, aspect: float, max_width: float, max_depth: float,
                     minimum_width: float = 0.0, minimum_depth: float = 0.0) -> tuple[float, float]:
    area_mm2 = area_m2 * 1_000_000.0
    # A room whose measured target is the entire gross floor plate has no
    # competing room/reserve geometry. Preserve the envelope dimensions rather
    # than rejecting it because a preferred aspect ratio cannot fit.
    floorplate_area_mm2 = max_width * max_depth
    if abs(area_mm2 - floorplate_area_mm2) <= max(1.0, floorplate_area_mm2 * 1e-9):
        if max_width + EPSILON_MM >= minimum_width and max_depth + EPSILON_MM >= minimum_depth:
            return max_width, max_depth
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


def _pack(
    items: list[dict[str, Any]],
    width: float,
    depth: float,
    minimum_shared_wall_mm: float = 0.0,
    candidate_is_valid: Any | None = None,
) -> dict[str, Rect] | None:
    free = [Rect(0.0, 0.0, width, depth)]
    placed: dict[str, Rect] = {}
    for item in items:
        w, d = item["base_width_mm"], item["base_depth_mm"]
        required_targets = [
            target_id for target_id in item.get("must_be_adjacent_to", [])
            if target_id in placed
        ]
        candidates = []

        if required_targets:
            # A constrained room is placed against an already positioned target,
            # rather than packed freely and hoping the required wall appears.
            for target_id in required_targets:
                target = placed[target_id]
                for candidate_width, candidate_depth, rotated in ((w, d, False), (d, w, True)):
                    along_x = {
                        target.x_mm,
                        target.right - candidate_width,
                        target.x_mm + (target.width_mm - candidate_width) / 2,
                        0.0,
                        width - candidate_width,
                    }
                    along_y = {
                        target.y_mm,
                        target.top - candidate_depth,
                        target.y_mm + (target.depth_mm - candidate_depth) / 2,
                        0.0,
                        depth - candidate_depth,
                    }
                    # Add the edges of occupied and free rectangles as additional
                    # deterministic alignments. This lets a constrained room use
                    # the available part of a shared wall instead of only trying
                    # left/centre/right on the target.
                    for existing in placed.values():
                        along_x.update({
                            existing.x_mm, existing.right - candidate_width,
                            existing.right, existing.x_mm - candidate_width,
                        })
                        along_y.update({
                            existing.y_mm, existing.top - candidate_depth,
                            existing.top, existing.y_mm - candidate_depth,
                        })
                    for free_area in free:
                        along_x.update({free_area.x_mm, free_area.right - candidate_width})
                        along_y.update({free_area.y_mm, free_area.top - candidate_depth})
                    positions = [
                        (x, target.top, candidate_width, candidate_depth)
                        for x in along_x
                    ] + [
                        (x, target.y_mm - candidate_depth, candidate_width, candidate_depth)
                        for x in along_x
                    ] + [
                        (target.right, y, candidate_width, candidate_depth)
                        for y in along_y
                    ] + [
                        (target.x_mm - candidate_width, y, candidate_width, candidate_depth)
                        for y in along_y
                    ]
                    for x, y, placed_width, placed_depth in positions:
                        candidate = Rect(x, y, placed_width, placed_depth)
                        if (
                            candidate.x_mm < -EPSILON_MM
                            or candidate.y_mm < -EPSILON_MM
                            or candidate.right > width + EPSILON_MM
                            or candidate.top > depth + EPSILON_MM
                            or not any(
                                free_area.x_mm - EPSILON_MM <= candidate.x_mm
                                and free_area.y_mm - EPSILON_MM <= candidate.y_mm
                                and free_area.right + EPSILON_MM >= candidate.right
                                and free_area.top + EPSILON_MM >= candidate.top
                                for free_area in free
                            )
                            or any(_intersects(candidate, existing) for existing in placed.values())
                            or (candidate_is_valid is not None and not candidate_is_valid(candidate))
                        ):
                            continue
                        if any(
                            _shared_wall(candidate, placed[target_id]) + EPSILON_MM < minimum_shared_wall_mm
                            for target_id in required_targets
                        ):
                            continue
                        leftover_w = width - candidate.right
                        leftover_d = depth - candidate.top
                        short_fit = min(leftover_w, leftover_d)
                        long_fit = max(leftover_w, leftover_d)
                        candidates.append((
                            short_fit, long_fit, candidate.y_mm, candidate.x_mm, rotated,
                            -1, placed_width, placed_depth,
                        ))
        else:
            for free_index, area in enumerate(free):
                for candidate_width, candidate_depth, rotated in ((w, d, False), (d, w, True)):
                    if candidate_width <= area.width_mm + EPSILON_MM and candidate_depth <= area.depth_mm + EPSILON_MM:
                        candidate = Rect(area.x_mm, area.y_mm, candidate_width, candidate_depth)
                        if candidate_is_valid is not None and not candidate_is_valid(candidate):
                            continue
                        leftover_w = area.width_mm - candidate_width
                        leftover_d = area.depth_mm - candidate_depth
                        short_fit = min(leftover_w, leftover_d)
                        long_fit = max(leftover_w, leftover_d)
                        candidates.append((
                            short_fit, long_fit, area.y_mm, area.x_mm, rotated,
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


def _prepare_items(spec: Mapping[str, Any], width: float, depth: float) -> tuple[list[dict[str, Any]], dict[str, Any]]:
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
        profile = (
            _resolve_space_profile(room.get("profile_id"))
            or _resolve_space_profile(room.get("room_type"))
            or _resolve_space_profile(name)
        )
        profile_id = str(profile["profile_id"]) if profile else None
        explicit_area = room.get("target_area_m2")
        if explicit_area is None:
            suggested_area = profile.get("default_target_area_m2") if profile else None
            if suggested_area is None:
                raise FloorplanSolveError(
                    f"{room_id} has no user-supplied target_area_m2 and no Next3D profile default. "
                    "Ask for an area or confirm a proposed area before layout."
                )
            area = _number(suggested_area, f"{room_id}.profile_default_target_area_m2", minimum=0.01)
            area_source = "next3d_draft_profile_suggestion_unconfirmed"
        else:
            area = _number(explicit_area, f"{room_id}.target_area_m2", minimum=0.01)
            area_source = "user_supplied_target"
        explicit_aspect = room.get("preferred_aspect_ratio")
        if profile is None and explicit_aspect is None:
            raise FloorplanSolveError(
                f"{room_id} has no registered Next3D room profile and no explicit preferred_aspect_ratio. "
                "Add a reviewed profile or confirm a project-specific aspect ratio; no generic default is invented."
            )
        aspect_default = float(profile["preferred_aspect_ratio"]) if profile else explicit_aspect
        aspect = _number(explicit_aspect if explicit_aspect is not None else aspect_default,
                         f"{room_id}.preferred_aspect_ratio", minimum=0.2)
        area_range = profile.get("recommended_area_range_m2") if profile else None
        area_guideline_warning = None
        if area_range and not (float(area_range[0]) <= area <= float(area_range[1])):
            area_guideline_warning = (
                f"{room_id} target {area:g} m² is outside the non-statutory Next3D "
                f"draft guideline band {float(area_range[0]):g}–{float(area_range[1]):g} m²."
            )
        project_minimum_edge = spec.get("minimum_room_edge_mm")
        if project_minimum_edge is not None:
            project_minimum_edge = _number(
                project_minimum_edge, "minimum_room_edge_mm", minimum=1.0
            )
        profile_minimums = profile.get("solver_minimum_clear_dimensions_mm") if profile else None
        width_default = (
            project_minimum_edge if project_minimum_edge is not None
            else (profile_minimums.get("width") if isinstance(profile_minimums, Mapping) else None)
        )
        depth_default = (
            project_minimum_edge if project_minimum_edge is not None
            else (profile_minimums.get("depth") if isinstance(profile_minimums, Mapping) else None)
        )
        width_value = room.get("minimum_width_mm", width_default)
        depth_value = room.get("minimum_depth_mm", depth_default)
        if width_value is None or depth_value is None:
            raise FloorplanSolveError(
                f"{room_id} is a custom/unprofiled room without complete minimum clear dimensions. "
                "Supply minimum_width_mm and minimum_depth_mm, or explicitly set the project minimum_room_edge_mm."
            )
        min_width_source = (
            "room_project_supplied" if room.get("minimum_width_mm") is not None
            else ("project_minimum_room_edge_mm" if project_minimum_edge is not None
                  else "next3d_room_profile_solver_minimum_clear_dimensions")
        )
        min_depth_source = (
            "room_project_supplied" if room.get("minimum_depth_mm") is not None
            else ("project_minimum_room_edge_mm" if project_minimum_edge is not None
                  else "next3d_room_profile_solver_minimum_clear_dimensions")
        )
        min_width = _number(width_value, f"{room_id}.minimum_width_mm", minimum=1.0)
        min_depth = _number(depth_value, f"{room_id}.minimum_depth_mm", minimum=1.0)
        base_width, base_depth = _make_dimensions(area, aspect, width, depth, min_width, min_depth)
        room_type = str(room.get("room_type") or profile_id or "room").strip().casefold()
        is_ensuite = (
            profile_id == "ensuite_bathroom"
            or room_type in {"ensuite", "ensuite_bathroom"}
            or "ensuite" in name.casefold()
        )
        served_bedroom_id = room.get("ensuite_for_room_id")
        if is_ensuite and served_bedroom_id is None:
            raise FloorplanSolveError(
                f"En-suite '{name}' must explicitly identify its served bedroom."
            )
        if served_bedroom_id is not None:
            served_bedroom_id = str(served_bedroom_id).strip()
            if not served_bedroom_id or served_bedroom_id == room_id:
                raise FloorplanSolveError(f"{room_id}.ensuite_for_room_id must reference a different room ID.")
        adjacent_to = room.get("must_be_adjacent_to") or []
        if not isinstance(adjacent_to, list):
            raise FloorplanSolveError(f"{room_id}.must_be_adjacent_to must be a list of room IDs.")
        adjacent_to = [str(value).strip() for value in adjacent_to]
        if any(not value for value in adjacent_to):
            raise FloorplanSolveError(f"{room_id}.must_be_adjacent_to cannot contain blank room IDs.")
        if served_bedroom_id and served_bedroom_id.casefold() not in {value.casefold() for value in adjacent_to}:
            adjacent_to.append(served_bedroom_id)
        rooms.append({
            "id": room_id, "name": name, "kind": "room", "space_type": room_type,
            "profile_id": profile_id,
            "area_m2": area, "area_source": area_source,
            "recommended_area_range_m2": area_range,
            "area_guideline_warning": area_guideline_warning,
            "preferred_aspect_ratio": aspect,
            "preferred_clear_dimensions_mm": profile.get("preferred_clear_dimensions_mm") if profile else None,
            "furniture_equipment": list(profile.get("furniture_equipment", [])) if profile else [],
            "layout_guidance": list(profile.get("layout_guidance", [])) if profile else [],
            "clearance_targets": list(profile.get("clearance_targets", [])) if profile else [],
            "profile_relationships": dict(profile.get("relationships", {})) if profile else {},
            "opening_guidance": dict(profile.get("opening_guidance", {})) if profile else {},
            "service_requirements": list(profile.get("service_requirements", [])) if profile else [],
            "quality_checks": list(profile.get("quality_checks", [])) if profile else [],
            "minimum_width_mm": min_width, "minimum_depth_mm": min_depth,
            "minimum_width_source": min_width_source, "minimum_depth_source": min_depth_source,
            "base_width_mm": base_width, "base_depth_mm": base_depth,
            "must_be_adjacent_to": adjacent_to,
            "ensuite_for_room_id": served_bedroom_id,
            "window_exception": dict(room["window_exception"]) if isinstance(room.get("window_exception"), Mapping) else None,
            "preferred_window_wall": str(room.get("preferred_window_wall") or "").strip().casefold() or None,
            "window_proposal": {
                **(dict(profile.get("solver_window_proposal") or {}) if profile else {}),
                **(dict(room.get("window_proposal") or {}) if isinstance(room.get("window_proposal"), Mapping) else {}),
            } or None,
            "window_proposal_source": (
                "room_project_supplied" if isinstance(room.get("window_proposal"), Mapping)
                else ("next3d_room_profile_proposal_unreviewed" if profile and profile.get("solver_window_proposal") else "no_profile_window_proposal")
            ),
        })

    rooms_by_id = {room["id"]: room for room in rooms}
    for room in rooms:
        served_id = room.get("ensuite_for_room_id")
        if served_id is not None:
            served = rooms_by_id.get(served_id)
            if served is None:
                raise FloorplanSolveError(
                    f"En-suite '{room['name']}' references unknown bedroom '{served_id}'."
                )
            _, _, space_catalogue = _load_space_profiles()
            served_bedroom_role = space_catalogue.get("relationship_roles", {}).get("served_bedroom", {})
            allowed_served_profiles = set(served_bedroom_role.get("allowed_target_profile_ids", []))
            if not served.get("profile_id") or served["profile_id"] not in allowed_served_profiles:
                raise FloorplanSolveError(
                    f"En-suite '{room['name']}' must reference a room whose registered profile is one of "
                    f"{sorted(allowed_served_profiles)}; '{served_id}' resolves to "
                    f"'{served.get('profile_id') or 'unprofiled'}'."
                )
        for required_id in room["must_be_adjacent_to"]:
            if required_id not in rooms_by_id and required_id not in seen:
                raise FloorplanSolveError(
                    f"Room '{room['name']}' references unknown adjacent room '{required_id}'."
                )

    spatial_zones = []
    distributed_reserves = {}
    for name, raw_area in reserves.items():
        reserve_name = str(name).strip()
        if not reserve_name:
            raise FloorplanSolveError("Reserve names cannot be blank.")
        area = _number(raw_area, f"area_reserves_m2.{reserve_name}")
        if area <= 0:
            continue
        reserve_definition = _resolve_reserve_definition(reserve_name)
        if reserve_definition is None:
            raise FloorplanSolveError(
                f"Area reserve '{reserve_name}' has no registered Next3D reserve profile/category. "
                "Use an exact catalogue ID/alias or add a reviewed reserve definition; name-token guessing is disabled."
            )
        if reserve_definition["catalogue_kind"] == "distributed_allowance":
            category_id = str(reserve_definition["category_id"])
            distributed_reserves[category_id] = distributed_reserves.get(category_id, 0.0) + area
            continue
        aspect = _number(reserve_definition.get("preferred_aspect_ratio"),
                         f"{reserve_name}.catalogue_preferred_aspect_ratio", minimum=0.2)
        zone_id = "reserve_" + _slug(reserve_name)
        if zone_id in seen:
            raise FloorplanSolveError(f"Reserve ID conflicts with room ID: {zone_id}")
        base_width, base_depth = _make_dimensions(area, aspect, width, depth)
        spatial_zones.append({
            "id": zone_id, "name": reserve_name, "kind": "spatial_reserve",
            "space_type": str(reserve_definition["space_type"]),
            "reserve_profile_id": str(reserve_definition["profile_id"]),
            "reserve_profile_description": str(reserve_definition["description"]),
            "area_m2": area,
            "preferred_aspect_ratio": aspect,
            "base_width_mm": base_width, "base_depth_mm": base_depth,
            "must_be_adjacent_to": [],
        })

    room_area = sum(item["area_m2"] for item in rooms)
    reserve_area = sum(_number(v, f"area_reserves_m2.{k}") for k, v in reserves.items())
    gross = width * depth / 1_000_000.0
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




def _ensuite_internal_door_openings(
    items: list[dict[str, Any]],
    placements: Mapping[str, Rect],
    existing_openings: list[Mapping[str, Any]],
    ensuite_door_width_mm: float,
    wall_height_mm: float,
) -> list[dict[str, Any]]:
    """Create a real wall-hosted internal door for every linked en-suite.

    An existing door for the same room pair is preserved and left for the
    floor-plan contract to validate. Missing doors are proposed at the centre
    of the measured shared-wall segment.
    """
    result = [dict(opening) for opening in existing_openings]
    existing_pairs = {
        frozenset((str(opening.get("room_id", "")), str(opening.get("destination_room_id", ""))))
        for opening in result
        if str(opening.get("kind", "")).casefold() == "door"
    }
    door_width = _number(
        ensuite_door_width_mm, "ensuite_door_width_mm", minimum=1.0
    )
    if door_width > 4_000.0:
        raise FloorplanSolveError("The requested ensuite access width exceeds the supported door width.")

    for item in items:
        bedroom_id = item.get("ensuite_for_room_id")
        if bedroom_id is None:
            continue
        ensuite_id = item["id"]
        pair = frozenset((ensuite_id, bedroom_id))
        if pair in existing_pairs:
            continue

        ensuite = placements[ensuite_id]
        bedroom = placements[bedroom_id]
        shared = _shared_wall(ensuite, bedroom)
        if shared + EPSILON_MM < door_width:
            raise FloorplanSolveError(
                f"En-suite '{item['name']}' has only {shared:.1f} mm of shared wall with bedroom "
                f"'{bedroom_id}'; at least {door_width:.1f} mm is required for its connecting door."
            )

        if abs(ensuite.right - bedroom.x_mm) <= EPSILON_MM:
            wall = "east"
            overlap_start = max(ensuite.y_mm, bedroom.y_mm)
            overlap_end = min(ensuite.top, bedroom.top)
            wall_origin = ensuite.y_mm
        elif abs(bedroom.right - ensuite.x_mm) <= EPSILON_MM:
            wall = "west"
            overlap_start = max(ensuite.y_mm, bedroom.y_mm)
            overlap_end = min(ensuite.top, bedroom.top)
            wall_origin = ensuite.y_mm
        elif abs(ensuite.top - bedroom.y_mm) <= EPSILON_MM:
            wall = "north"
            overlap_start = max(ensuite.x_mm, bedroom.x_mm)
            overlap_end = min(ensuite.right, bedroom.right)
            wall_origin = ensuite.x_mm
        elif abs(bedroom.top - ensuite.y_mm) <= EPSILON_MM:
            wall = "south"
            overlap_start = max(ensuite.x_mm, bedroom.x_mm)
            overlap_end = min(ensuite.right, bedroom.right)
            wall_origin = ensuite.x_mm
        else:
            raise FloorplanSolveError(
                f"En-suite '{item['name']}' does not share a physical wall with bedroom '{bedroom_id}'."
            )

        overlap_length = overlap_end - overlap_start
        if overlap_length + EPSILON_MM < door_width:
            raise FloorplanSolveError(
                f"En-suite '{item['name']}' shared wall is too short for a {door_width:.0f} mm access door."
            )
        offset = overlap_start - wall_origin + (overlap_length - door_width) / 2.0
        result.append({
            "id": "ensuite-access-" + _slug(ensuite_id),
            "kind": "door",
            "preset": "Simple door",
            "width_mm": door_width,
            "height_mm": min(2100.0, wall_height_mm),
            "sill_height_mm": 0,
            "room_id": ensuite_id,
            "wall": wall,
            "offset_mm": round(offset, 3),
            "destination_room_id": bedroom_id,
            "placement_context": "internal_door",
            "dimension_status": "proposed",
        })
        existing_pairs.add(pair)
    return result



def _build_ensuite_packing_groups(
    items: list[dict[str, Any]],
    minimum_access_wall_mm: float,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Pack each bedroom/en-suite pair as a measured compound rectangle.

    The compound rectangle is then split into two non-overlapping room
    rectangles with equal shared-wall length. This reserves physical access
    before other rooms fragment the remaining floor plate.
    """
    by_id={item["id"]:item for item in items}
    ensuites_by_bedroom: dict[str,list[dict[str,Any]]]={}
    for item in items:
        bedroom_id=item.get("ensuite_for_room_id")
        if bedroom_id is not None:
            ensuites_by_bedroom.setdefault(str(bedroom_id),[]).append(item)

    grouped_ids=set()
    grouped_items=[]
    expansions={}
    for bedroom_id,ensuites in ensuites_by_bedroom.items():
        bedroom=by_id.get(bedroom_id)
        if bedroom is None or bedroom.get("space_type") not in {"bedroom","master_bedroom"}:
            raise FloorplanSolveError("An en-suite pair must resolve to a source-identified bedroom.")
        if len(ensuites)!=1:
            raise FloorplanSolveError(
                "A bedroom with multiple linked en-suites needs an explicit multi-door layout; automatic packing will not guess."
            )
        ensuite=ensuites[0]
        extra_bedroom_adjacencies=set(bedroom.get("must_be_adjacent_to",[]))
        extra_ensuite_adjacencies=set(ensuite.get("must_be_adjacent_to",[]))-{bedroom_id}
        if extra_bedroom_adjacencies or extra_ensuite_adjacencies:
            raise FloorplanSolveError(
                "This en-suite pair has additional adjacency constraints; resolve those room relationships before automatic packing."
            )

        min_depth=max(
            float(bedroom["minimum_depth_mm"]),
            float(ensuite["minimum_depth_mm"]),
            minimum_access_wall_mm,
        )
        bedroom_area=float(bedroom["area_m2"])*1_000_000.0
        ensuite_area=float(ensuite["area_m2"])*1_000_000.0
        max_depth=min(
            bedroom_area/float(bedroom["minimum_width_mm"]),
            ensuite_area/float(ensuite["minimum_width_mm"]),
        )
        if min_depth>max_depth+EPSILON_MM:
            raise FloorplanSolveError(
                f"En-suite '{ensuite['name']}' and bedroom '{bedroom['name']}' cannot retain their minimum room widths and a {minimum_access_wall_mm:.0f} mm shared access wall."
            )

        common_depth=min(
            max(float(bedroom["base_depth_mm"]),float(ensuite["base_depth_mm"])),
            max_depth,
        )
        common_depth=max(min_depth,common_depth)
        bedroom_width=bedroom_area/common_depth
        ensuite_width=ensuite_area/common_depth
        group_id="__ensuite_pair__"+bedroom_id
        if group_id in by_id:
            raise FloorplanSolveError("Internal en-suite packing group ID conflicts with a room ID.")
        grouped_items.append({
            "id":group_id,
            "name":bedroom["name"]+" + "+ensuite["name"],
            "kind":"packing_group",
            "space_type":"packing_group",
            "area_m2":float(bedroom["area_m2"])+float(ensuite["area_m2"]),
            "preferred_aspect_ratio":(bedroom_width+ensuite_width)/common_depth,
            "base_width_mm":bedroom_width+ensuite_width,
            "base_depth_mm":common_depth,
            "must_be_adjacent_to":[],
        })
        expansions[group_id]={
            "bedroom_id":bedroom_id,
            "ensuite_id":ensuite["id"],
            "bedroom_width_mm":bedroom_width,
            "ensuite_width_mm":ensuite_width,
            "common_depth_mm":common_depth,
            "group_width_mm":bedroom_width+ensuite_width,
        }
        grouped_ids.update({bedroom_id,ensuite["id"]})

    for item in items:
        if item["id"] in grouped_ids:
            continue
        if any(
            target_id in grouped_ids
            for target_id in item.get("must_be_adjacent_to",[])
        ):
            raise FloorplanSolveError(
                "Another room references a bedroom/en-suite pair that is being packed as one group; resolve the exact adjacency before automatic packing."
            )
        grouped_items.append(item)
    return grouped_items,expansions


def _expand_ensuite_packing_groups(
    packed: Mapping[str,Rect],
    expansions: Mapping[str,dict[str,Any]],
) -> dict[str,Rect]:
    """Expand packed compound boxes into exact bedroom and en-suite rectangles."""
    expanded={}
    for item_id,rect in packed.items():
        detail=expansions.get(item_id)
        if detail is None:
            expanded[item_id]=rect
            continue
        base_width=float(detail["group_width_mm"])
        common_depth=float(detail["common_depth_mm"])
        bedroom_width=float(detail["bedroom_width_mm"])
        ensuite_width=float(detail["ensuite_width_mm"])
        if abs(rect.width_mm-base_width)<=EPSILON_MM and abs(rect.depth_mm-common_depth)<=EPSILON_MM:
            expanded[detail["bedroom_id"]]=Rect(rect.x_mm,rect.y_mm,bedroom_width,common_depth)
            expanded[detail["ensuite_id"]]=Rect(rect.x_mm+bedroom_width,rect.y_mm,ensuite_width,common_depth)
        elif abs(rect.width_mm-common_depth)<=EPSILON_MM and abs(rect.depth_mm-base_width)<=EPSILON_MM:
            expanded[detail["bedroom_id"]]=Rect(rect.x_mm,rect.y_mm,common_depth,bedroom_width)
            expanded[detail["ensuite_id"]]=Rect(rect.x_mm,rect.y_mm+bedroom_width,common_depth,ensuite_width)
        else:
            raise FloorplanSolveError("A packed en-suite compound rectangle could not be reconciled to its measured room areas.")
    return expanded



def _automatic_exterior_window_openings(
    items: list[dict[str, Any]],
    placements: Mapping[str, Rect],
    existing_openings: list[Mapping[str, Any]],
    envelope_width_mm: float,
    envelope_depth_mm: float,
    spec: Mapping[str, Any],
    wall_height_mm: float,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Propose residential windows on measured exterior wall runs only.

    This applies NextAI's default room-window preference, not building-code
    dimensions. Existing user openings, corners and other openings reserve
    physical wall intervals. Rooms without a usable external wall remain
    explicitly unresolved; no window is invented on a partition.
    """
    openings = [dict(opening) for opening in existing_openings]
    building_type = str(spec.get("building_type") or "residential").strip().casefold()
    if building_type not in {"residential", "mixed_use", "mixed-use"}:
        return openings, {
            "status": "not_applicable",
            "automatic_window_count": 0,
            "rooms_with_existing_exterior_windows": [],
            "rooms_with_approved_no_window_exceptions": [],
            "rooms_without_a_usable_exterior_window_run": [],
        }

    room_by_id = {item["id"]: item for item in items if item["kind"] == "room"}
    approved_exception_ids: set[str] = set()
    approved_exception_names: set[str] = set()
    raw_exceptions = spec.get("window_exceptions") or []
    for exception in raw_exceptions:
        if not isinstance(exception, Mapping):
            continue
        if exception.get("explicit_user_approval") is True:
            room_id = str(exception.get("room_id") or "").strip()
            room_name = str(exception.get("room_name") or "").strip().casefold()
            if room_id:
                approved_exception_ids.add(room_id)
            elif room_name:
                approved_exception_names.add(room_name)
    for item in room_by_id.values():
        exception = item.get("window_exception")
        if (
            isinstance(exception, Mapping)
            and exception.get("explicit_user_approval") is True
            and len(str(exception.get("reason") or "").strip()) >= 8
            and len(str(exception.get("ventilation_or_daylight_basis_reference") or "").strip()) >= 3
        ):
            approved_exception_ids.add(item["id"])

    existing_exterior_rooms: set[str] = set()
    blocked_intervals: dict[tuple[str, float], list[tuple[float, float, str]]] = {}
    for opening in openings:
        room_id = str(opening.get("room_id") or "")
        room = room_by_id.get(room_id)
        if room is None:
            continue
        wall = str(opening.get("wall") or "").casefold()
        rect = placements[room_id]
        orientation = None
        coordinate = None
        origin = None
        edge_length = None
        if wall == "south" and abs(rect.y_mm) <= 1.0:
            orientation, coordinate, origin, edge_length = "horizontal", 0.0, rect.x_mm, rect.width_mm
        elif wall == "north" and abs(rect.top - envelope_depth_mm) <= 1.0:
            orientation, coordinate, origin, edge_length = "horizontal", envelope_depth_mm, rect.x_mm, rect.width_mm
        elif wall == "west" and abs(rect.x_mm) <= 1.0:
            orientation, coordinate, origin, edge_length = "vertical", 0.0, rect.y_mm, rect.depth_mm
        elif wall == "east" and abs(rect.right - envelope_width_mm) <= 1.0:
            orientation, coordinate, origin, edge_length = "vertical", envelope_width_mm, rect.y_mm, rect.depth_mm
        if orientation is None:
            continue
        start = origin + float(opening.get("offset_mm") or 0.0)
        end = start + float(opening.get("width_mm") or 0.0)
        key = (orientation, round(float(coordinate), 3))
        blocked_intervals.setdefault(key, []).append((start, end, str(opening.get("id") or "existing-opening")))
        if str(opening.get("kind") or "").casefold() == "window":
            existing_exterior_rooms.add(room_id)

    general_defaults = spec.get("residential_window_defaults") or {}
    sanitary_defaults = spec.get("sanitary_window_defaults") or {}
    if not isinstance(general_defaults, Mapping) or not isinstance(sanitary_defaults, Mapping):
        raise FloorplanSolveError("Residential and sanitary window overrides must be objects.")
    _, _, catalogue = _load_space_profiles()
    placement_policy = catalogue["solver_window_placement_policy"]
    corner_clearance = _number(
        spec.get("window_corner_clearance_mm", placement_policy["default_corner_clearance_mm"]),
        "window_corner_clearance_mm", minimum=0
    )
    opening_clearance = _number(
        spec.get("window_to_opening_clearance_mm", placement_policy["default_window_to_opening_clearance_mm"]),
        "window_to_opening_clearance_mm", minimum=0
    )

    generated = []
    unresolved = []
    exceptions = []
    side_order = ("south", "north", "east", "west")

    for room_id, item in room_by_id.items():
        name = str(item["name"])
        lowered = name.casefold()
        space_type = str(item["space_type"]).casefold()
        if space_type in {"stair", "lift", "corridor", "shaft", "void"}:
            continue
        if room_id in existing_exterior_rooms:
            continue
        if room_id in approved_exception_ids or lowered in approved_exception_names:
            exceptions.append(room_id)
            continue

        proposal = item.get("window_proposal")
        if not isinstance(proposal, Mapping):
            unresolved.append({
                "room_id": room_id,
                "room_name": name,
                "reason": "the room profile has no versioned window proposal; supply a project-confirmed window proposal or an approved no-window exception",
            })
            continue
        # Legacy named overrides remain supported only as explicit project inputs.
        # Which override group applies comes from the typed proposal ID, never room-name guessing.
        proposal_id = str(proposal.get("proposal_id") or "")
        override_group = sanitary_defaults if proposal_id == "legacy_sanitary_window" else general_defaults
        explicit_proposal_override = spec.get("window_proposal_overrides") or {}
        if not isinstance(explicit_proposal_override, Mapping):
            raise FloorplanSolveError("window_proposal_overrides must be a profile/proposal-keyed object.")
        proposal_override = explicit_proposal_override.get(proposal_id, {})
        if not isinstance(proposal_override, Mapping):
            raise FloorplanSolveError(f"window_proposal_overrides.{proposal_id} must be an object.")
        resolved_proposal = {
            **dict(proposal),
            **dict(override_group),
            **dict(proposal_override),
        }
        window_width = _number(resolved_proposal.get("width_mm"), f"{room_id}.window_width_mm", minimum=1.0)
        window_height = _number(resolved_proposal.get("height_mm"), f"{room_id}.window_height_mm", minimum=1.0)
        sill_height = _number(resolved_proposal.get("sill_height_mm"), f"{room_id}.window_sill_height_mm", minimum=0.0)
        preset = str(resolved_proposal.get("preset") or "").strip()
        if not preset:
            raise FloorplanSolveError(f"{room_id} window proposal must identify its window preset.")
        privacy = (
            str(resolved_proposal.get("privacy_strategy")).casefold()
            if resolved_proposal.get("privacy_strategy") else None
        )
        has_project_override = bool(proposal_override or override_group or item.get("window_proposal_source") == "room_project_supplied")
        proposal_source = (
            "project_window_proposal_override" if proposal_override or override_group
            else item.get("window_proposal_source")
        )
        # A project override must not inherit the profile's legacy-draft label.
        # An explicitly supplied value_status remains authoritative, but cannot
        # convert a proposal into an approved or code-verified opening.
        explicit_override_status = (
            proposal_override.get("value_status")
            if isinstance(proposal_override, Mapping) and proposal_override.get("value_status")
            else (override_group.get("value_status") if override_group.get("value_status") else None)
        )
        proposal_status = str(
            explicit_override_status
            or ("project_supplied_unreviewed" if has_project_override
                else resolved_proposal.get("value_status") or "legacy_draft_design_proposal_unreviewed")
        )
        if resolved_proposal.get("dimension_status") != "proposed":
            proposal_status = "project_supplied_not_yet_professionally_verified"
        if sill_height + window_height > wall_height_mm + 1e-6:
            unresolved.append({
                "room_id": room_id,
                "room_name": name,
                "reason": "selected window sill and height exceed the available wall height",
            })
            continue

        rect = placements[room_id]
        candidates = []
        for wall in side_order:
            if wall == "south" and abs(rect.y_mm) <= 1.0:
                orientation, coordinate, origin, edge_length = "horizontal", 0.0, rect.x_mm, rect.width_mm
            elif wall == "north" and abs(rect.top - envelope_depth_mm) <= 1.0:
                orientation, coordinate, origin, edge_length = "horizontal", envelope_depth_mm, rect.x_mm, rect.width_mm
            elif wall == "west" and abs(rect.x_mm) <= 1.0:
                orientation, coordinate, origin, edge_length = "vertical", 0.0, rect.y_mm, rect.depth_mm
            elif wall == "east" and abs(rect.right - envelope_width_mm) <= 1.0:
                orientation, coordinate, origin, edge_length = "vertical", envelope_width_mm, rect.y_mm, rect.depth_mm
            else:
                continue

            if edge_length < window_width + 2 * corner_clearance - 1e-6:
                continue
            key = (orientation, round(float(coordinate), 3))
            start_limit = float(origin) + corner_clearance
            end_limit = float(origin) + float(edge_length) - corner_clearance
            occupied = blocked_intervals.get(key, [])
            free_segments = []
            cursor = start_limit
            for block_start, block_end, _ in sorted(occupied):
                protected_start = block_start - opening_clearance
                protected_end = block_end + opening_clearance
                if protected_end <= cursor + 1e-6 or protected_start >= end_limit - 1e-6:
                    continue
                if protected_start - cursor >= window_width - 1e-6:
                    free_segments.append((cursor, min(protected_start, end_limit)))
                cursor = max(cursor, protected_end)
                if cursor >= end_limit - 1e-6:
                    break
            if end_limit - cursor >= window_width - 1e-6:
                free_segments.append((cursor, end_limit))

            for segment_start, segment_end in free_segments:
                available = segment_end - segment_start
                if available + 1e-6 < window_width:
                    continue
                if orientation == "horizontal":
                    offset = segment_start - origin + (available - window_width) / 2
                else:
                    offset = segment_start - origin + (available - window_width) / 2
                preferred = item.get("preferred_window_wall")
                preference_penalty = 0 if not preferred or preferred == wall else 1
                candidates.append((
                    preference_penalty,
                    -available,
                    side_order.index(wall),
                    wall,
                    round(offset, 3),
                    orientation,
                    coordinate,
                    window_width,
                ))

        preferred = item.get("preferred_window_wall")
        if preferred:
            candidates = [candidate for candidate in candidates if candidate[3] == preferred]
        if not candidates:
            unresolved.append({
                "room_id": room_id,
                "room_name": name,
                "reason": (
                    f"no measured exterior wall run can host a {window_width:.0f} mm window "
                    "with the configured corner/opening clearances"
                ),
            })
            continue

        choice = min(candidates)
        _, _, _, wall, offset, orientation, coordinate, chosen_width = choice
        opening_id = "auto-window-" + _slug(room_id)
        generated_opening = {
            "id": opening_id,
            "kind": "window",
            "preset": preset,
            "width_mm": chosen_width,
            "height_mm": window_height,
            "sill_height_mm": sill_height,
            "room_id": room_id,
            "wall": wall,
            "offset_mm": offset,
            "dimension_status": "proposed",
            "proposal_id": proposal_id,
            "proposal_source": proposal_source,
            "proposal_status": proposal_status,
            "placement_source": "automatic_measured_exterior_wall_placement",
            "privacy_strategy": privacy,
        }
        generated.append(generated_opening)
        openings.append(generated_opening)
        origin_key = (orientation, round(float(coordinate), 3))
        start_global = (placements[room_id].x_mm if orientation == "horizontal" else placements[room_id].y_mm) + offset
        blocked_intervals.setdefault(origin_key, []).append((
            start_global,
            start_global + chosen_width,
            opening_id,
        ))

    report = {
        "status": "proposed_with_unresolved_rooms" if unresolved else "all_required_rooms_have_window_or_approved_exception",
        "automatic_window_count": len(generated),
        "rooms_with_existing_exterior_windows": sorted(existing_exterior_rooms),
        "rooms_with_approved_no_window_exceptions": sorted(exceptions),
        "rooms_without_a_usable_exterior_window_run": unresolved,
        "design_dimensions_basis": "Versioned Next3D room-profile window proposals. Legacy dimensions and placement clearances are unreviewed non-statutory proposals; confirm project dimensions and applicable daylight, ventilation, fire-safety, privacy and planning requirements.",
        "window_placement_policy": {
            "schema_version": placement_policy.get("schema_version"),
            "value_status": placement_policy.get("value_status"),
            "statutory": placement_policy.get("statutory"),
            "requires_project_confirmation": placement_policy.get("requires_project_confirmation"),
            "corner_clearance_mm": corner_clearance,
            "corner_clearance_source": "project_supplied" if "window_corner_clearance_mm" in spec else "next3d_legacy_draft_solver_policy_unconfirmed",
            "window_to_opening_clearance_mm": opening_clearance,
            "window_to_opening_clearance_source": "project_supplied" if "window_to_opening_clearance_mm" in spec else "next3d_legacy_draft_solver_policy_unconfirmed",
        },
        "window_proposals_used": [
            {
                "room_id": opening["room_id"],
                "proposal_id": opening.get("proposal_id"),
                "proposal_source": opening.get("proposal_source"),
                "proposal_status": opening.get("proposal_status"),
                "width_mm": opening["width_mm"],
                "height_mm": opening["height_mm"],
                "sill_height_mm": opening["sill_height_mm"],
                "privacy_strategy": opening.get("privacy_strategy"),
            }
            for opening in generated
        ],
    }
    return openings, report

def solve_floorplan(spec: Mapping[str, Any]) -> dict[str, Any]:
    """Create an internal Next3D rectangular concept layout from a profiled space programme.

    This v1 solver is limited to rectangular plates/zones. The versioned profile
    catalogue supplies room proportions and functional guidance; complex polygon
    and curved geometry must use the semantic building-model v2 path.
    """
    if not isinstance(spec, Mapping):
        raise FloorplanSolveError("Floorplan request must be an object.")
    plate = spec.get("floor_plate")
    if not isinstance(plate, Mapping):
        raise FloorplanSolveError("floor_plate with width_mm and depth_mm is required.")
    if plate.get("geometry") is not None:
        # Imported lazily to avoid a cycle: the polygon planner reuses the
        # rectangular packer's deterministic search and profile preparation.
        from polygon_floorplate_solver import solve_polygon_floorplate
        return solve_polygon_floorplate(spec)
    width = _number(plate.get("width_mm"), "floor_plate.width_mm", minimum=1500.0)
    depth = _number(plate.get("depth_mm"), "floor_plate.depth_mm", minimum=1500.0)
    try:
        items, budget = _prepare_items(spec, width, depth)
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
    access_policy = _load_solver_access_policy()
    access_width_value = spec.get(
        "minimum_shared_wall_for_access_mm",
        access_policy["default_minimum_shared_wall_mm"],
    )
    access_width_source = (
        "user_or_project_supplied"
        if "minimum_shared_wall_for_access_mm" in spec
        else "next3d_legacy_draft_solver_policy_unconfirmed"
    )
    access_width = _number(
        access_width_value, "minimum_shared_wall_for_access_mm", minimum=1.0
    )
    ensuite_door_width = _number(
        spec.get("ensuite_door_width_mm", access_policy["default_ensuite_door_width_mm"]),
        "ensuite_door_width_mm", minimum=1.0
    )
    ensuite_door_width_source = (
        "user_or_project_supplied" if "ensuite_door_width_mm" in spec
        else "next3d_legacy_draft_solver_policy_unconfirmed"
    )
    ensuite_pair_access_width = max(access_width, ensuite_door_width)

    # Place each en-suite immediately after its served bedroom. This reserves
    # the required shared wall and door corridor before unrelated rooms fragment
    # the remaining floor plate. The alternatives below retain deterministic
    # area/shape/reserve priorities for the other spaces.
    ensuites_by_bedroom: dict[str, list[dict[str, Any]]] = {}
    for item in items:
        served_id = item.get("ensuite_for_room_id")
        if served_id is not None:
            ensuites_by_bedroom.setdefault(str(served_id), []).append(item)

    def with_access_pairs(base_order: list[dict[str, Any]]) -> list[dict[str, Any]]:
        ordered: list[dict[str, Any]] = []
        added: set[str] = set()
        for item in base_order:
            if item["id"] in added:
                continue
            ordered.append(item)
            added.add(item["id"])
            for ensuite in sorted(
                ensuites_by_bedroom.get(item["id"], []),
                key=lambda candidate: candidate["id"],
            ):
                if ensuite["id"] not in added:
                    ordered.append(ensuite)
                    added.add(ensuite["id"])
        return ordered

    # Bedroom/en-suite pairs consume one measured packing envelope and are
    # expanded back to two exact-area rooms after placement.
    try:
        packing_items, ensuite_expansions = _build_ensuite_packing_groups(items, ensuite_pair_access_width)
    except FloorplanSolveError as exc:
        return {
            "schema_version": SCHEMA_VERSION,
            "status": "GEOMETRIC_PACKING_FAILED",
            "floor_plate": {"width_mm": width, "depth_mm": depth},
            "area_budget": budget,
            "placements": [],
            "automatic_room_resizing": False,
            "reason": str(exc),
        }

    # Try several deterministic orders; paired bathrooms retain the shared wall.
    orderings = [
        sorted(packing_items, key=lambda item: (item["id"] != entry_id, -item["area_m2"], item["id"])),
        sorted(packing_items, key=lambda item: (
            item["id"] != entry_id,
            -max(item["base_width_mm"], item["base_depth_mm"]),
            item["id"],
        )),
        sorted(packing_items, key=lambda item: (
            item["id"] != entry_id,
            0 if item["kind"] == "spatial_reserve" else 1,
            -item["area_m2"],
            item["id"],
        )),
    ]
    candidates = []
    for ordering in orderings:
        packed = _pack(ordering, width, depth, access_width)
        if packed is None:
            continue
        placements = _expand_ensuite_packing_groups(packed, ensuite_expansions)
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
    dimension_guideline_warnings = []
    item_by_id = {item["id"]: item for item in items}
    for item_id, rect in sorted(placements.items()):
        item = item_by_id[item_id]
        layout_area = round(rect.area_m2, 4)
        preferred_dimensions = item.get("preferred_clear_dimensions_mm")
        dimension_guideline_warning = None
        if isinstance(preferred_dimensions, Mapping):
            preferred_width = preferred_dimensions.get("width")
            preferred_depth = preferred_dimensions.get("depth")
            if preferred_width is not None and preferred_depth is not None:
                normal_fit = rect.width_mm >= float(preferred_width) and rect.depth_mm >= float(preferred_depth)
                rotated_fit = rect.width_mm >= float(preferred_depth) and rect.depth_mm >= float(preferred_width)
                if not (normal_fit or rotated_fit):
                    dimension_guideline_warning = (
                        f"{item_id} is smaller than the preferred clear dimensions in its draft room profile "
                        f"({float(preferred_width):g} × {float(preferred_depth):g} mm)."
                    )
                    dimension_guideline_warnings.append(dimension_guideline_warning)
        placement_records.append({
            "id": item_id, "name": item["name"], "kind": item["kind"],
            "space_type": item["space_type"],
            "x_mm": round(rect.x_mm, 3), "y_mm": round(rect.y_mm, 3),
            "width_mm": round(rect.width_mm, 3), "depth_mm": round(rect.depth_mm, 3),
            "area_m2": layout_area,
            "target_area_m2": item["area_m2"],
            "target_area_source": item.get("area_source"),
            "room_profile_id": item.get("profile_id"),
            "recommended_area_range_m2": item.get("recommended_area_range_m2"),
            "area_guideline_warning": item.get("area_guideline_warning"),
            "dimension_guideline_warning": dimension_guideline_warning,
            "preferred_clear_dimensions_mm": item.get("preferred_clear_dimensions_mm"),
            "minimum_clear_dimensions_mm": {
                "width": item["minimum_width_mm"],
                "depth": item["minimum_depth_mm"],
            } if item["kind"] == "room" else None,
            "minimum_clear_dimensions_source": {
                "width": item["minimum_width_source"],
                "depth": item["minimum_depth_source"],
            } if item["kind"] == "room" else None,
            "furniture_equipment": item.get("furniture_equipment", []),
            "layout_guidance": item.get("layout_guidance", []),
            "clearance_targets": item.get("clearance_targets", []),
            "profile_relationships": item.get("profile_relationships", {}),
            "opening_guidance": item.get("opening_guidance", {}),
            "service_requirements": item.get("service_requirements", []),
            "quality_checks": item.get("quality_checks", []),
            "actual_aspect_ratio": round(rect.width_mm / rect.depth_mm, 4),
            **({
                "area_annotation": {
                    "text": f"{item['name']} — {layout_area:.2f} m²",
                    "area_value_m2": layout_area,
                    "area_measurement_basis": "rectangular_space_allocation_area",
                    "measurement_status": "layout_area_estimate",
                    "native_net_room_area_m2": None,
                    "native_net_area_status": "pending_next3d_wall_offset_and_room_boundary_calculation",
                    "annotation_anchor_mm": [
                        round(rect.x_mm + rect.width_mm / 2, 3),
                        round(rect.y_mm + rect.depth_mm / 2, 3),
                    ],
                }
            } if item["kind"] == "room" else {}),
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
        "envelope": {"width_mm": width, "depth_mm": depth},
        "wall_height_mm": spec.get("wall_height_mm", 3000),
        "wall_thickness_mm": spec.get("wall_thickness_mm", 200),
        "window_exceptions": list(spec.get("window_exceptions") or []),
        "rooms": [
            {
                "id": item["id"],
                "name": item["name"],
                "space_type": item["space_type"],
                "is_entry": item["id"] == entry_id,
                "target_area_m2": item["area_m2"],
                # Only relationships already achieved by the candidate geometry
                # are sent into the strict floor-plan contract. Unmet programme
                # requirements remain in unmet_required_adjacencies below and
                # keep the overall candidate in review status; they must not be
                # converted into a false geometric adjacency.
                "adjacent_to": [
                    adjacent_id for adjacent_id in item["must_be_adjacent_to"]
                    if adjacent_id in placements
                    and _shared_wall(placements[item["id"]], placements[adjacent_id]) >= access_width
                ],
                **({"ensuite_for_room_id": item["ensuite_for_room_id"]}
                   if item.get("ensuite_for_room_id") is not None else {}),
                **({"window_exception": item["window_exception"]}
                   if item.get("window_exception") is not None else {}),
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
        "openings": [],
    }
    ensuite_openings = _ensuite_internal_door_openings(
        items,
        placements,
        list(spec.get("openings") or []),
        ensuite_door_width,
        _number(spec.get("wall_height_mm", 3000), "wall_height_mm", minimum=2000),
    )
    native_plan_input["openings"], automatic_window_report = _automatic_exterior_window_openings(
        items,
        placements,
        ensuite_openings,
        width,
        depth,
        spec,
        _number(spec.get("wall_height_mm", 3000), "wall_height_mm", minimum=2000),
    )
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

    window_policy = native_plan["residential_window_policy"]
    window_policy_complete = window_policy.get("status") in {"complete", "not_applicable"}
    final_status = (
        status if status != "PASS" or window_policy_complete
        else "CONCEPT_LAYOUT_REQUIRES_REVIEW"
    )

    exterior_wall_count = sum(item["kind"] == "exterior" for item in native_walls)
    if exterior_wall_count != 4:
        return {
            "schema_version": SCHEMA_VERSION,
            "status": "NATIVE_WALL_TOPOLOGY_FAILED",
            "floor_plate": {"width_mm": width, "depth_mm": depth},
            "area_budget": budget,
            "placements": placement_records,
            "automatic_room_resizing": False,
            "reason": f"Expected one four-sided external perimeter; produced {exterior_wall_count} exterior segments.",
        }

    room_area_annotations = [
        {
            "room_id": item["id"],
            "text": item["area_annotation"]["text"],
            "area_value_m2": item["area_annotation"]["area_value_m2"],
            "area_measurement_basis": item["area_annotation"]["area_measurement_basis"],
            "measurement_status": item["area_annotation"]["measurement_status"],
            "native_net_room_area_m2": item["area_annotation"]["native_net_room_area_m2"],
            "native_net_area_status": item["area_annotation"]["native_net_area_status"],
            "annotation_anchor_mm": item["area_annotation"]["annotation_anchor_mm"],
        }
        for item in placement_records if item["kind"] == "room"
    ]

    return {
        "schema_version": SCHEMA_VERSION,
        "status": final_status,
        "layout_kind": "rectangular_concept_layout",
        "floor_plate": {"width_mm": width, "depth_mm": depth, "entry_side": entry_side},
        "area_budget": {
            **{key: round(value, 4) if isinstance(value, (int, float)) else value
               for key, value in budget.items() if key != "distributed_reserves_m2"},
            "distributed_reserves_m2": budget["distributed_reserves_m2"],
            "unallocated_after_all_room_and_reserve_targets_m2": round(budget["remaining_area_m2"], 4),
            "geometric_remainder_after_placed_rooms_and_zones_m2": round(geometric_remainder, 4),
        },
        "placements": placement_records,
        "room_profile_catalogue_version": "nextai.architectural-space-program-catalogue.v1",
        "room_profile_area_defaults_are_unconfirmed_guidance": True,
        "room_profile_guideline_warnings": [
            item["area_guideline_warning"] for item in placement_records
            if item.get("area_guideline_warning")
        ],
        "workspace_target": "Next3D_internal_architectural_workspace",
        "external_cad_bim_execution": False,
        "workspace_floor_plan_model": native_plan,
        "workspace_wall_geometry": native_walls,
        "workspace_status": "READY_FOR_WORKSPACE_REVIEW" if final_status == "PASS" and window_policy_complete else "PREVIEW_ONLY_REVIEW_REQUIRED",
        "workspace_room_profiles": [
            {
                "room_id": item["id"],
                "profile_id": item.get("profile_id"),
                "target_area_m2": item.get("area_m2"),
                "target_area_source": item.get("area_source"),
                "furniture_equipment": item.get("furniture_equipment", []),
                "layout_guidance": item.get("layout_guidance", []),
                "clearance_targets": item.get("clearance_targets", []),
                "relationships": item.get("profile_relationships", {}),
                "opening_guidance": item.get("opening_guidance", {}),
                "service_requirements": item.get("service_requirements", []),
                "quality_checks": item.get("quality_checks", []),
            }
            for item in items if item["kind"] == "room"
        ],
        "dimension_guideline_warnings": dimension_guideline_warnings,
        "room_area_annotations": room_area_annotations,
        "room_area_annotation_rule": (
            "Place each room's name and computed rectangular layout area at the room-box centre. "
            "This is not a final net internal area; replace it with native room area after wall "
            "geometry is created and read back from the host."
        ),
        "native_floor_plan_contract": native_plan,
        "native_wall_segments": native_walls,
        "wall_topology": {
            "external_wall_segment_count": exterior_wall_count,
            "internal_partition_segment_count": sum(item["kind"] == "partition" for item in native_walls),
            "room_rectangles_are_space_bounds_not_closed_wall_boxes": True,
            "one_external_envelope_only": True,
            "shared_internal_boundaries_are_deduplicated": True,
            "geometry_rule": (
                "Build the four-sided external perimeter once. Create interior partitions "
                "only on room-space boundaries inside that perimeter, and emit each shared "
                "collinear boundary once. Never draw a closed wall rectangle around every room."
            ),
        },
        "next3d_workspace_status": (
            "READY_FOR_WORKSPACE_REVIEW"
            if final_status == "PASS" and window_policy_complete
            else "PREVIEW_ONLY_REVIEW_REQUIRED"
        ),
        "native_floor_plan_status": "LEGACY_FIELD_NOT_USED_FOR_WORKSPACE_CONSTRUCTION",
        "window_placement": automatic_window_report,
        "shared_wall_adjacencies": adjacency,
        "required_adjacency_checks": required_pairs,
        "entry_access": {
            "entry_room_id": entry_id or None, "entry_side": entry_side,
            "entry_touches_requested_exterior_edge": bool(entry_touches),
            "all_placed_spaces_reachable_through_shared_walls": bool(all_reachable),
            "reachable_space_ids": reachable, "unreachable_space_ids": unreachable,
            "minimum_shared_wall_for_access_mm": access_width,
            "minimum_shared_wall_for_access_source": access_width_source,
            "access_policy_status": access_policy.get("value_status"),
            "access_policy_statutory": access_policy.get("statutory"),
            "ensuite_door_width_mm": ensuite_door_width,
            "ensuite_door_width_source": ensuite_door_width_source,
        },
        "unmet_required_adjacencies": missing_required,
        "automatic_room_resizing": False,
        "requires_user_approval_for_reallocation": True,
        "needs_architectural_review": True,
        "scope_limitations": [
            "Room and spatial-reserve rectangles are conceptual placement zones, not wall-centreline construction geometry.",
            "Distributed wall/partition/structure reserves are counted in area but are not represented as room-shaped objects.",
            "Exterior windows are proposed only on measured envelope-side wall runs; local daylight, ventilation, fire escape, accessibility and planning compliance still require review.",
            "Room-function profiles are draft, non-statutory design guidance and require project/user confirmation; they are not building-code minimums.",
            "This v1 rectangle packer remains limited to rectangular floor plates and room zones. Complex v2 geometry must use the universal polygon/curve workspace solver.",
            "Door swings, structure and MEP routing are not validated by this packer.",
            "A PASS means the rectangular area/adjacency/access tests passed; it is not a code-compliance or construction approval.",
        ],
    }
