from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
WORKBENCH = ROOT / "adapters" / "freecad" / "NextAIWorkbench"
UNIVERSAL_HOST = ROOT / "adapters" / "universal-host"
for import_root in (UNIVERSAL_HOST, WORKBENCH):
    if str(import_root) not in sys.path:
        sys.path.insert(0, str(import_root))

from native_action_dispatcher import build_live_tools


class FreeCADNativeStairToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dispatcher = (WORKBENCH / "native_action_dispatcher.py").read_text(encoding="utf-8")
        cls.builder = (WORKBENCH / "floorplan_builder.py").read_text(encoding="utf-8")

    def test_live_catalogue_exposes_one_typed_native_stair_write_tool(self):
        tools = build_live_tools()
        matches = [tool for tool in tools if tool.get("tool_id") == "freecad.create_stair"]
        self.assertEqual(len(matches), 1)
        self.assertFalse(matches[0]["read_only"])
        self.assertEqual(
            set(matches[0]["schema"]["required"]),
            {"source_level_id", "upper_level_id", "stair_spec_json"},
        )

    def test_stair_write_requires_adjacent_native_level_anchors_and_approved_geometry(self):
        start = self.dispatcher.index('if tool_id == "freecad.create_stair":')
        end = self.dispatcher.index('if tool_id == "freecad.create_mep_schematic":', start)
        implementation = self.dispatcher[start:end]
        for expected in (
            "NextAILevelId", "NextAIFinishedFloorElevationMM", "NextAILevelOrder",
            "NextAIFloorPlateXMM", "NextAIFloorPlateYMM",
            "NextAIFloorPlateWidthMM", "NextAIFloorPlateDepthMM",
            "exactly one verified NextAI floor-level anchor",
            "NextAILevelOrder) != int(source_anchor.NextAILevelOrder) + 1",
            "_create_native_staircase(",
            "doc.openTransaction(", "doc.commitTransaction()", "doc.abortTransaction()",
            "landing_geometry_continuity_verified",
            '"code_compliance": "not_checked"',
        ):
            self.assertIn(expected, implementation)

    def test_typed_stair_action_requires_real_slab_bounds_and_matching_upper_void_schedule(self):
        start = self.dispatcher.index('if tool_id == "freecad.create_stair":')
        end = self.dispatcher.index('if tool_id == "freecad.create_mep_schematic":', start)
        implementation = self.dispatcher[start:end]
        self.assertIn("def verified_level_slab(level):", implementation)
        self.assertIn("len(shape.Solids) != 1", implementation)
        self.assertIn("bounds.XLength", implementation)
        self.assertIn("bounds.ZMax", implementation)
        self.assertIn("NextAIOpeningsJSON", implementation)
        self.assertIn('obj.addProperty("App::PropertyString", "NextAIObjectKind"', self.builder)
        self.assertIn('obj.NextAIObjectKind = "floor_slab"', self.builder)
        self.assertIn('str(getattr(obj, "NextAIObjectKind", "")) != "floor_slab"', implementation)
        self.assertIn("if not any(same_rect(requested_opening, opening)", implementation)
        self.assertIn("_upper_slab.Shape.isInside(App.Vector(", implementation)
        self.assertIn("requested stair opening is not a through-void", implementation)
        self.assertIn("NextAIOpeningCount", implementation)
        self.assertIn("expected_stair_objects = 3", implementation)
        self.assertIn("actual native upper-slab void", implementation)

    def test_multi_storey_builder_persists_native_level_order_and_floor_plate_datums(self):
        for expected in (
            '"NextAILevelOrder": (int(level["sequence"]), "App::PropertyInteger")',
            '"NextAIFloorPlateXMM"', '"NextAIFloorPlateYMM"',
            '"NextAIFloorPlateWidthMM"', '"NextAIFloorPlateDepthMM"',
        ):
            self.assertIn(expected, self.builder)

    def test_native_stair_creation_is_undoable_and_not_claimed_as_saved(self):
        undo = self.dispatcher[self.dispatcher.index('elif target_tool in {'):]
        self.assertIn('"freecad.create_stair"', undo)
        start = self.dispatcher.index('if tool_id == "freecad.create_stair":')
        end = self.dispatcher.index('if tool_id == "freecad.create_mep_schematic":', start)
        implementation = self.dispatcher[start:end]
        self.assertIn('"saved": False, "save_reopen": "not_performed"', implementation)
        self.assertIn('"engineering_validation": "not_performed"', implementation)


if __name__ == "__main__":
    unittest.main(verbosity=2)
