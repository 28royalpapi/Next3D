"""Native FreeCAD Arch floor-plan builder used by the standalone NextAI workbench.

It creates individual Arch Wall objects, Arch Space objects and a BuildingPart
container. The host document is the source of truth; no raster image is imported.
"""
from __future__ import annotations

import json
import math
from typing import Any, Callable, Mapping

from floorplan_contract import FloorPlanError, plan_metrics, validate_floor_plan, wall_segments
from building_level_stack import assemble_level_stack, BuildingLevelError
from staircase_design import (
    build_stair_flight_profile_points,
    generate_staircase_options,
    StaircaseDesignError,
    verify_stair_landing_bounds,
)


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




def _room_edge_clear_face_coordinate(
    room_rect: Mapping[str, float],
    side: str,
    segment_walls: list[tuple[Mapping[str, Any], Any]],
    wall_thickness_mm: float,
    offset_x_mm: float = 0.0,
    offset_y_mm: float = 0.0,
    tolerance_mm: float = 1.0,
) -> tuple[float, list[str]]:
    """Read the room-side face coordinates from validated native Arch wall shapes."""
    horizontal = side in {"south", "north"}
    if side == "south":
        axis_local = float(room_rect["y_mm"])
        interval_start = float(room_rect["x_mm"])
        interval_end = interval_start + float(room_rect["width_mm"])
    elif side == "north":
        axis_local = float(room_rect["y_mm"]) + float(room_rect["depth_mm"])
        interval_start = float(room_rect["x_mm"])
        interval_end = interval_start + float(room_rect["width_mm"])
    elif side == "west":
        axis_local = float(room_rect["x_mm"])
        interval_start = float(room_rect["y_mm"])
        interval_end = interval_start + float(room_rect["depth_mm"])
    elif side == "east":
        axis_local = float(room_rect["x_mm"]) + float(room_rect["width_mm"])
        interval_start = float(room_rect["y_mm"])
        interval_end = interval_start + float(room_rect["depth_mm"])
    else:
        raise FloorPlanError(f"Unsupported room boundary side '{side}'.")

    axis_world = axis_local + (offset_y_mm if horizontal else offset_x_mm)
    coverage: list[tuple[float, float]] = []
    faces: list[float] = []
    boundary_wall_ids: list[str] = []

    for segment, wall in segment_walls:
        start = segment["start_mm"]
        end = segment["end_mm"]
        x1, y1 = float(start[0]), float(start[1])
        x2, y2 = float(end[0]), float(end[1])
        segment_horizontal = abs(y1 - y2) <= tolerance_mm
        segment_vertical = abs(x1 - x2) <= tolerance_mm
        if horizontal:
            if not segment_horizontal or abs(y1 - axis_local) > tolerance_mm:
                continue
            seg_start, seg_end = min(x1, x2), max(x1, x2)
        else:
            if not segment_vertical or abs(x1 - axis_local) > tolerance_mm:
                continue
            seg_start, seg_end = min(y1, y2), max(y1, y2)

        clipped_start = max(interval_start, seg_start)
        clipped_end = min(interval_end, seg_end)
        if clipped_end <= clipped_start + tolerance_mm:
            continue

        shape = getattr(wall, "Shape", None)
        if (
            shape is None or shape.isNull() or not shape.isValid()
            or float(shape.Volume) <= 0
        ):
            raise FloorPlanError(
                f"Room boundary wall '{getattr(wall, 'Name', 'unknown')}' has no valid native solid."
            )
        bounds = shape.BoundBox
        cross_extent = float(bounds.YLength if horizontal else bounds.XLength)
        if abs(cross_extent - wall_thickness_mm) > max(tolerance_mm, wall_thickness_mm * 0.15):
            raise FloorPlanError(
                f"Room boundary wall '{getattr(wall, 'Name', 'unknown')}' does not reconcile to the selected wall thickness."
            )
        low = float(bounds.YMin if horizontal else bounds.XMin)
        high = float(bounds.YMax if horizontal else bounds.XMax)
        if axis_world < low - tolerance_mm or axis_world > high + tolerance_mm:
            raise FloorPlanError(
                f"Room boundary wall '{getattr(wall, 'Name', 'unknown')}' does not cross its measured wall axis."
            )

        if horizontal:
            face_world = high if side == "south" else low
            face_local = face_world - offset_y_mm
        else:
            face_world = high if side == "west" else low
            face_local = face_world - offset_x_mm
        coverage.append((clipped_start, clipped_end))
        faces.append(face_local)
        boundary_wall_ids.append(str(getattr(wall, "Name", "")))

    if not coverage:
        raise FloorPlanError(
            f"Room has no measured native Arch wall shape along its {side} boundary."
        )
    cursor = interval_start
    for start, end in sorted(coverage):
        if start > cursor + tolerance_mm:
            raise FloorPlanError(
                f"Room {side} boundary has a gap in native wall geometry; net area is not measurable."
            )
        cursor = max(cursor, end)
        if cursor >= interval_end - tolerance_mm:
            break
    if cursor < interval_end - tolerance_mm:
        raise FloorPlanError(
            f"Room {side} boundary is not fully covered by native Arch wall geometry."
        )
    if max(faces) - min(faces) > tolerance_mm:
        raise FloorPlanError(
            f"Room {side} wall clear-face coordinates are inconsistent across native wall segments."
        )
    return sum(faces) / len(faces), sorted(set(boundary_wall_ids))


def _build_native_room_clear_face(
    App,
    Part,
    doc,
    room: Mapping[str, Any],
    segment_walls: list[tuple[Mapping[str, Any], Any]],
    wall_thickness_mm: float,
    offset_x_mm: float,
    offset_y_mm: float,
    elevation_mm: float,
):
    """Build a closed native planar face from actual Arch wall clear faces."""
    rect = room["rect"]
    left, left_walls = _room_edge_clear_face_coordinate(
        rect, "west", segment_walls, wall_thickness_mm, offset_x_mm, offset_y_mm
    )
    right, right_walls = _room_edge_clear_face_coordinate(
        rect, "east", segment_walls, wall_thickness_mm, offset_x_mm, offset_y_mm
    )
    bottom, bottom_walls = _room_edge_clear_face_coordinate(
        rect, "south", segment_walls, wall_thickness_mm, offset_x_mm, offset_y_mm
    )
    top, top_walls = _room_edge_clear_face_coordinate(
        rect, "north", segment_walls, wall_thickness_mm, offset_x_mm, offset_y_mm
    )
    if right <= left or top <= bottom:
        raise FloorPlanError(
            f"Room '{room['name']}' has non-positive clear-face dimensions after native wall readback."
        )

    points = [
        App.Vector(offset_x_mm + left, offset_y_mm + bottom, elevation_mm),
        App.Vector(offset_x_mm + right, offset_y_mm + bottom, elevation_mm),
        App.Vector(offset_x_mm + right, offset_y_mm + top, elevation_mm),
        App.Vector(offset_x_mm + left, offset_y_mm + top, elevation_mm),
    ]
    wire = Part.makePolygon(points + [points[0]])
    if wire is None or wire.isNull() or not wire.isValid() or not wire.isClosed():
        raise FloorPlanError(f"Room '{room['name']}' native clear-face boundary is not a valid closed wire.")
    face = Part.Face(wire)
    if face is None or face.isNull() or not face.isValid() or float(face.Area) <= 0:
        raise FloorPlanError(f"Room '{room['name']}' native clear-face boundary has no measurable area.")
    return face, {
        "clear_face_width_mm": right - left,
        "clear_face_depth_mm": top - bottom,
        "boundary_wall_object_names": sorted(set(left_walls + right_walls + bottom_walls + top_walls)),
    }

