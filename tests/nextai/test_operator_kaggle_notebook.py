from __future__ import annotations

import ast
import json
import unittest
from pathlib import Path

NOTEBOOK = (
    Path(__file__).resolve().parents[2]
    / "training/nextai/kaggle-operator-10000/nextai_native_engineering_operator_10000.ipynb"
)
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

    def test_notebook_requires_7600_genuine_native_records_and_floor_plan_coverage(self):
        self.assertIn("nextai.native-operator-trace.v1", self.all_code)
        self.assertIn('"autocad": 2660', self.all_code)
        self.assertIn('"revit": 2660', self.all_code)
        self.assertIn('"freecad": 1140', self.all_code)
        self.assertIn('"bimcraft": 1140', self.all_code)
        self.assertIn("training_record_count", self.all_code) 
        self.assertIn("== 7600", self.all_code)
        self.assertIn("NATIVE_TRACE_VALIDATION_FAILED", self.all_code)
        self.assertIn("distinct_architectural_reference_plan_count", self.all_code)
        self.assertIn(">= 200", self.all_code)
        for shape in ("t_shaped", "irregular_polygon", "asymmetric", "cut_through"):
            self.assertIn(shape, self.all_code)

    def test_notebook_does_not_approve_the_extra_400_record_bucket(self):
        self.assertIn("cross_host_mep_allocation_confirmed", self.all_code)
        self.assertIn('"cross_host_400_not_approved"', self.all_code)

    def test_metadata_does_not_submit_or_reference_the_obsolete_kernel(self):
        metadata = json.loads(METADATA.read_text(encoding="utf-8"))
        self.assertEqual(metadata["id"], "habeeblateef/nextai-native-engineering-operator-10000")
        self.assertTrue(metadata["enable_gpu"])
        self.assertTrue(metadata["enable_internet"])
        self.assertNotIn("nextai-qwen3-5-engineering-operator-8000-step", json.dumps(metadata))
        self.assertEqual(metadata["id"], "habeeblateef/nextai-native-engineering-operator-10000")

    def test_notebook_requires_6000_step_adapter_and_keeps_optimizer_fresh(self):
        self.assertIn("training_config.json", self.all_code)
        self.assertIn('config.get("max_steps", 0)) == 6000', self.all_code)
        self.assertIn("find_verified_step_6000", self.all_code)
        self.assertIn('"checkpoint-6000"', self.all_code)
        self.assertIn("adapter_config.json", self.all_code)
        self.assertIn("PHASE1_ADAPTER_CONFIG_NOT_UNIQUE_IN_6000_STEP_DATASET", self.all_code)
        self.assertIn('phase1_config.get("lora_rank", -1)', self.all_code)
        self.assertIn("phase1_adapter_config_source", self.all_code)
        self.assertIn("adapter_model.safetensors", self.all_code)
        self.assertIn("zipfile.ZipFile", self.all_code)
        self.assertIn('"--initial-adapter"', self.all_code)
        self.assertIn("PHASE1_WEIGHT_WARMSTART_VERIFIED=PASS", self.all_code)
        self.assertIn("PHASE2_OPTIMIZER_DID_NOT_START_FRESH", self.all_code)
        self.assertIn("PHASE1_ADAPTER_WEIGHT_FINGERPRINT_MISMATCH", self.all_code)
        self.assertNotIn('tarfile.open(bundle, "a:gz")', self.all_code)
        self.assertIn("optimizer_state_restored", self.all_code)
        self.assertIn('"optimizer_state_restored": False', self.all_code)

    def test_notebook_checks_saved_checkpoint_and_measured_step_count(self):
        self.assertIn("checkpoint-10000", self.all_code)
        self.assertIn("PHASE2_STEP_COUNT_NOT_10000", self.all_code)
        self.assertIn("CUMULATIVE_STEP_ACCOUNTING_NOT_16000", self.all_code)


    def test_notebook_adds_dialogue_training_without_inflating_native_trace_count(self):
        self.assertIn("build_operator_dialogue_dataset.py", self.all_code)
        self.assertIn("OPERATOR_DIALOGUE_DATASET_FAILED", self.all_code)
        self.assertIn('"train": 68, "validation": 28, "test": 28', self.all_code)
        self.assertIn('"native_execution_records_added"] == 0', self.all_code)
        markdown = "\n".join(
            "".join(cell.get("source", []))
            for cell in self.cells
            if cell.get("cell_type") == "markdown"
        )
        self.assertIn("operator_dialogue_examples.v1.json", markdown)


    def test_notebook_builds_and_appends_licensed_architectural_reference_examples(self):
        self.assertIn("build_architectural_reference_corpus.py", self.all_code)
        self.assertIn('"--train-count", "200"', self.all_code)
        self.assertIn('"--architectural-reference-pack"', self.all_code)
        self.assertIn('"train": 200, "validation": 40, "test": 50', self.all_code)
        self.assertIn('"native_operation_training_records_added"] == 0', self.all_code)
        self.assertIn("architectural_reference_pack_manifest_sha256", self.all_code)


    def test_notebook_checks_native_trace_attachment_before_reference_download(self):
        native_root_check = self.all_code.index('configured = os.environ.get("NEXTAI_NATIVE_TRACE_INPUT_DIR"')
        reference_download = self.all_code.index("reference_build = subprocess.run(")
        self.assertLess(native_root_check, reference_download)


if __name__ == "__main__":
    unittest.main()
