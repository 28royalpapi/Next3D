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
        self.assertEqual(result["vertical_circulation"][0]["shape"], "half_turn")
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
        with self.assertRaisesRegex(BuildingModelError, "No staircase connects"):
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

    def test_requires_code_jurisdiction_for_mep_design_and_excludes_structural_scope(self):
        model = sample_model()
        model["engineering"]["services_requested"] = ["architectural", "electrical"]
        with self.assertRaisesRegex(BuildingModelError, "code jurisdiction"):
            validate_building_model(model)
        model["engineering"]["jurisdiction"] = {"country": "Nigeria", "code": "Declared project code"}
        validate_building_model(model)
        model["engineering"]["services_requested"] = ["structural"]
        with self.assertRaisesRegex(BuildingModelError, "unsupported discipline"):
            validate_building_model(model)

    def test_accepts_setback_upper_floor_and_derives_front_and_side_elevation_faces(self):
        model = sample_model()
        upper = floor_plan("First Floor", width=10000, depth=12000)
        upper["rooms"] = [
            {"id": "upper-lounge", "name": "Upper Lounge",
             "rect": {"x_mm": 0, "y_mm": 0, "width_mm": 6000, "depth_mm": 5000}},
            {"id": "upper-bedroom", "name": "Upper Bedroom",
             "rect": {"x_mm": 0, "y_mm": 5000, "width_mm": 6000, "depth_mm": 5000}},
        ]
        model["levels"][1]["floor_plan"] = upper
        model["levels"][1]["floor_plate"] = {
            "x_mm": 1000, "y_mm": 3000, "width_mm": 10000, "depth_mm": 12000,
        }
        model["levels"][1]["voids"] = [{
            "id": "living-open-to-below",
            "name": "Double-height living room",
            "rect": {"x_mm": 6500, "y_mm": 0, "width_mm": 3000, "depth_mm": 3000},
        }]
        model["vertical_circulation"][0]["footprint"] = {
            "x_mm": 8500, "y_mm": 6000, "width_mm": 2200, "depth_mm": 4200,
        }
        model["vertical_circulation"][0]["opening"] = {
            "x_mm": 9000, "y_mm": 6500, "width_mm": 1200, "depth_mm": 3000,
        }
        result = validate_building_model(model)
        self.assertEqual(result["levels"][1]["floor_plate"]["x_mm"], 1000)
        self.assertEqual(result["levels"][1]["floor_plate"]["y_mm"], 3000)
        self.assertEqual(len(result["levels"][1]["voids"]), 1)

        elevations = derive_massing_elevations(model)
        front_upper = elevations["elevation_views"][0]["floor_plate_faces"][1]
        side_upper = elevations["elevation_views"][2]["floor_plate_faces"][1]
        self.assertEqual(front_upper["start_mm"], 1000)
        self.assertEqual(front_upper["end_mm"], 11000)
        self.assertEqual(side_upper["start_mm"], 3000)
        self.assertEqual(side_upper["end_mm"], 15000)
        self.assertEqual(
            elevations["elevation_views"][0]["open_to_below_voids"][0]["name"],
            "Double-height living room",
        )

    def test_dog_leg_and_open_well_half_turn_are_distinct_valid_stair_shapes(self):
        model = sample_model()
        model["vertical_circulation"][0]["shape"] = "dog_leg"
        self.assertEqual(validate_building_model(model)["vertical_circulation"][0]["shape"], "dog_leg")
        model["vertical_circulation"][0]["shape"] = "half_turn"
        self.assertEqual(validate_building_model(model)["vertical_circulation"][0]["shape"], "half_turn")

    def test_elevator_alone_does_not_replace_a_staircase_between_storeys(self):
        model = sample_model()
        route = model["vertical_circulation"][0]
        route["kind"] = "elevator"
        route.pop("shape", None)
        route["clear_width_mm"] = 1500
        with self.assertRaisesRegex(BuildingModelError, "No staircase connects"):
            validate_building_model(model)

    def test_rejects_upper_floor_plate_that_does_not_match_its_own_plan_envelope(self):
        model = sample_model()
        model["levels"][1]["floor_plate"] = {
            "x_mm": 0, "y_mm": 0, "width_mm": 11000, "depth_mm": 18000,
        }
        with self.assertRaisesRegex(BuildingModelError, "must match its floor_plate dimensions"):
            validate_building_model(model)



    def test_separates_clear_ceiling_floor_to_floor_slab_and_service_zone(self):
        model = sample_model()
        model["levels"][0].update({
            "floor_to_floor_height_mm": 4800,
            "clear_ceiling_height_mm": 4300,
            "ceiling_service_zone_mm": 200,
            "slab_thickness_mm": 250,
        })
        model["levels"][1].update({
            "elevation_mm": 4800,
            "floor_to_floor_height_mm": 3300,
            "clear_ceiling_height_mm": 3000,
            "ceiling_service_zone_mm": 100,
            "slab_thickness_mm": 200,
        })
        result = validate_building_model(model)
        ground, first = result["levels"]
        self.assertEqual(ground["floor_to_floor_height_mm"], 4800)
        self.assertEqual(ground["clear_ceiling_height_mm"], 4300)
        self.assertEqual(ground["ceiling_service_zone_mm"], 200)
        self.assertEqual(ground["slab_thickness_mm"], 250)
        self.assertEqual(first["elevation_mm"], 4800)
        self.assertEqual(first["clear_ceiling_height_mm"], 3000)
        elevations = derive_massing_elevations(model)
        self.assertEqual(elevations["elevation_views"][0]["floor_plate_faces"][0]["top_elevation_mm"], 4800)
        self.assertEqual(elevations["elevation_views"][0]["floor_plate_faces"][0]["clear_ceiling_height_mm"], 4300)

    def test_rejects_clear_height_plus_services_and_slab_exceeding_floor_to_floor(self):
        model = sample_model()
        model["levels"][0].update({
            "floor_to_floor_height_mm": 3600,
            "clear_ceiling_height_mm": 3300,
            "ceiling_service_zone_mm": 250,
            "slab_thickness_mm": 200,
        })
        with self.assertRaisesRegex(BuildingModelError, "exceeding its floor-to-floor height"):
            validate_building_model(model)

    def test_allows_upper_floor_setback_when_only_the_stair_landing_opening_intersects_it(self):
        model = sample_model()
        upper = floor_plan("First Floor", width=2500, depth=12000)
        upper["rooms"] = [{
            "id": "upper-room", "name": "Setback Upper Room",
            "rect": {"x_mm": 1300, "y_mm": 0, "width_mm": 1100, "depth_mm": 3000},
        }]
        model["levels"][1]["floor_plan"] = upper
        model["levels"][1]["floor_plate"] = {
            "x_mm": 9500, "y_mm": 3000, "width_mm": 2500, "depth_mm": 12000,
        }
        model["vertical_circulation"][0]["footprint"] = {
            "x_mm": 8500, "y_mm": 6000, "width_mm": 2200, "depth_mm": 4200,
        }
        model["vertical_circulation"][0]["opening"] = {
            "x_mm": 9600, "y_mm": 7000, "width_mm": 1100, "depth_mm": 3000,
        }
        result = validate_building_model(model)
        self.assertEqual(result["levels"][1]["floor_plate"]["x_mm"], 9500)
        self.assertEqual(result["vertical_circulation"][0]["opening"]["x_mm"], 9600)
        self.assertEqual(result["vertical_circulation"][0]["footprint"]["x_mm"], 8500)

if __name__ == "__main__":
    unittest.main(verbosity=2)
