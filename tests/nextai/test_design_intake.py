"""Deterministic architectural interview and grid allocation acceptance tests."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
UNIVERSAL = ROOT / "adapters" / "universal-host"
for candidate in (str(UNIVERSAL),):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

from design_intake import (
    _valid_custom_grid_allocations,
    _valid_level_grid_layouts,
    _valid_level_opening_counts,
    _valid_opening_schedule,
    explicit_storey_updates,
    next_required_question,
)
from floorplan_contract import FloorPlanError, validate_floor_plan


def grid_brief(left, right):
    return {
        "building_type": "residential",
        "building_form": "apartment block",
        "storeys": 1,
        "space_program_mode": "custom",
        "room_program": [
            {"id": "living", "name": "Living Room"},
            {"id": "kitchen", "name": "Kitchen"},
        ],
        "site_dimensions_mm": {"width_mm": 10000, "depth_mm": 6000},
        "grid_definition": {
            "x_axes": [
                {"id": "A", "coordinate_mm": 0},
                {"id": "B", "coordinate_mm": 5000},
                {"id": "C", "coordinate_mm": 10000},
            ],
            "y_axes": [
                {"id": "1", "coordinate_mm": 0},
                {"id": "2", "coordinate_mm": 6000},
            ],
        },
        "grid_room_allocations": [left, right],
    }


class ArchitecturalInterviewTests(unittest.TestCase):
    def test_two_apartments_on_ground_floor_do_not_mean_bungalow(self):
        updates = explicit_storey_updates(
            "I want two two-bedroom apartments on the ground floor",
            {"building_type": "residential", "building_form": "apartment block", "storeys": 1},
            {},
        )
        self.assertNotIn("storeys", updates)
        question = next_required_question({
            "building_type": "residential",
            "building_form": "apartment block",
            "space_program_mode": "custom",
            "room_program": [{"id": "a", "name": "Apartment A"}, {"id": "b", "name": "Apartment B"}],
        })
        self.assertEqual(question["field"], "storeys")
        self.assertIn("bungalow", question["question"].casefold())

    def test_explicit_bungalow_is_one_storey(self):
        updates = explicit_storey_updates("It should be a bungalow", {"storeys": 3}, {})
        self.assertEqual(updates["storeys"], 1)
        self.assertEqual(updates["building_form"], "bungalow")

    def test_explicit_not_bungalow_requires_a_storey_count(self):
        updates = explicit_storey_updates("It is not a bungalow", {"storeys": 1}, {})
        self.assertNotIn("storeys", updates)
        self.assertEqual(updates["building_form"], "multi-storey")

    def test_explicit_two_storeys_are_recognized(self):
        updates = explicit_storey_updates("Make it two storeys", {}, {})
        self.assertEqual(updates["storeys"], 2)

    def test_custom_grid_boxes_reject_positive_area_overlap(self):
        brief = grid_brief(
            {"room_id": "living", "x_start": "A", "x_end": "B", "y_start": "1", "y_end": "2"},
            {"room_id": "kitchen", "x_start": "A", "x_end": "C", "y_start": "1", "y_end": "2"},
        )
        self.assertFalse(_valid_custom_grid_allocations(brief))

    def test_custom_grid_boxes_allow_one_shared_partition(self):
        brief = grid_brief(
            {"room_id": "living", "x_start": "A", "x_end": "B", "y_start": "1", "y_end": "2"},
            {"room_id": "kitchen", "x_start": "B", "x_end": "C", "y_start": "1", "y_end": "2"},
        )
        self.assertTrue(_valid_custom_grid_allocations(brief))

    def test_each_storey_uses_its_own_independent_grid_and_room_boxes(self):
        brief = {
            "storeys": 2,
            "level_floor_plates": [
                {"level_id": "ground", "x_mm": 0, "y_mm": 0, "width_mm": 10000, "depth_mm": 6000},
                {"level_id": "first", "x_mm": 1000, "y_mm": 500, "width_mm": 8000, "depth_mm": 5000},
            ],
            "level_room_programs": [
                {"level_id": "ground", "spaces": [
                    {"id": "living", "name": "Living Room"},
                    {"id": "kitchen", "name": "Kitchen"},
                ]},
                {"level_id": "first", "spaces": [
                    {"id": "bedroom", "name": "Bedroom"},
                    {"id": "study", "name": "Study"},
                ]},
            ],
            "level_grid_layouts": [
                {
                    "level_id": "ground",
                    "grid_definition": {
                        "x_axes": [{"id": "A", "coordinate_mm": 0},
                                   {"id": "B", "coordinate_mm": 5000},
                                   {"id": "C", "coordinate_mm": 10000}],
                        "y_axes": [{"id": "1", "coordinate_mm": 0},
                                   {"id": "2", "coordinate_mm": 6000}],
                    },
                    "grid_room_allocations": [
                        {"room_id": "living", "x_start": "A", "x_end": "B", "y_start": "1", "y_end": "2"},
                        {"room_id": "kitchen", "x_start": "B", "x_end": "C", "y_start": "1", "y_end": "2"},
                    ],
                },
                {
                    "level_id": "first",
                    "grid_definition": {
                        "x_axes": [{"id": "A", "coordinate_mm": 0},
                                   {"id": "B", "coordinate_mm": 4000},
                                   {"id": "C", "coordinate_mm": 8000}],
                        "y_axes": [{"id": "1", "coordinate_mm": 0},
                                   {"id": "2", "coordinate_mm": 5000}],
                    },
                    "grid_room_allocations": [
                        {"room_id": "bedroom", "x_start": "A", "x_end": "B", "y_start": "1", "y_end": "2"},
                        {"room_id": "study", "x_start": "B", "x_end": "C", "y_start": "1", "y_end": "2"},
                    ],
                },
            ],
        }
        self.assertTrue(_valid_level_grid_layouts(brief))

    def test_upper_floor_grid_cannot_extend_past_its_smaller_setback_footprint(self):
        brief = {
            "storeys": 2,
            "level_floor_plates": [
                {"level_id": "ground", "x_mm": 0, "y_mm": 0, "width_mm": 10000, "depth_mm": 6000},
                {"level_id": "first", "x_mm": 1000, "y_mm": 500, "width_mm": 8000, "depth_mm": 5000},
            ],
            "level_room_programs": [
                {"level_id": "ground", "spaces": [{"id": "living", "name": "Living"}]},
                {"level_id": "first", "spaces": [{"id": "bedroom", "name": "Bedroom"}]},
            ],
            "level_grid_layouts": [
                {
                    "level_id": "ground",
                    "grid_definition": {"x_axes": [{"id": "A", "coordinate_mm": 0}, {"id": "B", "coordinate_mm": 10000}],
                                        "y_axes": [{"id": "1", "coordinate_mm": 0}, {"id": "2", "coordinate_mm": 6000}]},
                    "grid_room_allocations": [{"room_id": "living", "x_start": "A", "x_end": "B", "y_start": "1", "y_end": "2"}],
                },
                {
                    "level_id": "first",
                    "grid_definition": {"x_axes": [{"id": "A", "coordinate_mm": 0}, {"id": "B", "coordinate_mm": 10000}],
                                        "y_axes": [{"id": "1", "coordinate_mm": 0}, {"id": "2", "coordinate_mm": 5000}]},
                    "grid_room_allocations": [{"room_id": "bedroom", "x_start": "A", "x_end": "B", "y_start": "1", "y_end": "2"}],
                },
            ],
        }
        self.assertFalse(_valid_level_grid_layouts(brief))

    def test_multi_floor_openings_must_match_each_floor_not_only_total(self):
        brief = {
            "level_opening_counts": [
                {"level_id": "ground", "door_count": 2, "window_count": 0},
                {"level_id": "first", "door_count": 0, "window_count": 2},
            ],
            "level_room_programs": [
                {"level_id": "ground", "spaces": [{"id": "living", "name": "Living"}]},
                {"level_id": "first", "spaces": [{"id": "bedroom", "name": "Bedroom"}]},
            ],
            "opening_schedule": [
                {"id": "d1", "level_id": "ground", "kind": "door", "preset": "Simple door",
                 "room_id": "living", "wall": "south", "offset_mm": 0, "width_mm": 900,
                 "height_mm": 2100, "sill_height_mm": 0},
                {"id": "d2", "level_id": "ground", "kind": "door", "preset": "Glass door",
                 "room_id": "living", "wall": "south", "offset_mm": 1000, "width_mm": 900,
                 "height_mm": 2100, "sill_height_mm": 0},
                {"id": "w1", "level_id": "ground", "kind": "window", "preset": "Fixed",
                 "room_id": "living", "wall": "north", "offset_mm": 0, "width_mm": 1500,
                 "height_mm": 1200, "sill_height_mm": 900},
                {"id": "w2", "level_id": "first", "kind": "window", "preset": "Fixed",
                 "room_id": "bedroom", "wall": "north", "offset_mm": 0, "width_mm": 1500,
                 "height_mm": 1200, "sill_height_mm": 900},
            ],
        }
        self.assertTrue(_valid_level_opening_counts(brief))
        self.assertFalse(_valid_opening_schedule(brief, 2))

    def test_multi_floor_openings_accept_correct_per_level_counts(self):
        brief = {
            "level_opening_counts": [
                {"level_id": "ground", "door_count": 2, "window_count": 0},
                {"level_id": "first", "door_count": 0, "window_count": 2},
            ],
            "level_room_programs": [
                {"level_id": "ground", "spaces": [{"id": "living", "name": "Living"}]},
                {"level_id": "first", "spaces": [{"id": "bedroom", "name": "Bedroom"}]},
            ],
            "opening_schedule": [
                {"id": "d1", "level_id": "ground", "kind": "door", "preset": "Simple door",
                 "room_id": "living", "wall": "south", "offset_mm": 0, "width_mm": 900,
                 "height_mm": 2100, "sill_height_mm": 0},
                {"id": "d2", "level_id": "ground", "kind": "door", "preset": "Glass door",
                 "room_id": "living", "wall": "south", "offset_mm": 1000, "width_mm": 900,
                 "height_mm": 2100, "sill_height_mm": 0},
                {"id": "w1", "level_id": "first", "kind": "window", "preset": "Fixed",
                 "room_id": "bedroom", "wall": "north", "offset_mm": 0, "width_mm": 1500,
                 "height_mm": 1200, "sill_height_mm": 900},
                {"id": "w2", "level_id": "first", "kind": "window", "preset": "Open 1-pane",
                 "room_id": "bedroom", "wall": "north", "offset_mm": 1600, "width_mm": 1500,
                 "height_mm": 1200, "sill_height_mm": 900},
            ],
        }
        self.assertTrue(_valid_opening_schedule(brief, 2))

    def test_native_contract_preserves_door_and_window_presets(self):
        spec = {
            "schema_version": "1.0.0", "units": "mm",
            "building_name": "Preset Test", "building_type": "residential",
            "storey_name": "Ground Floor",
            "envelope": {"width_mm": 8000, "depth_mm": 6000},
            "wall_height_mm": 3000, "wall_thickness_mm": 200,
            "rooms": [{"id": "living", "name": "Living Room",
                       "rect": {"x_mm": 0, "y_mm": 0, "width_mm": 8000, "depth_mm": 6000}}],
            "openings": [
                {"id": "front-door", "kind": "door", "preset": "Glass door",
                 "room_id": "living", "wall": "south", "offset_mm": 500,
                 "width_mm": 900, "height_mm": 2100, "sill_height_mm": 0},
                {"id": "front-window", "kind": "window", "preset": "Open 1-pane",
                 "room_id": "living", "wall": "north", "offset_mm": 500,
                 "width_mm": 1200, "height_mm": 1200, "sill_height_mm": 900},
            ],
        }
        valid = validate_floor_plan(spec)
        self.assertEqual(valid["openings"][0]["preset"], "Glass door")
        self.assertEqual(valid["openings"][1]["preset"], "Open 1-pane")
        spec["openings"][0]["preset"] = "Fixed"
        with self.assertRaisesRegex(FloorPlanError, "not a supported door type"):
            validate_floor_plan(spec)


if __name__ == "__main__":
    unittest.main()
