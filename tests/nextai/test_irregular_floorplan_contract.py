from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))

from floorplan_contract import FloorPlanError, plan_metrics, validate_floor_plan, wall_segments


class IrregularFootprintContractTests(unittest.TestCase):
    def make_plan(self, boundary, rooms):
        max_x = max(point["x_mm"] for point in boundary)
        max_y = max(point["y_mm"] for point in boundary)
        return {
            "schema_version": "1.0.0",
            "units": "mm",
            "building_name": "Irregular Footprint Acceptance",
            "envelope": {
                "width_mm": max_x,
                "depth_mm": max_y,
                "boundary_polygon_mm": boundary,
            },
            "wall_height_mm": 3000,
            "wall_thickness_mm": 200,
            "rooms": rooms,
            "openings": [],
        }

    def test_concave_l_shaped_footprint_uses_polygon_area_and_outer_loop(self):
        polygon = [
            {"x_mm": 0, "y_mm": 0},
            {"x_mm": 10000, "y_mm": 0},
            {"x_mm": 10000, "y_mm": 4000},
            {"x_mm": 6000, "y_mm": 4000},
            {"x_mm": 6000, "y_mm": 10000},
            {"x_mm": 0, "y_mm": 10000},
        ]
        plan = self.make_plan(polygon, [
            {"id": "living", "name": "Living Room", "rect": {"x_mm": 0, "y_mm": 0, "width_mm": 5000, "depth_mm": 4000}},
            {"id": "bedroom", "name": "Bedroom", "rect": {"x_mm": 0, "y_mm": 5000, "width_mm": 5000, "depth_mm": 4000}},
            {"id": "kitchen", "name": "Kitchen", "rect": {"x_mm": 6000, "y_mm": 0, "width_mm": 4000, "depth_mm": 4000}},
        ])
        metrics = plan_metrics(plan)
        self.assertAlmostEqual(metrics["envelope_area_m2"], 76.0, places=3)
        validated = validate_floor_plan(plan)
        walls = wall_segments(validated)
        self.assertEqual(metrics["wall_segment_count"], len(walls))
        self.assertEqual(len(validated["envelope"]["boundary_polygon_mm"]), 6)
        exterior = [wall for wall in walls if wall["kind"] == "exterior"]
        partitions = [wall for wall in walls if wall["kind"] == "partition"]
        self.assertEqual(len(exterior), 6)
        self.assertEqual(len(partitions), 5)

    def test_room_in_l_shaped_footprint_cutout_is_rejected(self):
        polygon = [
            {"x_mm": 0, "y_mm": 0},
            {"x_mm": 10000, "y_mm": 0},
            {"x_mm": 10000, "y_mm": 4000},
            {"x_mm": 6000, "y_mm": 4000},
            {"x_mm": 6000, "y_mm": 10000},
            {"x_mm": 0, "y_mm": 10000},
        ]
        plan = self.make_plan(polygon, [
            {"id": "living", "name": "Living Room", "rect": {"x_mm": 7000, "y_mm": 6000, "width_mm": 2000, "depth_mm": 2000}},
        ])
        with self.assertRaises(FloorPlanError):
            validate_floor_plan(plan)

    def test_regular_pentagon_edges_are_preserved_as_native_exterior_segments(self):
        polygon = [
            {"x_mm": 0, "y_mm": 0},
            {"x_mm": 10000, "y_mm": 0},
            {"x_mm": 10000, "y_mm": 6000},
            {"x_mm": 5000, "y_mm": 10000},
            {"x_mm": 0, "y_mm": 6000},
        ]
        plan = self.make_plan(polygon, [
            {"id": "open_plan", "name": "Open Plan Living", "rect": {"x_mm": 0, "y_mm": 0, "width_mm": 10000, "depth_mm": 5000}},
        ])
        exterior = [wall for wall in wall_segments(plan) if wall["kind"] == "exterior"]
        self.assertEqual(len(exterior), 5)
        self.assertTrue(any(wall["start_mm"][1] != wall["end_mm"][1] and wall["start_mm"][0] != wall["end_mm"][0] for wall in exterior))

    def test_self_intersecting_polygon_is_rejected(self):
        polygon = [
            {"x_mm": 0, "y_mm": 0},
            {"x_mm": 10000, "y_mm": 10000},
            {"x_mm": 0, "y_mm": 10000},
            {"x_mm": 10000, "y_mm": 0},
        ]
        plan = self.make_plan(polygon, [
            {"id": "room", "name": "Room", "rect": {"x_mm": 1000, "y_mm": 1000, "width_mm": 1000, "depth_mm": 1000}},
        ])
        with self.assertRaises(FloorPlanError):
            validate_floor_plan(plan)


if __name__ == "__main__":
    unittest.main()
