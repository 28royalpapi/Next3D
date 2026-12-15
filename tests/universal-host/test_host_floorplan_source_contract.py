from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))

from floorplan_contract import validate_floor_plan, plan_metrics


class HostFloorPlanSourceContractTests(unittest.TestCase):
    def test_autocad_builder_creates_native_dw_geometry_and_dimensions_in_transaction(self):
        source = (ROOT / "adapters/autocad/NextAI.AutoCAD/FloorPlanBuilder.cs").read_text(encoding="utf-8")
        for token in ("TransactionManager.StartTransaction", "Polyline", "MText", "AlignedDimension", "NEXTAI-WALL-EXTERIOR"):
            self.assertIn(token, source)
        self.assertIn("not semantic BIM Rooms", source)

    def test_revit_builder_creates_native_walls_and_bounded_rooms_through_transaction(self):
        source = (ROOT / "adapters/revit/NextAI.Revit/FloorPlanBuilder.cs").read_text(encoding="utf-8")
        for token in ("Wall.Create", "NewRoom", "room.Area", "NewRoomTag", "transaction.RollBack", "transaction.Commit"):
            self.assertIn(token, source)

    def test_freecad_builder_uses_arch_wall_space_and_native_building_part(self):
        source = (ROOT / "adapters/nextcad-ai/NextAI/next_ai/floorplan.py").read_text(encoding="utf-8")
        dispatcher = (ROOT / "adapters/nextcad-ai/NextAI/next_ai/freecad_tools.py").read_text(encoding="utf-8")
        for token in ("Arch.makeWall", "Arch.makeSpace", "Arch.makeBuildingPart", "Draft.make_text", "Draft.make_dimension"):
            self.assertIn(token, source)
        for token in ("doc.openTransaction", "doc.commitTransaction", "doc.abortTransaction"):
            self.assertIn(token, dispatcher)
        self.assertIn("progress_callback=progress_callback", dispatcher)

    def test_bimcraft_integration_uses_existing_native_command_loop(self):
        source = (ROOT / "adapters/bimcraft/README.md").read_text(encoding="utf-8")
        for token in ("inspect_model", "list_commands", "query_elements", "execute", "one undo step", "127.0.0.1:8001", "next3d-nextai"):
            self.assertIn(token, source)

    def test_bimcraft_native_assistant_requires_live_command_schema_before_writes(self):
        installer = (ROOT / "scripts/install-nextbim-ai-knowledge.py").read_text(encoding="utf-8")
        for token in (
            "separate focused filters for every native command",
            "wall, floor, room, door, window, stair and roof separately",
            "Never use a wall command with type=floor or type=door",
            "one exact native command per execute call",
            "Keep element IDs, level IDs and host IDs ",
            "distinct; a level identifier is not a wall identifier",
        ):
            self.assertIn(token, installer)

    def test_metrics_are_actual_from_the_shared_room_rectangles(self):
        plan = {
            "schema_version": "1.0.0",
            "units": "mm",
            "envelope": {"width_mm": 12000, "depth_mm": 18000},
            "wall_height_mm": 3000,
            "wall_thickness_mm": 200,
            "rooms": [
                {"id": "a", "name": "A", "rect": {"x_mm": 0, "y_mm": 0, "width_mm": 6000, "depth_mm": 5000}},
                {"id": "b", "name": "B", "rect": {"x_mm": 6000, "y_mm": 0, "width_mm": 6000, "depth_mm": 5000}},
            ]
        }
        self.assertEqual(plan_metrics(validate_floor_plan(plan))["total_room_area_m2"], 60.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
