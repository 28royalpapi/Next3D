from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FINAL_DIR = ROOT / "training" / "nextai" / "final-operator-training"
sys.path.insert(0, str(FINAL_DIR))

from PIL import Image
import build_final_operator_curriculum as curriculum
from merge_final_operator_corpus import merge
from operator_training_gate import (
    EXPECTED_HOST_VERSIONS,
    _minimum_record_counts,
    validate_operator_training_manifest,
)


class FinalOperatorMergeTests(unittest.TestCase):
    def test_merge_admits_only_hashed_four_host_receipts_linked_to_training_records(self):
        with tempfile.TemporaryDirectory(prefix="nextai-operator-evidence-merge-") as temp:
            root = Path(temp)
            base = root / "base"
            operator = root / "operator"
            output = root / "combined"
            base.mkdir()
            evidence_dir = base / "evidence"
            evidence_dir.mkdir()
            artifact_hashes = {}
            for host in EXPECTED_HOST_VERSIONS:
                artifact = evidence_dir / f"{host}-trace.json"
                artifact.write_text(json.dumps({"native": host}), encoding="utf-8")
                artifact_hashes[host] = hashlib.sha256(artifact.read_bytes()).hexdigest()

            _, minimum_traces, minimum_saves = _minimum_record_counts(2000)

            for split in ("train", "validation", "test"):
                image_path = base / "images" / f"{split}.png"
                image_path.parent.mkdir(parents=True, exist_ok=True)
                Image.new("RGB", (32, 32), (230, 230, 230)).save(image_path)
                rows = [{
                    "record_id": f"base-{split}",
                    "split": split,
                    "source_group_sha256": f"base-source-{split}",
                    "split_group": f"base-group-{split}",
                    "images": [f"images/{split}.png"],
                    "messages": [
                        {"role": "user", "content": f"Inspect base {split}."},
                        {"role": "assistant", "content": "Done."},
                    ],
                }]
                if split == "train":
                    for host in EXPECTED_HOST_VERSIONS:
                        count = minimum_traces[host]
                        for index in range(count):
                            rows.append({
                                "record_id": f"{host}-native-record-{index:04d}",
                                "application": host,
                                "split": "train",
                                "source_group_sha256": f"{host}-native-source-{index:04d}",
                                "split_group": f"{host}-native-group-{index:04d}",
                                "images": [f"images/{split}.png"],
                                "messages": [
                                    {"role": "user", "content": f"Use a live {host} native tool."},
                                    {"role": "assistant", "content": "Native result received."},
                                ],
                            })
                (base / f"{split}.jsonl").write_text(
                    "".join(json.dumps(row) + "\n" for row in rows),
                    encoding="utf-8",
                )

            hosts = tuple(EXPECTED_HOST_VERSIONS)
            def make_receipt(host, version, kind, index):
                common = {
                    "evidence_id": f"{host}-{kind}-{index:04d}",
                    "record_id": f"{host}-native-record-{index:04d}",
                    "artifact_path": f"evidence/{host}-trace.json",
                    "artifact_sha256": artifact_hashes[host],
                    "project_id_hash": "a" * 64,
                    "application": host,
                    "application_version": version,
                    "split": "train",
                    "source_type": "native_host_capture",
                    "synthetic": False,
                }
                if kind == "workspace":
                    common.update({
                        "workspace_state_sha256": "1" * 64,
                        "live_observation": True,
                        "viewport_or_native_state_captured": True,
                    })
                elif kind == "tool_use":
                    common.update({
                        "tool_schema_sha256": "2" * 64,
                        "arguments_sha256": "3" * 64,
                        "tool_result_sha256": "4" * 64,
                        "schema_source": "installed_native_adapter" if host in {"autocad", "revit"} else "live_host",
                        "schema_validation_pass": True,
                        "tool_name": host + ".native_operation",
                    })
                elif kind == "native_execution":
                    common.update({
                        "before_state_sha256": "5" * 64,
                        "after_state_sha256": "6" * 64,
                        "tool_result_sha256": "7" * 64,
                        "native_execution_confirmed": True,
                        "execution_status": "succeeded",
                    })
                else:
                    common.update({
                        "saved_file_sha256": "8" * 64,
                        "reopened_state_sha256": "9" * 64,
                        "save_confirmed": True,
                        "close_confirmed": True,
                        "reopen_confirmed": True,
                        "state_revalidated": True,
                    })
                return common

            evidence_manifest = {
                "host_versions": {
                    host: {"version": version}
                    for host, version in EXPECTED_HOST_VERSIONS.items()
                },
                "operator_evidence_artifacts_verified": True,
                "workspace_observations_by_host": {
                    host: [
                        make_receipt(host, version, "workspace", index)
                        for index in range(minimum_traces[host])
                    ]
                    for host, version in EXPECTED_HOST_VERSIONS.items()
                },
                "tool_use_episodes_by_host": {
                    host: [
                        make_receipt(host, version, "tool_use", index)
                        for index in range(minimum_traces[host])
                    ]
                    for host, version in EXPECTED_HOST_VERSIONS.items()
                },
                "native_execution_traces_by_host": {
                    host: [
                        make_receipt(host, version, "native_execution", index)
                        for index in range(minimum_traces[host])
                    ]
                    for host, version in EXPECTED_HOST_VERSIONS.items()
                },
                "save_reopen_receipts_by_host": {
                    host: [
                        make_receipt(host, version, "save_reopen", index)
                        for index in range(minimum_saves[host])
                    ]
                    for host, version in EXPECTED_HOST_VERSIONS.items()
                },
                "host_training_weights": {
                    "autocad": 0.45, "revit": 0.40, "freecad": 0.075, "bimcraft": 0.075,
                },
                "split_integrity": {
                    "cross_split_project_leakage": 0,
                    "cross_split_skill_leakage": 0,
                    "heldout_used_for_gradient_updates": False,
                    "heldout_used_for_retrieval": False,
                },
            }
            (base / "operator_evidence_manifest.json").write_text(
                json.dumps(evidence_manifest, indent=2), encoding="utf-8"
            )
            (base / "manifest.json").write_text(json.dumps({"schema_version": 1}), encoding="utf-8")
            curriculum.build(operator, seed=350017, skip_images=False)

            receipt_out = merge(base, operator, output)
            self.assertEqual(receipt_out["status"], "PASS")
            combined = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
            self.assertTrue(combined["operator_evidence_artifacts_verified"])
            gate_receipt = validate_operator_training_manifest(combined, training_exposure_limit=2000)
            self.assertTrue(gate_receipt["record_level_artifact_hashes_verified"])
            self.assertEqual(gate_receipt["evidence_counts"]["native_execution_traces_by_host"]["autocad"], minimum_traces["autocad"])
            tagged = [
                json.loads(line)
                for line in (output / "train.jsonl").read_text(encoding="utf-8").splitlines()
                if json.loads(line).get("operator_training_evidence")
            ]
            self.assertEqual(len(tagged), sum(minimum_traces.values()))
            self.assertTrue(all(row["operator_training_evidence"]["native_execution_trace"] for row in tagged))
            self.assertEqual(
                combined["operator_training_evidence_records_by_host"]["revit"]["successful_native_execution_records"],
                minimum_traces["revit"],
            )

    def test_merge_rejects_evidence_artifact_hash_mismatch(self):
        with tempfile.TemporaryDirectory(prefix="nextai-operator-evidence-hash-") as temp:
            root = Path(temp)
            base = root / "base"
            operator = root / "operator"
            output = root / "combined"
            base.mkdir()
            (base / "evidence").mkdir()
            (base / "evidence" / "trace.json").write_text("real", encoding="utf-8")
            image = base / "tiny.png"
            Image.new("RGB", (32, 32), (220, 220, 220)).save(image)
            for split in ("train", "validation", "test"):
                rows = [{
                    "record_id": f"record-{split}",
                    "split": split,
                    "source_group_sha256": f"source-{split}",
                    "split_group": f"group-{split}",
                    "images": ["tiny.png"],
                    "messages": [
                        {"role": "user", "content": "Task"},
                        {"role": "assistant", "content": "Result"},
                    ],
                }]
                if split == "train":
                    for host in EXPECTED_HOST_VERSIONS:
                        rows.append({
                            "record_id": f"{host}-record",
                            "application": host,
                            "split": "train",
                            "source_group_sha256": f"{host}-source",
                            "split_group": f"{host}-group",
                            "images": ["tiny.png"],
                            "messages": [
                                {"role": "user", "content": f"{host} native task"},
                                {"role": "assistant", "content": "Result"},
                            ],
                        })
                (base / f"{split}.jsonl").write_text(
                    "".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8"
                )
            def bad_receipt(host):
                version = EXPECTED_HOST_VERSIONS[host]
                return {
                    "record_id": f"{host}-record",
                    "artifact_path": "evidence/trace.json",
                    "artifact_sha256": "0" * 64,
                    "application": host,
                    "application_version": version,
                    "split": "train",
                    "source_type": "native_host_capture",
                    "synthetic": False,
                }
            evidence = {
                field: {host: [bad_receipt(host)] for host in EXPECTED_HOST_VERSIONS}
                for field in (
                    "workspace_observations_by_host",
                    "tool_use_episodes_by_host",
                    "native_execution_traces_by_host",
                    "save_reopen_receipts_by_host",
                )
            }
            (base / "operator_evidence_manifest.json").write_text(json.dumps(evidence), encoding="utf-8")
            (base / "manifest.json").write_text(json.dumps({"schema_version": 1}), encoding="utf-8")
            curriculum.build(operator, seed=350017, skip_images=False)
            with self.assertRaisesRegex(ValueError, "artifact hash mismatch"):
                merge(base, operator, output)

    def test_merge_preserves_base_trace_provenance_and_adds_disjoint_operator_rows(self):
        with tempfile.TemporaryDirectory(prefix="nextai-final-operator-merge-") as temp:
            root = Path(temp)
            base = root / "base"
            operator = root / "operator"
            output = root / "combined"
            base.mkdir()
            for split in ("train", "validation", "test"):
                image_path = base / "images" / f"{split}.png"
                image_path.parent.mkdir(parents=True, exist_ok=True)
                Image.new("RGB", (32, 32), (230, 230, 230)).save(image_path)
                row = {
                    "record_id": f"base-{split}",
                    "split": split,
                    "source_group_sha256": f"base-source-{split}",
                    "split_group": f"base-group-{split}",
                    "images": [f"images/{split}.png"],
                    "messages": [
                        {"role": "user", "content": f"Inspect base {split}."},
                        {"role": "assistant", "content": "Done."},
                    ],
                }
                (base / f"{split}.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
            base_manifest = {
                "schema_version": 1,
                "native_execution_trace_records": {
                    "nextcad": {"train": 5, "validation": 1, "test": 1},
                    "nextbim": {"train": 4, "validation": 1, "test": 1},
                },
                "native_execution_traces_retained_outside_public_sampling_caps": True,
            }
            (base / "manifest.json").write_text(json.dumps(base_manifest), encoding="utf-8")
            curriculum.build(operator, seed=350017, skip_images=False)

            receipt = merge(base, operator, output)
            self.assertEqual(receipt["status"], "PASS")
            self.assertEqual(receipt["final_operator_records"], 832)
            self.assertEqual(receipt["operator_records_by_split"], {
                "train": 576, "validation": 128, "test": 128
            })
            self.assertEqual(receipt["combined_records"], 835)
            manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
            self.assertTrue(manifest["native_execution_traces_retained_outside_public_sampling_caps"])
            self.assertEqual(manifest["native_execution_trace_records"], base_manifest["native_execution_trace_records"])
            self.assertTrue(manifest["final_operator_additions_are_l0_only"])
            self.assertFalse(manifest["four_host_operator_training_claimed_as_native_execution"])
            train_rows = [
                json.loads(line)
                for line in (output / "train.jsonl").read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual(len(train_rows), 577)
            self.assertTrue(Path(train_rows[0]["images"][0]).is_absolute())
            self.assertTrue(Path(train_rows[-1]["images"][0]).is_absolute())


if __name__ == "__main__":
    unittest.main()
