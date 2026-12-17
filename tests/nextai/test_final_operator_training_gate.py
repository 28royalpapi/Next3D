from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GATE_DIR = ROOT / "training" / "nextai" / "final-operator-training"
sys.path.insert(0, str(GATE_DIR))

from operator_training_gate import (
    EXPECTED_HOST_VERSIONS,
    MAX_REPLAYS_PER_SOURCE,
    TARGET_HOST_WEIGHTS,
    OperatorTrainingGateError,
    _minimum_record_counts,
    validate_operator_training_manifest,
)


def make_receipt(host, version, kind, index):
    common = {
        "evidence_id": f"{host}-{kind}-{index:06d}",
        "record_id": f"{host}-native-record-{index:06d}",
        "artifact_path": f"evidence/{host}-{index:06d}.json",
        "project_id_hash": "a" * 64,
        "artifact_sha256": "b" * 64,
        "application": host,
        "application_version": version,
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
            "schema_source": "installed_native_adapter" if host in {"autocad", "revit"} else "live_host",
            "schema_validation_pass": True,
            "tool_name": f"{host}.native_operation",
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


def valid_manifest(training_exposure_limit=64000):
    operator_exposures, minimum_traces, minimum_saves = _minimum_record_counts(
        training_exposure_limit
    )
    host_versions = {
        host: {"version": version}
        for host, version in EXPECTED_HOST_VERSIONS.items()
    }
    manifest = {
        "host_versions": host_versions,
        "operator_evidence_artifacts_verified": True,
        "workspace_observations_by_host": {},
        "tool_use_episodes_by_host": {},
        "native_execution_traces_by_host": {},
        "save_reopen_receipts_by_host": {},
        "host_training_weights": dict(TARGET_HOST_WEIGHTS),
        "split_integrity": {
            "cross_split_project_leakage": 0,
            "cross_split_skill_leakage": 0,
            "heldout_used_for_gradient_updates": False,
            "heldout_used_for_retrieval": False,
        },
    }
    for host, version in EXPECTED_HOST_VERSIONS.items():
        count = minimum_traces[host]
        for field, kind in (
            ("workspace_observations_by_host", "workspace"),
            ("tool_use_episodes_by_host", "tool_use"),
            ("native_execution_traces_by_host", "native_execution"),
        ):
            manifest[field][host] = [
                make_receipt(host, version, kind, index)
                for index in range(count)
            ]
        manifest["save_reopen_receipts_by_host"][host] = [
            make_receipt(host, version, "save_reopen", index)
            for index in range(minimum_saves[host])
        ]
    return manifest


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
        with self.assertRaisesRegex(OperatorTrainingGateError, "FINAL_OPERATOR_TRAINING_BLOCKED"):
            validate_operator_training_manifest(l0_manifest)

    def test_85_percent_autodesk_native_operator_mix_passes_at_full_budget(self):
        manifest = valid_manifest()
        result = validate_operator_training_manifest(manifest)
        self.assertEqual(result["status"], "PASS")
        self.assertAlmostEqual(
            result["host_training_weights"]["autocad"] +
            result["host_training_weights"]["revit"],
            0.85,
        )
        self.assertEqual(result["target_native_operator_exposures"], 32000)
        self.assertEqual(result["minimum_native_records_by_host"], {
            "autocad": 3600, "revit": 3200, "freecad": 600, "bimcraft": 600,
        })
        self.assertEqual(result["minimum_save_reopen_records_by_host"], {
            "autocad": 720, "revit": 640, "freecad": 120, "bimcraft": 120,
        })
        self.assertEqual(MAX_REPLAYS_PER_SOURCE, 4)
        self.assertFalse(result["production_readiness_claimed"])

    def test_bounded_six_thousand_step_budget_uses_actual_exposure_count(self):
        # 6,000 steps x batch 1 x accumulation 8 = 48,000 exposures.
        manifest = valid_manifest(training_exposure_limit=48000)
        result = validate_operator_training_manifest(
            manifest, training_exposure_limit=48000
        )
        self.assertEqual(result["target_native_operator_exposures"], 24000)
        self.assertEqual(result["minimum_native_records_by_host"], {
            "autocad": 2700, "revit": 2400, "freecad": 450, "bimcraft": 450,
        })

    def test_missing_autocad_execution_trace_blocks_the_real_training_budget(self):
        manifest = valid_manifest()
        manifest["native_execution_traces_by_host"]["autocad"].pop()
        with self.assertRaisesRegex(OperatorTrainingGateError, "autocad needs at least 3600"):
            validate_operator_training_manifest(manifest)

    def test_execution_trace_must_share_record_with_observation_and_tool_use(self):
        manifest = valid_manifest()
        manifest["tool_use_episodes_by_host"]["autocad"][0]["record_id"] = "autocad-unmatched-tool-record"
        with self.assertRaisesRegex(OperatorTrainingGateError, "without matching workspace observation"):
            validate_operator_training_manifest(manifest)

    def test_fake_or_synthetic_trace_cannot_satisfy_admission(self):
        manifest = valid_manifest()
        manifest["native_execution_traces_by_host"]["revit"][0]["synthetic"] = True
        with self.assertRaisesRegex(OperatorTrainingGateError, "synthetic=false"):
            validate_operator_training_manifest(manifest)

    def test_autodesk_weights_are_exact_and_not_metadata_only(self):
        manifest = valid_manifest()
        manifest["host_training_weights"] = {
            "autocad": 0.40, "revit": 0.40, "freecad": 0.10, "bimcraft": 0.10,
        }
        with self.assertRaisesRegex(OperatorTrainingGateError, "autocad training weight must equal"):
            validate_operator_training_manifest(manifest)

    def test_heldout_retrieval_is_forbidden(self):
        manifest = valid_manifest()
        manifest["split_integrity"]["heldout_used_for_retrieval"] = True
        with self.assertRaisesRegex(OperatorTrainingGateError, "heldout_used_for_retrieval"):
            validate_operator_training_manifest(manifest)


if __name__ == "__main__":
    unittest.main()