def build_floor_plan(
    spec: Mapping[str, Any],
    user_approved: bool,
    progress: Callable | None = None,
    *,
    world_offset_mm: Mapping[str, float] | None = None,
    base_elevation_mm: float = 0.0,
    manage_transaction: bool = True,
    generate_elevations: bool = True,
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
    App, Draft, Arch = _freecad_modules()
    import Part
    doc = App.ActiveDocument or App.newDocument("NextAI_FloorPlan")

    created_walls = []
    created_spaces = []
    created_area_boundaries = []
    created_labels = []
    created_dimensions = []
    created_openings = []
    room_area_measurements = []
    native_net_room_areas_m2 = {}
    site_position = world_offset_mm if world_offset_mm is not None else plan.get("floor_plate", {})
    offset_x = float((site_position or {}).get("x_mm", 0.0))
    offset_y = float((site_position or {}).get("y_mm", 0.0))
    elevation = float(base_elevation_mm)
    if not all(math.isfinite(value) for value in (offset_x, offset_y, elevation)):
        raise FloorPlanError("World offsets and base elevation must be finite millimetre values.")
    transaction_open = False
    if manage_transaction:
        doc.openTransaction("NextAI: generate native floor plan")
        transaction_open = True
    try:
        segments = wall_segments(plan)
        segment_walls = []
        total_steps = len(segments) + len(plan["rooms"]) * 4 + len(plan.get("openings", []))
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
            segment_walls.append((segment, wall))
            step += 1
            if progress:
                progress(step, total_steps, "create_arch_wall")

        for opening in plan.get("openings", []):
            room = next(item for item in plan["rooms"] if item["id"] == opening["room_id"])
            rect = room["rect"]
            side = opening["wall"]
            if side == "north":
                edge_axis, edge_coordinate = "horizontal", rect["y_mm"] + rect["depth_mm"]
                start_coordinate = rect["x_mm"] + opening["offset_mm"]
            elif side == "south":
                edge_axis, edge_coordinate = "horizontal", rect["y_mm"]
                start_coordinate = rect["x_mm"] + opening["offset_mm"]
            elif side == "east":
                edge_axis, edge_coordinate = "vertical", rect["x_mm"] + rect["width_mm"]
                start_coordinate = rect["y_mm"] + opening["offset_mm"]
            else:
                edge_axis, edge_coordinate = "vertical", rect["x_mm"]
                start_coordinate = rect["y_mm"] + opening["offset_mm"]
            opening_end = start_coordinate + opening["width_mm"]
            host = None
            for segment, candidate_wall in segment_walls:
                x1, y1 = segment["start_mm"]
                x2, y2 = segment["end_mm"]
                if edge_axis == "horizontal":
                    if abs(y1 - edge_coordinate) <= 1.0 and abs(y2 - edge_coordinate) <= 1.0:
                        low, high = min(x1, x2), max(x1, x2)
                    else:
                        continue
                else:
                    if abs(x1 - edge_coordinate) <= 1.0 and abs(x2 - edge_coordinate) <= 1.0:
                        low, high = min(y1, y2), max(y1, y2)
                    else:
                        continue
                if low - 1e-6 <= start_coordinate and opening_end <= high + 1e-6:
                    host = candidate_wall
                    break
            if host is None:
                raise FloorPlanError(
                    f"Opening '{opening['id']}' does not lie on a native wall segment for room '{room['name']}'."
                )

            if edge_axis == "horizontal":
                x_position = start_coordinate
                y_position = edge_coordinate
                rotation = App.Rotation(
                    App.Vector(1, 0, 0), App.Vector(0, 0, 1),
                    App.Vector(0, -1, 0), "ZXY",
                )
            else:
                x_position = edge_coordinate
                y_position = start_coordinate
                rotation = App.Rotation(
                    App.Vector(0, 1, 0), App.Vector(0, 0, 1),
                    App.Vector(1, 0, 0), "ZXY",
                )
            placement = App.Placement(
                App.Vector(
                    offset_x + x_position,
                    offset_y + y_position,
                    elevation + opening["sill_height_mm"],
                ),
                rotation,
            )
            default_preset = "Simple door" if opening["kind"] == "door" else "Fixed"
            preset = opening.get("preset", default_preset)
            if opening["kind"] == "door":
                native_opening = Arch.makeWindowPreset(
                    preset,
                    width=opening["width_mm"],
                    height=opening["height_mm"],
                    h1=50, h2=50, h3=50, w1=70, w2=40, o1=0, o2=0,
                    placement=placement,
                )
            else:
                native_opening = Arch.makeWindowPreset(
                    preset,
                    width=opening["width_mm"],
                    height=opening["height_mm"],
                    h1=50, h2=50, h3=50, w1=50, w2=25, o1=0, o2=0,
                    placement=placement,
                )
            if native_opening is None:
                raise RuntimeError(f"FreeCAD failed to create Arch {opening['kind']} '{opening['id']}'.")
            native_opening.Label = (
                f"{'Door' if opening['kind'] == 'door' else 'Window'} — "
                f"{room['name']} — {opening['id']}"
            )
            native_opening.IfcType = "Door" if opening["kind"] == "door" else "Window"
            native_opening.HoleDepth = 0
            native_opening.Hosts = [host]
            for property_name, property_type, value, description in (
                ("NextAIOpeningId", "App::PropertyString", opening["id"], "Stable NextAI opening identifier"),
                ("NextAIOpeningKind", "App::PropertyString", opening["kind"], "Door or window"),
                ("NextAIOpeningPreset", "App::PropertyString", preset, "Native Arch door/window preset used to model its style"),
                ("NextAIRoomId", "App::PropertyString", opening["room_id"], "Room containing this opening"),
                ("NextAIWallSide", "App::PropertyString", side, "Named room wall side"),
                ("NextAIWidthMm", "App::PropertyLength", opening["width_mm"], "Requested opening width"),
                ("NextAIHeightMm", "App::PropertyLength", opening["height_mm"], "Requested opening height"),
                ("NextAISillHeightMm", "App::PropertyLength", opening["sill_height_mm"], "Opening sill above finished floor"),
                ("NextAIDimensionStatus", "App::PropertyString", opening["dimension_status"], "Confirmed or proposed opening dimensions"),
            ):
                if property_name not in native_opening.PropertiesList:
                    native_opening.addProperty(property_type, property_name, "NextAI", description)
                setattr(native_opening, property_name, value)
            doc.recompute()
            shape = getattr(native_opening, "Shape", None)
            if shape is None or shape.isNull() or not shape.isValid() or shape.Volume <= 0:
                raise RuntimeError(f"Native Arch {opening['kind']} '{opening['id']}' has no valid solid geometry.")
            created_openings.append(native_opening)
            step += 1
            if progress:
                progress(step, total_steps, "create_arch_opening")

        doc.recompute()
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

            native_face, boundary_meta = _build_native_room_clear_face(
                App, Part, doc, room, segment_walls, float(plan["wall_thickness_mm"]),
                offset_x, offset_y, elevation
            )
            area_boundary = doc.addObject("Part::Feature", "NextAIRoomAreaBoundary")
            area_boundary.Label = f"Native room clear-face boundary — {room['name']}"
            area_boundary.Shape = native_face
            area_boundary.Visibility = False
            area_boundary.addProperty("App::PropertyString", "NextAIRoomId", "NextAI", "Stable room identifier")
            area_boundary.NextAIRoomId = room["id"]
            area_boundary.addProperty("App::PropertyFloat", "NextAINativeNetAreaM2", "NextAI", "Area measured from native clear-face boundary geometry")
            area_boundary.NextAINativeNetAreaM2 = float(native_face.Area) / 1_000_000.0
            area_boundary.addProperty("App::PropertyString", "NextAIAreaMeasurementStatus", "NextAI", "Native host geometry measurement status")
            area_boundary.NextAIAreaMeasurementStatus = "boundary_derived_from_native_geometry"
            area_boundary.addProperty("App::PropertyString", "NextAIAreaMeasurementBasis", "NextAI", "Native room boundary area basis")
            area_boundary.NextAIAreaMeasurementBasis = "freecad_planar_face_from_measured_arch_wall_clear_faces"
            if "NextAINativeAreaBoundary" not in space.PropertiesList:
                space.addProperty("App::PropertyLink", "NextAINativeAreaBoundary", "NextAI", "Native clear-face area boundary used for net area measurement")
            space.NextAINativeAreaBoundary = area_boundary
            if "NextAINativeNetAreaM2" not in space.PropertiesList:
                space.addProperty("App::PropertyFloat", "NextAINativeNetAreaM2", "NextAI", "Net area measured from native wall clear-face geometry")
            space.NextAINativeNetAreaM2 = area_boundary.NextAINativeNetAreaM2
            if "NextAINativeAreaMeasurementStatus" not in space.PropertiesList:
                space.addProperty("App::PropertyString", "NextAINativeAreaMeasurementStatus", "NextAI", "Native area measurement status")
            space.NextAINativeAreaMeasurementStatus = "boundary_derived_from_native_geometry"
            created_area_boundaries.append(area_boundary)
            native_area = round(float(native_face.Area) / 1_000_000.0, 3)
            allocated_area = round(float(room.get("area_m2", rect["width_mm"] * rect["depth_mm"] / 1_000_000.0)), 3)
            native_net_room_areas_m2[room["id"]] = native_area
            room_area_measurements.append({
                "host_id": "freecad",
                "room_id": room["id"],
                "native_element_id": space.Name,
                "native_boundary_references": [area_boundary.Name, *boundary_meta["boundary_wall_object_names"]],
                "allocated_rectangle_area_m2": allocated_area,
                "native_net_area_m2": native_area,
                "native_net_area_status": "boundary_derived_from_native_geometry",
                "measurement_basis": "freecad_planar_face_from_measured_arch_wall_clear_faces",
                **boundary_meta,
            })
            step += 1
            if progress:
                progress(step, total_steps, "measure_native_arch_room_area")

            centre = App.Vector(
                offset_x + rect["x_mm"] + rect["width_mm"] / 2.0,
                offset_y + rect["y_mm"] + rect["depth_mm"] / 2.0,
                elevation + plan["wall_height_mm"] + 100.0,
            )
            allocated_area_m2 = float(
                room.get("area_m2", rect["width_mm"] * rect["depth_mm"] / 1_000_000.0)
            )
            label = Draft.make_text(
                [
                    f"{room['name']} — {rect['width_mm'] / 1000:.2f} × {rect['depth_mm'] / 1000:.2f} m",
                    f"Layout area (allocated): {allocated_area_m2:.2f} m²",
                    f"Native clear-face area: {native_net_room_areas_m2[room['id']]:.2f} m²",
                ],
                placement=App.Placement(centre, App.Rotation()),
                height=200.0,
            )
            label.Label = f"Room label — {room['name']}"
            label.addProperty(
                "App::PropertyFloat", "NextAIAllocatedAreaM2", "NextAI",
                "Rectangular room-space allocation area; not native net room area"
            )
            label.NextAIAllocatedAreaM2 = allocated_area_m2
            label.addProperty(
                "App::PropertyString", "NextAIAreaMeasurementBasis", "NextAI",
                "Basis used for the displayed area"
            )
            label.NextAIAreaMeasurementBasis = "rectangular_space_allocation_area_not_native_net_area"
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
        building_part = Arch.makeBuildingPart(objectslist=created_walls + created_spaces + created_area_boundaries + created_labels + created_dimensions + created_openings,
                                              name=plan["storey_name"])
        if building_part is None:
            raise RuntimeError("FreeCAD could not create the native BuildingPart container.")

        # A bungalow is a one-level building, but it still needs a roof. Build
        # the approved native roof against this floor's world-space footprint
        # and group it with the same BuildingPart used by the architectural plan.
        created_roofs = []
        roof_spec = spec.get("roof")
        if roof_spec is not None:
            roof_level = {
                "level_id": str(spec.get("storey_id", "ground")),
                "level_name": plan["storey_name"],
                "finished_floor_elevation_mm": elevation,
                "clear_ceiling_height_mm": plan["wall_height_mm"],
                "floor_plate": {
                    "x_mm": offset_x,
                    "y_mm": offset_y,
                    "width_mm": plan["envelope"]["width_mm"],
                    "depth_mm": plan["envelope"]["depth_mm"],
                },
            }
            roof_object = _create_native_roof(App, Part, doc, roof_spec, roof_level)
            building_part.addObject(roof_object)
            created_roofs.append(roof_object)
        level_id = str(spec.get("storey_id", "ground"))
        level_name = plan["storey_name"]
        _add_level_property(building_part, level_id, level_name)
        for native_object in created_walls + created_openings + created_roofs + created_area_boundaries:
            _add_level_property(native_object, level_id, level_name)
        doc.recompute()

        invalid = []
        for obj in created_walls + created_spaces + created_openings + created_roofs:
            shape = getattr(obj, "Shape", None)
            if shape is None or shape.isNull() or not shape.isValid() or shape.Volume <= 0:
                invalid.append(obj.Label)
        if invalid:
            raise RuntimeError("Native geometry validation failed for: " + ", ".join(invalid))

        elevation_receipt = None
        if generate_elevations and created_roofs:
            from elevation_builder import build_building_elevation_sheets
            elevation_receipt = build_building_elevation_sheets(
                level_ids=[level_id],
                user_approved=True,
                doc=doc,
            )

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
        "storey_id": str(spec.get("storey_id", "ground")),
        "storey": plan["storey_name"],
        "building_part": building_part.Name,
        "wall_objects": [obj.Name for obj in created_walls],
        "space_objects": [obj.Name for obj in created_spaces],
        "room_area_boundary_objects": [obj.Name for obj in created_area_boundaries],
        "room_area_measurements": room_area_measurements,
        "allocated_room_areas_m2": metrics["room_areas_m2"],
        "native_net_room_areas_m2": native_net_room_areas_m2,
        "room_areas_m2": native_net_room_areas_m2,
        "room_area_measurement_basis": "freecad_planar_face_from_measured_arch_wall_clear_faces",
        "room_area_measurement_status": "boundary_derived_from_native_geometry",
        "host_id": "freecad",
        "room_labels": [obj.Name for obj in created_labels],
        "dimension_objects": [obj.Name for obj in created_dimensions],
        "opening_objects": [obj.Name for obj in created_openings],
        "opening_count": len(created_openings),
        "roof_objects": [obj.Name for obj in created_roofs],
        "roof_type": str(roof_spec.get("type")) if isinstance(roof_spec, Mapping) else None,
        "roof_status": "native_solid_validated" if created_roofs else "not_requested",
        "elevation_page": (elevation_receipt or {}).get("page"),
        "elevation_template": (elevation_receipt or {}).get("template_object"),
        "elevation_views": [item["name"] for item in (elevation_receipt or {}).get("elevation_views", [])],
        "elevation_status": "native_techdraw_views_created" if elevation_receipt else "not_generated_no_approved_roof",
        "elevation_receipt": elevation_receipt,
        "room_count": len(created_spaces),
        "room_areas_m2": metrics["room_areas_m2"],
        "units": "mm",
        "world_offset_mm": {"x_mm": offset_x, "y_mm": offset_y},
        "plot": plan.get("plot"),
        "floor_plate": plan.get("floor_plate"),
        "base_elevation_mm": elevation,
        "deliverable": "editable Arch walls, Arch spaces and FreeCAD BuildingPart"
    }

