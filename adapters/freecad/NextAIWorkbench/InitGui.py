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


class NextAIWorkbench(Gui.Workbench):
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

def _show_nextai_on_startup(attempt=0):
    """Open the dock after FreeCAD's GUI has completed its startup layout."""
    try:
        if Gui.getMainWindow() is None:
            raise RuntimeError("FreeCAD's main window is not ready yet")
        from nextai_panel import show_panel
        dock = show_panel()
        if dock is None:
            raise RuntimeError("NextAI's dock could not be created")
        dock.show()
        dock.raise_()
        return
    except Exception as exc:
        # FreeCAD's user workbenches can be activated before the main window
        # has finished restoring docks. Retry briefly instead of silently
        # leaving the user with no assistant on the right-hand side.
        if attempt < 12:
            QtCore.QTimer.singleShot(
                500, lambda: _show_nextai_on_startup(attempt + 1)
            )
            return
        try:
            import FreeCAD
            FreeCAD.Console.PrintWarning(
                "NextAI startup panel could not open after retries: %s\n" % exc
            )
        except Exception:
            pass


# FreeCAD executes InitGui.py for enabled GUI workbenches during startup.
# A short delay allows the dock areas and restored window layout to settle.
try:
    from PySide import QtCore
except ImportError:
    try:
        from PySide2 import QtCore
    except ImportError:
        from PySide6 import QtCore

QtCore.QTimer.singleShot(1800, _show_nextai_on_startup)
