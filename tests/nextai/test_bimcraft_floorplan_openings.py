from __future__ import annotations

from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
SERVICE = ROOT / "apps/NextAI.Desktop/BIMCraftMcpService.cs"
RUNBOOK = ROOT / "training/nextai/operator_phase3/native_connector_acceptance_runbook.md"


class BIMCraftFloorPlanOpeningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SERVICE.read_text(encoding="utf-8")
        cls.runbook = RUNBOOK.read_text(encoding="utf-8")

    def test_openings_require_live_native_commands_and_exact_parameters(self):
        start = self.source.index("private static void AddOpeningSteps(")
        end = self.source.index("private static string BuildScript(", start)
        helper = self.source[start:end]
        self.assertIn('RequireCommand(records, "type", "category", "name", "width", "height")', helper)
        self.assertIn('RequireCommand(records, "door", "at", "type", "level")', helper)
        self.assertIn('RequireCommand(records, "window", "at", "type", "level", "sill")', helper)

    def test_opening_geometry_uses_room_wall_offset_and_multistorey_plate_offset(self):
        start = self.source.index("private static void AddOpeningSteps(")
        end = self.source.index("private static string BuildScript(", start)
        helper = self.source[start:end]
        for fragment in (
            'wall == "north" ? roomDepth : 0.0',
            'wall == "east" ? roomWidth : 0.0',
            "intervalStart = roomX + offset",
            "intervalStart = roomY + offset",
            "pointX + offsetX",
            "pointY + offsetY",
            "offset + width > edgeLength",
            "occupiedWallIntervals",
        ):
            self.assertIn(fragment, helper)

    def test_only_evidenced_default_presets_are_accepted_without_a_live_family_selector(self):
        start = self.source.index("private static void AddOpeningSteps(")
        end = self.source.index("private static string BuildScript(", start)
        helper = self.source[start:end]
        self.assertIn('kind == "door" ? "Simple door" : "Fixed"', helper)
        self.assertIn('preset != "Simple door"', helper)
        self.assertIn('preset != "Fixed"', helper)
        self.assertIn("Select a matching live family/type", helper)

    def test_single_and_multistorey_floorplans_both_emit_native_openings(self):
        self.assertIn(
            "AddOpeningSteps(openings, rooms, records, levelName, 0, 0, wallHeight, suffix, steps)",
            self.source,
        )
        self.assertIn(
            "AddOpeningSteps(openings, rooms, records, nativeLevelName, offsetX, offsetY, wallHeight, suffix, steps)",
            self.source,
        )
        self.assertNotIn("does not yet create native door/window elements", self.source)
        self.assertNotIn("native door/window placement is not implemented yet", self.source)

    def test_acceptance_runbook_states_the_real_opening_scope(self):
        self.assertIn("BIMCraft", self.runbook)
        self.assertIn("Simple door", self.runbook)
        self.assertIn("Fixed window", self.runbook)
        self.assertIn("Revit and BIMCraft MEP", self.runbook)


if __name__ == "__main__":
    unittest.main(verbosity=2)