class NativeBuildingError(ValueError):
    """The requested native multi-storey arrangement is not geometrically valid."""


def _add_level_property(
    obj,
    level_id: str,
    level_name: str,
    finished_floor_elevation_mm: float | None = None,
) -> None:
    if "NextAILevelId" not in obj.PropertiesList:
        obj.addProperty("App::PropertyString", "NextAILevelId", "NextAI", "Stable NextAI storey identifier")
    if "NextAILevelName" not in obj.PropertiesList:
        obj.addProperty("App::PropertyString", "NextAILevelName", "NextAI", "Human-readable NextAI storey")
    obj.NextAILevelId = level_id
    obj.NextAILevelName = level_name
    if finished_floor_elevation_mm is not None:
        elevation = float(finished_floor_elevation_mm)
        if not math.isfinite(elevation):
            raise NativeBuildingError("Finished-floor elevation metadata must be finite millimetres.")
        if "NextAIFinishedFloorElevationMM" not in obj.PropertiesList:
            obj.addProperty(
                "App::PropertyFloat", "NextAIFinishedFloorElevationMM", "NextAI",
                "Finished floor elevation in millimetres relative to the building datum",
            )
        obj.NextAIFinishedFloorElevationMM = elevation


def _rectangles_overlap(a: Mapping[str, Any], b: Mapping[str, Any]) -> bool:
    overlap_x = min(float(a["x_mm"]) + float(a["width_mm"]),
                    float(b["x_mm"]) + float(b["width_mm"])) - max(float(a["x_mm"]), float(b["x_mm"]))
    overlap_y = min(float(a["y_mm"]) + float(a["depth_mm"]),
                    float(b["y_mm"]) + float(b["depth_mm"])) - max(float(a["y_mm"]), float(b["y_mm"]))
    return overlap_x > 1e-6 and overlap_y > 1e-6


