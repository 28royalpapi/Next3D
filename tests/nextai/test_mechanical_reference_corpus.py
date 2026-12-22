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

from build_mechanical_reference_corpus import (  # noqa: E402
    DATASET_ID,
    DATASET_REVISION,
    LICENSE,
    _to_messages,
    append_mechanical_examples,
    validate_mechanical_pack,
)


def make_mechanical_pack(root: Path) -> dict:
    counts = {"train": 1342, "validation": 335, "test": 212}
    base_counts = {"train": 8, "validation": 4, "test": 5}
    records = []
    for split, count in counts.items():
        for index in range(count):
            assembly_id = f"{split}-assembly-{index % base_counts[split]}"
            record_id = f"{split}-record-{index:04d}"
            image_rel = Path("images") / split / f"{record_id}.png"
            image_path = root / image_rel
            image_path.parent.mkdir(parents=True, exist_ok=True)
            image_path.write_bytes(f"PNG-FAKE-{record_id}".encode())
            digest = hashlib.sha256(image_path.read_bytes()).hexdigest()
            record = {
                "record_id": record_id,
                "split": split,
                "source_row_index": index,
                "base_assembly_id": assembly_id,
                "variant_id": f"variant-{index % 13}",
                "task": "mechanical_drawing_interpretation",
                "num_turns": 2,
                "unit_system": "not specified",
                "template": "orthographic reference",
                "image_path": image_rel.as_posix(),
                "image_sha256": digest,
                "image_width": 8,
                "image_height": 8,
                "source_url": f"https://huggingface.co/datasets/{DATASET_ID}",
                "source_revision": DATASET_REVISION,
                "license": LICENSE,
                "attribution": "Test fixture",
                "generated_parametric_reference": True,
                "native_execution_evidence": False,
                "counts_toward_native_trace_quota": False,
            }
            records.append(record)
            sidecar = root / "conversations" / f"{record_id}.json"
            sidecar.parent.mkdir(parents=True, exist_ok=True)
            sidecar.write_text(json.dumps({
                "id": record_id,
                "conversations": [
                    {"from": "human", "value": "<image> Interpret this mechanical drawing."},
                    {"from": "gpt", "value": "This is an image-grounded reference interpretation."},
                ],
            }), encoding="utf-8")

    manifest = {
        "schema_version": "nextai.mechanical-reference-pack.v1",
        "status": "PASS",
        "dataset_id": DATASET_ID,
        "dataset_revision": DATASET_REVISION,
        "dataset_url": f"https://huggingface.co/datasets/{DATASET_ID}",
        "license": LICENSE,
        "source_description": "Parametrically generated mechanical drawing reference fixture.",
        "source_assembly_family_count": 17,
        "source_drawing_sheet_count": 267,
        "source_derived_crop_count": "510+",
        "native_execution_evidence": False,
        "counts_toward_native_trace_quota": False,
        "records": records,
        "split_counts": counts,
        "record_count": sum(counts.values()),
        "unique_image_hashes": sum(counts.values()),
        "unique_assembly_families": 17,
        "native_operation_records_added": 0,
        "held_out_test_split_used_for_training": False,
    }
    (root / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def make_sft(root: Path) -> Path:
    root.mkdir(parents=True)
    for split in ("train", "validation", "test"):
        row = {
            "record_id": f"operation-{split}-0",
            "split": split,
            "split_group": f"operation-{split}-0",
            "application": "autocad",
            "host_scope": ["autocad"],
            "domain": "mechanical",
            "scenario_family": "mechanical_detail_to_native_cad",
            "curriculum_stage": "mechanical_geometry_and_assemblies",
            "phase": "operator_phase2",
            "record_type": "reference_derived_native_operation_procedure",
            "native_execution_evidence": False,
            "messages": [
                {"role": "user", "content": "Read the drawing."},
                {"role": "assistant", "content": "I will inspect its dimensions."},
            ],
            "images": [],
        }
        (root / f"{split}.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
    return root


class MechanicalReferenceCorpusTests(unittest.TestCase):
    def test_builder_does_not_retain_decoded_pil_rows_for_counting(self):
        import inspect
        from build_mechanical_reference_corpus import build_mechanical_pack

        source = inspect.getsource(build_mechanical_pack)
        self.assertIn("record_count_for_split += 1", source)
        self.assertIn("manifest[\"split_counts\"][split] = record_count_for_split", source)
        self.assertNotIn("records.append((record, row))", source)

    def test_image_export_uses_lossless_png_pixels_with_fast_compression(self):
        import io
        from PIL import Image
        from build_mechanical_reference_corpus import _image_bytes

        image = Image.new("RGB", (64, 32))
        image.putpixel((17, 9), (230, 120, 45))
        encoded = _image_bytes(image)
        with Image.open(io.BytesIO(encoded)) as decoded:
            self.assertEqual(decoded.size, (64, 32))
            self.assertEqual(decoded.getpixel((17, 9)), (230, 120, 45))
            self.assertEqual(decoded.format, "PNG")

    def test_converts_source_conversation_to_image_grounded_messages(self):
        messages = _to_messages({
            "id": "m-1",
            "conversations": [
                {"from": "human", "value": "<image> Identify the views."},
                {"from": "gpt", "value": "The sheet contains front, top and side views."},
            ],
        })
        self.assertEqual(messages[0]["role"], "system")
        self.assertEqual(messages[1]["role"], "user")
        self.assertEqual(messages[1]["content"][0]["type"], "image")
        self.assertIn("Identify the views.", messages[1]["content"][1]["text"])
        self.assertEqual(messages[2]["role"], "assistant")

    def test_validates_1889_mechanical_records_and_appends_without_trace_inflation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            pack = root / "mechanical"
            pack.mkdir()
            make_mechanical_pack(pack)
            validation = validate_mechanical_pack(pack)
            self.assertEqual(validation["status"], "PASS")
            self.assertEqual(validation["record_count"], 1889)
            self.assertFalse(validation["native_execution_evidence"])

            sft = make_sft(root / "sft")
            augmented = append_mechanical_examples(pack, sft)
            self.assertEqual(augmented["status"], "PASS")
            self.assertEqual(augmented["total_mechanical_reference_examples_added"], 1889)
            self.assertEqual(augmented["mechanical_reference_examples_added"], {
                "train": 1342, "validation": 335, "test": 212,
            })
            self.assertEqual(augmented["native_operation_training_records_added"], 0)
            self.assertFalse(augmented["native_execution_evidence"])

            train_rows = [json.loads(line) for line in (sft / "train.jsonl").read_text().splitlines()]
            mechanical = [row for row in train_rows if row.get("record_type") == "mechanical_reference_interpretation_only"]
            self.assertEqual(len(mechanical), 1342)
            self.assertTrue(all(row["native_trace_record"] is False for row in mechanical))
            self.assertTrue(all(row["counts_toward_native_trace_quota"] is False for row in mechanical))
            self.assertTrue(all((sft / row["images"][0]).is_file() for row in mechanical))
            self.assertEqual(
                {row["application"] for row in mechanical},
                {"autocad", "revit", "freecad", "bimcraft"},
            )

    def test_allows_same_split_image_reuse_but_rejects_cross_split_visual_leakage(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            manifest = make_mechanical_pack(root)
            train_records = [item for item in manifest["records"] if item["split"] == "train"]
            first, second = train_records[0], train_records[1]
            second["image_path"] = first["image_path"]
            second["image_sha256"] = first["image_sha256"]
            manifest["unique_image_hashes"] -= 1
            manifest["duplicate_image_references"] = 1
            (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

            validation = validate_mechanical_pack(root)
            self.assertEqual(validation["status"], "PASS")
            self.assertEqual(validation["unique_image_hashes"], 1888)
            self.assertEqual(validation["duplicate_image_references"], 1)

            held_out = next(item for item in manifest["records"] if item["split"] == "validation")
            held_out["image_path"] = first["image_path"]
            held_out["image_sha256"] = first["image_sha256"]
            (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "across data splits"):
                validate_mechanical_pack(root)

    def test_rejects_image_hash_tampering(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_mechanical_pack(root)
            manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
            item = manifest["records"][0]
            (root / item["image_path"]).write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                validate_mechanical_pack(root)


if __name__ == "__main__":
    unittest.main()
