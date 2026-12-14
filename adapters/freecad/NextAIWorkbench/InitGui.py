"""FreeCAD Workbench registration entry point for the standalone NextAI add-on."""
import os
import FreeCADGui as Gui

os.environ["NEXTAI_HOST_ID"] = "freecad"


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
