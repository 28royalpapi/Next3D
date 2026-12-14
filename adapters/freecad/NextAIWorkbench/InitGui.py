"""FreeCAD Workbench registration entry point for the standalone NextAI add-on."""
import os
import FreeCADGui as Gui

os.environ["NEXTAI_HOST_ID"] = "freecad"


class NextAIShowWorkspaceCommand:
    """FreeCAD GUI command used by the NextAI menu and toolbar."""

    def GetResources(self):
        return {
            "MenuText": "Open NextAI",
            "ToolTip": "Open the local NextAI engineering workspace",
            "Pixmap": "",
        }

    def Activated(self):
        from nextai_panel import show_panel
        show_panel()

    def IsActive(self):
        return True


Gui.addCommand("NextAI_ShowWorkspace", NextAIShowWorkspaceCommand())


class NextAIWorkbench:
    MenuText = "NextAI"
    ToolTip = "Independent NextAI engineering operator"
    Icon = ""

    def Initialize(self):
        from nextai_panel import show_panel
        self.appendMenu("NextAI", ["NextAI_ShowWorkspace"])
        self.appendToolbar("NextAI", ["NextAI_ShowWorkspace"])

    def GetClassName(self):
        return "Gui::PythonWorkbench"

    def Activated(self):
        from nextai_panel import show_panel
        show_panel()

    def Deactivated(self):
        return None


Gui.addWorkbench(NextAIWorkbench())

def _show_nextai_on_startup():
    """Open the dock after FreeCAD has created its main window and dock areas."""
    try:
        from nextai_panel import show_panel
        show_panel()
    except Exception as exc:
        try:
            import FreeCAD
            FreeCAD.Console.PrintWarning("NextAI startup panel could not open: %s\\n" % exc)
        except Exception:
            pass


# FreeCAD executes InitGui.py for enabled GUI workbenches during startup.
# Defer dock creation until its main window and Qt dock areas are ready.
try:
    from PySide import QtCore
except ImportError:
    try:
        from PySide2 import QtCore
    except ImportError:
        from PySide6 import QtCore

QtCore.QTimer.singleShot(0, _show_nextai_on_startup)
