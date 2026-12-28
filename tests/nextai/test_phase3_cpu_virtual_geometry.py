from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from training.nextai.operator_phase3.virtual_cad.cpu_geometry_backend import (
    VirtualCADPlanError,
    execute_plan,
    validate_plan,
)

ROOT = Path(__file__).resolve().parents[2]
SMOKE_PLAN = (
    ROOT / "training" / "nextai" / "operator_phase3" / "virtual_cad" / "smoke_plan.v1.json"
)


class Phase3CPUVirtualGeometryTests(unittest.TestCase):
    def test_smoke_plan_exports_and_reopens_real_dxf_on_cpu(self):
        plan = json.loads(SMOKE_PLAN.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as temporary:
            receipt = execute_plan(plan, Path(temporary))
            dxf_path = Path(temporary) / "PHASE3-CPU-SMOKE-4000x3000.dxf"
            receipt_path = Path(temporary) / "PHASE3-CPU-SMOKE-4000x3000.virtual_receipt.json"
            self.assertTrue(dxf_path.is_file())
            self.assertTrue(receipt_path.is_file())
            self.assertEqual(receipt["geometry_validation"]["status"], "PASS_VIRTUAL_GEOMETRY_ONLY")
            self.assertTrue(receipt["outputs"]["dxf_round_trip_reopened"])
            self.assertEqual(receipt["geometry_validation"]["entity_counts"]["DIMENSION"], 1)
            self.assertEqual(receipt["geometry_validation"]["entity_counts"]["LWPOLYLINE"], 1)
            self.assertFalse(receipt["native_application_executed"])
            self.assertFalse(receipt["native_application_verified"])
            self.assertFalse(receipt["positive_phase3_native_training_eligible"])

    def test_cpu_floorplan_creates_real_door_and_window_gaps_in_wall_geometry(self):
        plan = json.loads(SMOKE_PLAN.read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as temporary:
            receipt = execute_plan(plan, Path(temporary))
            geometry = receipt["geometry_validation"]["floor_plan"]
            self.assertEqual(geometry["status"], "PASS_VIRTUAL_FLOORPLAN_GEOMETRY_ONLY")
            self.assertEqual(geometry["room_count"], 2)
            self.assertEqual(geometry["opening_count"], 3)
            self.assertEqual(geometry["wall_segment_count_after_opening_cuts"], 8)
            self.assertEqual(
                {opening["kind"] for opening in geometry["openings"]},
                {"door", "window"},
            )
            self.assertTrue(all(item["wall_gap_created"] for item in geometry["openings"]))
            self.assertEqual(
                geometry["door_leaf_hinge_swing_clearance"],
                "NOT_EVALUATED_BY_THIS_2D_CPU_BACKEND",
            )
            self.assertFalse(receipt["native_application_executed"])
            self.assertFalse(receipt["positive_phase3_native_training_eligible"])

    def test_cpu_backend_rejects_a_door_declared_on_a_non_wall_or_unknown_side(self):
        plan = json.loads(SMOKE_PLAN.read_text(encoding="utf-8"))
        plan["floor_plan"]["openings"][0]["wall"] = "middle"
        with self.assertRaisesRegex(VirtualCADPlanError, "floor_plan is invalid"):
            validate_plan(plan)

    def test_cpu_backend_rejects_a_window_without_a_sill_height(self):
        plan = json.loads(SMOKE_PLAN.read_text(encoding="utf-8"))
        del plan["floor_plan"]["openings"][2]["sill_height_mm"]
        with self.assertRaisesRegex(VirtualCADPlanError, "floor_plan is invalid"):
            validate_plan(plan)

    def test_rejects_self_intersecting_closed_boundary(self):
        plan = {
            "schema_version": "nextai.virtual-cad-action-plan.v1",
            "drawing_id": "bad-bow-tie",
            "target_host": "freecad",
            "units": "mm",
            "actions": [{
                "action_id": "bad-boundary",
                "operation": "polyline",
                "layer": "A-WALL",
                "vertices": [[0, 0], [100, 100], [0, 100], [100, 0]],
                "closed": True,
            }],
        }
        with self.assertRaises(VirtualCADPlanError):
            validate_plan(plan)

    def test_rejects_dimension_conflicting_with_geometry(self):
        plan = {
            "schema_version": "nextai.virtual-cad-action-plan.v1",
            "drawing_id": "bad-dimension",
            "target_host": "autocad",
            "units": "mm",
            "actions": [{
                "action_id": "width",
                "operation": "aligned_dimension",
                "layer": "A-DIMS",
                "p1": [0, 0],
                "p2": [4000, 0],
                "expected_mm": 3900,
                "tolerance_mm": 0.5,
            }],
        }
        with self.assertRaises(VirtualCADPlanError):
            validate_plan(plan)

    def test_target_host_is_a_label_not_a_native_execution_claim(self):
        plan = json.loads(SMOKE_PLAN.read_text(encoding="utf-8"))
        report = validate_plan(plan)
        self.assertEqual(report["target_host"], "autocad")
        with tempfile.TemporaryDirectory() as temporary:
            receipt = execute_plan(plan, Path(temporary))
            self.assertEqual(receipt["target_host"], "autocad")
            self.assertTrue(receipt["target_host_is_not_execution_host"])
            self.assertEqual(receipt["evidence_class"], "virtual_cpu_geometry_execution")


if __name__ == "__main__":
    unittest.main()
