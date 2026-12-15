from __future__ import annotations

import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))

from multistorey_workflow import create_upper_floor_seed, MultiStoreyWorkflowError


class MultiStoreyWorkflowTests(unittest.TestCase):
    def ground_plan(self):
        return {
            "schema_version": "1.0.0",
            "units": "mm",
            "building_name": "Duplex Test",
            "building_type": "residential",
            "storey_name": "Ground Floor",
            "storey_id": "ground",
            "envelope": {"width_mm": 12000, "depth_mm": 18000},
            "wall_height_mm": 3000,
            "wall_thickness_mm": 200,
            "rooms": [
                {"id": "living", "name": "Living Room", "rect": {"x_mm": 0, "y_mm": 0, "width_mm": 5000, "depth_mm": 5000}},
                {"id": "kitchen", "name": "Kitchen", "rect": {"x_mm": 5000, "y_mm": 0, "width_mm": 4000, "depth_mm": 5000}},
                {"id": "staircase", "name": "U-shaped Staircase", "rect": {"x_mm": 9000, "y_mm": 0, "width_mm": 3000, "depth_mm": 5000}},
                {"id": "bedroom", "name": "Guest Bedroom", "rect": {"x_mm": 0, "y_mm": 5000, "width_mm": 5000, "depth_mm": 4000}},
                {"id": "bath", "name": "Bathroom", "rect": {"x_mm": 5000, "y_mm": 5000, "width_mm": 3000, "depth_mm": 3000}},
            ],
        }

    def test_duplicates_approved_ground_floor_and_preserves_stair_core(self):
        result = create_upper_floor_seed(
            self.ground_plan(),
            ground_floor_approved=True,
            upper_floor_id="first",
            upper_floor_name="First Floor",
            strategy="duplicate_ground_floor_then_edit",
            room_overrides={"living": {"name": "Family Lounge"}},
            remove_room_ids=["kitchen"],
            add_rooms=[{
                "id": "master", "name": "Master Bedroom",
                "rect": {"x_mm": 5000, "y_mm": 0, "width_mm": 4000, "depth_mm": 5000},
            }],
        )
        self.assertEqual(result["envelope"]["width_mm"], 12000)
        self.assertEqual(result["circulation"]["source_room_id"], "staircase")
        self.assertTrue(result["circulation"]["must_align_with_ground_floor"])
        self.assertTrue(result["circulation"]["slab_opening_required"])
        self.assertEqual(result["rooms"][0]["name"], "Family Lounge")
        self.assertEqual(result["rooms"][0]["dimension_status"], "proposed")
        self.assertTrue(result["approval_required"])

    def test_refuses_to_duplicate_unapproved_ground_floor(self):
        with self.assertRaisesRegex(MultiStoreyWorkflowError, "Approve the ground-floor"):
            create_upper_floor_seed(
                self.ground_plan(), ground_floor_approved=False, upper_floor_id="first"
            )

    def test_requires_one_explicit_staircase_zone(self):
        plan = self.ground_plan()
        plan["rooms"] = [room for room in plan["rooms"] if room["id"] != "staircase"]
        with self.assertRaisesRegex(MultiStoreyWorkflowError, "exactly one"):
            create_upper_floor_seed(
                plan, ground_floor_approved=True, upper_floor_id="first"
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
