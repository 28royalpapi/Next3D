from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))

from area_aware_floorplan_solver import (
    FloorplanSolveError,
    Rect,
    _automatic_exterior_window_openings,
    solve_floorplan,
)


class AreaAwareFloorplanSolverTests(unittest.TestCase):
    def test_measured_room_area_targets_are_placed_without_overlap_and_exact_area(self):
        brief = {
            "floor_plate": {"width_mm": 10000, "depth_mm": 10000},
            "entry_room_id": "foyer",
            "entry_side": "south",
            "area_reserves_m2": {
                "walls_and_partitions": 8,
                "structure": 4,
                "stairs_and_lift": 10,
                "circulation": 10,
                "services_and_shafts": 4,
            },
            "room_program": [
                {"id": "foyer", "name": "Foyer", "room_type": "foyer", "target_area_m2": 8},
                {"id": "living", "name": "Living Room", "target_area_m2": 25},
                {"id": "dining", "name": "Dining Room", "target_area_m2": 15, "must_be_adjacent_to": ["kitchen"]},
                {"id": "kitchen", "name": "Kitchen", "target_area_m2": 10, "must_be_adjacent_to": ["dining"]},
            ],
        }
        result = solve_floorplan(brief)
        self.assertEqual(result["status"], "PASS", json.dumps(result, indent=2))
        self.assertEqual(len(result["placements"]), 7)  # four rooms + three spatial reserve zones
        by_id = {item["id"]: item for item in result["placements"]}
        self.assertAlmostEqual(by_id["living"]["area_m2"], 25.0, places=3)
        self.assertAlmostEqual(by_id["dining"]["area_m2"], 15.0, places=3)
        self.assertEqual(len(result["room_area_annotations"]), 4)
        annotations = {item["room_id"]: item for item in result["room_area_annotations"]}
        self.assertEqual(annotations["living"]["text"], "Living Room — 25.00 m²")
        self.assertEqual(annotations["living"]["area_measurement_basis"], "rectangular_space_allocation_area")
        self.assertEqual(annotations["living"]["native_net_area_status"], "pending_next3d_wall_offset_and_room_boundary_calculation")
        living = by_id["living"]
        expected_anchor = [
            living["x_mm"] + living["width_mm"] / 2,
            living["y_mm"] + living["depth_mm"] / 2,
        ]
        self.assertAlmostEqual(annotations["living"]["annotation_anchor_mm"][0], expected_anchor[0], places=2)
        self.assertAlmostEqual(annotations["living"]["annotation_anchor_mm"][1], expected_anchor[1], places=2)
        self.assertEqual(
            {room["id"] for room in result["native_floor_plan_contract"]["rooms"]},
            {"foyer", "living", "dining", "kitchen", "reserve_stairs_and_lift", "reserve_circulation", "reserve_services_and_shafts"},
        )
        self.assertAlmostEqual(result["area_budget"]["unallocated_after_all_room_and_reserve_targets_m2"], 6.0, places=3)
        self.assertTrue(result["entry_access"]["entry_touches_requested_exterior_edge"])
        self.assertTrue(result["entry_access"]["all_placed_spaces_reachable_through_shared_walls"])
        self.assertFalse(any("shaft" in space_id for space_id in result["entry_access"]["unreachable_space_ids"]))
        self.assertEqual(result["unmet_required_adjacencies"], [])
        for index, first in enumerate(result["placements"]):
            for second in result["placements"][index + 1:]:
                separated = (
                    first["x_mm"] + first["width_mm"] <= second["x_mm"] + 0.001
                    or second["x_mm"] + second["width_mm"] <= first["x_mm"] + 0.001
                    or first["y_mm"] + first["depth_mm"] <= second["y_mm"] + 0.001
                    or second["y_mm"] + second["depth_mm"] <= first["y_mm"] + 0.001
                )
                self.assertTrue(separated, (first, second))

    def test_two_adjacent_spaces_create_one_outer_shell_and_one_shared_partition(self):
        brief = {
            "floor_plate": {"width_mm": 10000, "depth_mm": 10000},
            "entry_room_id": "entry",
            "entry_side": "south",
            "room_program": [
                {"id": "entry", "name": "Entrance Hall", "target_area_m2": 50,
                 "preferred_aspect_ratio": 2.0, "must_be_adjacent_to": ["living"]},
                {"id": "living", "name": "Living Room", "target_area_m2": 50,
                 "preferred_aspect_ratio": 2.0, "must_be_adjacent_to": ["entry"]},
            ],
        }
        result = solve_floorplan(brief)
        self.assertEqual(result["status"], "PASS", json.dumps(result, indent=2))
        self.assertEqual(result["workspace_status"], "READY_FOR_WORKSPACE_REVIEW")
        self.assertEqual(result["workspace_target"], "Next3D_internal_architectural_workspace")
        self.assertFalse(result["external_cad_bim_execution"])
        self.assertTrue(result["wall_topology"]["room_rectangles_are_space_bounds_not_closed_wall_boxes"])
        self.assertEqual(result["wall_topology"]["external_wall_segment_count"], 4)
        self.assertEqual(result["wall_topology"]["internal_partition_segment_count"], 1)
        self.assertEqual(len(result["native_wall_segments"]), 5)
        partition = [wall for wall in result["native_wall_segments"] if wall["kind"] == "partition"]
        self.assertEqual(len(partition), 1)
        self.assertEqual(partition[0]["start_mm"], [0.0, 5000.0])
        self.assertEqual(partition[0]["end_mm"], [10000.0, 5000.0])



    def test_null_destination_room_id_is_treated_as_no_destination_for_exterior_window(self):
        result = solve_floorplan({
            "floor_plate": {"width_mm": 10000, "depth_mm": 10000},
            "entry_room_id": "living",
            "entry_side": "south",
            "room_program": [{"id": "living", "name": "Living Room", "target_area_m2": 100}],
            "openings": [],
        })
        self.assertIn(result["status"], {"PASS", "CONCEPT_LAYOUT_REQUIRES_REVIEW"})
        windows = [
            opening for opening in result["native_floor_plan_contract"]["openings"]
            if opening["kind"] == "window"
        ]
        self.assertEqual(len(windows), 1)
        self.assertIsNone(windows[0]["destination_room_id"])

    def test_automatic_windows_are_placed_only_on_measured_exterior_walls(self):
        result = solve_floorplan({
            "floor_plate": {"width_mm": 10000, "depth_mm": 10000},
            "entry_room_id": "living",
            "entry_side": "south",
            "room_program": [
                {
                    "id": "living", "name": "Living Room",
                    "target_area_m2": 100,
                }
            ],
        })
        self.assertEqual(result["status"], "PASS", json.dumps(result, indent=2))
        windows = [
            opening for opening in result["native_floor_plan_contract"]["openings"]
            if opening["kind"] == "window"
        ]
        self.assertEqual(len(windows), 1)
        self.assertEqual(windows[0]["wall_boundary_context"], "exterior_envelope")
        self.assertEqual(windows[0]["placement_source"], "automatic_measured_exterior_wall_placement")
        self.assertTrue(windows[0]["dimension_status"] == "proposed")
        self.assertEqual(result["window_placement"]["automatic_window_count"], 1)

    def test_sanitary_room_gets_smaller_high_sill_privacy_window(self):
        result = solve_floorplan({
            "floor_plate": {"width_mm": 10000, "depth_mm": 8000},
            "entry_room_id": "bathroom",
            "entry_side": "south",
            "room_program": [
                {
                    "id": "bathroom", "name": "Bathroom",
                    "room_type": "bathroom", "target_area_m2": 80,
                }
            ],
        })
        self.assertEqual(result["status"], "PASS", json.dumps(result, indent=2))
        window = next(
            opening for opening in result["native_floor_plan_contract"]["openings"]
            if opening["kind"] == "window"
        )
        self.assertEqual(window["width_mm"], 600)
        self.assertEqual(window["height_mm"], 600)
        self.assertEqual(window["sill_height_mm"], 1500)
        self.assertEqual(window["privacy_strategy"], "high_sill_and_obscure_glazing")
        self.assertEqual(
            result["native_floor_plan_contract"]["residential_window_policy"]["sanitary_rooms_missing_privacy_strategy"],
            [],
        )

    def test_profile_window_proposal_is_used_with_explicit_provenance(self):
        result = solve_floorplan({
            "floor_plate": {"width_mm": 10000, "depth_mm": 10000},
            "entry_room_id": "living",
            "entry_side": "south",
            "room_program": [
                {"id": "living", "name": "Living Room", "profile_id": "living_room",
                 "target_area_m2": 100}
            ],
        })
        self.assertIn(result["status"], {"PASS", "CONCEPT_LAYOUT_REQUIRES_REVIEW"},
                      json.dumps(result, indent=2))
        report = result["window_placement"]
        window = report["window_proposals_used"][0]
        self.assertEqual(window["proposal_id"], "legacy_habitable_window")
        self.assertEqual(window["proposal_source"], "next3d_room_profile_proposal_unreviewed")
        self.assertEqual(window["proposal_status"], "legacy_draft_design_proposal_unreviewed")
        self.assertEqual((window["width_mm"], window["height_mm"], window["sill_height_mm"]),
                         (1200, 1200, 900))
        self.assertFalse(report["window_placement_policy"]["statutory"])
        self.assertTrue(report["window_placement_policy"]["requires_project_confirmation"])
        self.assertEqual(report["window_placement_policy"]["corner_clearance_source"],
                         "next3d_legacy_draft_solver_policy_unconfirmed")
        self.assertEqual(len(report["window_proposals_used"]), 1)

    def test_room_window_proposal_override_beats_profile_proposal_without_claiming_review(self):
        result = solve_floorplan({
            "floor_plate": {"width_mm": 10000, "depth_mm": 10000},
            "entry_room_id": "living",
            "entry_side": "south",
            "room_program": [
                {"id": "living", "name": "Living Room", "profile_id": "living_room",
                 "target_area_m2": 100,
                 "window_proposal": {
                     "width_mm": 1500, "height_mm": 1350, "sill_height_mm": 850,
                     "preset": "Fixed",
                 }}
            ],
            "window_corner_clearance_mm": 450,
            "window_to_opening_clearance_mm": 500,
        })
        self.assertIn(result["status"], {"PASS", "CONCEPT_LAYOUT_REQUIRES_REVIEW"},
                      json.dumps(result, indent=2))
        window = result["window_placement"]["window_proposals_used"][0]
        self.assertEqual((window["width_mm"], window["height_mm"], window["sill_height_mm"]),
                         (1500, 1350, 850))
        self.assertEqual(window["proposal_source"], "room_project_supplied")
        self.assertEqual(window["proposal_status"], "project_supplied_unreviewed")
        self.assertEqual(result["window_placement"]["window_placement_policy"]["corner_clearance_mm"], 450)
        self.assertEqual(result["window_placement"]["window_placement_policy"]["window_to_opening_clearance_mm"], 500)
        self.assertEqual(result["window_placement"]["window_placement_policy"]["corner_clearance_source"],
                         "project_supplied")

    def test_existing_user_exterior_window_is_preserved_without_duplication(self):
        result = solve_floorplan({
            "floor_plate": {"width_mm": 10000, "depth_mm": 8000},
            "entry_room_id": "living",
            "entry_side": "south",
            "room_program": [{"id": "living", "name": "Living Room", "target_area_m2": 80}],
            "openings": [{
                "id": "user-living-window", "kind": "window", "room_id": "living",
                "wall": "west", "offset_mm": 2000, "width_mm": 1200,
                "height_mm": 1200, "sill_height_mm": 900,
            }],
        })
        self.assertIn(
            result["status"], {"PASS", "CONCEPT_LAYOUT_REQUIRES_REVIEW"},
            json.dumps(result, indent=2),
        )
        windows = [
            opening for opening in result["native_floor_plan_contract"]["openings"]
            if opening["kind"] == "window"
        ]
        self.assertEqual(len(windows), 1)
        self.assertEqual(windows[0]["id"], "user-living-window")
        self.assertEqual(result["window_placement"]["automatic_window_count"], 0)

    def test_room_without_an_exterior_wall_is_not_given_a_fabricated_window(self):
        room = {
            "id": "internal-study",
            "name": "Internal Study",
            "kind": "room",
            "space_type": "study",
            "window_exception": None,
        }
        openings, report = _automatic_exterior_window_openings(
            [room],
            {"internal-study": Rect(2500, 2500, 5000, 5000)},
            [],
            10000,
            10000,
            {"building_type": "residential"},
            3000,
        )
        self.assertEqual(openings, [])
        self.assertEqual(report["automatic_window_count"], 0)
        self.assertEqual(
            report["rooms_without_a_usable_exterior_window_run"][0]["room_id"],
            "internal-study",
        )

    def test_one_full_plate_space_does_not_get_an_inner_wall_box(self):
        result = solve_floorplan({
            "floor_plate": {"width_mm": 10000, "depth_mm": 10000},
            "entry_room_id": "open_plan",
            "room_program": [
                {"id": "open_plan", "name": "Open Plan Living", "target_area_m2": 100,
                 "preferred_aspect_ratio": 1.0},
            ],
        })
        self.assertEqual(result["status"], "PASS", json.dumps(result, indent=2))
        self.assertEqual(len(result["native_wall_segments"]), 4)
        self.assertEqual({item["kind"] for item in result["native_wall_segments"]}, {"exterior"})

    def test_ten_bedroom_mansion_reports_room_area_and_places_room_rectangles(self):
        rooms = [
            {"id": "master", "name": "Master Bedroom", "room_type": "master_bedroom", "target_area_m2": 26},
            *[
                {"id": f"bedroom_{i}", "name": f"Bedroom {i}", "room_type": "bedroom", "target_area_m2": 17}
                for i in range(2, 11)
            ],
            {"id": "sitting", "name": "Main Sitting Room", "target_area_m2": 48},
            {"id": "family", "name": "Family Lounge", "target_area_m2": 32},
            {"id": "dining", "name": "Dining Room", "target_area_m2": 26},
            {"id": "kitchen", "name": "Kitchen", "target_area_m2": 28},
            {"id": "pantry", "name": "Pantry", "target_area_m2": 8},
            *[
                {
                    "id": f"ensuite_{i}", "name": f"Ensuite {i}", "room_type": "ensuite",
                    "ensuite_for_room_id": "master" if i == 1 else f"bedroom_{i}",
                    "target_area_m2": 5,
                }
                for i in range(1, 11)
            ],
            {"id": "guest_wc", "name": "Guest WC", "target_area_m2": 4},
            {"id": "office", "name": "Office", "target_area_m2": 20},
            {"id": "study", "name": "Study", "target_area_m2": 16},
            {"id": "laundry", "name": "Laundry", "target_area_m2": 10},
            {"id": "store", "name": "Store", "target_area_m2": 12},
            {"id": "gym", "name": "Gym", "target_area_m2": 24},
            {"id": "foyer", "name": "Foyer", "target_area_m2": 10},
        ]
        brief = {
            "floor_plate": {"width_mm": 30000, "depth_mm": 20000},
            "entry_room_id": "foyer",
            "entry_side": "south",
            "area_reserves_m2": {
                "walls_and_structure": 40,
                "stairs_and_lift": 24,
                "circulation": 24,
                "services_and_shafts": 12,
            },
            "room_program": rooms,
        }
        result = solve_floorplan(brief)
        self.assertIn(result["status"], {"PASS", "CONCEPT_LAYOUT_REQUIRES_REVIEW"})
        self.assertEqual(len(result["placements"]), len(rooms) + 3)
        self.assertAlmostEqual(result["area_budget"]["gross_floor_plate_area_m2"], 600.0)
        self.assertAlmostEqual(result["area_budget"]["room_target_area_m2"], 467.0, places=3)
        self.assertLessEqual(
            result["area_budget"]["room_target_area_m2"] + result["area_budget"]["reserved_area_total_m2"],
            600.0,
        )
        annotations = result["room_area_annotations"]
        self.assertEqual(len(annotations), len(rooms))
        self.assertTrue(all("m²" in item["text"] for item in annotations))
        native_rooms = {
            room["id"]: room for room in result["native_floor_plan_contract"]["rooms"]
        }
        for index in range(1, 11):
            ensuite_id = f"ensuite_{index}"
            bedroom_id = "master" if index == 1 else f"bedroom_{index}"
            self.assertEqual(native_rooms[ensuite_id]["ensuite_for_room_id"], bedroom_id)
            connecting_doors = [
                opening for opening in result["native_floor_plan_contract"]["openings"]
                if opening["kind"] == "door"
                and opening["room_id"] == ensuite_id
                and opening["destination_room_id"] == bedroom_id
            ]
            self.assertEqual(len(connecting_doors), 1)
            self.assertEqual(connecting_doors[0]["wall_boundary_context"], "shared_room_boundary")
            self.assertGreaterEqual(connecting_doors[0]["width_mm"], 900)
        self.assertFalse(result["workspace_status"] == "READY_FOR_WORKSPACE_REVIEW"
                         and result["native_floor_plan_contract"]["residential_window_policy"]["status"] != "complete")
        self.assertEqual({item["room_id"] for item in annotations}, {item["id"] for item in rooms})

    def test_unregistered_space_requires_explicit_project_aspect_ratio(self):
        with self.assertRaisesRegex(FloorplanSolveError, "no registered Next3D room profile"):
            solve_floorplan({
                "floor_plate": {"width_mm": 5000, "depth_mm": 5000},
                "room_program": [
                    {"id": "prototype-lab", "name": "Prototype Lab", "target_area_m2": 16}
                ],
            })

    def test_unregistered_space_can_only_use_a_clearly_explicit_project_aspect_ratio(self):
        result = solve_floorplan({
            "floor_plate": {"width_mm": 8000, "depth_mm": 8000},
            "entry_room_id": "prototype-lab",
            "entry_side": "south",
            "room_program": [
                {"id": "prototype-lab", "name": "Prototype Lab", "target_area_m2": 16,
                 "preferred_aspect_ratio": 1.6,
                 "minimum_width_mm": 3000, "minimum_depth_mm": 3000}
            ],
        })
        self.assertIn(result["status"], {"PASS", "CONCEPT_LAYOUT_REQUIRES_REVIEW"})
        placement = next(item for item in result["placements"] if item["id"] == "prototype-lab")
        self.assertIsNone(placement["room_profile_id"])
        self.assertAlmostEqual(placement["target_area_m2"], 16.0, places=3)

    def test_registered_room_uses_its_catalogue_minimum_clear_dimensions(self):
        result = solve_floorplan({
            "floor_plate": {"width_mm": 8000, "depth_mm": 8000},
            "entry_room_id": "master",
            "entry_side": "south",
            "room_program": [
                {"id": "master", "name": "Master Bedroom", "profile_id": "master_bedroom",
                 "target_area_m2": 21}
            ],
        })
        room = next(item for item in result["placements"] if item["id"] == "master")
        self.assertEqual(room["minimum_clear_dimensions_mm"], {"width": 2600.0, "depth": 3100.0})
        self.assertEqual(
            room["minimum_clear_dimensions_source"],
            {
                "width": "next3d_room_profile_solver_minimum_clear_dimensions",
                "depth": "next3d_room_profile_solver_minimum_clear_dimensions",
            },
        )
        self.assertGreaterEqual(room["width_mm"], 2600.0)
        self.assertGreaterEqual(room["depth_mm"], 3100.0)

    def test_custom_room_requires_explicit_minimum_clear_dimensions(self):
        with self.assertRaisesRegex(FloorplanSolveError, "without complete minimum clear dimensions"):
            solve_floorplan({
                "floor_plate": {"width_mm": 8000, "depth_mm": 8000},
                "room_program": [
                    {"id": "prototype-lab", "name": "Prototype Lab", "target_area_m2": 16,
                     "preferred_aspect_ratio": 1.6}
                ],
            })

    def test_project_minimum_room_edge_is_explicitly_applied_to_custom_room(self):
        result = solve_floorplan({
            "floor_plate": {"width_mm": 8000, "depth_mm": 8000},
            "minimum_room_edge_mm": 2400,
            "entry_room_id": "prototype-lab",
            "room_program": [
                {"id": "prototype-lab", "name": "Prototype Lab", "target_area_m2": 16,
                 "preferred_aspect_ratio": 1.6}
            ],
        })
        room = next(item for item in result["placements"] if item["id"] == "prototype-lab")
        self.assertEqual(room["minimum_clear_dimensions_mm"], {"width": 2400.0, "depth": 2400.0})
        self.assertEqual(
            room["minimum_clear_dimensions_source"],
            {
                "width": "project_minimum_room_edge_mm",
                "depth": "project_minimum_room_edge_mm",
            },
        )

    def test_solver_access_width_is_catalogue_policy_or_explicit_project_input(self):
        proposed = solve_floorplan({
            "floor_plate": {"width_mm": 8000, "depth_mm": 8000},
            "entry_room_id": "living",
            "room_program": [
                {"id": "living", "name": "Living Room", "target_area_m2": 20}
            ],
        })
        self.assertEqual(proposed["entry_access"]["minimum_shared_wall_for_access_mm"], 900.0)
        self.assertEqual(
            proposed["entry_access"]["minimum_shared_wall_for_access_source"],
            "next3d_legacy_draft_solver_policy_unconfirmed",
        )
        self.assertFalse(proposed["entry_access"]["access_policy_statutory"])

        explicit = solve_floorplan({
            "floor_plate": {"width_mm": 8000, "depth_mm": 8000},
            "entry_room_id": "living",
            "minimum_shared_wall_for_access_mm": 850,
            "ensuite_door_width_mm": 850,
            "room_program": [
                {"id": "living", "name": "Living Room", "target_area_m2": 20}
            ],
        })
        self.assertEqual(explicit["entry_access"]["minimum_shared_wall_for_access_mm"], 850.0)
        self.assertEqual(explicit["entry_access"]["minimum_shared_wall_for_access_source"], "user_or_project_supplied")
        self.assertEqual(explicit["entry_access"]["ensuite_door_width_mm"], 850.0)
        self.assertEqual(explicit["entry_access"]["ensuite_door_width_source"], "user_or_project_supplied")

    def test_unknown_area_reserve_is_rejected_instead_of_classified_by_name_tokens(self):
        with self.assertRaisesRegex(FloorplanSolveError, "no registered Next3D reserve profile/category"):
            solve_floorplan({
                "floor_plate": {"width_mm": 8000, "depth_mm": 8000},
                "area_reserves_m2": {"miscellaneous contingency": 2},
                "room_program": [
                    {"id": "living", "name": "Living Room", "target_area_m2": 20}
                ],
            })

    def test_overallocated_room_programme_is_flagged_without_auto_shrinking(self):
        result = solve_floorplan({
            "floor_plate": {"width_mm": 10000, "depth_mm": 10000},
            "area_reserves_m2": {"walls": 10, "stairs_and_lift": 10},
            "room_program": [
                {"id": "living", "name": "Living Room", "target_area_m2": 50},
                {"id": "kitchen", "name": "Kitchen", "target_area_m2": 35},
            ],
        })
        self.assertEqual(result["status"], "AREA_BUDGET_EXCEEDED")
        self.assertEqual(result["placements"], [])
        self.assertFalse(result["automatic_room_resizing"])

    @staticmethod
    def _concave_l_shaped_floorplate():
        return {
            "geometry": {
                "kind": "polygon",
                "components": [{
                    "outer_ring": {
                        "kind": "linear",
                        "points": [
                            [0, 0], [12000, 0], [12000, 6000],
                            [6000, 6000], [6000, 12000], [0, 12000],
                        ],
                    },
                    "holes": [],
                }],
            }
        }

    def test_concave_polygon_floorplate_uses_true_area_and_contains_every_room_zone(self):
        from polygon_floorplate_solver import _read_floorplate, _rect_inside_polygon

        plate = self._concave_l_shaped_floorplate()
        ring, width, depth, actual_area_m2, origin = _read_floorplate(plate["geometry"])
        self.assertEqual((width, depth, origin), (12000.0, 12000.0, (0.0, 0.0)))
        self.assertAlmostEqual(actual_area_m2, 108.0)
        self.assertEqual(width * depth / 1_000_000.0, 144.0)

        result = solve_floorplan({
            "floor_plate": plate,
            "entry_room_id": "entry",
            "room_program": [
                {"id": "entry", "name": "Entry", "target_area_m2": 20,
                 "preferred_aspect_ratio": 1.0, "minimum_width_mm": 3000, "minimum_depth_mm": 3000},
                {"id": "living", "name": "Living Room", "target_area_m2": 20,
                 "preferred_aspect_ratio": 1.0, "minimum_width_mm": 3000, "minimum_depth_mm": 3000},
                {"id": "kitchen", "name": "Kitchen", "target_area_m2": 20,
                 "preferred_aspect_ratio": 1.0, "minimum_width_mm": 3000, "minimum_depth_mm": 3000},
            ],
        })
        self.assertEqual(result["status"], "POLYGONAL_CONCEPT_LAYOUT_REQUIRES_GEOMETRY_REVIEW",
                         json.dumps(result, indent=2))
        self.assertEqual(result["workspace_status"], "POLYGONAL_LAYOUT_PREVIEW_ONLY")
        self.assertAlmostEqual(result["area_budget"]["gross_floor_plate_area_m2"], 108.0)
        self.assertAlmostEqual(result["area_budget"]["bounding_box_area_m2"], 144.0)
        self.assertEqual(len(result["placements"]), 3)
        for item in result["placements"]:
            rect = Rect(item["x_mm"], item["y_mm"], item["width_mm"], item["depth_mm"])
            self.assertTrue(_rect_inside_polygon(rect, ring), item)
            self.assertAlmostEqual(rect.area_m2, item["target_area_m2"], places=3)
        self.assertIsNone(result["native_floor_plan_contract"])
        self.assertEqual(result["native_wall_segments"], [])

    def test_polygon_floorplate_budget_uses_measured_perimeter_area_not_bounding_box(self):
        result = solve_floorplan({
            "floor_plate": self._concave_l_shaped_floorplate(),
            "room_program": [{
                "id": "large-room", "name": "Large Custom Room",
                "target_area_m2": 110, "preferred_aspect_ratio": 1.0,
                "minimum_width_mm": 5000, "minimum_depth_mm": 5000,
            }],
        })
        self.assertEqual(result["status"], "AREA_BUDGET_EXCEEDED")
        self.assertAlmostEqual(result["area_budget"]["gross_floor_plate_area_m2"], 108.0)
        self.assertEqual(result["placements"], [])

    def test_polygon_floorplate_rejects_self_intersection_holes_and_curved_edges(self):
        cases = [
            (
                {"kind": "polygon", "components": [{
                    "outer_ring": {"kind": "linear", "points": [[0, 0], [10000, 10000], [0, 10000], [10000, 0]]},
                    "holes": [],
                }]},
                "self-intersects",
            ),
            (
                {"kind": "polygon", "components": [{
                    "outer_ring": {"kind": "linear", "points": [[0, 0], [10000, 0], [10000, 10000], [0, 10000]]},
                    "holes": [{"kind": "linear", "points": [[3000, 3000], [4000, 3000], [4000, 4000], [3000, 4000]]}],
                }]},
                "does not yet support interior holes",
            ),
            (
                {"kind": "polygon", "components": [{
                    "outer_ring": {"kind": "curve_chain", "segments": []},
                    "holes": [],
                }]},
                "straight linear segments",
            ),
        ]
        for geometry, message in cases:
            with self.subTest(message=message):
                with self.assertRaisesRegex(FloorplanSolveError, message):
                    solve_floorplan({
                        "floor_plate": {"geometry": geometry},
                        "room_program": [{
                            "id": "living", "name": "Living Room", "target_area_m2": 10,
                            "preferred_aspect_ratio": 1.0,
                            "minimum_width_mm": 2000, "minimum_depth_mm": 2000,
                        }],
                    })

    def test_geometric_failure_is_separate_from_area_budget_surplus(self):
        result = solve_floorplan({
            "floor_plate": {"width_mm": 4000, "depth_mm": 4000},
            "area_reserves_m2": {},
            "room_program": [
                {"id": "living", "name": "Living Room", "target_area_m2": 16,
                 "minimum_width_mm": 4500},
            ],
        })
        self.assertEqual(result["status"], "GEOMETRIC_PACKING_FAILED")

    def test_missing_required_adjacency_is_reported_explicitly(self):
        result = solve_floorplan({
            "floor_plate": {"width_mm": 9000, "depth_mm": 9000},
            "entry_room_id": "foyer",
            "room_program": [
                {"id": "foyer", "name": "Foyer", "target_area_m2": 8},
                {"id": "living", "name": "Living Room", "target_area_m2": 20,
                 "must_be_adjacent_to": ["kitchen"]},
                {"id": "kitchen", "name": "Kitchen", "target_area_m2": 12},
            ],
        })
        self.assertIn(result["status"], {"PASS", "CONCEPT_LAYOUT_REQUIRES_REVIEW"})
        if result["status"] != "PASS":
            self.assertTrue(result["unmet_required_adjacencies"])


if __name__ == "__main__":
    unittest.main()
