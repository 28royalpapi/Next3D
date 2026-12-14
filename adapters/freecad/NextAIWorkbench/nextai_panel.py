"""Dockable standalone FreeCAD workspace that reuses the reviewed NextAI agent."""
from __future__ import annotations

import sys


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
            return dock

    dock = QtWidgets.QDockWidget("NextAI", main_window)
    dock.setObjectName(object_name)
    dock.setMinimumWidth(350)
    dock.setMinimumHeight(480)
    try:
        from next_ai.ui import NextAIWidget
        workspace = NextAIWidget(dock)
        workspace.setMinimumWidth(340)
        workspace.setMaximumWidth(390)
        dock.setWidget(workspace)
        dock.resize(360, 620)
    except Exception as exc:
        # Keep the host application usable if the optional model package is not
        # installed or the local model cannot be loaded.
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
