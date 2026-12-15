"""Controlled upper-floor seeding from an approved ground-floor plan.

This is an architectural workflow helper, not a structural design engine.
It copies the approved plan as a starting point, preserves the stair core as
vertical-circulation metadata, applies explicit edits, and requires review.
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any, Mapping

from floorplan_contract import validate_floor_plan, FloorPlanError


class MultiStoreyWorkflowError(ValueError):
    pass


STAIR_TOKENS = ("stair", "staircase", "stairwell")


def create_upper_floor_seed(
    ground_floor: Mapping[str, Any],
    *,
    ground_floor_approved: bool,
    upper_floor_id: str,
    upper_floor_name: str = "First Floor",
    strategy: str = "duplicate_ground_floor_then_edit",
    room_overrides: Mapping[str, Mapping[str, Any]] | None = None,
    remove_room_ids: list[str] | None = None,
    add_rooms: list[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Duplicate an approved plan while reserving the same stairwell opening.

    Room coordinates are copied in millimetres. Any changed rooms are marked
    proposed. The stairwell is emitted as circulation metadata rather than a
    normal room so the building-level route validator can check it separately.
    """
    if ground_floor_approved is not True:
        raise MultiStoreyWorkflowError("Approve the ground-floor layout before deriving an upper floor.")
    if strategy not in {"duplicate_ground_floor_then_edit", "new_layout_same_footprint"}:
        raise MultiStoreyWorkflowError("Choose duplicate_ground_floor_then_edit or new_layout_same_footprint.")
    if not str(upper_floor_id).strip() or not str(upper_floor_name).strip():
        raise MultiStoreyWorkflowError("The upper floor needs a unique ID and name.")

    try:
        base = validate_floor_plan(ground_floor)
    except FloorPlanError as exc:
        raise MultiStoreyWorkflowError("Ground-floor plan is invalid: " + str(exc)) from exc

    stair_rooms = [
        room for room in base["rooms"]
        if any(token in (room["id"] + " " + room["name"]).casefold() for token in STAIR_TOKENS)
    ]
    if len(stair_rooms) != 1:
        raise MultiStoreyWorkflowError(
            "The ground floor must contain exactly one clearly identified staircase/stairwell room."
        )
    stair = stair_rooms[0]
    stair_rect = deepcopy(stair["rect"])

    remove_ids = set(remove_room_ids or [])
    overrides = dict(room_overrides or {})
    rooms = []
    for room in base["rooms"]:
        if room["id"] == stair["id"] or room["id"] in remove_ids:
            continue
        copied = deepcopy(room)
        if copied["id"] in overrides:
            copied.update(deepcopy(dict(overrides[copied["id"]])))
            copied["dimension_status"] = "proposed"
        else:
            copied["dimension_status"] = "derived_from_approved_ground_floor"
        rooms.append(copied)

    existing_ids = {room["id"] for room in rooms}
    for room in add_rooms or []:
        item = deepcopy(dict(room))
        if item.get("id") in existing_ids:
            raise MultiStoreyWorkflowError("Added upper-floor room IDs must be unique.")
        item["dimension_status"] = "proposed"
        rooms.append(item)
        existing_ids.add(item.get("id"))

    if not rooms:
        raise MultiStoreyWorkflowError("Upper floor must contain at least one room apart from the stairwell.")

    candidate = {
        "schema_version": base["schema_version"],
        "units": "mm",
        "building_name": base.get("building_name", "NextAI Building"),
        "building_type": base.get("building_type", "residential"),
        "storey_name": upper_floor_name,
        "envelope": deepcopy(base["envelope"]),
        "wall_height_mm": base["wall_height_mm"],
        "wall_thickness_mm": base["wall_thickness_mm"],
        "rooms": rooms,
        "openings": deepcopy(base.get("openings", [])),
        "circulation": {
            "type": "staircase",
            "source_room_id": stair["id"],
            "footprint": stair_rect,
            "must_align_with_ground_floor": True,
            "slab_opening_required": True,
        },
        "derived_from": {
            "level_id": str(ground_floor.get("storey_id", "ground-floor")),
            "source": "approved_ground_floor",
            "strategy": strategy,
        },
        "approval_required": True,
        "dimension_status": "proposed_until_upper_floor_approval",
    }
    try:
        validated = validate_floor_plan(candidate)
    except FloorPlanError as exc:
        raise MultiStoreyWorkflowError("Upper-floor seed failed geometry validation: " + str(exc)) from exc

    # Keep the circulation and provenance fields that the base floor-plan
    # validator intentionally treats as extension metadata.
    validated.update({
        "circulation": candidate["circulation"],
        "derived_from": candidate["derived_from"],
        "approval_required": True,
        "dimension_status": candidate["dimension_status"],
        "storey_name": upper_floor_name,
    })
    return validated
