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


def _typology(index: int) -> dict:
    bedrooms = (index % 3) + 1
    bathrooms = (index // 3) + 1
    kitchens = 1
    living_rooms = 1
    dining_rooms = (index // 15) + 1
    balconies = index // 3
    signature = (
        f"{bedrooms}BR-{bathrooms}BA-{kitchens}K-{living_rooms}L-"
        f"{dining_rooms}D-{balconies}B"
    )
    return {
        "bedrooms": bedrooms,
        "bathrooms": bathrooms,
        "living_rooms": living_rooms,
        "kitchens": kitchens,
        "dining_rooms": dining_rooms,
        "corridors": 1,
        "storerooms": 0,
        "balconies": balconies,
        "unit_index_in_source_plan": 1,
        "typology_signature": signature,
    }


def make_pack(root: Path) -> dict:
    records = []
    split_counts = {"train": 200, "validation": 40, "test": 50}
    next_id = 1000
    train_typologies = [_typology(index) for index in range(30)]
    for split, count in split_counts.items():
        for index in range(count):
            dataset_row_id = next_id
            next_id += 1
            image_rel = Path("images") / split / f"msd-floor-{dataset_row_id}.png"
            image_path = root / image_rel
            image_path.parent.mkdir(parents=True, exist_ok=True)
            image_path.write_bytes(b"PNG-TEST-FIXTURE-" + str(dataset_row_id).encode("ascii"))
            digest = hashlib.sha256(image_path.read_bytes()).hexdigest()
            full_image_rel = Path("images") / split / f"msd-full-{dataset_row_id}.png"
            full_image_path = root / full_image_rel
            full_image_path.parent.mkdir(parents=True, exist_ok=True)
            full_image_path.write_bytes(b"PNG-FULL-PLAN-FIXTURE-" + str(dataset_row_id).encode("ascii"))
            full_digest = hashlib.sha256(full_image_path.read_bytes()).hexdigest()
            if split == "train":
                # First 60 plan rows are 30 distinct lower/upper floor pairs.
                if index < 60:
                    building_id = (index // 2) + 1
                    paired_group_id = f"pair-{building_id}"
                    paired_role = "lower_storey_reference" if index % 2 == 0 else "upper_storey_reference"
                    elevation = 0.0 if index % 2 == 0 else 3.0
                else:
                    building_id = index + 1
                    paired_group_id = None
                    paired_role = None
                    elevation = 0.0
                typology = train_typologies[index] if index < 30 else train_typologies[index % 30]
                typologies = [typology]
                signatures = [typology["typology_signature"]]
                staircase_count = 1 if index < 30 else 0
                site_id = 1
            else:
                site_id = {"validation": 2, "test": 3}[split]
                building_id = index + 1
                paired_group_id = None
                paired_role = None
                elevation = 0.0
                typologies = []
                signatures = []
                staircase_count = 0
            records.append({
                "sheet_id": f"msd-floor-{dataset_row_id}",
                "dataset_row_id": dataset_row_id,
                "site_id": site_id,
                "building_id": building_id,
                "plan_id": index + (101 if split == "train" else 501 if split == "validation" else 701),
                "split": split,
                "kind": "architectural_floor_plan_structural_mask",
                "image_path": image_rel.as_posix(),
                "image_sha256": digest,
                "image_bytes": image_path.stat().st_size,
                "image_width": 32,
                "image_height": 32,
                "full_plan_image_path": full_image_rel.as_posix(),
                "full_plan_image_sha256": full_digest,
                "full_plan_image_bytes": full_image_path.stat().st_size,
                "full_plan_image_width": 32,
                "full_plan_image_height": 32,
                "floor_elevation_m": elevation,
                "apartment_typologies": typologies,
                "apartment_typology_signatures": signatures,
                "staircase_count": staircase_count,
                "paired_storey_group_id": paired_group_id,
                "paired_storey_role": paired_role,
                "paired_storeys_are_same_duplex_unit": False,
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
                    "apartment_typologies": typologies,
                    "staircase_count": staircase_count,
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
        "unique_training_building_groups": 170,
        "unique_validation_building_groups": 40,
        "distinct_apartment_typology_count": 30,
        "minimum_required_apartment_typology_count": 30,
        "apartment_bedroom_count_coverage": [1, 2, 3],
        "staircase_reference_records": 30,
        "paired_storey_group_count": 30,
        "minimum_required_paired_storey_group_count": 30,
        "paired_storeys_are_same_duplex_unit": False,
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
    def test_validates_200_unique_plans_with_apartment_diversity_stairs_and_storey_pairs(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_pack(root)
            result = validate_reference_pack(root)
            self.assertEqual(result["status"], "PASS")
            self.assertEqual(result["training_plan_count"], 200)
            self.assertEqual(result["distinct_training_plan_hashes"], 200)
            self.assertEqual(result["training_building_groups"], 170)
            self.assertEqual(result["distinct_apartment_typology_count"], 30)
            self.assertEqual(result["apartment_bedroom_count_coverage"], [1, 2, 3])
            self.assertEqual(result["paired_storey_group_count"], 30)
            self.assertEqual(result["staircase_reference_records"], 30)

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

    def test_rejects_mismatched_or_cross_building_storey_pairs(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_pack(root)
            manifest_path = root / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            lower = next(item for item in manifest["records"] if item.get("paired_storey_role") == "lower_storey_reference")
            upper = next(
                item for item in manifest["records"]
                if item.get("paired_storey_group_id") == lower["paired_storey_group_id"]
                and item.get("paired_storey_role") == "upper_storey_reference"
            )
            upper["building_id"] += 500
            unhashed = dict(manifest)
            unhashed.pop("manifest_sha256", None)
            manifest["manifest_sha256"] = hashlib.sha256(
                json.dumps(unhashed, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            ).hexdigest()
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ReferenceCorpusError, "same source building"):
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
            self.assertTrue(all(len(row["images"]) == 2 for row in plans))
            self.assertTrue(all(all((sft / image).is_file() for image in row["images"]) for row in plans))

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
