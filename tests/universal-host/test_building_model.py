from __future__ import annotations

import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))

from building_model import BuildingModelError, derive_massing_elevations, validate_building_model


def floor_plan(name: str, width: int = 12000, depth: int = 18000) -> dict:
    return {
        "schema_version": "1.0.0",
        "units": "mm",
        "building_name": "Two-storey house",
        "storey_name": name,
        "envelope": {"width_mm": width, "depth_mm": depth},
        "wall_height_mm": 3000,
        "wall_thickness_mm": 200,
        "rooms": [
            {"id": f"{name}-living", "name": f"{name} Living Room",
             "rect": {"x_mm": 0, "y_mm": 0, "width_mm": 5000, "depth_mm": 5000}},
            {"id": f"{name}-kitchen", "name": f"{name} Kitchen",
             "rect": {"x_mm": 5000, "y_mm": 0, "width_mm": 4000, "depth_mm": 5000}},
        ],
    }


def sample_model() -> dict:
    return {
        "schema_version": "1.0.0",
        "units": "mm",
        "building": {
            "name": "Two-storey test house",
            "footprint": {"width_mm": 12000, "depth_mm": 18000},
        },
        "levels": [
            {"id": "ground", "name": "Ground Floor", "elevation_mm": 0,
             "height_mm": 3200, "floor_plan": floor_plan("Ground Floor")},
            {"id": "first", "name": "First Floor", "elevation_mm": 3200,
             "height_mm": 3000, "floor_plan": floor_plan("First Floor")},
        ],
        "vertical_circulation": [
            {
                "id": "main-stair",
                "kind": "staircase",
                "shape": "u",
                "lower_level_id": "ground",
                "upper_level_id": "first",
                "clear_width_mm": 1000,
                "footprint": {"x_mm": 9500, "y_mm": 6000, "width_mm": 2200, "depth_mm": 4200},
                "opening": {"x_mm": 10000, "y_mm": 6500, "width_mm": 1200, "depth_mm": 3000},
            }
        ],
        "roof": {"type": "gable", "height_mm": 2400},
        "engineering": {"services_requested": ["architectural"]},
    }


class BuildingModelTests(unittest.TestCase):
    def test_validates_two_levels_and_a_real_vertical_route(self):
        result = validate_building_model(sample_model())
        self.assertEqual(len(result["levels"]), 2)
        self.assertEqual(result["vertical_circulation"][0]["kind"], "staircase")
        self.assertEqual(result["levels"][1]["elevation_mm"], 3200)

    def test_derives_four_elevations_from_the_same_model(self):
        elevations = derive_massing_elevations(sample_model())
        self.assertEqual([item["view"] for item in elevations["elevation_views"]],
                         ["front", "rear", "left", "right"])
        self.assertEqual(elevations["total_height_mm"], 8600)
        self.assertEqual(elevations["elevation_views"][0]["width_mm"], 12000)
        self.assertEqual(elevations["elevation_views"][2]["width_mm"], 18000)
        self.assertEqual(elevations["elevation_views"][0]["level_datums"][1]["elevation_mm"], 3200)
        self.assertEqual(
            elevations["elevation_views"][0]["outline_mm"],
            [[0.0, 0.0], [12000.0, 0.0], [12000.0, 6200.0],
             [6000.0, 8600.0], [0.0, 6200.0], [0.0, 0.0]],
        )
        self.assertEqual(
            elevations["elevation_views"][2]["outline_mm"],
            [[0.0, 0.0], [18000.0, 0.0], [18000.0, 8600.0],
             [0.0, 8600.0], [0.0, 0.0]],
        )

    def test_rejects_unsupported_roof_profile_in_elevation_generation(self):
        model = sample_model()
        model["roof"] = {"type": "hip", "height_mm": 1800}
        with self.assertRaisesRegex(BuildingModelError, "geometry.*not implemented"):
            derive_massing_elevations(model)

    def test_rejects_a_missing_stair_or_lift_between_levels(self):
        model = sample_model()
        model["vertical_circulation"] = []
        with self.assertRaisesRegex(BuildingModelError, "No stair or lift connects"):
            validate_building_model(model)

    def test_rejects_discontinuous_storey_datums(self):
        model = sample_model()
        model["levels"][1]["elevation_mm"] = 3500
        with self.assertRaisesRegex(BuildingModelError, "not coordinated"):
            validate_building_model(model)

    def test_rejects_stair_opening_outside_the_stair_footprint(self):
        model = sample_model()
        model["vertical_circulation"][0]["opening"]["x_mm"] = 8000
        with self.assertRaisesRegex(BuildingModelError, "must fit inside"):
            validate_building_model(model)

    def test_rejects_stair_overlapping_a_room(self):
        model = sample_model()
        model["vertical_circulation"][0]["footprint"] = {
            "x_mm": 1000, "y_mm": 1000, "width_mm": 2000, "depth_mm": 2000
        }
        model["vertical_circulation"][0]["opening"] = {
            "x_mm": 1200, "y_mm": 1200, "width_mm": 1000, "depth_mm": 1000
        }
        with self.assertRaisesRegex(BuildingModelError, "overlaps room"):
            validate_building_model(model)

    def test_structural_is_out_of_scope_and_mep_requires_a_code_jurisdiction(self):
        model = sample_model()
        model["engineering"]["services_requested"] = ["architectural", "structural"]
        with self.assertRaisesRegex(BuildingModelError, "unsupported discipline"):
            validate_building_model(model)
        model["engineering"]["services_requested"] = ["architectural", "electrical", "mechanical", "plumbing"]
        with self.assertRaisesRegex(BuildingModelError, "MEP drawings require"):
            validate_building_model(model)
        model["engineering"]["jurisdiction"] = {"country": "Nigeria", "code": "Declared MEP code edition"}
        validate_building_model(model)

    def test_rejects_floorplan_envelope_that_differs_from_building_footprint(self):
        model = sample_model()
        model["levels"][1]["floor_plan"] = floor_plan("First Floor", width=11000)
        with self.assertRaisesRegex(BuildingModelError, "confirmed building footprint"):
            validate_building_model(model)


if __name__ == "__main__":
    unittest.main(verbosity=2)
