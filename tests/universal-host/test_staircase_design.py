from __future__ import annotations

import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))

from staircase_design import generate_staircase_options, StaircaseDesignError


class StaircaseDesignTests(unittest.TestCase):
    def test_generates_five_named_stair_arrangements(self):
        result = generate_staircase_options(3000, clear_width_mm=1000)
        self.assertEqual(
            [item["id"] for item in result["options"]],
            ["straight", "l", "dog_leg", "half_turn", "spiral"],
        )
        footprints = {
            (item["footprint_mm"]["width_mm"], item["footprint_mm"]["depth_mm"])
            for item in result["options"]
        }
        self.assertEqual(len(footprints), 5)
        self.assertTrue(all(item["requires_project_code_review"] for item in result["options"]))
        self.assertTrue(all(item["dimension_status"] == "proposed" for item in result["options"]))

    def test_nigerian_dog_leg_and_open_well_half_turn_are_distinct(self):
        result = generate_staircase_options(3000, clear_width_mm=1000)
        options = {item["id"]: item for item in result["options"]}
        dog_leg = options["dog_leg"]
        half_turn = options["half_turn"]
        self.assertEqual(dog_leg["flight_count"], 2)
        self.assertEqual(half_turn["flight_count"], 2)
        self.assertEqual(dog_leg["central_gap_type"], "narrow_newel_or_well_gap")
        self.assertEqual(half_turn["central_gap_type"], "open_well")
        self.assertLess(dog_leg["footprint_mm"]["width_mm"], half_turn["footprint_mm"]["width_mm"])
        self.assertEqual(dog_leg["central_gap_mm"], 150)
        self.assertEqual(half_turn["central_gap_mm"], 600)

    def test_riser_count_and_actual_riser_height_reconcile_to_storey_height(self):
        result = generate_staircase_options(3150, target_riser_height_mm=175)
        for option in result["options"]:
            self.assertAlmostEqual(
                option["riser_count"] * option["riser_height_mm"], 3150, delta=0.1
            )

    def test_user_can_request_only_dog_leg_and_half_turn(self):
        result = generate_staircase_options(3000, include_types=["dog_leg", "half_turn"])
        self.assertEqual([item["id"] for item in result["options"]], ["dog_leg", "half_turn"])

    def test_legacy_u_shape_maps_to_half_turn(self):
        result = generate_staircase_options(3000, include_types=["u"])
        self.assertEqual([item["id"] for item in result["options"]], ["half_turn"])

    def test_rejects_unsupported_stair_types_and_invalid_dimensions(self):
        with self.assertRaises(StaircaseDesignError):
            generate_staircase_options(3000, include_types=["escalator"])
        with self.assertRaises(StaircaseDesignError):
            generate_staircase_options(3000, clear_width_mm=100)
        with self.assertRaises(StaircaseDesignError):
            generate_staircase_options(3000, half_turn_open_well_mm=100)


if __name__ == "__main__":
    unittest.main(verbosity=2)
