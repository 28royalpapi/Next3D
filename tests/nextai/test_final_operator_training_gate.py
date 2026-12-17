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


def receipt(host, version, kind):
    common = {
        "evidence_id": f"{host}-{kind}-001",
        "record_id": f"{host}-native-record",
        "artifact_path": "evidence/shared-trace.json",
        "application": host,
        "application_version": version,
        "project_id_hash": "a" * 64,
        "artifact_sha256": "b" * 64,
        "split": "train",
        "source_type": "native_host_capture",
        "synthetic": False,
    }
    if kind == "workspace":
        common.update({
            "workspace_state_sha256": "c" * 64,
            "live_observation": True,
            "viewport_or_native_state_captured": True,
        })
    elif kind == "tool_use":
        common.update({
            "tool_schema_sha256": "d" * 64,
            "arguments_sha256": "e" * 64,
            "tool_result_sha256": "f" * 64,
            "schema_source": "live_host",
            "schema_validation_pass": True,
            "tool_name": host + ".create_native_object",
        })
    elif kind == "native_execution":
        common.update({
            "before_state_sha256": "1" * 64,
            "after_state_sha256": "2" * 64,
            "tool_result_sha256": "3" * 64,
            "native_execution_confirmed": True,
            "execution_status": "succeeded",
        })
    elif kind == "save_reopen":
        common.update({
            "saved_file_sha256": "4" * 64,
            "reopened_state_sha256": "5" * 64,
            "save_confirmed": True,
            "close_confirmed": True,
            "reopen_confirmed": True,
            "state_revalidated": True,
        })
    return common


def valid_manifest():
    hosts = tuple(EXPECTED_HOST_VERSIONS)
    versions = {host: {"version": version} for host, version in EXPECTED_HOST_VERSIONS.items()}
    return {
        "host_versions": versions,
        "operator_evidence_artifacts_verified": True,
        "workspace_observations_by_host": {
            host: [
                dict(receipt(host, versions[host]["version"], "workspace"),
                     record_id=f"{host}-workspace-{i:04d}")
                for i in range(500 if host in {"autocad", "revit"} else 250)
            ] for host in hosts
        },
        "tool_use_episodes_by_host": {
            host: [
                dict(receipt(host, versions[host]["version"], "tool_use"),
                     record_id=f"{host}-tool-use-{i:04d}")
                for i in range(500 if host in {"autocad", "revit"} else 250)
            ] for host in hosts
        },
        "native_execution_traces_by_host": {
            host: [
                dict(receipt(host, versions[host]["version"], "native_execution"),
                     record_id=f"{host}-native-execution-{i:04d}")
                for i in range(500 if host in {"autocad", "revit"} else 250)
            ] for host in hosts
        },
        "save_reopen_receipts_by_host": {
            host: [
                dict(receipt(host, versions[host]["version"], "save_reopen"),
                     record_id=f"{host}-save-reopen-{i:04d}")
                for i in range(100 if host in {"autocad", "revit"} else 50)
            ] for host in hosts
        },
        "host_training_weights": {
            "autocad": 0.40,
            "revit": 0.40,
            "freecad": 0.10,
            "bimcraft": 0.10,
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
            "host_versions": {
                host: {"version": version}
                for host, version in EXPECTED_HOST_VERSIONS.items()
            },
            "records": {"train": 576, "validation": 128, "test": 128},
            "evidence_level": "L0_authored_learning_example",
            "native_execution_claimed": False,
        }
        with self.assertRaisesRegex(
            OperatorTrainingGateError,
            "FINAL_OPERATOR_TRAINING_BLOCKED",
        ):
            validate_operator_training_manifest(l0_manifest)

    def test_complete_four_host_record_level_evidence_passes(self):
        receipt_out = validate_operator_training_manifest(valid_manifest())
        self.assertEqual(receipt_out["status"], "PASS")
        self.assertTrue(receipt_out["training_allowed"])
        self.assertTrue(receipt_out["record_level_artifact_hashes_verified"])
        self.assertFalse(receipt_out["production_readiness_claimed"])
        self.assertEqual(receipt_out["host_training_weights"]["autocad"], 0.40)
        self.assertEqual(receipt_out["host_training_weights"]["revit"], 0.40)
        self.assertEqual(receipt_out["host_training_weights"]["freecad"], 0.10)
        self.assertEqual(receipt_out["host_training_weights"]["bimcraft"], 0.10)

    def test_missing_autodesk_native_trace_blocks_training(self):
        manifest = valid_manifest()
        manifest["native_execution_traces_by_host"]["autocad"] = []
        with self.assertRaisesRegex(OperatorTrainingGateError, "autocad needs at least 500 native execution trace receipts"):
            validate_operator_training_manifest(manifest)

    def test_fake_count_cannot_replace_receipt(self):
        manifest = valid_manifest()
        manifest["native_execution_traces_by_host"]["revit"][0]["synthetic"] = True
        with self.assertRaisesRegex(OperatorTrainingGateError, "synthetic=false"):
            validate_operator_training_manifest(manifest)

    def test_autodesk_benchmark_priority_is_enforced(self):
        manifest = valid_manifest()
        manifest["host_training_weights"] = {
            "autocad": 0.35,
            "revit": 0.45,
            "freecad": 0.10,
            "bimcraft": 0.10,
        }
        with self.assertRaisesRegex(OperatorTrainingGateError, "autocad training weight"):
            validate_operator_training_manifest(manifest)

    def test_autodesk_weights_must_be_exactly_80_percent(self):
        manifest = valid_manifest()
        manifest["host_training_weights"] = {
            "autocad": 0.35,
            "revit": 0.45,
            "freecad": 0.10,
            "bimcraft": 0.10,
        }
        with self.assertRaisesRegex(OperatorTrainingGateError, "autocad training weight must equal 0.40"):
            validate_operator_training_manifest(manifest)

    def test_one_receipt_cannot_claim_complete_host_training(self):
        manifest = valid_manifest()
        manifest["native_execution_traces_by_host"]["autocad"] = manifest["native_execution_traces_by_host"]["autocad"][:1]
        with self.assertRaisesRegex(OperatorTrainingGateError, "at least 500 native execution trace receipts"):
            validate_operator_training_manifest(manifest)

    def test_heldout_retrieval_is_forbidden(self):
        manifest = valid_manifest()
        manifest["split_integrity"]["heldout_used_for_retrieval"] = True
        with self.assertRaisesRegex(OperatorTrainingGateError, "heldout_used_for_retrieval"):
            validate_operator_training_manifest(manifest)


if __name__ == "__main__":
    unittest.main()