def _create_checked_slab(
    App, Part, doc, *, level_id: str, level_name: str,
    plate: Mapping[str, float], floor_elevation_mm: float,
    slab_thickness_mm: float, opening_rectangles: list[Mapping[str, float]],
):
    x = float(plate["x_mm"])
    y = float(plate["y_mm"])
    width = float(plate["width_mm"])
    depth = float(plate["depth_mm"])
    slab = float(slab_thickness_mm)
    if slab <= 0:
        raise NativeBuildingError(
            f"{level_name} requires a positive slab thickness before a native slab can be generated."
        )
    z = float(floor_elevation_mm) - slab
    shape = Part.makeBox(width, depth, slab, App.Vector(x, y, z))
    for opening in opening_rectangles:
        cutter = Part.makeBox(
            float(opening["width_mm"]), float(opening["depth_mm"]), slab + 2.0,
            App.Vector(float(opening["x_mm"]), float(opening["y_mm"]), z - 1.0),
        )
        shape = shape.cut(cutter)
    shape = shape.removeSplitter()
    if shape.isNull() or not shape.isValid() or shape.Volume <= 0:
        raise NativeBuildingError(f"{level_name} slab failed native solid validation.")
    obj = doc.addObject("Part::Feature", "NextAIFloorSlab")
    obj.Label = f"{level_name} — Native floor slab with coordinated openings"
    obj.Shape = shape
    if "NextAIObjectKind" not in obj.PropertiesList:
        obj.addProperty("App::PropertyString", "NextAIObjectKind", "NextAI", "Stable native object role")
    obj.NextAIObjectKind = "floor_slab"
    _add_level_property(obj, level_id, level_name, floor_elevation_mm)
    if "NextAIOpeningCount" not in obj.PropertiesList:
        obj.addProperty("App::PropertyInteger", "NextAIOpeningCount", "NextAI", "Number of deliberate slab openings")
    obj.NextAIOpeningCount = len(opening_rectangles)
    if "NextAIOpeningsJSON" not in obj.PropertiesList:
        obj.addProperty("App::PropertyString", "NextAIOpeningsJSON", "NextAI", "Exact approved upper-slab opening rectangles in millimetres")
    obj.NextAIOpeningsJSON = json.dumps(
        [dict(item) for item in opening_rectangles],
        ensure_ascii=False, sort_keys=True, separators=(",", ":"),
    )
    doc.recompute()
    return obj


def _stair_profile_solid(
    App, Part, doc, *, x_mm: float, y_start_mm: float, z_start_mm: float,
    flight_width_mm: float, riser_count: int, tread_count: int,
    tread_depth_mm: float, riser_height_mm: float, direction: int, label: str,
):
    """Create a native solid flight with an explicit final rise to its landing."""
    try:
        profile_points = build_stair_flight_profile_points(
            x_mm=x_mm, y_start_mm=y_start_mm, z_start_mm=z_start_mm,
            riser_count=riser_count, tread_count=tread_count,
            tread_depth_mm=tread_depth_mm, riser_height_mm=riser_height_mm,
            direction=direction,
        )
    except StaircaseDesignError as exc:
        raise NativeBuildingError(str(exc)) from exc
    points = [App.Vector(x, y, z) for x, y, z in profile_points]
    wire = Part.makePolygon(points)
    if wire.isNull() or not wire.isValid():
        raise NativeBuildingError(f"Native stair flight '{label}' produced an invalid profile wire.")
    face = Part.Face(wire)
    solid = face.extrude(App.Vector(flight_width_mm, 0, 0))
    if solid.isNull() or not solid.isValid() or solid.Volume <= 0:
        raise NativeBuildingError(f"Native stair flight '{label}' failed solid geometry validation.")
    obj = doc.addObject("Part::Feature", "NextAIStairFlight")
    obj.Label = label
    obj.Shape = solid
    return obj


