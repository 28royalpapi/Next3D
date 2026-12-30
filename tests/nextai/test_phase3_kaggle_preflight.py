from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from training.nextai.operator_phase3.phase3_kaggle_preflight import (
    EXPECTED_SPLITS,
    PHASE2_DATASET_SLUG,
    PHASE3_DATASET_SLUG,
    REQUIRED_SOURCES,
    amatect_rights_blockers,
    dataset_uses_amatect,
    find_single_manifest,
    planning_manifest_header_blockers,
    validate_kernel_dataset_bindings,
    validate_manifest_sidecars,
)


class Phase3KagglePreflightTests(unittest.TestCase):
    def kernel_metadata(self):
        return {
            "id": "habeeblateef/nextai-phase3-native-operator-6000",
            "is_private": True,
            "enable_gpu": True,
            "machine_shape": "NvidiaTeslaT4",
            "dataset_sources": list(REQUIRED_SOURCES),
        }

    def notebook(self):
        return {
            "metadata": {
                "kaggle": {
                    "enableGpu": True,
                    "dataSources": [
                        {"sourceId": slug, "sourceType": "dataset"} for slug in REQUIRED_SOURCES
                    ],
                }
            }
        }

    def passing_planning_manifest(self):
        return {
            "schema_version": "nextai.phase3.drawing-to-native-action-plan.v2",
            "status": "PASS",
            "evidence_class": "planning_supervision",
            "full_training_coverage": True,
            "immutable": True,
            "native_execution_claimed": False,
            "split_counts": dict(EXPECTED_SPLITS),
            "source_split_sha256": {
                split: ("a" * 64 if index == 0 else "b" * 64 if index == 1 else "c" * 64)
                for index, split in enumerate(EXPECTED_SPLITS)
            },
        }

    def test_kernel_must_attach_phase2_lineage_and_phase3_planning_data(self):
        self.assertEqual(validate_kernel_dataset_bindings(self.kernel_metadata(), self.notebook()), [])

    def test_phase2_only_kernel_is_blocked_until_phase3_dataset_is_attached(self):
        metadata = self.kernel_metadata()
        metadata["dataset_sources"] = [PHASE2_DATASET_SLUG]
        notebook = self.notebook()
        notebook["metadata"]["kaggle"]["dataSources"] = [
            {"sourceId": PHASE2_DATASET_SLUG, "sourceType": "dataset"}
        ]
        blockers = validate_kernel_dataset_bindings(metadata, notebook)
        self.assertIn("KERNEL_METADATA_MUST_ATTACH_PHASE2_AND_PHASE3_PLANNING_DATASETS_IN_ORDER", blockers)
        self.assertIn("NOTEBOOK_METADATA_MUST_ATTACH_PHASE2_AND_PHASE3_PLANNING_DATASETS_IN_ORDER", blockers)
        self.assertNotIn(PHASE3_DATASET_SLUG, json.dumps(metadata))

    def test_planning_supervision_manifest_passes_without_native_execution_receipts(self):
        manifest = self.passing_planning_manifest()
        # Deliberately no native_execution_receipt_count or positive_native_training_record_count.
        self.assertEqual(planning_manifest_header_blockers(manifest), [])

    def test_manifest_refuses_native_execution_claims_and_incomplete_splits(self):
        manifest = self.passing_planning_manifest()
        manifest["native_execution_claimed"] = True
        manifest["split_counts"]["train"] = 2399
        blockers = planning_manifest_header_blockers(manifest)
        self.assertIn("PHASE3_PLANNING_DATASET_MUST_NOT_CLAIM_NATIVE_EXECUTION", blockers)
        self.assertIn("PHASE3_SPLIT_COUNTS_DO_NOT_MATCH_2400_298_298", blockers)

    def test_manifest_must_include_immutable_hashes_and_planning_evidence_class(self):
        manifest = self.passing_planning_manifest()
        manifest["immutable"] = False
        manifest["evidence_class"] = "native_execution_evidence"
        manifest["source_split_sha256"]["train"] = "not-a-hash"
        blockers = planning_manifest_header_blockers(manifest)
        self.assertIn("PHASE3_DATASET_MANIFEST_NOT_MARKED_IMMUTABLE", blockers)
        self.assertIn("PHASE3_DATASET_EVIDENCE_CLASS_MUST_BE_PLANNING_SUPERVISION", blockers)
        self.assertIn("PHASE3_DATASET_SPLIT_SHA256_INVALID_TRAIN", blockers)

    def test_attached_dataset_must_have_exactly_one_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest, blockers = find_single_manifest(root)
            self.assertIsNone(manifest)
            self.assertTrue(any("found 0" in item for item in blockers))
            (root / "dataset_manifest.json").write_text("{}", encoding="utf-8")
            manifest, blockers = find_single_manifest(root)
            self.assertEqual(manifest, root / "dataset_manifest.json")
            self.assertEqual(blockers, [])
            (root / "nested").mkdir()
            (root / "nested" / "dataset_manifest.json").write_text("{}", encoding="utf-8")
            manifest, blockers = find_single_manifest(root)
            self.assertIsNone(manifest)
            self.assertTrue(any("found 2" in item for item in blockers))

    def test_manifest_and_split_hashes_match_bytes_and_fail_closed_on_tampering(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            split_bytes = {}
            split_hashes = {}
            for split in EXPECTED_SPLITS:
                payload = json.dumps({"record_id": split}, sort_keys=True).encode("utf-8") + b"\\n"
                split_bytes[split] = payload
                (root / f"{split}.jsonl").write_bytes(payload)
                split_hashes[split] = hashlib.sha256(payload).hexdigest()

            manifest_path = root / "dataset_manifest.json"
            manifest_bytes = json.dumps(
                {"source_split_sha256": split_hashes}, sort_keys=True
            ).encode("utf-8") + b"\\n"
            manifest_path.write_bytes(manifest_bytes)
            sidecar_path = root / "dataset_manifest.sha256"
            sidecar_path.write_text(
                hashlib.sha256(manifest_bytes).hexdigest() + "\\n",
                encoding="ascii",
            )
            self.assertEqual(validate_manifest_sidecars(manifest_path), [])

            (root / "train.jsonl").write_bytes(
                split_bytes["train"] + b'{"tampered":true}\\n'
            )
            self.assertIn(
                "PHASE3_SPLIT_SHA256_MISMATCH_TRAIN",
                validate_manifest_sidecars(manifest_path),
            )

            (root / "train.jsonl").write_bytes(split_bytes["train"])
            (root / "validation.jsonl").unlink()
            self.assertIn(
                "PHASE3_SPLIT_FILE_MISSING_VALIDATION",
                validate_manifest_sidecars(manifest_path),
            )
            (root / "validation.jsonl").write_bytes(split_bytes["validation"])

            altered_manifest = json.dumps(
                {"source_split_sha256": split_hashes, "tampered": True},
                sort_keys=True,
            ).encode("utf-8") + b"\\n"
            manifest_path.write_bytes(altered_manifest)
            self.assertIn(
                "PHASE3_DATASET_MANIFEST_SHA256_MISMATCH",
                validate_manifest_sidecars(manifest_path),
            )

            sidecar_path.unlink()
            self.assertIn(
                "PHASE3_DATASET_MANIFEST_SHA256_SIDECAR_MISSING",
                validate_manifest_sidecars(manifest_path),
            )

    def test_amatect_rights_gate_only_applies_when_corpus_contains_its_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for split in EXPECTED_SPLITS:
                (root / f"{split}.jsonl").write_text('{"record_id":"ordinary-plan"}\n', encoding="utf-8")
            used, blockers, info = amatect_rights_blockers(
                root, root / "missing-registry.json", root / "missing-review.json"
            )
            self.assertFalse(used)
            self.assertEqual(blockers, [])
            self.assertFalse(info["included_in_phase3_corpus"])

            (root / "train.jsonl").write_text(
                '{"reference_group":{"id":"amatect-virginia-farmhouse-drawing-set-v001-25page-pdf"}}\n',
                encoding="utf-8",
            )
            self.assertTrue(dataset_uses_amatect(root))
            used, blockers, info = amatect_rights_blockers(
                root, root / "missing-registry.json", root / "missing-review.json"
            )
            self.assertTrue(used)
            self.assertIn("AMATECT_REFERENCE_INCLUDED_BUT_SOURCE_REGISTRY_MISSING", blockers)
            self.assertTrue(info["included_in_phase3_corpus"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
