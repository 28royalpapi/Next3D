from __future__ import annotations

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))
from floorplan_contract import validate_floor_plan, plan_metrics, wall_segments


class HostFloorPlanSourceContractTests(unittest.TestCase):
    def test_autocad_builder_creates_native_dw_geometry_and_dimensions_in_transaction(self):
        source = (ROOT / "adapters/autocad/NextAI.AutoCAD/FloorPlanBuilder.cs").read_text(encoding="utf-8")
        for token in ("TransactionManager.StartTransaction", "Polyline", "MText", "AlignedDimension"):
            self.assertIn(token, source)

    def test_revit_builder_creates_native_walls_and_bounded_rooms_through_transaction(self):
        source = (ROOT / "adapters/revit/NextAI.Revit/FloorPlanBuilder.cs").read_text(encoding="utf-8")
        for token in ("Wall.Create", "NewRoom", "room.Area", "NewRoomTag", "transaction.RollBack", "transaction.Commit"):
            self.assertIn(token, source)

    def test_freecad_builder_uses_native_arch_wall_space_and_building_part(self):
        source = (ROOT / "adapters/freecad/NextAIWorkbench/floorplan_builder.py").read_text(encoding="utf-8")
        for token in ("Arch.makeWall", "Arch.makeSpace", "Arch.makeBuildingPart", "Draft.make_text", "Draft.make_dimension"):
            self.assertIn(token, source)
        for token in ("doc.openTransaction", "doc.commitTransaction", "doc.abortTransaction"):
            self.assertIn(token, source)

    def test_bimcraft_writes_are_based_on_live_command_discovery_and_dry_run(self):
        source = (ROOT / "adapters/bimcraft/mcp_client.py").read_text(encoding="utf-8")
        for token in ("list_commands", "_command_ids", "build_atomic_command_script",
                      '"dry_run": True', "awaiting_user_approval", "FORBIDDEN_COMMANDS"):
            self.assertIn(token, source)


    def test_autocad_and_revit_consume_the_same_approved_windows_handoff(self):
        autocad = (ROOT / "adapters/autocad/NextAI.AutoCAD/NextAIExtension.cs").read_text(encoding="utf-8")
        revit = (ROOT / "adapters/revit/NextAI.Revit/NextAIApplication.cs").read_text(encoding="utf-8")
        for source in (autocad, revit):
            for token in ("HostHandoffStore.TryClaimNext", "WriteConnectorStatus", "HostHandoffStore.Complete"):
                self.assertIn(token, source)
        self.assertIn("NEXTAIPROCESSHANDOFF", autocad)
        self.assertIn("ExternalEvent", revit)
        self.assertIn("QueueFloorPlanFromHandoff", revit)

    def test_autodesk_addins_compile_the_shared_handoff_store(self):
        for path in ("adapters/autocad/NextAI.AutoCAD/NextAI.AutoCAD.csproj",
                     "adapters/revit/NextAI.Revit/NextAI.Revit.csproj"):
            source = (ROOT / path).read_text(encoding="utf-8")
            self.assertIn("HostHandoffStore.cs", source)

    def test_metrics_are_actual_from_the_shared_room_rectangles(self):
        plan = {
            "schema_version": "1.0.0", "units": "mm",
            "envelope": {"width_mm": 12000, "depth_mm": 18000},
            "wall_height_mm": 3000, "wall_thickness_mm": 200,
            "rooms": [
                {"id": "a", "name": "A", "rect": {"x_mm": 0, "y_mm": 0, "width_mm": 6000, "depth_mm": 5000}},
                {"id": "b", "name": "B", "rect": {"x_mm": 6000, "y_mm": 0, "width_mm": 6000, "depth_mm": 5000}},
            ]
        }
        self.assertEqual(plan_metrics(validate_floor_plan(plan))["total_room_area_m2"], 60.0)
        self.assertGreater(len(wall_segments(plan)), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
