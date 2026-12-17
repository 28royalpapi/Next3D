from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "training" / "nextai"))

from train_nextai import inspect_initial_adapter


class InitialAdapterWarmStartTests(unittest.TestCase):
    def make_adapter(self, parent_step: int = 6000, base: str = "Qwen/Qwen3.5-0.8B", rank: int = 16):
        temp = tempfile.TemporaryDirectory(prefix="nextai-adapter-warmstart-")
        adapter = Path(temp.name) / f"checkpoint-{parent_step}"
        adapter.mkdir()
        (adapter / "adapter_config.json").write_text(
            json.dumps({
                "base_model_name_or_path": base,
                "r": rank,
                "peft_type": "LORA",
            }),
            encoding="utf-8",
        )
        (adapter / "trainer_state.json").write_text(
            json.dumps({"global_step": parent_step}),
            encoding="utf-8",
        )
        (adapter / "adapter_model.safetensors").write_bytes(b"verified-adapter-test-weights")
        return temp, adapter

    def test_valid_parent_adapter_is_verified_for_fresh_optimizer(self):
        temp, adapter = self.make_adapter(parent_step=12000)
        self.addCleanup(temp.cleanup)
        result = inspect_initial_adapter(adapter, "Qwen/Qwen3.5-0.8B", 16)
        self.assertEqual(result["parent_optimizer_steps"], 12000)
        self.assertEqual(result["parent_base_model"], "Qwen/Qwen3.5-0.8B")
        self.assertEqual(result["warm_start_mode"], "existing_lora_adapter_with_fresh_optimizer")
        self.assertFalse(result["optimizer_state_reused"])
        expected = hashlib.sha256((adapter / "adapter_model.safetensors").read_bytes()).hexdigest()
        self.assertEqual(result["adapter_weights_sha256"], expected)

    def test_wrong_parent_base_model_is_rejected(self):
        temp, adapter = self.make_adapter(base="Qwen/some-other-model")
        self.addCleanup(temp.cleanup)
        with self.assertRaisesRegex(ValueError, "base model mismatch"):
            inspect_initial_adapter(adapter, "Qwen/Qwen3.5-0.8B", 16)

    def test_equivalent_qwen_base_repository_alias_is_accepted(self):
        temp, adapter = self.make_adapter(base="unsloth/Qwen3.5-0.8B")
        self.addCleanup(temp.cleanup)
        result = inspect_initial_adapter(adapter, "Qwen/Qwen3.5-0.8B", 16)
        self.assertEqual(result["parent_base_model"], "unsloth/Qwen3.5-0.8B")
        self.assertEqual(result["requested_base_model"], "Qwen/Qwen3.5-0.8B")

    def test_wrong_lora_rank_is_rejected(self):
        temp, adapter = self.make_adapter(rank=8)
        self.addCleanup(temp.cleanup)
        with self.assertRaisesRegex(ValueError, "LoRA rank mismatch"):
            inspect_initial_adapter(adapter, "Qwen/Qwen3.5-0.8B", 16)

    def test_missing_checkpoint_metadata_is_rejected(self):
        temp, adapter = self.make_adapter()
        self.addCleanup(temp.cleanup)
        (adapter / "trainer_state.json").unlink()
        with self.assertRaises(FileNotFoundError):
            inspect_initial_adapter(adapter, "Qwen/Qwen3.5-0.8B", 16)

    def test_zero_step_checkpoint_is_rejected(self):
        temp, adapter = self.make_adapter(parent_step=0)
        self.addCleanup(temp.cleanup)
        with self.assertRaisesRegex(ValueError, "positive global_step"):
            inspect_initial_adapter(adapter, "Qwen/Qwen3.5-0.8B", 16)


if __name__ == "__main__":
    unittest.main()
