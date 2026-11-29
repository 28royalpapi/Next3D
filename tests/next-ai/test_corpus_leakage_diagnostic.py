from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "training/nextai"))
from diagnose_corpus_leakage import diagnose


class CorpusLeakageDiagnosticTests(unittest.TestCase):
    def test_reports_cross_split_text_and_source_identity_without_mutating_data(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            rows = {
                "train": [{
                    "record_id": "r1", "domain": "cad", "source": "source-a",
                    "split_group": "group-shared", "messages": [
                        {"role": "user", "content": "Create a 2 m beam."},
                        {"role": "assistant", "content": "Plan A."},
                    ], "images": [],
                }],
                "validation": [{
                    "record_id": "r2", "domain": "cad", "source": "source-b",
                    "split_group": "group-shared", "messages": [
                        {"role": "user", "content": "Create a 2 m beam."},
                        {"role": "assistant", "content": "Plan A."},
                    ], "images": [],
                }],
                "test": [{
                    "record_id": "r3", "domain": "bim", "source": "source-c",
                    "split_group": "test-only", "messages": [
                        {"role": "user", "content": "Create a 3 m beam."},
                        {"role": "assistant", "content": "Plan B."},
                    ], "images": [],
                }],
            }
            original = {}
            for split, values in rows.items():
                path = root / f"{split}.jsonl"
                original[split] = json.dumps(values[0], sort_keys=True)
                path.write_text(original[split] + "\n", encoding="utf-8")
            report = diagnose(root)
            self.assertEqual(report["summary"]["cross_split_exact_text_groups"], 1)
            self.assertEqual(report["summary"]["cross_split_exact_model_input_groups"], 1)
            self.assertEqual(report["summary"]["cross_split_identity_groups"], 1)
            for split in rows:
                self.assertEqual((root / f"{split}.jsonl").read_text().strip(), original[split])

    def test_same_text_with_different_image_bytes_is_not_duplicate_model_input(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "a.png").write_bytes(b"image A")
            (root / "b.png").write_bytes(b"image B")
            for split, rid, image in (("train", "r1", "a.png"), ("validation", "r2", "b.png")):
                row = {
                    "record_id": rid, "domain": "cad_visual", "source": "cad-source",
                    "messages": [
                        {"role": "user", "content": "Describe this component."},
                        {"role": "assistant", "content": "A bracket."},
                    ],
                    "images": [image],
                }
                (root / f"{split}.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
            (root / "test.jsonl").write_text(json.dumps({
                "record_id": "r3", "messages": [{"role": "user", "content": "Another."}], "images": []
            }) + "\n", encoding="utf-8")
            report = diagnose(root)
            self.assertEqual(report["summary"]["cross_split_exact_text_groups"], 1)
            self.assertEqual(report["summary"]["cross_split_exact_model_input_groups"], 0)

    def test_same_image_bytes_with_different_paths_remains_same_model_input(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "a.png").write_bytes(b"same image payload")
            (root / "b.png").write_bytes(b"same image payload")
            for split, rid, image in (("train", "r1", "a.png"), ("validation", "r2", "b.png")):
                row = {
                    "record_id": rid,
                    "messages": [
                        {"role": "user", "content": "Describe this component."},
                        {"role": "assistant", "content": "A bracket."},
                    ],
                    "images": [image],
                }
                (root / f"{split}.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
            (root / "test.jsonl").write_text(json.dumps({"record_id": "r3", "prompt": "test"}) + "\n", encoding="utf-8")
            report = diagnose(root)
            self.assertEqual(report["summary"]["cross_split_exact_model_input_groups"], 1)

    def test_different_tool_schemas_do_not_create_a_false_duplicate(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for split, rid, tool in (
                ("train", "r1", {"name": "create_box", "parameters": {"width": "mm"}}),
                ("validation", "r2", {"name": "create_wall", "parameters": {"length": "mm"}}),
            ):
                row = {
                    "record_id": rid,
                    "messages": [{"role": "user", "content": "Run a CAD action."}],
                    "tools": [tool],
                    "images": [],
                }
                (root / f"{split}.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")
            (root / "test.jsonl").write_text(
                json.dumps({"record_id": "r3", "prompt": "held-out"}) + "\n",
                encoding="utf-8",
            )
            report = diagnose(root)
            self.assertEqual(report["summary"]["cross_split_exact_model_input_groups"], 0)


if __name__ == "__main__":
    unittest.main()
