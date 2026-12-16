"""Native FreeCAD Arch floor-plan builder used by the standalone NextAI workbench.

It creates individual Arch Wall objects, Arch Space objects and a BuildingPart
container. The host document is the source of truth; no raster image is imported.
"""
from __future__ import annotations

from typing import Any, Callable, Mapping

from floorplan_contract import FloorPlanError, plan_metrics, validate_floor_plan, wall_segments


def _freecad_modules():
    try:
        import FreeCAD as App
        import Draft
        import Arch
    except ImportError as exc:
        raise RuntimeError("The NextAI floor-plan builder must run inside FreeCAD's embedded Python.") from exc
    return App, Draft, Arch


def _vec(App, point, offset_x_mm=0.0, offset_y_mm=0.0, elevation_mm=0.0):
    return App.Vector(
        float(point[0]) + float(offset_x_mm),
        float(point[1]) + float(offset_y_mm),
        float(elevation_mm),
    )


def build_floor_plan(
    spec: Mapping[str, Any],
    user_approved: bool,
    progress: Callable | None = None,
    *,
    world_offset_mm: Mapping[str, float] | None = None,
    base_elevation_mm: float = 0.0,
    manage_transaction: bool = True,
) -> dict[str, Any]:
    if user_approved is not True:
        raise PermissionError("The proposed floor-plan layout must be approved before modelling.")
    levels = spec.get("levels")
    level_stack = spec.get("level_stack")
    declared_storeys = spec.get("storeys")
    if (isinstance(levels, list) and len(levels) > 1) or (
        isinstance(level_stack, Mapping) and isinstance(level_stack.get("levels"), list) and len(level_stack["levels"]) > 1
    ) or (isinstance(declared_storeys, int) and not isinstance(declared_storeys, bool) and declared_storeys > 1):
        raise FloorPlanError(
            "The current FreeCAD native builder supports one level per operation. "
            "The multi-storey request was rejected before opening a document transaction."
        )
    plan = validate_floor_plan(spec)
    if plan.get("openings"):
        raise FloorPlanError(
            "The current FreeCAD native builder does not yet create hosted doors/windows. "
            "The approved plan was rejected before opening a FreeCAD transaction; no document objects were changed."
        )
    App, Draft, Arch = _freecad_modules()
    doc = App.ActiveDocument or App.newDocument("NextAI_FloorPlan")

    created_walls = []
    created_spaces = []
    created_labels = []
    created_dimensions = []
    offset_x = float((world_offset_mm or {}).get("x_mm", 0.0))
    offset_y = float((world_offset_mm or {}).get("y_mm", 0.0))
    elevation = float(base_elevation_mm)
    if not all(math.isfinite(value) for value in (offset_x, offset_y, elevation)):
        raise FloorPlanError("World offsets and base elevation must be finite millimetre values.")
    transaction_open = False
    if manage_transaction:
        doc.openTransaction("NextAI: generate native floor plan")
        transaction_open = True
    try:
        segments = wall_segments(plan)
        total_steps = len(segments) + len(plan["rooms"]) * 3
        step = 0

        for index, segment in enumerate(segments, start=1):
            baseline = Draft.make_wire(
                [
                    _vec(App, segment["start_mm"], offset_x, offset_y, elevation),
                    _vec(App, segment["end_mm"], offset_x, offset_y, elevation),
                ],
                closed=False,
                face=False,
            )
            if baseline is None:
                raise RuntimeError(f"FreeCAD failed to create wall baseline {index}.")
            baseline.Label = f"NextAI {segment['kind']} wall axis {index:02d}"
            wall = Arch.makeWall(
                baseline,
                width=plan["wall_thickness_mm"],
                height=plan["wall_height_mm"],
                name="NextAIWall",
            )
            if wall is None:
                raise RuntimeError(f"FreeCAD failed to create Arch wall {index}.")
            wall.Label = f"{'Exterior' if segment['kind'] == 'exterior' else 'Partition'} Wall {index:02d}"
            created_walls.append(wall)
            step += 1
            if progress:
                progress(step, total_steps, "create_arch_wall")

        for room in plan["rooms"]:
            rect = room["rect"]
            volume = doc.addObject("Part::Box", "NextAIRoomVolume")
            volume.Label = f"Room volume — {room['name']}"
            volume.Length = rect["width_mm"]
            volume.Width = rect["depth_mm"]
            volume.Height = plan["wall_height_mm"]
            volume.Placement.Base = _vec(App, [rect["x_mm"], rect["y_mm"]], offset_x, offset_y, elevation)
            doc.recompute()

            space = Arch.makeSpace(baseobj=volume, name="NextAISpace")
            if space is None:
                raise RuntimeError(f"FreeCAD could not create Arch Space for '{room['name']}'.")
            space.Label = room["name"]
            space.addProperty("App::PropertyString", "NextAIRoomId", "NextAI", "Stable room identifier")
            space.NextAIRoomId = room["id"]
            volume.Visibility = False
            created_spaces.append(space)
            step += 1
            if progress:
                progress(step, total_steps, "create_arch_space")

            centre = App.Vector(
                offset_x + rect["x_mm"] + rect["width_mm"] / 2.0,
                offset_y + rect["y_mm"] + rect["depth_mm"] / 2.0,
                elevation + plan["wall_height_mm"] + 100.0,
            )
            label = Draft.make_text(
                [f"{room['name']} — {rect['width_mm'] / 1000:.2f} × {rect['depth_mm'] / 1000:.2f} m"],
                placement=App.Placement(centre, App.Rotation()),
                height=200.0,
            )
            label.Label = f"Room label — {room['name']}"
            created_labels.append(label)
            step += 1
            if progress:
                progress(step, total_steps, "create_room_label")

            start = App.Vector(offset_x + rect["x_mm"], offset_y + rect["y_mm"], elevation + plan["wall_height_mm"] + 25.0)
            end = App.Vector(offset_x + rect["x_mm"] + rect["width_mm"], offset_y + rect["y_mm"], elevation + plan["wall_height_mm"] + 25.0)
            dimension_point = App.Vector((start.x + end.x) / 2.0, start.y - 250.0, start.z)
            dimension = Draft.make_dimension(start, end, dimension_point)
            dimension.Label = f"Width — {room['name']}"
            created_dimensions.append(dimension)
            step += 1
            if progress:
                progress(step, total_steps, "create_room_dimension")

        doc.recompute()
        building_part = Arch.makeBuildingPart(objectslist=created_walls + created_spaces + created_labels + created_dimensions,
                                              name=plan["storey_name"])
        if building_part is None:
            raise RuntimeError("FreeCAD could not create the native BuildingPart container.")
        doc.recompute()

        invalid = []
        for obj in created_walls + created_spaces:
            shape = getattr(obj, "Shape", None)
            if shape is None or shape.isNull() or not shape.isValid() or shape.Volume <= 0:
                invalid.append(obj.Label)
        if invalid:
            raise RuntimeError("Native geometry validation failed for: " + ", ".join(invalid))

        if manage_transaction:
            doc.commitTransaction()
            transaction_open = False
    except Exception:
        if manage_transaction and transaction_open:
            doc.abortTransaction()
            doc.recompute()
        raise

    metrics = plan_metrics(plan)
    return {
        "status": "succeeded",
        "host": "freecad",
        "document": doc.Name,
        "storey": plan["storey_name"],
        "building_part": building_part.Name,
        "wall_objects": [obj.Name for obj in created_walls],
        "space_objects": [obj.Name for obj in created_spaces],
        "room_labels": [obj.Name for obj in created_labels],
        "dimension_objects": [obj.Name for obj in created_dimensions],
        "room_count": len(created_spaces),
        "room_areas_m2": metrics["room_areas_m2"],
        "units": "mm",
        "world_offset_mm": {"x_mm": offset_x, "y_mm": offset_y},
        "base_elevation_mm": elevation,
        "deliverable": "editable Arch walls, Arch spaces and FreeCAD BuildingPart"
    }
