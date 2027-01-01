from __future__ import annotations

import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))

from design_intake import intake_status, expected_room_schedule, merge_confirmed_answers, next_required_question, require_layout_approval
from floorplan_contract import FloorPlanError, plan_metrics, validate_floor_plan, validate_room_circulation, wall_segments


class DesignIntakeTests(unittest.TestCase):
    def test_asks_one_missing_question_at_a_time_in_order(self):
        brief = {}
        q = next_required_question(brief)
        self.assertEqual(q["field"], "building_type")
        brief = merge_confirmed_answers(brief, {"building_type": "residential"})
        q = next_required_question(brief)
        self.assertEqual(q["field"], "building_form")
        brief = merge_confirmed_answers(brief, {"building_form": "bungalow"})
        self.assertEqual(next_required_question(brief)["field"], "storeys")
        brief = merge_confirmed_answers(brief, {"storeys": 1})
        brief = merge_confirmed_answers(brief, {"space_program_mode": "guided"})
        self.assertEqual(next_required_question(brief)["field"], "residential_unit_count")
        brief = merge_confirmed_answers(brief, {"residential_unit_count": 1})
        self.assertEqual(next_required_question(brief)["field"], "residential_unit_mix")
        brief = merge_confirmed_answers(brief, {"residential_unit_mix": [{
            "quantity": 1, "bedrooms": 3, "master_bedrooms": 1,
            "bathrooms": 2, "ensuite_bathrooms": 1, "separate_toilets": 1,
            "ensuite_bedrooms": ["Master Bedroom 1"],
            "living_areas": 1, "kitchens": 1,
        }]})
        self.assertEqual(next_required_question(brief)["field"], "scale_mode")

    def test_scaled_plan_needs_actual_site_dimensions(self):
        brief = {
            "space_program_mode": "guided",
            "building_type": "residential",
            "building_form": "bungalow",
            "storeys": 1,
            "residential_unit_count": 1,
            "residential_unit_mix": [{
                "quantity": 1, "bedrooms": 3, "master_bedrooms": 1,
                "bathrooms": 2, "ensuite_bathrooms": 1, "separate_toilets": 1,
                "ensuite_bedrooms": ["Master Bedroom 1"],
                "living_areas": 1, "kitchens": 1,
            }],
            "scale_mode": "scaled",
        }
        self.assertEqual(next_required_question(brief)["field"], "plot_dimensions_mm")
        brief["plot_dimensions_mm"] = {"width_mm": 18000, "depth_mm": 30000}
        self.assertEqual(next_required_question(brief)["field"], "site_dimensions_mm")
        brief["site_dimensions_mm"] = {"width_mm": 12000, "depth_mm": 18000}
        self.assertEqual(next_required_question(brief)["field"], "floor_layout_mode")
        brief["floor_layout_mode"] = "room_by_room"
        self.assertEqual(next_required_question(brief)["field"], "level_vertical_dimensions")
        brief["level_vertical_dimensions"] = [
            {"level_id": "ground", "floor_to_floor_height_mm": 3000, "clear_ceiling_height_mm": 2700, "ceiling_service_zone_mm": 100, "slab_thickness_mm": 200}
        ]
        self.assertEqual(next_required_question(brief)["field"], "floor_to_ceiling_openings")
        brief["floor_to_ceiling_openings"] = []
        brief["floor_to_ceiling_openings_confirmed"] = True
        brief["door_count"] = 6
        brief["window_count"] = 8
        brief["opening_placement_mode"] = "proposed"
        self.assertEqual(next_required_question(brief)["field"], "roof_type")

    def test_confirmed_voids_and_tall_glazing_survive_later_turns(self):
        original = {"space_program_mode": "guided",
            "building_type": "residential", "storeys": 2}
        updates = {
            "upper_floor_voids": [{"id": "living-void", "rect": {
                "x_mm": 0, "y_mm": 0, "width_mm": 5000, "depth_mm": 6000}}],
            "floor_to_ceiling_openings": [{"id": "glazing-1", "storey_id": "ground",
                "wall_id": "living-east", "sill_height_mm": 0, "height_mm": 4200}],
            "upper_floor_voids_confirmed": True,
            "floor_to_ceiling_openings_confirmed": True,
            "upper_floor_floor_plate_mm": {"x_mm": 1000, "y_mm": 1000,
                "width_mm": 9000, "depth_mm": 12000},
        }
        merged = merge_confirmed_answers(original, updates)
        self.assertEqual(merged["upper_floor_voids"], updates["upper_floor_voids"])
        self.assertEqual(merged["floor_to_ceiling_openings"], updates["floor_to_ceiling_openings"])
        self.assertEqual(merged["upper_floor_floor_plate_mm"], updates["upper_floor_floor_plate_mm"])

    def test_confirmed_answers_survive_later_turns(self):
        original = {"space_program_mode": "guided",
            "building_type": "residential", "storeys": 1}
        merged = merge_confirmed_answers(original, {"room_program": [{"name": "bedroom", "count": 2}]})
        self.assertEqual(merged["building_type"], "residential")
        self.assertEqual(merged["storeys"], 1)
        self.assertEqual(len(merged["room_program"]), 1)


    def test_schematic_plan_still_requires_a_confirmed_approximate_footprint(self):
        brief = {
            "space_program_mode": "guided",
            "building_type": "residential",
            "building_form": "detached bungalow",
            "storeys": 1,
            "residential_unit_count": 1,
            "residential_unit_mix": [{
                "quantity": 1, "bedrooms": 2, "master_bedrooms": 1,
                "bathrooms": 2, "ensuite_bathrooms": 1, "separate_toilets": 1,
                "ensuite_bedrooms": ["Master Bedroom 1"],
                "living_areas": 1, "kitchens": 1,
            }],
            "scale_mode": "schematic",
            "plot_dimensions_mm": {"width_mm": 18000, "depth_mm": 30000},
        }
        self.assertEqual(next_required_question(brief)["field"], "site_dimensions_mm")
        brief["site_dimensions_mm"] = {"width_mm": 12000, "depth_mm": 18000}
        self.assertEqual(next_required_question(brief)["field"], "floor_layout_mode")
        brief["floor_layout_mode"] = "room_by_room"
        self.assertEqual(next_required_question(brief)["field"], "level_vertical_dimensions")
        brief["level_vertical_dimensions"] = [
            {"level_id": "ground", "floor_to_floor_height_mm": 3000, "clear_ceiling_height_mm": 2700, "ceiling_service_zone_mm": 100, "slab_thickness_mm": 200}
        ]
        self.assertEqual(next_required_question(brief)["field"], "floor_to_ceiling_openings")
        brief["floor_to_ceiling_openings"] = []
        brief["floor_to_ceiling_openings_confirmed"] = True
        brief["door_count"] = 6
        brief["window_count"] = 8
        brief["opening_placement_mode"] = "proposed"
        self.assertEqual(next_required_question(brief)["field"], "roof_type")

    def test_room_schedule_names_master_bedrooms_and_ensuites_separately(self):
        brief = {
            "residential_unit_count": 1,
            "residential_unit_mix": [{
                "quantity": 1, "bedrooms": 2, "master_bedrooms": 1,
                "bathrooms": 2, "ensuite_bathrooms": 1, "separate_toilets": 1,
                "ensuite_bedrooms": ["Master Bedroom 1"],
                "living_areas": 2, "kitchens": 1,
            }],
        }
        names = [item["name"] for item in expected_room_schedule(brief)]
        self.assertIn("Apartment 1 — Master Bedroom 1", names)
        self.assertIn("Apartment 1 — Bedroom 2", names)
        self.assertIn("Apartment 1 — Master Bedroom 1 En-suite", names)
        self.assertIn("Apartment 1 — Shared Bathroom 1", names)
        self.assertIn("Apartment 1 — Sitting Room 2", names)

    def test_custom_mode_uses_user_named_spaces_instead_of_bedroom_count_templates(self):
        brief = {
            "building_type": "residential",
            "building_form": "multi-storey mansion",
            "storeys": 1,
            "space_program_mode": "custom",
        }
        self.assertEqual(next_required_question(brief)["field"], "room_program")

        brief["room_program"] = [
            {"id": "entry", "name": "Entrance Foyer", "space_type": "foyer", "is_entry": True},
        ]
        self.assertEqual([row["name"] for row in expected_room_schedule(brief)], ["Entrance Foyer"])
        brief["room_program"] = [
            {"id": "entry", "name": "Entrance Foyer", "space_type": "foyer", "is_entry": True},
            {"id": "stair", "name": "Central Dog-leg Stair Core", "space_type": "stairwell"},
            {"id": "gallery", "name": "Double-height Gallery", "space_type": "void"},
        ] + [
            {"id": f"space-{index}", "name": f"Custom Space {index}", "space_type": "room"}
            for index in range(1, 101)
        ]
        schedule = expected_room_schedule(brief)
        self.assertEqual(len(schedule), 103)
        self.assertEqual(schedule[1]["name"], "Central Dog-leg Stair Core")
        self.assertFalse(any("Bedroom" in row["name"] for row in schedule))
        self.assertEqual(next_required_question(brief)["field"], "scale_mode")

    def test_custom_grid_interview_requires_one_box_for_every_named_space(self):
        brief = {
            "building_type": "residential",
            "building_form": "multi-storey mansion",
            "storeys": 1,
            "space_program_mode": "custom",
            "room_program": [
                {"id": "foyer", "name": "Entrance Foyer", "space_type": "foyer", "is_entry": True},
                {"id": "stair", "name": "Central Stair Core", "space_type": "stairwell"},
                {"id": "living", "name": "Main Living Room", "space_type": "living"},
            ],
            "scale_mode": "scaled",
            "plot_dimensions_mm": {"width_mm": 18000, "depth_mm": 12000},
            "site_dimensions_mm": {"width_mm": 12000, "depth_mm": 8000},
            "floor_layout_mode": "grid_based",
        }
        self.assertEqual(next_required_question(brief)["field"], "grid_definition")
        brief["grid_definition"] = {
            "x_axes": [
                {"id": "A", "coordinate_mm": 0},
                {"id": "B", "coordinate_mm": 4000},
                {"id": "C", "coordinate_mm": 8000},
                {"id": "D", "coordinate_mm": 12000},
            ],
            "y_axes": [
                {"id": "1", "coordinate_mm": 0},
                {"id": "2", "coordinate_mm": 4000},
                {"id": "3", "coordinate_mm": 8000},
            ],
        }
        self.assertEqual(next_required_question(brief)["field"], "grid_room_allocations")
        brief["grid_room_allocations"] = [
            {"room_name": "Entrance Foyer", "x_start": "A", "x_end": "B", "y_start": "1", "y_end": "2", "adjacent_to": ["Main Living Room"]},
            {"room_name": "Central Stair Core", "x_start": "B", "x_end": "C", "y_start": "2", "y_end": "3", "adjacent_to": ["Main Living Room"]},
        ]
        self.assertEqual(next_required_question(brief)["field"], "grid_room_allocations")
        brief["grid_room_allocations"].append(
            {"room_name": "Main Living Room", "x_start": "B", "x_end": "C", "y_start": "1", "y_end": "2", "adjacent_to": ["Entrance Foyer", "Central Stair Core"]}
        )
        self.assertEqual(next_required_question(brief)["field"], "level_vertical_dimensions")

    def test_area_only_plot_requires_explicit_shape_approval(self):
        brief = {
            "building_type": "residential",
            "building_form": "detached house",
            "storeys": 1,
            "space_program_mode": "custom",
            "room_program": [{"id": "foyer", "name": "Entrance Foyer", "space_type": "foyer", "is_entry": True}],
            "scale_mode": "scaled",
            "plot_area_m2": 450,
            "plot_aspect_ratio": 2.0,
        }
        question = next_required_question(brief)
        self.assertEqual(question["field"], "plot_area_shape_approved")
        self.assertIn("30.00 m × 15.00 m", question["question"])
        self.assertIn("not a survey", question["question"])

        approved = merge_confirmed_answers(brief, {"plot_area_shape_approved": True})
        self.assertAlmostEqual(approved["plot_dimensions_mm"]["width_mm"], 30000, places=3)
        self.assertAlmostEqual(approved["plot_dimensions_mm"]["depth_mm"], 15000, places=3)
        self.assertEqual(approved["plot_dimensions_status"], "proposed_from_area")
        self.assertEqual(next_required_question(approved)["field"], "site_dimensions_mm")

        approved["site_dimensions_mm"] = {"width_mm": 24000, "depth_mm": 12000}
        self.assertEqual(next_required_question(approved)["field"], "floor_layout_mode")

    def test_custom_room_program_rejects_duplicate_or_unnamed_spaces(self):
        base = {
            "building_type": "residential", "building_form": "mansion", "storeys": 1,
            "space_program_mode": "custom",
        }
        base["room_program"] = [{"name": "Gallery"}, {"name": "gallery"}]
        self.assertEqual(next_required_question(base)["field"], "room_program")
        base["room_program"] = [{"name": ""}]
        self.assertEqual(next_required_question(base)["field"], "room_program")

    def test_layout_requires_explicit_user_approval(self):
        with self.assertRaises(ValueError):
            require_layout_approval({})
        require_layout_approval({"layout_approved_by_user": True})

    def test_intake_status_surfaces_five_calculated_staircase_options(self):
        brief = {
            "storeys": 2,
            "vertical_circulation": {
                "stairs": True, "elevator": False, "stair_type": "u",
                "stair_location": "central", "stair_preference": "half_turn",
                "stair_width_mm": 1000,
            },
            "floor_to_floor_height_mm": 3000,
        }
        options = intake_status(brief)["staircase_options"]
        self.assertEqual([item["id"] for item in options["options"]], ["straight", "l", "dog_leg", "half_turn", "spiral"])
        option_map = {item["id"]: item for item in options["options"]}
        self.assertEqual(option_map["dog_leg"]["central_gap_type"], "narrow_newel_or_well_gap")
        self.assertEqual(option_map["half_turn"]["central_gap_type"], "open_well")
        self.assertTrue(options["selection_required"])

    def test_multistorey_interview_asks_staircase_type_location_and_dimensions(self):
        brief = {
            "space_program_mode": "guided",
            "building_type": "residential", "building_form": "duplex", "storeys": 2,
            "residential_unit_count": 1,
            "residential_unit_mix": [{
                "quantity": 1, "bedrooms": 3, "master_bedrooms": 1,
                "bathrooms": 2, "ensuite_bathrooms": 1, "separate_toilets": 0,
                "ensuite_bedrooms": ["Master Bedroom 1"],
                "living_areas": 1, "kitchens": 1,
            }],
            "scale_mode": "schematic",
            "plot_dimensions_mm": {"width_mm": 18000, "depth_mm": 30000},
            "site_dimensions_mm": {"width_mm": 12000, "depth_mm": 18000},
            "floor_layout_mode": "room_by_room",
            "vertical_circulation": {"stairs": True, "elevator": False},
        }
        self.assertEqual(next_required_question(brief)["field"], "vertical_circulation")
        brief["vertical_circulation"]["stair_type"] = "u"
        self.assertEqual(next_required_question(brief)["field"], "vertical_circulation")
        brief["vertical_circulation"]["stair_location"] = "central"
        self.assertEqual(next_required_question(brief)["field"], "vertical_circulation")
        brief["vertical_circulation"]["stair_preference"] = "half_turn"
        self.assertEqual(next_required_question(brief)["field"], "vertical_circulation")
        brief["vertical_circulation"]["stair_width_mm"] = 1000
        self.assertEqual(next_required_question(brief)["field"], "floor_to_floor_height_mm")
        brief["floor_to_floor_height_mm"] = 3000
        self.assertEqual(next_required_question(brief)["field"], "level_vertical_dimensions")
        brief["level_vertical_dimensions"] = [
            {"level_id": "ground", "floor_to_floor_height_mm": 3000, "clear_ceiling_height_mm": 2700, "ceiling_service_zone_mm": 100, "slab_thickness_mm": 200},
            {"level_id": "first", "floor_to_floor_height_mm": 3000, "clear_ceiling_height_mm": 2700, "ceiling_service_zone_mm": 100, "slab_thickness_mm": 200},
        ]
        self.assertEqual(next_required_question(brief)["field"], "level_floor_plates")
        brief["level_floor_plates"] = [
            {"level_id": "ground", "x_mm": 0, "y_mm": 0, "width_mm": 12000, "depth_mm": 18000},
            {"level_id": "first", "x_mm": 1000, "y_mm": 1500, "width_mm": 10000, "depth_mm": 15000},
        ]
        self.assertEqual(next_required_question(brief)["field"], "upper_floor_strategy")

    def test_multistorey_plan_cannot_replace_the_staircase_with_only_a_lift(self):
        brief = {
            "space_program_mode": "guided",
            "building_type": "residential", "building_form": "duplex", "storeys": 2,
            "residential_unit_count": 1,
            "residential_unit_mix": [{
                "quantity": 1, "bedrooms": 3, "master_bedrooms": 1,
                "bathrooms": 2, "ensuite_bathrooms": 1, "separate_toilets": 0,
                "ensuite_bedrooms": ["Master Bedroom 1"],
                "living_areas": 1, "kitchens": 1,
            }],
            "scale_mode": "schematic",
            "plot_dimensions_mm": {"width_mm": 18000, "depth_mm": 30000},
            "site_dimensions_mm": {"width_mm": 12000, "depth_mm": 18000},
            "floor_layout_mode": "room_by_room",
            "vertical_circulation": {"stairs": False, "elevator": True},
        }
        question = next_required_question(brief)
        self.assertEqual(question["field"], "vertical_circulation")
        self.assertIn("does not replace the staircase", question["question"])

    def test_stair_preference_interview_includes_nigerian_dog_leg_and_half_turn(self):
        brief = {
            "space_program_mode": "guided",
            "building_type": "residential",
            "building_form": "duplex",
            "storeys": 2,
            "residential_unit_count": 1,
            "residential_unit_mix": [{
                "quantity": 1, "bedrooms": 3, "master_bedrooms": 1,
                "bathrooms": 2, "ensuite_bathrooms": 1, "separate_toilets": 0,
                "ensuite_bedrooms": ["Master Bedroom 1"],
                "living_areas": 1, "kitchens": 1,
            }],
            "scale_mode": "schematic",
            "plot_dimensions_mm": {"width_mm": 18000, "depth_mm": 30000},
            "site_dimensions_mm": {"width_mm": 12000, "depth_mm": 18000},
            "floor_layout_mode": "room_by_room",
            "vertical_circulation": {
                "stairs": True, "elevator": False, "stair_type": "dog_leg",
                "stair_location": "central",
            },
            "floor_to_floor_height_mm": 3000,
        }
        question = next_required_question(brief)
        self.assertEqual(question["field"], "vertical_circulation")
        self.assertIn("After comparing", question["question"])
        self.assertIn("Nigerian dog-leg", question["question"])
        self.assertIn("open-well half-turn", question["question"])

    def test_multistorey_interview_requires_upper_floor_strategy(self):
        brief = {
            "space_program_mode": "guided",
            "building_type": "residential", "building_form": "duplex", "storeys": 2,
            "residential_unit_count": 1,
            "residential_unit_mix": [{
                "quantity": 1, "bedrooms": 2, "master_bedrooms": 1,
                "bathrooms": 2, "ensuite_bathrooms": 1, "separate_toilets": 0,
                "ensuite_bedrooms": ["Master Bedroom 1"],
                "living_areas": 1, "kitchens": 1,
            }],
            "scale_mode": "schematic",
            "plot_dimensions_mm": {"width_mm": 18000, "depth_mm": 30000},
            "site_dimensions_mm": {"width_mm": 12000, "depth_mm": 18000},
            "vertical_circulation": {
                "stairs": True, "elevator": False, "stair_type": "u",
                "stair_location": "central", "stair_preference": "half_turn",
                "stair_width_mm": 1000,
            },
            "floor_to_floor_height_mm": 3000,
            "level_vertical_dimensions": [
            {"level_id": "ground", "floor_to_floor_height_mm": 3000, "clear_ceiling_height_mm": 2700, "ceiling_service_zone_mm": 100, "slab_thickness_mm": 200},
            {"level_id": "first", "floor_to_floor_height_mm": 3000, "clear_ceiling_height_mm": 2700, "ceiling_service_zone_mm": 100, "slab_thickness_mm": 200},
        ],
            "level_floor_plates": [
            {"level_id": "ground", "x_mm": 0, "y_mm": 0, "width_mm": 12000, "depth_mm": 18000},
            {"level_id": "first", "x_mm": 1000, "y_mm": 1500, "width_mm": 10000, "depth_mm": 15000},
        ],
            "floor_layout_mode": "room_by_room",

            "level_room_programs": [
                {"level_id": "ground", "spaces": [
                    {"id": "ground-living", "name": "Ground Living", "target_area_m2": 30},
                ]},
                {"level_id": "first", "spaces": [
                    {"id": "first-lounge", "name": "First Floor Lounge", "target_area_m2": 25},
                ]},
            ],
            "level_grid_layouts": [
                {"level_id": "ground",
                 "grid_definition": {
                     "x_axes": [{"id": "A", "coordinate_mm": 0}, {"id": "B", "coordinate_mm": 6000}, {"id": "C", "coordinate_mm": 12000}],
                     "y_axes": [{"id": "1", "coordinate_mm": 0}, {"id": "2", "coordinate_mm": 5000}, {"id": "3", "coordinate_mm": 18000}],
                 },
                 "grid_room_allocations": [
                     {"room_id": "ground-living", "x_start": "A", "x_end": "B", "y_start": "1", "y_end": "2"},
                 ]},
                {"level_id": "first",
                 "grid_definition": {
                     "x_axes": [{"id": "A", "coordinate_mm": 0}, {"id": "B", "coordinate_mm": 5000}, {"id": "C", "coordinate_mm": 10000}],
                     "y_axes": [{"id": "1", "coordinate_mm": 0}, {"id": "2", "coordinate_mm": 5000}, {"id": "3", "coordinate_mm": 15000}],
                 },
                 "grid_room_allocations": [
                     {"room_id": "first-lounge", "x_start": "A", "x_end": "B", "y_start": "1", "y_end": "2"},
                 ]},
            ],
        }
        self.assertEqual(next_required_question(brief)["field"], "upper_floor_strategy")
        brief["upper_floor_strategy"] = "duplicate_ground_floor_then_edit"
        brief["floor_layout_mode"] = "room_by_room"
        self.assertEqual(next_required_question(brief)["field"], "upper_floor_voids")
        brief["upper_floor_voids"] = []
        brief["upper_floor_voids_confirmed"] = True
        self.assertEqual(next_required_question(brief)["field"], "floor_to_ceiling_openings")
        brief["floor_to_ceiling_openings"] = []
        brief["floor_to_ceiling_openings_confirmed"] = True
        brief["level_opening_counts"] = [
            {"level_id": "ground", "door_count": 6, "window_count": 8},
            {"level_id": "first", "door_count": 5, "window_count": 7},
        ]
        brief["opening_placement_mode"] = "proposed"
        self.assertEqual(next_required_question(brief)["field"], "roof_type")

    def test_mep_interview_does_not_offer_structural_design(self):
        brief = {
            "space_program_mode": "guided",
            "building_type": "residential", "building_form": "bungalow", "storeys": 1,
            "residential_unit_count": 1,
            "residential_unit_mix": [{
                "quantity": 1, "bedrooms": 2, "master_bedrooms": 1,
                "bathrooms": 1, "ensuite_bathrooms": 0, "separate_toilets": 0,
                "living_areas": 1, "kitchens": 1,
            }],
            "scale_mode": "schematic",
            "plot_dimensions_mm": {"width_mm": 18000, "depth_mm": 30000},
            "site_dimensions_mm": {"width_mm": 12000, "depth_mm": 18000},
            "roof_type": "gable",
            "floor_layout_mode": "room_by_room",
            "level_vertical_dimensions": [
                {"level_id": "ground", "floor_to_floor_height_mm": 3000, "clear_ceiling_height_mm": 2700, "ceiling_service_zone_mm": 100, "slab_thickness_mm": 200}
            ],
            "floor_to_ceiling_openings": [],
            "floor_to_ceiling_openings_confirmed": True,
            "door_count": 7,
            "window_count": 8,
            "opening_placement_mode": "proposed",
        }
        q = next_required_question(brief)
        self.assertEqual(q["field"], "services_requested")
        self.assertNotIn("structural", q["question"].lower())