def _create_native_staircase(App, Part, doc, *, stair_spec: Mapping[str, Any],
                             source_level: Mapping[str, Any], upper_level: Mapping[str, Any]):
    stair_type = str(stair_spec.get("type", "")).strip().casefold()
    if stair_type not in {"dog_leg", "half_turn", "straight"}:
        raise NativeBuildingError(
            "The current native stair solid generator supports straight, dog_leg and half_turn. "
            "Quarter-turn and spiral solids remain gated."
        )
    width = float(stair_spec.get("clear_width_mm", 1000))
    tread = float(stair_spec.get("tread_depth_mm", 280))
    landing = float(stair_spec.get("landing_depth_mm", width))
    gap_key = "dog_leg_newel_gap_mm" if stair_type == "dog_leg" else "half_turn_open_well_mm"
    gap = float(stair_spec.get(gap_key, 150 if stair_type == "dog_leg" else 600))
    floor_height = (
        float(upper_level["finished_floor_elevation_mm"])
        - float(source_level["finished_floor_elevation_mm"])
    )
    try:
        result = generate_staircase_options(
            floor_height, clear_width_mm=width, tread_depth_mm=tread,
            landing_depth_mm=landing,
            dog_leg_newel_gap_mm=gap if stair_type == "dog_leg" else 150,
            half_turn_open_well_mm=gap if stair_type == "half_turn" else 600,
            include_types=[stair_type],
        )
    except StaircaseDesignError as exc:
        raise NativeBuildingError(str(exc)) from exc
    option = result["options"][0]
    footprint = option["footprint_mm"]
    well = stair_spec.get("stairwell_rect")
    if not isinstance(well, Mapping):
        raise NativeBuildingError("A confirmed stairwell_rect in plot coordinates is required.")
    x = float(well.get("x_mm", -1))
    y = float(well.get("y_mm", -1))
    well_width = float(well.get("width_mm", 0))
    well_depth = float(well.get("depth_mm", 0))
    if x < 0 or y < 0 or well_width <= 0 or well_depth <= 0:
        raise NativeBuildingError("The stairwell_rect must have a non-negative origin and positive dimensions.")
    if well_width + 1e-6 < footprint["width_mm"] or well_depth + 1e-6 < footprint["depth_mm"]:
        raise NativeBuildingError(
            f"The stair core ({well_width:.0f} × {well_depth:.0f} mm) is smaller than the "
            f"{stair_type} stair geometry ({footprint['width_mm']:.0f} × {footprint['depth_mm']:.0f} mm)."
        )
    source_plate = source_level["floor_plate"]
    if (x < source_plate["x_mm"] - 1e-6 or y < source_plate["y_mm"] - 1e-6 or
        x + well_width > source_plate["x_mm"] + source_plate["width_mm"] + 1e-6 or
        y + well_depth > source_plate["y_mm"] + source_plate["depth_mm"] + 1e-6):
        raise NativeBuildingError("The staircase footprint does not fit wholly inside the lower floor plate.")
    slab_opening = stair_spec.get("slab_opening_rect", well)
    if not isinstance(slab_opening, Mapping):
        raise NativeBuildingError("A separate slab_opening_rect must be confirmed.")
    opening_x = float(slab_opening.get("x_mm", -1))
    opening_y = float(slab_opening.get("y_mm", -1))
    opening_width = float(slab_opening.get("width_mm", 0))
    opening_depth = float(slab_opening.get("depth_mm", 0))
    if (opening_x < x - 1e-6 or opening_y < y - 1e-6 or opening_width <= 0 or opening_depth <= 0 or
        opening_x + opening_width > x + well_width + 1e-6 or opening_y + opening_depth > y + well_depth + 1e-6):
        raise NativeBuildingError("The upper slab opening must be positive and contained within the staircase footprint.")
    upper_plate = upper_level["floor_plate"]
    if (opening_x < upper_plate["x_mm"] - 1e-6 or opening_y < upper_plate["y_mm"] - 1e-6 or
        opening_x + opening_width > upper_plate["x_mm"] + upper_plate["width_mm"] + 1e-6 or
        opening_y + opening_depth > upper_plate["y_mm"] + upper_plate["depth_mm"] + 1e-6):
        raise NativeBuildingError("The upper slab opening does not fit inside the upper floor plate.")

    base_z = float(source_level["finished_floor_elevation_mm"])
    riser = float(option["riser_height_mm"])
    created = []
    flight_objects = []
    riser_counts = [int(value) for value in option["flight_riser_counts"]]
    tread_counts = [int(value) for value in option["flight_tread_counts"]]
    if len(riser_counts) != len(tread_counts) or not riser_counts:
        raise NativeBuildingError("The stair option must provide matching per-flight riser and tread counts.")
    if any(risers != treads + 1 for risers, treads in zip(riser_counts, tread_counts)):
        raise NativeBuildingError("Every native stair flight must have exactly one more riser than treads.")
    if sum(riser_counts) != int(option["riser_count"]):
        raise NativeBuildingError("Per-flight riser counts do not add up to the requested floor-to-floor rise.")
    expected_flight_treads = int(option["going_count"]) - (len(riser_counts) - 1)
    if sum(tread_counts) != expected_flight_treads:
        raise NativeBuildingError("Per-flight tread counts do not reconcile with total goings and intermediate landings.")

    if stair_type == "straight":
        if len(riser_counts) != 1:
            raise NativeBuildingError("A straight stair must contain exactly one flight.")
        flight_objects.append(_stair_profile_solid(
            App, Part, doc, x_mm=x, y_start_mm=y, z_start_mm=base_z,
            flight_width_mm=width, riser_count=riser_counts[0], tread_count=tread_counts[0],
            tread_depth_mm=tread, riser_height_mm=riser, direction=1,
            label="NextAI Straight Stair — Native Solid",
        ))
    else:
        if len(riser_counts) != 2:
            raise NativeBuildingError("A dog-leg/half-turn stair must contain exactly two flights.")
        first_risers, second_risers = riser_counts
        first_treads, second_treads = tread_counts
        first_run = first_treads * tread
        flight_objects.append(_stair_profile_solid(
            App, Part, doc, x_mm=x, y_start_mm=y, z_start_mm=base_z,
            flight_width_mm=width, riser_count=first_risers, tread_count=first_treads,
            tread_depth_mm=tread, riser_height_mm=riser, direction=1,
            label=f"NextAI {stair_type.replace('_', ' ').title()} Stair — Flight 1",
        ))
        flight_objects.append(_stair_profile_solid(
            App, Part, doc, x_mm=x + width + gap,
            y_start_mm=y + first_run + landing,
            z_start_mm=base_z + first_risers * riser,
            flight_width_mm=width, riser_count=second_risers, tread_count=second_treads,
            tread_depth_mm=tread, riser_height_mm=riser, direction=-1,
            label=f"NextAI {stair_type.replace('_', ' ').title()} Stair — Flight 2",
        ))
        landing_thickness = 150.0
        landing_level_z = base_z + first_risers * riser
        landing_obj = doc.addObject("Part::Box", "NextAIStairLanding")
        landing_obj.Label = f"NextAI {stair_type.replace('_', ' ').title()} Stair — Half-turn Landing"
        landing_obj.Length = 2 * width + gap
        landing_obj.Width = landing
        landing_obj.Height = landing_thickness
        landing_obj.Placement.Base = App.Vector(
            x, y + first_run, landing_level_z - landing_thickness
        )
        created.append(landing_obj)

    created.extend(flight_objects)

    for obj in created:
        _add_level_property(obj, str(source_level["level_id"]), str(source_level["level_name"]))
        if "NextAIStairType" not in obj.PropertiesList:
            obj.addProperty("App::PropertyString", "NextAIStairType", "NextAI", "Selected conceptual stair arrangement")
        obj.NextAIStairType = stair_type
        if "NextAIStairOptionId" not in obj.PropertiesList:
            obj.addProperty("App::PropertyString", "NextAIStairOptionId", "NextAI", "Stair geometry option")
        obj.NextAIStairOptionId = str(option["id"])
        shape = getattr(obj, "Shape", None)
        if shape is None or shape.isNull() or not shape.isValid() or shape.Volume <= 0:
            raise NativeBuildingError(f"Stair object '{obj.Label}' failed native solid validation.")
    doc.recompute()
    upper_floor_z = float(upper_level["finished_floor_elevation_mm"])
    intermediate_floor_z = base_z + (sum(riser_counts[:-1]) * riser if len(riser_counts) > 1 else 0.0)
    stair_top_z = float(flight_objects[-1].Shape.BoundBox.ZMax)
    landing_geometry_continuity_verified = False
    if len(flight_objects) > 1:
        def _native_bounds(shape):
            box = shape.BoundBox
            return {
                "x_min": float(box.XMin), "x_max": float(box.XMax),
                "y_min": float(box.YMin), "y_max": float(box.YMax),
                "z_min": float(box.ZMin), "z_max": float(box.ZMax),
            }
        try:
            landing_geometry_continuity_verified = verify_stair_landing_bounds(
                _native_bounds(flight_objects[0].Shape),
                _native_bounds(flight_objects[1].Shape),
                _native_bounds(created[0].Shape),
                clear_width_mm=width,
                landing_depth_mm=landing,
                flight_gap_mm=gap,
                intermediate_elevation_mm=intermediate_floor_z,
                upper_elevation_mm=upper_floor_z,
                tolerance_mm=1.0,
            )
        except StaircaseDesignError as exc:
            raise NativeBuildingError(f"Native stair landing continuity failed: {exc}") from exc
    elif abs(stair_top_z - upper_floor_z) > 1.0:
        raise NativeBuildingError(
            f"Native stair top elevation {stair_top_z:.2f} mm does not meet upper floor "
            f"elevation {upper_floor_z:.2f} mm (1 mm tolerance)."
        )
    return created, {
        "type": stair_type, "option": option,
        "stairwell_rect": {"x_mm": x, "y_mm": y, "width_mm": well_width, "depth_mm": well_depth},
        "source_level_id": source_level["level_id"], "upper_level_id": upper_level["level_id"],
        "riser_count": int(option["riser_count"]),
        "flight_riser_counts": list(riser_counts),
        "flight_tread_counts": list(tread_counts),
        "stair_top_elevation_mm": round(stair_top_z, 2),
        "upper_floor_elevation_mm": round(upper_floor_z, 2),
        "top_elevation_matches_upper_floor": True,
        "landing_geometry_continuity_verified": landing_geometry_continuity_verified,
        "intermediate_landing_top_elevation_mm": round(intermediate_floor_z, 2) if len(flight_objects) > 1 else None,
        "code_compliance": "not_checked",
    }



