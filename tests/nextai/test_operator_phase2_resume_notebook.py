from __future__ import annotations

import ast
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NOTEBOOK_PATH = (
    ROOT / "training/nextai/kaggle-operator-resume-5200/"
    "nextai_phase2_resume_from_5200.ipynb"
)
METADATA_PATH = (
    ROOT / "training/nextai/kaggle-operator-resume-5200/kernel-metadata.json"
)


class Phase2ResumeNotebookTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.notebook = json.loads(NOTEBOOK_PATH.read_text(encoding="utf-8"))
        cls.metadata = json.loads(METADATA_PATH.read_text(encoding="utf-8"))

    def cell(self, index: int) -> str:
        source = self.notebook["cells"][index]["source"]
        return "".join(source) if isinstance(source, list) else source

    def test_kaggle_metadata_attaches_private_checkpoint_and_original_training_inputs(self):
        self.assertEqual(
            self.metadata["id"],
            "habeeblateef/nextai-four-host-native-operator-resume-5200",
        )
        sources = set(self.metadata["dataset_sources"])
        self.assertIn("habeeblateef/nextai-op-5200-recovery-20261224", sources)
        self.assertIn("habeeblateef/nextai-four-host-operator-phase2-10000-20261222", sources)
        self.assertIn("habeeblateef/nextai-qwen-priority-resume-6000-20261216", sources)
        self.assertEqual(self.metadata["machine_shape"], "NvidiaTeslaT4")
        self.assertEqual(self.metadata["enable_gpu"], "true")

    def test_recovery_cell_requires_step5200_and_hash_verifies_all_recovered_files(self):
        source = self.cell(7)
        self.assertIn("FULL_RESUMABLE_CHECKPOINT_5200", source)
        self.assertIn('global_step", 0)) != 5200', source)
        self.assertIn('hashlib.sha256(source.read_bytes()).hexdigest()', source)
        for filename in (
            "adapter_model.safetensors",
            "optimizer.pt",
            "scheduler.pt",
            "rng_state.pth",
            "scaler.pt",
            "trainer_state.json",
        ):
            self.assertIn(filename, source)
        self.assertIn("phase2_dataset_manifest_sha256", source)

    def test_training_cell_resumes_existing_checkpoint_without_phase1_reinitialization(self):
        source = self.cell(9)
        command = source.split("command = [", 1)[1].split("\n]", 1)[0]
        self.assertIn('"--resume-from-checkpoint"', command)
        self.assertNotIn('"--initial-adapter"', command)
        self.assertNotIn("shutil.rmtree(OUTPUT_DIR)", source)
        self.assertIn("RESUME_CHECKPOINT", source)

    def test_acceptance_requires_10000_phase2_steps_and_16000_cumulative_steps(self):
        source = self.cell(10)
        self.assertIn('result.get("phase2_resume_optimizer_state_restored") is not True', source)
        self.assertIn('config.get("global_step_at_start", -1)) != 5200', source)
        self.assertIn('result.get("phase2_optimizer_steps_completed", 0)) != 10000', source)
        self.assertIn('result.get("cumulative_optimizer_steps_completed", 0)) != 16000', source)
        self.assertIn('checkpoint.get("global_step", 0)) != 10000', source)

    def test_resume_notebook_python_cells_parse(self):
        for index in (2, 3, 4, 5, 6, 7, 8, 9, 10, 11):
            source = self.cell(index)
            with self.subTest(cell=index):
                ast.parse(source)


if __name__ == "__main__":
    unittest.main()
