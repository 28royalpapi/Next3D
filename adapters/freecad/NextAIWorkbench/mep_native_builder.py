"""Native FreeCAD schematic MEP drawing writer.

Writes proposed electrical, mechanical and plumbing symbols/routes as editable
FreeCAD Draft/Part geometry grouped by discipline. This is a host-native
schematic deliverable only. It does NOT perform engineering calculations or
assert construction/code approval.
"""
from __future__ import annotations

import math
from typing import Any, Mapping

from mep_drawing_generator import MEPDrawingError, generate_mep_drawing


class NativeMEPError(ValueError):
    pass


def _freecad_modules():
    try:
        import FreeCAD as App
        import Draft
        import Part
    except ImportError as exc:
        raise RuntimeError("The NextAI MEP writer must run inside FreeCAD's embedded Python.") from exc
    return App, Draft, Part


def _add_text_property(obj, name: str, value: str, description: str) -> None:
    if name not in obj.PropertiesList:
        obj.addProperty("App::PropertyString", name, "NextAI MEP", description)
    setattr(obj, name, str(value))


def _validate_drawing(plan: Mapping[str, Any], drawing: Mapping[str, Any]) -> None:
    if drawing.get("drawing_type") != "coordinated_mep_floor_plan":
        raise NativeMEPError("The input is not a coordinated MEP floor-plan drawing.")
    if drawing.get("units") != "mm":
        raise NativeMEPError("Native MEP geometry must use millimetres.")
    if drawing.get("approval_required") is not True:
        raise NativeMEPError("The MEP proposal must preserve its explicit approval gate.")
    validation = drawing.get("engineering_validation")
    if not isinstance(validation, Mapping) or validation.get("status") != "not_performed":
        raise NativeMEPError("The current native MEP writer only accepts explicitly unvalidated schematic proposals.")
    if drawing.get("jurisdiction") is None or not isinstance(drawing.get("standards"), Mapping):
        raise NativeMEPError("The MEP drawing must preserve jurisdiction and discipline design-basis labels.")
    services = drawing.get("services")
    supported_services = {"electrical", "mechanical", "plumbing"}
    if (not isinstance(services, list) or not services or
        any(not isinstance(service, str) or service not in supported_services for service in services) or
        len(set(services)) != len(services)):
        raise NativeMEPError("MEP services must be a non-empty, unique list of supported disciplines.")
    elements = drawing.get("elements", [])
    routes = drawing.get("routes", [])
    if not isinstance(elements, list) or not isinstance(routes, list):
        raise NativeMEPError("MEP elements and routes must be lists.")
    rooms = {str(room["id"]): room for room in plan.get("rooms", [])}
    ids: set[str] = set()
    for element in drawing.get("elements", []):
        element_id = str(element.get("id", "")).strip()
        if not element_id or element_id in ids:
            raise NativeMEPError("MEP device IDs must be globally unique and non-empty.")
        ids.add(element_id)
        if element.get("discipline") not in services:
            raise NativeMEPError(f"MEP device '{element_id}' uses a discipline not declared by this sheet.")
        room_id = str(element.get("room_id", ""))
        if room_id not in rooms:
            raise NativeMEPError(f"MEP device '{element_id}' references an unknown architectural room.")
        rect = rooms[room_id]["rect"]
        x, y = float(element["x_mm"]), float(element["y_mm"])
        if not math.isfinite(x) or not math.isfinite(y):
            raise NativeMEPError(f"MEP device '{element_id}' coordinates must be finite.")
        if not (
            float(rect["x_mm"]) - 1 <= x <= float(rect["x_mm"]) + float(rect["width_mm"]) + 1 and
            float(rect["y_mm"]) - 1 <= y <= float(rect["y_mm"]) + float(rect["depth_mm"]) + 1
        ):
            raise NativeMEPError(f"MEP device '{element_id}' lies outside its assigned room.")
    for route in drawing.get("routes", []):
        route_id = str(route.get("id", "")).strip()
        if not route_id or route_id in ids:
            raise NativeMEPError("MEP route IDs must be globally unique and non-empty.")
        ids.add(route_id)
        if route.get("discipline") not in services:
            raise NativeMEPError(f"MEP route '{route_id}' uses a discipline not declared by this sheet.")
        points = route.get("points")
        if not isinstance(points, list) or len(points) < 2:
            raise NativeMEPError(f"MEP route '{route_id}' needs at least two points.")
        previous = None
        for point in points:
            if not isinstance(point, Mapping):
                raise NativeMEPError(f"MEP route '{route_id}' contains a malformed point.")
            x, y = float(point["x_mm"]), float(point["y_mm"])
            if not math.isfinite(x) or not math.isfinite(y):
                raise NativeMEPError(f"MEP route '{route_id}' coordinates must be finite.")
            if not (0 <= x <= float(plan["envelope"]["width_mm"]) and
                    0 <= y <= float(plan["envelope"]["depth_mm"])):
                raise NativeMEPError(f"MEP route '{route_id}' lies outside the architectural envelope.")
            if previous is not None and math.hypot(x - previous[0], y - previous[1]) <= 1e-6:
                raise NativeMEPError(f"MEP route '{route_id}' contains a zero-length consecutive segment.")
            previous = (x, y)


