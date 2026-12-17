"""Dockable standalone FreeCAD workspace with a user-approved native handoff queue."""
from __future__ import annotations

from pathlib import Path
import sys


def _install_handoff_poller(dock, workspace, QtCore, QtWidgets):
    """Heartbeat and consume approved standalone NextAI requests on FreeCAD's GUI thread."""
    if getattr(dock, "_nextai_handoff_timer", None) is not None:
        return

    universal_host = Path(__file__).resolve().parent / "universal-host"
    if str(universal_host) not in sys.path:
        sys.path.insert(0, str(universal_host))

    from host_handoff import (
        claim_next_floor_plan,
        complete_floor_plan,
        write_connector_status,
    )
    from floorplan_builder import build_floor_plan, build_multistorey_building
    from mep_native_builder import build_native_mep_schematic, build_native_multistorey_mep_sheets
    from mep_discipline_validation import validate_mep_calculation_package
    from next_ai import freecad_tools, tool_registry
    import FreeCAD as App
    import FreeCADGui as Gui

    # Observe the real native workspace independently of model generation. The
    # observer watches document edits, object changes, selection and active view.
    if getattr(dock, "_nextai_workspace_observer", None) is None:
        try:
            from workspace_observer import FreeCADWorkspaceObserver
            observer = FreeCADWorkspaceObserver(App, Gui, QtCore, interval_ms=900)
            observer.start()
            dock._nextai_workspace_observer = observer
            App.Console.PrintMessage("NextAI live workspace observer started.\n")
        except Exception as observer_error:
            App.Console.PrintWarning(
                "NextAI live workspace observer is unavailable: %s\\n" % observer_error
            )

    state = {"busy": False}

    def progress(step, total, tool_name):
        App.Console.PrintMessage(
            "NextAI FreeCAD handoff: %s (%s/%s)\n" % (tool_name, step, total)
        )

    def poll():
        try:
            version = ".".join(str(part) for part in App.Version()[:3])
            write_connector_status(
                "freecad", "FreeCAD", version, "freecad-native-python-workbench", "0.1.0"
            )
            if state["busy"]:
                return
            claimed = claim_next_floor_plan(
                "freecad", operations=(
                    "create_floor_plan",
                    "create_multistorey_building",
                    "create_multistorey_mep_sheets",
                    "execute_operator_plan",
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
                if operation == "execute_operator_plan":
                    doc = App.ActiveDocument
                    if doc is None:
                        raise RuntimeError("Open the FreeCAD project that NextAI observed before executing native actions.")
                    operator_plan = envelope.get("operator_plan")
                    if not isinstance(operator_plan, dict) or operator_plan.get("schema_version") != "nextai-native-operator-plan/1.0":
                        raise ValueError("The approved FreeCAD native operator plan has an invalid schema version.")
                    if operator_plan.get("host_id") != "freecad":
                        raise ValueError("The approved native operator plan is addressed to a different CAD/BIM application.")
                    expected_version = str(operator_plan.get("application_version", ""))
                    actual_version = ".".join(str(part) for part in App.Version()[:3])
                    if expected_version != actual_version:
                        raise RuntimeError("FreeCAD version changed after the plan was prepared. Refresh the live workspace before editing.")

                    observer = getattr(dock, "_nextai_workspace_observer", None)
                    if observer is None or observer.publisher is None:
                        raise RuntimeError("The FreeCAD live workspace observer is unavailable; no native action was executed.")
                    publisher = observer.publisher
                    publisher.publish(observer.snapshot())
                    live = publisher.current()
                    if live.get("application_version") != actual_version:
                        raise RuntimeError("The live FreeCAD observation is not version-matched to the active application.")
                    document = live.get("document") or {}
                    expected_document_id = str(operator_plan.get("document_id", ""))
                    if not expected_document_id or str(document.get("id", "")) != expected_document_id:
                        raise RuntimeError("The active FreeCAD document changed after NextAI prepared the operation.")
                    expected_revision = str(operator_plan.get("model_revision_hash", ""))
                    actual_revision = str(live.get("model_revision_hash", ""))
                    if not expected_revision or expected_revision != actual_revision:
                        raise RuntimeError("The FreeCAD model changed after approval. NextAI stopped before writing; inspect the drawing again.")

                    actions = operator_plan.get("actions")
                    if not isinstance(actions, list) or not 1 <= len(actions) <= 20:
                        raise ValueError("The FreeCAD operator plan must contain between one and twenty typed actions.")
                    allowed_tools = {
                        item["name"] for item in tool_registry.TOOLS
                        if isinstance(item, dict) and item.get("read_only") is False
                        and isinstance(item.get("name"), str)
                    }
                    steps = []
                    for index, action in enumerate(actions, start=1):
                        if not isinstance(action, dict):
                            raise ValueError("FreeCAD operator action %s is not an object." % index)
                        tool_name = str(action.get("tool", ""))
                        if not tool_name.startswith("freecad."):
                            raise ValueError("FreeCAD operator action %s has a non-FreeCAD tool ID." % index)
                        native_name = tool_name[len("freecad."):]
                        if native_name not in allowed_tools:
                            raise ValueError("FreeCAD does not currently advertise the native edit tool '" + native_name + "'.")
                        arguments = action.get("arguments")
                        if not isinstance(arguments, dict):
                            raise ValueError("FreeCAD native tool arguments must be a JSON object.")
                        steps.append({"tool": native_name, "args": arguments})

                    turn_token = freecad_tools.begin_turn()
                    def operator_progress(step_index, step_total, tool_name, phase):
                        progress(step_index, step_total, tool_name)
                        App.Console.PrintMessage(
                            "NextAI FreeCAD operator %s: %s/%s %s\\n"
                            % (phase, step_index, step_total, tool_name)
                        )
                    operator_receipt = tool_registry.execute_approved_plan(
                        turn_token,
                        steps,
                        progress_callback=operator_progress,
                        allowed_tool_names=allowed_tools,
                    )
                    App.ActiveDocument.recompute()
                    publisher.publish(observer.snapshot())
                    updated_workspace = publisher.current()
                    updated_revision = str(updated_workspace.get("model_revision_hash", ""))
                    operator_receipt["status"] = "executed_unverified"
                    operator_receipt["operation"] = "execute_operator_plan"
                    operator_receipt["goal"] = str(operator_plan.get("goal", ""))
                    operator_receipt["model_revision_hash_before"] = actual_revision
                    operator_receipt["model_revision_hash_after"] = updated_revision

                    # Preserve the exact installed FreeCAD native tool definitions
                    # used by this approved operation. Argument-derived pseudo-schemas
                    # are not sufficient evidence for operator training.
                    definitions = {
                        str(item.get("name")): item
                        for item in tool_registry.TOOLS
                        if isinstance(item, dict) and isinstance(item.get("name"), str)
                    }
                    live_tool_schemas = []
                    for step in steps:
                        native_name = str(step.get("tool", ""))
                        definition = definitions.get(native_name)
                        if definition is None or not isinstance(definition.get("parameters"), dict):
                            raise RuntimeError(
                                "The exact FreeCAD live tool schema is missing for " + native_name
                            )
                        live_tool_schemas.append({
                            "tool_name": "freecad." + native_name,
                            "schema_version": str(getattr(tool_registry, "TOOL_SCHEMA_VERSION", "unknown")),
                            "schema_source": "live_host",
                            "schema": {
                                "name": definition["name"],
                                "description": str(definition.get("description", "")),
                                "parameters": definition["parameters"],
                            },
                        })
                    operator_receipt["live_tool_schemas"] = live_tool_schemas
                    operator_receipt["model_revision_changed"] = bool(updated_revision and updated_revision != actual_revision)
                    operator_receipt["post_execution_document"] = freecad_tools.inspect_document()
                    operator_receipt["save_reopen"] = "not_performed"
                    operator_receipt["instruction"] = "Review and save the active FreeCAD project. Save/reopen acceptance has not yet been performed."
                    complete_floor_plan(envelope, processing_path, operator_receipt)
                    App.Console.PrintMessage(
                        "NextAI: executed %s native FreeCAD actions; save/reopen verification remains outstanding.\\n"
                        % len(steps)
                    )
                    try:
                        workspace.report_handoff_result(
                            "Executed %s approved native FreeCAD actions. Review and save the active document."
                            % len(steps)
                        )
                    except Exception:
                        pass
                    return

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
