from __future__ import annotations

import ast
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NOTEBOOK = ROOT / "training/nextai/kaggle-operator-10000/nextai_native_engineering_operator_10000.ipynb"
METADATA = NOTEBOOK.with_name("kernel-metadata.json")


class OperatorKaggleNotebookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
        cls.cells = cls.notebook["cells"]
        cls.code = [
            "".join(cell.get("source", []))
            for cell in cls.cells
            if cell.get("cell_type") == "code"
        ]
        cls.all_code = "\n".join(cls.code)
        cls.markdown = "\n".join(
            "".join(cell.get("source", []))
            for cell in cls.cells
            if cell.get("cell_type") == "markdown"
        )

    def test_notebook_is_valid_and_all_python_cells_parse(self):
        self.assertEqual(self.notebook.get("nbformat"), 4)
        self.assertGreaterEqual(len(self.cells), 10)
        for index, source in enumerate(self.code):
            if source.lstrip().startswith("%pip"):
                continue
            ast.parse(source, filename=f"operator_notebook_cell_{index}")

    def test_notebook_targets_exactly_10000_additional_steps(self):
        self.assertIn('"--max-steps", "10000"', self.all_code)
        self.assertIn('"--max-seq-length", "4096"', self.all_code)
        self.assertIn("phase2_steps_requested", self.all_code)

    def test_notebook_verifies_and_safely_extracts_the_prebuilt_kaggle_archive(self):
        self.assertIn("nextai-phase2-kaggle-input.tar.gz", self.all_code)
        self.assertIn("nextai-phase2-kaggle-input.sha256", self.all_code)
        self.assertIn("PREBUILT_PHASE2_CHECKSUM_MISMATCH", self.all_code)
        self.assertIn("PREBUILT_PHASE2_UNSAFE_ARCHIVE_MEMBER", self.all_code)
        self.assertIn("archive.extractall(PREBUILT_EXTRACT_ROOT", self.all_code)
        self.assertIn("find_prebuilt_root(PREBUILT_EXTRACT_ROOT)", self.all_code)

    def test_notebook_builds_source_derived_7600_operations_without_trace_dataset_gate(self):
        for builder in (
            "build_native_operation_reference_dataset.py",
            "build_architectural_reference_corpus.py",
            "build_apartment_unit_plan_corpus.py",
            "test_apartment_unit_plan_corpus.py",
            "build_mechanical_reference_corpus.py",
            "build_mep_reference_corpus.py",
            "mep_drawing_sources.v1.json",
            "build_cadsy_mechanical_drawing_corpus.py",
            "build_draftforge_mechanical_drawing_corpus.py",
            "build_operator_dialogue_dataset.py",
        ):
            self.assertIn(builder, self.all_code)
        for count in ('"autocad": 2660', '"revit": 2660', '"freecad": 1140', '"bimcraft": 1140'):
            self.assertIn(count, self.all_code)
        self.assertIn("validate_operator_phase2_manifest", self.all_code)
        self.assertIn("training_record_count", self.all_code)
        self.assertIn("== 7600", self.all_code)
        self.assertIn('operation_record_type = "reference_derived_native_operation_procedure"', self.all_code)
        self.assertIn("operation_record_counts_by_split", self.all_code)
        self.assertIn('{"train": 7600, "validation": 760, "test": 760}', self.all_code)
        self.assertIn("allowed_additional_record_types", self.all_code)
        self.assertIn("UNAPPROVED_SUPPLEMENTAL_RECORD_TYPE", self.all_code)
        self.assertIn("MECHANICAL_DRAWING_REFERENCE_BUILD", self.all_code)
        self.assertIn("MEP_DRAWING_REFERENCE_BUILD", self.all_code)
        self.assertIn("CADSY_MECHANICAL_DRAWING_BUILD", self.all_code)
        self.assertIn("CADSY_MECHANICAL_SFT_AUGMENTATION_FAILED", self.all_code)
        self.assertIn("DRAFTFORGE_MECHANICAL_DRAWING_BUILD", self.all_code)
        self.assertIn("DRAFTFORGE_MECHANICAL_SFT_AUGMENTATION_FAILED", self.all_code)
        self.assertIn("APARTMENT_UNIT_REFERENCE_BUILD", self.all_code)
        self.assertIn("APARTMENT_UNIT_SFT_AUGMENTATION_FAILED", self.all_code)
        self.assertIn('"training_apartment_unit_count"] == 200', self.all_code)
        self.assertIn('"apartment_unit_geometry_reference_only"', self.all_code)
        self.assertNotIn("SKIPPED_OPTIONAL", self.all_code)
        self.assertNotIn("NOT_MATERIALIZED_OPTIONAL", self.all_code)
        self.assertIn('"total_records_added"] == 2400', self.all_code)
        self.assertIn('"drawing_count"] == 600', self.all_code)
        self.assertIn('"total_records_added"] == 520', self.all_code)
        self.assertIn('"drawing_count"] == 130', self.all_code)
        self.assertIn("MEP_REFERENCE_SFT_AUGMENTATION_FAILED", self.all_code)
        self.assertIn('"total_mep_records_added"] == 36', self.all_code)
        self.assertIn("native_trace_training_records", self.all_code)
        self.assertIn("DEFERRED_POST_TRAINING", self.all_code)
        self.assertNotIn("NATIVE_TRACE_DATASET_REQUIRED", self.all_code)
        self.assertNotIn("NEXTAI_NATIVE_TRACE_INPUT_DIR", self.all_code)
        self.assertNotIn("nextai.native-operator-trace.v1", self.all_code)

    def test_notebook_includes_area_math_large_homes_and_shared_central_stair_acceptance(self):
        for phrase in (
            "Room-area mathematics and feasibility",
            "10-bedroom",
            "Two three-bedroom apartments and shared central stair",
            "three-bedroom duplex private stair",
            "Ground floor: gross 160 m²",
            "Upper floor: gross 140 m²",
            "gross leftover as net usable area",
            "dog-leg stair",
            "vertical risers",
        ):
            self.assertIn(phrase.casefold(), self.markdown.casefold())
        self.assertIn("test_design_intake.py", self.all_code)
        self.assertIn("test_residential_topology.py", self.all_code)

    def test_live_desktop_acceptance_is_deferred_until_after_training(self):
        self.assertIn('operation_manifest["native_host_acceptance_status"] == "DEFERRED_POST_TRAINING"', self.all_code)
        self.assertIn('operation_manifest["native_host_acceptance_required_before_gpu_submission"] is False', self.all_code)
        self.assertIn("DESKTOP_ACCEPTANCE = DEFERRED_POST_TRAINING", self.all_code)

    def test_notebook_does_not_approve_the_extra_400_record_bucket(self):
        profile = json.loads(
            (ROOT / "training/nextai/operator_phase2/operator_training_profile.v2.json").read_text(encoding="utf-8")
        )
        self.assertEqual(profile["host_allocation"], {
            "autocad": 2660, "revit": 2660, "freecad": 1140, "bimcraft": 1140
        })
        self.assertEqual(sum(profile["host_allocation"].values()), 7600)

    def test_metadata_targets_the_gpu_operator_kernel(self):
        metadata = json.loads(METADATA.read_text(encoding="utf-8"))
        self.assertEqual(metadata["id"], "habeeblateef/nextai-four-host-native-operator-10-000-steps")
        self.assertTrue(metadata["enable_gpu"])
        self.assertTrue(metadata["enable_internet"])
        self.assertNotIn("nextai-qwen3-5-engineering-operator-8000-step", json.dumps(metadata))

    def test_notebook_requires_6000_step_adapter_and_keeps_optimizer_fresh(self):
        self.assertIn("training_config.json", self.all_code)
        self.assertIn('config.get("max_steps", 0)) == 6000', self.all_code)
        self.assertIn("find_verified_step_6000", self.all_code)
        self.assertIn('"checkpoint-6000"', self.all_code)
        self.assertIn("adapter_config.json", self.all_code)
        self.assertIn("adapter_model.safetensors", self.all_code)
        self.assertIn('"--initial-adapter"', self.all_code)
        self.assertIn("optimizer_state_restored", self.all_code)
        self.assertIn('"optimizer_state_restored": False', self.all_code)

    def test_notebook_checks_measured_step_count_and_packages_training_data(self):
        self.assertIn("checkpoint-10000", self.all_code)
        self.assertIn("PHASE2_STEP_COUNT_NOT_10000", self.all_code)
        self.assertIn("CUMULATIVE_STEP_ACCOUNTING_NOT_16000", self.all_code)
        self.assertIn("archive.add(SFT_DIR", self.all_code)
        self.assertIn('"training-data"', self.all_code)


    def test_prebuilt_archive_reuses_final_augmentation_receipts(self):
        self.assertIn("if PREBUILT_ROOT is not None:", self.all_code)
        self.assertIn("PREBUILT_AUGMENTATION_RECEIPTS_REUSED=PASS", self.all_code)
        for receipt in (
            "dialogue_augmentation_manifest.json",
            "architectural_reference_augmentation_manifest.json",
            "apartment_unit_augmentation_manifest.json",
            "mechanical_reference_augmentation_manifest.json",
            "mep_reference_augmentation_manifest.json",
            "cadsy_mechanical_augmentation_manifest.json",
            "draftforge_augmentation_manifest.json",
        ):
            self.assertIn(receipt, self.all_code)
        self.assertIn("NO_PREBUILT_ARCHIVE", self.all_code)
        self.assertIn("reference_augmentation = architectural_augmentation", self.all_code)
        self.assertNotIn("WORK_ROOT = PREBUILT_ROOT", self.all_code)
        self.assertIn("MATERIALIZED_ROOT = PREBUILT_ROOT", self.all_code)
        self.assertIn('materialized_manifest_path = PREBUILT_ROOT / "final_training_data_manifest.json"', self.all_code)
        self.assertIn('(WORK_ROOT / "final_training_data_manifest.json").write_text(', self.all_code)
        self.assertIn('(WORK_ROOT / "final_training_data_manifest.json").read_bytes()', self.all_code)
        self.assertNotIn('(SFT_DIR / "final_training_data_manifest.json").read_bytes()', self.all_code)

    def test_receipt_reports_desktop_acceptance_as_deferred_not_passed(self):
        self.assertIn("native_host_acceptance_deferred.v1.json", self.all_code)
        self.assertIn('"artifact_type": "deferred_status_not_acceptance"', self.all_code)
        self.assertIn('"status": "DEFERRED_POST_TRAINING"', self.all_code)
        self.assertIn('"actual_desktop_acceptance": False', self.all_code)
        self.assertNotIn("NATIVE_TRACE_ROOT", self.all_code)
        self.assertNotIn('source_manifest["native_host_acceptance"]["report_sha256"]', self.all_code)
        self.assertNotIn('source_manifest["native_host_acceptance"]["host_results"]', self.all_code)
        self.assertNotIn('"native_host_acceptance.v1.json"', self.all_code)
        self.assertIn("native_host_acceptance_deferred_sha256", self.all_code)

if __name__ == "__main__":
    unittest.main()
