"""Small dockable NextAI workspace for standalone FreeCAD."""
from __future__ import annotations

def show_panel():
    import FreeCADGui as Gui
    try:
        from PySide6 import QtWidgets
    except ImportError:
        from PySide import QtGui as QtWidgets

    from adapter import register_with_broker, inspect_document, create_box
    main_window = Gui.getMainWindow()
    object_name = "NextAIWorkspaceDock"
    for dock in main_window.findChildren(QtWidgets.QDockWidget):
        if dock.objectName() == object_name:
            dock.show()
            dock.raise_()
            return dock

    dock = QtWidgets.QDockWidget("NextAI Engineering Workspace", main_window)
    dock.setObjectName(object_name)
    content = QtWidgets.QWidget(dock)
    layout = QtWidgets.QVBoxLayout(content)
    status = QtWidgets.QLabel("Detected host: FreeCAD")
    status.setWordWrap(True)
    layout.addWidget(status)

    connect = QtWidgets.QPushButton("Connect to local NextAI")
    inspect = QtWidgets.QPushButton("Inspect active document")
    create = QtWidgets.QPushButton("Create 500 × 300 × 300 mm test box")
    layout.addWidget(connect)
    layout.addWidget(inspect)
    layout.addWidget(create)
    layout.addStretch(1)
    dock.setWidget(content)
    main_window.addDockWidget(2, dock)

    def on_connect():
        try:
            result = register_with_broker()
            status.setText("Connected: " + result["session"]["host"]["product_name"] +
                           " " + result["session"]["host"]["application_version"])
        except Exception as exc:
            status.setText("Local NextAI connection unavailable: " + str(exc))

    def on_inspect():
        try:
            result = inspect_document()
            status.setText("Document inspection complete: " + str(result.get("document")))
        except Exception as exc:
            status.setText("Inspection failed: " + str(exc))

    def on_create():
        answer = QtWidgets.QMessageBox.question(
            content, "Confirm native change",
            "Create a parametric 500 × 300 × 300 mm box in the active FreeCAD document?",
            QtWidgets.QMessageBox.Yes | QtWidgets.QMessageBox.No,
        )
        if answer != QtWidgets.QMessageBox.Yes:
            return
        try:
            result = create_box(500, 300, 300)
            status.setText("Created " + result["object_name"] +
                           "; volume = " + str(round(result["volume_mm3"], 2)) + " mm³")
        except Exception as exc:
            status.setText("Creation failed: " + str(exc))

    connect.clicked.connect(on_connect)
    inspect.clicked.connect(on_inspect)
    create.clicked.connect(on_create)
    dock.show()
    return dock
