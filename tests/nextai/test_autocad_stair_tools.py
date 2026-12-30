from __future__ import annotations

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


class AutoCADStairToolsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dispatcher = read("adapters/autocad/NextAI.AutoCAD/AutoCADNativeToolDispatcher.cs")

    def test_live_tool_contract_is_typed_and_supports_straight_and_dog_leg(self):
        self.assertIn('DescribeTool("autocad.create_stair", stairSchema.RootElement, false)', self.dispatcher)
        self.assertIn('"autocad.create_stair" => CreateStair', self.dispatcher)
        start = self.dispatcher.index("using JsonDocument stairSchema")
        end = self.dispatcher.index("using JsonDocument solidFeatureSchema", start)
        schema = self.dispatcher[start:end]
        self.assertIn('"straight"', schema)
        self.assertIn('"dog_leg"', schema)
        for field in (
            "origin_mm", "total_rise_mm", "tread_depth_mm", "stair_width_mm",
            "riser_count", "landing_depth_mm", "tread_thickness_mm", "rotation_degrees"
        ):
            self.assertIn('"' + field + '"', schema)

    def test_builds_actual_native_3d_treads_and_landings(self):
        start = self.dispatcher.index("private static string CreateStair")
        end = self.dispatcher.index("private static string ApplySolidFeature", start)
        implementation = self.dispatcher[start:end]
        self.assertIn("solid.CreateBox", implementation)
        self.assertIn("AppendNativeEntity(document, solid, \"NEXTAI-3D-STAIR\")", implementation)
        self.assertIn('"straight_tread_"', implementation)
        self.assertIn('"lower_flight_tread_"', implementation)
        self.assertIn('"upper_flight_tread_"', implementation)
        self.assertIn('"half_turn_landing"', implementation)
        self.assertIn('"top_landing"', implementation)

    def test_geometry_is_checked_and_failed_multi_object_build_is_rolled_back(self):
        start = self.dispatcher.index("private static string CreateStair")
        end = self.dispatcher.index("private static string ApplySolidFeature", start)
        implementation = self.dispatcher[start:end]
        self.assertIn("double riserHeightMm = totalRiseMm / riserCount", implementation)
        self.assertIn("riserHeightMm < 100 || riserHeightMm > 250", implementation)
        self.assertIn("riserCount % 2 != 0", implementation)
        self.assertIn("solid.MassProperties.Volume", implementation)
        self.assertIn("persisted.MassProperties.Volume", implementation)
        self.assertIn("if (cleanup.GetObject(id, OpenMode.ForWrite, false) is Entity entity", implementation)
        self.assertIn("entity.Erase()", implementation)

    def test_limitations_and_undo_are_not_misrepresented(self):
        self.assertIn("not a parametric AutoCAD stair object or a monolithic stair solid", self.dispatcher)
        self.assertIn("building-code compliance are not certified", self.dispatcher)
        self.assertIn("save_reopen = \"not_performed\"", self.dispatcher)
        undo = self.dispatcher[self.dispatcher.index("private static string UndoNativeAction"):]
        self.assertIn('"autocad.create_stair"', undo)


if __name__ == "__main__":
    unittest.main()
