"""Versioned preview/approval/apply contract for interactive floor-plan edits.

This module never mutates a CAD/BIM host. It produces a validated replacement
plan and a short-lived permit that a host adapter must consume inside its own
native transaction. The adapter must independently re-check document and
revision identity immediately before mutation.
"""
from __future__ import annotations

import base64
import copy
import hashlib
import json
import math
import zlib
from typing import Any, Iterable, Mapping

try:
    from floorplan_contract import FloorPlanError, validate_floor_plan, wall_segments
except ImportError:  # package import from the adapters namespace
    from .floorplan_contract import FloorPlanError, validate_floor_plan, wall_segments


EDIT_SCHEMA_VERSION = "nextai.floorplan-edit.v1"
ALLOWED_OPERATIONS = {
    "move_room",
    "resize_room",
    "set_room_function",
    "move_shared_partition",
    "set_wall_thickness",
    "move_opening",
    "resize_opening",
    "add_opening",
    "remove_opening",
    "add_room",
    "remove_room",
}
SUPPORTED_HOSTS = {"autocad", "revit", "freecad", "bimcraft"}
MIN_ROOM_EDGE_MM = 1500.0


class FloorPlanEditError(ValueError):
    """Raised when a proposed edit is unsafe, stale or invalid."""


def canonical_json(value: Any) -> str:
    """Serialize a JSON value with the exact cross-host edit-contract canonical form."""
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def canonical_sha256(value: Any) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def _finite_number(value: Any, label: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise FloorPlanEditError(f"{label} must be a finite number.") from exc
    if not math.isfinite(number):
        raise FloorPlanEditError(f"{label} must be a finite number.")
    return number


def _room_by_id(plan: dict[str, Any], room_id: str) -> dict[str, Any]:
    for room in plan["rooms"]:
        if str(room["id"]) == room_id:
            return room
    raise FloorPlanEditError(f"Room '{room_id}' does not exist in the current plan.")


def _opening_by_id(plan: dict[str, Any], opening_id: str) -> dict[str, Any]:
    for opening in plan.get("openings", []):
        if str(opening["id"]) == opening_id:
            return opening
    raise FloorPlanEditError(f"Opening '{opening_id}' does not exist in the current plan.")


def _apply_move_room(plan: dict[str, Any], operation: Mapping[str, Any]) -> dict[str, Any]:
    room = _room_by_id(plan, str(operation.get("room_id") or ""))
    rect = room["rect"]
    rect["x_mm"] = _finite_number(operation.get("x_mm"), "x_mm")
    rect["y_mm"] = _finite_number(operation.get("y_mm"), "y_mm")
    return {"room_id": room["id"], "operation": "move_room"}


def _apply_resize_room(plan: dict[str, Any], operation: Mapping[str, Any]) -> dict[str, Any]:
    room = _room_by_id(plan, str(operation.get("room_id") or ""))
    width = _finite_number(operation.get("width_mm"), "width_mm")
    depth = _finite_number(operation.get("depth_mm"), "depth_mm")
    if width < MIN_ROOM_EDGE_MM or depth < MIN_ROOM_EDGE_MM:
        raise FloorPlanEditError(
            f"Room '{room['id']}' cannot be resized below {MIN_ROOM_EDGE_MM:.0f} mm on either edge."
        )
    room["rect"]["width_mm"] = width
    room["rect"]["depth_mm"] = depth
    return {"room_id": room["id"], "width_mm": width, "depth_mm": depth, "operation": "resize_room"}


def _apply_set_room_function(plan: dict[str, Any], operation: Mapping[str, Any]) -> dict[str, Any]:
    room = _room_by_id(plan, str(operation.get("room_id") or ""))
    new_type = str(operation.get("space_type") or "").strip().casefold()
    if not new_type:
        raise FloorPlanEditError("set_room_function requires a non-empty space_type.")
    room["space_type"] = new_type
    if operation.get("name") is not None:
        name = str(operation["name"]).strip()
        if not name:
            raise FloorPlanEditError("Room name cannot be blank.")
        room["name"] = name
    if "ensuite_for_room_id" in operation:
        room["ensuite_for_room_id"] = operation["ensuite_for_room_id"]
    return {"room_id": room["id"], "space_type": new_type, "operation": "set_room_function"}


def _apply_move_shared_partition(plan: dict[str, Any], operation: Mapping[str, Any]) -> dict[str, Any]:
    first = _room_by_id(plan, str(operation.get("room_a_id") or ""))
    second = _room_by_id(plan, str(operation.get("room_b_id") or ""))
    axis = str(operation.get("axis") or "").casefold()
    delta = _finite_number(operation.get("delta_mm"), "delta_mm")
    a, b = first["rect"], second["rect"]
    tolerance = 1.0
    if first["id"] == second["id"]:
        raise FloorPlanEditError("A partition must separate two different rooms.")
    if axis == "vertical":
        overlap = min(a["y_mm"] + a["depth_mm"], b["y_mm"] + b["depth_mm"]) - max(a["y_mm"], b["y_mm"])
        if overlap <= tolerance:
            raise FloorPlanEditError("The selected rooms do not share a vertical partition segment.")
        if abs(a["x_mm"] + a["width_mm"] - b["x_mm"]) <= tolerance:
            left, right = a, b
        elif abs(b["x_mm"] + b["width_mm"] - a["x_mm"]) <= tolerance:
            left, right = b, a
        else:
            raise FloorPlanEditError("The selected rooms are not separated by a shared vertical partition.")
        new_left_width = left["width_mm"] + delta
        new_right_x = right["x_mm"] + delta
        new_right_width = right["width_mm"] - delta
        if min(new_left_width, new_right_width) < MIN_ROOM_EDGE_MM:
            raise FloorPlanEditError("Moving this partition would reduce a room below its minimum edge.")
        left["width_mm"] = new_left_width
        right["x_mm"] = new_right_x
        right["width_mm"] = new_right_width
    elif axis == "horizontal":
        overlap = min(a["x_mm"] + a["width_mm"], b["x_mm"] + b["width_mm"]) - max(a["x_mm"], b["x_mm"])
        if overlap <= tolerance:
            raise FloorPlanEditError("The selected rooms do not share a horizontal partition segment.")
        if abs(a["y_mm"] + a["depth_mm"] - b["y_mm"]) <= tolerance:
            lower, upper = a, b
        elif abs(b["y_mm"] + b["depth_mm"] - a["y_mm"]) <= tolerance:
            lower, upper = b, a
        else:
            raise FloorPlanEditError("The selected rooms are not separated by a shared horizontal partition.")
        new_lower_depth = lower["depth_mm"] + delta
        new_upper_y = upper["y_mm"] + delta
        new_upper_depth = upper["depth_mm"] - delta
        if min(new_lower_depth, new_upper_depth) < MIN_ROOM_EDGE_MM:
            raise FloorPlanEditError("Moving this partition would reduce a room below its minimum edge.")
        lower["depth_mm"] = new_lower_depth
        upper["y_mm"] = new_upper_y
        upper["depth_mm"] = new_upper_depth
    else:
        raise FloorPlanEditError("move_shared_partition axis must be 'vertical' or 'horizontal'.")
    return {
        "room_a_id": first["id"],
        "room_b_id": second["id"],
        "axis": axis,
        "delta_mm": delta,
        "operation": "move_shared_partition",
    }


def _apply_opening_operation(plan: dict[str, Any], operation: Mapping[str, Any]) -> dict[str, Any]:
    action = str(operation["type"])
    openings = plan.setdefault("openings", [])
    if action == "add_opening":
        opening = operation.get("opening")
        if not isinstance(opening, Mapping):
            raise FloorPlanEditError("add_opening requires an opening object.")
        opening = copy.deepcopy(dict(opening))
        opening_id = str(opening.get("id") or "").strip()
        if not opening_id or any(str(item["id"]) == opening_id for item in openings):
            raise FloorPlanEditError("New opening ID must be non-empty and unique.")
        openings.append(opening)
        return {"opening_id": opening_id, "operation": action}
    opening_id = str(operation.get("opening_id") or "")
    if action == "remove_opening":
        opening = _opening_by_id(plan, opening_id)
        openings.remove(opening)
        return {"opening_id": opening_id, "operation": action}
    opening = _opening_by_id(plan, opening_id)
    if action == "move_opening":
        opening["offset_mm"] = _finite_number(operation.get("offset_mm"), "offset_mm")
        if operation.get("wall") is not None:
            opening["wall"] = str(operation["wall"]).casefold()
    elif action == "resize_opening":
        width = _finite_number(operation.get("width_mm"), "width_mm")
        if width <= 0:
            raise FloorPlanEditError("Opening width must be positive.")
        opening["width_mm"] = width
        if operation.get("height_mm") is not None:
            height = _finite_number(operation["height_mm"], "height_mm")
            if height <= 0:
                raise FloorPlanEditError("Opening height must be positive.")
            opening["height_mm"] = height
    return {"opening_id": opening_id, "operation": action}


def _apply_add_room(plan: dict[str, Any], operation: Mapping[str, Any]) -> dict[str, Any]:
    room = operation.get("room")
    if not isinstance(room, Mapping):
        raise FloorPlanEditError("add_room requires a room object.")
    new_room = copy.deepcopy(dict(room))
    room_id = str(new_room.get("id") or "").strip()
    if not room_id or any(str(item["id"]) == room_id for item in plan["rooms"]):
        raise FloorPlanEditError("New room ID must be non-empty and unique.")
    plan["rooms"].append(new_room)
    return {"room_id": room_id, "operation": "add_room"}


def _apply_remove_room(plan: dict[str, Any], operation: Mapping[str, Any]) -> dict[str, Any]:
    room_id = str(operation.get("room_id") or "")
    room = _room_by_id(plan, room_id)
    if room.get("is_entry"):
        raise FloorPlanEditError("The entry room cannot be removed without a replacement entry assignment.")
    if room.get("ensuite_for_room_id") or any(
        candidate.get("ensuite_for_room_id") == room_id for candidate in plan["rooms"]
    ):
        raise FloorPlanEditError("Resolve en-suite relationships before removing the selected room.")
    if any(opening.get("room_id") == room_id or opening.get("destination_room_id") == room_id
           for opening in plan.get("openings", [])):
        raise FloorPlanEditError("Remove or reassign the room's hosted openings before removing the room.")
    for candidate in plan["rooms"]:
        adjacent = candidate.get("adjacent_to")
        if isinstance(adjacent, list) and room_id in adjacent:
            adjacent.remove(room_id)
    plan["rooms"].remove(room)
    return {"room_id": room_id, "operation": "remove_room"}


def _apply_operation(plan: dict[str, Any], operation: Mapping[str, Any]) -> dict[str, Any]:
    action = str(operation.get("type") or "")
    if action not in ALLOWED_OPERATIONS:
        raise FloorPlanEditError(f"Unsupported floor-plan edit operation '{action}'.")
    if action == "move_room":
        return _apply_move_room(plan, operation)
    if action == "resize_room":
        return _apply_resize_room(plan, operation)
    if action == "set_room_function":
        return _apply_set_room_function(plan, operation)
    if action == "move_shared_partition":
        return _apply_move_shared_partition(plan, operation)
    if action == "set_wall_thickness":
        thickness = _finite_number(operation.get("wall_thickness_mm"), "wall_thickness_mm")
        if thickness <= 0:
            raise FloorPlanEditError("Wall thickness must be positive.")
        plan["wall_thickness_mm"] = thickness
        return {"operation": action, "wall_thickness_mm": thickness}
    if action in {"move_opening", "resize_opening", "add_opening", "remove_opening"}:
        return _apply_opening_operation(plan, operation)
    if action == "add_room":
        return _apply_add_room(plan, operation)
    if action == "remove_room":
        return _apply_remove_room(plan, operation)
    raise FloorPlanEditError(f"Unsupported floor-plan edit operation '{action}'.")


def preview_floorplan_edit(
    current_plan: Mapping[str, Any],
    edit_request: Mapping[str, Any],
    *,
    host_id: str,
    current_document_id: str,
    current_revision_sha256: str,
) -> dict[str, Any]:
    """Build a deterministic edit preview without mutating a host or input plan."""
    host = str(host_id).strip().casefold()
    if host not in SUPPORTED_HOSTS:
        raise FloorPlanEditError("Unsupported native floor-plan host.")
    document_id = str(edit_request.get("document_id") or "").strip()
    if not document_id or document_id != str(current_document_id).strip():
        raise FloorPlanEditError("Edit request document_id does not match the active native document.")
    expected_revision = str(edit_request.get("base_revision_sha256") or "").strip().casefold()
    actual_revision = str(current_revision_sha256).strip().casefold()
    if len(expected_revision) != 64 or expected_revision != actual_revision:
        raise FloorPlanEditError("Floor-plan edit is stale: base revision does not match the active native document.")
    operations = edit_request.get("operations")
    if not isinstance(operations, list) or not operations:
        raise FloorPlanEditError("A floor-plan edit requires a non-empty operations array.")
    if len(operations) > 100:
        raise FloorPlanEditError("A single floor-plan edit is limited to 100 operations.")
    proposed = copy.deepcopy(dict(current_plan))
    operation_receipts = []
    for index, operation in enumerate(operations):
        if not isinstance(operation, Mapping):
            raise FloorPlanEditError(f"operations[{index}] must be an object.")
        operation_receipts.append(_apply_operation(proposed, operation))
    try:
        validated = validate_floor_plan(proposed)
        walls = wall_segments(validated)
    except FloorPlanError as exc:
        raise FloorPlanEditError("Edited floor plan violates wall, room, opening or adjacency constraints: " + str(exc)) from exc

    before_plan_json = canonical_json(current_plan)
    after_plan_json = canonical_json(validated)
    before_hash = hashlib.sha256(before_plan_json.encode("utf-8")).hexdigest()
    after_hash = hashlib.sha256(after_plan_json.encode("utf-8")).hexdigest()
    affected_room_ids = sorted({
        str(receipt[key])
        for receipt in operation_receipts
        for key in ("room_id", "room_a_id", "room_b_id")
        if receipt.get(key) is not None
    })
    affected_opening_ids = sorted({
        str(receipt["opening_id"])
        for receipt in operation_receipts
        if receipt.get("opening_id") is not None
    })
    preview_id = canonical_sha256({
        "document_id": document_id,
        "base_revision_sha256": actual_revision,
        "before_plan_sha256": before_hash,
        "after_plan_sha256": after_hash,
        "operations": operation_receipts,
    })
    return {
        "schema_version": EDIT_SCHEMA_VERSION,
        "preview_id": preview_id,
        "host_id": host,
        "document_id": document_id,
        "base_revision_sha256": actual_revision,
        "before_plan_sha256": before_hash,
        "after_plan_sha256": after_hash,
        "before_plan_canonical_json": before_plan_json,
        "after_plan_canonical_json": after_plan_json,
        "native_apply_permitted": False,
        "requires_explicit_user_approval": True,
        "operations": operation_receipts,
        "affected_room_ids": affected_room_ids,
        "affected_opening_ids": affected_opening_ids,
        "updated_floor_plan": validated,
        "wall_segments": walls,
        "preview_status": "validated_preview_requires_approval",
    }


def authorize_floorplan_edit(
    preview: Mapping[str, Any],
    *,
    explicit_user_approval: bool,
    active_document_id: str,
    current_revision_sha256: str,
) -> dict[str, Any]:
    """Create a host apply permit only for the exact approved, still-current preview."""
    if explicit_user_approval is not True:
        raise FloorPlanEditError("Native edit requires explicit user approval.")
    if preview.get("preview_status") != "validated_preview_requires_approval":
        raise FloorPlanEditError("Only a validated floor-plan preview can be approved.")
    if str(preview.get("document_id")) != str(active_document_id):
        raise FloorPlanEditError("The active native document changed after the preview.")
    if str(preview.get("base_revision_sha256") or "").casefold() != str(current_revision_sha256).casefold():
        raise FloorPlanEditError("The native document changed after the preview; create a fresh preview.")
    after_plan_bytes = str(preview["after_plan_canonical_json"]).encode("utf-8")
    compressor = zlib.compressobj(level=9, wbits=-zlib.MAX_WBITS)
    compressed_after_plan = compressor.compress(after_plan_bytes) + compressor.flush()
    after_plan_deflate_base64 = base64.b64encode(compressed_after_plan).decode("ascii")
    # request_native_action has a strict 64 KB argument ceiling. Leave headroom
    # for the tool envelope and carry only the compressed approved replacement;
    # the original plan is already bound to the immutable native receipt.
    if len(after_plan_deflate_base64) > 58_000:
        raise FloorPlanEditError(
            "The approved replacement plan is too large for one native action payload; "
            "reduce the edit batch or use smaller host-native edit operations."
        )
    permit_payload = {
        "preview_id": preview["preview_id"],
        "host_id": preview["host_id"],
        "document_id": preview["document_id"],
        "base_revision_sha256": preview["base_revision_sha256"],
        "before_plan_sha256": preview["before_plan_sha256"],
        "after_plan_sha256": preview["after_plan_sha256"],
        "after_plan_deflate_base64": after_plan_deflate_base64,
        "explicit_user_approval": True,
    }
    return {
        **permit_payload,
        "permit_sha256": canonical_sha256(permit_payload),
        "native_apply_permitted": True,
        "single_use": True,
        "transaction_required": True,
    }


def validate_floorplan_edit_receipt(
    permit: Mapping[str, Any],
    receipt: Mapping[str, Any],
) -> dict[str, Any]:
    """Verify a native host reports a committed edit and a new revision."""
    if permit.get("native_apply_permitted") is not True or permit.get("single_use") is not True:
        raise FloorPlanEditError("Native floor-plan edit permit is invalid or already consumed.")
    if receipt.get("transaction_status") != "committed":
        raise FloorPlanEditError("Native host did not confirm transaction commit.")
    if str(receipt.get("document_id")) != str(permit.get("document_id")):
        raise FloorPlanEditError("Native edit receipt belongs to a different document.")
    if str(receipt.get("before_revision_sha256") or "").casefold() != str(permit.get("base_revision_sha256") or "").casefold():
        raise FloorPlanEditError("Native edit receipt does not match the approved base revision.")
    if str(receipt.get("before_plan_sha256") or "").casefold() != str(permit.get("before_plan_sha256") or "").casefold():
        raise FloorPlanEditError("Native edit receipt does not match the exact previewed before-plan hash.")
    if str(receipt.get("resulting_plan_sha256") or "").casefold() != str(permit.get("after_plan_sha256") or "").casefold():
        raise FloorPlanEditError("Native edit receipt does not match the exact approved after-plan hash.")
    after_revision = str(receipt.get("after_revision_sha256") or "").casefold()
    if len(after_revision) != 64 or after_revision == str(permit.get("base_revision_sha256") or "").casefold():
        raise FloorPlanEditError("Native edit receipt must provide a new 64-character document revision hash.")
    if not str(receipt.get("transaction_id") or "").strip():
        raise FloorPlanEditError("Native edit receipt must provide its host transaction identifier.")
    if receipt.get("rollback_performed") is not False:
        raise FloorPlanEditError("Committed edit receipt cannot claim rollback.")
    if not receipt.get("native_object_ids"):
        raise FloorPlanEditError("Native edit receipt must identify the resulting host objects.")
    return {
        "schema_version": EDIT_SCHEMA_VERSION,
        "status": "native_edit_committed",
        "host_id": permit["host_id"],
        "document_id": permit["document_id"],
        "preview_id": permit["preview_id"],
        "before_revision_sha256": permit["base_revision_sha256"],
        "after_revision_sha256": after_revision,
        "transaction_id": receipt["transaction_id"],
        "native_object_ids": list(receipt["native_object_ids"]),
    }
