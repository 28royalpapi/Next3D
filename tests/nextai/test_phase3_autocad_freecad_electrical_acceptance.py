from __future__ import annotations

import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
PHASE3 = ROOT / "training" / "nextai" / "operator_phase3"


class AutoCADFreeCADElectricalAcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.contract = json.loads(
            (PHASE3 / "PHASE3_AUTOCAD_FREECAD_ELECTRICAL_ACCEPTANCE.v1.json").read_text(encoding="utf-8")
        )
        self.registry = json.loads(
            (PHASE3 / "reference_source_registry.v1.json").read_text(encoding="utf-8")
        )

    def test_electrical_reconstruction_requires_both_native_hosts(self):
        self.assertEqual(
            {item["id"] for item in self.contract["required_hosts"]},
            {"autocad", "freecad"},
        )
        for task in self.contract["reference_tasks"]:
            self.assertEqual(set(task["required_native_hosts"]), {"autocad", "freecad"})

    def test_three_electrical_references_are_separately_registered(self):
        task_ids = {item["id"] for item in self.contract["reference_tasks"]}
        self.assertEqual(
            task_ids,
            {
                "E-101-17x9m-ground-electrical",
                "E-POWER-8x12m-ground-and-upper",
                "E-LIGHT-8x12m-ground-and-upper",
            },
        )
        registry_ids = {item["id"] for item in self.registry["candidates"]}
        self.assertIn("innerscene-two-storey-house-power-plans-8x12m", registry_ids)
        self.assertIn("innerscene-two-storey-house-lighting-plans-8x12m", registry_ids)

    def test_unverified_source_relationships_are_not_joined(self):
        power, lighting = self.contract["reference_tasks"][1:]
        self.assertNotEqual(power["source_set_id"], lighting["source_set_id"])
        self.assertFalse(power["source_original_materialized"])
        self.assertFalse(lighting["source_original_materialized"])
        self.assertIn("not proven", lighting["admission_note"].lower())
        self.assertEqual(
            power["source_relationship"],
            "separate_8x12m_electrical_only_source",
        )

    def test_native_round_trip_and_tool_surface_proof_are_mandatory(self):
        required = set(self.contract["native_trace_acceptance"]["required_per_reference_and_host"])
        self.assertTrue({
            "active_native_application_window_capture_and_window_title",
            "live_native_ui_catalogue_with_visible_toolbar_or_ribbon_controls",
            "exact_native_tool_ids_and_schema_versions_with_schema_hashes",
            "visible_control_to_native_tool_binding_for_each_action",
            "real_native_undo_restores_the_pre_edit_state",
            "save_close_reopen_and_revalidation",
        }.issubset(required))
        self.assertFalse(self.contract["native_trace_acceptance"]["cross_host_import_counts_as_native_creation"])
        self.assertFalse(self.contract["native_trace_acceptance"]["compile_only_or_preview_only_counts_as_pass"])

    def test_supplemental_electrical_gate_does_not_weaken_four_host_mep(self):
        relationship = self.contract["relationship_to_primary_phase3_gate"]
        self.assertEqual(
            set(relationship["architecture_and_coordinated_same_building_mep_required_hosts"]),
            {"autocad", "revit", "freecad", "bimcraft"},
        )
        self.assertFalse(relationship["supplemental_electrical_examples_count_toward_coordinated_mep_group_quota"])
        self.assertFalse(relationship["existing_phase3_family_quotas_changed"])

    def test_contract_does_not_claim_native_acceptance_before_evidence_exists(self):
        evidence = self.contract["current_evidence"]
        self.assertEqual(self.contract["status"], "REQUIREMENTS_DEFINED_NATIVE_RECONSTRUCTION_NOT_YET_CAPTURED")
        self.assertEqual(evidence["native_trace_count"], 0)
        self.assertEqual(evidence["accepted_native_outputs_count"], 0)
        self.assertFalse(evidence["training_ready"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
