from __future__ import annotations

import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))

from mep_native_route_bridge import (
    MEPNativeRouteBridgeError,
    build_revit_mep_network_inspection_arguments,
    compile_revit_mep_junction_actions,
)


class RevitMEPNativeTopologyBridgeTests(unittest.TestCase):
    def setUp(self):
        self.route_receipts = [{
            "host_id": "revit", "host_version": "2027", "document_id": "revit-doc-1",
            "status": "succeeded", "verified": True,
            "native_object_ids": ["11", "12", "13"],
        }]
        self.catalogue = {
            "host_id": "revit", "host_version": "2027", "document_id": "revit-doc-1",
            "read_only": True, "mep_connector_inventory_truncated": False,
            "mep_connector_inventory": [
                {
                    "owner_element_id": str(index), "owner_unique_id": "owner-" + str(index),
                    "connector_id": index, "connector_type": "End", "domain": "DomainPiping",
                    "is_connected": False, "origin_mm": [1000, 2000, 4200],
                    "expected_basis_z": basis,
                }
                for index, basis in ((11, [0, 0, 1]), (12, [0, 0, -1]), (13, [1, 0, 0]))
            ],
        }
        self.network = {
            "routes": [
                {"route_id": "R1", "service": "plumbing", "system_id": "cold",
                 "from_node_id": "source", "to_node_id": "tee"},
                {"route_id": "R2", "service": "plumbing", "system_id": "cold",
                 "from_node_id": "tee", "to_node_id": "bath"},
                {"route_id": "R3", "service": "plumbing", "system_id": "cold",
                 "from_node_id": "tee", "to_node_id": "kitchen"},
            ],
            "junctions": [
                {"node_id": "source", "service": "plumbing", "system_id": "cold",
                 "fitting_type": "terminal", "source_reference": "pump connection"},
                {"node_id": "tee", "service": "plumbing", "system_id": "cold",
                 "fitting_type": "tee", "native_fitting_reference": "project pipe routing preference",
                 "source_reference": "approved three-way branch detail"},
                {"node_id": "bath", "service": "plumbing", "system_id": "cold",
                 "fitting_type": "terminal", "source_reference": "bathroom fixture"},
                {"node_id": "kitchen", "service": "plumbing", "system_id": "cold",
                 "fitting_type": "terminal", "source_reference": "kitchen fixture"},
            ],
        }
        self.fitting_binding = {
            "route_kind": "pipe",
            "coordinate_system": "project_internal_origin",
            "center_mm": [1000, 2000, 4200],
            "run_start": {
                "element_id": "11", "element_unique_id": "owner-11", "connector_id": 11,
                "expected_origin_mm": [1000, 2000, 4200], "expected_basis_z": [0, 0, 1],
            },
            "run_end": {
                "element_id": "12", "element_unique_id": "owner-12", "connector_id": 12,
                "expected_origin_mm": [1000, 2000, 4200], "expected_basis_z": [0, 0, -1],
            },
            "branch": {
                "element_id": "13", "element_unique_id": "owner-13", "connector_id": 13,
                "expected_origin_mm": [1000, 2000, 4200], "expected_basis_z": [1, 0, 0],
            },
        }

    def test_compiles_reviewed_tee_topology_to_native_revit_fitting_action(self):
        result = compile_revit_mep_junction_actions(
            self.network,
            revit_mep_catalogue=self.catalogue,
            route_creation_receipts=self.route_receipts,
            fitting_bindings_by_junction_id={"tee": self.fitting_binding},
        )
        self.assertEqual(result["status"], "ready_for_explicit_approval")
        self.assertEqual(result["actions"][0]["tool_id"], "revit.create_mep_tee")
        args = result["actions"][0]["arguments"]
        self.assertEqual(args["route_kind"], "pipe")
        self.assertEqual(args["run_start"]["element_id"], "11")
        self.assertEqual(args["run_end"]["element_id"], "12")
        self.assertEqual(args["branch"]["element_id"], "13")
        self.assertFalse(result["network_connectivity_verified"])

    def test_rejects_duplicate_native_connector_owners_for_tee(self):
        binding = dict(self.fitting_binding)
        binding["branch"] = dict(self.fitting_binding["run_start"])
        with self.assertRaisesRegex(MEPNativeRouteBridgeError, "three distinct native"):
            compile_revit_mep_junction_actions(
                self.network, revit_mep_catalogue=self.catalogue,
                route_creation_receipts=self.route_receipts,
                fitting_bindings_by_junction_id={"tee": binding},
            )

    def test_rejects_stale_or_already_connected_tee_connector(self):
        self.catalogue["mep_connector_inventory"][2]["is_connected"] = True
        with self.assertRaisesRegex(MEPNativeRouteBridgeError, "already connected"):
            compile_revit_mep_junction_actions(
                self.network, revit_mep_catalogue=self.catalogue,
                route_creation_receipts=self.route_receipts,
                fitting_bindings_by_junction_id={"tee": self.fitting_binding},
            )

    def test_rejects_fitting_connectors_not_created_by_the_verified_route_receipts(self):
        receipts = [dict(self.route_receipts[0], native_object_ids=["11", "12"])]
        with self.assertRaisesRegex(MEPNativeRouteBridgeError, "must come from the verified route-creation receipts"):
            compile_revit_mep_junction_actions(
                self.network, revit_mep_catalogue=self.catalogue,
                route_creation_receipts=receipts,
                fitting_bindings_by_junction_id={"tee": self.fitting_binding},
            )

    def test_rejects_non_tee_native_fitting_not_yet_supported(self):
        network = {
            "routes": [
                {"route_id": "R1", "service": "plumbing", "system_id": "cold",
                 "from_node_id": "source", "to_node_id": "tee"},
                {"route_id": "R2", "service": "plumbing", "system_id": "cold",
                 "from_node_id": "tee", "to_node_id": "bath"},
            ],
            "junctions": [
                {"node_id": "source", "service": "plumbing", "system_id": "cold",
                 "fitting_type": "terminal", "source_reference": "pump connection"},
                {"node_id": "tee", "service": "plumbing", "system_id": "cold",
                 "fitting_type": "union", "native_fitting_reference": "union routing preference",
                 "source_reference": "approved inline coupling detail"},
                {"node_id": "bath", "service": "plumbing", "system_id": "cold",
                 "fitting_type": "terminal", "source_reference": "bathroom fixture"},
            ],
        }
        with self.assertRaisesRegex(MEPNativeRouteBridgeError, "supports tee fittings only"):
            compile_revit_mep_junction_actions(
                network, revit_mep_catalogue=self.catalogue,
                route_creation_receipts=self.route_receipts,
                fitting_bindings_by_junction_id={"tee": self.fitting_binding},
            )

    def test_builds_post_creation_network_audit_from_exact_native_receipts(self):
        route_receipt = {
            "host_id": "revit", "host_version": "2027", "document_id": "revit-doc-1",
            "status": "succeeded", "verified": True,
            "native_object_ids": ["101", "102"],
        }
        tee_receipt = {
            "host_id": "revit", "host_version": "2027", "document_id": "revit-doc-1",
            "status": "succeeded", "verified": True,
            "native_object_ids": ["201"],
        }
        post_create_catalogue = dict(self.catalogue)
        post_create_catalogue["mep_connector_inventory"] = [
            {
                "owner_element_id": "301", "owner_unique_id": "pump-unique",
                "connector_id": 5, "connector_type": "End", "domain": "DomainPiping",
                "is_connected": False, "origin_mm": [0, 0, 0], "expected_basis_z": [0, 0, -1],
            },
            {
                "owner_element_id": "101", "owner_unique_id": "created-route-101",
                "connector_id": 1, "connector_type": "End", "domain": "DomainPiping",
                "is_connected": True, "origin_mm": [0, 0, 0], "expected_basis_z": [0, 0, 1],
            },
            {
                "owner_element_id": "102", "owner_unique_id": "created-route-102",
                "connector_id": 2, "connector_type": "End", "domain": "DomainPiping",
                "is_connected": True, "origin_mm": [0, 0, 0], "expected_basis_z": [0, 0, -1],
            },
            {
                "owner_element_id": "201", "owner_unique_id": "created-fitting-201",
                "connector_id": 3, "connector_type": "End", "domain": "DomainPiping",
                "is_connected": True, "origin_mm": [0, 0, 0], "expected_basis_z": [1, 0, 0],
            },
        ]
        arguments = build_revit_mep_network_inspection_arguments(
            revit_mep_catalogue=post_create_catalogue,
            route_creation_receipts=[route_receipt],
            fitting_creation_receipts=[tee_receipt],
            terminal_element_ids=["301"],
            permitted_open_end_connectors=[{
                "element_id": "301", "element_unique_id": "pump-unique", "connector_id": 5,
            }],
        )
        self.assertEqual(arguments["seed_element_ids"], ["301"])
        self.assertEqual(
            set(arguments["expected_component_element_ids"]),
            {"101", "102", "201", "301"},
        )
        self.assertEqual(arguments["permitted_open_end_connectors"][0]["connector_id"], 5)

    def test_rejects_unverified_or_cross_document_native_receipt_before_network_audit(self):
        bad_receipt = {
            "host_id": "revit", "host_version": "2027", "document_id": "another-doc",
            "status": "succeeded", "verified": True, "native_object_ids": ["101"],
        }
        with self.assertRaisesRegex(MEPNativeRouteBridgeError, "same active project/version"):
            build_revit_mep_network_inspection_arguments(
                revit_mep_catalogue=self.catalogue,
                route_creation_receipts=[bad_receipt],
                fitting_creation_receipts=[],
                terminal_element_ids=["11"],
                permitted_open_end_connectors=[],
            )

    def test_allows_closed_verified_component_without_permitted_open_end_connectors(self):
        closed_catalogue = dict(self.catalogue)
        closed_catalogue["mep_connector_inventory"] = list(self.catalogue["mep_connector_inventory"]) + [{
            "owner_element_id": "101", "owner_unique_id": "closed-route-101",
            "connector_id": 1, "connector_type": "End", "domain": "DomainPiping",
            "is_connected": True, "origin_mm": [0, 0, 0], "expected_basis_z": [0, 0, 1],
        }]
        arguments = build_revit_mep_network_inspection_arguments(
            revit_mep_catalogue=closed_catalogue,
            route_creation_receipts=[{
                "host_id": "revit", "host_version": "2027", "document_id": "revit-doc-1",
                "status": "succeeded", "verified": True, "native_object_ids": ["101"],
            }],
            fitting_creation_receipts=[],
            terminal_element_ids=["11"],
            permitted_open_end_connectors=[],
        )
        self.assertEqual(arguments["permitted_open_end_connectors"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
