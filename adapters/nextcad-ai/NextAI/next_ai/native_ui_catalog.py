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


def _qt_core():
    # QPoint is needed to express the button rectangle relative to the
    # captured main-window image (not global screen coordinates).
    try:
        from PySide import QtCore
        return QtCore
    except ImportError:
        try:
            from PySide2 import QtCore
            return QtCore
        except ImportError:
            try:
                from PySide6 import QtCore
                return QtCore
            except ImportError:
                return None


def _control_geometry(
    toolbar: Any,
    action: Any,
    main_window: Any,
    qt_core: Any,
    capture_bounds: dict[str, int] | None,
) -> dict[str, Any]:
    """Return screenshot-relative widget geometry; fail closed without proof."""
    result: dict[str, Any] = {
        "widget_available": False,
        "widget_object_name": "",
        "widget_class": "",
        "widget_text": "",
        "widget_default_action_id": "",
        "control_type": "Button",
        "screen_rect": None,
        "control_fully_visible": False,
    }
    getter = getattr(toolbar, "widgetForAction", None)
    if not callable(getter) or main_window is None or qt_core is None:
        return result
    try:
        widget = getter(action)
    except Exception:
        widget = None
    if widget is None:
        return result

    result["widget_available"] = True
    result["widget_object_name"] = _string(_read(widget, "objectName", ""), 180)
    result["widget_class"] = _string(type(widget).__name__, 120)
    result["widget_text"] = _string(_read(widget, "text", ""), 180)
    default_action = _read(widget, "defaultAction", None)
    if default_action is not None:
        result["widget_default_action_id"] = _string(
            _read(default_action, "objectName", ""), 180
        )

    try:
        point = qt_core.QPoint(0, 0)
        origin = widget.mapTo(main_window, point)
        rect = widget.rect()
        x, y = int(origin.x()), int(origin.y())
        width, height = int(rect.width()), int(rect.height())
    except Exception:
        return result

    screen_rect = {"x": x, "y": y, "width": width, "height": height}
    result["screen_rect"] = screen_rect
    in_capture = bool(
        capture_bounds
        and x >= 0 and y >= 0 and width > 0 and height > 0
        and x + width <= capture_bounds["width"]
        and y + height <= capture_bounds["height"]
    )
    try:
        visible_region = widget.visibleRegion()
        fully_clipped_visible = bool(visible_region.contains(rect))
    except Exception:
        try:
            visible_rect = widget.visibleRegion().boundingRect()
            fully_clipped_visible = bool(
                visible_rect.x() <= rect.x()
                and visible_rect.y() <= rect.y()
                and visible_rect.x() + visible_rect.width() >= rect.x() + rect.width()
                and visible_rect.y() + visible_rect.height() >= rect.y() + rect.height()
            )
        except Exception:
            fully_clipped_visible = False

    result["control_fully_visible"] = bool(
        in_capture
        and fully_clipped_visible
        and _read(widget, "isVisible", False) is True
        and _read(widget, "isEnabled", False) is True
        and _read(action, "isVisible", False) is True
        and _read(action, "isEnabled", False) is True
    )
    return result


def _action_data(action: Any) -> str:
    value = _read(action, "data", None)
    if value is None:
        return ""
    if isinstance(value, (str, int, float, bool)):
        return _string(value, 180)
    # QVariant and custom command payloads are opaque; never execute them.
    return _string(value, 180)


def _toolbar_entry(
    toolbar: Any,
    index: int,
    *,
    main_window: Any = None,
    qt_core: Any = None,
    capture_bounds: dict[str, int] | None = None,
) -> dict[str, Any]:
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
        item.update(_control_geometry(
            toolbar,
            action,
            main_window,
            qt_core,
            capture_bounds,
        ))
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
    qt_core: Any = None,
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
    if qt_core is None:
        qt_core = _qt_core()
    toolbar_api_available = False
    toolbars = []
    capture_bounds: dict[str, int] | None = None
    try:
        getter = getattr(gui, "getMainWindow", None)
        main_window = getter() if callable(getter) else None
        toolbar_type = getattr(qt_widgets, "QToolBar", None) if qt_widgets else None
        if main_window is not None and toolbar_type is not None:
            toolbar_api_available = True
            try:
                size = main_window.size()
                capture_bounds = {
                    "x": 0,
                    "y": 0,
                    "width": int(size.width()),
                    "height": int(size.height()),
                }
            except Exception:
                capture_bounds = None
            found = main_window.findChildren(toolbar_type)
            toolbars = [
                _toolbar_entry(
                    toolbar,
                    index,
                    main_window=main_window,
                    qt_core=qt_core,
                    capture_bounds=capture_bounds,
                )
                for index, toolbar in enumerate(found or [])
            ]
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
        # The shared HostSessionRegistry validates these top-level declarations;
        # nested discovery_source metadata is retained as the detailed provenance.
        "read_only": True,
        "actions_invoked": False,
        "discovery_source": {
            "registered_commands": "FreeCADGui.listCommands" if command_api_available else "unavailable",
            "workbenches": "FreeCADGui.listWorkbenches" if workbench_api_available else "unavailable",
            "toolbars": "live QMainWindow.findChildren(QToolBar)/QAction" if toolbar_api_available else "unavailable",
            "control_geometry": "QToolBar.widgetForAction/mapTo(main_window)/visibleRegion" if toolbar_api_available and qt_core is not None else "unavailable",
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
        "capture_bounds": capture_bounds,
        "capture_coordinate_space": "active_main_window_capture",
        "captured_at_utc": datetime.now(timezone.utc).isoformat(),
    }
    fingerprint_payload = dict(payload)
    fingerprint_payload.pop("captured_at_utc", None)
    canonical = json.dumps(
        fingerprint_payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    payload["catalogue_sha256"] = hashlib.sha256(canonical).hexdigest()
    return payload
