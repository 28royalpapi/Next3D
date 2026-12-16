"""Create an approved multi-storey building as editable native FreeCAD Arch/Part objects.

Architectural rooms, walls, levels, room-area schedules, doors/windows and
schematic service routes are represented as native FreeCAD objects. MEP routes
are coordination geometry, not calculated or construction-ready services.
"""
from __future__ import annotations

from typing import Any, Callable, Mapping
import math

from building_model_contract import validate_building_model
from floorplan_contract import wall_segments


def _modules():
    try:
        import FreeCAD as App
        import Draft
        import Arch
        import Part
    except ImportError as exc:
        raise RuntimeError("The building-model builder must run inside FreeCAD's embedded Python.") from exc
    return App, Draft, Arch, Part


def _property(obj, prop_type: str, name: str, value: Any, description: str) -> None:
    if name not in list(getattr(obj, "PropertiesList", [])):
        obj.addProperty(prop_type, name, "NextAI", description)
    setattr(obj, name, value)


def _vector(App, x: float, y: float, z: float):
    return App.Vector(float(x), float(y), float(z))


def _edge_key(a: tuple[float, float], b: tuple[float, float]) -> tuple[tuple[float, float], tuple[float, float]]:
    p1 = (round(float(a[0]), 3), round(float(a[1]), 3))
    p2 = (round(float(b[0]), 3), round(float(b[1]), 3))
    return tuple(sorted((p1, p2)))


def _point_on_segment(point, start, end, tolerance=1e-3):
    px, py = point
    ax, ay = start
    bx, by = end
    dx, dy = bx - ax, by - ay
    length_squared = dx * dx + dy * dy
    if length_squared <= 1e-12:
        return False
    cross = (px - ax) * dy - (py - ay) * dx
    if abs(cross) > tolerance * max(1.0, math.sqrt(length_squared)):
        return False
    projection = (px - ax) * dx + (py - ay) * dy
    return -tolerance <= projection <= length_squared + tolerance


def _find_host_wall(wall_map, target_key):
    direct = wall_map.get(target_key)
    if direct is not None:
        return direct
    target_start, target_end = target_key
    for host_key, host in wall_map.items():
        host_start, host_end = host_key
        if (_point_on_segment(target_start, host_start, host_end)
                and _point_on_segment(target_end, host_start, host_end)):
            return host
    return None


def _room_wall_edge(rect: Mapping[str, float], wall: str):
    x, y = rect["x_mm"], rect["y_mm"]
    w, d = rect["width_mm"], rect["depth_mm"]
    edges = {
        "south": ((x, y), (x + w, y)),
        "east": ((x + w, y), (x + w, y + d)),
        "north": ((x + w, y + d), (x, y + d)),
        "west": ((x, y + d), (x, y)),
    }
    return edges[wall]


def _set_ifc_type(obj, value: str) -> None:
    if "IfcType" not in list(getattr(obj, "PropertiesList", [])):
        try:
            obj.addProperty("App::PropertyEnumeration", "IfcType", "IFC", "IFC entity type")
            obj.IfcType = [
                "BuildingElementProxy", "Window", "Door",
                "PipeSegment", "DuctSegment", "CableCarrierSegment",
            ]
        except Exception:
            try:
                obj.addProperty("App::PropertyString", "IfcType", "IFC", "IFC entity type")
            except Exception:
                return
    try:
        obj.IfcType = value
    except Exception:
        # Keep the explicit NextAI semantic properties even on hosts whose
        # installed Arch/IFC schema does not expose this IFC enumeration value.
        pass


