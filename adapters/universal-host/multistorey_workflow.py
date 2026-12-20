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
    upper_floor_envelope: Mapping[str, Any] | None = None,
    upper_floor_floor_plate: Mapping[str, Any] | None = None,
    upper_floor_voids: list[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Duplicate an approved plan while reserving the same stairwell opening.

    Room coordinates are copied in millimetres. Any changed rooms are marked
    proposed. The stairwell is emitted as circulation metadata rather than a
    normal room so the building-level route validator can check it separately.
    """
    if ground_floor_approved is not True:
        raise MultiStoreyWorkflowError("Approve the ground-floor layout before deriving an upper floor.")
    if strategy not in {"duplicate_ground_floor_then_edit", "new_layout_same_footprint", "independent_layout"}:
        raise MultiStoreyWorkflowError(
            "Choose duplicate_ground_floor_then_edit, new_layout_same_footprint or independent_layout."
        )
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
    if strategy != "independent_layout":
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
    elif overrides or remove_ids:
        raise MultiStoreyWorkflowError(
            "independent_layout accepts a fresh upper-floor room schedule; use add_rooms instead of ground-floor overrides/removals."
        )

    existing_ids = {room["id"] for room in rooms}
    for room in add_rooms or []:
        item = deepcopy(dict(room))
        if item.get("id") in existing_ids:
            raise MultiStoreyWorkflowError("Added upper-floor room IDs must be unique.")
        item["dimension_status"] = "proposed"
        rooms.append(item)
        existing_ids.add(item.get("id"))

    if not rooms:
        if strategy == "independent_layout":
            raise MultiStoreyWorkflowError(
                "independent_layout requires a new upper-floor room schedule in add_rooms."
            )
        raise MultiStoreyWorkflowError("Upper floor must contain at least one room apart from the stairwell.")

    envelope = deepcopy(base["envelope"])
    floor_plate = {"x_mm": 0.0, "y_mm": 0.0,
                   "width_mm": float(envelope["width_mm"]),
                   "depth_mm": float(envelope["depth_mm"])}
    if upper_floor_floor_plate is not None:
        try:
            floor_plate = {
                "x_mm": float(upper_floor_floor_plate.get("x_mm", 0)),
                "y_mm": float(upper_floor_floor_plate.get("y_mm", 0)),
                "width_mm": float(upper_floor_floor_plate["width_mm"]),
                "depth_mm": float(upper_floor_floor_plate["depth_mm"]),
            }
        except (KeyError, TypeError, ValueError) as exc:
            raise MultiStoreyWorkflowError(
                "upper_floor_floor_plate must provide numeric x_mm, y_mm, width_mm and depth_mm."
            ) from exc
        if any(value != value or value in (float("inf"), float("-inf")) for value in floor_plate.values()):
            raise MultiStoreyWorkflowError("Upper-floor floor-plate dimensions must be finite.")
        if floor_plate["x_mm"] < 0 or floor_plate["y_mm"] < 0 or floor_plate["width_mm"] <= 0 or floor_plate["depth_mm"] <= 0:
            raise MultiStoreyWorkflowError("Upper-floor floor plate needs non-negative offsets and positive dimensions.")
        envelope = {"width_mm": floor_plate["width_mm"], "depth_mm": floor_plate["depth_mm"]}
    if upper_floor_envelope is not None:
        try:
            legacy_envelope = {
                "width_mm": float(upper_floor_envelope["width_mm"]),
                "depth_mm": float(upper_floor_envelope["depth_mm"]),
            }
        except (KeyError, TypeError, ValueError) as exc:
            raise MultiStoreyWorkflowError(
                "upper_floor_envelope must provide numeric width_mm and depth_mm."
            ) from exc
        if legacy_envelope["width_mm"] <= 0 or legacy_envelope["depth_mm"] <= 0:
            raise MultiStoreyWorkflowError("Upper-floor envelope dimensions must be positive.")
        if upper_floor_floor_plate is not None and (
            abs(legacy_envelope["width_mm"] - envelope["width_mm"]) > 1e-6 or
            abs(legacy_envelope["depth_mm"] - envelope["depth_mm"]) > 1e-6
        ):
            raise MultiStoreyWorkflowError("upper_floor_envelope and upper_floor_floor_plate dimensions must agree.")
        envelope = legacy_envelope
        floor_plate["width_mm"] = envelope["width_mm"]
        floor_plate["depth_mm"] = envelope["depth_mm"]

    # A copied room schedule is expressed in the ground-floor local origin.
    # When the upper plate is shifted, translate copied room rectangles into
    # the upper plate's local coordinate system before validating the plan.
    # Independent-layout add_rooms are already authored in upper-floor local
    # coordinates and must not be translated.
    if upper_floor_floor_plate is not None and strategy != "independent_layout":
        for room in rooms:
            rect = room.get("rect")
            if isinstance(rect, Mapping):
                room["rect"] = deepcopy(dict(rect))
                room["rect"]["x_mm"] = float(rect["x_mm"]) - floor_plate["x_mm"]
                room["rect"]["y_mm"] = float(rect["y_mm"]) - floor_plate["y_mm"]
            # Grid references belong to the ground-floor coordinate system.
            # Remove them after translating the resolved rectangle.
            room.pop("grid_ref", None)

    stair_rect_upper = deepcopy(stair_rect)
    if upper_floor_floor_plate is not None:
        # Keep the stair opening aligned in world coordinates while the
        # upper floor uses its own local origin and may be shifted/set back.
        stair_rect_upper["x_mm"] -= floor_plate["x_mm"]
        stair_rect_upper["y_mm"] -= floor_plate["y_mm"]
        if stair_rect_upper["x_mm"] < -1e-6 or stair_rect_upper["y_mm"] < -1e-6:
            raise MultiStoreyWorkflowError(
                "The shifted upper-floor plate does not contain the ground-floor stair opening; provide a coordinated stair transition."
            )
    if (stair_rect_upper["x_mm"] + stair_rect_upper["width_mm"] > envelope["width_mm"] + 1e-6 or
            stair_rect_upper["y_mm"] + stair_rect_upper["depth_mm"] > envelope["depth_mm"] + 1e-6):
        raise MultiStoreyWorkflowError(
            "The upper-floor envelope must contain the aligned staircase opening; adjust the stair location or upper-floor footprint."
        )

    # Upper-floor voids represent areas without a first-floor slab, for
    # example a double-height living room or gallery overlooking the ground
    # floor. They are not rooms and must not overlap upper-floor rooms or the
    # continuing stair opening.
    voids: list[dict[str, Any]] = []
    for index, source in enumerate(upper_floor_voids or []):
        item = deepcopy(dict(source))
        void_id = str(item.get("id", "")).strip()
        void_name = str(item.get("name", "Open to below")).strip()
        rect = item.get("rect")
        if not void_id or any(existing["id"] == void_id for existing in voids):
            raise MultiStoreyWorkflowError(f"Upper-floor void {index + 1} needs a unique non-empty ID.")
        if not isinstance(rect, Mapping):
            raise MultiStoreyWorkflowError(f"Upper-floor void '{void_id}' requires a millimetre rectangle.")
        try:
            void_rect = {
                "x_mm": float(rect["x_mm"]),
                "y_mm": float(rect["y_mm"]),
                "width_mm": float(rect["width_mm"]),
                "depth_mm": float(rect["depth_mm"]),
            }
        except (KeyError, TypeError, ValueError) as exc:
            raise MultiStoreyWorkflowError(f"Upper-floor void '{void_id}' has invalid rectangle dimensions.") from exc
        if any(value != value or value in (float("inf"), float("-inf")) for value in void_rect.values()):
            raise MultiStoreyWorkflowError(f"Upper-floor void '{void_id}' dimensions must be finite.")
        if void_rect["x_mm"] < 0 or void_rect["y_mm"] < 0 or void_rect["width_mm"] <= 0 or void_rect["depth_mm"] <= 0:
            raise MultiStoreyWorkflowError(f"Upper-floor void '{void_id}' must have positive dimensions inside the envelope.")
        if (void_rect["x_mm"] + void_rect["width_mm"] > envelope["width_mm"] + 1e-6 or
                void_rect["y_mm"] + void_rect["depth_mm"] > envelope["depth_mm"] + 1e-6):
            raise MultiStoreyWorkflowError(f"Upper-floor void '{void_id}' falls outside the upper-floor envelope.")
        def overlaps_rect(other: Mapping[str, Any]) -> bool:
            overlap_x = min(
                void_rect["x_mm"] + void_rect["width_mm"],
                float(other["x_mm"]) + float(other["width_mm"]),
            ) - max(void_rect["x_mm"], float(other["x_mm"]))
            overlap_y = min(
                void_rect["y_mm"] + void_rect["depth_mm"],
                float(other["y_mm"]) + float(other["depth_mm"]),
            ) - max(void_rect["y_mm"], float(other["y_mm"]))
            return overlap_x > 1e-6 and overlap_y > 1e-6
        if overlaps_rect(stair_rect_upper):
            raise MultiStoreyWorkflowError(
                f"Upper-floor void '{void_id}' overlaps the staircase opening; model it as the stair circulation opening, not a second void."
            )
        for room in rooms:
            if overlaps_rect(room["rect"]):
                raise MultiStoreyWorkflowError(
                    f"Upper-floor void '{void_id}' overlaps room '{room['name']}'."
                )
        for previous in voids:
            if overlaps_rect(previous["rect"]):
                raise MultiStoreyWorkflowError(
                    f"Upper-floor void '{void_id}' overlaps another open-to-below area '{previous['name']}'."
                )
        voids.append({
            "id": void_id,
            "name": void_name or "Open to below",
            "rect": void_rect,
            "kind": "open_to_below",
            "dimension_status": "proposed",
            "source": "upper_floor_void_schedule",
        })

    candidate = {
        "schema_version": base["schema_version"],
        "units": "mm",
        "building_name": base.get("building_name", "NextAI Building"),
        "building_type": base.get("building_type", "residential"),
        "storey_name": upper_floor_name,
        "envelope": envelope,
        "wall_height_mm": base["wall_height_mm"],
        "wall_thickness_mm": base["wall_thickness_mm"],
        "rooms": rooms,
        "openings": deepcopy(base.get("openings", [])),
        "voids": voids,
        "circulation": {
            "type": "staircase",
            "source_room_id": stair["id"],
            "footprint": stair_rect_upper,
            "must_align_with_ground_floor": True,
            "slab_opening_required": True,
        },
        "storey_id": str(upper_floor_id),
        "derived_from": {
            "level_id": str(ground_floor.get("storey_id", "ground-floor")),
            "source": "approved_ground_floor",
            "strategy": strategy,
            "room_geometry_copied": strategy != "independent_layout",
            "upper_floor_envelope_independent": upper_floor_envelope is not None or upper_floor_floor_plate is not None,
        "upper_floor_plate_offset_independent": upper_floor_floor_plate is not None,
        },
        "approval_required": True,
        "dimension_status": "proposed_until_upper_floor_approval",
    }
    # The single-storey validator treats plot + floor_plate as a paired
    # site-fit contract. A multi-storey floor_plate can also be local storey
    # metadata when no measured plot was supplied, so only pass the pair when
    # the ground-floor brief actually contains a validated plot.
    if base.get("plot") is not None:
        candidate["plot"] = deepcopy(base["plot"])
        candidate["floor_plate"] = floor_plate
    try:
        validated = validate_floor_plan(candidate)
    except FloorPlanError as exc:
        raise MultiStoreyWorkflowError("Upper-floor seed failed geometry validation: " + str(exc)) from exc

    # Keep the circulation and provenance fields that the base floor-plan
    # validator intentionally treats as extension metadata.
    validated.update({
        "circulation": candidate["circulation"],
        "derived_from": candidate["derived_from"],
        "floor_plate": candidate.get("floor_plate", floor_plate),
        "approval_required": True,
        "dimension_status": candidate["dimension_status"],
        "storey_name": upper_floor_name,
        "storey_id": str(upper_floor_id),
        "voids": voids,
    })
    return validated
