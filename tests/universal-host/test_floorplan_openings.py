from __future__ import annotations

import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))

from floorplan_contract import FloorPlanError, validate_floor_plan


class FloorPlanOpeningContractTests(unittest.TestCase):
    def plan(self, openings):
        return {
            "schema_version": "1.0.0",
            "units": "mm",
            "building_name": "Door and Window Acceptance",
            "building_type": "residential",
            "storey_name": "Ground Floor",
            "envelope": {"width_mm": 12000, "depth_mm": 9000},
            "wall_height_mm": 3000,
            "wall_thickness_mm": 200,
            "rooms": [
                {
                    "id": "living",
                    "name": "Living Room",
                    "rect": {
                        "x_mm": 0, "y_mm": 0,
                        "width_mm": 6000, "depth_mm": 5000,
                    },
                },
                {
                    "id": "kitchen",
                    "name": "Kitchen",
                    "rect": {
                        "x_mm": 6000, "y_mm": 0,
                        "width_mm": 4000, "depth_mm": 4000,
                    },
                },
            ],
            "openings": openings,
        }

    def test_accepts_hosted_door_and_window_with_explicit_dimensions(self):
        plan = validate_floor_plan(self.plan([
            {
                "id": "front-door",
                "kind": "door",
                "room_id": "living",
                "wall": "south",
                "offset_mm": 1200,
                "width_mm": 900,
                "height_mm": 2100,
                "sill_height_mm": 0,
            },
            {
                "id": "living-window",
                "kind": "window",
                "room_id": "living",
                "wall": "west",
                "offset_mm": 1000,
                "width_mm": 1500,
                "height_mm": 1200,
                "sill_height_mm": 900,
            },
        ]))
        self.assertEqual(len(plan["openings"]), 2)
        self.assertEqual(plan["openings"][0]["kind"], "door")
        self.assertEqual(plan["openings"][0]["height_mm"], 2100)
        self.assertEqual(plan["openings"][1]["kind"], "window")
        self.assertEqual(plan["openings"][1]["sill_height_mm"], 900)

    def test_rejects_opening_on_unknown_wall_side(self):
        with self.assertRaisesRegex(FloorPlanError, "wall must be north"):
            validate_floor_plan(self.plan([{
                "id": "bad", "kind": "door", "room_id": "living",
                "wall": "middle", "offset_mm": 0, "width_mm": 900,
                "height_mm": 2100,
            }]))

    def test_rejects_opening_for_unknown_room(self):
        with self.assertRaisesRegex(FloorPlanError, "existing room"):
            validate_floor_plan(self.plan([{
                "id": "bad", "kind": "door", "room_id": "missing",
                "wall": "south", "offset_mm": 0, "width_mm": 900,
                "height_mm": 2100,
            }]))

    def test_rejects_opening_that_overruns_its_room_wall(self):
        with self.assertRaisesRegex(FloorPlanError, "extends beyond"):
            validate_floor_plan(self.plan([{
                "id": "bad", "kind": "door", "room_id": "living",
                "wall": "south", "offset_mm": 5600, "width_mm": 900,
                "height_mm": 2100,
            }]))

    def test_rejects_overlapping_openings_on_same_room_wall(self):
        with self.assertRaisesRegex(FloorPlanError, "overlap"):
            validate_floor_plan(self.plan([
                {
                    "id": "door-a", "kind": "door", "room_id": "living",
                    "wall": "south", "offset_mm": 800, "width_mm": 1000,
                    "height_mm": 2100,
                },
                {
                    "id": "door-b", "kind": "door", "room_id": "living",
                    "wall": "south", "offset_mm": 1500, "width_mm": 1000,
                    "height_mm": 2100,
                },
            ]))

    def test_rejects_door_window_collision_described_from_opposite_sides_of_shared_wall(self):
        # Living Room east and Kitchen west are the same physical partition.
        # Room-local offsets overlap even though the room IDs differ.
        with self.assertRaisesRegex(FloorPlanError, "same physical wall"):
            validate_floor_plan(self.plan([
                {
                    "id": "living-door",
                    "kind": "door",
                    "room_id": "living",
                    "wall": "east",
                    "offset_mm": 1000,
                    "width_mm": 1000,
                    "height_mm": 2100,
                    "destination_room_id": "kitchen",
                },
                {
                    "id": "kitchen-window",
                    "kind": "window",
                    "room_id": "kitchen",
                    "wall": "west",
                    "offset_mm": 1500,
                    "width_mm": 1200,
                    "height_mm": 1200,
                    "sill_height_mm": 900,
                    "destination_room_id": "living",
                    "placement_context": "internal_glazing",
                    "explicit_user_approval": True,
                },
            ]))

    def test_requires_window_sill_height_and_explicit_opening_height(self):
        with self.assertRaisesRegex(FloorPlanError, "sill_height_mm is required"):
            validate_floor_plan(self.plan([{
                "id": "window", "kind": "window", "room_id": "living",
                "wall": "north", "offset_mm": 500, "width_mm": 1200,
                "height_mm": 1200,
            }]))
        with self.assertRaisesRegex(FloorPlanError, "height_mm"):
            validate_floor_plan(self.plan([{
                "id": "door", "kind": "door", "room_id": "living",
                "wall": "south", "offset_mm": 500, "width_mm": 900,
            }]))

    def test_rejects_opening_above_clear_wall_height_or_nonzero_door_sill(self):
        with self.assertRaisesRegex(FloorPlanError, "extends above"):
            validate_floor_plan(self.plan([{
                "id": "window", "kind": "window", "room_id": "living",
                "wall": "north", "offset_mm": 500, "width_mm": 1200,
                "height_mm": 1800, "sill_height_mm": 1500,
            }]))
        with self.assertRaisesRegex(FloorPlanError, "door sill_height_mm must be zero"):
            validate_floor_plan(self.plan([{
                "id": "door", "kind": "door", "room_id": "living",
                "wall": "south", "offset_mm": 500, "width_mm": 900,
                "height_mm": 2100, "sill_height_mm": 100,
            }]))

    def test_rejects_duplicate_opening_ids(self):
        item = {
            "id": "same", "kind": "door", "room_id": "living",
            "wall": "south", "offset_mm": 500, "width_mm": 900,
            "height_mm": 2100,
        }
        with self.assertRaisesRegex(FloorPlanError, "unique"):
            validate_floor_plan(self.plan([item, dict(item, offset_mm=2000)]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
