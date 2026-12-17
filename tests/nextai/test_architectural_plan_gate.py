"""Acceptance tests for blocking architectural plans that contradict the brief."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
UNIVERSAL = ROOT / "adapters" / "universal-host"
if str(UNIVERSAL) not in sys.path:
    sys.path.insert(0, str(UNIVERSAL))

from design_intake import validate_architectural_plan_against_brief


def bungalow_fixture():
    grid = {
        "x_axes": [
            {"id": "A", "coordinate_mm": 0},
            {"id": "B", "coordinate_mm": 4000},
            {"id": "C", "coordinate_mm": 8000},
        ],
        "y_axes": [
            {"id": "1", "coordinate_mm": 0},
            {"id": "2", "coordinate_mm": 6000},
        ],
    }
    brief = {
        "storeys": 1,
        "building_type": "residential",
        "space_program_mode": "custom",
        "room_program": [
            {"id": "living", "name": "Living Room"},
            {"id": "kitchen", "name": "Kitchen"},
        ],
        "plot_dimensions_mm": {"width_mm": 10000, "depth_mm": 8000},
        "site_dimensions_mm": {"width_mm": 8000, "depth_mm": 6000},
        "building_floor_plate": {"x_mm": 1000, "y_mm": 1000, "width_mm": 8000, "depth_mm": 6000},
        "floor_layout_mode": "grid",
        "grid_definition": grid,
        "grid_room_allocations": [
            {"room_id": "living", "x_start": "A", "x_end": "B", "y_start": "1", "y_end": "2"},
            {"room_id": "kitchen", "x_start": "B", "x_end": "C", "y_start": "1", "y_end": "2"},
        ],
        "roof_type": "gable",
        "door_count": 1,
        "window_count": 1,
        "opening_placement_mode": "specified",
        "opening_schedule": [
            {"id": "entry", "kind": "door", "preset": "Glass door", "room_id": "living",
             "wall": "south", "offset_mm": 500, "width_mm": 900, "height_mm": 2100, "sill_height_mm": 0},
            {"id": "kitchen-window", "kind": "window", "preset": "Open 1-pane", "room_id": "kitchen",
             "wall": "east", "offset_mm": 500, "width_mm": 1200, "height_mm": 1200, "sill_height_mm": 900},
        ],
    }
    floor = {
        "schema_version": "1.0.0",
        "units": "mm",
        "plot": {"width_mm": 10000, "depth_mm": 8000},
        "floor_plate": {"x_mm": 1000, "y_mm": 1000, "width_mm": 8000, "depth_mm": 6000},
        "envelope": {"width_mm": 8000, "depth_mm": 6000},
        "wall_height_mm": 3000,
        "wall_thickness_mm": 200,
        "grid": grid,
        "rooms": [
            {"id": "living", "name": "Living Room",
             "grid_ref": {"x_start": "A", "x_end": "B", "y_start": "1", "y_end": "2"}},
            {"id": "kitchen", "name": "Kitchen",
             "grid_ref": {"x_start": "B", "x_end": "C", "y_start": "1", "y_end": "2"}},
        ],
        "openings": [
            {"id": "entry", "kind": "door", "preset": "Glass door", "room_id": "living",
             "wall": "south", "offset_mm": 500, "width_mm": 900, "height_mm": 2100, "sill_height_mm": 0},
            {"id": "kitchen-window", "kind": "window", "preset": "Open 1-pane", "room_id": "kitchen",
             "wall": "east", "offset_mm": 500, "width_mm": 1200, "height_mm": 1200, "sill_height_mm": 900},
        ],
        "roof": {"type": "gable"},
    }
    plan = [{"tool": "queue_architectural_floor_plan", "args": {"floor_plan": floor}}]
    return brief, plan


def multistorey_fixture():
    brief = {
        "storeys": 2,
        "plot_dimensions_mm": {"width_mm": 12000, "depth_mm": 12000},
        "level_floor_plates": [
            {"level_id": "ground", "x_mm": 0, "y_mm": 0, "width_mm": 10000, "depth_mm": 10000},
            {"level_id": "first", "x_mm": 1000, "y_mm": 1000, "width_mm": 8000, "depth_mm": 8000},
        ],
        "level_room_programs": [
            {"level_id": "ground", "spaces": [{"id": "living", "name": "Living"}]},
            {"level_id": "first", "spaces": [{"id": "bedroom", "name": "Bedroom"}]},
        ],
        "level_grid_layouts": [
            {
                "level_id": "ground",
                "grid_definition": {
                    "x_axes": [{"id": "A", "coordinate_mm": 0}, {"id": "B", "coordinate_mm": 10000}],
                    "y_axes": [{"id": "1", "coordinate_mm": 0}, {"id": "2", "coordinate_mm": 10000}],
                },
                "grid_room_allocations": [
                    {"room_id": "living", "x_start": "A", "x_end": "B", "y_start": "1", "y_end": "2"}
                ],
            },
            {
                "level_id": "first",
                "grid_definition": {
                    "x_axes": [{"id": "A", "coordinate_mm": 0}, {"id": "B", "coordinate_mm": 8000}],
                    "y_axes": [{"id": "1", "coordinate_mm": 0}, {"id": "2", "coordinate_mm": 8000}],
                },
                "grid_room_allocations": [
                    {"room_id": "bedroom", "x_start": "A", "x_end": "B", "y_start": "1", "y_end": "2"}
                ],
            },
        ],
        "level_vertical_dimensions": [
            {"level_id": "ground", "floor_to_floor_height_mm": 3600,
             "clear_ceiling_height_mm": 3000, "slab_thickness_mm": 200, "ceiling_service_zone_mm": 400},
            {"level_id": "first", "floor_to_floor_height_mm": 3300,
             "clear_ceiling_height_mm": 2800, "slab_thickness_mm": 200, "ceiling_service_zone_mm": 300},
        ],
        "vertical_circulation": {"stair_type": "dog_leg"},
        "roof_type": "hip",
        "level_opening_counts": [
            {"level_id": "ground", "door_count": 1, "window_count": 1},
            {"level_id": "first", "door_count": 1, "window_count": 1},
        ],
        "opening_placement_mode": "proposed",
    }
    ground_grid = brief["level_grid_layouts"][0]["grid_definition"]
    first_grid = brief["level_grid_layouts"][1]["grid_definition"]

    def level(level_id, width, depth, room_id, name, grid):
        return {
            "level_id": level_id,
            "level_name": "Ground Floor" if level_id == "ground" else "First Floor",
            "floor_to_floor_height_mm": 3600 if level_id == "ground" else 3300,
            "clear_ceiling_height_mm": 3000 if level_id == "ground" else 2800,
            "slab_thickness_mm": 200,
            "ceiling_service_zone_mm": 400 if level_id == "ground" else 300,
            "floor_plate": {
                "x_mm": 0 if level_id == "ground" else 1000,
                "y_mm": 0 if level_id == "ground" else 1000,
                "width_mm": width, "depth_mm": depth,
            },
            "floor_plan": {
                "schema_version": "1.0.0", "units": "mm",
                "envelope": {"width_mm": width, "depth_mm": depth},
                "wall_height_mm": 3000, "wall_thickness_mm": 200,
                "grid": grid,
                "rooms": [{
                    "id": room_id, "name": name,
                    "grid_ref": {
                        "x_start": "A", "x_end": "B",
                        "y_start": "1", "y_end": "2",
                    },
                }],
                "openings": [
                    {"id": level_id + "-door", "kind": "door", "preset": "Simple door",
                     "room_id": room_id, "wall": "south", "offset_mm": 500,
                     "width_mm": 900, "height_mm": 2100, "sill_height_mm": 0,
                     "dimension_status": "proposed"},
                    {"id": level_id + "-window", "kind": "window", "preset": "Fixed",
                     "room_id": room_id, "wall": "north", "offset_mm": 500,
                     "width_mm": 1200, "height_mm": 1200, "sill_height_mm": 900,
                     "dimension_status": "proposed"},
                ],
            },
        }

    building = {
        "plot": {"width_mm": 12000, "depth_mm": 12000},
        "levels": [
            level("ground", 10000, 10000, "living", "Living", ground_grid),
            level("first", 8000, 8000, "bedroom", "Bedroom", first_grid),
        ],
        "staircases": [{
            "type": "dog_leg",
            "source_level_id": "ground",
            "upper_level_id": "first",
            "clear_width_mm": 1000, "tread_depth_mm": 280, "landing_depth_mm": 1000,
            "stairwell_rect": {"x_mm": 3000, "y_mm": 3000, "width_mm": 2200, "depth_mm": 4000},
        }],
        "roof": {"type": "hip"},
    }
    return brief, [{"tool": "queue_multistorey_building", "args": {"building_spec": building}}]


class ArchitecturalPlanGateTests(unittest.TestCase):
    def test_valid_bungalow_matches_confirmed_room_boxes_roof_and_openings(self):
        brief, proposed = bungalow_fixture()
        result = validate_architectural_plan_against_brief(brief, proposed)
        self.assertTrue(result["valid"], result["reason"])

    def test_bungalow_plan_cannot_move_its_confirmed_plot_setback(self):
        brief, proposed = bungalow_fixture()
        proposed[0]["args"]["floor_plan"]["floor_plate"]["x_mm"] = 0
        result = validate_architectural_plan_against_brief(brief, proposed)
        self.assertFalse(result["valid"])
        self.assertIn("setbacks", result["reason"])

    def test_bungalow_plan_cannot_change_confirmed_window_type(self):
        brief, proposed = bungalow_fixture()
        proposed[0]["args"]["floor_plan"]["openings"][1]["preset"] = "Fixed"
        result = validate_architectural_plan_against_brief(brief, proposed)
        self.assertFalse(result["valid"])
        self.assertIn("preset", result["reason"])

    def test_bungalow_plan_cannot_move_a_confirmed_room_box(self):
        brief, proposed = bungalow_fixture()
        proposed[0]["args"]["floor_plan"]["rooms"][0]["grid_ref"]["x_end"] = "C"
        result = validate_architectural_plan_against_brief(brief, proposed)
        self.assertFalse(result["valid"])
        self.assertIn("grid box", result["reason"])

    def test_bungalow_cannot_be_replaced_by_a_multistorey_or_primitive_plan(self):
        brief, proposed = bungalow_fixture()
        proposed[0]["tool"] = "queue_multistorey_building"
        result = validate_architectural_plan_against_brief(brief, proposed)
        self.assertFalse(result["valid"])
        self.assertIn("queue_architectural_floor_plan", result["reason"])

    def test_valid_multi_storey_setback_plan_preserves_each_level(self):
        brief, proposed = multistorey_fixture()
        result = validate_architectural_plan_against_brief(brief, proposed)
        self.assertTrue(result["valid"], result["reason"])

    def test_multi_storey_plan_cannot_expand_the_upper_setback_plate(self):
        brief, proposed = multistorey_fixture()
        proposed[0]["args"]["building_spec"]["levels"][1]["floor_plate"]["width_mm"] = 10000
        result = validate_architectural_plan_against_brief(brief, proposed)
        self.assertFalse(result["valid"])
        self.assertIn("floor-plate", result["reason"])

    def test_multi_storey_plan_cannot_omit_upper_floor(self):
        brief, proposed = multistorey_fixture()
        proposed[0]["args"]["building_spec"]["levels"].pop()
        result = validate_architectural_plan_against_brief(brief, proposed)
        self.assertFalse(result["valid"])
        self.assertIn("confirmed floor", result["reason"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
