from __future__ import annotations

import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
STANDARD_PATH = ROOT / "training/nextai/operator_phase3/toolbar_action_training_standard.v1.json"
PHASE2_NOTEBOOK = ROOT / "training/nextai/kaggle-operator-10000/nextai_native_engineering_operator_10000.ipynb"
PHASE2_DATASET = ROOT / "training/nextai/operator_phase2"


class ToolbarActionTrainingStandardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.standard = json.loads(STANDARD_PATH.read_text(encoding="utf-8"))

    def test_phase3_is_separate_and_does_not_rewrite_the_recovered_phase2_dataset(self):
        phase = self.standard["phase_separation"]
        self.assertIn("immutable", phase["phase2"])
        self.assertIn("separate supplemental dataset", phase["phase3"])
        self.assertEqual(
            self.standard["status"],
            "PREPARATION_STANDARD_NOT_A_CAPTURED_DATASET",
        )
        self.assertEqual(
            self.standard["release_gate"]["current_status"],
            "NOT_YET_MET_NO_LIVE_PHASE3_TRACES_CAPTURED",
        )

    def test_all_four_real_hosts_are_required(self):
        self.assertEqual(
            set(self.standard["supported_hosts"]),
            {"autocad", "revit", "freecad", "bimcraft"},
        )
        for host in self.standard["supported_hosts"]:
            with self.subTest(host=host):
                self.assertTrue(self.standard["host_specific_observation"][host]["use_exact_adapter"])

    def test_positive_examples_require_exact_live_ui_schema_and_native_round_trip(self):
        requirements = self.standard["positive_trace_requirements"]
        for field in (
            "require_native_success",
            "require_native_before_and_after_state",
            "require_native_result_not_dry_run",
            "require_exact_ui_surface_ref_on_every_action",
            "require_live_tool_id_and_schema_version",
            "require_input_schema_sha256_match",
            "require_ui_catalogue_sha256_match",
            "require_geometry_or_native_semantic_checks",
            "require_save_close_reopen",
            "require_source_permission_and_privacy_review",
            "failed_or_partial_operations_must_not_be_positive_training",
        ):
            with self.subTest(requirement=field):
                self.assertTrue(requirements[field])

    def test_phase2_notebook_and_phase2_dataset_definitions_are_left_in_place(self):
        self.assertTrue(PHASE2_NOTEBOOK.is_file())
        self.assertTrue((PHASE2_DATASET / "native_operation_reference_catalog.v1.json").is_file())
        self.assertIn("toolbar", self.standard["purpose"].lower())
        self.assertTrue(self.standard["non_negotiable_guards"])

    def test_no_host_can_claim_release_acceptance_from_a_static_catalogue(self):
        guards = " ".join(self.standard["non_negotiable_guards"]).lower()
        self.assertIn("docs-derived procedures", guards)
        self.assertIn("exact", guards)
        self.assertTrue(self.standard["release_gate"]["require_actual_traces_from_all_four_hosts"])
        self.assertTrue(self.standard["release_gate"]["require_training_and_held_out_evaluation_after_capture"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
