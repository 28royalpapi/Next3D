from __future__ import annotations

import re
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
DESIGNER = ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs"
AUTOCAD_EXECUTOR = ROOT / "adapters/autocad/NextAI.AutoCAD/NativeOperatorExecutor.cs"
REVT_EXECUTOR = ROOT / "adapters/revit/NextAI.Revit/RevitNativeOperatorExecutor.cs"
AUTOCAD_APP = ROOT / "adapters/autocad/NextAI.AutoCAD/NextAIExtension.cs"
REVIT_APP = ROOT / "adapters/revit/NextAI.Revit/NextAIApplication.cs"
AUTOCAD_OBSERVER = ROOT / "adapters/autocad/NextAI.AutoCAD/AutoCADWorkspaceObserver.cs"
REVIT_OBSERVER = ROOT / "adapters/revit/NextAI.Revit/RevitWorkspaceObserver.cs"


def source(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def between(text: str, start: str, end: str) -> str:
    start_at = text.index(start)
    end_at = text.index(end, start_at)
    return text[start_at:end_at]


class NativeOperatorActionCoverageTests(unittest.TestCase):
    """Static wiring tests; these do not replace compiling/running the host APIs."""

    @classmethod
    def setUpClass(cls):
        cls.designer = source(DESIGNER)
        cls.autocad_executor = source(AUTOCAD_EXECUTOR)
        cls.revit_executor = source(REVT_EXECUTOR)
        cls.autocad_app = source(AUTOCAD_APP)
        cls.revit_app = source(REVIT_APP)
        cls.autocad_observer = source(AUTOCAD_OBSERVER)
        cls.revit_observer = source(REVIT_OBSERVER)
        cls.tool_section = between(
            cls.designer,
            "private static string[] OperatorToolsForHost",
            "private static string NativeOperatorInstructions",
        )

    def tools_for(self, host: str) -> set[str]:
        return set(re.findall(r'"(' + re.escape(host) + r'\.[a-z_]+)"', self.tool_section))

    def executor_cases(self, text: str, host: str) -> set[str]:
        return set(re.findall(r'case "(' + re.escape(host) + r'\.[a-z_]+)"', text))

    def test_every_autocad_chat_action_has_a_native_executor_and_advertised_capability(self):
        tools = self.tools_for("autocad")
        self.assertTrue(tools)
        self.assertEqual(tools, self.executor_cases(self.autocad_executor, "autocad"))
        advertised = set(re.findall(r'id = "(autocad\.[a-z_]+)"', self.autocad_app))
        self.assertTrue(tools.issubset(advertised))
        for tool in tools:
            self.assertIn(tool, self.designer)

    def test_every_revit_chat_action_has_a_native_executor_and_advertised_capability(self):
        tools = self.tools_for("revit")
        self.assertTrue(tools)
        self.assertEqual(tools, self.executor_cases(self.revit_executor, "revit"))
        advertised = set(re.findall(r'id = "(revit\.[a-z_]+)"', self.revit_app))
        self.assertTrue(tools.issubset(advertised))
        for tool in tools:
            self.assertIn(tool, self.designer)

    def test_autocad_executor_checks_the_approved_live_document_revision_before_writing(self):
        for required in (
            "PublishCurrentNow(document)",
            "observation_is_live",
            "workspace_sequence",
            "revision_hash",
            "model_revision_hash",
            "document_id",
            "StartTransaction",
        ):
            self.assertIn(required, self.autocad_executor)

    def test_revit_executor_checks_the_approved_live_document_revision_before_writing(self):
        for required in (
            "PublishCurrentNow(uiapp, expectedVersion)",
            "observation_is_live",
            "workspace_sequence",
            "model_revision_hash",
            "document_id",
            "transaction.Start()",
            "transaction.RollBack()",
        ):
            self.assertIn(required, self.revit_executor)

    def test_observers_supply_the_live_catalogues_used_by_typed_operators(self):
        self.assertIn("block_definitions", self.autocad_observer)
        self.assertIn("native_catalogue", self.autocad_observer)
        for required in ("nativeCatalogue", "levels", "wall_types", "family_symbols", "OST_Doors", "OST_Windows"):
            self.assertIn(required, self.revit_observer)


if __name__ == "__main__":
    unittest.main()