class FloorPlanContractTests(unittest.TestCase):
    def sample(self):
        return {
            "schema_version": "1.0.0",
            "units": "mm",
            "building_name": "Example Bungalow",
            "space_program_mode": "guided",
            "building_type": "residential",
            "storey_name": "Ground Floor",
            "envelope": {"width_mm": 12000, "depth_mm": 18000},
            "wall_height_mm": 3000,
            "wall_thickness_mm": 200,
            "rooms": [
                {"id": "living", "name": "Living Room", "rect": {"x_mm": 0, "y_mm": 0, "width_mm": 6000, "depth_mm": 5000}},
                {"id": "kitchen", "name": "Kitchen", "rect": {"x_mm": 6000, "y_mm": 0, "width_mm": 6000, "depth_mm": 5000}},
                {"id": "bed1", "name": "Bedroom 1", "rect": {"x_mm": 0, "y_mm": 5000, "width_mm": 4000, "depth_mm": 4000}},
                {"id": "bed2", "name": "Bedroom 2", "rect": {"x_mm": 4000, "y_mm": 5000, "width_mm": 4000, "depth_mm": 4000}},
                {"id": "bath", "name": "Bathroom", "rect": {"x_mm": 8000, "y_mm": 5000, "width_mm": 4000, "depth_mm": 4000}},
            ],
        }

    def test_validates_room_and_envelope_geometry(self):
        plan = validate_floor_plan(self.sample())
        self.assertEqual(len(plan["rooms"]), 5)
        metrics = plan_metrics(plan)
        self.assertEqual(metrics["room_count"], 5)
        self.assertAlmostEqual(metrics["total_room_area_m2"], 108.0)
        self.assertEqual(len(metrics["room_area_schedule"]), 5)
        self.assertTrue(all(row["area_label_text"].endswith("m²") for row in metrics["room_area_schedule"]))
        self.assertTrue(all(row["native_net_area_status"] == "pending_host_room_geometry_readback"
                            for row in metrics["room_area_schedule"]))
        self.assertAlmostEqual(plan["rooms"][0]["area_m2"], 30.0)
        self.assertEqual(plan["rooms"][0]["area_measurement_basis"], "rectangular_room_space_allocation_area")

    def test_duplicate_shared_edges_are_deduplicated(self):
        segments = wall_segments(self.sample())
        keys = {
            tuple(sorted((tuple(s["start_mm"]), tuple(s["end_mm"]))))
            for s in segments
        }
        self.assertEqual(len(keys), len(segments))
        self.assertTrue(any(s["kind"] == "exterior" for s in segments))
        self.assertTrue(any(s["kind"] == "partition" for s in segments))


    def _plan_with_ensuite(self, include_door):
        plan = self.sample()
        plan["rooms"][2]["space_type"] = "bedroom"
        plan["rooms"].append({
            "id": "ensuite-bed1",
            "name": "Bedroom 1 Ensuite",
            "space_type": "ensuite",
            "ensuite_for_room_id": "bed1",
            "rect": {"x_mm": 0, "y_mm": 9000, "width_mm": 4000, "depth_mm": 3000},
        })
        if include_door:
            plan["openings"] = [{
                "id": "bed1-ensuite-door",
                "kind": "door",
                "room_id": "ensuite-bed1",
                "wall": "south",
                "offset_mm": 1000,
                "width_mm": 900,
                "height_mm": 2100,
                "sill_height_mm": 0,
                "destination_room_id": "bed1",
            }]
        return plan

    def test_ensuite_requires_explicit_bedroom_relationship(self):
        plan = self._plan_with_ensuite(True)
        plan["rooms"][-1].pop("ensuite_for_room_id")
        with self.assertRaisesRegex(FloorPlanError, "must explicitly identify its served bedroom"):
            validate_floor_plan(plan)

    def test_ensuite_requires_real_door_to_its_linked_bedroom(self):
        with self.assertRaisesRegex(FloorPlanError, "requires a real internal door"):
            validate_floor_plan(self._plan_with_ensuite(False))
        plan = validate_floor_plan(self._plan_with_ensuite(True))
        ensuite = next(room for room in plan["rooms"] if room["id"] == "ensuite-bed1")
        self.assertEqual(ensuite["ensuite_for_room_id"], "bed1")
        self.assertEqual(plan["openings"][0]["destination_room_id"], "bed1")
        self.assertEqual(plan["openings"][0]["wall_boundary_context"], "shared_room_boundary")

    def test_ensuite_must_share_a_physical_wall_with_its_bedroom(self):
        plan = self._plan_with_ensuite(True)
        plan["rooms"][-1]["rect"]["x_mm"] = 5000
        plan["openings"][0]["wall"] = "west"
        plan["openings"][0]["destination_room_id"] = "kitchen"
        with self.assertRaisesRegex(FloorPlanError, "must share a physical wall"):
            validate_floor_plan(plan)

    def test_rejects_overlapping_rooms(self):
        plan = self.sample()
        plan["rooms"][1]["rect"]["x_mm"] = 5000
        with self.assertRaises(FloorPlanError):
            validate_floor_plan(plan)


    def _circulation_sample(self):
        plan = self.sample()
        plan["rooms"][0]["is_entry"] = True
        plan["openings"] = [
            {
                "id": "front-entry", "kind": "door", "room_id": "living",
                "wall": "south", "offset_mm": 1000, "width_mm": 900,
                "height_mm": 2100, "sill_height_mm": 0,
            },
            {
                "id": "living-kitchen", "kind": "door", "room_id": "living",
                "wall": "east", "offset_mm": 1000, "width_mm": 900,
                "height_mm": 2100, "sill_height_mm": 0,
                "destination_room_id": "kitchen", "placement_context": "internal_door",
            },
            {
                "id": "living-bedroom", "kind": "door", "room_id": "living",
                "wall": "north", "offset_mm": 1000, "width_mm": 900,
                "height_mm": 2100, "sill_height_mm": 0,
                "destination_room_id": "bed1", "placement_context": "internal_door",
            },
            {
                "id": "bedroom-link", "kind": "door", "room_id": "bed1",
                "wall": "east", "offset_mm": 1000, "width_mm": 900,
                "height_mm": 2100, "sill_height_mm": 0,
                "destination_room_id": "bed2", "placement_context": "internal_door",
            },
            {
                "id": "bathroom-link", "kind": "door", "room_id": "bed2",
                "wall": "east", "offset_mm": 1000, "width_mm": 900,
                "height_mm": 2100, "sill_height_mm": 0,
                "destination_room_id": "bath", "placement_context": "internal_door",
            },
        ]
        return plan

    def test_circulation_requires_an_exterior_entry_and_reaches_every_room(self):
        clean = validate_floor_plan(self._circulation_sample())
        report = validate_room_circulation(clean)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["reachable_room_count"], 5)
        self.assertEqual(report["internal_door_edge_count"], 4)
        self.assertEqual(report["exterior_entry_door_ids"], ["front-entry"])

    def test_circulation_rejects_a_disconnected_room(self):
        plan = self._circulation_sample()
        plan["openings"] = [
            opening for opening in plan["openings"]
            if opening["id"] != "bathroom-link"
        ]
        clean = validate_floor_plan(plan)
        with self.assertRaisesRegex(FloorPlanError, "not reachable.*Bathroom"):
            validate_room_circulation(clean)

    def test_circulation_requires_exactly_one_entry_room(self):
        plan = self._circulation_sample()
        plan["rooms"][0]["is_entry"] = False
        clean = validate_floor_plan(plan)
        with self.assertRaisesRegex(FloorPlanError, "exactly one is_entry"):
            validate_room_circulation(clean)

        plan["rooms"][0]["is_entry"] = True
        plan["rooms"][1]["is_entry"] = True
        clean = validate_floor_plan(plan)
        with self.assertRaisesRegex(FloorPlanError, "exactly one is_entry"):
            validate_room_circulation(clean)

    def test_upper_floor_circulation_can_start_at_a_connected_stair_hall(self):
        plan = self._circulation_sample()
        plan["rooms"][0]["name"] = "Stair Hall"
        plan["rooms"][0]["is_entry"] = True
        plan["openings"] = [
            opening for opening in plan["openings"]
            if opening["id"] != "front-entry"
        ]
        clean = validate_floor_plan(plan)
        report = validate_room_circulation(
            clean,
            require_exterior_entry=False,
            entry_room_must_contain="stair",
        )
        self.assertEqual(report["entry_room_id"], "living")
        self.assertFalse(report["requires_exterior_entry"])
        self.assertEqual(report["reachable_room_count"], 5)

    def test_grid_line_references_resolve_to_room_rectangles(self):
        plan = {
            "schema_version": "1.0.0",
            "units": "mm",
            "building_name": "Grid Allocated House",
            "space_program_mode": "guided",
            "building_type": "residential",
            "storey_name": "Ground Floor",
            "envelope": {"width_mm": 8000, "depth_mm": 10000},
            "wall_height_mm": 3000,
            "wall_thickness_mm": 200,
            "grid": {
                "x_axes": [
                    {"id": "A", "coordinate_mm": 0},
                    {"id": "B", "coordinate_mm": 4000},
                    {"id": "C", "coordinate_mm": 8000},
                ],
                "y_axes": [
                    {"id": "1", "coordinate_mm": 0},
                    {"id": "2", "coordinate_mm": 5000},
                    {"id": "3", "coordinate_mm": 10000},
                ],
            },
            "rooms": [
                {"id": "living", "name": "Living Room",
                 "grid_ref": {"x_start": "A", "x_end": "B", "y_start": "1", "y_end": "2"}},
                {"id": "bedroom", "name": "Bedroom 1",
                 "grid_ref": {"x_start": "B", "x_end": "C", "y_start": "2", "y_end": "3"}},
            ],
        }
        parsed = validate_floor_plan(plan)
        self.assertEqual(parsed["rooms"][0]["rect"], {
            "x_mm": 0.0, "y_mm": 0.0, "width_mm": 4000.0, "depth_mm": 5000.0,
        })
        self.assertEqual(parsed["rooms"][1]["rect"], {
            "x_mm": 4000.0, "y_mm": 5000.0, "width_mm": 4000.0, "depth_mm": 5000.0,
        })
        self.assertEqual(parsed["rooms"][0]["grid_ref"]["x_start"], "A")

    def test_rejects_grid_references_with_unknown_or_reversed_axes(self):
        plan = {
            "schema_version": "1.0.0", "units": "mm",
            "envelope": {"width_mm": 8000, "depth_mm": 10000},
            "wall_height_mm": 3000, "wall_thickness_mm": 200,
            "grid": {
                "x_axes": [{"id": "A", "coordinate_mm": 0}, {"id": "B", "coordinate_mm": 8000}],
                "y_axes": [{"id": "1", "coordinate_mm": 0}, {"id": "2", "coordinate_mm": 10000}],
            },
            "rooms": [{"id": "r", "name": "Room",
                       "grid_ref": {"x_start": "B", "x_end": "A", "y_start": "1", "y_end": "2"}}],
        }
        with self.assertRaises(FloorPlanError):
            validate_floor_plan(plan)

    def test_floor_plan_contract_accepts_full_500_named_space_capacity(self):
        rooms = []
        for row in range(25):
            for col in range(20):
                index = row * 20 + col + 1
                rooms.append({
                    "id": f"space-{index}",
                    "name": f"Named Space {index}",
                    "space_type": "room",
                    "rect": {
                        "x_mm": col * 1000,
                        "y_mm": row * 1000,
                        "width_mm": 1000,
                        "depth_mm": 1000,
                    },
                })
        plan = {
            "schema_version": "1.0.0", "units": "mm",
            "envelope": {"width_mm": 20000, "depth_mm": 25000},
            "wall_height_mm": 3000, "wall_thickness_mm": 200,
            "rooms": rooms,
        }
        self.assertEqual(len(validate_floor_plan(plan)["rooms"]), 500)

    def test_rejects_rooms_outside_the_building_envelope(self):
        plan = self.sample()
        plan["rooms"][0]["rect"]["x_mm"] = 9000
        with self.assertRaises(FloorPlanError):
            validate_floor_plan(plan)

    def test_requires_mm_units(self):
        plan = self.sample()
        plan["units"] = "feet"
        with self.assertRaises(FloorPlanError):
            validate_floor_plan(plan)

    def test_retains_dimension_provenance_and_rejects_invalid_openings(self):
        plan = self.sample()
        plan["rooms"][0]["dimension_status"] = "proposed"
        plan["openings"] = [{
            "id": "d1", "kind": "door", "width_mm": 900, "height_mm": 2100,
            "sill_height_mm": 0, "room_id": "living", "wall": "south", "offset_mm": 500,
        }]
        parsed = validate_floor_plan(plan)
        self.assertEqual(parsed["rooms"][0]["dimension_status"], "proposed")
        self.assertEqual(parsed["openings"][0]["kind"], "door")



    def test_internal_door_must_connect_to_the_room_that_shares_its_wall(self):
        plan = self.sample()
        plan["openings"] = [{
            "id": "living-kitchen-door", "kind": "door", "width_mm": 900,
            "height_mm": 2100, "sill_height_mm": 0, "room_id": "living",
            "wall": "east", "offset_mm": 1000, "destination_room_id": "kitchen",
        }]
        parsed = validate_floor_plan(plan)
        opening = parsed["openings"][0]
        self.assertEqual(opening["wall_boundary_context"], "shared_room_boundary")
        self.assertEqual(opening["adjacent_room_ids"], ["kitchen"])
        self.assertEqual(opening["destination_room_id"], "kitchen")

        plan["openings"][0]["destination_room_id"] = "bed1"
        with self.assertRaisesRegex(FloorPlanError, "actual adjacent destination_room_id"):
            validate_floor_plan(plan)

    def test_internal_door_without_destination_and_orphan_interior_opening_are_blocked(self):
        plan = self.sample()
        plan["openings"] = [{
            "id": "unresolved-door", "kind": "door", "width_mm": 900,
            "height_mm": 2100, "sill_height_mm": 0, "room_id": "living",
            "wall": "east", "offset_mm": 1000,
        }]
        with self.assertRaisesRegex(FloorPlanError, "must name its actual adjacent destination_room_id"):
            validate_floor_plan(plan)

        plan = self.sample()
        plan["openings"] = [{
            "id": "orphan-window", "kind": "window", "width_mm": 1200,
            "height_mm": 1200, "sill_height_mm": 900, "room_id": "bed1",
            "wall": "north", "offset_mm": 500,
        }]
        with self.assertRaisesRegex(FloorPlanError, "neither the exterior envelope nor a confirmed adjacent room boundary"):
            validate_floor_plan(plan)

    def test_internal_window_requires_explicit_approval_and_correct_adjacent_room(self):
        plan = self.sample()
        plan["openings"] = [{
            "id": "internal-glazing", "kind": "window", "width_mm": 1200,
            "height_mm": 1200, "sill_height_mm": 900, "room_id": "living",
            "wall": "east", "offset_mm": 1000, "destination_room_id": "kitchen",
            "placement_context": "internal_glazing", "explicit_user_approval": True,
        }]
        parsed = validate_floor_plan(plan)
        self.assertEqual(parsed["openings"][0]["wall_boundary_context"], "approved_internal_glazing")
        self.assertTrue(parsed["openings"][0]["internal_glazing_approved"])

        plan["openings"][0]["explicit_user_approval"] = False
        with self.assertRaisesRegex(FloorPlanError, "explicit_user_approval=true"):
            validate_floor_plan(plan)

    def test_exterior_openings_are_identified_from_envelope_geometry(self):
        plan = self.sample()
        plan["openings"] = [{
            "id": "front-door", "kind": "door", "width_mm": 900,
            "height_mm": 2100, "sill_height_mm": 0, "room_id": "living",
            "wall": "south", "offset_mm": 500,
        }, {
            "id": "front-window", "kind": "window", "width_mm": 1500,
            "height_mm": 1200, "sill_height_mm": 900, "room_id": "living",
            "wall": "south", "offset_mm": 1800,
        }]
        parsed = validate_floor_plan(plan)
        self.assertEqual(
            {item["wall_boundary_context"] for item in parsed["openings"]},
            {"exterior_envelope"},
        )

    def test_grid_based_interview_collects_axes_then_room_allocations(self):
        brief = {
            "space_program_mode": "guided",
            "building_type": "residential", "building_form": "detached house", "storeys": 1,
            "residential_unit_count": 1,
            "residential_unit_mix": [{
                "quantity": 1, "bedrooms": 1, "master_bedrooms": 1,
                "bathrooms": 1, "ensuite_bathrooms": 1, "separate_toilets": 0,
                "ensuite_bedrooms": ["Master Bedroom 1"],
                "living_areas": 1, "kitchens": 1,
            }],
            "scale_mode": "scaled",
            "plot_dimensions_mm": {"width_mm": 20000, "depth_mm": 30000},
            "site_dimensions_mm": {"width_mm": 8000, "depth_mm": 10000},
            "floor_layout_mode": "grid_based",
        }
        self.assertEqual(next_required_question(brief)["field"], "grid_definition")
        brief["grid_definition"] = {
            "x_axes": [{"id": "A", "coordinate_mm": 0}, {"id": "B", "coordinate_mm": 4000}, {"id": "C", "coordinate_mm": 8000}],
            "y_axes": [{"id": "1", "coordinate_mm": 0}, {"id": "2", "coordinate_mm": 5000}, {"id": "3", "coordinate_mm": 10000}],
        }
        self.assertEqual(next_required_question(brief)["field"], "grid_room_allocations")
        brief["grid_room_allocations"] = [
            {"room_id": "unit-1-living-1", "x_start": "A", "x_end": "B", "y_start": "1", "y_end": "2",
             "is_entry": True, "adjacent_to": ["unit-1-kitchen-1", "unit-1-master-bedroom-1"]},
            {"room_id": "unit-1-kitchen-1", "x_start": "B", "x_end": "C", "y_start": "1", "y_end": "2",
             "adjacent_to": ["unit-1-living-1", "unit-1-ensuite-1"]},
            {"room_id": "unit-1-master-bedroom-1", "x_start": "A", "x_end": "B", "y_start": "2", "y_end": "3",
             "adjacent_to": ["unit-1-living-1", "unit-1-ensuite-1"]},
            {"room_id": "unit-1-ensuite-1", "x_start": "B", "x_end": "C", "y_start": "2", "y_end": "3",
             "adjacent_to": ["unit-1-kitchen-1", "unit-1-master-bedroom-1"]},
        ]
        self.assertEqual(next_required_question(brief)["field"], "level_vertical_dimensions")
        brief["level_vertical_dimensions"] = [
            {"level_id": "ground", "floor_to_floor_height_mm": 3000, "clear_ceiling_height_mm": 2700, "ceiling_service_zone_mm": 100, "slab_thickness_mm": 200}
        ]
        self.assertEqual(next_required_question(brief)["field"], "floor_to_ceiling_openings")
        brief["floor_to_ceiling_openings"] = []
        brief["floor_to_ceiling_openings_confirmed"] = True
        brief["door_count"] = 6
        brief["window_count"] = 8
        brief["opening_placement_mode"] = "proposed"
        self.assertEqual(next_required_question(brief)["field"], "roof_type")

    def test_custom_grid_allocation_accepts_named_boxes_and_rejects_false_adjacency(self):
        brief = {
            "space_program_mode": "custom",
            "building_type": "residential", "building_form": "detached mansion", "storeys": 1,
            "room_program": [
                {"id": "atrium", "name": "Grand Atrium", "space_type": "atrium"},
                {"id": "stair", "name": "Central Dog-leg Stair", "space_type": "stairwell"},
                {"id": "lounge", "name": "Family Lounge", "space_type": "living"},
            ],
            "scale_mode": "schematic",
            "plot_dimensions_mm": {"width_mm": 18000, "depth_mm": 30000},
            "site_dimensions_mm": {"width_mm": 12000, "depth_mm": 8000},
            "floor_layout_mode": "grid_based",
            "grid_definition": {
                "x_axes": [{"id": "A", "coordinate_mm": 0}, {"id": "B", "coordinate_mm": 4000}, {"id": "C", "coordinate_mm": 8000}, {"id": "D", "coordinate_mm": 12000}],
                "y_axes": [{"id": "1", "coordinate_mm": 0}, {"id": "2", "coordinate_mm": 4000}, {"id": "3", "coordinate_mm": 8000}],
            },
        }
        self.assertEqual(next_required_question(brief)["field"], "grid_room_allocations")
        brief["grid_room_allocations"] = [
            {"room_id": "atrium", "x_start": "A", "x_end": "B", "y_start": "1", "y_end": "3", "is_entry": True},
            {"room_id": "stair", "x_start": "B", "x_end": "C", "y_start": "1", "y_end": "3",
             "space_type": "stairwell", "adjacent_to": ["atrium", "lounge"]},
            {"room_id": "lounge", "x_start": "C", "x_end": "D", "y_start": "1", "y_end": "3"},
        ]
        self.assertEqual(next_required_question(brief)["field"], "level_vertical_dimensions")
        brief["grid_room_allocations"][1]["adjacent_to"] = ["atrium", "lounge", "unknown"]
        self.assertEqual(next_required_question(brief)["field"], "grid_room_allocations")

    def test_multistorey_interview_can_select_a_fully_independent_upper_floor(self):
        brief = {
            "space_program_mode": "guided",
            "building_type": "residential", "building_form": "duplex", "storeys": 2,
            "residential_unit_count": 1,
            "residential_unit_mix": [{
                "quantity": 1, "bedrooms": 3, "master_bedrooms": 1,
                "bathrooms": 2, "ensuite_bathrooms": 1, "separate_toilets": 0,
                "ensuite_bedrooms": ["Master Bedroom 1"],
                "living_areas": 1, "kitchens": 1,
            }],
            "scale_mode": "schematic",
            "plot_dimensions_mm": {"width_mm": 18000, "depth_mm": 30000},
            "site_dimensions_mm": {"width_mm": 12000, "depth_mm": 18000},
            "floor_layout_mode": "room_by_room",
            "vertical_circulation": {
                "stairs": True, "elevator": False, "stair_type": "dog_leg",
                "stair_location": "central", "stair_preference": "dog_leg",
                "stair_width_mm": 1000,
            },
            "floor_to_floor_height_mm": 3000,
            "level_vertical_dimensions": [
            {"level_id": "ground", "floor_to_floor_height_mm": 3000, "clear_ceiling_height_mm": 2700, "ceiling_service_zone_mm": 100, "slab_thickness_mm": 200},
            {"level_id": "first", "floor_to_floor_height_mm": 3000, "clear_ceiling_height_mm": 2700, "ceiling_service_zone_mm": 100, "slab_thickness_mm": 200},
        ],
            "level_floor_plates": [
                {"level_id": "ground", "x_mm": 0, "y_mm": 0, "width_mm": 12000, "depth_mm": 18000},
                {"level_id": "first", "x_mm": 500, "y_mm": 2500, "width_mm": 11000, "depth_mm": 13000}
            ],

            "level_room_programs": [
                {"level_id": "ground", "spaces": [
                    {"id": "ground-living", "name": "Ground Living", "target_area_m2": 30},
                ]},
                {"level_id": "first", "spaces": [
                    {"id": "first-lounge", "name": "First Floor Lounge", "target_area_m2": 25},
                ]},
            ],
            "level_grid_layouts": [
                {"level_id": "ground",
                 "grid_definition": {
                     "x_axes": [{"id": "A", "coordinate_mm": 0}, {"id": "B", "coordinate_mm": 6000}, {"id": "C", "coordinate_mm": 12000}],
                     "y_axes": [{"id": "1", "coordinate_mm": 0}, {"id": "2", "coordinate_mm": 5000}, {"id": "3", "coordinate_mm": 18000}],
                 },
                 "grid_room_allocations": [
                     {"room_id": "ground-living", "x_start": "A", "x_end": "B", "y_start": "1", "y_end": "2"},
                 ]},
                {"level_id": "first",
                 "grid_definition": {
                     "x_axes": [{"id": "A", "coordinate_mm": 0}, {"id": "B", "coordinate_mm": 5000}, {"id": "C", "coordinate_mm": 11000}],
                     "y_axes": [{"id": "1", "coordinate_mm": 0}, {"id": "2", "coordinate_mm": 5000}, {"id": "3", "coordinate_mm": 13000}],
                 },
                 "grid_room_allocations": [
                     {"room_id": "first-lounge", "x_start": "A", "x_end": "B", "y_start": "1", "y_end": "2"},
                 ]},
            ],
        }
        self.assertEqual(next_required_question(brief)["field"], "upper_floor_strategy")
        brief["upper_floor_strategy"] = "independent_layout"
        self.assertEqual(next_required_question(brief)["field"], "upper_floor_voids")
        brief["upper_floor_voids"] = []
        brief["upper_floor_voids_confirmed"] = True
        self.assertEqual(next_required_question(brief)["field"], "floor_to_ceiling_openings")
        brief["floor_to_ceiling_openings"] = []
        brief["floor_to_ceiling_openings_confirmed"] = True
        brief["level_opening_counts"] = [
            {"level_id": "ground", "door_count": 6, "window_count": 8},
            {"level_id": "first", "door_count": 5, "window_count": 7},
        ]
        brief["opening_placement_mode"] = "proposed"
        self.assertEqual(next_required_question(brief)["field"], "roof_type")


if __name__ == "__main__":
    unittest.main(verbosity=2)
