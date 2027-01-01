from __future__ import annotations
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
NOTEBOOK = ROOT / "training" / "nextai" / "kaggle-operator-phase3-architecture-6000" / "nextai_phase3_architecture_operator_6000.ipynb"
METADATA = NOTEBOOK.with_name("kernel-metadata.json")
EXPECTED_SOURCE_COMMIT = "e4663134a2ec440069da6b62d1f1956ae78b24b6"
EXPECTED_DATASET = "habeeblateef/nextai-phase3-architecture-operator-6000"

def src(notebook: dict, index: int) -> str:
    raw = notebook["cells"][index].get("source", "")
    return "".join(raw) if isinstance(raw, list) else raw

class ArchitecturePhase3KaggleNotebookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.notebook = json.loads(NOTEBOOK.read_text(encoding="utf-8"))
        cls.metadata = json.loads(METADATA.read_text(encoding="utf-8"))

    def test_notebook_and_kernel_metadata_are_private_t4(self):
        self.assertEqual(self.notebook.get("nbformat"), 4)
        self.assertTrue(self.metadata["is_private"])
        self.assertTrue(self.metadata["enable_gpu"])
        self.assertEqual(self.metadata["machine_shape"], "NvidiaTeslaT4")
        self.assertEqual(self.metadata["id"], EXPECTED_DATASET)
        sources = self.metadata["dataset_sources"]
        self.assertEqual(len(sources), 2)
        self.assertIn("habeeblateef/nextai-phase2-final-adapter-verified-20261228", sources)
        self.assertIn(EXPECTED_DATASET, sources)
        self.assertEqual(
            self.notebook["metadata"]["kaggle"]["dataSources"],
            [{"sourceId": x, "sourceType": "dataset"} for x in sources],
        )

    def test_all_python_cells_compile(self):
        compiled = 0
        for index, cell in enumerate(self.notebook["cells"]):
            if cell.get("cell_type") != "code":
                continue
            source = src(self.notebook, index).replace("\r\n", "\n")
            first_line = next((line.strip() for line in source.splitlines() if line.strip()), "")
            if first_line.startswith("%") or first_line.startswith("!"):
                continue
            compile(source, f"architecture_phase3_cell_{index}", "exec")
            compiled += 1
        self.assertGreaterEqual(compiled, 7)

    def test_source_commit_and_architecture_only_training_command_are_pinned(self):
        code = "\n".join(src(self.notebook, i) for i in range(len(self.notebook["cells"])))
        self.assertIn(f'SOURCE_COMMIT = "{EXPECTED_SOURCE_COMMIT}"', code)
        self.assertIn('"--phase3-architecture-only"', code)
        self.assertIn('"--source-architecture-data-dir"', code)
        self.assertNotIn('"--phase3-planning"', code)
        self.assertNotIn('"--source-planning-data-dir"', code)

    def test_dataset_gate_stops_before_training_when_dataset_is_missing(self):
        gate = src(self.notebook, 4)
        training = src(self.notebook, 6)
        self.assertIn("ARCHITECTURE_PHASE3_DATASET_NOT_ATTACHED_OR_AMBIGUOUS", gate)
        self.assertIn("No model is loaded and no GPU training is started", gate)
        self.assertIn("architecture_only", gate)
        self.assertIn('"train": 2400', gate)
        self.assertIn('"validation": 300', gate)
        self.assertIn('"test": 300', gate)
        self.assertIn("architecture_operator_dataset", src(self.notebook, 3) + src(self.notebook, 5))
        self.assertIn("--max-steps", training)
        self.assertIn('"6000"', training)

    def test_architecture_semantic_validation_and_rights_run_before_model_load(self):
        preflight = src(self.notebook, 5)
        self.assertIn("validate_architecture_operator_dataset", preflight)
        self.assertIn("require_full_training_coverage=True", preflight)
        self.assertIn("prepare_architecture_operator_sft.py", preflight)
        self.assertIn("KAGGLE_T4_PREFLIGHT=PASS", preflight)
        self.assertIn("phase3-architecture-only-sft", preflight)

    def test_final_receipt_proves_exact_optimizer_step_accounting(self):
        verify = src(self.notebook, 7)
        self.assertIn("operator_phase3_architecture_only", verify)
        self.assertIn("architecture_only_planning_supervision", verify)
        self.assertIn('"cumulative_optimizer_steps_completed": 22000', verify)
        self.assertIn('"native_execution_claimed": False', verify)
        self.assertIn('"test_set_used_for_training": False', verify)

if __name__ == "__main__":
    unittest.main()
