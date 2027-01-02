from __future__ import annotations

import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))

from building_level_stack import assemble_level_stack
from mep_native_route_bridge import (
    MEPNativeRouteBridgeError,
    build_revit_riser_clearance_inspection_arguments,
    compile_revit_mep_riser_actions,
)


class RevitRiserBridgeTests(unittest.TestCase):
    def setUp(self):
        self.stack = assemble_level_stack(
            plot={"width_mm": 20000, "depth_mm": 24000},
            levels=[
                {
                    "level_id": "ground", "level_name": "Ground",
                    "floor_to_floor_height_mm": 4200,
                    "clear_ceiling_height_mm": 3900,
                    "slab_thickness_mm": 200,
                    "ceiling_service_zone_mm": 100,
                    "floor_plate": {"x_mm": 0, "y_mm": 0, "width_mm": 12000, "depth_mm": 18000},
                },
                {
                    "level_id": "first", "level_name": "First",
                    "floor_to_floor_height_mm": 3200,
                    "clear_ceiling_height_mm": 2800,
                    "slab_thickness_mm": 200,
                    "ceiling_service_zone_mm": 100,
                    "floor_plate": {"x_mm": 1500, "y_mm": 1000, "width_mm": 9000, "depth_mm": 14000},
                },
            ],
        )
        self.route = {
            "route_id": "R-PL-01", "service": "plumbing",
            "system_id": "soil-stack-01", "shaft_id": "bathroom-shaft-01",
            "from_level_id": "ground", "to_level_id": "first",
            "start_point_mm": [5000, 6000, 0],
            "end_point_mm": [5000, 6000, 4200],
            "source_reference": "approved architectural shaft GA-01",
        }
        self.catalogue = {
            "schema_version": "nextai.revit-mep-type-catalog.v1",
            "host_id": "revit", "host_version": "2027", "document_id": "revit-doc-1",
            "read_only": True,
            "levels": [
                {"id": "100", "unique_id": "level-ground", "name": "Ground", "elevation_mm": 0},
                {"id": "200", "unique_id": "level-first", "name": "First", "elevation_mm": 4200},
            ],
            "pipe_system_types": [{"id": "400", "unique_id": "pipe-system", "name": "Domestic Cold Water"}],
            "pipe_types": [{"id": "300", "unique_id": "pipe-type", "name": "Standard Pipe"}],
            "mechanical_system_types": [{"id": "410", "unique_id": "duct-system", "name": "Supply Air"}],
            "duct_types": [{"id": "310", "unique_id": "duct-type", "name": "Rectangular Duct"}],
            "conduit_types": [{"id": "320", "unique_id": "conduit-type", "name": "EMT"}],
            "cable_tray_types": [{"id": "330", "unique_id": "tray-type", "name": "Ladder Tray"}],
            "mep_connector_inventory_truncated": False,
            "mep_connector_inventory": [
                {
                    "owner_element_id": "601", "owner_unique_id": "terminal-bottom",
                    "connector_id": 1, "connector_type": "End", "domain": "DomainPiping",
                    "is_connected": False, "origin_mm": [5000, 6000, 0],
                    "expected_basis_z": [0, 0, 1],
                },
                {
                    "owner_element_id": "602", "owner_unique_id": "terminal-top",
                    "connector_id": 2, "connector_type": "End", "domain": "DomainPiping",
                    "is_connected": False, "origin_mm": [5000, 6000, 4200],
                    "expected_basis_z": [0, 0, -1],
                },
            ],
        }
        self.clearance_scan = {
            "host_id": "revit", "host_version": "2027", "document_id": "revit-doc-1",
            "read_only": True, "status": "clear", "route_count": 1,
            "linked_model_count": 0, "linked_model_geometry_inspected": False,
            "routes": [{
                "route_id": "R-PL-01", "status": "clear", "obstruction_count": 0,
                "start_mm": [5000, 6000, 0], "end_mm": [5000, 6000, 4200],
                "profile_width_mm": 100, "profile_depth_mm": 100,
                "additional_clearance_mm": 0,
                "obstruction_inventory_truncated": False,
                "ignored_endpoint_element_ids": ["601", "602"],
            }],
        }
        self.openings = {
            "host_id": "revit", "host_version": "2027", "document_id": "revit-doc-1",
            "read_only": True, "openings_truncated": False, "floors_truncated": False,
            "linked_model_count": 0,
            "openings": [
                {
                    "element_id": "700", "unique_id": "shaft-opening-unique",
                    "host_element_id": "", "host_unique_id": "",
                    "bounding_box_mm": {"min_mm": [4800, 5800, -200], "max_mm": [5200, 6200, 4400]},
                    "boundary_points_mm": [[4800, 5800], [5200, 5800], [5200, 6200], [4800, 6200]],
                },
                {
                    "element_id": "701", "unique_id": "slab-opening-unique",
                    "host_element_id": "800", "host_unique_id": "floor-unique",
                    "bounding_box_mm": {"min_mm": [4800, 5800, 4000], "max_mm": [5200, 6200, 4200]},
                    "boundary_points_mm": [[4800, 5800], [5200, 5800], [5200, 6200], [4800, 6200]],
                },
            ],
            "floors": [
                {
                    "element_id": "800", "unique_id": "floor-unique",
                    "bounding_box_mm": {"min_mm": [0, 0, 4000], "max_mm": [12000, 18000, 4200]},
                },
            ],
        }
        self.binding = {
            "shaft_id": "bathroom-shaft-01",
            "shaft_opening_element_id": "700", "shaft_opening_unique_id": "shaft-opening-unique",
            "route_kind": "pipe", "system_type_id": "400", "curve_type_id": "300",
            "segment_level_id": "100", "diameter_mm": 100,
            "start_connection": {
                "element_id": "601", "element_unique_id": "terminal-bottom", "connector_id": 1,
                "expected_origin_mm": [5000, 6000, 0], "expected_basis_z": [0, 0, 1],
            },
            "end_connection": {
                "element_id": "602", "element_unique_id": "terminal-top", "connector_id": 2,
                "expected_origin_mm": [5000, 6000, 4200], "expected_basis_z": [0, 0, -1],
            },
        }

    def compile(self):
        return compile_revit_mep_riser_actions(
            self.stack, [self.route],
            revit_mep_catalogue=self.catalogue,
            level_element_ids_by_building_level_id={"ground": "100", "first": "200"},
            route_bindings_by_route_id={"R-PL-01": self.binding},
            coordinate_transform_matrix_mm=[
                [1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1],
            ],
            opening_inventory=self.openings,
            route_clearance_scan=self.clearance_scan,
        )

    def test_builds_read_only_revit_solid_clearance_scan_arguments_from_live_endpoint_bindings(self):
        args = build_revit_riser_clearance_inspection_arguments(
            [self.route],
            route_bindings_by_route_id={"R-PL-01": self.binding},
            coordinate_transform_matrix_mm=[
                [1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1],
            ],
            additional_clearance_mm=20,
        )
        self.assertEqual(args["routes"][0]["route_id"], "R-PL-01")
        self.assertEqual(args["routes"][0]["profile_width_mm"], 100)
        self.assertEqual(args["routes"][0]["additional_clearance_mm"], 20)
        self.assertEqual(
            {row["element_id"] for row in args["routes"][0]["allowed_endpoint_elements"]},
            {"601", "602"},
        )

    def test_rejects_clearance_scan_with_host_model_obstructions(self):
        self.clearance_scan["routes"][0]["status"] = "obstructed_or_incomplete"
        self.clearance_scan["routes"][0]["obstruction_count"] = 1
        with self.assertRaisesRegex(MEPNativeRouteBridgeError, "detected obstruction"):
            self.compile()

    def test_rejects_clearance_receipt_for_smaller_or_stale_route_envelope(self):
        self.clearance_scan["routes"][0]["profile_width_mm"] = 50
        with self.assertRaisesRegex(MEPNativeRouteBridgeError, "profile_width_mm does not match"):
            self.compile()

    def test_rejects_clearance_receipt_for_different_route_coordinates(self):
        self.clearance_scan["routes"][0]["end_mm"] = [5000, 6000, 4000]
        with self.assertRaisesRegex(MEPNativeRouteBridgeError, "end_mm does not match"):
            self.compile()

    def test_rejects_clearance_scan_from_another_host_document(self):
        self.clearance_scan["document_id"] = "stale-document"
        with self.assertRaisesRegex(MEPNativeRouteBridgeError, "same active document/version"):
            self.compile()

    def test_rejects_clearance_scan_that_excluded_different_endpoint_owners(self):
        self.clearance_scan["routes"][0]["ignored_endpoint_element_ids"] = ["601", "999"]
        with self.assertRaisesRegex(MEPNativeRouteBridgeError, "excluded different endpoint owners"):
            self.compile()

    def test_compiles_riser_to_existing_native_revit_pipe_route_tool(self):
        result = self.compile()
        self.assertEqual(result["status"], "ready_for_explicit_approval")
        self.assertEqual(result["native_tool"], "revit.create_mep_route")
        self.assertEqual(result["document_id"], "revit-doc-1")
        action = result["actions"][0]
        self.assertEqual(action["tool_id"], "revit.create_mep_route")
        args = action["arguments"]
        self.assertEqual(args["route_kind"], "pipe")
        self.assertEqual(args["system_type_id"], "400")
        self.assertEqual(args["curve_type_id"], "300")
        self.assertEqual(args["segment_level_ids"], ["100"])
        self.assertEqual(args["points_mm"], [[5000, 6000, 0], [5000, 6000, 4200]])
        self.assertEqual(args["start_connection"]["element_unique_id"], "terminal-bottom")
        self.assertEqual(args["end_connection"]["element_unique_id"], "terminal-top")
        self.assertTrue(action["required_preconditions"]["explicit_local_user_approval_required"])
        self.assertFalse(result["native_execution_performed"])
        self.assertFalse(result["full_building_network_graph_verified"])

    def test_rejects_unverified_slab_penetration(self):
        self.openings["openings"] = [self.openings["openings"][0]]
        with self.assertRaisesRegex(MEPNativeRouteBridgeError, "without a verified hosted penetration"):
            self.compile()

    def test_rejects_shaft_that_does_not_contain_full_route_profile(self):
        self.openings["openings"][0]["boundary_points_mm"] = [
            [4990, 5990], [5010, 5990], [5010, 6010], [4990, 6010],
        ]
        with self.assertRaisesRegex(MEPNativeRouteBridgeError, "does not contain the full route profile"):
            self.compile()

    def test_rejects_route_without_both_live_connector_references(self):
        self.binding["end_connection"] = None
        with self.assertRaisesRegex(MEPNativeRouteBridgeError, "end_connection must be an exact connector"):
            self.compile()

    def test_rejects_stale_or_cross_document_opening_inventory(self):
        self.openings["document_id"] = "another-revit-doc"
        with self.assertRaisesRegex(MEPNativeRouteBridgeError, "different host sessions"):
            self.compile()

    def test_rejects_linked_models_until_link_geometry_is_coordinated(self):
        self.openings["linked_model_count"] = 1
        with self.assertRaisesRegex(MEPNativeRouteBridgeError, "Linked Revit models"):
            self.compile()

    def test_rejects_native_type_not_present_in_live_project_catalogue(self):
        self.binding["curve_type_id"] = "9999"
        with self.assertRaisesRegex(MEPNativeRouteBridgeError, "curve_type_id is not from the active"):
            self.compile()

    def test_rejects_connector_that_has_already_been_consumed(self):
        self.catalogue["mep_connector_inventory"][0]["is_connected"] = True
        with self.assertRaisesRegex(MEPNativeRouteBridgeError, "already connected"):
            self.compile()

    def test_rejects_non_rigid_or_non_vertical_coordinate_registration(self):
        with self.assertRaisesRegex(MEPNativeRouteBridgeError, "preserve the vertical Z axis"):
            compile_revit_mep_riser_actions(
                self.stack, [self.route],
                revit_mep_catalogue=self.catalogue,
                level_element_ids_by_building_level_id={"ground": "100", "first": "200"},
                route_bindings_by_route_id={"R-PL-01": self.binding},
                coordinate_transform_matrix_mm=[
                    [1, 0, 0, 0], [0, 0, -1, 0], [0, 1, 0, 0], [0, 0, 0, 1],
                ],
                opening_inventory=self.openings,
                route_clearance_scan=self.clearance_scan,
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
