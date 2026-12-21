from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PHASE2 = ROOT / "training" / "nextai" / "operator_phase2"
sys.path.insert(0, str(PHASE2))

import phase2_dataset  # noqa: E402


def make_reference_pack(root: Path, train_count: int = 200) -> dict:
    records = []
    for index in range(train_count):
        relative = Path("images") / "train" / f"plan-{index:04d}.png"
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        data = b"PLAN-REFERENCE-FIXTURE-" + str(index).encode("ascii")
        path.write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        records.append({
            "sheet_id": f"plan-{index:04d}",
            "site_id": 1,
            "building_id": index + 1,
            "plan_id": index + 100,
            "split": "train",
            "image_path": relative.as_posix(),
            "image_sha256": digest,
            "source_uri": "https://huggingface.co/datasets/philippds/modified-swiss-dwellings-enriched",
            "license": "CC-BY-4.0",
            "terms_reviewed": True,
            "permission_status": "granted",
            "attribution": ["MSD", "Swiss Dwellings"],
        })
    manifest = {
        "schema_version": "nextai.architectural-reference-pack.v1",
        "status": "PASS",
        "dataset_id": "philippds/modified-swiss-dwellings-enriched",
        "dataset_revision": "fcf10091b7f8133a984cd5eb7778d48579f87673",
        "license": "CC-BY-4.0",
        "native_execution_evidence": False,
        "counts_toward_native_trace_quota": False,
        "records": records,
    }
    manifest["manifest_sha256"] = hashlib.sha256(
        json.dumps(manifest, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return manifest


class ArchitecturalReferencePackGateTests(unittest.TestCase):
    def test_optional_pack_is_not_silently_counted_when_absent(self):
        result = phase2_dataset._validate_architectural_reference_pack(None)
        self.assertEqual(result["status"], "NOT_PROVIDED")
        self.assertEqual(result["plan_hashes"], set())

    def test_accepts_200_distinct_pinned_cc_by_plan_assets(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_reference_pack(root)
            result = phase2_dataset._validate_architectural_reference_pack(root)
            self.assertEqual(result["status"], "PASS")
            self.assertEqual(result["training_plan_count"], 200)
            self.assertEqual(result["distinct_training_plan_hash_count"], 200)
            self.assertEqual(len(result["plan_hashes"]), 200)
            self.assertIs(result["native_execution_evidence"], False)

    def test_rejects_a_short_plan_pack(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_reference_pack(root, train_count=199)
            with self.assertRaisesRegex(phase2_dataset.DatasetError, "at least 200"):
                phase2_dataset._validate_architectural_reference_pack(root)

    def test_rejects_modified_plan_image_bytes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest = make_reference_pack(root)
            target = root / manifest["records"][0]["image_path"]
            target.write_bytes(b"tampered")
            with self.assertRaisesRegex(phase2_dataset.DatasetError, "hash mismatch"):
                phase2_dataset._validate_architectural_reference_pack(root)

    def test_rejects_duplicate_image_hashes_even_when_plan_ids_differ(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest = make_reference_pack(root)
            first = manifest["records"][0]
            second = manifest["records"][1]
            second_path = root / second["image_path"]
            first_path = root / first["image_path"]
            second_path.write_bytes(first_path.read_bytes())
            second["image_sha256"] = first["image_sha256"]
            manifest_without_hash = dict(manifest)
            manifest_without_hash.pop("manifest_sha256", None)
            manifest["manifest_sha256"] = hashlib.sha256(
                json.dumps(manifest_without_hash, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            ).hexdigest()
            (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(phase2_dataset.DatasetError, "Duplicate architectural reference image bytes"):
                phase2_dataset._validate_architectural_reference_pack(root)


if __name__ == "__main__":
    unittest.main()
