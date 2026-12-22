from __future__ import annotations

import hashlib
import json
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PHASE2 = ROOT / "training" / "nextai" / "operator_phase2"
sys.path.insert(0, str(PHASE2))

from build_cadsy_mechanical_drawing_corpus import (  # noqa: E402
    ANNOTATION_TYPES, HOSTS, OUTPUT_SCHEMA, SPLITS, CadsyDrawingError, _inspect_labels,
    _split_part_ids, append_cadsy_drawing_examples, validate_cadsy_drawing_pack,
)


def tiny_png(width=1200, height=850):
    def chunk(kind, data):
        raw = kind + data
        return struct.pack(">I", len(data)) + raw + struct.pack(">I", zlib.crc32(raw) & 0xffffffff)
    rows = b"".join(b"\x00" + b"\xff\xff\xff" * width for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows))
        + chunk(b"IEND", b"")
    )


class CadsyMechanicalDrawingTests(unittest.TestCase):
    def make_pack(self, root: Path):
        drawing_png = tiny_png()
        annotations = [
            {"type": "dimension", "view": "front", "text": "25", "box": [0.1, 0.1, 0.2, 0.2]},
            {"type": "callout", "view": "plan", "text": "⌀3 THRU", "box": [0.2, 0.2, 0.3, 0.3]},
            {"type": "feature_control_frame", "view": "plan", "text": "cylindricity|0.05", "box": [0.3, 0.3, 0.4, 0.4]},
            {"type": "datum_definition", "view": "front", "text": "A", "box": [0.4, 0.4, 0.5, 0.5]},
            {"type": "projection_third_angle", "view": "sheet", "text": "Projection", "box": [0.5, 0.5, 0.6, 0.6]},
        ]
        parts, records = [], []
        split_by_part = {}
        ordered = [f"part_{index:04d}" for index in range(1, 66)]
        # Preserve the builder's deterministic 52/6/7 family-level split.
        split_lists = {"train": ordered[:52], "validation": ordered[52:58], "test": ordered[58:]}
        for split, part_ids in split_lists.items():
            for part_id in part_ids:
                split_by_part[part_id] = split
                model_path = root / "models" / split / f"{part_id}.step"
                model_path.parent.mkdir(parents=True, exist_ok=True)
                model_path.write_text("ISO-10303-21; TEST STEP MODEL " + part_id, encoding="ascii")
                parts.append({
                    "part_id": part_id, "source_row": len(parts), "uuid": f"uuid-{part_id}",
                    "split": split, "model_path": f"models/{split}/{part_id}.step",
                    "model_sha256": hashlib.sha256(model_path.read_bytes()).hexdigest(),
                    "source_model_dataset_id": "ADSKAILab/Zero-To-CAD-100K",
                    "source_model_dataset_url": "https://huggingface.co/datasets/ADSKAILab/Zero-To-CAD-100K",
                })
                for profile in ("asme", "iso"):
                    stem = f"{part_id}_{profile}"
                    image_rel = f"drawings/{split}/{stem}.png"
                    labels_rel = f"labels/{split}/{stem}.json"
                    image_path = root / image_rel
                    labels_path = root / labels_rel
                    image_path.parent.mkdir(parents=True, exist_ok=True)
                    labels_path.parent.mkdir(parents=True, exist_ok=True)
                    image_path.write_bytes(drawing_png + bytes([len(records) % 251]))
                    labels_path.write_text(json.dumps({"annotations": annotations}), encoding="utf-8")
                    image_sha = hashlib.sha256(image_path.read_bytes()).hexdigest()
                    labels_sha = hashlib.sha256(labels_path.read_bytes()).hexdigest()
                    model_sha = hashlib.sha256(model_path.read_bytes()).hexdigest()
                    records.append({
                        "record_id": f"cadsy-{part_id}-{profile}", "part_id": part_id,
                        "source_row": len(parts), "uuid": f"uuid-{part_id}", "split": split,
                        "profile": profile, "drawing_path": image_rel, "drawing_sha256": image_sha,
                        "labels_path": labels_rel, "labels_sha256": labels_sha,
                        "paired_step_path": f"models/{split}/{part_id}.step",
                        "paired_step_sha256": model_sha, "image_width": 1200, "image_height": 850,
                        "annotation_count": len(annotations),
                        "annotation_type_counts": {x["type"]: 1 for x in annotations},
                        "annotations": annotations,
                        "source_url": "https://huggingface.co/datasets/cadsy/cad-technical-drawings",
                        "source_revision": "01a38048c5eaf09b777d7929df8e3c8a03e36965",
                        "license": "Apache-2.0",
                        "attribution": "Cadsy CAD Technical Drawings; generated from Autodesk Research Zero-to-CAD-100K part models.",
                        "generated_parametric_reference": True, "native_execution_evidence": False,
                        "counts_toward_native_trace_quota": False,
                        "counts_toward_7600_operation_reference_quota": False,
                    })
        manifest = {
            "schema_version": OUTPUT_SCHEMA, "status": "PASS",
            "dataset_id": "cadsy/cad-technical-drawings",
            "dataset_revision": "01a38048c5eaf09b777d7929df8e3c8a03e36965",
            "dataset_url": "https://huggingface.co/datasets/cadsy/cad-technical-drawings",
            "source_model_dataset_id": "ADSKAILab/Zero-To-CAD-100K",
            "source_model_dataset_url": "https://huggingface.co/datasets/ADSKAILab/Zero-To-CAD-100K",
            "license": "Apache-2.0", "part_count": 65, "record_count": 130,
            "part_split_counts": {"train": 52, "validation": 6, "test": 7},
            "drawing_split_counts": {"train": 104, "validation": 12, "test": 14},
            "profile_counts": {"asme": 65, "iso": 65},
            "annotation_type_totals": {"dimension": 130, "callout": 130, "feature_control_frame": 130, "datum_definition": 130, "projection_third_angle": 130},
            "unique_drawing_hashes": 130, "unique_step_hashes": 65,
            "split_group_isolation": True,
            "source_output_note": "Synthetic controlled ASME/ISO profiles for technical drawing literacy; not certified manufacturing drawings.",
            "native_execution_evidence": False, "counts_toward_native_trace_quota": False,
            "counts_toward_7600_operation_reference_quota": False,
            "parts": parts, "records": records,
        }
        canonical = json.dumps(manifest, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
        manifest["manifest_sha256"] = hashlib.sha256(canonical).hexdigest()
        (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    def test_split_groups_keep_both_profiles_with_each_part(self):
        rows = [{"part_id": f"part_{index:04d}"} for index in range(1, 66)]
        splits = _split_part_ids(rows)
        self.assertEqual({key: len(value) for key, value in splits.items()}, {
            "train": 52, "validation": 6, "test": 7
        })
        self.assertEqual(set.union(*splits.values()), {row["part_id"] for row in rows})
        self.assertEqual(set.intersection(*splits.values()), set())

    def test_annotation_types_cover_all_65_part_asme_iso_label_files(self):
        expected = {
            "label",
            "dimension",
            "callout",
            "feature_control_frame",
            "datum_definition",
            "title_block_value",
            "title_block_label",
            "projection_first_angle",
            "projection_third_angle",
            "view_heading",
            "view_reference",
        }
        self.assertTrue(expected.issubset(ANNOTATION_TYPES))
        self.assertNotIn("projection_second_angle", ANNOTATION_TYPES)

    def test_detail_view_heading_and_reference_annotations_are_retained(self):
        with tempfile.TemporaryDirectory() as temporary:
            labels = Path(temporary) / "part_0023_asme.json"
            labels.write_text(json.dumps({"annotations": [
                {"type": "view_heading", "view": "detail_a", "text": "A (6:1)",
                 "box": [0.80, 0.30, 0.90, 0.34]},
                {"type": "view_reference", "view": "front", "text": "A",
                 "box": [0.31, 0.61, 0.33, 0.63]},
            ]}), encoding="utf-8")
            counts, annotations = _inspect_labels(labels)
            self.assertEqual(counts, {"view_heading": 1, "view_reference": 1})
            self.assertEqual(annotations[0]["text"], "A (6:1)")
            self.assertEqual(annotations[1]["view"], "front")

            labels.write_text(json.dumps({"annotations": [
                {"type": "invented_annotation", "view": "sheet", "text": "unknown",
                 "box": [0.1, 0.1, 0.2, 0.2]},
            ]}), encoding="utf-8")
            with self.assertRaisesRegex(CadsyDrawingError, "Unexpected annotation type"):
                _inspect_labels(labels)

    def test_pack_validates_and_adds_520_host_specific_interpretation_rows(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.make_pack(root)
            validation = validate_cadsy_drawing_pack(root)
            self.assertEqual(validation["status"], "PASS")
            self.assertEqual(validation["drawing_count"], 130)
            self.assertEqual(validation["part_count"], 65)
            self.assertTrue(ANNOTATION_TYPES.issuperset({"dimension", "feature_control_frame", "datum_definition"}))

            sft = root / "sft"
            sft.mkdir()
            for split in SPLITS:
                (sft / f"{split}.jsonl").write_text(
                    json.dumps({"record_id": f"base-{split}", "messages": [
                        {"role": "user", "content": "base"},
                        {"role": "assistant", "content": "base"},
                    ]}) + "\n",
                    encoding="utf-8",
                )
            result = append_cadsy_drawing_examples(root, sft)
            self.assertEqual(result["status"], "PASS")
            self.assertEqual(result["source_drawing_count"], 130)
            self.assertEqual(result["paired_step_model_count"], 65)
            self.assertEqual(result["total_records_added"], 520)
            self.assertEqual(result["drawing_records_added"], {
                "train": 416, "validation": 48, "test": 56
            })
            train_rows = [
                json.loads(line)
                for line in (sft / "train.jsonl").read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            cadsy_rows = [row for row in train_rows if row.get("record_type") == "cadsy_mechanical_drawing_interpretation_only"]
            self.assertEqual(len(cadsy_rows), 416)
            self.assertEqual({row["application"] for row in cadsy_rows}, set(HOSTS))
            self.assertTrue(all(row["native_execution_evidence"] is False for row in cadsy_rows))
            self.assertTrue(all(row["counts_toward_7600_operation_reference_quota"] is False for row in cadsy_rows))


if __name__ == "__main__":
    unittest.main()
