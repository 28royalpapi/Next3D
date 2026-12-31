from __future__ import annotations

import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
TRAINER = ROOT / "training" / "nextai" / "train_nextai.py"
CANDIDATE = ROOT / "training" / "nextai" / "operator_phase3" / "phase3_training_30000_candidate.v1.json"
ACTIVE_BUDGET = ROOT / "training" / "nextai" / "operator_phase3" / "phase3_training_budget.v1.json"

import sys
sys.path.insert(0, str(ROOT / "training" / "nextai" / "operator_phase3"))
from phase3_30000_training_gate import validate_candidate_step_window, validate_candidate_training_inputs


class Phase3ThirtyThousandTrainingModeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.candidate = json.loads(CANDIDATE.read_text(encoding="utf-8"))
        cls.trainer_source = TRAINER.read_text(encoding="utf-8")
        cls.active_budget = json.loads(ACTIVE_BUDGET.read_text(encoding="utf-8"))

    def test_fresh_first_window_is_exactly_twenty_thousand_global_steps(self):
        self.assertEqual(validate_candidate_step_window(20000, None), "first_window_20000")

    def test_timed_pilot_is_exactly_one_hundred_updates_and_counts_inside_first_window(self):
        self.assertEqual(
            validate_candidate_step_window(100, None, benchmark_pilot=True),
            "benchmark_pilot_100",
        )
        with self.assertRaisesRegex(ValueError, "exactly 100"):
            validate_candidate_step_window(200, None, benchmark_pilot=True)
        with self.assertRaisesRegex(ValueError, "cannot be used when resuming"):
            validate_candidate_step_window(100, 50, benchmark_pilot=True)

    def test_interrupted_first_window_resumes_to_same_global_target(self):
        self.assertEqual(validate_candidate_step_window(20000, 13700), "resume_first_window_to_20000")

    def test_second_quota_window_resumes_from_twenty_thousand_to_thirty_thousand(self):
        self.assertEqual(validate_candidate_step_window(30000, 20000), "second_window_resume_to_30000")

    def test_fresh_thirty_thousand_run_is_rejected_to_preserve_two_window_plan(self):
        with self.assertRaisesRegex(ValueError, "fresh candidate run"):
            validate_candidate_step_window(30000, None)

    def test_ten_thousand_is_not_used_as_a_new_max_steps_target_after_twenty_thousand(self):
        with self.assertRaisesRegex(ValueError, "global_step 30,000"):
            validate_candidate_step_window(10000, 20000)

    def test_interrupted_second_window_resumes_to_absolute_thirty_thousand_target(self):
        self.assertEqual(validate_candidate_step_window(30000, 20001), "resume_second_window_to_30000")
        self.assertEqual(validate_candidate_step_window(30000, 29999), "resume_second_window_to_30000")

    def test_checkpoint_at_or_beyond_final_target_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "below the absolute 30,000-step target"):
            validate_candidate_step_window(30000, 30000)

    def test_separate_trainer_mode_requires_dataset_dir_and_explicit_launch_flag(self):
        self.assertIn('"--phase3-30000-candidate"', self.trainer_source)
        self.assertIn('"--source-candidate-data-dir"', self.trainer_source)
        self.assertIn('"--authorize-30k-candidate-training"', self.trainer_source)
        self.assertIn('"--candidate-throughput-pilot"', self.trainer_source)
        self.assertIn("if args.phase3_30000_candidate and not args.authorize_30k_candidate_training:", self.trainer_source)
        self.assertIn("validate_candidate_training_inputs(", self.trainer_source)

    def test_candidate_mode_is_distinct_from_the_unchanged_six_thousand_step_guard(self):
        self.assertEqual(self.active_budget["optimizer_steps"]["planned_additional_steps"], 6000)
        self.assertIn("PHASE3_OPERATOR_STEPS = int(PHASE3_TRAINING_PROFILE", self.trainer_source)
        self.assertIn("PHASE3_30000_CANDIDATE_STEPS", self.trainer_source)
        self.assertIn('"phase": phase3_phase_name', self.trainer_source)

    def test_candidate_resume_restores_one_run_and_does_not_claim_a_second_smoke_training_pass(self):
        self.assertIn('resume_previous_config.get("phase") == "operator_phase3_30000_candidate"', self.trainer_source)
        self.assertIn("candidate_resume_smoke", self.trainer_source)
        self.assertIn("phase3_multimodal_smoke_test_carried_forward", self.trainer_source)
        self.assertIn('trainer.train(', self.trainer_source)
        self.assertIn('resume_from_checkpoint=', self.trainer_source)

    def test_source_and_sft_data_must_be_complete_before_candidate_training(self):
        with self.assertRaises((FileNotFoundError, ValueError)):
            validate_candidate_training_inputs(
                ROOT / "missing-candidate-sft",
                ROOT / "missing-candidate-source",
            )

    def test_candidate_contract_keeps_dataset_and_training_authorization_separate(self):
        self.assertEqual(self.candidate["model"]["planned_phase3_additional_steps"], 30000)
        self.assertEqual(self.candidate["model"]["prior_cumulative_steps"], 16000)
        self.assertEqual(self.candidate["model"]["target_cumulative_optimizer_step"], 46000)
        self.assertFalse(self.candidate["active_guard_policy"]["change_active_guard"])
        self.assertIn("the 30,000-step candidate is explicitly authorized", " ".join(self.candidate["launch_gates"]).lower())


if __name__ == "__main__":
    unittest.main()
