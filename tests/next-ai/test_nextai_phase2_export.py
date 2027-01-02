from __future__ import annotations

import hashlib
import importlib.util
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "export_nextai_phase2_local_model.py"
SPEC = importlib.util.spec_from_file_location("export_nextai_phase2_local_model", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class Phase2LocalModelRecoveryTests(unittest.TestCase):
    def evidence(self):
        adapter_config = {
            "base_model_name_or_path": MODULE.BASE_MODEL,
            "peft_type": "LORA",
            "r": 16,
            "target_modules": "vision language self_attn q_proj",
        }
        training_result = {
            "phase": "operator_phase2",
            "base_model": MODULE.BASE_MODEL,
            "phase1_optimizer_steps": 6000,
            "phase2_optimizer_steps_completed": 10000,
            "global_step": 10000,
            "cumulative_optimizer_steps_completed": 16000,
            "phase2_resume_optimizer_state_restored": True,
            "vision_encoder_lora_adapted": True,
            "test_set_used_for_training": False,
            "data_integrity": {
                "status": "PASS",
                "splits": {
                    "train": {"records": 11454},
                    "validation": {"records": 1667},
                    "test": {"records": 1572},
                },
            },
            "train_records": 11454,
            "validation_records": 1667,
            "held_out_test_records": 1572,
            "initial_adapter_fingerprint": {
                "adapter_config_sha256": MODULE.ADAPTER_CONFIG_SHA256,
                "adapter_weights_sha256": MODULE.PHASE1_ADAPTER_WEIGHTS_SHA256,
                "adapter_weights_file": "adapter_model.safetensors",
                "base_model_name_or_path": MODULE.BASE_MODEL,
            },
            "vision_encoder_weights_frozen": False,
            "validation_metrics_by_domain": {
                "status": "PENDING_POST_TRAINING_EVALUATION"
            },
            "held_out_test_metrics_by_domain": {
                "status": "PENDING_POST_TRAINING"
            },
        }
        training_config = {
            "phase": "operator_phase2",
            "base_model": MODULE.BASE_MODEL,
            "phase2_optimizer_steps_target": 10000,
            "cumulative_optimizer_step_target": 16000,
            "initial_adapter_fingerprint": {
                "adapter_config_sha256": MODULE.ADAPTER_CONFIG_SHA256,
                "adapter_weights_sha256": MODULE.PHASE1_ADAPTER_WEIGHTS_SHA256,
                "adapter_weights_file": "adapter_model.safetensors",
                "base_model_name_or_path": MODULE.BASE_MODEL,
            },
        }
        resume_receipt = {
            "status": "PASS",
            "resume_training_completed": True,
            "phase2_optimizer_scheduler_rng_scaler_state_restored": True,
            "phase2_checkpoint_step_restored": 5200,
            "phase2_global_step_completed": 10000,
            "cumulative_step_target": 16000,
            "training_config_sha256": MODULE.PHASE2_RESUME_CONFIG_SHA256,
        }
        return adapter_config, training_result, training_config, resume_receipt

    def test_accepts_the_exact_phase1_plus_phase2_multimodal_lineage(self):
        MODULE.validate_phase2_evidence(*self.evidence())

    def test_rejects_wrong_cumulative_step_lineage(self):
        values = list(self.evidence())
        values[1]["cumulative_optimizer_steps_completed"] = 15200
        with self.assertRaises(MODULE.ExportGateError):
            MODULE.validate_phase2_evidence(*values)

    def test_rejects_adapter_without_vision_lora(self):
        values = list(self.evidence())
        values[0]["target_modules"] = "language self_attn q_proj"
        with self.assertRaises(MODULE.ExportGateError):
            MODULE.validate_phase2_evidence(*values)

    def test_rejects_any_use_of_test_split_for_training(self):
        values = list(self.evidence())
        values[1]["test_set_used_for_training"] = True
        with self.assertRaises(MODULE.ExportGateError):
            MODULE.validate_phase2_evidence(*values)

    def test_rejects_missing_resume_state_restoration(self):
        values = list(self.evidence())
        values[3]["phase2_optimizer_scheduler_rng_scaler_state_restored"] = False
        with self.assertRaises(MODULE.ExportGateError):
            MODULE.validate_phase2_evidence(*values)

    def test_recovery_zip_is_hash_pinned_and_only_extracts_final_adapter(self):
        adapter_config, training_result, training_config, resume_receipt = self.evidence()
        receipt_bytes = json.dumps(resume_receipt).encode()
        adapter_files = {
            "README.md": b"adapter notes",
            "adapter_config.json": json.dumps(adapter_config).encode(),
            "adapter_model.safetensors": b"GGUF is not relevant here; this is a synthetic safetensors fixture",
            "chat_template.jinja": b"{{ messages }}",
            "tokenizer.json": b'{"version":"1"}',
            "tokenizer_config.json": b'{"tokenizer_class":"fixture"}',
            "processor_config.json": b'{"processor_class":"fixture"}',
        }
        # The synthetic adapter_config.json has a different byte hash from the
        # pinned production adapter. Bind both synthetic evidence documents to
        # that fixture hash so the real production validator still checks the
        # same lineage relationship without changing its expected constants.
        synthetic_adapter_config_sha256 = digest(adapter_files["adapter_config.json"])
        training_result["initial_adapter_fingerprint"]["adapter_config_sha256"] = synthetic_adapter_config_sha256
        training_config["initial_adapter_fingerprint"]["adapter_config_sha256"] = synthetic_adapter_config_sha256
        training_result_bytes = json.dumps(training_result).encode()
        training_config_bytes = json.dumps(training_config).encode()
        files = {
            "training_result.json": training_result_bytes,
            "training_config.json": training_config_bytes,
            "phase2-resume-receipt.json": receipt_bytes,
            **{f"adapter/{name}": data for name, data in adapter_files.items()},
            "checkpoints/checkpoint-10000/adapter_config.json": adapter_files["adapter_config.json"],
            "checkpoints/checkpoint-10000/adapter_model.safetensors": adapter_files["adapter_model.safetensors"],
        }
        prefix = MODULE.OUTPUT_PREFIX
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive_path = root / "audit.zip"
            with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for name, data in files.items():
                    archive.writestr(prefix + name, data)
            artifact_sha = MODULE.sha256_file(archive_path)
            adapter_hashes = {
                name: digest(data)
                for name, data in adapter_files.items()
                if name != "README.md"
            }
            with (
                patch.object(MODULE, "ARTIFACT_SHA256", artifact_sha),
                patch.object(MODULE, "TRAINING_RESULT_SHA256", digest(training_result_bytes)),
                patch.object(MODULE, "TRAINING_CONFIG_SHA256", digest(training_config_bytes)),
                patch.object(MODULE, "RESUME_RECEIPT_SHA256", digest(receipt_bytes)),
                patch.object(MODULE, "PHASE2_RESUME_CONFIG_SHA256", resume_receipt["training_config_sha256"]),
                patch.object(MODULE, "ADAPTER_FILE_SHA256", adapter_hashes),
                patch.object(MODULE, "ADAPTER_SHA256", adapter_hashes["adapter_model.safetensors"]),
                patch.object(MODULE, "ADAPTER_CONFIG_SHA256", adapter_hashes["adapter_config.json"]),
            ):
                output = root / "recovered"
                manifest = MODULE.verify_and_extract(archive_path, output)
            self.assertEqual(manifest["model_lineage"]["cumulative_optimizer_steps"], 16000)
            self.assertEqual(manifest["export_status"], "SOURCE_VERIFIED_EXPORT_NOT_RUN")
            self.assertTrue((output / "adapter" / "adapter_model.safetensors").is_file())
            self.assertFalse((output / "training-output" / "checkpoints").exists())
            self.assertFalse((output / "evidence" / "adapter_model.safetensors").exists())
            self.assertEqual(
                manifest["release_status"],
                "BLOCKED_PENDING_MODEL_EXPORT_PHASE3_AND_POST_TRAINING_EVALUATION",
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
