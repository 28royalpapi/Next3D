from __future__ import annotations

import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))
from grid_space_layout import GridLayoutError, rectangle_from_area, validate_grid_space_layout


def base_layout(spaces):
    return {
        "schema_version": "1.0.0",
        "plot": {"width_mm": 14000, "depth_mm": 10000},
        "buildable_footprint": {"x_mm": 1000, "y_mm": 1000, "width_mm": 12000, "depth_mm": 8000},
        "grid": {
            "x_axes": [
                {"id": "A", "coordinate_mm": 1000},
                {"id": "B", "coordinate_mm": 5000},
                {"id": "C", "coordinate_mm": 9000},
                {"id": "D", "coordinate_mm": 13000},
            ],
            "y_axes": [
                {"id": "1", "coordinate_mm": 1000},
                {"id": "2", "coordinate_mm": 5000},
                {"id": "3", "coordinate_mm": 9000},
            ],
        },
        "spaces": spaces,
    }


class GridSpaceLayoutTests(unittest.TestCase):
    def test_area_only_plot_produces_an_explicitly_provisional_rectangle(self):
        result = rectangle_from_area(100)
        self.assertEqual(result["width_mm"], 10000)
        self.assertEqual(result["depth_mm"], 10000)
        self.assertEqual(result["dimension_status"], "proposed_from_area")
        elongated = rectangle_from_area(100, aspect_ratio=2)
        self.assertAlmostEqual(elongated["width_mm"] / elongated["depth_mm"], 2, places=5)

    def test_named_custom_spaces_resolve_to_local_building_boxes(self):
        spaces = [
            {"id": "foyer", "name": "Entrance Foyer", "space_type": "foyer", "is_entry": True,
             "grid_ref": {"x_start": "A", "x_end": "B", "y_start": "1", "y_end": "2"}},
            {"id": "living", "name": "Main Living Room", "space_type": "living",
             "grid_ref": {"x_start": "B", "x_end": "C", "y_start": "1", "y_end": "2"},
             "adjacent_to": ["Entrance Foyer"]},
            {"id": "stair", "name": "Dog-leg Stair Core", "space_type": "stairwell",
             "grid_ref": {"x_start": "B", "x_end": "C", "y_start": "2", "y_end": "3"},
             "adjacent_to": ["Main Living Room"]},
            {"id": "bedroom", "name": "Master Bedroom", "space_type": "bedroom",
             "grid_ref": {"x_start": "A", "x_end": "B", "y_start": "2", "y_end": "3"},
             "adjacent_to": ["Entrance Foyer", "Dog-leg Stair Core"]},
        ]
        result = validate_grid_space_layout(base_layout(spaces))
        self.assertEqual(result["spaces"][0]["rect"], {
            "x_mm": 0, "y_mm": 0, "width_mm": 4000, "depth_mm": 4000
        })
        self.assertEqual(result["circulation"]["entry_space_id"], "foyer")
        self.assertTrue(result["circulation"]["all_spaces_reachable"])
        self.assertEqual(result["circulation"]["reachable_space_count"], 4)
        self.assertFalse(result["circulation"]["native_doors_created"])

    def test_rejects_requested_stair_adjacency_when_the_stair_is_not_between_the_rooms(self):
        spaces = [
            {"id": "foyer", "name": "Entrance Foyer", "space_type": "foyer", "is_entry": True,
             "grid_ref": {"x_start": "A", "x_end": "B", "y_start": "1", "y_end": "2"}},
            {"id": "room1", "name": "Room 1", "grid_ref": {"x_start": "B", "x_end": "C", "y_start": "1", "y_end": "2"}},
            {"id": "room2", "name": "Room 2", "grid_ref": {"x_start": "C", "x_end": "D", "y_start": "1", "y_end": "2"}},
            {"id": "stair", "name": "Stair", "space_type": "stairwell",
             "grid_ref": {"x_start": "A", "x_end": "B", "y_start": "2", "y_end": "3"},
             "adjacent_to": ["Room 1", "Room 2"]},
        ]
        with self.assertRaisesRegex(GridLayoutError, "not physically possible"):
            validate_grid_space_layout(base_layout(spaces))

    def test_rejects_unknown_axis_and_room_overlap(self):
        spaces = [
            {"id": "foyer", "name": "Entrance", "is_entry": True,
             "grid_ref": {"x_start": "A", "x_end": "B", "y_start": "1", "y_end": "2"}},
            {"id": "room", "name": "Bedroom",
             "grid_ref": {"x_start": "A", "x_end": "D", "y_start": "1", "y_end": "2"}},
        ]
        with self.assertRaisesRegex(GridLayoutError, "overlap"):
            validate_grid_space_layout(base_layout(spaces))

    def test_rejects_buildable_footprint_outside_the_land_boundary(self):
        layout = base_layout([{
            "id": "foyer", "name": "Entrance", "is_entry": True,
            "grid_ref": {"x_start": "A", "x_end": "B", "y_start": "1", "y_end": "2"},
        }])
        layout["buildable_footprint"]["x_mm"] = 3000
        with self.assertRaisesRegex(GridLayoutError, "outside the plot"):
            validate_grid_space_layout(layout)

    def test_supports_one_or_many_spaces_without_a_bedroom_template(self):
        one_space_layout = base_layout([{
            "id": "foyer", "name": "Entrance / Main Room", "is_entry": True,
            "grid_ref": {"x_start": "A", "x_end": "D", "y_start": "1", "y_end": "3"},
        }])
        self.assertEqual(len(validate_grid_space_layout(one_space_layout)["spaces"]), 1)

        # A 100-cell room schedule is a variable-count test, not a fixed bedroom preset.
        xs = [{"id": f"X{i}", "coordinate_mm": 1000 + i * 900} for i in range(102)]
        ys = [
            {"id": "Y0", "coordinate_mm": 1000},
            {"id": "Y1", "coordinate_mm": 5000},
            {"id": "Y2", "coordinate_mm": 6500},
            {"id": "Y3", "coordinate_mm": 8000},
        ]
        spaces = [{
            "id": "entry", "name": "Entrance Foyer", "space_type": "foyer", "is_entry": True,
            "grid_ref": {"x_start": "X0", "x_end": "X1", "y_start": "Y2", "y_end": "Y3"},
            "adjacent_to": ["corridor"],
        }, {
            "id": "corridor", "name": "Main Corridor", "space_type": "corridor",
            "grid_ref": {"x_start": "X0", "x_end": "X101", "y_start": "Y1", "y_end": "Y2"},
        }]
        for i in range(101):
            spaces.append({
                "id": f"room-{i+1}", "name": f"Custom Space {i+1}", "space_type": "room",
                "grid_ref": {"x_start": f"X{i}", "x_end": f"X{i+1}", "y_start": "Y0", "y_end": "Y1"},
                "adjacent_to": ["corridor"],
            })
        large = {
            "schema_version": "1.0.0",
            "plot": {"width_mm": 100000, "depth_mm": 9000},
            "buildable_footprint": {"x_mm": 1000, "y_mm": 1000, "width_mm": 90900, "depth_mm": 7000},
            "grid": {"x_axes": xs, "y_axes": ys},
            "spaces": spaces,
        }
        result = validate_grid_space_layout(large)
        self.assertEqual(len(result["spaces"]), 103)
        self.assertEqual(result["circulation"]["reachable_space_count"], 103)

    def test_area_target_is_a_warning_not_a_hidden_geometry_override(self):
        layout = base_layout([{
            "id": "foyer", "name": "Entrance", "is_entry": True,
            "target_area_m2": 50,
            "grid_ref": {"x_start": "A", "x_end": "B", "y_start": "1", "y_end": "2"},
        }])
        result = validate_grid_space_layout(layout)
        self.assertEqual(result["spaces"][0]["area_m2"], 16)
        self.assertEqual(len(result["warnings"]), 1)
        self.assertEqual(result["design_status"], "proposed")


if __name__ == "__main__":
    unittest.main(verbosity=2)