def _add_straight_stairs(App, doc, floor, next_floor, circulation, footprint_origin, created):
    rise = float(next_floor["elevation_mm"] - floor["elevation_mm"])
    riser_target = float(circulation.get("riser_mm", 175))
    tread = float(circulation.get("tread_mm", 280))
    risers = max(2, int(round(rise / riser_target)))
    actual_riser = rise / risers
    if not 150.0 <= actual_riser <= 200.0:
        raise ValueError(
            f"Straight stairs from {floor['name']} to {next_floor['name']} would have "
            f"{actual_riser:.1f} mm risers; revise the floor-to-floor height or stair dimensions."
        )
    tread_count = risers - 1
    shaft = circulation["shaft_rect"]
    direction = str(circulation.get("run_direction", "north")).casefold()
    flight_width = float(circulation.get("flight_width_mm", shaft["width_mm"]))
    if not 900 <= flight_width <= min(2_500, shaft["width_mm"]):
        raise ValueError("The stair flight width must be 900 mm or greater and fit inside the stair shaft.")
    required_run = tread_count * tread
    usable_run = shaft["depth_mm"] if direction in {"north", "south"} else shaft["width_mm"]
    if required_run > usable_run + 1e-6:
        raise ValueError(
            f"The stair run needs {required_run:.0f} mm but the shaft has only {usable_run:.0f} mm."
        )
    if direction not in {"north", "south", "east", "west"}:
        raise ValueError("Straight stair run_direction must be north, south, east or west.")
    ox, oy = footprint_origin
    x0, y0 = ox + shaft["x_mm"], oy + shaft["y_mm"]
    base_z = floor["elevation_mm"]
    thickness = 40.0
    for index in range(tread_count):
        z = base_z + (index + 1) * actual_riser - thickness
        if direction == "north":
            base = (x0, y0 + index * tread, z)
            dims = (flight_width, tread, thickness)
        elif direction == "south":
            base = (x0, y0 + shaft["depth_mm"] - (index + 1) * tread, z)
            dims = (flight_width, tread, thickness)
        elif direction == "east":
            base = (x0 + index * tread, y0, z)
            dims = (tread, flight_width, thickness)
        else:
            base = (x0 + shaft["width_mm"] - (index + 1) * tread, y0, z)
            dims = (tread, flight_width, thickness)
        obj = doc.addObject("Part::Box", "NextAIStairTread")
        obj.Label = f"Stair {floor['name']} to {next_floor['name']} — tread {index + 1:02d}"
        obj.Length, obj.Width, obj.Height = dims
        obj.Placement.Base = _vector(App, *base)
        _property(obj, "App::PropertyString", "NextAIComponentRole", "stair_tread", "NextAI component classification")
        created.append(obj)


def _add_lift_shaft_reservation(App, Draft, doc, floor, circulation, footprint_origin, created):
    """Draw the reserved lift shaft on each level; this is not a lift installation."""
    shaft = circulation["shaft_rect"]
    ox, oy = footprint_origin
    placement = App.Placement(
        _vector(App, ox + shaft["x_mm"], oy + shaft["y_mm"], floor["elevation_mm"]),
        App.Rotation(),
    )
    outline = Draft.make_rectangle(
        shaft["width_mm"], shaft["depth_mm"], placement=placement, face=False
    )
    if outline is None:
        raise RuntimeError(f"FreeCAD failed to draw the lift shaft reservation on {floor['name']}.")
    outline.Label = f"{floor['name']} — Lift shaft reservation (no lift assembly)"
    _property(
        outline, "App::PropertyString", "NextAIValidationStatus",
        "reservation_only", "This outline reserves space; it is not a lift or lift design."
    )
    created.append(outline)


