from __future__ import annotations

import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))

from building_level_stack import assemble_level_stack, BuildingLevelError


class BuildingLevelStackTests(unittest.TestCase):
    def sample(self):
        return [
            {"level_id": "ground", "level_name": "Ground Floor",
             "floor_to_floor_height_mm": 4200, "clear_ceiling_height_mm": 3900,
             "slab_thickness_mm": 200, "ceiling_service_zone_mm": 100,
             "floor_plate": {"x_mm": 0, "y_mm": 0, "width_mm": 12000, "depth_mm": 18000}},
            {"level_id": "first", "level_name": "First Floor",
             "floor_to_floor_height_mm": 3200, "clear_ceiling_height_mm": 2800,
             "slab_thickness_mm": 200, "ceiling_service_zone_mm": 100,
             "floor_plate": {"x_mm": 1000, "y_mm": 1500, "width_mm": 9000, "depth_mm": 14000}},
        ]

    def test_supports_double_height_ground_floor_and_setback_upper_plate(self):
        result = assemble_level_stack(
            plot={"width_mm": 20000, "depth_mm": 30000},
            levels=self.sample(),
            voids=[{"id": "living-void", "source_level_id": "ground",
                    "upper_level_id": "first",
                    "rect": {"x_mm": 1000, "y_mm": 1500, "width_mm": 5000, "depth_mm": 5000}}],
        )
        self.assertEqual(result["levels"][0]["clear_ceiling_height_mm"], 3900)
        self.assertEqual(result["levels"][1]["finished_floor_elevation_mm"], 4200)
        self.assertEqual(result["levels"][1]["floor_plate"]["x_mm"], 1000)
        self.assertEqual(result["levels"][1]["floor_plate"]["width_mm"], 9000)
        self.assertEqual(result["voids"][0]["kind"], "open_to_below")

    def test_rejects_clear_height_slab_and_service_zone_exceeding_floor_to_floor(self):
        levels = self.sample()
        levels[0]["clear_ceiling_height_mm"] = 4100
        with self.assertRaises(BuildingLevelError):
            assemble_level_stack(plot={"width_mm": 20000, "depth_mm": 30000}, levels=levels)

    def test_rejects_floor_plate_outside_plot(self):
        levels = self.sample()
        levels[1]["floor_plate"]["x_mm"] = 15000
        with self.assertRaises(BuildingLevelError):
            assemble_level_stack(plot={"width_mm": 20000, "depth_mm": 30000}, levels=levels)

    def test_rejects_void_not_opening_into_a_higher_level(self):
        with self.assertRaises(BuildingLevelError):
            assemble_level_stack(
                plot={"width_mm": 20000, "depth_mm": 30000},
                levels=self.sample(),
                voids=[{"id": "bad", "source_level_id": "first", "upper_level_id": "ground",
                        "rect": {"x_mm": 1000, "y_mm": 1500, "width_mm": 2000, "depth_mm": 2000}}],
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
