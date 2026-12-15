from __future__ import annotations

import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "nextai_freecad_operation_runner",
    ROOT / "scripts" / "run_nextcad_ai_operation_acceptance.py",
)
assert SPEC is not None and SPEC.loader is not None
RUNNER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(RUNNER)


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