def build_native_mep_schematic(
    architectural_plan: Mapping[str, Any],
    drawing: Mapping[str, Any],
    *,
    user_approved: bool,
    label_height_mm: float = 140.0,
    level_id: str = "",
    level_name: str | None = None,
    finished_floor_elevation_mm: float = 0.0,
    world_offset_x_mm: float = 0.0,
    world_offset_y_mm: float = 0.0,
    marker_z_mm: float | None = None,
    manage_transaction: bool = True,
) -> dict[str, Any]:
    """Create editable FreeCAD vector objects for an approved schematic MEP drawing.

    A multi-storey package caller may provide the outer document transaction and
    set manage_transaction=False so the entire package commits or rolls back as
    one native operation.
    """
    if user_approved is not True:
        raise PermissionError("The MEP schematic must be explicitly approved before native FreeCAD writes.")
    _validate_drawing(architectural_plan, drawing)
    App, Draft, Part = _freecad_modules()
    doc = App.ActiveDocument or App.newDocument("NextAI_MEP_Schematic")
    if not all(math.isfinite(float(value)) for value in (
        finished_floor_elevation_mm, world_offset_x_mm, world_offset_y_mm,
    )):
        raise NativeMEPError("MEP level elevation and floor-plate offsets must be finite.")
    marker_z = (
        float(marker_z_mm) if marker_z_mm is not None
        else float(finished_floor_elevation_mm) + float(architectural_plan.get("wall_height_mm", 3000)) + 250.0
    )
    if not math.isfinite(marker_z):
        raise NativeMEPError("MEP drawing elevation must be finite.")
    display_level = level_name or str(drawing.get("storey_name", "Ground Floor"))
    radius = 110.0
    if not math.isfinite(label_height_mm) or label_height_mm <= 0:
        raise NativeMEPError("MEP annotation height must be a positive millimetre value.")
    created: list[Any] = []
    groups: dict[str, Any] = {}

    if manage_transaction:
        doc.openTransaction("NextAI: native schematic MEP drafting")
    try:
        for service in drawing["services"]:
            group = doc.addObject("App::DocumentObjectGroup", "NextAI_" + service.title() + "_MEP")
            group.Label = display_level + " — " + service.title() + " — SCHEMATIC MEP (NOT FOR CONSTRUCTION)"
            _add_text_property(group, "NextAIDiscipline", service, "MEP discipline group")
            _add_text_property(group, "NextAILevelId", level_id, "Stable NextAI storey identifier")
            _add_text_property(group, "NextAILevelName", display_level, "Human-readable NextAI storey")
            _add_text_property(group, "NextAIValidationStatus", "not_performed",
                               "Engineering validation remains outstanding")
            groups[service] = group
            created.append(group)

        for device in drawing.get("elements", []):
            service = str(device["discipline"])
            x, y = float(device["x_mm"]), float(device["y_mm"])
            if not math.isfinite(x) or not math.isfinite(y):
                raise NativeMEPError("MEP device coordinates must be finite.")
            circle = Part.makeCircle(
                radius,
                App.Vector(x + world_offset_x_mm, y + world_offset_y_mm, marker_z),
                App.Vector(0, 0, 1),
            )
            if circle.isNull() or not circle.isValid():
                raise NativeMEPError(f"FreeCAD could not create a native symbol for '{device['id']}'.")
            symbol = doc.addObject("Part::Feature", "NextAIMEPDevice")
            symbol.Label = f"{service.title()} — {device['label']} — {device['id']}"
            symbol.Shape = circle
            _add_text_property(symbol, "NextAIMEPId", device["id"], "Stable MEP source identifier")
            _add_text_property(symbol, "NextAILevelId", level_id, "Stable NextAI storey identifier")
            _add_text_property(symbol, "NextAILevelName", display_level, "Human-readable NextAI storey")
            _add_text_property(symbol, "NextAIDiscipline", service, "Electrical, mechanical or plumbing")
            _add_text_property(symbol, "NextAIDeviceKind", device["kind"], "Schematic device category")
            _add_text_property(symbol, "NextAIRoomId", device["room_id"], "Associated architectural room")
            _add_text_property(symbol, "NextAIStatus", "schematic_only", "Not engineering validated")
            groups[service].addObject(symbol)
            created.append(symbol)

            text = Draft.make_text(
                [f"{device['label']} [{device['id']}]"],
                placement=App.Placement(
                    App.Vector(
                        x + world_offset_x_mm + radius + 35.0,
                        y + world_offset_y_mm + radius + 35.0,
                        marker_z,
                    ),
                    App.Rotation(),
                ),
                height=label_height_mm,
            )
            text.Label = f"{service.title()} MEP annotation — {device['id']}"
            _add_text_property(text, "NextAIMEPId", device["id"], "Stable MEP source identifier")
            _add_text_property(text, "NextAILevelId", level_id, "Stable NextAI storey identifier")
            _add_text_property(text, "NextAILevelName", display_level, "Human-readable NextAI storey")
            _add_text_property(text, "NextAIDiscipline", service, "Electrical, mechanical or plumbing")
            groups[service].addObject(text)
            created.append(text)

        for route in drawing.get("routes", []):
            service = str(route["discipline"])
            points = [
                App.Vector(
                    float(point["x_mm"]) + world_offset_x_mm,
                    float(point["y_mm"]) + world_offset_y_mm,
                    marker_z,
                )
                for point in route["points"]
            ]
            wire = Draft.make_wire(points, closed=False, face=False)
            if wire is None:
                raise NativeMEPError(f"FreeCAD failed to create native schematic route '{route['id']}'.")
            wire.Label = f"{service.title()} — {route['label']} — {route['id']}"
            _add_text_property(wire, "NextAIMEPId", route["id"], "Stable MEP source identifier")
            _add_text_property(wire, "NextAILevelId", level_id, "Stable NextAI storey identifier")
            _add_text_property(wire, "NextAILevelName", display_level, "Human-readable NextAI storey")
            _add_text_property(wire, "NextAIDiscipline", service, "MEP discipline")
            _add_text_property(wire, "NextAIRouteKind", route["kind"], "Schematic route category")
            _add_text_property(wire, "NextAIStatus", "schematic_only", "Not engineering validated")
            groups[service].addObject(wire)
            created.append(wire)

        title = Draft.make_text(
            [
                f"NEXTAI — {drawing['building_name']} — {display_level}",
                "SCHEMATIC MEP ONLY — ENGINEERING CALCULATIONS AND CODE REVIEW NOT PERFORMED",
                "Jurisdiction: " + str(drawing["jurisdiction"]),
            ],
            placement=App.Placement(
                App.Vector(
                    world_offset_x_mm,
                    world_offset_y_mm + float(drawing["envelope"]["depth_mm"]) + 600,
                    marker_z,
                ),
                App.Rotation(),
            ),
            height=label_height_mm * 1.15,
        )
        title.Label = "NextAI MEP — SCHEMATIC ONLY — NOT FOR CONSTRUCTION"
        _add_text_property(title, "NextAILevelId", level_id, "Stable NextAI storey identifier")
        _add_text_property(title, "NextAILevelName", display_level, "Human-readable NextAI storey")
        _add_text_property(
            title, "NextAIDiscipline", ",".join(drawing["services"]),
            "Complete discipline scope represented by this MEP sheet",
        )
        _add_text_property(title, "NextAIValidationStatus", "not_performed",
                           "Engineering validation required before construction")
        created.append(title)

        doc.recompute()
        invalid = []
        for obj in created:
            if getattr(obj, "Shape", None) is not None:
                shape = obj.Shape
                if shape.isNull() or not shape.isValid():
                    invalid.append(obj.Label)
        if invalid:
            raise NativeMEPError("Native schematic geometry is invalid: " + ", ".join(invalid))
        if manage_transaction:
            doc.commitTransaction()
    except Exception:
        if manage_transaction:
            doc.abortTransaction()
            doc.recompute()
        raise

    devices_by_service = {}
    routes_by_service = {}
    for service in drawing["services"]:
        devices_by_service[service] = sum(item["discipline"] == service for item in drawing["elements"])
        routes_by_service[service] = sum(item["discipline"] == service for item in drawing["routes"])
    return {
        "status": "succeeded",
        "host": "freecad",
        "document": doc.Name,
        "native_object_count": len(created),
        "device_count": len(drawing["elements"]),
        "route_count": len(drawing["routes"]),
        "objects_by_discipline": {
            service: {"devices": devices_by_service[service], "routes": routes_by_service[service],
                      "group": groups[service].Name}
            for service in drawing["services"]
        },
        "native_objects": [obj.Name for obj in created],
        "drawing_type": "native_editable_schematic_mep",
        "level_id": level_id,
        "level_name": display_level,
        "finished_floor_elevation_mm": float(finished_floor_elevation_mm),
        "marker_z_mm": marker_z,
        "engineering_validation": "not_performed",
        "construction_approved": False,
        "save_reopen": "not_performed",
    }



