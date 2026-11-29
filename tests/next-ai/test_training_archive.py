from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "training" / "nextai" / "run_large_scale_training.py"
SPEC = importlib.util.spec_from_file_location("run_large_scale_training_archive_test", SCRIPT)
runner = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(runner)


class TrainingArchiveExtractionTests(unittest.TestCase):
    def _write_archive(self, path: Path, entries: dict[str, bytes]) -> None:
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_STORED) as archive:
            for name, payload in entries.items():
                archive.writestr(name, payload)

    def _required_entries(self) -> dict[str, bytes]:
        return {
            "train.jsonl": b'{"record_id":"t","prompt":"train","completion":"answer"}\n',
            "validation.jsonl": b'{"record_id":"v","prompt":"valid","completion":"answer"}\n',
            "test.jsonl": b'{"record_id":"x","prompt":"test","completion":"answer"}\n',
            "manifest.json": json.dumps({"test_not_used_for_training": True}).encode(),
            "corpus_audit.json": json.dumps({"status": "PASS", "train_text_tokens": 123}).encode(),
        }

    def test_extracts_nested_relative_image_assets(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive = root / "corpus.zip"
            entries = self._required_entries()
            entries["assets/cad/train/component/view_0.jpg"] = b"image-payload"
            self._write_archive(archive, entries)
            destination = runner.extract_analytic_corpus_archive(archive, root / "out")
            image = destination / "assets/cad/train/component/view_0.jpg"
            self.assertEqual(image.read_bytes(), b"image-payload")
            self.assertTrue((destination / "corpus_audit.json").is_file())

    def test_rejects_parent_directory_traversal(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive = root / "unsafe.zip"
            entries = self._required_entries()
            entries["../escape.txt"] = b"bad"
            self._write_archive(archive, entries)
            with self.assertRaisesRegex(ValueError, "Unsafe or unexpected"):
                runner.extract_analytic_corpus_archive(archive, root / "out")

    def test_rejects_nonpassing_audit(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive = root / "no-audit.zip"
            entries = self._required_entries()
            entries["corpus_audit.json"] = json.dumps({"status": "FAIL", "train_text_tokens": 123}).encode()
            self._write_archive(archive, entries)
            with self.assertRaisesRegex(ValueError, "passing Qwen-tokenizer audit"):
                runner.extract_analytic_corpus_archive(archive, root / "out")


if __name__ == "__main__":
    unittest.main()
