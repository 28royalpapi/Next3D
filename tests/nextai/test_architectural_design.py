"""Regression tests for NextAI's boundary-first architectural brief workflow."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
UNIVERSAL = ROOT / "adapters" / "universal-host"
NEXTAI = ROOT / "adapters" / "nextcad-ai" / "NextAI"
for candidate in (str(UNIVERSAL), str(NEXTAI)):
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

import design_intake  # noqa: E402
from floorplan_contract import (  # noqa: E402
    FloorPlanError,
    plan_metrics,
    validate_floor_plan,
    wall_segments,
)
from next_ai import engineering_skills, tool_registry  # noqa: E402


def plan(rooms, *, width=8000, depth=6000, grid=None):
    value = {
        "schema_version": "1.0.0",
        "units": "mm",
        "building_name": "Acceptance House",
        "building_type": "residential",
        "storey_name": "Ground Floor",
        "envelope": {"width_mm": width, "depth_mm": depth},
        "wall_height_mm": 3000,
        "wall_thickness_mm": 200,
        "rooms": rooms,
    }
    if grid is not None:
        value["grid"] = grid
    return value


def room(room_id, name, x, y, width, depth, **extra):
    return {
        "id": room_id,
        "name": name,
        "rect": {
            "x_mm": x,
            "y_mm": y,
            "width_mm": width,
            "depth_mm": depth,
        },
        **extra,
    }


class ArchitecturalContractTests(unittest.TestCase):
    def test_grid_reference_resolves_room_and_area_in_square_metres(self):
        spec = plan(
            [{
                "id": "living",
                "name": "Living Room",
                "grid_ref": {
                    "x_start": "A", "x_end": "B",
                    "y_start": "1", "y_end": "2",
                },
                "target_area_m2": 12.0,
                "min_area_m2": 11.0,
                "max_area_m2": 13.0,
            }],
            width=6000,
            depth=4000,
            grid={
                "x_axes": [
                    {"id": "A", "coordinate_mm": 0},
                    {"id": "B", "coordinate_mm": 3000},
                    {"id": "C", "coordinate_mm": 6000},
                ],
                "y_axes": [
                    {"id": "1", "coordinate_mm": 0},
                    {"id": "2", "coordinate_mm": 4000},
                ],
            },
        )
        validated = validate_floor_plan(spec)
        self.assertEqual(validated["rooms"][0]["rect"], {
            "x_mm": 0.0, "y_mm": 0.0,
            "width_mm": 3000.0, "depth_mm": 4000.0,
        })
        self.assertEqual(plan_metrics(validated)["room_areas_m2"]["living"], 12.0)

    def test_roof_spec_is_normalized_and_invalid_roof_is_rejected(self):
        spec = plan([room("living", "Living Room", 0, 0, 8000, 6000)])
        spec["roof"] = {"type": "gable", "pitch_degrees": 35, "ridge_direction": "y"}
        normalized = validate_floor_plan(spec)
        self.assertEqual(normalized["roof"]["type"], "gable")
        self.assertEqual(normalized["roof"]["pitch_degrees"], 35.0)
        self.assertEqual(normalized["roof"]["thickness_mm"], 150.0)
        self.assertEqual(normalized["roof"]["overhang_mm"], 300.0)
        self.assertEqual(normalized["roof"]["ridge_direction"], "y")

        invalid = dict(spec)
        invalid["roof"] = {"type": "unknown"}
        with self.assertRaisesRegex(FloorPlanError, "roof.type"):
            validate_floor_plan(invalid)

    def test_plot_and_positioned_floor_plate_are_validated_and_preserved(self):
        spec = plan([room("living", "Living Room", 0, 0, 8000, 6000)])
        spec["plot"] = {"width_mm": 10000, "depth_mm": 8000}
        spec["floor_plate"] = {
            "x_mm": 1000, "y_mm": 1000, "width_mm": 8000, "depth_mm": 6000
        }
        valid = validate_floor_plan(spec)
        self.assertEqual(valid["plot"], spec["plot"])
        self.assertEqual(valid["floor_plate"], spec["floor_plate"])

        spec["floor_plate"]["x_mm"] = 2500
        with self.assertRaisesRegex(FloorPlanError, "outside the measured plot"):
            validate_floor_plan(spec)

    def test_room_target_area_is_enforced(self):
        spec = plan([
            {
                "id": "living",
                "name": "Living Room",
                "rect": {"x_mm": 0, "y_mm": 0, "width_mm": 4000, "depth_mm": 3000},
                "target_area_m2": 20.0,
            }
        ])
        with self.assertRaisesRegex(FloorPlanError, "outside its requested target area"):
            validate_floor_plan(spec)

    def test_overlapping_room_boxes_are_rejected(self):
        spec = plan([
            room("living", "Living Room", 0, 0, 4000, 3000),
            room("dining", "Dining Room", 3500, 2500, 3000, 2500),
        ])
        with self.assertRaisesRegex(FloorPlanError, "overlap"):
            validate_floor_plan(spec)

    def test_room_box_outside_the_building_boundary_is_rejected(self):
        spec = plan([room("bedroom", "Bedroom", 7000, 0, 1500, 3000)])
        with self.assertRaisesRegex(FloorPlanError, "outside the building envelope"):
            validate_floor_plan(spec)

    def test_adjacency_requires_a_real_shared_wall(self):
        valid = plan([
            room("living", "Living Room", 0, 0, 4000, 4000, adjacent_to=["kitchen"]),
            room("kitchen", "Kitchen", 4000, 0, 4000, 4000, adjacent_to=["living"]),
        ])
        validate_floor_plan(valid)

        invalid = plan([
            room("living", "Living Room", 0, 0, 3000, 3000, adjacent_to=["bedroom"]),
            room("bedroom", "Bedroom", 3000, 3000, 3000, 3000),
        ])
        with self.assertRaisesRegex(FloorPlanError, "do not share a wall boundary"):
            validate_floor_plan(invalid)

    def test_exterior_envelope_is_created_once_without_a_second_inner_wall(self):
        spec = plan([room("open-space", "Open Space", 0, 0, 8000, 6000)])
        segments = wall_segments(spec)
        self.assertEqual(len(segments), 4)
        self.assertTrue(all(item["kind"] == "exterior" for item in segments))

    def test_two_rooms_share_one_internal_partition(self):
        spec = plan([
            room("left", "Living Room", 0, 0, 4000, 6000),
            room("right", "Kitchen", 4000, 0, 4000, 6000),
        ])
        segments = wall_segments(spec)
        self.assertEqual(len(segments), 5)
        partition = [item for item in segments if item["kind"] == "partition"]
        self.assertEqual(len(partition), 1)
        self.assertEqual(partition[0]["start_mm"], [4000.0, 0.0])
        self.assertEqual(partition[0]["end_mm"], [4000.0, 6000.0])

    def test_partial_shared_wall_contains_only_the_real_shared_boundary(self):
        spec = plan([
            room("large", "Large Room", 0, 0, 4000, 4000),
            room("small", "Small Room", 4000, 1000, 2000, 2000),
        ])
        segments = wall_segments(spec)
        shared_line = [
            item for item in segments
            if item["kind"] == "partition"
            and item["start_mm"][0] == 4000.0
            and item["end_mm"][0] == 4000.0
        ]
        self.assertEqual(len(shared_line), 1)
        self.assertEqual(shared_line[0]["start_mm"], [4000.0, 1000.0])
        self.assertEqual(shared_line[0]["end_mm"], [4000.0, 3000.0])

    def test_unshared_room_rectangle_edges_do_not_become_stray_walls(self):
        spec = plan([
            room("living", "Living Room", 500, 500, 2500, 2500),
            room("bedroom", "Bedroom", 4500, 3000, 2500, 2500),
        ])
        segments = wall_segments(spec)
        self.assertEqual(len(segments), 4)
        self.assertTrue(all(item["kind"] == "exterior" for item in segments))

    def test_model_can_explicitly_request_an_additional_room_wall_side(self):
        spec = plan([
            room("bedroom", "Bedroom", 1000, 1000, 3000, 3000, wall_sides=["east"]),
        ])
        segments = wall_segments(spec)
        partition = [item for item in segments if item["kind"] == "partition"]
        self.assertEqual(len(partition), 1)
        self.assertEqual(partition[0]["start_mm"], [4000.0, 1000.0])
        self.assertEqual(partition[0]["end_mm"], [4000.0, 4000.0])

    def test_explicit_empty_wall_sides_leave_a_shared_boundary_open(self):
        spec = plan([
            room("living", "Living Room", 0, 0, 4000, 6000, wall_sides=[]),
            room("dining", "Dining Room", 4000, 0, 4000, 6000, wall_sides=[]),
        ])
        self.assertEqual(len(wall_segments(spec)), 4)

    def test_a_requested_wall_on_one_shared_side_is_created_once(self):
        spec = plan([
            room("living", "Living Room", 0, 0, 4000, 6000, wall_sides=["east"]),
            room("dining", "Dining Room", 4000, 0, 4000, 6000, wall_sides=[]),
        ])
        partitions = [item for item in wall_segments(spec) if item["kind"] == "partition"]
        self.assertEqual(len(partitions), 1)
        self.assertEqual(partitions[0]["start_mm"], [4000.0, 0.0])
        self.assertEqual(partitions[0]["end_mm"], [4000.0, 6000.0])

    def test_internal_door_forces_its_shared_host_wall_when_otherwise_open(self):
        spec = plan([
            room("private", "Private Room", 0, 0, 4000, 6000, wall_sides=[]),
            room("lobby", "Lobby", 4000, 0, 4000, 6000, wall_sides=[]),
        ])
        spec["openings"] = [{
            "id": "door-1", "kind": "door", "preset": "Simple door",
            "room_id": "private", "wall": "east", "offset_mm": 500,
            "width_mm": 900, "height_mm": 2100, "sill_height_mm": 0,
            "destination_room_id": "lobby", "placement_context": "internal_door",
        }]
        partitions = [item for item in wall_segments(spec) if item["kind"] == "partition"]
        self.assertEqual(len(partitions), 1)
        self.assertEqual(partitions[0]["start_mm"], [4000.0, 0.0])
        self.assertEqual(partitions[0]["end_mm"], [4000.0, 6000.0])

    def test_internal_door_on_partial_shared_wall_does_not_extend_partition(self):
        spec = plan([
            room("private", "Private Room", 0, 0, 4000, 4000, wall_sides=[]),
            room("lobby", "Lobby", 4000, 1000, 3000, 2000, wall_sides=[]),
        ])
        spec["openings"] = [{
            "id": "door-1", "kind": "door", "preset": "Simple door",
            "room_id": "private", "wall": "east", "offset_mm": 1300,
            "width_mm": 900, "height_mm": 2100, "sill_height_mm": 0,
            "destination_room_id": "lobby", "placement_context": "internal_door",
        }]
        partitions = [
            item for item in wall_segments(spec) if item["kind"] == "partition"
        ]
        self.assertEqual(len(partitions), 1)
        self.assertEqual(partitions[0]["start_mm"], [4000.0, 1000.0])
        self.assertEqual(partitions[0]["end_mm"], [4000.0, 3000.0])

    def test_invalid_wall_side_is_rejected(self):
        spec = plan([room("living", "Living Room", 0, 0, 4000, 3000, wall_sides=["diagonal"])])
        with self.assertRaisesRegex(FloorPlanError, "unsupported side"):
            validate_floor_plan(spec)


class ModelFacingWorkflowTests(unittest.TestCase):
    def test_building_briefs_select_semantic_architecture_tools_not_primitive_walls(self):
        names = {
            item["name"]
            for item in tool_registry.select_tool_schemas(
                "three bedroom floor plan for a bungalow on a 30m by 20m plot"
            )
        }
        self.assertIn("queue_architectural_floor_plan", names)
        self.assertIn("queue_multistorey_building", names)
        self.assertNotIn("create_arch_wall", names)
        self.assertNotIn("create_part_box", names)

    def test_architecture_schema_exposes_grid_room_areas_and_bungalow_roof(self):
        tools = {item["name"]: item for item in tool_registry.TOOLS}
        floor = tools["queue_architectural_floor_plan"]["parameters"]["properties"]["floor_plan"]
        properties = floor["properties"]
        self.assertIn("grid", properties)
        self.assertIn("roof", properties)
        room_properties = properties["rooms"]["items"]["properties"]
        self.assertIn("grid_ref", room_properties)
        self.assertIn("target_area_m2", room_properties)
        self.assertIn("min_area_m2", room_properties)
        self.assertIn("max_area_m2", room_properties)
        self.assertIn("adjacent_to", room_properties)
        self.assertIn("wall_sides", room_properties)
        self.assertNotIn("rect", properties["rooms"]["items"]["required"])
        self.assertIn("roof", floor["required"])
        self.assertEqual(
            set(properties["roof"]["properties"]["type"]["enum"]),
            {"flat", "gable", "hip", "shed", "mansard"},
        )

    def test_multistorey_schema_exposes_room_grid_and_independent_floor_tools(self):
        tools = {item["name"]: item for item in tool_registry.TOOLS}
        building = tools["queue_multistorey_building"]["parameters"]["properties"]["building_spec"]
        level = building["properties"]["levels"]["items"]
        floor = level["properties"]["floor_plan"]["properties"]
        self.assertIn("floor_plate", level["properties"])
        self.assertIn("roof", building["required"])
        self.assertIn("grid", floor)
        self.assertIn("grid_ref", floor["rooms"]["items"]["properties"])
        self.assertIn("wall_sides", floor["rooms"]["items"]["properties"])
        self.assertIn("roof", building["properties"])

    def test_two_apartment_ground_floor_brief_still_selects_both_semantic_building_tools(self):
        names = {
            item["name"]
            for item in tool_registry.select_tool_schemas(
                "two two-bedroom apartments on the ground floor"
            )
        }
        self.assertIn("queue_architectural_floor_plan", names)
        self.assertIn("queue_multistorey_building", names)
        self.assertNotIn("create_arch_wall", names)

    def test_architectural_skill_is_retrieved_for_apartment_and_bungalow_briefs(self):
        registry = engineering_skills.EngineeringSkillRegistry()
        context = registry.retrieve(
            "two two-bedroom apartments on the ground floor, bungalow or multi-storey, "
            "room grid, office spaces, floor areas, setbacks and roof"
        )
        selected = {item["name"]: item for item in context["selected"]}
        self.assertIn("architectural-design", selected)
        instructions = selected["architectural-design"]["instructions"].casefold()
        self.assertIn("two-bedroom apartments", instructions)
        self.assertIn("bungalow", instructions)
        self.assertIn("room-box", instructions)
        self.assertIn("elevations", instructions)


if __name__ == "__main__":
    unittest.main()
