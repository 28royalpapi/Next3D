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
    expected_room_schedule,
    evaluate_room_area_reallocation,
    floor_area_budgets,
    intake_status,
    merge_confirmed_answers,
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

    def test_two_apartments_require_explicit_facing_and_arrangement(self):
        brief = {
            "building_type": "residential",
            "building_form": "apartment block",
            "storeys": 1,
            "space_program_mode": "guided",
            "residential_unit_count": 2,
            "residential_unit_mix": [{
                "quantity": 2,
                "bedrooms": 2,
                "bathrooms": 2,
                "separate_toilets": 0,
                "master_bedrooms": 1,
                "ensuite_bathrooms": 1,
                "ensuite_bedrooms": ["Master Bedroom 1"],
                "living_areas": 1,
                "kitchens": 1,
                "dining_preference": "none",
            }],
            "room_area_mode": "default",
            "scale_mode": "scaled",
            "plot_dimensions_mm": {"width_mm": 18000, "depth_mm": 30000},
            "site_dimensions_mm": {"width_mm": 12000, "depth_mm": 20000},
            "level_vertical_dimensions": [{
                "level_id": "ground", "floor_to_floor_height_mm": 3000,
                "clear_ceiling_height_mm": 2700, "slab_thickness_mm": 200,
                "ceiling_service_zone_mm": 100,
            }],
        }
        question = next_required_question(brief)
        self.assertEqual(question["field"], "residential_unit_arrangement")
        self.assertIn("facing the access road/front", question["question"])
        self.assertIn("rear", question["question"])

    def test_guided_apartment_intake_asks_about_dining_preference(self):
        brief = {
            "building_type": "residential",
            "building_form": "detached house",
            "storeys": 1,
            "space_program_mode": "guided",
            "residential_unit_count": 1,
            "residential_unit_mix": [{
                "quantity": 1, "bedrooms": 2, "bathrooms": 1, "separate_toilets": 0,
                "master_bedrooms": 1, "ensuite_bathrooms": 0,
                "ensuite_bedrooms": [], "living_areas": 1, "kitchens": 1,
            }],
        }
        question = next_required_question(brief)
        self.assertEqual(question["field"], "residential_unit_mix")
        self.assertIn("separate dining room", question["question"].casefold())
        self.assertIn("integrated", question["question"].casefold())
        self.assertIn("no dining", question["question"].casefold())

    def test_dining_preference_adds_integrated_or_separate_space_without_forcing_dining(self):
        base_mix = {
            "quantity": 1, "bedrooms": 2, "bathrooms": 1, "separate_toilets": 0,
            "master_bedrooms": 1, "ensuite_bathrooms": 0, "ensuite_bedrooms": [],
            "living_areas": 1, "kitchens": 1,
        }
        def schedule(preference):
            return expected_room_schedule({
                "space_program_mode": "guided", "room_area_mode": "default",
                "residential_unit_count": 1,
                "residential_unit_mix": [{**base_mix, "dining_preference": preference}],
            })
        separate = schedule("separate")
        integrated = schedule("integrated")
        none = schedule("none")
        self.assertEqual(sum(item.get("space_type") == "dining" for item in separate), 1)
        combined = next(item for item in integrated if item.get("space_type") == "living_dining")
        self.assertEqual(combined["included_uses"], ["living", "dining"])
        self.assertFalse(any(item.get("space_type") == "dining" for item in integrated))
        self.assertFalse(any("Dining" in item["name"] for item in none))

    def test_interview_asks_default_or_custom_room_area_targets(self):
        brief = {
            "building_type": "residential",
            "building_form": "detached house",
            "storeys": 1,
            "space_program_mode": "guided",
            "residential_unit_count": 1,
            "residential_unit_mix": [{
                "quantity": 1, "bedrooms": 2, "bathrooms": 1, "separate_toilets": 0,
                "master_bedrooms": 1, "ensuite_bathrooms": 0,
                "ensuite_bedrooms": [], "living_areas": 1, "kitchens": 1,
                "dining_preference": "none",
            }],
        }
        question = next_required_question(brief)
        self.assertEqual(question["field"], "room_area_mode")
        self.assertIn("default", question["question"].casefold())
        self.assertIn("custom", question["question"].casefold())

    def test_default_room_areas_are_proposals_and_are_added_to_schedule(self):
        schedule = expected_room_schedule({
            "space_program_mode": "guided",
            "room_area_mode": "default",
            "residential_unit_count": 1,
            "residential_unit_mix": [{
                "quantity": 1, "bedrooms": 2, "bathrooms": 1, "separate_toilets": 0,
                "master_bedrooms": 1, "ensuite_bathrooms": 0,
                "ensuite_bedrooms": [], "living_areas": 1, "kitchens": 1,
                "dining_preference": "none",
            }],
        })
        master = next(item for item in schedule if "Master Bedroom" in item["name"])
        bedroom = next(item for item in schedule if item["name"].endswith("Bedroom 2"))
        living = next(item for item in schedule if "Sitting Room" in item["name"])
        kitchen = next(item for item in schedule if "Kitchen" in item["name"])
        self.assertEqual(master["target_area_m2"], 20.0)
        self.assertEqual(bedroom["target_area_m2"], 14.0)
        self.assertEqual(living["target_area_m2"], 26.0)
        self.assertEqual(kitchen["target_area_m2"], 14.0)
        self.assertEqual(living["area_basis"], "proposed_conceptual_default_not_code_minimum")
        self.assertEqual(living["dimension_status"], "proposed_default")

    def test_custom_room_area_targets_are_applied_by_room_name_or_id(self):
        schedule = expected_room_schedule({
            "space_program_mode": "custom",
            "room_area_mode": "custom",
            "room_program": [
                {"id": "living", "name": "Living Room"},
                {"id": "kitchen", "name": "Kitchen"},
            ],
            "room_area_targets_m2": {"living": 32, "Kitchen": 18},
        })
        self.assertEqual([item["target_area_m2"] for item in schedule], [32.0, 18.0])

    def test_named_ensuite_is_attached_to_the_selected_bedroom(self):
        brief = {
            "space_program_mode": "guided",
            "residential_unit_count": 1,
            "residential_unit_mix": [{
                "quantity": 1,
                "bedrooms": 3,
                "bathrooms": 2,
                "separate_toilets": 1,
                "master_bedrooms": 1,
                "ensuite_bathrooms": 2,
                "ensuite_bedrooms": ["Master Bedroom 1", "Bedroom 2"],
                "living_areas": 1,
                "kitchens": 1,
            }],
        }
        schedule = expected_room_schedule(brief)
        ensuites = [item for item in schedule if item.get("space_type") == "ensuite"]
        self.assertEqual(len(ensuites), 2)
        self.assertEqual(
            {item["attached_to"] for item in ensuites},
            {"unit-1-master-bedroom-1", "unit-1-bedroom-2"},
        )

    def test_room_area_budget_reports_residual_and_never_expands_rooms(self):
        brief = {
            "storeys": 1,
            "space_program_mode": "custom",
            "site_dimensions_mm": {"width_mm": 10000, "depth_mm": 10000},
            "room_program": [
                {"id": "living", "name": "Living Room", "target_area_m2": 25},
                {"id": "master", "name": "Master Bedroom", "target_area_m2": 20},
                {"id": "kitchen", "name": "Kitchen", "target_area_m2": 15},
            ],
        }
        budgets = floor_area_budgets(brief)
        self.assertEqual(len(budgets), 1)
        self.assertAlmostEqual(budgets[0]["gross_floor_plate_area_m2"], 100.0)
        self.assertAlmostEqual(budgets[0]["target_room_area_m2"], 60.0)
        self.assertAlmostEqual(budgets[0]["remaining_area_m2"], 40.0)
        self.assertEqual(budgets[0]["status"], "user_decision_required")
        self.assertFalse(budgets[0]["automatic_room_expansion"])
        self.assertIn("a lift shaft if the user wants a lift", budgets[0]["suggestions"])

    def test_each_storey_gets_an_independent_area_balance(self):
        brief = {
            "storeys": 2,
            "level_floor_plates": [
                {"level_id": "ground", "x_mm": 0, "y_mm": 0, "width_mm": 12000, "depth_mm": 10000},
                {"level_id": "first", "x_mm": 1000, "y_mm": 1000, "width_mm": 10000, "depth_mm": 8000},
            ],
            "level_room_programs": [
                {"level_id": "ground", "spaces": [
                    {"id": "living", "name": "Living", "target_area_m2": 70},
                    {"id": "kitchen", "name": "Kitchen", "target_area_m2": 30},
                ]},
                {"level_id": "first", "spaces": [
                    {"id": "lounge", "name": "Family Lounge", "target_area_m2": 35},
                    {"id": "bedroom", "name": "Bedroom", "target_area_m2": 25},
                ]},
            ],
        }
        budgets = floor_area_budgets(brief)
        self.assertEqual([item["level_id"] for item in budgets], ["ground", "first"])
        self.assertAlmostEqual(budgets[0]["gross_floor_plate_area_m2"], 120.0)
        self.assertAlmostEqual(budgets[0]["remaining_area_m2"], 20.0)
        self.assertAlmostEqual(budgets[1]["gross_floor_plate_area_m2"], 80.0)
        self.assertAlmostEqual(budgets[1]["remaining_area_m2"], 20.0)
        self.assertTrue(all(item["automatic_room_expansion"] is False for item in budgets))


    def test_measured_wall_structure_stair_service_and_circulation_reserves_reduce_net_room_budget(self):
        brief = {
            "storeys": 1,
            "space_program_mode": "custom",
            "building_floor_plate": {
                "width_mm": 10000,
                "depth_mm": 10000,
                "area_reserves_m2": {
                    "walls_and_partitions": 12,
                    "structure": 4,
                    "stairs_and_lift": 10,
                    "services_and_shafts": 4,
                    "circulation": 10,
                },
            },
            "room_program": [
                {"id": "living", "name": "Living Room", "target_area_m2": 25},
                {"id": "kitchen", "name": "Kitchen", "target_area_m2": 15},
                {"id": "bath", "name": "Bathroom", "target_area_m2": 10},
            ],
        }
        budget = floor_area_budgets(brief)[0]
        self.assertAlmostEqual(budget["gross_floor_plate_area_m2"], 100.0)
        self.assertAlmostEqual(budget["reserved_area_total_m2"], 40.0)
        self.assertAlmostEqual(budget["allocable_floor_area_m2"], 60.0)
        self.assertAlmostEqual(budget["target_room_area_m2"], 50.0)
        self.assertAlmostEqual(budget["remaining_area_m2"], 10.0)

    def test_user_proposed_room_increases_use_surplus_exactly_and_detect_overrun(self):
        budget = {
            "level_id": "ground",
            "remaining_area_m2": 10.0,
        }
        within = evaluate_room_area_reallocation(budget, {
            "living": 4.0, "kitchen": 3.0, "bath": 3.0,
        })
        self.assertEqual(within["status"], "within_area_budget")
        self.assertAlmostEqual(within["remaining_area_after_changes_m2"], 0.0)
        self.assertFalse(within["automatic_room_expansion"])
        self.assertTrue(within["requires_user_approval"])

        over = evaluate_room_area_reallocation(budget, {
            "living": 6.0, "kitchen": 4.0, "bath": 2.0,
        })
        self.assertEqual(over["status"], "exceeds_available_area")
        self.assertAlmostEqual(over["area_deficit_m2"], 2.0)

    def test_intake_status_returns_area_reallocation_calculation_for_the_selected_level(self):
        brief = {
            "storeys": 1,
            "space_program_mode": "custom",
            "site_dimensions_mm": {"width_mm": 10000, "depth_mm": 10000},
            "area_reserves_m2": {"walls": 10, "stairs_and_circulation": 20},
            "room_program": [
                {"id": "living", "name": "Living", "target_area_m2": 35},
                {"id": "kitchen", "name": "Kitchen", "target_area_m2": 15},
                {"id": "bath", "name": "Bathroom", "target_area_m2": 10},
            ],
            "area_reallocation_proposals": [{
                "level_id": "ground",
                "room_area_adjustments_m2": {"living": 8, "kitchen": 2},
            }],
        }
        status = intake_status(brief)
        self.assertAlmostEqual(status["floor_area_budgets"][0]["remaining_area_m2"], 10.0)
        self.assertEqual(status["area_reallocation_checks"][0]["status"], "within_area_budget")
        self.assertAlmostEqual(status["area_reallocation_checks"][0]["remaining_area_after_changes_m2"], 0.0)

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

    def test_partial_room_rename_preserves_untouched_rooms_and_grid_allocations(self):
        current = {
            "room_program": [
                {"id": "living", "name": "Living Room", "target_area_m2": 20.0},
                {"id": "kitchen", "name": "Kitchen", "target_area_m2": 12.0},
                {"id": "bedroom", "name": "Bedroom", "target_area_m2": 14.0},
            ],
            "grid_room_allocations": [
                {"room_id": "living", "x_start": "A", "x_end": "B", "y_start": "1", "y_end": "2"},
                {"room_id": "kitchen", "x_start": "B", "x_end": "C", "y_start": "1", "y_end": "2"},
                {"room_id": "bedroom", "x_start": "A", "x_end": "B", "y_start": "2", "y_end": "3"},
            ],
        }
        merged = merge_confirmed_answers(current, {
            "room_program": [{"id": "bedroom", "name": "Master Bedroom"}],
        })
        self.assertEqual(len(merged["room_program"]), 3)
        self.assertEqual(
            {item["id"]: item["name"] for item in merged["room_program"]}["bedroom"],
            "Master Bedroom",
        )
        self.assertEqual(
            next(item for item in merged["room_program"] if item["id"] == "bedroom")["target_area_m2"],
            14.0,
        )
        self.assertEqual(len(merged["grid_room_allocations"]), 3)

    def test_partial_room_move_preserves_other_allocations_and_updates_one_box(self):
        current = {
            "grid_room_allocations": [
                {"room_id": "living", "x_start": "A", "x_end": "B", "y_start": "1", "y_end": "2"},
                {"room_id": "kitchen", "x_start": "B", "x_end": "C", "y_start": "1", "y_end": "2"},
            ],
        }
        merged = merge_confirmed_answers(current, {
            "grid_room_allocations": [
                {"room_id": "kitchen", "x_start": "B", "x_end": "C", "y_start": "2", "y_end": "3"},
            ],
        })
        self.assertEqual(len(merged["grid_room_allocations"]), 2)
        kitchen = next(item for item in merged["grid_room_allocations"] if item["room_id"] == "kitchen")
        living = next(item for item in merged["grid_room_allocations"] if item["room_id"] == "living")
        self.assertEqual(kitchen["y_start"], "2")
        self.assertEqual(living["y_start"], "1")

    def test_partial_upper_floor_room_and_grid_edit_preserves_other_level_content(self):
        current = {
            "level_room_programs": [
                {"level_id": "ground", "spaces": [
                    {"id": "living", "name": "Living Room"},
                    {"id": "kitchen", "name": "Kitchen"},
                ]},
                {"level_id": "first", "spaces": [
                    {"id": "master", "name": "Master Bedroom"},
                    {"id": "study", "name": "Study"},
                ]},
            ],
            "level_grid_layouts": [
                {"level_id": "ground", "grid_definition": {
                    "x_axes": [{"id": "A", "coordinate_mm": 0}, {"id": "B", "coordinate_mm": 5000}],
                    "y_axes": [{"id": "1", "coordinate_mm": 0}, {"id": "2", "coordinate_mm": 5000}],
                }, "grid_room_allocations": [
                    {"room_id": "living", "x_start": "A", "x_end": "B", "y_start": "1", "y_end": "2"},
                    {"room_id": "kitchen", "x_start": "A", "x_end": "B", "y_start": "1", "y_end": "2"},
                ]},
                {"level_id": "first", "grid_definition": {
                    "x_axes": [{"id": "A", "coordinate_mm": 0}, {"id": "B", "coordinate_mm": 4000}],
                    "y_axes": [{"id": "1", "coordinate_mm": 0}, {"id": "2", "coordinate_mm": 4000}],
                }, "grid_room_allocations": [
                    {"room_id": "master", "x_start": "A", "x_end": "B", "y_start": "1", "y_end": "2"},
                    {"room_id": "study", "x_start": "A", "x_end": "B", "y_start": "1", "y_end": "2"},
                ]},
            ],
        }
        merged = merge_confirmed_answers(current, {
            "level_room_programs": [
                {"level_id": "first", "spaces": [{"id": "master", "name": "Primary Suite"}]}
            ],
            "level_grid_layouts": [
                {"level_id": "first", "grid_definition": {
                    "x_axes": [{"id": "B", "coordinate_mm": 3500}],
                }, "grid_room_allocations": [
                    {"room_id": "master", "x_start": "A", "x_end": "B", "y_start": "1", "y_end": "2"}
                ]},
            ],
        })
        self.assertEqual(len(merged["level_room_programs"]), 2)
        self.assertEqual(len(merged["level_room_programs"][0]["spaces"]), 2)
        first = next(item for item in merged["level_room_programs"] if item["level_id"] == "first")
        self.assertEqual(len(first["spaces"]), 2)
        self.assertEqual(first["spaces"][0]["name"], "Primary Suite")
        self.assertEqual(len(merged["level_grid_layouts"]), 2)
        first_grid = next(item for item in merged["level_grid_layouts"] if item["level_id"] == "first")
        self.assertEqual(len(first_grid["grid_definition"]["x_axes"]), 2)
        self.assertEqual(len(first_grid["grid_room_allocations"]), 2)
        ground = next(item for item in merged["level_grid_layouts"] if item["level_id"] == "ground")
        self.assertEqual(len(ground["grid_room_allocations"]), 2)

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
            "storeys": 2,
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