def _roof_wire(App, Part, points):
    vectors = [App.Vector(float(x), float(y), float(z)) for x, y, z in points]
    if len(vectors) < 4:
        raise NativeBuildingError("A roof section needs at least three unique points and a closing point.")
    if (vectors[0] - vectors[-1]).Length > 1e-6:
        vectors.append(vectors[0])
    wire = Part.makePolygon(vectors)
    if wire.isNull() or not wire.isValid():
        raise NativeBuildingError("FreeCAD could not create a valid roof section wire.")
    return wire


def _roof_rectangle_wire(App, Part, x, y, width, depth, elevation):
    return _roof_wire(App, Part, [
        (x, y, elevation), (x + width, y, elevation),
        (x + width, y + depth, elevation), (x, y + depth, elevation),
        (x, y, elevation),
    ])


def _create_native_roof(App, Part, doc, roof: Mapping[str, Any], level: Mapping[str, Any]):
    roof_type = str(roof.get("type", "")).strip().casefold()
    if roof_type not in {"flat", "gable", "hip", "shed", "mansard"}:
        raise NativeBuildingError("roof.type must be flat, gable, hip, shed or mansard.")
    try:
        pitch = float(roof.get("pitch_degrees", 30.0 if roof_type != "flat" else 0.0))
        thickness = float(roof.get("thickness_mm", 150.0))
        overhang = float(roof.get("overhang_mm", 300.0))
    except (TypeError, ValueError) as exc:
        raise NativeBuildingError("Roof pitch, thickness and overhang must be numeric.") from exc
    if not all(math.isfinite(value) for value in (pitch, thickness, overhang)):
        raise NativeBuildingError("Roof pitch, thickness and overhang must be finite.")
    if (roof_type == "flat" and not 0 <= pitch <= 10) or (
        roof_type != "flat" and not 1 <= pitch <= 60
    ):
        raise NativeBuildingError("Flat roofs accept 0–10 degrees; pitched roofs accept 1–60 degrees.")
    if not 50 <= thickness <= 500:
        raise NativeBuildingError("Roof thickness must be between 50 and 500 mm.")
    if not 0 <= overhang <= 1500:
        raise NativeBuildingError("Roof overhang must be between 0 and 1,500 mm.")

    plate = level["floor_plate"]
    x = float(plate["x_mm"]) - overhang
    y = float(plate["y_mm"]) - overhang
    width = float(plate["width_mm"]) + 2 * overhang
    depth = float(plate["depth_mm"]) + 2 * overhang
    eaves_z = (
        float(level["finished_floor_elevation_mm"])
        + float(level["clear_ceiling_height_mm"])
    )
    ridge_direction = str(roof.get("ridge_direction", "x")).strip().casefold()
    if ridge_direction not in {"x", "y"}:
        raise NativeBuildingError("roof.ridge_direction must be x or y.")
    shape = None

    if roof_type == "flat":
        shape = Part.makeBox(width, depth, thickness, App.Vector(x, y, eaves_z))
    elif roof_type in {"gable", "shed"}:
        cross_length = depth if ridge_direction == "x" else width
        run = width if ridge_direction == "x" else depth
        rise = (cross_length / 2.0 if roof_type == "gable" else cross_length) * math.tan(
            math.radians(pitch)
        )
        if rise <= 1 or rise > 10000:
            raise NativeBuildingError("The requested roof pitch produces an invalid roof rise.")
        if roof_type == "gable":
            cross = [
                (0.0, eaves_z),
                (cross_length / 2.0, eaves_z + rise),
                (cross_length, eaves_z),
                (cross_length, eaves_z - thickness),
                (cross_length / 2.0, eaves_z + rise - thickness),
                (0.0, eaves_z - thickness),
                (0.0, eaves_z),
            ]
        else:
            cross = [
                (0.0, eaves_z),
                (cross_length, eaves_z + rise),
                (cross_length, eaves_z + rise - thickness),
                (0.0, eaves_z - thickness),
                (0.0, eaves_z),
            ]
        if ridge_direction == "x":
            points = [(x + along, y + across, z) for across, z in cross for along in [0.0]]
            face = Part.Face(_roof_wire(App, Part, points))
            shape = face.extrude(App.Vector(run, 0, 0))
        else:
            points = [(x + across, y + along, z) for across, z in cross for along in [0.0]]
            face = Part.Face(_roof_wire(App, Part, points))
            shape = face.extrude(App.Vector(0, run, 0))
    else:
        min_span = min(width, depth)
        rise = (min_span / 2.0) * math.tan(math.radians(pitch))
        if rise <= 1 or rise > 10000:
            raise NativeBuildingError("The requested roof pitch produces an invalid roof rise.")
        base = _roof_rectangle_wire(App, Part, x, y, width, depth, eaves_z)
        inset = min_span * (0.22 if roof_type == "mansard" else 0.5)
        mid_x, mid_y = x + inset / 2.0, y + inset / 2.0
        mid_w, mid_d = width - inset, depth - inset
        if roof_type == "hip":
            ridge_width = max(100.0, mid_w - mid_d)
            ridge_depth = 100.0
            if mid_w >= mid_d:
                ridge_x = x + (width - ridge_width) / 2.0
                ridge_y = y + (depth - ridge_depth) / 2.0
            else:
                ridge_width, ridge_depth = 100.0, max(100.0, mid_d - mid_w)
                ridge_x = x + (width - ridge_width) / 2.0
                ridge_y = y + (depth - ridge_depth) / 2.0
            top = _roof_rectangle_wire(App, Part, ridge_x, ridge_y, ridge_width, ridge_depth, eaves_z + rise)
            shape = Part.makeLoft([base, top], True, True)
        else:
            middle = _roof_rectangle_wire(
                App, Part, mid_x, mid_y, mid_w, mid_d, eaves_z + rise * 0.58
            )
            top_inset = min_span * 0.38
            top_width = max(100.0, width - top_inset)
            top_depth = max(100.0, depth - top_inset)
            top_x = x + (width - top_width) / 2.0
            top_y = y + (depth - top_depth) / 2.0
            top = _roof_rectangle_wire(
                App, Part, top_x, top_y, top_width, top_depth, eaves_z + rise
            )
            shape = Part.makeLoft([base, middle, top], True, True)

    if shape is None or shape.isNull() or not shape.isValid() or shape.Volume <= 0:
        raise NativeBuildingError(f"The native {roof_type} roof failed solid geometry validation.")
    obj = doc.addObject("Part::Feature", "NextAINativeRoof")
    obj.Label = f"NextAI — {roof_type.title()} Roof — {level['level_name']}"
    obj.Shape = shape
    _add_level_property(obj, str(level["level_id"]), str(level["level_name"]))
    for name, prop_type, value, description in (
        ("NextAIRoofType", "App::PropertyString", roof_type, "Native roof geometry type"),
        ("NextAIRoofPitchDegrees", "App::PropertyAngle", pitch, "Proposed roof pitch"),
        ("NextAIRoofThicknessMm", "App::PropertyLength", thickness, "Roof thickness"),
        ("NextAIRoofOverhangMm", "App::PropertyLength", overhang, "Roof perimeter overhang"),
        ("NextAIRoofRidgeDirection", "App::PropertyString", ridge_direction, "Roof ridge direction"),
        ("NextAIRoofGeometryStatus", "App::PropertyString", "native_solid_validated", "Native solid geometry status"),
    ):
        if name not in obj.PropertiesList:
            obj.addProperty(prop_type, name, "NextAI Roof", description)
        setattr(obj, name, value)
    doc.recompute()
    if obj.Shape.isNull() or not obj.Shape.isValid() or obj.Shape.Volume <= 0:
        raise NativeBuildingError(f"The native {roof_type} roof failed post-recompute validation.")
    return obj


