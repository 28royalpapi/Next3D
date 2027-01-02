from __future__ import annotations

import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))

from mep_network_coordination import (
    MEPNetworkCoordinationError,
    validate_mep_cross_discipline_clearances,
    validate_mep_network_topology,
)


class MEPNetworkTopologyTests(unittest.TestCase):
    def test_accepts_complete_terminal_tee_network_with_native_fitting_reference(self):
        routes = [
            {"route_id": "R1", "service": "plumbing", "system_id": "cold", "from_node_id": "source", "to_node_id": "tee"},
            {"route_id": "R2", "service": "plumbing", "system_id": "cold", "from_node_id": "tee", "to_node_id": "bath"},
            {"route_id": "R3", "service": "plumbing", "system_id": "cold", "from_node_id": "tee", "to_node_id": "kitchen"},
        ]
        junctions = [
            {"node_id": "source", "service": "plumbing", "system_id": "cold", "fitting_type": "terminal", "source_reference": "pump P-01"},
            {"node_id": "tee", "service": "plumbing", "system_id": "cold", "fitting_type": "tee",
             "native_fitting_reference": "active-project fitting type T-01", "source_reference": "approved schematic"},
            {"node_id": "bath", "service": "plumbing", "system_id": "cold", "fitting_type": "terminal", "source_reference": "fixture F-01"},
            {"node_id": "kitchen", "service": "plumbing", "system_id": "cold", "fitting_type": "terminal", "source_reference": "fixture F-02"},
        ]
        result = validate_mep_network_topology(routes, junctions)
        self.assertEqual(result["status"], "topology_validated")
        self.assertEqual(result["route_count"], 3)
        self.assertEqual(result["fitting_counts"]["tee"], 1)
        self.assertFalse(result["native_network_readback_performed"])

    def test_rejects_tee_without_three_incident_routes(self):
        routes = [
            {"route_id": "R1", "service": "plumbing", "system_id": "cold", "from_node_id": "source", "to_node_id": "tee"},
            {"route_id": "R2", "service": "plumbing", "system_id": "cold", "from_node_id": "tee", "to_node_id": "bath"},
        ]
        junctions = [
            {"node_id": "source", "service": "plumbing", "system_id": "cold", "fitting_type": "terminal", "source_reference": "source"},
            {"node_id": "tee", "service": "plumbing", "system_id": "cold", "fitting_type": "tee",
             "native_fitting_reference": "type T-01", "source_reference": "reviewed"},
            {"node_id": "bath", "service": "plumbing", "system_id": "cold", "fitting_type": "terminal", "source_reference": "fixture"},
        ]
        with self.assertRaisesRegex(MEPNetworkCoordinationError, "degree 2.*requires degree 3"):
            validate_mep_network_topology(routes, junctions)

    def test_requires_live_native_fitting_reference_for_branch_junction(self):
        routes = [
            {"route_id": "R1", "service": "plumbing", "system_id": "cold", "from_node_id": "a", "to_node_id": "b"},
            {"route_id": "R2", "service": "plumbing", "system_id": "cold", "from_node_id": "b", "to_node_id": "c"},
        ]
        junctions = [
            {"node_id": "a", "service": "plumbing", "system_id": "cold", "fitting_type": "terminal", "source_reference": "a"},
            {"node_id": "b", "service": "plumbing", "system_id": "cold", "fitting_type": "union", "source_reference": "approved"},
            {"node_id": "c", "service": "plumbing", "system_id": "cold", "fitting_type": "terminal", "source_reference": "c"},
        ]
        with self.assertRaisesRegex(MEPNetworkCoordinationError, "native fitting reference"):
            validate_mep_network_topology(routes, junctions)

    def test_rejects_mixed_systems_at_a_junction(self):
        routes = [
            {"route_id": "R1", "service": "plumbing", "system_id": "cold", "from_node_id": "a", "to_node_id": "b"},
            {"route_id": "R2", "service": "plumbing", "system_id": "hot", "from_node_id": "b", "to_node_id": "c"},
        ]
        junctions = [
            {"node_id": "a", "service": "plumbing", "system_id": "cold", "fitting_type": "terminal", "source_reference": "a"},
            {"node_id": "b", "service": "plumbing", "system_id": "cold", "fitting_type": "union",
             "native_fitting_reference": "type U-01", "source_reference": "reviewed"},
            {"node_id": "c", "service": "plumbing", "system_id": "hot", "fitting_type": "terminal", "source_reference": "c"},
        ]
        with self.assertRaisesRegex(MEPNetworkCoordinationError, "mixes service disciplines or system identities"):
            validate_mep_network_topology(routes, junctions)


