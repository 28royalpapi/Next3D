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

    def test_independent_upper_floor_uses_new_rooms_and_can_have_a_setback(self):
        result = create_upper_floor_seed(
            self.ground_plan(),
            ground_floor_approved=True,
            upper_floor_id="first-independent",
            upper_floor_name="First Floor",
            strategy="independent_layout",
            upper_floor_envelope={"width_mm": 12000, "depth_mm": 14000},
            add_rooms=[
                {
                    "id": "upper_lounge", "name": "Upper Family Lounge",
                    "rect": {"x_mm": 0, "y_mm": 5000, "width_mm": 5000, "depth_mm": 4000},
                },
                {
                    "id": "upper_master", "name": "Upper Master Bedroom",
                    "rect": {"x_mm": 5000, "y_mm": 5000, "width_mm": 4000, "depth_mm": 4000},
                },
            ],
        )
        self.assertEqual(result["envelope"], {"width_mm": 12000.0, "depth_mm": 14000.0})
        self.assertEqual([room["id"] for room in result["rooms"]], ["upper_lounge", "upper_master"])
        self.assertEqual(result["circulation"]["source_room_id"], "staircase")
        self.assertEqual(result["derived_from"]["strategy"], "independent_layout")
        self.assertFalse(result["derived_from"]["room_geometry_copied"])
        self.assertEqual(result["storey_id"], "first-independent")
        self.assertTrue(result["approval_required"])

    def test_shifted_derived_upper_plate_translates_copied_rooms_to_local_origin(self):
        ground = self.ground_plan()
        ground["envelope"]["width_mm"] = 14000
        for room in ground["rooms"]:
            room["rect"]["x_mm"] += 1000
        result = create_upper_floor_seed(
            ground,
            ground_floor_approved=True,
            upper_floor_id="first-shifted-derived",
            strategy="duplicate_ground_floor_then_edit",
            upper_floor_floor_plate={
                "x_mm": 1000, "y_mm": 0,
                "width_mm": 13000, "depth_mm": 18000,
            },
        )
        living = next(room for room in result["rooms"] if room["id"] == "living")
        self.assertEqual(living["rect"]["x_mm"], 0)
        self.assertEqual(result["circulation"]["footprint"]["x_mm"], 8000)
        self.assertEqual(result["floor_plate"]["x_mm"], 1000)

    def test_upper_floor_supports_double_height_open_to_below_voids(self):
        result = create_upper_floor_seed(
            self.ground_plan(),
            ground_floor_approved=True,
            upper_floor_id="first-open-void",
            strategy="independent_layout",
            upper_floor_envelope={"width_mm": 12000, "depth_mm": 14000},
            add_rooms=[{
                "id": "upper_master", "name": "Upper Master Bedroom",
                "rect": {"x_mm": 5000, "y_mm": 6000, "width_mm": 4000, "depth_mm": 4000},
            }],
            upper_floor_voids=[{
                "id": "living-void",
                "name": "Double-height Living Room Open to Below",
                "rect": {"x_mm": 0, "y_mm": 0, "width_mm": 5000, "depth_mm": 5000},
            }],
        )
        self.assertEqual(len(result["voids"]), 1)
        self.assertEqual(result["voids"][0]["kind"], "open_to_below")
        self.assertEqual(result["voids"][0]["dimension_status"], "proposed")
        self.assertEqual(result["voids"][0]["rect"]["width_mm"], 5000)
        self.assertTrue(result["circulation"]["slab_opening_required"])

    def test_upper_floor_void_cannot_overlap_room_or_stair_opening(self):
        args = {
            "ground_floor": self.ground_plan(),
            "ground_floor_approved": True,
            "upper_floor_id": "first-void",
            "strategy": "independent_layout",
            "add_rooms": [{
                "id": "upper_room", "name": "Upper Room",
                "rect": {"x_mm": 0, "y_mm": 6000, "width_mm": 4000, "depth_mm": 4000},
            }],
        }
        with self.assertRaisesRegex(MultiStoreyWorkflowError, "overlaps room"):
            create_upper_floor_seed(
                **args,
                upper_floor_voids=[{
                    "id": "bad-room-void",
                    "rect": {"x_mm": 0, "y_mm": 6000, "width_mm": 5000, "depth_mm": 4000},
                }],
            )
        with self.assertRaisesRegex(MultiStoreyWorkflowError, "overlaps the staircase opening"):
            create_upper_floor_seed(
                **{**args, "upper_floor_id": "first-stair-void"},
                upper_floor_voids=[{
                    "id": "bad-stair-void",
                    "rect": {"x_mm": 9000, "y_mm": 0, "width_mm": 3000, "depth_mm": 5000},
                }],
            )

    def test_independent_upper_floor_requires_its_own_room_schedule(self):
        with self.assertRaisesRegex(MultiStoreyWorkflowError, "new upper-floor room schedule"):
            create_upper_floor_seed(
                self.ground_plan(),
                ground_floor_approved=True,
                upper_floor_id="first",
                strategy="independent_layout",
            )

    def test_upper_floor_setback_cannot_cut_through_the_stair_opening(self):
        with self.assertRaisesRegex(MultiStoreyWorkflowError, "contain the aligned staircase"):
            create_upper_floor_seed(
                self.ground_plan(),
                ground_floor_approved=True,
                upper_floor_id="first",
                strategy="independent_layout",
                upper_floor_envelope={"width_mm": 10000, "depth_mm": 18000},
                add_rooms=[{
                    "id": "upper_room", "name": "Upper Room",
                    "rect": {"x_mm": 0, "y_mm": 6000, "width_mm": 4000, "depth_mm": 4000},
                }],
            )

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



    def test_supports_shifted_setback_upper_floor_and_realigns_stair_in_local_coordinates(self):
        result = create_upper_floor_seed(
            self.ground_plan(),
            ground_floor_approved=True,
            upper_floor_id="first-shifted",
            upper_floor_name="First Floor",
            strategy="independent_layout",
            add_rooms=[
                {"id": "upper-lounge", "name": "Upper Lounge",
                 "rect": {"x_mm": 0, "y_mm": 5000, "width_mm": 5000, "depth_mm": 4000}},
                {"id": "upper-bedroom", "name": "Upper Bedroom",
                 "rect": {"x_mm": 5000, "y_mm": 5000, "width_mm": 3000, "depth_mm": 4000}},
            ],
            upper_floor_floor_plate={
                "x_mm": 1000, "y_mm": 0, "width_mm": 11000, "depth_mm": 15000,
            },
        )
        self.assertEqual(result["floor_plate"]["x_mm"], 1000)
        self.assertEqual(result["floor_plate"]["width_mm"], 11000)
        self.assertEqual(result["circulation"]["footprint"]["x_mm"], 8000)
        self.assertTrue(result["circulation"]["must_align_with_ground_floor"])

    def test_rejects_shifted_upper_plate_that_cannot_contain_the_stair_opening(self):
        with self.assertRaisesRegex(MultiStoreyWorkflowError, "shifted upper-floor plate"):
            create_upper_floor_seed(
                self.ground_plan(),
                ground_floor_approved=True,
                upper_floor_id="first-too-far",
                strategy="independent_layout",
                add_rooms=[{"id": "upper-room", "name": "Upper Room",
                            "rect": {"x_mm": 0, "y_mm": 0, "width_mm": 4000, "depth_mm": 4000}}],
                upper_floor_floor_plate={
                    "x_mm": 10000, "y_mm": 0, "width_mm": 8000, "depth_mm": 12000,
                },
            )

if __name__ == "__main__":
    unittest.main(verbosity=2)
