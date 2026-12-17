from __future__ import annotations

import json
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / ".github" / "scripts"))

from prepare_nextai_parent_adapter import prepare


class PrepareNextAIParentAdapterTests(unittest.TestCase):
    def make_bundle(self, root: Path, steps: int = 6000):
        download = root / "download"
        download.mkdir()
        source = root / "source" / "nextai-training-output"
        adapter = source / "adapter"
        checkpoint = source / "checkpoints" / f"checkpoint-{steps}"
        adapter.mkdir(parents=True)
        checkpoint.mkdir(parents=True)
        (adapter / "adapter_config.json").write_text(json.dumps({
            "base_model_name_or_path": "Qwen/Qwen3.5-0.8B",
            "r": 16,
            "peft_type": "LORA",
        }), encoding="utf-8")
        weights = b"test-lora-adapter-weights"
        (adapter / "adapter_model.safetensors").write_bytes(weights)
        (checkpoint / "adapter_model.safetensors").write_bytes(weights)
        (checkpoint / "trainer_state.json").write_text(json.dumps({
            "global_step": steps,
        }), encoding="utf-8")
        (source / "training_result.json").write_text(json.dumps({
            "global_step": steps,
            "training_metrics": {"train_loss": 0.123},
        }), encoding="utf-8")
        (source / "compute_manifest.json").write_text(json.dumps({
            "cuda_available": True,
            "gpu_name": "Tesla T4",
        }), encoding="utf-8")
        (source / "training_config.json").write_text(json.dumps({
            "base_model": "Qwen/Qwen3.5-0.8B",
            "lora_rank": 16,
        }), encoding="utf-8")
        bundle = download / "nextai-training-output.tar.gz"
        with tarfile.open(bundle, "w:gz") as archive:
            archive.add(source, arcname="nextai-training-output")
        receipt = download / "kaggle_execution_receipt.json"
        receipt.write_text(json.dumps({
            "status": f"TRAINED_{steps}_STEPS",
            "actual_optimizer_steps": steps,
            "gpu_name": "Tesla T4",
            "hugging_face_upload": False,
        }), encoding="utf-8")
        return download

    def test_extracts_only_verified_adapter_and_matching_trainer_state(self):
        with tempfile.TemporaryDirectory(prefix="nextai-parent-test-") as temp:
            root = Path(temp)
            download = self.make_bundle(root, 6000)
            output = root / "parent"
            result = prepare(download, 6000, output)
            adapter = output / "initial-adapter"
            self.assertEqual(result["status"], "VERIFIED")
            self.assertEqual(result["parent_optimizer_steps"], 6000)
            self.assertTrue((adapter / "adapter_config.json").is_file())
            self.assertTrue((adapter / "adapter_model.safetensors").is_file())
            self.assertTrue((adapter / "trainer_state.json").is_file())
            self.assertEqual(
                json.loads((adapter / "trainer_state.json").read_text())["global_step"],
                6000,
            )
            self.assertFalse(result["optimizer_state_reused"])
            self.assertFalse(result["training_corpus_included"])

    def test_wrong_receipt_step_is_rejected(self):
        with tempfile.TemporaryDirectory(prefix="nextai-parent-test-") as temp:
            root = Path(temp)
            download = self.make_bundle(root, 6000)
            with self.assertRaisesRegex(RuntimeError, "RECEIPT_STATUS_MISMATCH"):
                prepare(download, 12000, root / "parent")


if __name__ == "__main__":
    unittest.main()
