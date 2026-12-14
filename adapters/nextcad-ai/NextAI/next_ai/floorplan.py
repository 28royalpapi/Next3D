"""Native FreeCAD architectural floor-plan generation used by the typed NextAI tool registry."""
from __future__ import annotations

from typing import Any, Callable, Mapping

from .floorplan_contract import FloorPlanError, plan_metrics, validate_floor_plan, wall_segments


def create_floor_plan(
    doc,
    spec: Mapping[str, Any],
    progress_callback: Callable | None = None,
    manage_transaction: bool = False,
) -> dict[str, Any]:
    """Create Arch walls, Arch Spaces and Draft labels/dimensions in the open document.

    manage_transaction=False is used by the reviewed NextAI dispatcher, which already
    wraps the complete assistant turn in a single native undo transaction.
    """
    from . import freecad_tools
    App, Gui = freecad_tools._apps()
    if doc is None or App.ActiveDocument is not doc:
        raise RuntimeError("The target FreeCAD document is not the active document.")
    plan = validate_floor_plan(spec)
    if plan["openings"]:
        raise FloorPlanError(
            "This first FreeCAD floor-plan slice does not yet place hosted doors/windows. "
            "Remove openings from the proposal or use the native BIM workflow for those elements."
        )

    import Draft
    import Arch

    walls = []
    spaces = []
    labels = []
    dimensions = []
    hidden_bases = []
    transaction_open = False
    if manage_transaction:
        doc.openTransaction("NextAI: generate residential floor plan")
        transaction_open = True

    try:
        segments = wall_segments(plan)
        total = len(segments) + len(plan["rooms"]) * 4 + 1
        step = 0

        for index, segment in enumerate(segments, start=1):
            start = App.Vector(segment["start_mm"][0], segment["start_mm"][1], 0)
            end = App.Vector(segment["end_mm"][0], segment["end_mm"][1], 0)
            if (end - start).Length <= 1e-7:
                raise RuntimeError("A proposed wall has zero length.")
            baseline = Draft.make_wire([start, end], closed=False, face=False)
            if baseline is None:
                raise RuntimeError(f"FreeCAD could not create wall baseline {index}.")
            baseline.Label = f"NextAI wall axis {index:02d}"
            wall = Arch.makeWall(
                baseline,
                width=plan["wall_thickness_mm"],
                height=plan["wall_height_mm"],
                name="NextAIWall",
            )
            if wall is None:
                raise RuntimeError(f"FreeCAD could not create Arch wall {index}.")
            wall.Label = f"{'Exterior' if segment['kind'] == 'exterior' else 'Partition'} Wall {index:02d}"
            if hasattr(baseline, "ViewObject"):
                baseline.ViewObject.Visibility = False
            walls.append(wall)
            doc.recompute()
            if progress_callback:
                step += 1
                progress_callback(step, total, "create_arch_wall", "completed")
            try:
                Gui.updateGui()
            except Exception:
                pass

        for room in plan["rooms"]:
            rect = room["rect"]
            base = doc.addObject("Part::Box", "NextAIRoomVolume")
            base.Label = f"Room base shape — {room['name']}"
            base.Length = rect["width_mm"]
            base.Width = rect["depth_mm"]
            base.Height = plan["wall_height_mm"]
            base.Placement.Base = App.Vector(rect["x_mm"], rect["y_mm"], 0)
            doc.recompute()

            space = Arch.makeSpace(baseobj=base, name="NextAISpace")
            if space is None:
                raise RuntimeError(f"FreeCAD could not create Arch Space '{room['name']}'.")
            space.Label = room["name"]
            if not hasattr(space, "NextAIRoomId"):
                space.addProperty("App::PropertyString", "NextAIRoomId", "NextAI", "Stable room identifier")
            space.NextAIRoomId = room["id"]
            base.ViewObject.Visibility = False
            hidden_bases.append(base)
            doc.recompute()

            shape = getattr(space, "Shape", None)
            if shape is None or shape.isNull() or not shape.isValid() or shape.Volume <= 0:
                raise RuntimeError(f"Arch Space '{room['name']}' has invalid or empty native geometry.")
            spaces.append(space)
            step += 1
            if progress_callback:
                progress_callback(step, total, "create_arch_space", "completed")

            centre = App.Vector(
                rect["x_mm"] + rect["width_mm"] / 2.0,
                rect["y_mm"] + rect["depth_mm"] / 2.0,
                0,
            )
            label = Draft.make_text(
                [f"{room['name']}  ({rect['width_mm'] / 1000:.2f} × {rect['depth_mm'] / 1000:.2f} m)"],
                placement=App.Placement(centre, App.Rotation()),
                height=200.0,
            )
            if label is None:
                raise RuntimeError(f"FreeCAD could not label Arch Space '{room['name']}'.")
            label.Label = f"NextAI room label — {room['name']}"
            labels.append(label)
            step += 1
            if progress_callback:
                progress_callback(step, total, "create_room_label", "completed")

            left_bottom = App.Vector(rect["x_mm"], rect["y_mm"], 0)
            right_bottom = App.Vector(rect["x_mm"] + rect["width_mm"], rect["y_mm"], 0)
            width_dimension = Draft.make_dimension(
                left_bottom,
                right_bottom,
                App.Vector((left_bottom.x + right_bottom.x) / 2.0, left_bottom.y - 300.0, 0),
            )
            if width_dimension is None:
                raise RuntimeError(f"FreeCAD could not dimension room '{room['name']}'.")
            width_dimension.Label = f"Width — {room['name']}"
            dimensions.append(width_dimension)
            step += 1
            if progress_callback:
                progress_callback(step, total, "create_room_dimension", "completed")

            right_top = App.Vector(rect["x_mm"] + rect["width_mm"], rect["y_mm"] + rect["depth_mm"], 0)
            depth_dimension = Draft.make_dimension(
                right_bottom,
                right_top,
                App.Vector(right_bottom.x + 300.0, (right_bottom.y + right_top.y) / 2.0, 0),
            )
            if depth_dimension is None:
                raise RuntimeError(f"FreeCAD could not dimension room depth '{room['name']}'.")
            depth_dimension.Label = f"Depth — {room['name']}"
            dimensions.append(depth_dimension)
            step += 1
            if progress_callback:
                progress_callback(step, total, "create_room_dimension", "completed")

        building_part = Arch.makeBuildingPart(
            objectslist=walls + spaces + labels + dimensions,
            name=plan["storey_name"],
        )
        if building_part is None:
            raise RuntimeError("FreeCAD could not create the native BuildingPart container.")
        doc.recompute()
        if progress_callback:
            progress_callback(total, total, "create_building_part", "completed")
        try:
            Gui.updateGui()
        except Exception:
            pass

        if transaction_open:
            doc.commitTransaction()
            transaction_open = False
    except Exception:
        if transaction_open:
            doc.abortTransaction()
            transaction_open = False
            try:
                doc.recompute()
            except Exception:
                pass
        raise

    metrics = plan_metrics(plan)
    actual_room_areas = {}
    for room, space in zip(plan["rooms"], spaces):
        volume = float(space.Shape.Volume)
        actual_room_areas[room["name"]] = round(volume / plan["wall_height_mm"] / 1_000_000, 3)

    return {
        "status": "succeeded",
        "host": "freecad",
        "document": doc.Name,
        "storey": plan["storey_name"],
        "building_part": building_part.Name,
        "wall_objects": [obj.Name for obj in walls],
        "space_objects": [obj.Name for obj in spaces],
        "room_labels": [obj.Name for obj in labels],
        "dimension_objects": [obj.Name for obj in dimensions],
        "room_count": len(spaces),
        "room_areas_m2": actual_room_areas,
        "proposed_room_rectangles_m2": metrics["room_areas_m2"],
        "units": "mm",
        "deliverable": "native Arch walls, Arch Space volumes, Draft labels/dimensions and BuildingPart",
    }