class MEPCrossDisciplineClearanceTests(unittest.TestCase):
    def setUp(self):
        self.routes = [
            {"route_id": "R-PL", "service": "plumbing", "start_point_mm": [0, 0, 0],
             "end_point_mm": [0, 0, 4000], "profile_width_mm": 100, "profile_depth_mm": 100},
            {"route_id": "R-EL", "service": "electrical", "start_point_mm": [500, 0, 0],
             "end_point_mm": [500, 0, 4000], "profile_width_mm": 100, "profile_depth_mm": 100},
            {"route_id": "R-HV", "service": "mechanical", "start_point_mm": [1000, 0, 0],
             "end_point_mm": [1000, 0, 4000], "profile_width_mm": 150, "profile_depth_mm": 100},
        ]
        self.rules = [
            {"service_a": "plumbing", "service_b": "electrical", "minimum_clearance_mm": 100,
             "design_basis": "project coordination matrix", "source_reference": "MEP-COORD-01"},
            {"service_a": "electrical", "service_b": "mechanical", "minimum_clearance_mm": 100,
             "design_basis": "project coordination matrix", "source_reference": "MEP-COORD-01"},
            {"service_a": "plumbing", "service_b": "mechanical", "minimum_clearance_mm": 100,
             "design_basis": "project coordination matrix", "source_reference": "MEP-COORD-01"},
        ]

    def test_accepts_routes_when_every_required_pair_meets_explicit_clearance(self):
        result = validate_mep_cross_discipline_clearances(self.routes, self.rules)
        self.assertEqual(result["status"], "submitted_riser_clearances_verified")
        self.assertEqual(result["comparison_count"], 3)
        self.assertFalse(result["whole_building_clash_detection_performed"])

    def test_rejects_cross_discipline_riser_clash(self):
        self.routes[1]["start_point_mm"] = [120, 0, 0]
        self.routes[1]["end_point_mm"] = [120, 0, 4000]
        with self.assertRaisesRegex(MEPNetworkCoordinationError, "clashes or insufficient clearances"):
            validate_mep_cross_discipline_clearances(self.routes, self.rules)

    def test_requires_explicit_rule_for_each_discipline_pair(self):
        with self.assertRaisesRegex(MEPNetworkCoordinationError, "Missing explicit clearance rules"):
            validate_mep_cross_discipline_clearances(self.routes, self.rules[:2])

    def test_rejects_clearance_rule_without_reviewable_basis_and_source(self):
        self.rules[0]["design_basis"] = ""
        with self.assertRaisesRegex(MEPNetworkCoordinationError, "design_basis and source_reference"):
            validate_mep_cross_discipline_clearances(self.routes, self.rules)

    def test_accepts_signed_project_world_coordinates(self):
        routes = [
            {"route_id": "R-PL", "service": "plumbing", "start_point_mm": [-2000, -1000, 0],
             "end_point_mm": [-2000, -1000, 4000], "profile_width_mm": 100, "profile_depth_mm": 100},
            {"route_id": "R-EL", "service": "electrical", "start_point_mm": [-1500, -1000, 0],
             "end_point_mm": [-1500, -1000, 4000], "profile_width_mm": 100, "profile_depth_mm": 100},
        ]
        rules = [{
            "service_a": "plumbing", "service_b": "electrical", "minimum_clearance_mm": 100,
            "design_basis": "project coordination matrix", "source_reference": "MEP-COORD-01",
        }]
        self.assertEqual(
            validate_mep_cross_discipline_clearances(routes, rules)["status"],
            "submitted_riser_clearances_verified",
        )

    def test_rejects_duplicate_clearance_rule(self):
        self.rules.append(dict(self.rules[0]))
        with self.assertRaisesRegex(MEPNetworkCoordinationError, "Duplicate cross-discipline"):
            validate_mep_cross_discipline_clearances(self.routes, self.rules)


if __name__ == "__main__":
    unittest.main(verbosity=2)