def build_native_multistorey_mep_sheets(
    mep_package: Mapping[str, Any],
    *,
    user_approved: bool,
    label_height_mm: float = 140.0,
) -> dict[str, Any]:
    """Create native FreeCAD MEP sheets for every (storey, discipline) pair.

    Each sheet is grouped independently and placed at its coordinated storey
    elevation and floor-plate offset. If a later sheet fails, earlier sheets
    are removed as a compensating rollback.
    """
    if user_approved is not True:
        raise PermissionError("The complete multi-storey MEP package must be approved before native FreeCAD writes.")
    if mep_package.get("drawing_type") != "multi_storey_mep_sheet_package":
        raise NativeMEPError("The input is not a NextAI multi-storey MEP sheet package.")
    if mep_package.get("approval_required_before_native_host_write") is not True:
        raise NativeMEPError("The multi-storey MEP package must preserve its native-write approval gate.")
    if mep_package.get("construction_approved") is not False or mep_package.get("engineering_compliance_certified") is not False:
        raise NativeMEPError("A proposed MEP schematic must not claim construction or code approval.")
    sheets = mep_package.get("sheets")
    if not isinstance(sheets, list) or not sheets:
        raise NativeMEPError("The multi-storey MEP package contains no discipline sheets.")
    App, _Draft, _Part = _freecad_modules()
    doc = App.ActiveDocument or App.newDocument("NextAI_MultiStorey_MEP")
    created_names: list[str] = []
    receipts: list[dict[str, Any]] = []
    seen: set[str] = set()
    doc.openTransaction("NextAI: create approved multi-storey MEP sheets")
    transaction_open = True
    try:
        for sheet in sheets:
            if not isinstance(sheet, Mapping):
                raise NativeMEPError("Each multi-storey MEP sheet must be an object.")
            sheet_id = str(sheet.get("sheet_id", "")).strip()
            level_id = str(sheet.get("level_id", "")).strip()
            level_name = str(sheet.get("level_name", "")).strip()
            service = str(sheet.get("discipline", "")).casefold()
            if not sheet_id or sheet_id in seen:
                raise NativeMEPError("Multi-storey MEP sheet IDs must be unique and non-empty.")
            seen.add(sheet_id)
            if not level_id or not level_name or service not in {"electrical", "mechanical", "plumbing"}:
                raise NativeMEPError("Each native MEP sheet requires a level and supported discipline.")
            plan = sheet.get("architectural_plan")
            drawing = sheet.get("drawing")
            plate = sheet.get("floor_plate")
            if not isinstance(plan, Mapping) or not isinstance(drawing, Mapping) or not isinstance(plate, Mapping):
                raise NativeMEPError("Each MEP sheet requires its own architectural plan, drawing and floor plate.")
            if drawing.get("services") != [service]:
                raise NativeMEPError("Each multi-storey MEP sheet must contain exactly its labelled discipline.")
            clear_height = float(sheet.get("clear_ceiling_height_mm", plan.get("wall_height_mm", 0)))
            service_zone = float(sheet.get("ceiling_service_zone_mm", 0))
            slab = float(sheet.get("slab_thickness_mm", 0))
            floor_to_floor = float(sheet.get("floor_to_floor_height_mm", 0))
            elevation = float(sheet.get("finished_floor_elevation_mm", 0))
            if not all(math.isfinite(value) and value >= 0 for value in (clear_height, service_zone, slab, floor_to_floor, elevation)):
                raise NativeMEPError("MEP floor heights, service zones and elevations must be finite non-negative millimetres.")
            marker_z = elevation + clear_height + (service_zone / 2.0 if service_zone > 0 else -50.0)
            if floor_to_floor > 0 and marker_z + slab > elevation + floor_to_floor + 1e-6:
                raise NativeMEPError("The proposed MEP marker plane exceeds the available floor-to-floor height.")
            before = {obj.Name for obj in doc.Objects}
            receipt = build_native_mep_schematic(
                plan, drawing, user_approved=True, label_height_mm=label_height_mm,
                level_id=level_id, level_name=level_name,
                finished_floor_elevation_mm=elevation,
                world_offset_x_mm=float(plate.get("x_mm", 0)),
                world_offset_y_mm=float(plate.get("y_mm", 0)),
                marker_z_mm=marker_z,
                manage_transaction=False,
            )
            created_names.extend(obj.Name for obj in doc.Objects if obj.Name not in before)
            receipt["sheet_id"] = sheet_id
            receipt["discipline"] = service
            receipts.append(receipt)
        doc.recompute()
        doc.commitTransaction()
        transaction_open = False
    except Exception:
        if transaction_open:
            doc.abortTransaction()
            doc.recompute()
        raise
    level_ids = {str(sheet.get("level_id", "")) for sheet in sheets}
    return {
        "status": "succeeded",
        "host": "freecad",
        "document": doc.Name,
        "drawing_type": "native_editable_multi_storey_mep",
        "level_count": len(level_ids),
        "sheet_count": len(receipts),
        "native_object_count": len(created_names),
        "sheets": receipts,
        "engineering_validation": "not_performed",
        "construction_approved": False,
        "save_reopen": "not_performed",
    }
