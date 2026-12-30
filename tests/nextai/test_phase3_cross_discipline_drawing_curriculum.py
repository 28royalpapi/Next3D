from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PATH = ROOT / "training" / "nextai" / "operator_phase3" / "NEXTAI_CROSS_DISCIPLINE_DRAWING_CURRICULUM.v1.json"


class CrossDisciplineDrawingCurriculumTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.curriculum = json.loads(PATH.read_text(encoding="utf-8"))

    def test_architecture_recognizes_doors_windows_and_preserves_hosted_topology(self):
        architecture = self.curriculum["architecture"]
        self.assertIn("door_classification", architecture["recognition"])
        self.assertIn("window_classification", architecture["recognition"])
        self.assertIn("wall-host relationship", " ".join(architecture["recognition"]["door_classification"]))
        self.assertTrue(any("hosted openings remain attached" in item for item in architecture["topology_invariants"]))
        self.assertIn("resize_existing_window", architecture["editing_tasks"])
        self.assertIn("move_existing_door", architecture["editing_tasks"])

    def test_window_resize_requires_exact_object_id_and_before_after_preservation(self):
        actions = self.curriculum["architecture"]["editing_tasks"]["resize_existing_window"]
        joined = " ".join(actions)
        self.assertIn("exact existing window ID", joined)
        self.assertIn("host wall", joined)
        self.assertIn("same element ID", joined)
        self.assertIn("unaffected entities", joined)

    def test_door_move_preserves_host_wall_and_unrelated_geometry(self):
        actions = self.curriculum["architecture"]["editing_tasks"]["move_existing_door"]
        joined = " ".join(actions)
        self.assertIn("exact door ID", joined)
        self.assertIn("same intended host wall", joined)
        self.assertIn("preserve wall geometry", joined)
        self.assertIn("room topology", joined)

    def test_electrical_curriculum_requires_connected_circuits_and_distribution_mapping(self):
        electrical = self.curriculum["electrical"]
        inventory = " ".join(electrical["system_inventory"]).lower()
        workflow = " ".join(electrical["workflow"]).lower()
        self.assertIn("distribution boards", inventory)
        self.assertIn("circuit ids", inventory)
        self.assertIn("trace each circuit", workflow)
        self.assertIn("validate connectivity", workflow)
        self.assertIn("voltage-drop", electrical["calculation_boundary"])

    def test_plumbing_requires_connected_supply_and_drainage_with_source_based_sizes(self):
        plumbing = self.curriculum["plumbing"]
        inventory = " ".join(plumbing["system_inventory"]).lower()
        workflow = " ".join(plumbing["workflow"]).lower()
        self.assertIn("cold-water supply", inventory)
        self.assertIn("soil and waste drainage", inventory)
        self.assertIn("trace connected networks", workflow)
        self.assertIn("only when sourced/approved", workflow)
        self.assertIn("do not guess pipe diameter", plumbing["calculation_boundary"].lower())

    def test_hvac_requires_system_connectivity_and_cross_discipline_coordination(self):
        hvac = self.curriculum["hvac_mechanical_services"]
        workflow = " ".join(hvac["workflow"]).lower()
        self.assertIn("connected ducts/pipes", workflow)
        self.assertIn("coordinate ceiling zones", workflow)
        self.assertIn("check system connectivity", workflow)
        self.assertIn("not a coordinated mep system", hvac["coordination_rule"].lower())

    def test_mechanical_part_operations_are_scoped_to_autocad_and_freecad(self):
        mechanical = self.curriculum["mechanical_components"]
        self.assertEqual(set(mechanical["target_hosts"]), {"autocad", "freecad"})
        for operation in ("extrude/pad/pocket/revolve", "fillet/chamfer", "hole/slot"):
            self.assertTrue(any(operation in item for item in mechanical["operations"]))

    def test_every_discipline_uses_exact_project_code_basis_and_clause_evidence(self):
        common = self.curriculum["common_operator_contract"]
        text = " ".join(common["non_negotiable_rules"])
        self.assertIn("code from a previous project", text)
        self.assertIn("exact live native tool schemas", " ".join(common["workflow"]))
        self.assertIn("a visually plausible plan is not an engineering-compliant drawing", text.lower())

    def test_shared_verification_requires_persistence_and_native_readback(self):
        verification = self.curriculum["shared_verification"]
        self.assertTrue(any("read back" in item.lower() for item in verification["persistence"]))
        self.assertTrue(any("close, reopen" in item.lower() for item in verification["persistence"]))
        self.assertTrue(any("native receipt" in item.lower() for item in verification["persistence"]))


if __name__ == "__main__":
    unittest.main()
