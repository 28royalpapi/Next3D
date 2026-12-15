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
    from floorplan_builder import build_floor_plan
    import FreeCAD as App

    state = {"busy": False}

    def progress(step, total, tool_name):
        App.Console.PrintMessage(
            "NextAI FreeCAD handoff: %s (%s/%s)\n" % (tool_name, step, total)
        )

    def poll():
        try:
            version = ".".join(str(part) for part in App.Version())
            write_connector_status(
                "freecad", "FreeCAD", version, "freecad-native-python-workbench", "0.1.0"
            )
            if state["busy"]:
                return
            claimed = claim_next_floor_plan("freecad")
            if claimed is None:
                return

            envelope, processing_path = claimed
            state["busy"] = True
            request_id = envelope["request_id"]
            try:
                if envelope.get("approved_by_user") is not True:
                    raise PermissionError("The queued FreeCAD plan is not explicitly user-approved.")
                if envelope.get("host_id") != "freecad":
                    raise ValueError("The queued plan is addressed to a different native host.")

                receipt = build_floor_plan(
                    envelope["floor_plan"],
                    user_approved=True,
                    progress=progress,
                )
                doc = App.ActiveDocument
                if doc is None:
                    raise RuntimeError("The FreeCAD builder returned without an active document.")
                doc.recompute()

                object_names = []
                for key in (
                    "wall_objects", "space_objects", "room_labels",
                    "dimension_objects",
                ):
                    object_names.extend(receipt.get(key, []))
                building_part = receipt.get("building_part")
                if building_part:
                    object_names.append(building_part)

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

                result = {
                    "status": "succeeded",
                    "native_receipt": receipt,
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
                    "partial_changes": False,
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
