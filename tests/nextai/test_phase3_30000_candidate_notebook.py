from __future__ import annotations
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
NOTEBOOK_PATH = ROOT / "training" / "nextai" / "kaggle-operator-phase3-30000-candidate" / "nextai_phase3_30000_candidate.ipynb"
METADATA_PATH = NOTEBOOK_PATH.with_name("kernel-metadata.json")
CANDIDATE_PATH = ROOT / "training" / "nextai" / "operator_phase3" / "phase3_training_30000_candidate.v1.json"

def source(cell):
    value = cell.get("source", "")
    return "".join(value) if isinstance(value, list) else value

class Phase3ThirtyThousandCandidateNotebookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.notebook = json.loads(NOTEBOOK_PATH.read_text(encoding="utf-8"))
        cls.metadata = json.loads(METADATA_PATH.read_text(encoding="utf-8"))
        cls.cells = [source(item) for item in cls.notebook["cells"]]
        cls.candidate = json.loads(CANDIDATE_PATH.read_text(encoding="utf-8"))

    def test_notebook_is_valid_v4_and_all_python_cells_compile(self):
        self.assertEqual(self.notebook.get("nbformat"), 4)
        self.assertGreaterEqual(len(self.cells), 6)
        compiled = 0
        for index, item in enumerate(self.notebook["cells"]):
            if item.get("cell_type") != "code":
                continue
            code = source(item).replace("\\r\\n", "\\n")
            first = next((line.strip() for line in code.splitlines() if line.strip()), "")
            if first.startswith("%") or first.startswith("!"):
                continue
            compile(code, f"nextai_phase3_30000_candidate.ipynb:cell-{index}", "exec")
            compiled += 1
        self.assertGreaterEqual(compiled, 4)

    def test_notebook_is_pinned_to_separate_candidate_trainer_revision(self):
        self.assertIn('SOURCE_COMMIT = "14bab8fcfe775535fdb7735ccf10757134e21564"', self.cells[3])
        self.assertIn("phase3_30000_training_gate.py", self.cells[3])
        self.assertIn("train_nextai.py", self.cells[3])

    def test_safe_preflight_default_and_explicit_approval_are_required(self):
        self.assertIn('TRAINING_STAGE = "preflight"', self.cells[2])
        self.assertIn("TRAINING_APPROVED = False", self.cells[2])
        self.assertIn('if TRAINING_STAGE == "preflight":', self.cells[5])
        self.assertIn("--authorize-30k-candidate-training", self.cells[5])
        self.assertNotIn("kaggle kernels push", "\\n".join(self.cells))

    def test_notebook_implements_pilot_and_two_exact_checkpoint_targets(self):
        all_cells = "\\n".join(self.cells)
        self.assertIn("throughput_pilot", all_cells)
        self.assertIn("first_window_to_20000", all_cells)
        self.assertIn("second_window_to_30000", all_cells)
        self.assertIn("nextai-phase3-30000-pilot-checkpoint.tar.gz", all_cells)
        self.assertIn("nextai-phase3-30000-first-window-checkpoint.tar.gz", all_cells)
        self.assertIn('"--max-steps", max_steps', all_cells)
        self.assertIn('"--resume-from-checkpoint"', all_cells)
        self.assertIn('"--candidate-throughput-pilot"', all_cells)
        self.assertIn("PHASE3_30K_CUMULATIVE_STEP_ACCOUNTING_MISMATCH", all_cells)

    def test_candidate_source_and_sft_must_be_verified_separately(self):
        all_cells = "\\n".join(self.cells)
        self.assertIn("candidate_dataset_manifest.json", all_cells)
        self.assertIn("candidate_sft_manifest.json", all_cells)
        self.assertIn("validate_candidate_training_inputs", all_cells)
        self.assertIn("3,915-reference-group", self.cells[0])

    def test_t4_metadata_attaches_the_verified_phase2_lineage_privately(self):
        self.assertTrue(self.metadata["is_private"])
        self.assertTrue(self.metadata["enable_gpu"])
        self.assertEqual(self.metadata["machine_shape"], "NvidiaTeslaT4")
        self.assertTrue(self.notebook["metadata"]["kaggle"]["enableGpu"])
        self.assertEqual(self.notebook["metadata"]["kaggle"]["accelerator"], "gpu")
        self.assertEqual(self.metadata["dataset_sources"], ["habeeblateef/nextai-phase2-final-adapter-verified-20261228"])
        self.assertEqual(self.notebook["metadata"]["kaggle"]["dataSources"], [
            {"sourceId": "habeeblateef/nextai-phase2-final-adapter-verified-20261228", "sourceType": "dataset"}
        ])

    def test_training_notebook_verifies_checkpoint_tree_receipt_for_resume_and_output(self):
        all_cells = "\\n".join(self.cells)
        self.assertIn("verify_candidate_checkpoint_receipt", all_cells)
        self.assertIn("PHASE3_30K_RESUME_CHECKPOINT_RECEIPT=PASS", all_cells)
        self.assertIn("PHASE3_30K_CHECKPOINT_TREE_RECEIPT_NOT_PASS", all_cells)
        self.assertIn("checkpoint_tree_sha256", all_cells)
        self.assertIn("checkpoint_receipt_sha256", all_cells)
        self.assertIn("adapter", all_cells)
        self.assertIn("optimizer", all_cells)
        self.assertIn("scheduler", all_cells)
        self.assertIn("RNG", all_cells.upper())

    def test_separate_preflight_notebook_is_cpu_only_and_never_submits_training(self):
        preflight_path = ROOT / "training" / "nextai" / "kaggle-operator-phase3-30000" / "nextai_phase3_30000_preflight.ipynb"
        metadata_path = preflight_path.with_name("kernel-metadata.json")
        preflight = json.loads(preflight_path.read_text(encoding="utf-8"))
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        self.assertFalse(metadata["enable_gpu"])
        self.assertTrue(metadata["is_private"])
        self.assertEqual(preflight["metadata"]["kernelspec"]["name"], "python3")
        self.assertIn("14bab8fcfe775535fdb7735ccf10757134e21564", sources[3])
        sources = [source(cell) for cell in preflight["cells"]]
        all_cells = "\\n".join(sources)
        self.assertIn("training_submission_allowed': False", all_cells)
        self.assertIn("'gpu_training_started': False", all_cells)
        self.assertIn("optimizer_updates_added': 0", all_cells)
        self.assertIn("candidate_dataset_manifest.json", all_cells)
        self.assertIn("candidate_sft_manifest.json", all_cells)
        self.assertIn("validate_candidate_training_inputs", all_cells)
        self.assertIn("ACTIVE_6K_GUARD_CHANGED", all_cells)
        self.assertNotIn("kaggle kernels push", all_cells.lower())
        self.assertNotIn("torch.cuda", all_cells)
        for index, cell in enumerate(preflight["cells"]):
            if cell.get("cell_type") == "code":
                code = source(cell)
                compile(code, f"phase3-30000-preflight:cell-{index}", "exec")

    def test_readiness_does_not_conflate_notebook_with_dataset_publication(self):
        candidate = self.candidate["implementation_readiness"]["30000_candidate_only"]
        self.assertTrue(candidate["candidate_kaggle_notebook_and_resume_receipt"].startswith("IMPLEMENTED_SEPARATE_CANDIDATE_NOTEBOOK"))
        self.assertIn("DATASET_PUBLICATION_AND_GPU_LAUNCH_STILL_BLOCKED", candidate["candidate_kaggle_notebook_and_resume_receipt"])
        self.assertEqual(candidate["reviewed_source_records_and_images"], "NOT_YET_ASSEMBLED")
        self.assertFalse(self.candidate["active_guard_policy"]["change_active_guard"])

if __name__ == "__main__":
    unittest.main()
