from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "nextai_freecad_operation_runner",
    ROOT / "scripts" / "run_nextcad_ai_operation_acceptance.py",
)
assert SPEC is not None and SPEC.loader is not None
RUNNER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RUNNER)

sys.path.insert(0, str(ROOT / "adapters" / "nextcad-ai" / "NextAI"))
from next_ai import freecad_tools



class FreeCADHeadlessAcceptanceTests(unittest.TestCase):
    def test_acceptance_requires_the_command_line_engine(self):
        with tempfile.TemporaryDirectory() as directory:
            command_line = Path(directory) / "FreeCADCmd.exe"
            gui = Path(directory) / "FreeCAD.exe"
            command_line.write_bytes(b"")
            gui.write_bytes(b"")
            self.assertEqual(
                RUNNER.validate_freecadcmd_executable(command_line),
                command_line.resolve(),
            )
            with self.assertRaisesRegex(ValueError, "only permits FreeCADCmd"):
                RUNNER.validate_freecadcmd_executable(gui)

    def test_native_acceptance_macro_does_not_import_gui(self):
        macro = (ROOT / "training/nextai/nextcad_native_operation_acceptance.FCMacro").read_text(
            encoding="utf-8"
        )
        self.assertIn("import FreeCAD as App", macro)
        self.assertNotIn("import FreeCADGui", macro)
        self.assertIn("save_close_reopen", macro)

    def test_native_acceptance_accepts_freecad_xy_point_shorthand(self):
        macro = (ROOT / "training/nextai/nextcad_native_operation_acceptance.FCMacro").read_text(
            encoding="utf-8"
        )
        self.assertIn("def _normalise_points_xyz(value, name):", macro)
        self.assertIn("if len(coords) == 2:", macro)
        self.assertIn("coords.append(0.0)", macro)
        self.assertIn("def _points_match_xy_or_xyz(actual, expected, tolerance=0.5):", macro)
        self.assertIn('if key in ("points", "origin"):', macro)
        self.assertIn('actual_points = [got] if key == "origin" else got', macro)
        self.assertIn("_points_match_xy_or_xyz(actual_points, expected_points)", macro)
        self.assertIn("expected_origin", macro)

    def test_capability_discovery_tolerates_freecadcmd_gui_stub(self):
        class FakeApp:
            @staticmethod
            def Version():
                return ("1", "0", "0")

        class GuiStub:
            # Some FreeCADCmd builds import FreeCADGui but expose no GUI discovery API.
            pass

        with mock.patch.object(freecad_tools, "_apps", return_value=(FakeApp(), GuiStub())):
            result = freecad_tools.discover_capabilities("create a wall")
        self.assertEqual(result["workbenches"], [])
        self.assertEqual(result["commands"], [])
        self.assertEqual(result["command_count"], 0)
        self.assertFalse(result["gui_workbench_discovery_available"])
        self.assertFalse(result["gui_command_discovery_available"])

    def test_capability_discovery_tolerates_absent_gui_module(self):
        class FakeApp:
            @staticmethod
            def Version():
                return ("1", "0", "0")

        with mock.patch.object(freecad_tools, "_apps", return_value=(FakeApp(), None)):
            result = freecad_tools.discover_capabilities("create a wall")
        self.assertFalse(result["gui_available"])
        self.assertEqual(result["workbenches"], [])
        self.assertEqual(result["commands"], [])


    def test_multistorey_mep_native_builder_and_acceptance_are_compilable_and_level_aware(self):
        adapter = (ROOT / "adapters/freecad/NextAIWorkbench/mep_native_builder.py").read_text(encoding="utf-8")
        planner = (ROOT / "adapters/universal-host/multistorey_mep.py").read_text(encoding="utf-8")
        macro_path = ROOT / "scripts/accept_nextai_freecad_multistorey_mep.FCMacro"
        macro = macro_path.read_text(encoding="utf-8")
        compile(adapter, str(ROOT / "adapters/freecad/NextAIWorkbench/mep_native_builder.py"), "exec")
        compile(planner, str(ROOT / "adapters/universal-host/multistorey_mep.py"), "exec")
        compile(macro, str(macro_path), "exec")
        self.assertIn("def build_native_multistorey_mep_sheets(", adapter)
        self.assertIn("NextAILevelId", adapter)
        self.assertIn("world_offset_x_mm", adapter)
        self.assertIn("marker_z_mm", adapter)
        self.assertIn("generate_multistorey_mep_auto_layout", planner)
        self.assertIn('"multi_storey_mep_sheet_package"', planner)
        self.assertIn('"sheet_count"] == 6', macro)
        self.assertIn("save_close_reopen_inventory", macro)
        self.assertIn("engineering_validation", macro)

    def test_native_tools_support_freecadcmd_document_operations(self):
        tools = (ROOT / "adapters/nextcad-ai/NextAI/next_ai/freecad_tools.py").read_text(
            encoding="utf-8"
        )
        self.assertIn("except ImportError:", tools)
        self.assertIn("Gui = None", tools)
        self.assertIn("if Gui is None:", tools)
        runner = (ROOT / "scripts/run_nextcad_ai_operation_acceptance.py").read_text(
            encoding="utf-8"
        )
        self.assertIn("QT_QPA_PLATFORM", runner)
        self.assertIn("validate_freecadcmd_executable", runner)
        self.assertIn('ROOT / "adapters" / "nextcad-ai" / "NextAI"', runner)


if __name__ == "__main__":
    unittest.main()