def _create_opening(App, Draft, Arch, doc, opening, room, wall_map, footprint_origin, elevation, created):
    edge_a, edge_b = _room_wall_edge(room["rect"], opening["wall"])
    key = _edge_key(
        (edge_a[0] + footprint_origin[0], edge_a[1] + footprint_origin[1]),
        (edge_b[0] + footprint_origin[0], edge_b[1] + footprint_origin[1]),
    )
    host = _find_host_wall(wall_map, key)
    if host is None:
        raise RuntimeError(
            f"No native wall was found for {opening['kind']} '{opening['id']}' "
            f"on {room['name']} ({opening['wall']})."
        )
    dx, dy = edge_b[0] - edge_a[0], edge_b[1] - edge_a[1]
    length = math.hypot(dx, dy)
    direction = _vector(App, dx / length, dy / length, 0)
    vertical = _vector(App, 0, 0, 1)
    normal = direction.cross(vertical)
    rotation = App.Rotation(direction, vertical, normal, "ZXY")
    start_x = edge_a[0] + direction.x * opening["offset_mm"] + footprint_origin[0]
    start_y = edge_a[1] + direction.y * opening["offset_mm"] + footprint_origin[1]
    base = _vector(App, start_x, start_y, elevation + opening["sill_height_mm"])
    placement = App.Placement(base, rotation)
    profile = Draft.make_rectangle(
        opening["width_mm"], opening["height_mm"], placement=placement, face=False
    )
    if profile is None:
        raise RuntimeError(f"FreeCAD failed to create the profile for opening '{opening['id']}'.")
    obj = Arch.makeWindow(
        baseobj=profile,
        width=opening["width_mm"],
        height=opening["height_mm"],
        name="NextAI_" + opening["kind"].title(),
    )
    if obj is None:
        raise RuntimeError(f"FreeCAD failed to create the Arch {opening['kind']} '{opening['id']}'.")
    obj.Label = f"{opening['kind'].title()} — {opening['id']}"
    _set_ifc_type(obj, "Door" if opening["kind"] == "door" else "Window")
    _property(obj, "App::PropertyString", "NextAIOpeningId", opening["id"], "Stable opening id")
    _property(obj, "App::PropertyString", "NextAIDimensionStatus", opening["dimension_status"], "Dimension provenance")
    Arch.addComponents(obj, host)
    doc.recompute()
    created.append(obj)


def _create_mep_route(App, Draft, Arch, Part, doc, route, footprint_origin, created):
    ox, oy = footprint_origin
    points = [
        _vector(App, point[0] + ox, point[1] + oy, point[2])
        for point in route["points_mm"]
    ]
    if route["route_type"] in {"pipe", "conduit"}:
        baseline = Draft.make_wire(points, closed=False, face=False)
        if baseline is None:
            raise RuntimeError(f"FreeCAD failed to create MEP route '{route['id']}'.")
        obj = Arch.makePipe(
            baseobj=baseline,
            diameter=route["diameter_mm"],
            name="NextAIServicePipe",
        )
        if obj is None:
            raise RuntimeError(f"FreeCAD failed to create pipe/conduit '{route['id']}'.")
        _set_ifc_type(obj, "CableCarrierSegment" if route["route_type"] == "conduit" else "PipeSegment")
        _property(obj, "App::PropertyFloat", "NextAIDiameterMM", route["diameter_mm"], "Nominal route diameter in millimetres")
    else:
        segments = []
        width = route["width_mm"]
        height = route["height_mm"]
        for index, (start, end) in enumerate(zip(points, points[1:]), start=1):
            delta = end - start
            nonzero = [abs(delta.x) > 1e-6, abs(delta.y) > 1e-6, abs(delta.z) > 1e-6]
            if sum(nonzero) != 1:
                raise ValueError(
                    f"Rectangular duct '{route['id']}' segment {index} must be axis-aligned; "
                    "diagonal duct geometry is not guessed."
                )
            if nonzero[0]:
                box = Part.makeBox(abs(delta.x), width, height,
                                   _vector(App, min(start.x, end.x), start.y - width / 2, start.z - height / 2))
            elif nonzero[1]:
                box = Part.makeBox(width, abs(delta.y), height,
                                   _vector(App, start.x - width / 2, min(start.y, end.y), start.z - height / 2))
            else:
                box = Part.makeBox(width, height, abs(delta.z),
                                   _vector(App, start.x - width / 2, start.y - height / 2, min(start.z, end.z)))
            segments.append(box)
        obj = doc.addObject("Part::Feature", "NextAIDuct")
        obj.Shape = Part.makeCompound(segments)
        _set_ifc_type(obj, "DuctSegment")
        _property(obj, "App::PropertyFloat", "NextAIWidthMM", width, "Duct width in millimetres")
        _property(obj, "App::PropertyFloat", "NextAIHeightMM", height, "Duct height in millimetres")
    obj.Label = f"{route['discipline'].title()} — {route['system_name']} — {route['id']}"
    _property(obj, "App::PropertyString", "NextAIServiceDiscipline", route["discipline"], "MEP discipline")
    _property(obj, "App::PropertyString", "NextAISystemName", route["system_name"], "User-defined service system")
    _property(obj, "App::PropertyString", "NextAIValidationStatus", "schematic_only", "This route has not had engineering calculations or code checks")
    created.append(obj)


