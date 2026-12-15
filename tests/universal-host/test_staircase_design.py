from __future__ import annotations

import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))

from staircase_design import generate_staircase_options, StaircaseDesignError


class StaircaseDesignTests(unittest.TestCase):
    def test_generates_four_distinct_stair_arrangement_options(self):
        result = generate_staircase_options(3000, clear_width_mm=1000)
        self.assertEqual([item["id"] for item in result["options"]], ["straight", "l", "u", "spiral"])
        footprints = {
            (item["footprint_mm"]["width_mm"], item["footprint_mm"]["depth_mm"])
            for item in result["options"]
        }
        self.assertEqual(len(footprints), 4)
        self.assertTrue(all(item["requires_project_code_review"] for item in result["options"]))
        self.assertTrue(all(item["dimension_status"] == "proposed" for item in result["options"]))

    def test_riser_count_and_actual_riser_height_reconcile_to_storey_height(self):
        result = generate_staircase_options(3150, target_riser_height_mm=175)
        for option in result["options"]:
            self.assertAlmostEqual(
                option["riser_count"] * option["riser_height_mm"], 3150, delta=0.1
            )

    def test_user_can_request_only_selected_stair_options(self):
        result = generate_staircase_options(3000, include_types=["l", "u"])
        self.assertEqual([item["id"] for item in result["options"]], ["l", "u"])

    def test_rejects_unsupported_stair_types_and_invalid_dimensions(self):
        with self.assertRaises(StaircaseDesignError):
            generate_staircase_options(3000, include_types=["escalator"])
        with self.assertRaises(StaircaseDesignError):
            generate_staircase_options(3000, clear_width_mm=100)


if __name__ == "__main__":
    unittest.main(verbosity=2)
