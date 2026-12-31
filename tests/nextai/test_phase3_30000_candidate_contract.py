from __future__ import annotations

import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PHASE3 = ROOT / "training" / "nextai" / "operator_phase3"
if str(PHASE3) not in sys.path:
    sys.path.insert(0, str(PHASE3))

from validate_phase3_30000_candidate_contract import (
    CANDIDATE_PATH,
    validate_candidate_contract,
)


class Phase3ThirtyThousandCandidateContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.candidate = json.loads(CANDIDATE_PATH.read_text(encoding="utf-8"))

    def validate_mutation(self, mutate_candidate=None, mutate_active=None):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            phase3 = root / "training" / "nextai" / "operator_phase3"
            phase3.mkdir(parents=True)
            candidate = copy.deepcopy(self.candidate)
            active = json.loads((PHASE3 / "phase3_training_budget.v1.json").read_text(encoding="utf-8"))
            if mutate_candidate:
                mutate_candidate(candidate)
            if mutate_active:
                mutate_active(active)
            candidate_path = phase3 / "candidate.json"
            candidate_path.write_text(json.dumps(candidate), encoding="utf-8")
            (phase3 / "phase3_training_budget.v1.json").write_text(
                json.dumps(active), encoding="utf-8"
            )
            return validate_candidate_contract(root, candidate_path)

    def test_complete_candidate_contract_passes_but_does_not_authorise_training(self):
        receipt = validate_candidate_contract(ROOT)
        self.assertEqual(receipt["status"], "CANDIDATE_CONTRACT_PASS_NOT_DATASET_READY")
        self.assertEqual(receipt["planned_additional_optimizer_updates"], 30000)
        self.assertEqual(receipt["active_phase3_guard"], 6000)
        self.assertFalse(receipt["dataset_validator_complete"])
        self.assertFalse(receipt["all_family_sft_complete"])
        self.assertFalse(receipt["reviewed_dataset_present"])
        self.assertFalse(receipt["kaggle_launch_authorized"])
        self.assertNotIn("candidate_specific_dataset_validator", receipt["not_yet_implemented_workstreams"])
        structural = self.candidate["structural_coverage"]
        candidate_data = self.candidate["data_coverage"]
        self.assertTrue((ROOT / candidate_data["candidate_record_schema"]).is_file())
        self.assertTrue((ROOT / candidate_data["candidate_dataset_validator"]).is_file())
        self.assertTrue((ROOT / candidate_data["candidate_manifest_schema"]).is_file())
        self.assertTrue((ROOT / candidate_data["candidate_sft_manifest_schema"]).is_file())
        self.assertTrue((ROOT / candidate_data["candidate_sft_builder"]).is_file())
        self.assertTrue((ROOT / structural["transmission_receipt_schema"]).is_file())
        self.assertTrue((ROOT / structural["transmission_receipt_validator"]).is_file())
        self.assertEqual(
            set(receipt["not_yet_implemented_workstreams"]),
            {
                "candidate_kaggle_notebook_and_resume_receipt",
                "reviewed_source_records_and_images",
            },
        )

    def test_stage_host_allocation_must_sum_to_stage_optimizer_steps(self):
        def mutate(candidate):
            candidate["stages"][0]["host_steps"]["autocad"] += 1
        with self.assertRaisesRegex(ValueError, "host allocations do not sum"):
            self.validate_mutation(mutate_candidate=mutate)

    def test_stage_ranges_must_be_contiguous(self):
        def mutate(candidate):
            candidate["stages"][2]["start"] += 1
        with self.assertRaisesRegex(ValueError, "stage ranges must be contiguous"):
            self.validate_mutation(mutate_candidate=mutate)

    def test_family_split_quotas_must_produce_exact_record_counts(self):
        def mutate(candidate):
            candidate["data_coverage"]["family_group_targets"]["train"]["structural_detailing_building"] += 1
        with self.assertRaisesRegex(ValueError, "family quotas sum"):
            self.validate_mutation(mutate_candidate=mutate)

    def test_part_modelling_family_cannot_be_allocated_to_revit_or_bimcraft(self):
        def mutate(candidate):
            candidate["data_coverage"]["reference_group_family_hosts"]["mechanical_component_assembly"] = [
                "autocad", "revit", "freecad", "bimcraft"
            ]
        with self.assertRaisesRegex(ValueError, "restricted to AutoCAD and FreeCAD"):
            self.validate_mutation(mutate_candidate=mutate)

    def test_active_six_thousand_step_guard_cannot_be_changed_by_candidate(self):
        def mutate(active):
            active["optimizer_steps"]["planned_additional_steps"] = 30000
        with self.assertRaisesRegex(ValueError, "active 6,000-step guard"):
            self.validate_mutation(mutate_active=mutate)

    def test_quota_windows_must_remain_separate_and_benchmark_gated(self):
        def mutate(candidate):
            candidate["quota_plan"]["windows_are_separate_not_stacked"] = False
        with self.assertRaisesRegex(ValueError, "separate GPU quota windows"):
            self.validate_mutation(mutate_candidate=mutate)

    def test_candidate_cannot_be_promoted_to_launch_authorized_by_status_edit(self):
        def mutate(candidate):
            candidate["status"] = "READY_TO_SUBMIT"
        with self.assertRaisesRegex(ValueError, "explicitly not authorised"):
            self.validate_mutation(mutate_candidate=mutate)


if __name__ == "__main__":
    unittest.main()
