"""Dockable standalone FreeCAD workspace with a user-approved native handoff queue."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import sys


def _publish_freecad_geometry_snapshot(App, document, application_version, session_id):
    """Atomically publish exact FreeCAD object names and their current native shape edges."""
    import math
    from datetime import datetime, timezone

    local_app_data = os.environ.get("LOCALAPPDATA")
    root = Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
    target = root / "NextAI" / "handoff" / "geometry" / "freecad.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    if document is None:
        try:
            target.unlink(missing_ok=True)
        except OSError:
            pass
        return

    records = []
    overall_min = [float("inf"), float("inf"), float("inf")]
    overall_max = [float("-inf"), float("-inf"), float("-inf")]
    captured = 0
    for obj in document.Objects:
        if captured >= 250000:
            break
        try:
            shape = getattr(obj, "Shape", None)
            if shape is None or shape.isNull():
                continue
            box = shape.BoundBox
            box_min = [float(box.XMin), float(box.YMin), float(box.ZMin)]
            box_max = [float(box.XMax), float(box.YMax), float(box.ZMax)]
            if not all(math.isfinite(v) for v in box_min + box_max):
                continue
            for axis in range(3):
                overall_min[axis] = min(overall_min[axis], box_min[axis])
                overall_max[axis] = max(overall_max[axis], box_max[axis])

            # Prefer a bounded face tessellation for solids so the shared
            # NextAI viewport can show actual 3D form instead of only a box.
            # The native document remains authoritative; this is read-only display data.
            try:
                if list(getattr(shape, "Solids", [])):
                    mesh_vertices, mesh_facets = shape.tessellate(1.0)
                    if 3 <= len(mesh_vertices) <= 50000 and 1 <= len(mesh_facets) <= 100000:
                        vertices = [
                            [float(point.x), float(point.y), float(point.z)]
                            for point in mesh_vertices
                        ]
                        triangles = [
                            [int(face[0]), int(face[1]), int(face[2])]
                            for face in mesh_facets
                            if len(face) == 3
                        ]
                        if len(triangles) == len(mesh_facets) and all(
                            0 <= index < len(vertices)
                            for triangle in triangles for index in triangle
                        ) and all(
                            math.isfinite(value)
                            for vertex in vertices for value in vertex
                        ):
                            label = str(getattr(obj, "Label", obj.Name))
                            native_type = str(getattr(obj, "TypeId", type(obj).__name__))
                            level_id = ""
                            try:
                                if "NextAILevelId" in getattr(obj, "PropertiesList", []):
                                    level_id = str(getattr(obj, "NextAILevelId", ""))
                            except Exception:
                                pass
                            visible = bool(getattr(getattr(obj, "ViewObject", None), "Visibility", True))
                            records.append({
                                "native_object_id": str(obj.Name),
                                "native_type": native_type,
                                "label": label,
                                "category": native_type,
                                "layer_or_level": level_id,
                                "visible": visible,
                                "bounds": {"min": box_min, "max": box_max},
                                "geometry": {
                                    "type": "mesh",
                                    "vertices": vertices,
                                    "triangles": triangles,
                                },
                            })
                            captured += 1
                            continue
            except Exception:
                # Keep the existing edge/bounds fallback for unsupported tessellators.
                pass

            fragments = []
            for edge in list(shape.Edges)[:2000]:
                try:
                    raw_points = edge.discretize(Number=16)
                except Exception:
                    raw_points = [vertex.Point for vertex in edge.Vertexes]
                points = [
                    [float(point.x), float(point.y), float(point.z)]
                    for point in raw_points
                    if all(math.isfinite(float(value)) for value in (point.x, point.y, point.z))
                ]
                if len(points) >= 2:
                    fragments.append(points)
            label = str(getattr(obj, "Label", obj.Name))
            native_type = str(getattr(obj, "TypeId", type(obj).__name__))
            level_id = ""
            try:
                if "NextAILevelId" in getattr(obj, "PropertiesList", []):
                    level_id = str(getattr(obj, "NextAILevelId", ""))
            except Exception:
                pass
            visible = bool(getattr(getattr(obj, "ViewObject", None), "Visibility", True))
            if fragments:
                for fragment_index, points in enumerate(fragments):
                    records.append({
                        "native_object_id": str(obj.Name),
                        "native_type": native_type,
                        "label": label,
                        "category": native_type,
                        "layer_or_level": level_id,
                        "visible": visible,
                        "bounds": {"min": box_min, "max": box_max},
                        "geometry": {"type": "polyline", "closed": False, "points": points},
                        "fragment_index": fragment_index,
                    })
            else:
                records.append({
                    "native_object_id": str(obj.Name),
                    "native_type": native_type,
                    "label": label,
                    "category": native_type,
                    "layer_or_level": level_id,
                    "visible": visible,
                    "bounds": {"min": box_min, "max": box_max},
                    "geometry": {"type": "bounds", "min": box_min, "max": box_max},
                })
            captured += 1
        except Exception:
            # A failed proxy/custom shape is omitted; no synthetic geometry is substituted.
            continue

    bounds = None
    if captured and all(math.isfinite(v) for v in overall_min + overall_max):
        bounds = {"min": overall_min, "max": overall_max}
    payload = {
        "schema_version": "nextai.native-geometry-snapshot.v1",
        "host_id": "freecad",
        "host_version": str(application_version),
        "session_id": str(session_id),
        "document_id": str(document.Name),
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
        "coordinate_space": "document_world",
        "source_units": "mm",
        "millimeters_per_unit": 1.0,
        "objects": records,
        "bounds": bounds,
    }
    temporary = target.with_name(target.name + ".tmp")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    temporary.replace(target)


def _publish_freecad_view_snapshot(App, Gui, document, application_version, session_id):
    """Save a read-only image of the actual FreeCAD viewport for visual model feedback."""
    import uuid
    from datetime import datetime, timezone

    local_app_data = os.environ.get("LOCALAPPDATA")
    root = Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
    folder = root / "NextAI" / "handoff" / "viewport"
    image_path = folder / "freecad.png"
    metadata_path = folder / "freecad.json"
    folder.mkdir(parents=True, exist_ok=True)
    if document is None or App.ActiveDocument is None or Gui.ActiveDocument is None:
        for target in (image_path, metadata_path):
            try:
                target.unlink(missing_ok=True)
            except OSError:
                pass
        return None

    active_document_id = str(document.Name)
    if str(App.ActiveDocument.Name) != active_document_id:
        raise RuntimeError("FreeCAD active document changed during viewport capture.")
    view = Gui.ActiveDocument.ActiveView
    temporary_image = folder / ("freecad." + uuid.uuid4().hex + ".tmp.png")
    temporary_metadata = folder / ("freecad." + uuid.uuid4().hex + ".tmp.json")
    try:
        # Capture the existing view only. Do not change camera, selection, workbench or document state.
        view.saveImage(str(temporary_image), 1280, 960, "Current")
        if not temporary_image.is_file():
            raise RuntimeError("FreeCAD did not create the viewport image.")
        size_bytes = temporary_image.stat().st_size
        if size_bytes < 64 or size_bytes > 8 * 1024 * 1024:
            raise RuntimeError("FreeCAD viewport image size is outside the 64-byte to 8 MB safety limit.")
        digest = hashlib.sha256(temporary_image.read_bytes()).hexdigest()
        os.replace(str(temporary_image), str(image_path))
        record = {
            "schema_version": "nextai.native-view-snapshot.v1",
            "host_id": "freecad",
            "application_version": str(application_version),
            "session_id": str(session_id),
            "document_id": active_document_id,
            "captured_at_utc": datetime.now(timezone.utc).isoformat(),
            "image_file": "freecad.png",
            "mime_type": "image/png",
            "width_px": 1280,
            "height_px": 960,
            "size_bytes": size_bytes,
            "sha256": digest,
            "camera_changed_by_capture": False,
            "document_modified_by_capture": False,
        }
        temporary_metadata.write_text(
            json.dumps(record, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
        os.replace(str(temporary_metadata), str(metadata_path))
        return record
    finally:
        for temporary in (temporary_image, temporary_metadata):
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass


def _install_handoff_poller(dock, workspace, QtCore, QtWidgets):
    """Heartbeat and consume approved standalone NextAI requests on FreeCAD's GUI thread."""
    if getattr(dock, "_nextai_handoff_timer", None) is not None:
        return

    workbench_root = Path(__file__).resolve().parent
    if str(workbench_root) not in sys.path:
        sys.path.insert(0, str(workbench_root))
    universal_host = workbench_root / "universal-host"
    if str(universal_host) not in sys.path:
        sys.path.insert(0, str(universal_host))

    from host_handoff import (
        claim_next_floor_plan,
        complete_floor_plan,
        claim_next_native_action,
        complete_native_action,
        write_connector_status,
    )
    from native_action_dispatcher import (
        SESSION_ID as NATIVE_ACTION_SESSION_ID,
        build_live_tools as build_native_action_tools,
        execute_native_action,
    )
    from floorplan_builder import build_floor_plan, build_multistorey_building
    from mep_native_builder import build_native_mep_schematic, build_native_multistorey_mep_sheets
    from mep_discipline_validation import validate_mep_calculation_package
    import FreeCAD as App
    import FreeCADGui as Gui

    # Load the read-only inventory collector from the installed NextAI package.
    # In a source checkout, fall back to the repository's shared NextAI package.
    workbench_root = Path(__file__).resolve().parent
    collector_roots = (
        workbench_root / "next_ai",
        workbench_root.parent / "NextAI" / "next_ai",
        workbench_root.parents[2] / "nextcad-ai" / "NextAI" / "next_ai",
    )
    for collector_root in collector_roots:
        if collector_root.is_dir() and str(collector_root) not in sys.path:
            sys.path.insert(0, str(collector_root))
    try:
        from native_ui_catalog import capture_freecad_ui_catalog
        native_ui_catalog = capture_freecad_ui_catalog(Gui, App)
    except Exception as exc:
        native_ui_catalog = {
            "schema_version": "1.0.0",
            "host_id": "freecad",
            "product": "FreeCAD",
            "application_version": ".".join(str(part) for part in App.Version()),
            "capture_status": "capture_failed",
            "capture_error": str(exc)[:300],
            "discovery_source": {
                "toolbars": "capture_failed",
                "read_only": True,
                "actions_invoked": False,
            },
            "toolbars": [],
            "registered_commands": [],
            "toolbar_count": 0,
            "toolbar_action_count": 0,
        }

    state = {"busy": False, "native_ui_catalog": native_ui_catalog, "last_view_capture": 0.0}

    def progress(step, total, tool_name):
        App.Console.PrintMessage(
            "NextAI FreeCAD handoff: %s (%s/%s)\n" % (tool_name, step, total)
        )

    def poll():
        try:
            version = ".".join(str(part) for part in App.Version())
            active_document = App.ActiveDocument
            document_id = active_document.Name if active_document is not None else ""
            write_connector_status(
                "freecad", "FreeCAD", version, "freecad-native-python-workbench", "0.2.0",
                native_ui_catalog=state["native_ui_catalog"],
                available_native_tools=build_native_action_tools(),
                document_id=document_id,
                session_id=NATIVE_ACTION_SESSION_ID,
            )
            try:
                _publish_freecad_geometry_snapshot(App, active_document, version, NATIVE_ACTION_SESSION_ID)
            except Exception as snapshot_error:
                App.Console.PrintWarning("NextAI geometry snapshot unavailable: %s\\n" % snapshot_error)
            if state["busy"]:
                return

            # Save a view-only PNG on a slower cadence than the 1.8-second heartbeat.
            # This is a visual feedback channel, not a document mutation or a render-only model.
            try:
                import time
                now = time.monotonic()
                if now - state["last_view_capture"] >= 5.0:
                    state["last_view_capture"] = now
                    _publish_freecad_view_snapshot(
                        App, Gui, active_document, version, NATIVE_ACTION_SESSION_ID
                    )
            except Exception as view_error:
                App.Console.PrintWarning("NextAI FreeCAD viewport image unavailable: %s\\n" % view_error)

            native_claimed = claim_next_native_action(
                "freecad", version, document_id, NATIVE_ACTION_SESSION_ID
            )
            if native_claimed is not None:
                native_envelope, native_processing_path = native_claimed
                state["busy"] = True
                try:
                    native_result = execute_native_action(App, native_envelope)
                    complete_native_action(native_envelope, native_processing_path, native_result)
                    App.Console.PrintMessage(
                        "NextAI: verified native FreeCAD tool %s; object IDs: %s\\n"
                        % (native_envelope.get("tool_id"),
                           ", ".join(native_result.get("native_object_ids", [])))
                    )
                    try:
                        workspace.report_handoff_result(
                            "Completed and verified native FreeCAD operation: "
                            + str(native_envelope.get("tool_id"))
                        )
                    except Exception:
                        pass
                except Exception as native_exc:
                    complete_native_action(native_envelope, native_processing_path, {
                        "request_id": native_envelope.get("request_id"),
                        "operation_id": native_envelope.get("operation_id"),
                        "host_id": "freecad",
                        "status": "failed",
                        "verified": False,
                        "native_operation": "not_completed",
                        "native_object_ids": [],
                        "error": str(native_exc),
                        "saved": False,
                        "save_reopen": "not_performed",
                    })
                    App.Console.PrintError("NextAI FreeCAD native action failed: %s\\n" % native_exc)
                    try:
                        workspace.report_handoff_result("Native FreeCAD operation failed: " + str(native_exc))
                    except Exception:
                        pass
                finally:
                    state["busy"] = False
                return

            claimed = claim_next_floor_plan(
                "freecad", operations=(
                    "create_floor_plan",
                    "create_multistorey_building",
                    "create_multistorey_mep_sheets",
                )
            )
            if claimed is None:
                return

            envelope, processing_path = claimed
            state["busy"] = True
            request_id = envelope["request_id"]
            floorplan_receipt = None
            mep_receipt = None
            floorplan_committed = False
            try:
                if envelope.get("approved_by_user") is not True:
                    raise PermissionError("The queued FreeCAD plan is not explicitly user-approved.")
                if envelope.get("host_id") != "freecad":
                    raise ValueError("The queued plan is addressed to a different native host.")
                if envelope.get("mep_drawing") is not None and envelope.get("mep_approved_by_user") is not True:
                    raise PermissionError("The MEP schematic requires its own explicit user approval before native FreeCAD writes.")
                if envelope.get("operation") == "create_multistorey_mep_sheets" and envelope.get("mep_approved_by_user") is not True:
                    raise PermissionError("Multi-storey MEP sheets require their own explicit user approval before native FreeCAD writes.")

                operation = envelope.get("operation", "create_floor_plan")
                if operation == "create_multistorey_mep_sheets":
                    doc = App.ActiveDocument
                    if doc is None:
                        raise RuntimeError("Open the approved multi-storey architectural document before generating MEP sheets.")
                    building_spec = envelope.get("architectural_building_spec")
                    if not isinstance(building_spec, dict):
                        raise ValueError("The MEP queue is missing the approved architectural building specification.")
                    expected_level_ids = {
                        str(level.get("level_id", "")).strip()
                        for level in building_spec.get("levels", [])
                        if isinstance(level, dict)
                    }
                    if not expected_level_ids or "" in expected_level_ids:
                        raise ValueError("The approved building specification has invalid storey identifiers.")
                    document_level_ids = {
                        str(getattr(obj, "NextAILevelId", "")).strip()
                        for obj in doc.Objects
                        if "NextAILevelId" in getattr(obj, "PropertiesList", [])
                        and getattr(obj, "NextAILevelId", None)
                    }
                    missing_levels = sorted(expected_level_ids - document_level_ids)
                    if missing_levels:
                        raise RuntimeError(
                            "The active FreeCAD project does not contain the approved native architecture for storeys: "
                            + ", ".join(missing_levels)
                            + ". Generate and save the architectural building first."
                        )
                    mep_package = envelope.get("mep_package")
                    mep_receipt = build_native_multistorey_mep_sheets(
                        mep_package,
                        user_approved=True,
                    )
                    receipt = {
                        "status": "succeeded",
                        "drawing_type": "native_editable_multi_storey_mep",
                        "level_count": mep_receipt["level_count"],
                        "sheet_count": mep_receipt["sheet_count"],
                        "native_object_count": mep_receipt["native_object_count"],
                    }
                elif operation == "create_multistorey_building":
                    if envelope.get("mep_drawing") is not None:
                        raise ValueError(
                            "Multi-storey MEP handoff must be supplied as a separately approved per-level package; "
                            "the current MEP handoff accepts one storey at a time."
                        )
                    receipt = build_multistorey_building(
                        envelope["building_spec"],
                        user_approved=True,
                        progress=progress,
                    )
                elif operation == "create_floor_plan":
                    receipt = build_floor_plan(
                        envelope["floor_plan"],
                        user_approved=True,
                        progress=progress,
                    )
                else:
                    raise ValueError("Unsupported FreeCAD handoff operation: " + str(operation))
                floorplan_receipt = receipt
                floorplan_committed = operation in ("create_floor_plan", "create_multistorey_building")
                doc = App.ActiveDocument
                if doc is None:
                    raise RuntimeError("The FreeCAD builder returned without an active document.")
                doc.recompute()

                object_names = []
                if operation == "create_multistorey_mep_sheets":
                    for sheet in (mep_receipt or {}).get("sheets", []):
                        object_names.extend(sheet.get("native_objects", []))
                elif operation == "create_multistorey_building":
                    for level in receipt.get("levels", []):
                        for key in ("wall_objects", "space_objects", "opening_objects"):
                            object_names.extend(level.get(key, []))
                        for key in ("building_part", "floor_slab"):
                            if level.get(key):
                                object_names.append(level[key])
                    object_names.extend(receipt.get("stair_objects", []))
                    object_names.extend(receipt.get("roof_objects", []))
                    object_names.extend(receipt.get("elevation_views", []))
                    for key in ("elevation_page", "elevation_template"):
                        if receipt.get(key):
                            object_names.append(receipt[key])
                else:
                    for key in (
                        "wall_objects", "space_objects", "room_labels",
                        "dimension_objects", "opening_objects", "roof_objects",
                        "elevation_views",
                    ):
                        object_names.extend(receipt.get(key, []))
                    for key in ("building_part", "elevation_page", "elevation_template"):
                        if receipt.get(key):
                            object_names.append(receipt[key])

                native_objects = []
                invalid = []
                for name in object_names:
                    obj = doc.getObject(name)
                    if obj is None:
                        invalid.append(str(name) + " (missing)")
                        continue
                    entry = {"name": obj.Name, "label": obj.Label, "type_id": obj.TypeId}
                    shape = getattr(obj, "Shape", None)
                    if shape is not None:
                        entry["shape_valid"] = bool(not shape.isNull() and shape.isValid())
                        entry["volume_mm3"] = float(shape.Volume)
                        if not entry["shape_valid"]:
                            invalid.append(obj.Label + " (invalid shape)")
                    native_objects.append(entry)
                if invalid:
                    raise RuntimeError("FreeCAD geometry receipt validation failed: " + ", ".join(invalid))
                if len(native_objects) != len(object_names):
                    raise RuntimeError("FreeCAD did not retain every created object in the active document.")

                if envelope.get("mep_drawing") is not None:
                    mep_receipt = build_native_mep_schematic(
                        envelope["floor_plan"],
                        envelope["mep_drawing"],
                        user_approved=True,
                    )
                    calculation_package = envelope.get("mep_calculation_package")
                    if calculation_package is not None:
                        mep_receipt["calculation_package_validation"] = validate_mep_calculation_package(
                            envelope["mep_drawing"], calculation_package
                        )
                    else:
                        mep_receipt["calculation_package_validation"] = {
                            "status": "not_supplied",
                            "engineering_compliance": "not_certified",
                            "independent_engineer_review": "required",
                            "construction_authorized": False,
                        }
                    for name in mep_receipt.get("native_objects", []):
                        obj = doc.getObject(name)
                        if obj is None:
                            raise RuntimeError("FreeCAD did not retain approved native MEP object " + str(name))
                        shape = getattr(obj, "Shape", None)
                        if shape is None or shape.isNull() or not shape.isValid():
                            raise RuntimeError("FreeCAD native MEP object has invalid geometry: " + obj.Label)
                        native_objects.append({
                            "name": obj.Name, "label": obj.Label, "type_id": obj.TypeId,
                            "shape_valid": True, "mep_schematic_only": True,
                        })

                result = {
                    "status": "succeeded",
                    "native_receipt": receipt,
                    **({"native_mep_receipt": mep_receipt} if mep_receipt is not None else {}),
                    "native_object_count": len(native_objects),
                    "native_objects": native_objects,
                    "geometry_validation": "PASS",
                    "document_name": doc.Name,
                    "save_reopen": "not_performed",
                    "instruction": "Save the active FreeCAD document to persist the newly created native objects.",
                }
                complete_floor_plan(envelope, processing_path, result)
                App.Console.PrintMessage(
                    "NextAI: created and validated %s native FreeCAD objects for request %s. Save the project to persist it.\n"
                    % (len(native_objects), request_id)
                )
                try:
                    workspace.report_handoff_result(
                        "Created and validated %s native FreeCAD objects. Save the active document to persist the changes."
                        % len(native_objects)
                    )
                except Exception:
                    pass
            except Exception as exc:
                complete_floor_plan(envelope, processing_path, {
                    "status": "failed",
                    "error": str(exc),
                    "geometry_validation": "FAIL",
                    "partial_changes": bool(floorplan_committed),
                    "floorplan_native_changes_committed": bool(floorplan_committed),
                    "mep_native_changes_committed": mep_receipt is not None,
                    "mep_engineering_validation": "not_performed" if mep_receipt is not None else None,
                    "mep_calculation_package_validation": (mep_receipt or {}).get("calculation_package_validation"),
                })
                App.Console.PrintError("NextAI FreeCAD handoff failed: %s\n" % exc)
                try:
                    workspace.report_handoff_result("FreeCAD operation failed: " + str(exc))
                except Exception:
                    pass
            finally:
                envelope = None
                state["busy"] = False
        except Exception as exc:
            try:
                App.Console.PrintWarning("NextAI connector heartbeat/poll failed: %s\n" % exc)
            except Exception:
                pass

    timer = QtCore.QTimer(dock)
    timer.setInterval(1800)
    timer.timeout.connect(poll)
    timer.start()
    dock._nextai_handoff_timer = timer
    dock._nextai_handoff_poll = poll
    try:
        poll()
    except Exception:
        pass


