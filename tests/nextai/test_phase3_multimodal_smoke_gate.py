from __future__ import annotations

import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
TRAINER_PATH = ROOT / "training" / "nextai" / "train_nextai.py"
NOTEBOOK_PATH = (
    ROOT / "training" / "nextai" / "kaggle-operator-phase3-6000"
    / "nextai_phase3_native_operator_6000.ipynb"
)


class Phase3MultimodalSmokeGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trainer_source = TRAINER_PATH.read_text(encoding="utf-8")
        cls.notebook = json.loads(NOTEBOOK_PATH.read_text(encoding="utf-8"))
        cls.cells = [
            "".join(cell.get("source", []))
            if isinstance(cell.get("source", []), list)
            else cell.get("source", "")
            for cell in cls.notebook["cells"]
        ]

    def test_smoke_is_image_conditioned_and_uses_actual_trainer_backward_path(self):
        start = self.trainer_source.index("def run_phase3_multimodal_smoke_test")
        end = self.trainer_source.index("\n\ndef main() -> int:", start)
        helper = self.trainer_source[start:end]
        self.assertIn('inputs.get("pixel_values")', helper)
        self.assertIn("trainer.compute_loss(model, inputs)", helper)
        self.assertIn("trainer.accelerator.backward(loss)", helper)
        self.assertIn('"optimizer_step_called": False', helper)
        self.assertIn('"optimizer_created": False', helper)
        self.assertIn('getattr(trainer, "optimizer", None) is not None', helper)
        self.assertIn("global_step_after", helper)
        self.assertIn("torch_module.cuda.synchronize()", helper)
        self.assertNotIn("optimizer.step(", helper)
        self.assertNotIn("scaler.step(", helper)

    def test_smoke_runs_before_trainer_train_and_records_zero_optimizer_updates(self):
        smoke_call = self.trainer_source.index(
            "phase3_multimodal_smoke_test = run_phase3_multimodal_smoke_test(trainer, torch)"
        )
        train_call = self.trainer_source.index("train_metrics = trainer.train(", smoke_call)
        self.assertLess(smoke_call, train_call)
        self.assertIn('run_config["phase3_multimodal_smoke_test_status"] = "PASS"', self.trainer_source)
        self.assertIn('"phase3_multimodal_smoke_test": phase3_multimodal_smoke_test', self.trainer_source)
        self.assertIn('"optimizer_steps_added": 0', self.trainer_source)

    def test_kaggle_notebook_refuses_missing_or_failed_smoke_evidence(self):
        final_cell = self.cells[7]
        self.assertIn("PHASE3_MULTIMODAL_GPU_SMOKE_TEST_NOT_PASS", final_cell)
        self.assertIn("phase3_multimodal_smoke_test_status", final_cell)
        self.assertIn("'phase3_multimodal_smoke_test': smoke_test", final_cell)
        self.assertIn("optimizer_created", final_cell)
        self.assertIn("does not add to the exact 6,000 optimizer-step target", self.cells[0])


if __name__ == "__main__":
    unittest.main()
