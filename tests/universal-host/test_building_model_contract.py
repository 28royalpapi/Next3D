from __future__ import annotations

import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))

from building_model_contract import (
    BuildingModelError,
    building_metrics,
    validate_building_model,
)


class BuildingModelContractTests(unittest.TestCase):
    def sample(self):
        return {
            "schema_version": "2.0.0",
            "units": "mm",
            "building_name": "Mansion",
            "building_type": "residential_mansion",
            "site": {
                "width_mm": 30000,
                "depth_mm": 40000,
                "setbacks_mm": {"front": 3000, "rear": 3000, "left": 2000, "right": 2000},
            },
            "footprint": {"x_mm": 2000, "y_mm": 3000, "width_mm": 18000, "depth_mm": 22000},
            "wall_height_mm": 3000,
            "wall_thickness_mm": 200,
            "storeys": [
                {
                    "id": "ground",
                    "name": "Ground Floor",
                    "elevation_mm": 0,
                    "rooms": [
                        {"id": "living", "name": "Grand Living Room", "rect": {"x_mm": 0, "y_mm": 0, "width_mm": 8000, "depth_mm": 6000}, "target_area_m2": 48},
                        {"id": "gym", "name": "Private Gym", "rect": {"x_mm": 8000, "y_mm": 0, "width_mm": 5000, "depth_mm": 6000}, "target_area_m2": 30},
                        {"id": "kitchen", "name": "Kitchen", "rect": {"x_mm": 13000, "y_mm": 0, "width_mm": 5000, "depth_mm": 6000}, "target_area_m2": 30},
                    ],
                    "openings": [
                        {"id": "front-door", "kind": "door", "room_id": "living", "wall": "south", "width_mm": 1200, "height_mm": 2100, "offset_mm": 2500},
                        {"id": "gym-window", "kind": "window", "room_id": "gym", "wall": "south", "width_mm": 1800, "height_mm": 1200, "sill_height_mm": 900, "offset_mm": 1000},
                    ],
                },
                {
                    "id": "first",
                    "name": "First Floor",
                    "elevation_mm": 3000,
                    "rooms": [
                        {"id": "master", "name": "Master Suite", "rect": {"x_mm": 0, "y_mm": 0, "width_mm": 7000, "depth_mm": 6000}, "target_area_m2": 42},
                        {"id": "lounge", "name": "Family Lounge", "rect": {"x_mm": 7000, "y_mm": 0, "width_mm": 6000, "depth_mm": 6000}, "target_area_m2": 36},
                        {"id": "office", "name": "Private Office", "rect": {"x_mm": 13000, "y_mm": 0, "width_mm": 5000, "depth_mm": 6000}, "target_area_m2": 30},
                    ],
                },
            ],
            "vertical_circulation": {
                "kind": "stairs_and_lift",
                "stair_type": "straight",
                "shaft_rect": {"x_mm": 8000, "y_mm": 8000, "width_mm": 2500, "depth_mm": 4500},
            },
            "mep_routes": [
                {
                    "id": "cold-water-riser",
                    "discipline": "plumbing",
                    "route_type": "pipe",
                    "storey_id": "ground",
                    "system_name": "Cold water",
                    "points_mm": [[15000, 3000, 500], [15000, 3000, 2800]],
                    "diameter_mm": 32,
                },
                {
                    "id": "supply-air",
                    "discipline": "mechanical",
                    "route_type": "duct",
                    "storey_id": "ground",
                    "system_name": "Supply air",
                    "points_mm": [[2000, 12000, 2600], [9000, 12000, 2600]],
                    "width_mm": 500,
                    "height_mm": 300,
                },
                {
                    "id": "lighting-conduit",
                    "discipline": "electrical",
                    "route_type": "conduit",
                    "storey_id": "first",
                    "system_name": "Lighting circuit conduit",
                    "points_mm": [[1000, 1000, 3200], [5000, 1000, 3200]],
                    "diameter_mm": 25,
                },
            ],
        }

    def test_multi_storey_mansion_keeps_distinct_floor_programmes_and_area_schedule(self):
        model = validate_building_model(self.sample())
        self.assertEqual([item["name"] for item in model["storeys"]], ["Ground Floor", "First Floor"])
        ground = {item["name"] for item in model["storeys"][0]["rooms"]}
        first = {item["name"] for item in model["storeys"][1]["rooms"]}
        self.assertIn("Private Gym", ground)
        self.assertIn("Private Office", first)
        self.assertNotIn("Private Gym", first)
        self.assertEqual(model["storeys"][0]["rooms"][0]["area_m2"], 48.0)
        metrics = building_metrics(model)
        self.assertEqual(metrics["site_area_m2"], 1200.0)
        self.assertEqual(metrics["footprint_area_m2"], 396.0)
        self.assertEqual(metrics["storey_count"], 2)
        self.assertEqual(metrics["mep_disciplines"], ["electrical", "mechanical", "plumbing"])
        self.assertEqual(metrics["mep_route_count"], 3)

    def test_land_boundary_is_not_assumed_to_be_the_building_footprint(self):
        plan = self.sample()
        plan["footprint"]["width_mm"] = 29000
        with self.assertRaisesRegex(BuildingModelError, "land boundary or setbacks"):
            validate_building_model(plan)

    def test_custom_room_area_must_match_editable_room_geometry(self):
        plan = self.sample()
        plan["storeys"][0]["rooms"][0]["target_area_m2"] = 60
        with self.assertRaisesRegex(BuildingModelError, "requested area"):
            validate_building_model(plan)

    def test_storey_coordinates_must_not_overlap_vertically(self):
        plan = self.sample()
        plan["storeys"][1]["elevation_mm"] = 2500
        with self.assertRaisesRegex(BuildingModelError, "overlaps the previous storey"):
            validate_building_model(plan)

    def test_each_storey_must_have_its_own_named_room_schedule(self):
        plan = self.sample()
        plan["storeys"][1]["rooms"] = []
        with self.assertRaisesRegex(BuildingModelError, "needs between 1 and"):
            validate_building_model(plan)

    def test_room_rectangles_must_not_overlap_within_a_storey(self):
        plan = self.sample()
        plan["storeys"][0]["rooms"][1]["rect"]["x_mm"] = 7000
        with self.assertRaisesRegex(BuildingModelError, "overlap"):
            validate_building_model(plan)

    def test_multi_storey_building_needs_a_dimensioned_vertical_route(self):
        plan = self.sample()
        plan["vertical_circulation"] = {}
        with self.assertRaisesRegex(BuildingModelError, "requires stairs"):
            validate_building_model(plan)

    def test_vertical_circulation_must_not_overlap_rooms(self):
        plan = self.sample()
        plan["vertical_circulation"]["shaft_rect"] = {
            "x_mm": 1000, "y_mm": 1000, "width_mm": 2500, "depth_mm": 2500
        }
        with self.assertRaisesRegex(BuildingModelError, "shaft overlaps"):
            validate_building_model(plan)

    def test_windows_and_doors_must_fit_on_the_named_room_wall(self):
        plan = self.sample()
        plan["storeys"][0]["openings"][0]["offset_mm"] = 7500
        with self.assertRaisesRegex(BuildingModelError, "does not fit"):
            validate_building_model(plan)

    def test_mep_route_disciplines_and_geometry_are_validated(self):
        plan = self.sample()
        plan["mep_routes"][1]["discipline"] = "electrical"
        with self.assertRaisesRegex(BuildingModelError, "not compatible"):
            validate_building_model(plan)
        plan = self.sample()
        plan["mep_routes"][0]["points_mm"][1][0] = 19000
        with self.assertRaisesRegex(BuildingModelError, "leaves the selected floor"):
            validate_building_model(plan)

    def test_room_area_schedule_uses_square_metres_and_not_mm_squared(self):
        metrics = building_metrics(self.sample())
        self.assertEqual(metrics["room_area_schedule_m2"]["Ground Floor"]["Grand Living Room"], 48.0)
        self.assertEqual(metrics["room_area_schedule_m2"]["First Floor"]["Master Suite"], 42.0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