def build_multistorey_building(spec: Mapping[str, Any], user_approved: bool,
                               progress: Callable | None = None) -> dict[str, Any]:
    """Create independently positioned native storeys, slabs, open-to-below voids and stairs.

    Each level has its own floor_plan, floor_plate and vertical dimensions.
    One FreeCAD document transaction covers the complete build.
    """
    if user_approved is not True:
        raise PermissionError("The complete multi-storey proposal must be approved before modelling.")
    levels = spec.get("levels")
    if not isinstance(levels, list) or not 2 <= len(levels) <= 100:
        raise NativeBuildingError("A native multi-storey building requires 2 to 100 levels.")
    plot = spec.get("plot")
    if not isinstance(plot, Mapping):
        raise NativeBuildingError("A separate plot boundary is required.")
    voids = spec.get("voids", [])
    if not isinstance(voids, list):
        raise NativeBuildingError("The open-to-below void schedule must be a list.")
    try:
        stack = assemble_level_stack(plot=plot, levels=levels, voids=voids)
    except BuildingLevelError as exc:
        raise NativeBuildingError(str(exc)) from exc

    prepared = []
    for source, coordinated in zip(levels, stack["levels"]):
        floor_plan = source.get("floor_plan")
        if not isinstance(floor_plan, Mapping):
            raise NativeBuildingError(f"Storey '{coordinated['level_name']}' requires its own floor_plan.")
        try:
            plan = validate_floor_plan(floor_plan)
        except FloorPlanError as exc:
            raise NativeBuildingError(f"Storey '{coordinated['level_name']}' floor plan is invalid: {exc}") from exc
        plate = coordinated["floor_plate"]
        if (abs(plan["envelope"]["width_mm"] - plate["width_mm"]) > 1.0 or
            abs(plan["envelope"]["depth_mm"] - plate["depth_mm"]) > 1.0):
            raise NativeBuildingError(
                f"Storey '{coordinated['level_name']}' plan envelope must match its independent floor-plate dimensions."
            )
        prepared_plan = dict(floor_plan)
        prepared_plan["storey_id"] = coordinated["level_id"]
        prepared_plan["storey_name"] = coordinated["level_name"]
        prepared_plan["wall_height_mm"] = coordinated["clear_ceiling_height_mm"]
        prepared.append((prepared_plan, coordinated, plan))

    for void in stack["voids"]:
        target_id = void["upper_level_id"]
        target_level = next(level for _, level, _ in prepared if level["level_id"] == target_id)
        target_plan = next(plan for _, level, plan in prepared if level["level_id"] == target_id)
        plate = target_level["floor_plate"]
        for room in target_plan["rooms"]:
            rr = room["rect"]
            room_world = {
                "x_mm": plate["x_mm"] + rr["x_mm"], "y_mm": plate["y_mm"] + rr["y_mm"],
                "width_mm": rr["width_mm"], "depth_mm": rr["depth_mm"],
            }
            if _rectangles_overlap(void["rect"], room_world):
                raise NativeBuildingError(
                    f"Open-to-below void '{void['id']}' overlaps upper-level room '{room['name']}'."
                )

    staircases = spec.get("staircases")
    if staircases is None and isinstance(spec.get("staircase"), Mapping):
        staircases = [spec["staircase"]]
    if not isinstance(staircases, list) or len(staircases) != len(stack["levels"]) - 1:
        raise NativeBuildingError(
            "Provide one staircase arrangement and upper-slab opening for every adjacent pair of storeys."
        )
    level_ids = [item["level_id"] for item in stack["levels"]]
    stair_by_upper: dict[str, Mapping[str, Any]] = {}
    for stair in staircases:
        source_id = str(stair.get("source_level_id", "")).strip()
        upper_id = str(stair.get("upper_level_id", "")).strip()
        if source_id not in level_ids or upper_id not in level_ids or level_ids.index(upper_id) != level_ids.index(source_id) + 1:
            raise NativeBuildingError("Each staircase must connect a pair of adjacent levels in declared order.")
        if upper_id in stair_by_upper:
            raise NativeBuildingError("Only one primary staircase is currently accepted per level transition.")
        stair_by_upper[upper_id] = stair

    openings_by_upper: dict[str, list[Mapping[str, float]]] = {}
    for upper_id, stair in stair_by_upper.items():
        footprint = stair.get("stairwell_rect")
        if not isinstance(footprint, Mapping):
            raise NativeBuildingError(f"Staircase to '{upper_id}' requires a confirmed stairwell_rect.")
        footprint_rect = {
            "x_mm": float(footprint.get("x_mm", -1)), "y_mm": float(footprint.get("y_mm", -1)),
            "width_mm": float(footprint.get("width_mm", 0)), "depth_mm": float(footprint.get("depth_mm", 0)),
        }
        opening = stair.get("slab_opening_rect", footprint)
        if not isinstance(opening, Mapping):
            raise NativeBuildingError(f"Staircase to '{upper_id}' requires a confirmed slab_opening_rect.")
        opening_rect = {
            "x_mm": float(opening.get("x_mm", -1)), "y_mm": float(opening.get("y_mm", -1)),
            "width_mm": float(opening.get("width_mm", 0)), "depth_mm": float(opening.get("depth_mm", 0)),
        }
        for label, rect in (("staircase footprint", footprint_rect), ("slab opening", opening_rect)):
            if rect["x_mm"] < 0 or rect["y_mm"] < 0 or rect["width_mm"] <= 0 or rect["depth_mm"] <= 0:
                raise NativeBuildingError(f"The {label} must have a non-negative origin and positive dimensions.")
        if (opening_rect["x_mm"] < footprint_rect["x_mm"] - 1e-6 or
            opening_rect["y_mm"] < footprint_rect["y_mm"] - 1e-6 or
            opening_rect["x_mm"] + opening_rect["width_mm"] > footprint_rect["x_mm"] + footprint_rect["width_mm"] + 1e-6 or
            opening_rect["y_mm"] + opening_rect["depth_mm"] > footprint_rect["y_mm"] + footprint_rect["depth_mm"] + 1e-6):
            raise NativeBuildingError("The upper slab opening must fit inside the stair circulation footprint.")
        lower = next(level for level in stack["levels"] if level["level_id"] == str(stair["source_level_id"]))
        upper = next(level for level in stack["levels"] if level["level_id"] == upper_id)
        lower_plate = lower["floor_plate"]
        if (footprint_rect["x_mm"] < lower_plate["x_mm"] - 1e-6 or footprint_rect["y_mm"] < lower_plate["y_mm"] - 1e-6 or
            footprint_rect["x_mm"] + footprint_rect["width_mm"] > lower_plate["x_mm"] + lower_plate["width_mm"] + 1e-6 or
            footprint_rect["y_mm"] + footprint_rect["depth_mm"] > lower_plate["y_mm"] + lower_plate["depth_mm"] + 1e-6):
            raise NativeBuildingError(f"Lower floor '{stair['source_level_id']}' does not contain the staircase footprint.")
        plate = upper["floor_plate"]
        if (opening_rect["x_mm"] < plate["x_mm"] - 1e-6 or opening_rect["y_mm"] < plate["y_mm"] - 1e-6 or
            opening_rect["x_mm"] + opening_rect["width_mm"] > plate["x_mm"] + plate["width_mm"] + 1e-6 or
            opening_rect["y_mm"] + opening_rect["depth_mm"] > plate["y_mm"] + plate["depth_mm"] + 1e-6):
            raise NativeBuildingError(f"Upper floor '{upper_id}' does not contain the slab stair opening.")
        if any(v["upper_level_id"] == upper_id and _rectangles_overlap(opening_rect, v["rect"]) for v in stack["voids"]):
            raise NativeBuildingError("A staircase slab opening overlaps a separate open-to-below void.")
        openings_by_upper.setdefault(upper_id, []).append(opening_rect)

    App, Draft, Arch = _freecad_modules()
    import Part
    doc = App.ActiveDocument or App.newDocument("NextAI_MultiStorey")
    doc.openTransaction("NextAI: coordinated multi-storey building")
    created_levels = []
    created_slabs = []
    created_stairs = []
    stair_receipts = []
    try:
        voids_by_upper: dict[str, list[Mapping[str, float]]] = {}
        for item in stack["voids"]:
            voids_by_upper.setdefault(item["upper_level_id"], []).append(item["rect"])
        for upper_id, opening_list in openings_by_upper.items():
            voids_by_upper.setdefault(upper_id, []).extend(opening_list)

        for floor_plan, level, _validated_plan in prepared:
            result = build_floor_plan(
                floor_plan, user_approved=True, progress=progress,
                world_offset_mm=level["floor_plate"],
                base_elevation_mm=level["finished_floor_elevation_mm"],
                manage_transaction=False,
                generate_elevations=False,
            )
            slab = _create_checked_slab(
                App, Part, doc, level_id=level["level_id"], level_name=level["level_name"],
                plate=level["floor_plate"],
                floor_elevation_mm=level["finished_floor_elevation_mm"],
                slab_thickness_mm=level["slab_thickness_mm"],
                opening_rectangles=voids_by_upper.get(level["level_id"], []),
            )
            building_part = doc.getObject(result["building_part"])
            if building_part is None:
                raise NativeBuildingError(f"FreeCAD lost the {level['level_name']} BuildingPart.")
            _add_level_property(
                building_part, str(level["level_id"]), str(level["level_name"]),
                float(level["finished_floor_elevation_mm"]),
            )
            level_anchor_values = {
                "NextAILevelOrder": (int(level["sequence"]), "App::PropertyInteger"),
                "NextAIFloorPlateXMM": (float(level["floor_plate"]["x_mm"]), "App::PropertyFloat"),
                "NextAIFloorPlateYMM": (float(level["floor_plate"]["y_mm"]), "App::PropertyFloat"),
                "NextAIFloorPlateWidthMM": (float(level["floor_plate"]["width_mm"]), "App::PropertyFloat"),
                "NextAIFloorPlateDepthMM": (float(level["floor_plate"]["depth_mm"]), "App::PropertyFloat"),
            }
            for property_name, (property_value, property_type) in level_anchor_values.items():
                if property_name not in building_part.PropertiesList:
                    building_part.addProperty(property_type, property_name, "NextAI", "Verified native building level datum")
                setattr(building_part, property_name, property_value)
            for key in ("wall_objects", "space_objects", "room_labels", "dimension_objects", "opening_objects"):
                for object_name in result.get(key, []):
                    native_object = doc.getObject(object_name)
                    if native_object is None:
                        raise NativeBuildingError(f"FreeCAD lost native {level['level_name']} object '{object_name}'.")
                    _add_level_property(
                        native_object, str(level["level_id"]), str(level["level_name"]),
                        float(level["finished_floor_elevation_mm"]),
                    )
            building_part.addObject(slab)
            result["floor_slab"] = slab.Name
            result["wall_count"] = len(result["wall_objects"])
            result["space_count"] = len(result["space_objects"])
            result["opening_count"] = len(result.get("opening_objects", []))
            created_slabs.append(slab.Name)
            created_levels.append(result)

        roof_objects = []
        roof_spec = spec.get("roof")
        if roof_spec is not None:
            if not isinstance(roof_spec, Mapping):
                raise NativeBuildingError("The roof design must be an object with a confirmed roof type.")
            top_level = stack["levels"][-1]
            roof_object = _create_native_roof(App, Part, doc, roof_spec, top_level)
            top_building_part = doc.getObject(next(
                item["building_part"] for item in created_levels
                if item["storey_id"] == top_level["level_id"]
            ))
            if top_building_part is None:
                raise NativeBuildingError("FreeCAD lost the top-storey BuildingPart before roof grouping.")
            top_building_part.addObject(roof_object)
            roof_objects.append(roof_object.Name)

        for source_id, upper_id in zip(level_ids[:-1], level_ids[1:]):
            stair = stair_by_upper[upper_id]
            source_level = next(level for level in stack["levels"] if level["level_id"] == source_id)
            upper_level = next(level for level in stack["levels"] if level["level_id"] == upper_id)
            stair_objects, stair_receipt = _create_native_staircase(
                App, Part, doc, stair_spec=stair,
                source_level=source_level, upper_level=upper_level,
            )
            created_stairs.extend(stair_objects)
            stair_receipt["objects"] = [obj.Name for obj in stair_objects]
            stair_receipts.append(stair_receipt)
            source_part_name = next(item["building_part"] for item in created_levels if item["storey"] == source_level["level_name"])
            source_part = doc.getObject(source_part_name)
            if source_part is None:
                raise NativeBuildingError(f"FreeCAD lost the staircase source BuildingPart for '{source_id}'.")
            for stair_obj in stair_objects:
                source_part.addObject(stair_obj)

        doc.recompute()
        native_solids = []
        check_names = created_slabs + [obj.Name for obj in created_stairs] + roof_objects
        for name in check_names:
            obj = doc.getObject(name)
            if obj is None:
                raise NativeBuildingError(f"FreeCAD lost required native solid '{name}'.")
            shape = getattr(obj, "Shape", None)
            if shape is None or shape.isNull() or not shape.isValid() or shape.Volume <= 0:
                raise NativeBuildingError(f"Native solid '{obj.Label}' failed validation.")
            native_solids.append({
                "name": obj.Name, "label": obj.Label, "type_id": obj.TypeId,
                "volume_mm3": float(shape.Volume),
                "bbox_mm": {
                    "x": float(shape.BoundBox.XLength), "y": float(shape.BoundBox.YLength),
                    "z": float(shape.BoundBox.ZLength),
                },
            })
        doc.recompute()
        elevation_receipt = None
        if roof_objects:
            from elevation_builder import build_building_elevation_sheets
            elevation_receipt = build_building_elevation_sheets(
                level_ids=level_ids,
                user_approved=True,
                doc=doc,
            )
        doc.recompute()
        doc.commitTransaction()
    except Exception:
        doc.abortTransaction()
        doc.recompute()
        raise

    return {
        "status": "succeeded", "host": "freecad", "document": doc.Name,
        "level_count": len(created_levels),
        "levels": [
            {
                "level_id": item["storey_id"], "level_name": item["storey"],
                "floor_elevation_mm": item["base_elevation_mm"],
                "floor_plate": next(level["floor_plate"] for level in stack["levels"] if level["level_id"] == item["storey_id"]),
                "building_part": item["building_part"], "floor_slab": item["floor_slab"],
                "wall_count": item["wall_count"], "space_count": item["space_count"],
                "opening_count": item["opening_count"],
                "opening_objects": list(item.get("opening_objects", [])),
            }
            for item in created_levels
        ],
        "voids": stack["voids"], "staircases": stair_receipts,
        "stair_objects": [obj.Name for obj in created_stairs],
        "slab_objects": created_slabs, "roof_objects": roof_objects,
        "roof_type": str(roof_spec.get("type")) if isinstance(roof_spec, Mapping) else None,
        "roof_status": "native_solid_validated" if roof_objects else "not_requested",
        "elevation_page": (elevation_receipt or {}).get("page"),
        "elevation_template": (elevation_receipt or {}).get("template_object"),
        "elevation_views": [item["name"] for item in (elevation_receipt or {}).get("elevation_views", [])],
        "elevation_status": "native_techdraw_views_created" if elevation_receipt else "not_generated_no_approved_roof",
        "elevation_receipt": elevation_receipt,
        "native_solid_validation": "PASS",
        "save_reopen": "not_performed",
        "structural_design": "not_included", "code_compliance": "not_assessed",
    }
