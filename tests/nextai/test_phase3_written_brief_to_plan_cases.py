"""Acceptance tests for non-templated written-brief-to-plan model evaluation."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OPERATOR = ROOT / "training" / "nextai" / "operator_phase3"
UNIVERSAL = ROOT / "adapters" / "universal-host"
sys.path.insert(0, str(OPERATOR))
sys.path.insert(0, str(UNIVERSAL))

from evaluate_written_brief_to_plan import make_cases
from design_intake import _compare_rooms_to_schedule, next_required_question


class WrittenBriefCaseTests(unittest.TestCase):
    def test_twenty_cases_supply_requirements_but_no_room_or_stair_geometry(self):
        cases = make_cases()
        self.assertEqual(len(cases), 20)
        self.assertEqual(sum(item["expected_storeys"] == 1 for item in cases), 10)
        self.assertEqual(sum(item["expected_storeys"] == 2 for item in cases), 10)
        for case in cases:
            prompt = case["user_request"].casefold()
            self.assertIn("floor_layout_mode=room_by_room", prompt)
            self.assertNotIn("grid_room_allocations", prompt)
            self.assertNotIn("grid_definition", prompt)
            self.assertNotIn("stairwell_rect", prompt)
            self.assertNotIn("central 5 m x 5 m", prompt)
            self.assertNotIn("room-grid assignments", prompt)
            self.assertIn("target_area_m2", prompt)
            self.assertEqual(
                sum(case["expected_room_counts_by_level"].values()),
                case["expected_rooms"],
            )
            self.assertEqual(
                set(case["expected_openings_by_level"]),
                set(case["expected_levels"]),
            )
            for counts in case["expected_openings_by_level"].values():
                self.assertGreaterEqual(counts["doors"], 1)
                self.assertGreaterEqual(counts["windows"], 1)

    def test_duplex_acceptance_inputs_vary_stair_preference_and_location(self):
        duplexes = [case for case in make_cases() if case["expected_storeys"] == 2]
        self.assertIn("stair_type:half_turn", duplexes[0]["user_request"])
        self.assertIn("stair_type:dog_leg", duplexes[1]["user_request"])
        locations = {
            next(
                text.split("stair_location:", 1)[1].split(",", 1)[0]
                for text in [case["user_request"]]
                if "stair_location:" in text
            )
            for case in duplexes
        }
        self.assertGreaterEqual(len(locations), 4)

    def test_live_operator_prompt_does_not_force_grids_in_room_by_room_mode(self):
        source = (
            ROOT / "adapters" / "nextcad-ai" / "NextAI" / "next_ai" / "ui.py"
        ).read_text(encoding="utf-8")
        self.assertIn("grid_layout_requested", source)
        self.assertIn("The user selected room_by_room layout", source)
        self.assertIn("Generate each room's own non-overlapping rectangle directly", source)
        self.assertIn("update its direct rect in the affected level", source)
        self.assertNotIn("and brief_updates.level_grid_layouts as ", source)
        self.assertNotIn(
            "When moving/swapping a room box, return only the changed grid_room_allocations",
            source,
        )

    def test_multi_storey_room_by_room_intake_does_not_require_grid_allocations(self):
        ground = [
            {"id": "ground_entrance", "name": "Entrance Hall", "space_type": "hall",
             "target_area_m2": 9.0},
            {"id": "ground_living", "name": "Living Room", "space_type": "living",
             "target_area_m2": 24.0},
        ]
        first = [
            {"id": "first_bedroom", "name": "First Floor Bedroom", "space_type": "bedroom",
             "target_area_m2": 16.0},
            {"id": "stair_hall", "name": "Stair Hall", "space_type": "stair_hall",
             "target_area_m2": 10.0},
        ]
        brief = {
            "building_type": "residential",
            "building_form": "detached duplex",
            "storeys": 2,
            "space_program_mode": "custom",
            "room_program": ground + first,
            "scale_mode": "scaled",
            "plot_dimensions_mm": {"width_mm": 22000, "depth_mm": 18000},
            "site_dimensions_mm": {"width_mm": 22000, "depth_mm": 18000},
            "floor_layout_mode": "room_by_room",
            "floor_to_floor_height_mm": 3600,
            "vertical_circulation": {
                "stairs": True, "elevator": False, "stair_type": "dog_leg",
                "stair_location": "central", "stair_preference": "dog_leg",
                "stair_width_mm": 1000,
            },
            "level_vertical_dimensions": [
                {"level_id": "ground", "floor_to_floor_height_mm": 3600,
                 "clear_ceiling_height_mm": 3000, "slab_thickness_mm": 200,
                 "ceiling_service_zone_mm": 400},
                {"level_id": "first", "floor_to_floor_height_mm": 3300,
                 "clear_ceiling_height_mm": 2800, "slab_thickness_mm": 200,
                 "ceiling_service_zone_mm": 300},
            ],
            "level_floor_plates": [
                {"level_id": "ground", "x_mm": 1000, "y_mm": 1000,
                 "width_mm": 18000, "depth_mm": 14000},
                {"level_id": "first", "x_mm": 3500, "y_mm": 3000,
                 "width_mm": 13000, "depth_mm": 10000},
            ],
            "level_room_programs": [
                {"level_id": "ground", "spaces": ground},
                {"level_id": "first", "spaces": first},
            ],
            "upper_floor_strategy": "independent_setback_with_different_room_program",
            "upper_floor_voids_confirmed": True,
            "upper_floor_voids": [],
            "floor_to_ceiling_openings_confirmed": True,
            "floor_to_ceiling_openings": [],
            "level_opening_counts": [
                {"level_id": "ground", "door_count": 2, "window_count": 2},
                {"level_id": "first", "door_count": 2, "window_count": 1},
            ],
            "opening_placement_mode": "proposed",
            "roof_type": "hip",
            "services_requested": ["architectural_only"],
        }
        question = next_required_question(brief)
        self.assertIsNone(question, question)
        self.assertNotIn("level_grid_layouts", brief)
        self.assertNotIn("grid_room_allocations", brief)

    def test_generated_room_area_must_match_the_confirmed_area_target(self):
        expected = [{"id": "living", "name": "Living Room", "target_area_m2": 20.0}]
        good_floor = {
            "rooms": [{"id": "living", "name": "Living Room",
                       "rect": {"x_mm": 0, "y_mm": 0, "width_mm": 5000, "depth_mm": 4000}}],
        }
        bad_floor = {
            "rooms": [{"id": "living", "name": "Living Room",
                       "rect": {"x_mm": 0, "y_mm": 0, "width_mm": 4000, "depth_mm": 4000}}],
        }
        self.assertIsNone(_compare_rooms_to_schedule(good_floor, expected))
        error = _compare_rooms_to_schedule(bad_floor, expected)
        self.assertIsNotNone(error)
        self.assertIn("target 20.00 m", error)


if __name__ == "__main__":
    unittest.main()
