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

from build_architectural_reference_corpus import (  # noqa: E402
    DATASET_ID,
    DATASET_LICENSE,
    DATASET_REVISION,
    ReferenceCorpusError,
    append_reference_examples,
    validate_reference_pack,
)


def make_pack(root: Path) -> dict:
    records = []
    split_counts = {"train": 200, "validation": 40, "test": 50}
    next_id = 1000
    for split, count in split_counts.items():
        for index in range(count):
            dataset_row_id = next_id
            next_id += 1
            image_rel = Path("images") / split / f"msd-floor-{dataset_row_id}.png"
            image_path = root / image_rel
            image_path.parent.mkdir(parents=True, exist_ok=True)
            # Distinct test bytes per source row; production packs use decoded 512x512 dataset images.
            image_path.write_bytes(b"PNG-TEST-FIXTURE-" + str(dataset_row_id).encode("ascii"))
            digest = hashlib.sha256(image_path.read_bytes()).hexdigest()
            site_id = {"train": 1, "validation": 2, "test": 3}[split]
            building_id = index + 1
            plan_id = index + 101
            records.append({
                "sheet_id": f"msd-floor-{dataset_row_id}",
                "dataset_row_id": dataset_row_id,
                "site_id": site_id,
                "building_id": building_id,
                "plan_id": plan_id,
                "split": split,
                "kind": "architectural_floor_plan_structural_mask",
                "image_path": image_rel.as_posix(),
                "image_sha256": digest,
                "image_bytes": image_path.stat().st_size,
                "image_width": 32,
                "image_height": 32,
                "source_uri": "https://huggingface.co/datasets/philippds/modified-swiss-dwellings-enriched",
                "dataset_card_uri": "https://huggingface.co/datasets/philippds/modified-swiss-dwellings-enriched/blob/main/README.md",
                "source_revision": DATASET_REVISION,
                "license": DATASET_LICENSE,
                "terms_reviewed": True,
                "permission_status": "granted",
                "attribution": ["MSD", "Swiss Dwellings"],
                "interpretation_target": {
                    "interpretation_only": True,
                    "native_execution_evidence": False,
                    "node_count": 4,
                    "room_type_counts": {"Bedroom": 2, "Kitchen": 1, "Corridor": 1},
                    "source_coordinate_units": "not established",
                    "access_edge_type_counts": {"door": 3},
                },
            })
    manifest = {
        "schema_version": "nextai.architectural-reference-pack.v1",
        "status": "PASS",
        "dataset_id": DATASET_ID,
        "dataset_revision": DATASET_REVISION,
        "dataset_url": "https://huggingface.co/datasets/philippds/modified-swiss-dwellings-enriched",
        "dataset_card_url": "https://huggingface.co/datasets/philippds/modified-swiss-dwellings-enriched/blob/main/README.md",
        "license": DATASET_LICENSE,
        "license_review": "test fixture",
        "attribution": ["MSD", "Swiss Dwellings"],
        "plan_scope": "test fixture",
        "selected_training_plan_count": 200,
        "selected_validation_plan_count": 40,
        "selected_held_out_plan_count": 50,
        "unique_training_building_groups": 200,
        "unique_validation_building_groups": 40,
        "records": records,
        "native_execution_evidence": False,
        "counts_toward_native_trace_quota": False,
        "training_image_hashes_unique": 200,
        "training_plan_ids_unique": 200,
        "total_records": 290,
        "manifest_sha256_basis": "canonical JSON excluding manifest_sha256",
    }
    canonical = json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    manifest["manifest_sha256"] = hashlib.sha256(canonical).hexdigest()
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def make_sft_dir(root: Path) -> Path:
    root.mkdir(parents=True)
    for split in ("train", "validation", "test"):
        row = {
            "record_id": f"native-{split}-0001",
            "split_group": f"native-lineage-{split}-0001",
            "source_group_sha256": hashlib.sha256(f"native-{split}".encode()).hexdigest(),
            "application": "autocad",
            "host_scope": ["autocad"],
            "domain": "architecture",
            "scenario_family": "floor_plan_create",
            "curriculum_stage": "architectural_reasoning_and_native_building",
            "phase": "operator_phase2",
            "messages": [
                {"role": "user", "content": "Create the approved architectural plan."},
                {"role": "assistant", "content": "I will inspect the live host and prepare native operations."},
            ],
            "images": [],
        }
        (root / f"{split}.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
    return root


class ArchitecturalReferenceCorpusTests(unittest.TestCase):
    def test_validates_200_unique_cc_by_plan_images_and_source_building_groups(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_pack(root)
            result = validate_reference_pack(root)
            self.assertEqual(result["status"], "PASS")
            self.assertEqual(result["training_plan_count"], 200)
            self.assertEqual(result["distinct_training_plan_hashes"], 200)
            self.assertEqual(result["training_building_groups"], 200)

    def test_rejects_modified_image_bytes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_pack(root)
            manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
            first = next(item for item in manifest["records"] if item["split"] == "train")
            (root / first["image_path"]).write_bytes(b"modified")
            with self.assertRaisesRegex(ReferenceCorpusError, "hash mismatch"):
                validate_reference_pack(root)

    def test_rejects_license_tampering_and_manifest_hash_changes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_pack(root)
            path = root / "manifest.json"
            manifest = json.loads(path.read_text(encoding="utf-8"))
            manifest["license"] = "unknown"
            path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ReferenceCorpusError, "licence"):
                validate_reference_pack(root)

    def test_appends_plan_reading_examples_without_native_trace_inflation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            pack = root / "pack"
            pack.mkdir()
            make_pack(pack)
            sft = make_sft_dir(root / "sft")
            result = append_reference_examples(pack, sft)
            self.assertEqual(result["status"], "PASS")
            self.assertEqual(result["architectural_reference_examples_added"], {
                "train": 200, "validation": 40, "test": 50,
            })
            self.assertEqual(result["native_operation_training_records_added"], 0)
            self.assertIs(result["native_execution_evidence"], False)
            rows = [
                json.loads(line)
                for line in (sft / "train.jsonl").read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            plans = [row for row in rows if row.get("record_type") == "architectural_reference_interpretation_only"]
            self.assertEqual(len(plans), 200)
            self.assertTrue(all(row["native_trace_record"] is False for row in plans))
            self.assertEqual(
                {row["application"] for row in plans},
                {"autocad", "revit", "freecad", "bimcraft"},
            )
            self.assertTrue(all((sft / row["images"][0]).is_file() for row in plans))

    def test_reference_augmentation_is_idempotent_and_detects_mutation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            pack = root / "pack"
            pack.mkdir()
            make_pack(pack)
            sft = make_sft_dir(root / "sft")
            first = append_reference_examples(pack, sft)
            second = append_reference_examples(pack, sft)
            self.assertTrue(second["already_applied"])
            self.assertEqual(first["combined_split_sha256"], second["combined_split_sha256"])
            with (sft / "train.jsonl").open("a", encoding="utf-8") as handle:
                handle.write("{}\n")
            with self.assertRaisesRegex(ReferenceCorpusError, "changed after reference augmentation"):
                append_reference_examples(pack, sft)


    def test_rejects_manifest_hash_tampering(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_pack(root)
            manifest_path = root / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["plan_scope"] = "tampered scope metadata"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ReferenceCorpusError, "manifest SHA-256 mismatch"):
                validate_reference_pack(root)


if __name__ == "__main__":
    unittest.main()
