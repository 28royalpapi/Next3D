"""Read-only inventory of the actual FreeCAD GUI command and toolbar surface.

Nothing in this module triggers a QAction or changes the active document. It
records only commands registered by the running FreeCAD installation and
QAction objects actually attached to its live QToolBar widgets.
"""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from typing import Any


def _read(obj: Any, name: str, default: Any = None) -> Any:
    value = getattr(obj, name, default)
    try:
        return value() if callable(value) else value
    except Exception:
        return default


def _string(value: Any, limit: int = 500) -> str:
    if value is None:
        return ""
    try:
        return str(value).replace("\x00", "")[:limit]
    except Exception:
        return ""


def _qt_widgets():
    # FreeCAD's PySide compatibility shim selects the binding for the
    # installed FreeCAD release (Qt5/PySide2 or Qt6/PySide6).
    try:
        from PySide import QtGui, QtWidgets
        return QtWidgets, QtGui
    except ImportError:
        try:
            from PySide2 import QtGui, QtWidgets
            return QtWidgets, QtGui
        except ImportError:
            try:
                from PySide6 import QtGui, QtWidgets
                return QtWidgets, QtGui
            except ImportError:
                return None, None


def _action_data(action: Any) -> str:
    value = _read(action, "data", None)
    if value is None:
        return ""
    if isinstance(value, (str, int, float, bool)):
        return _string(value, 180)
    # QVariant and custom command payloads are opaque; never execute them.
    return _string(value, 180)


def _toolbar_entry(toolbar: Any, index: int) -> dict[str, Any]:
    title = _string(_read(toolbar, "windowTitle", ""), 160)
    object_name = _string(_read(toolbar, "objectName", ""), 160)
    actions = _read(toolbar, "actions", []) or []
    entries = []
    for position, action in enumerate(actions):
        if bool(_read(action, "isSeparator", False)):
            continue
        icon = _read(action, "icon", None)
        icon_empty = None
        if icon is not None:
            try:
                icon_empty = bool(icon.isNull())
            except Exception:
                icon_empty = None
        shortcut = _read(action, "shortcut", None)
        shortcut_text = ""
        if shortcut is not None:
            shortcut_text = _string(_read(shortcut, "toString", shortcut), 100)
        item = {
            "position": position,
            "text": _string(_read(action, "text", ""), 180),
            "object_name": _string(_read(action, "objectName", ""), 180),
            "tooltip": _string(_read(action, "toolTip", ""), 500),
            "status_tip": _string(_read(action, "statusTip", ""), 500),
            "whats_this": _string(_read(action, "whatsThis", ""), 500),
            "command_data": _action_data(action),
            "shortcut": shortcut_text,
            "enabled": bool(_read(action, "isEnabled", False)),
            "visible": bool(_read(action, "isVisible", False)),
            "checkable": bool(_read(action, "isCheckable", False)),
            "checked": bool(_read(action, "isChecked", False)),
            "icon_is_null": icon_empty,
        }
        if item["text"] or item["object_name"] or item["command_data"]:
            entries.append(item)
    return {
        "index": index,
        "title": title,
        "object_name": object_name,
        "visible": bool(_read(toolbar, "isVisible", False)),
        "enabled": bool(_read(toolbar, "isEnabled", False)),
        "movable": bool(_read(toolbar, "isMovable", False)),
        "floatable": bool(_read(toolbar, "isFloatable", False)),
        "actions": entries,
        "action_count": len(entries),
    }


def capture_freecad_ui_catalog(
    gui: Any,
    app: Any,
    *,
    qt_widgets: Any = None,
) -> dict[str, Any]:
    """Capture registered commands and real Qt toolbars from the active process."""
    version = _read(app, "Version", "unknown")
    if isinstance(version, (tuple, list)):
        version = ".".join(_string(part, 24) for part in version[:4])
    else:
        version = _string(version, 80)

    command_api = getattr(gui, "listCommands", None)
    command_api_available = callable(command_api)
    try:
        raw_commands = command_api() if command_api_available else []
        commands = sorted({_string(item, 180) for item in (raw_commands or []) if _string(item, 180)})
    except Exception:
        commands = []

    workbench_api = getattr(gui, "listWorkbenches", None)
    workbench_api_available = callable(workbench_api)
    try:
        workbench_list = workbench_api() if workbench_api_available else []
    except Exception:
        workbench_list = []
    if isinstance(workbench_list, dict):
        workbenches = sorted(_string(key, 160) for key in workbench_list)
    elif isinstance(workbench_list, (list, tuple, set)):
        workbenches = sorted(_string(item, 160) for item in workbench_list)
    else:
        workbenches = []

    active_workbench = ""
    try:
        active = gui.activeWorkbench()
        active_name = getattr(active, "name", None)
        active_workbench = _string(active_name() if callable(active_name) else active, 160)
    except Exception:
        pass

    if qt_widgets is None:
        qt_widgets, _qt_gui = _qt_widgets()
    toolbar_api_available = False
    toolbars = []
    try:
        getter = getattr(gui, "getMainWindow", None)
        main_window = getter() if callable(getter) else None
        toolbar_type = getattr(qt_widgets, "QToolBar", None) if qt_widgets else None
        if main_window is not None and toolbar_type is not None:
            toolbar_api_available = True
            found = main_window.findChildren(toolbar_type)
            toolbars = [_toolbar_entry(toolbar, index) for index, toolbar in enumerate(found or [])]
    except Exception:
        toolbars = []

    command_metadata = {}
    metadata_sources = {
        "menu_text": "getCommandMenuText",
        "tooltip": "getCommandToolTip",
        "accelerator": "getCommandAccel",
    }
    for command in commands[:600]:
        values = {}
        for field, method_name in metadata_sources.items():
            method = getattr(gui, method_name, None)
            if callable(method):
                try:
                    values[field] = _string(method(command), 500)
                except Exception:
                    continue
        if values:
            command_metadata[command] = values

    payload = {
        "schema_version": "1.0.0",
        "host_id": "freecad",
        "product": "FreeCAD",
        "application_version": version or "unknown",
        "active_workbench": active_workbench,
        "discovery_source": {
            "registered_commands": "FreeCADGui.listCommands" if command_api_available else "unavailable",
            "workbenches": "FreeCADGui.listWorkbenches" if workbench_api_available else "unavailable",
            "toolbars": "live QMainWindow.findChildren(QToolBar)/QAction" if toolbar_api_available else "unavailable",
            "read_only": True,
            "actions_invoked": False,
        },
        "workbenches": workbenches,
        "registered_commands": commands,
        "registered_command_count": len(commands),
        "registered_command_metadata": command_metadata,
        "toolbars": toolbars,
        "toolbar_count": len(toolbars),
        "toolbar_action_count": sum(item["action_count"] for item in toolbars),
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    fingerprint_payload = dict(payload)
    fingerprint_payload.pop("captured_at_utc", None)
    canonical = json.dumps(
        fingerprint_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    payload["catalogue_sha256"] = hashlib.sha256(canonical).hexdigest()
    return payload
