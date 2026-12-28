from __future__ import annotations

from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
DISPATCHER = ROOT / "adapters/revit/NextAI.Revit/RevitNativeToolDispatcher.cs"
ACCEPTANCE = ROOT / "adapters/revit/NextAI.Revit/NextAIRevitNativeLineAcceptanceCommands.cs"


class RevitElementIdCompatibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dispatcher = DISPATCHER.read_text(encoding="utf-8")
        cls.acceptance = ACCEPTANCE.read_text(encoding="utf-8")

    def test_api_generation_selects_the_correct_element_id_constructor(self):
        helper_start = self.dispatcher.index("internal static ElementId CreateElementId(long value)")
        helper_end = self.dispatcher.index("internal static string ActiveDocumentId", helper_start)
        helper = self.dispatcher[helper_start:helper_end]
        self.assertIn("#if NET8_0_OR_GREATER", helper)
        self.assertIn("return new ElementId(value);", helper)
        self.assertIn("#else", helper)
        self.assertIn("value < int.MinValue || value > int.MaxValue", helper)
        self.assertIn("return new ElementId((int)value);", helper)
        self.assertIn("#endif", helper)

    def test_dispatch_and_acceptance_paths_use_the_shared_compatibility_helper(self):
        self.assertEqual(self.dispatcher.count("CreateElementId(elementValue)"), 1)
        self.assertEqual(self.dispatcher.count("CreateElementId(value)"), 1)
        self.assertEqual(self.dispatcher.count("CreateElementId(numeric)"), 1)
        self.assertIn("RevitNativeToolDispatcher.CreateElementId(numericId)", self.acceptance)
        # Only the helper itself may construct ElementId directly from a long.
        self.assertEqual(self.dispatcher.count("new ElementId(value)"), 1)
        self.assertNotIn("new ElementId(elementValue)", self.dispatcher)
        self.assertNotIn("new ElementId(numeric)", self.dispatcher)
        self.assertNotIn("new(numericId)", self.acceptance)


if __name__ == "__main__":
    unittest.main(verbosity=2)
