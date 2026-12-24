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
    def phase2_resume_config(self):
        return {
            "phase": "operator_phase2",
            "phase1_optimizer_steps": 6000,
            "phase2_optimizer_steps_target": 10000,
            "cumulative_optimizer_step_target": 16000,
            "phase2_dataset_manifest_sha256": "a" * 64,
            "initial_adapter_fingerprint": {
                "adapter_config_sha256": "b" * 64,
                "adapter_weights_sha256": "c" * 64,
                "base_model_name_or_path": "Qwen/Qwen3.5-0.8B",
            },
        }

    def test_phase2_resume_restores_phase2_optimizer_without_claiming_phase1_optimizer(self):
        provenance = trainer.phase2_resume_provenance(
            self.phase2_resume_config(),
            current_phase2_manifest_sha256="a" * 64,
        )
        self.assertEqual(provenance["phase"], "operator_phase2")
        self.assertEqual(provenance["phase1_optimizer_steps"], 6000)
        self.assertEqual(provenance["phase2_optimizer_steps_target"], 10000)
        self.assertEqual(provenance["cumulative_optimizer_step_target"], 16000)
        self.assertFalse(provenance["optimizer_state_restored"])
        self.assertTrue(provenance["phase2_resume_optimizer_state_restored"])

    def test_phase2_resume_refuses_changed_or_rebuilt_dataset_manifest(self):
        with self.assertRaisesRegex(ValueError, "phase2_dataset_manifest_sha256"):
            trainer.phase2_resume_provenance(
                self.phase2_resume_config(),
                current_phase2_manifest_sha256="d" * 64,
            )

    def test_phase2_resume_refuses_missing_phase1_adapter_provenance(self):
        previous = self.phase2_resume_config()
        previous["initial_adapter_fingerprint"] = None
        with self.assertRaisesRegex(ValueError, "initial_adapter_fingerprint"):
            trainer.phase2_resume_provenance(
                previous,
                current_phase2_manifest_sha256="a" * 64,
            )

    def test_non_phase2_checkpoint_does_not_claim_phase2_resume_provenance(self):
        previous = self.phase2_resume_config()
        previous["phase"] = "base_or_legacy_training"
        self.assertIsNone(
            trainer.phase2_resume_provenance(
                previous,
                current_phase2_manifest_sha256="a" * 64,
            )
        )

    def test_resume_path_loads_the_saved_phase2_adapter_before_trainer_restore(self):
        source = MODULE_PATH.read_text(encoding="utf-8")
        self.assertIn(
            'model_name=str(args.resume_from_checkpoint.resolve())',
            source,
        )
        self.assertIn(
            'resume_from_checkpoint=str(args.resume_from_checkpoint) if args.resume_from_checkpoint else None',
            source,
        )
        self.assertIn(
            '"phase2_resume_optimizer_state_restored": is_phase2_resume',
            source,
        )

    def manifest(self):
        allocation = {
            "autocad": 2660,
            "revit": 2660,
            "freecad": 1140,
            "bimcraft": 1140,
        }
        return {
            "schema_version": "nextai.operator-phase2-dataset.v1",
            "status": "PASS",
            "training_is_operator_only": True,
            "training_evidence_class": "reference_derived_native_operation_procedure",
            "training_record_count": 7600,
            "training_allocation_actual": dict(allocation),
            "training_allocation_target": dict(allocation),
            "native_trace_training_records": 0,
            "reference_derived_operation_training_records": 7600,
            "operation_reference_records_are_native_traces": False,
            "native_trace_evidence_required": False,
            "native_execution_evidence": False,
            "native_execution_trace_count": 0,
            "execution_receipts_present": False,
            "native_host_acceptance_status": "DEFERRED_POST_TRAINING",
            "native_host_acceptance_actual_desktop": False,
            "native_host_acceptance_required_before_gpu_submission": False,
            "training_requires_post_training_desktop_release_gate": True,
            "architectural_reference_pack_status": "PASS",
            "architectural_reference_license": "CC-BY-4.0",
            "cross_host_mep_allocation_confirmed": False,
            "phase_two_optimizer_steps_target": 10000,
            "distinct_architectural_reference_plan_count": 200,
            "selected_apartment_unit_count": 200,
            "distinct_apartment_unit_typology_count": 30,
            "apartment_unit_bedroom_count_coverage": [1, 2, 3],
            "paired_storey_group_count": 30,
            "staircase_reference_records": 30,
            "paired_storeys_are_same_duplex_unit": False,
            "apartment_unit_reference_manifest_sha256": "b" * 64,
            "footprint_shape_coverage": [
                "rectangular", "l_shaped", "c_shaped", "u_shaped", "t_shaped",
                "stepped", "irregular_polygon", "asymmetric", "cut_through",
            ],
            "operation_reference_catalog_sha256": "a" * 64,
            "source_register": [
                {"id": "autocad-line", "url": "https://help.autodesk.com/line"}
            ],
        }

    def test_accepts_exact_7600_reference_derived_operation_records_and_10000_steps(self):
        trainer.validate_operator_phase2_manifest(self.manifest(), max_steps=10000)

    def test_accepts_training_with_desktop_acceptance_deferred(self):
        manifest = self.manifest()
        self.assertEqual(manifest["native_trace_training_records"], 0)
        self.assertEqual(manifest["native_host_acceptance_status"], "DEFERRED_POST_TRAINING")
        trainer.validate_operator_phase2_manifest(manifest, max_steps=10000)

    def test_rejects_superseded_10000_and_9000_step_targets(self):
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

    def test_rejects_knowledge_corpus_or_incomplete_operator_dataset(self):
        manifest = self.manifest()
        manifest["training_is_operator_only"] = False
        with self.assertRaisesRegex(ValueError, "7,600-record/four-host"):
            trainer.validate_operator_phase2_manifest(manifest, max_steps=10000)

    def test_rejects_missing_host_allocation(self):
        manifest = self.manifest()
        manifest["training_allocation_actual"]["autocad"] = 3199
        with self.assertRaisesRegex(ValueError, "training_allocation_actual"):
            trainer.validate_operator_phase2_manifest(manifest, max_steps=10000)

    def test_rejects_missing_apartment_unit_plan_diversity(self):
        manifest = self.manifest()
        manifest["selected_apartment_unit_count"] = 199
        with self.assertRaisesRegex(ValueError, "individual apartment unit plans"):
            trainer.validate_operator_phase2_manifest(manifest, max_steps=10000)

    def test_rejects_missing_one_two_three_bedroom_coverage(self):
        manifest = self.manifest()
        manifest["apartment_unit_bedroom_count_coverage"] = [2, 3]
        with self.assertRaisesRegex(ValueError, "one-, two- and three-bedroom"):
            trainer.validate_operator_phase2_manifest(manifest, max_steps=10000)

    def test_rejects_missing_paired_storeys_or_stairs(self):
        manifest = self.manifest()
        manifest["paired_storey_group_count"] = 29
        with self.assertRaisesRegex(ValueError, "paired storey references"):
            trainer.validate_operator_phase2_manifest(manifest, max_steps=10000)
        manifest = self.manifest()
        manifest["staircase_reference_records"] = 29
        with self.assertRaisesRegex(ValueError, "stair-containing floorplans"):
            trainer.validate_operator_phase2_manifest(manifest, max_steps=10000)

    def test_rejects_false_native_trace_labelling(self):
        manifest = self.manifest()
        manifest["native_trace_training_records"] = 7600
        with self.assertRaisesRegex(ValueError, "7,600-record/four-host"):
            trainer.validate_operator_phase2_manifest(manifest, max_steps=10000)

    def test_rejects_missing_operation_source_register(self):
        manifest = self.manifest()
        manifest["source_register"] = []
        with self.assertRaisesRegex(ValueError, "source register"):
            trainer.validate_operator_phase2_manifest(manifest, max_steps=10000)

    def test_rejects_missing_architectural_pack_license(self):
        manifest = self.manifest()
        manifest["architectural_reference_license"] = "unknown"
        with self.assertRaisesRegex(ValueError, "7,600-record/four-host"):
            trainer.validate_operator_phase2_manifest(manifest, max_steps=10000)


if __name__ == "__main__":
    unittest.main()
