from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[2] / "training/nextai/train_nextai.py"
SPEC = importlib.util.spec_from_file_location("nextai_train_contract", MODULE_PATH)
trainer = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(trainer)


class OperatorTrainingContractTests(unittest.TestCase):
    def manifest(self):
        allocation = {
            "autocad": 3200,
            "revit": 3200,
            "freecad": 600,
            "bimcraft": 600,
        }
        return {
            "schema_version": "nextai.operator-phase2-dataset.v1",
            "status": "PASS",
            "training_is_operator_only": True,
            "native_trace_evidence_required": True,
            "training_record_count": 7600,
            "training_allocation_actual": dict(allocation),
            "training_allocation_target": dict(allocation),
            "cross_host_mep_allocation_confirmed": False,
            "phase_two_optimizer_steps_target": 9000,
        }

    def test_accepts_exact_7600_native_traces_and_9000_steps(self):
        trainer.validate_operator_phase2_manifest(self.manifest(), max_steps=9000)

    def test_rejects_old_8000_step_target(self):
        with self.assertRaisesRegex(ValueError, "exactly 9000"):
            trainer.validate_operator_phase2_manifest(self.manifest(), max_steps=8000)

    def test_rejects_unapproved_cross_host_mep_allocation(self):
        with self.assertRaisesRegex(ValueError, "not been approved"):
            trainer.validate_operator_phase2_manifest(
                self.manifest(), max_steps=9000, cross_host_mep_approved=True
            )

    def test_rejects_knowledge_corpus_or_incomplete_native_dataset(self):
        manifest = self.manifest()
        manifest["training_is_operator_only"] = False
        with self.assertRaisesRegex(ValueError, "operator-only"):
            trainer.validate_operator_phase2_manifest(manifest, max_steps=9000)

    def test_rejects_missing_host_allocation(self):
        manifest = self.manifest()
        manifest["training_allocation_actual"]["autocad"] = 3199
        with self.assertRaisesRegex(ValueError, "training_allocation_actual"):
            trainer.validate_operator_phase2_manifest(manifest, max_steps=9000)


if __name__ == "__main__":
    unittest.main()
