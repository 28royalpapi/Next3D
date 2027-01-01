from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np
import torch
from PIL import Image

from training.nextai.operator_phase3.train_architecture_perception import (
    CLASSES,
    calibrate_decision_thresholds,
)


class ConstantLogitModel(torch.nn.Module):
    def forward(self, value: torch.Tensor) -> torch.Tensor:
        batch, _, height, width = value.shape
        return torch.zeros(
            (batch, len(CLASSES), height, width),
            dtype=value.dtype,
            device=value.device,
        )


class ArchitecturePerceptionCalibrationTests(unittest.TestCase):
    def test_validation_calibration_uses_original_512px_mask_grid(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            image_path = root / "plan.png"
            mask_path = root / "mask.npz"
            Image.new("L", (512, 512), color=255).save(image_path)

            masks = np.zeros((len(CLASSES), 512, 512), dtype=np.uint8)
            for channel in range(len(CLASSES)):
                top = 16 + channel * 40
                masks[channel, top:top + 20, 24:44] = 255
            np.savez_compressed(
                mask_path,
                masks=masks,
                class_names=np.asarray(CLASSES),
                units=np.asarray("binary_8bit"),
            )
            sample = {
                "group_id": "synthetic-validation-group",
                "plan_id": "synthetic-validation-plan",
                "image_path": image_path,
                "image_sha256": "a" * 64,
                "mask_path": mask_path,
            }

            report = calibrate_decision_thresholds(
                ConstantLogitModel(),
                [sample],
                image_size=384,
                device=torch.device("cpu"),
            )

            self.assertEqual(report["status"], "PASS")
            self.assertFalse(report["test_split_used_for_calibration"])
            self.assertEqual(report["validation_plan_count"], 1)
            for class_name in CLASSES:
                item = report["per_class"][class_name]
                self.assertEqual(item["validation_ground_truth_positive_pixels"], 400)
                self.assertGreater(item["decision_threshold"], 0.0)
                self.assertLess(item["decision_threshold"], 1.0)


if __name__ == "__main__":
    unittest.main()
