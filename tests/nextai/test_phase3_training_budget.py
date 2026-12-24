from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "training" / "nextai"))
from train_nextai import (
    PHASE3_OPERATOR_STEPS,
    PHASE3_TRAINING_PROFILE,
    validate_operator_phase3_manifest,
)


def make_manifest(root: Path, *, train_per_host: int = 750) -> dict:
    host_names = ("autocad", "revit", "freecad", "bimcraft")
    minimums = {"train": train_per_host, "validation": 75, "test": 75}
    host_counts = {}
    split_counts = {}
    artifacts = {}
    for split, per_host in minimums.items():
        host_counts[split] = {host: per_host for host in host_names}
        count = per_host * len(host_names)
        split_counts[split] = count
        sft_name = f"{split}.jsonl"
        evidence_name = f"{split}.native-evidence.jsonl"
        (root / sft_name).write_text('{"record_id":"' + split + '"}\\n', encoding="utf-8")
        (root / evidence_name).write_text('{"record_id":"' + split + '"}\\n', encoding="utf-8")
        artifacts[split] = {
            "sft_path": sft_name,
            "sft_sha256": hashlib.sha256((root / sft_name).read_bytes()).hexdigest(),
            "evidence_path": evidence_name,
            "evidence_sha256": hashlib.sha256((root / evidence_name).read_bytes()).hexdigest(),
            "records": count,
        }
    fingerprint = hashlib.sha256(
        "".join(artifacts[split]["sft_sha256"] for split in ("train", "validation", "test")).encode("ascii")
    ).hexdigest()
    return {
        "schema_version": "nextai.phase3.toolbar-action-dataset.v1",
        "status": "PASS",
        "phase": "operator_phase3",
        "split_counts": split_counts,
        "host_counts": host_counts,
        "artifacts": artifacts,
        "data_fingerprint": fingerprint,
        "native_action_count": 15000,
        "distinct_visual_hash_count": 500,
        "toolbar_action_training_ready_records": sum(split_counts.values()),
        "all_actions_have_exact_ui_surface_refs": True,
        "all_actions_match_live_native_tool_schema_hashes": True,
        "all_records_pass_native_save_close_reopen": True,
        "four_host_reference_pairing_status": "PASS",
        "four_host_reference_pairing": {
            "status": "PASS",
            "required_hosts": list(host_names),
            "splits": {
                "train": {
                    "paired_reference_group_count": 750,
                    "paired_record_count": 3000,
                    "groups_by_family": {"architectural_building": 469, "coordinated_mep_building": 281},
                },
                "validation": {
                    "paired_reference_group_count": 75,
                    "paired_record_count": 300,
                    "groups_by_family": {"architectural_building": 47, "coordinated_mep_building": 28},
                },
                "test": {
                    "paired_reference_group_count": 75,
                    "paired_record_count": 300,
                    "groups_by_family": {"architectural_building": 47, "coordinated_mep_building": 28},
                },
            },
        },
        "all_architecture_and_mep_groups_have_four_native_outputs": True,
        "phase2_dataset_modified": False,
        "phase2_source_fingerprint": "unchanged-and-not-imported",
    }


class Phase3TrainingBudgetTests(unittest.TestCase):
    def test_budget_is_exactly_six_thousand_steps_and_stage_windows_are_contiguous(self):
        self.assertEqual(PHASE3_OPERATOR_STEPS, 6000)
        stages = PHASE3_TRAINING_PROFILE["stages"]
        self.assertEqual(sum(stage["steps"] for stage in stages), 6000)
        self.assertEqual(stages[0]["start"], 1)
        self.assertEqual(stages[-1]["end"], 6000)
        for previous, current in zip(stages, stages[1:]):
            self.assertEqual(current["start"], previous["end"] + 1)

    def test_budget_has_all_four_hosts_and_stage_step_totals_match(self):
        expected_hosts = {"autocad", "revit", "freecad", "bimcraft"}
        for stage in PHASE3_TRAINING_PROFILE["stages"]:
            self.assertEqual(set(stage["host_steps"]), expected_hosts)
            self.assertEqual(sum(stage["host_steps"].values()), stage["steps"])

    def test_phase3_requires_real_native_traces_and_protects_phase2(self):
        contract = PHASE3_TRAINING_PROFILE["data_contract"]
        self.assertTrue(contract["actual_host_execution_required"])
        self.assertTrue(contract["active_application_screenshots_required"])
        self.assertTrue(contract["action_to_visible_control_binding_required"])
        self.assertTrue(contract["save_close_reopen_evidence_required"])
        self.assertTrue(contract["train_validation_test_project_lineage_isolation_required"])
        self.assertTrue(contract["documentation_derived_operation_procedures_are_not_positive_native_traces"])

    def test_accepts_full_run_manifest_with_verified_artifact_hashes(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = make_manifest(root)
            report = validate_operator_phase3_manifest(
                manifest, data_dir=root, max_steps=6000
            )
            self.assertEqual(report["status"], "PASS")
            self.assertEqual(report["split_counts"]["train"], 3000)
            self.assertEqual(report["native_action_count"], 15000)

    def test_rejects_missing_four_host_reference_pairing_report(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = make_manifest(root)
            manifest.pop("four_host_reference_pairing")
            manifest.pop("four_host_reference_pairing_status")
            with self.assertRaisesRegex(ValueError, "missing a passing same-reference four-host"):
                validate_operator_phase3_manifest(manifest, data_dir=root, max_steps=6000)

    def test_rejects_underfilled_same_building_mep_pair_quota(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = make_manifest(root)
            manifest["four_host_reference_pairing"]["splits"]["train"]["groups_by_family"]["coordinated_mep_building"] = 280
            with self.assertRaisesRegex(ValueError, "architecture and same-building MEP paired-group quotas"):
                validate_operator_phase3_manifest(manifest, data_dir=root, max_steps=6000)

    def test_rejects_pair_count_below_full_run_gate(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = make_manifest(root)
            manifest["four_host_reference_pairing"]["splits"]["test"]["paired_reference_group_count"] = 74
            with self.assertRaisesRegex(ValueError, "at least 75 complete four-host reference groups"):
                validate_operator_phase3_manifest(manifest, data_dir=root, max_steps=6000)

    def test_rejects_a_smaller_training_corpus_even_when_it_meets_the_builder_floor(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = make_manifest(root, train_per_host=50)
            with self.assertRaisesRegex(ValueError, "full 6,000-step data-volume gate"):
                validate_operator_phase3_manifest(
                    manifest, data_dir=root, max_steps=6000
                )

    def test_rejects_a_non_phase3_step_target(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = make_manifest(root)
            with self.assertRaisesRegex(ValueError, "requires exactly 6000"):
                validate_operator_phase3_manifest(
                    manifest, data_dir=root, max_steps=5000
                )

    def test_rejects_modified_sft_artifact(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = make_manifest(root)
            (root / "train.jsonl").write_text("tampered\\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                validate_operator_phase3_manifest(
                    manifest, data_dir=root, max_steps=6000
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
