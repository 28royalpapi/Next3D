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
