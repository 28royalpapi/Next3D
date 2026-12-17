from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GATE_DIR = ROOT / "training" / "nextai" / "final-operator-training"
sys.path.insert(0, str(GATE_DIR))

from operator_training_gate import (
    EXPECTED_HOST_VERSIONS,
    OperatorTrainingGateError,
    validate_operator_training_manifest,
)


def valid_manifest():
    hosts = tuple(EXPECTED_HOST_VERSIONS)
    return {
        "host_versions": dict(EXPECTED_HOST_VERSIONS),
        "workspace_observation_records_by_host": {host: 1 for host in hosts},
        "tool_use_records_by_host": {host: 1 for host in hosts},
        "native_execution_trace_records_by_host": {host: 1 for host in hosts},
        "save_reopen_records_by_host": {host: 1 for host in hosts},
        "host_training_weights": {
            "autocad": 0.35,
            "revit": 0.35,
            "freecad": 0.15,
            "bimcraft": 0.15,
        },
        "split_integrity": {
            "cross_split_project_leakage": 0,
            "cross_split_skill_leakage": 0,
            "heldout_used_for_gradient_updates": False,
            "heldout_used_for_retrieval": False,
        },
    }


class OperatorTrainingGateTests(unittest.TestCase):
    def test_l0_only_832_record_curriculum_is_blocked(self):
        l0_manifest = {
            "status": "PASS",
            "host_versions": dict(EXPECTED_HOST_VERSIONS),
            "records": {"train": 576, "validation": 128, "test": 128},
            "evidence_level": "L0_authored_learning_example",
            "native_execution_trace_records": 0,
            "native_execution_claimed": False,
        }
        with self.assertRaisesRegex(
            OperatorTrainingGateError,
            "FINAL_OPERATOR_TRAINING_BLOCKED",
        ):
            validate_operator_training_manifest(l0_manifest)

    def test_complete_four_host_evidence_manifest_passes(self):
        receipt = validate_operator_training_manifest(valid_manifest())
        self.assertEqual(receipt["status"], "PASS")
        self.assertTrue(receipt["training_allowed"])
        self.assertFalse(receipt["production_readiness_claimed"])
        self.assertEqual(receipt["host_training_weights"]["autocad"], 0.35)
        self.assertEqual(receipt["host_training_weights"]["revit"], 0.35)

    def test_missing_autodesk_native_trace_blocks_training(self):
        manifest = valid_manifest()
        manifest["native_execution_trace_records_by_host"]["autocad"] = 0
        with self.assertRaisesRegex(OperatorTrainingGateError, "autocad needs"):
            validate_operator_training_manifest(manifest)

    def test_autodesk_benchmark_priority_is_enforced(self):
        manifest = valid_manifest()
        manifest["host_training_weights"] = {
            "autocad": 0.20,
            "revit": 0.30,
            "freecad": 0.25,
            "bimcraft": 0.25,
        }
        with self.assertRaisesRegex(OperatorTrainingGateError, "autocad training weight"):
            validate_operator_training_manifest(manifest)

    def test_heldout_retrieval_is_forbidden(self):
        manifest = valid_manifest()
        manifest["split_integrity"]["heldout_used_for_retrieval"] = True
        with self.assertRaisesRegex(OperatorTrainingGateError, "heldout_used_for_retrieval"):
            validate_operator_training_manifest(manifest)


if __name__ == "__main__":
    unittest.main()
