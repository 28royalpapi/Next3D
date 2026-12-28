"""Tests for read-only capture of the live FreeCAD GUI command surface."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
NEXTAI_PACKAGE_ROOT = ROOT / "adapters" / "nextcad-ai" / "NextAI"
if str(NEXTAI_PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(NEXTAI_PACKAGE_ROOT))

from next_ai.native_ui_catalog import capture_freecad_ui_catalog


class FakeShortcut:
    def toString(self):
        return "G, R"


class FakeIcon:
    def isNull(self):
        return False


class FakeAction:
    def __init__(self, text, object_name, tooltip, command_data):
        self._text = text
        self._object_name = object_name
        self._tooltip = tooltip
        self._command_data = command_data
        self.invoked = False

    def isSeparator(self): return False
    def text(self): return self._text
    def objectName(self): return self._object_name
    def toolTip(self): return self._tooltip
    def statusTip(self): return "Actual status tip"
    def whatsThis(self): return "Actual command description"
    def data(self): return self._command_data
    def shortcut(self): return FakeShortcut()
    def isEnabled(self): return True
    def isVisible(self): return True
    def isCheckable(self): return False
    def isChecked(self): return False
    def icon(self): return FakeIcon()
    def trigger(self):
        self.invoked = True


class FakeToolBar:
    def __init__(self, title, object_name, actions):
        self._title = title
        self._object_name = object_name
        self._actions = actions

    def windowTitle(self): return self._title
    def objectName(self): return self._object_name
    def actions(self): return self._actions
    def isVisible(self): return True
    def isEnabled(self): return True
    def isMovable(self): return True
    def isFloatable(self): return True


class FakeMainWindow:
    def __init__(self, toolbars):
        self._toolbars = toolbars

    def findChildren(self, child_type):
        return [toolbar for toolbar in self._toolbars if isinstance(toolbar, child_type)]


class FakeWorkbench:
    def name(self):
        return "PartDesignWorkbench"


class FakeGui:
    def __init__(self, main_window):
        self.main_window = main_window

    def listCommands(self):
        return ["Std_Open", "PartDesign_Pad", "Sketcher_CreateSketch"]

    def listWorkbenches(self):
        return {"PartWorkbench": object(), "PartDesignWorkbench": object()}

    def activeWorkbench(self):
        return FakeWorkbench()

    def getMainWindow(self):
        return self.main_window

    def getCommandMenuText(self, command):
        return {"Std_Open": "Open", "PartDesign_Pad": "Pad", "Sketcher_CreateSketch": "Create sketch"}[command]

    def getCommandToolTip(self, command):
        return "Live tooltip for " + command

    def getCommandAccel(self, command):
        return "Ctrl+O" if command == "Std_Open" else ""


class FakeApp:
    def Version(self):
        return (1, 1, 0, "dev")


class NativeUiCatalogTests(unittest.TestCase):
    def test_captures_actual_toolbar_actions_and_registered_command_metadata(self):
        action_open = FakeAction("Open", "Std_Open", "Open a project", "Std_Open")
        action_pad = FakeAction("Pad", "PartDesign_Pad", "Extrude a sketch", "PartDesign_Pad")
        toolbar = FakeToolBar("File", "FileToolbar", [action_open, action_pad])
        gui = FakeGui(FakeMainWindow([toolbar]))
        qt_widgets = SimpleNamespace(QToolBar=FakeToolBar)

        result = capture_freecad_ui_catalog(gui, FakeApp(), qt_widgets=qt_widgets)

        self.assertEqual(result["host_id"], "freecad")
        self.assertEqual(result["application_version"], "1.1.0.dev")
        self.assertEqual(result["active_workbench"], "PartDesignWorkbench")
        self.assertIn("PartDesign_Pad", result["registered_commands"])
        self.assertEqual(result["registered_command_count"], 3)
        self.assertEqual(result["toolbar_count"], 1)
        self.assertEqual(result["toolbar_action_count"], 2)
        self.assertEqual(result["toolbars"][0]["title"], "File")
        self.assertEqual(result["toolbars"][0]["actions"][0]["object_name"], "Std_Open")
        self.assertEqual(result["toolbars"][0]["actions"][1]["tooltip"], "Extrude a sketch")
        self.assertEqual(result["registered_command_metadata"]["PartDesign_Pad"]["menu_text"], "Pad")
        self.assertEqual(result["discovery_source"]["actions_invoked"], False)
        self.assertEqual(len(result["catalogue_sha256"]), 64)
        self.assertFalse(action_open.invoked)
        self.assertFalse(action_pad.invoked)

    def test_missing_gui_capabilities_are_reported_as_unavailable_not_invented(self):
        gui = SimpleNamespace()
        result = capture_freecad_ui_catalog(gui, FakeApp(), qt_widgets=None)
        self.assertEqual(result["registered_commands"], [])
        self.assertEqual(result["toolbars"], [])
        self.assertEqual(result["discovery_source"]["registered_commands"], "unavailable")
        self.assertEqual(result["discovery_source"]["toolbars"], "unavailable")
        self.assertEqual(result["discovery_source"]["actions_invoked"], False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