def build_building_model(
    spec: Mapping[str, Any],
    user_approved: bool,
    progress: Callable | None = None,
    document=None,
    manage_transaction: bool = True,
) -> dict[str, Any]:
    if user_approved is not True:
        raise PermissionError("The multi-storey building proposal must be explicitly approved before modelling.")
    model = validate_building_model(spec)
    App, Draft, Arch, Part = _modules()
    doc = document or App.ActiveDocument or App.newDocument("NextAI_Building")
    ox, oy = model["footprint"]["x_mm"], model["footprint"]["y_mm"]
    building_group = doc.addObject("App::DocumentObjectGroup", "NextAIBuilding")
    building_group.Label = model["building_name"]
    created_by_storey = {}
    all_created = [building_group]
    total_steps = sum(
        len(wall_segments({
            "schema_version": "1.0.0", "units": "mm",
            "envelope": {"width_mm": model["footprint"]["width_mm"], "depth_mm": model["footprint"]["depth_mm"]},
            "wall_height_mm": floor["wall_height_mm"], "wall_thickness_mm": floor["wall_thickness_mm"],
            "rooms": floor["rooms"], "storey_name": floor["name"],
        })) + len(floor["rooms"]) * 3 + len(floor["openings"])
        for floor in model["storeys"]
    ) + len(model["mep_routes"])
    completed = 0
    if manage_transaction:
        doc.openTransaction("NextAI: create approved multi-storey building")
    try:
        site = Draft.make_rectangle(
            model["site"]["width_mm"], model["site"]["depth_mm"],
            placement=App.Placement(_vector(App, 0, 0, 0), App.Rotation()), face=False,
        )
        site.Label = f"Land boundary — {model['site']['area_m2']:.2f} m²"
        _property(site, "App::PropertyFloat", "NextAISiteAreaM2", model["site"]["area_m2"], "Land area in square metres")
        all_created.append(site)
        building_group.addObject(site)
        footprint = Draft.make_rectangle(
            model["footprint"]["width_mm"], model["footprint"]["depth_mm"],
            placement=App.Placement(_vector(App, ox, oy, 0), App.Rotation()), face=False,
        )
        footprint.Label = f"Building footprint — {model['footprint']['area_m2']:.2f} m²"
        _property(footprint, "App::PropertyFloat", "NextAIFootprintAreaM2", model["footprint"]["area_m2"], "Footprint area in square metres")
        all_created.append(footprint)
        building_group.addObject(footprint)

        for floor_index, floor in enumerate(model["storeys"]):
            plan = {
                "schema_version": "1.0.0", "units": "mm",
                "building_name": model["building_name"], "building_type": model["building_type"],
                "storey_name": floor["name"],
                "envelope": {"width_mm": model["footprint"]["width_mm"], "depth_mm": model["footprint"]["depth_mm"]},
                "wall_height_mm": floor["wall_height_mm"], "wall_thickness_mm": floor["wall_thickness_mm"],
                "rooms": floor["rooms"], "openings": [],
            }
            segments = wall_segments(plan)
            wall_map = {}
            created_walls = []
            created_spaces = []
            created_labels = []
            created_dimensions = []
            created_openings = []
            created_stairs = []
            created_lift_reservations = []
            for index, segment in enumerate(segments, start=1):
                start = _vector(App, segment["start_mm"][0] + ox, segment["start_mm"][1] + oy, floor["elevation_mm"])
                end = _vector(App, segment["end_mm"][0] + ox, segment["end_mm"][1] + oy, floor["elevation_mm"])
                baseline = Draft.make_wire([start, end], closed=False, face=False)
                if baseline is None:
                    raise RuntimeError(f"FreeCAD failed to create wall baseline {index} on {floor['name']}.")
                wall = Arch.makeWall(
                    baseline, width=floor["wall_thickness_mm"],
                    height=floor["wall_height_mm"], name="NextAIWall",
                )
                if wall is None:
                    raise RuntimeError(f"FreeCAD failed to create native wall {index} on {floor['name']}.")
                wall.Label = f"{floor['name']} — {'Exterior' if segment['kind'] == 'exterior' else 'Partition'} wall {index:02d}"
                wall_map[_edge_key(tuple(segment["start_mm"]), tuple(segment["end_mm"]))] = wall
                created_walls.append(wall)
                completed += 1
                if progress:
                    progress(completed, total_steps, "create_arch_wall")

            room_lookup = {room["id"]: room for room in floor["rooms"]}
            for room in floor["rooms"]:
                rect = room["rect"]
                volume = doc.addObject("Part::Box", "NextAIRoomVolume")
                volume.Label = f"{floor['name']} — {room['name']} room volume"
                volume.Length = rect["width_mm"]
                volume.Width = rect["depth_mm"]
                volume.Height = floor["wall_height_mm"]
                volume.Placement.Base = _vector(App, ox + rect["x_mm"], oy + rect["y_mm"], floor["elevation_mm"])
                doc.recompute()
                space = Arch.makeSpace(baseobj=volume, name="NextAISpace")
                if space is None:
                    raise RuntimeError(f"FreeCAD could not create Arch Space '{room['name']}' on {floor['name']}.")
                space.Label = f"{floor['name']} — {room['name']}"
                _property(space, "App::PropertyString", "NextAIRoomId", room["id"], "Stable room identifier")
                _property(space, "App::PropertyFloat", "NextAIRoomAreaM2", room["area_m2"], "Room area in square metres")
                _property(space, "App::PropertyString", "NextAIStorey", floor["name"], "Storey name")
                _property(space, "App::PropertyString", "NextAIDimensionStatus", room["dimension_status"], "Dimension provenance")
                volume.Visibility = False
                created_spaces.append(space)
                completed += 1
                if progress:
                    progress(completed, total_steps, "create_arch_space")

                centre = _vector(
                    App,
                    ox + rect["x_mm"] + rect["width_mm"] / 2,
                    oy + rect["y_mm"] + rect["depth_mm"] / 2,
                    floor["elevation_mm"] + 50,
                )
                label = Draft.make_text(
                    [f"{room['name']} — {room['area_m2']:.2f} m²"],
                    placement=App.Placement(centre, App.Rotation()), height=180,
                )
                label.Label = f"Room area — {floor['name']} — {room['name']}"
                created_labels.append(label)
                completed += 1
                if progress:
                    progress(completed, total_steps, "create_room_area_label")

                start = _vector(App, ox + rect["x_mm"], oy + rect["y_mm"], floor["elevation_mm"] + 25)
                end = _vector(App, ox + rect["x_mm"] + rect["width_mm"], oy + rect["y_mm"], floor["elevation_mm"] + 25)
                dim_point = _vector(App, (start.x + end.x) / 2, start.y - 250, start.z)
                dimension = Draft.make_dimension(start, end, dim_point)
                dimension.Label = f"Width — {floor['name']} — {room['name']}"
                created_dimensions.append(dimension)
                completed += 1
                if progress:
                    progress(completed, total_steps, "create_room_dimension")

            for opening in floor["openings"]:
                _create_opening(
                    App, Draft, Arch, doc, opening, room_lookup[opening["room_id"]],
                    wall_map, (ox, oy), floor["elevation_mm"], created_openings,
                )
                completed += 1
                if progress:
                    progress(completed, total_steps, "create_arch_opening")

            if floor_index < len(model["storeys"]) - 1 and model["vertical_circulation"].get("kind") in {"stairs", "stairs_and_lift"}:
                _add_straight_stairs(
                    App, doc, floor, model["storeys"][floor_index + 1],
                    model["vertical_circulation"], (ox, oy), created_stairs,
                )
            if model["vertical_circulation"].get("kind") in {"lift", "stairs_and_lift"}:
                _add_lift_shaft_reservation(
                    App, Draft, doc, floor, model["vertical_circulation"],
                    (ox, oy), created_lift_reservations,
                )

            doc.recompute()
            grouped = (created_walls + created_spaces + created_labels + created_dimensions
                       + created_openings + created_stairs + created_lift_reservations)
            building_part = Arch.makeBuildingPart(objectslist=grouped, name="NextAIStorey")
            if building_part is None:
                raise RuntimeError(f"FreeCAD failed to create the BuildingPart for {floor['name']}.")
            building_part.Label = f"{floor['name']} — {floor['floor_area_m2']:.2f} m²"
            building_group.addObject(building_part)
            created_by_storey[floor["name"]] = {
                "building_part": building_part.Name,
                "wall_objects": [obj.Name for obj in created_walls],
                "space_objects": [obj.Name for obj in created_spaces],
                "opening_objects": [obj.Name for obj in created_openings],
                "stair_objects": [obj.Name for obj in created_stairs],
                "lift_shaft_reservations": [obj.Name for obj in created_lift_reservations],
                "room_areas_m2": {room["name"]: room["area_m2"] for room in floor["rooms"]},
                "floor_area_m2": floor["floor_area_m2"],
            }
            all_created.extend(grouped + [building_part])
            doc.recompute()

        mep_objects = []
        for route in model["mep_routes"]:
            _create_mep_route(App, Draft, Arch, Part, doc, route, (ox, oy), mep_objects)
            doc.recompute()
            completed += 1
            if progress:
                progress(completed, total_steps, "create_schematic_mep_route")
        all_created.extend(mep_objects)
        for obj in mep_objects:
            building_group.addObject(obj)
        route_names = [obj.Name for obj in mep_objects]

        invalid = []
        for obj in all_created:
            shape = getattr(obj, "Shape", None)
            if shape is not None and (shape.isNull() or not shape.isValid()):
                invalid.append(obj.Label)
        if invalid:
            raise RuntimeError("The native building model has invalid shapes: " + ", ".join(invalid))
        doc.recompute()
        if manage_transaction:
            doc.commitTransaction()
    except Exception:
        if manage_transaction:
            doc.abortTransaction()
        doc.recompute()
        raise

    return {
        "status": "succeeded",
        "host": "freecad",
        "document": doc.Name,
        "building_group": building_group.Name,
        "site_area_m2": model["site"]["area_m2"],
        "footprint_area_m2": model["footprint"]["area_m2"],
        "storey_count": len(model["storeys"]),
        "storeys": created_by_storey,
        "mep_routes": route_names,
        "mep_route_count": len(route_names),
        "mep_validation": "schematic_geometry_only",
        "design_status": "schematic_proposal",
        "units": "mm; room and floor areas displayed in m²",
        "save_reopen": "not_performed_by_builder",
        "deliverable": "editable Arch walls, Arch spaces, BuildingParts, doors/windows, preliminary stairs, lift-shaft reservations and schematic native service geometry",
        "engineering_limitations": [
            "The generated service routes are not circuit-connected, airflow-sized, pressure-loss-checked or code-certified.",
            "Only straight stair flights are generated; the stair geometry is preliminary and not a code-compliance calculation.",
            "Structural design, foundation design, fire strategy, accessibility and statutory setbacks still require jurisdiction-specific engineering review.",
        ],
    }
