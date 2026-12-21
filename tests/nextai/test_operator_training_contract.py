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
            "autocad": 2660,
            "revit": 2660,
            "freecad": 1140,
            "bimcraft": 1140,
        }
        desktop_acceptance = {
            "status": "PASS",
            "actual_desktop_acceptance": True,
            "simulation": False,
            "host_results": {
                host: {
                    "application_version": "test-host-version",
                    "addon_version": "test-addon-version",
                    "required_test_families": ["native_smoke"],
                    "observed_test_families": ["native_smoke"],
                }
                for host in ("autocad", "revit", "freecad", "bimcraft")
            },
        }
        return {
            "schema_version": "nextai.operator-phase2-dataset.v1",
            "native_host_acceptance_status": "PASS",
            "native_host_acceptance_actual_desktop": True,
            "native_host_acceptance": desktop_acceptance,
            "status": "PASS",
            "training_is_operator_only": True,
            "native_trace_evidence_required": True,
            "training_record_count": 7600,
            "training_allocation_actual": dict(allocation),
            "training_allocation_target": dict(allocation),
            "cross_host_mep_allocation_confirmed": False,
            "phase_two_optimizer_steps_target": 10000,
            "distinct_architectural_reference_plan_count": 200,
            "footprint_shape_coverage": [
                "rectangular", "l_shaped", "c_shaped", "u_shaped", "t_shaped",
                "stepped", "irregular_polygon", "asymmetric", "cut_through",
            ],
        }

    def test_accepts_exact_7600_native_traces_and_10000_steps(self):
        trainer.validate_operator_phase2_manifest(self.manifest(), max_steps=10000)

    def test_rejects_disqualified_8000_and_superseded_9000_step_targets(self):
        for steps in (8000, 9000):
            with self.subTest(steps=steps):
                with self.assertRaisesRegex(ValueError, "exactly 10000"):
                    trainer.validate_operator_phase2_manifest(self.manifest(), max_steps=steps)

    def test_rejects_missing_architectural_reference_corpus(self):
        manifest = self.manifest()
        manifest["distinct_architectural_reference_plan_count"] = 199
        with self.assertRaisesRegex(ValueError, "at least 200"):
            trainer.validate_operator_phase2_manifest(manifest, max_steps=10000)

    def test_rejects_missing_footprint_shape_family(self):
        manifest = self.manifest()
        manifest["footprint_shape_coverage"].remove("t_shaped")
        with self.assertRaisesRegex(ValueError, "all required footprint shapes"):
            trainer.validate_operator_phase2_manifest(manifest, max_steps=10000)

    def test_rejects_unapproved_cross_host_mep_allocation(self):
        with self.assertRaisesRegex(ValueError, "not been approved"):
            trainer.validate_operator_phase2_manifest(
                self.manifest(), max_steps=10000, cross_host_mep_approved=True
            )

    def test_rejects_knowledge_corpus_or_incomplete_native_dataset(self):
        manifest = self.manifest()
        manifest["training_is_operator_only"] = False
        with self.assertRaisesRegex(ValueError, "operator-only"):
            trainer.validate_operator_phase2_manifest(manifest, max_steps=10000)

    def test_rejects_missing_host_allocation(self):
        manifest = self.manifest()
        manifest["training_allocation_actual"]["autocad"] = 3199
        with self.assertRaisesRegex(ValueError, "training_allocation_actual"):
            trainer.validate_operator_phase2_manifest(manifest, max_steps=10000)


if __name__ == "__main__":
    unittest.main()