def show_panel():
    import FreeCADGui as Gui
    try:
        from PySide6 import QtCore, QtWidgets
    except ImportError:
        try:
            from PySide2 import QtCore, QtWidgets
        except ImportError:
            from PySide import QtCore, QtGui as QtWidgets

    main_window = Gui.getMainWindow()
    # The deterministic architectural interviewer and shared host-neutral
    # contracts must be importable before the NextAI chat widget is loaded.
    universal_host = Path(__file__).resolve().parent / "universal-host"
    if universal_host.is_dir() and str(universal_host) not in sys.path:
        sys.path.insert(0, str(universal_host))
    if sys.version_info < (3, 10):
        QtWidgets.QMessageBox.warning(
            main_window,
            "NextAI — FreeCAD runtime not supported",
            "This FreeCAD installation embeds Python "
            + ".".join(str(part) for part in sys.version_info[:3])
            + ". The shared NextAI engineering agent requires Python 3.10 or later. "
              "Install a compatible FreeCAD build (or a separately packaged legacy NextAI adapter). "
              "No model changes have been made."
        )
        return None

    object_name = "NextAIWorkspaceDock"
    for dock in main_window.findChildren(QtWidgets.QDockWidget):
        if dock.objectName() == object_name:
            dock.show()
            dock.raise_()
            workspace = getattr(dock, "_nextai_workspace", None)
            if workspace is not None:
                _install_handoff_poller(dock, workspace, QtCore, QtWidgets)
            return dock

    dock = QtWidgets.QDockWidget("NextAI", main_window)
    dock.setObjectName(object_name)
    dock.setMinimumWidth(340)
    dock.setMinimumHeight(440)
    try:
        from next_ai.ui import NextAIWidget
        workspace = NextAIWidget(dock)
        workspace.setMinimumWidth(340)
        workspace.setMaximumWidth(390)
        dock.setWidget(workspace)
        dock.resize(360, 560)
        dock._nextai_workspace = workspace
        _install_handoff_poller(dock, workspace, QtCore, QtWidgets)
    except Exception as exc:
        content = QtWidgets.QWidget(dock)
        layout = QtWidgets.QVBoxLayout(content)
        status = QtWidgets.QLabel(
            "NextAI's shared FreeCAD agent package is not installed or could not load.\n\n"
            "Install the NextAI FreeCAD workbench package and check that the local "
            "NextAI model runtime is available on 127.0.0.1:8001.\n\n"
            + str(exc)
        )
        status.setWordWrap(True)
        layout.addWidget(status)
        dock.setWidget(content)

    main_window.addDockWidget(QtCore.Qt.RightDockWidgetArea, dock)
    dock.show()
    return dock
