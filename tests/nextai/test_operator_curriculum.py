from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TRAINING = ROOT / "training" / "nextai"
if str(TRAINING) not in sys.path:
    sys.path.insert(0, str(TRAINING))

from build_operator_curriculum import HOSTS, VERSION, build
from audit_nextai_corpus import audit_corpus
from train_nextai import IndexedJSONL, validate_training_splits


class TinyTokenizer:
    name_or_path = "test-tokenizer"

    def encode(self, text, add_special_tokens=False):
        return str(text).split()


class OperatorCurriculumTests(unittest.TestCase):
    def test_image_grounded_operator_corpus_is_clean_and_balanced(self):
        with tempfile.TemporaryDirectory(prefix="nextai-operator-curriculum-") as temporary:
            root = Path(temporary)
            manifest = build(root, per_topic=18, seed=350017)

            self.assertEqual(manifest["curriculum_version"], VERSION)
            self.assertEqual(manifest["records"], {
                "train": 13 * 14,
                "validation": 13 * 2,
                "test": 13 * 2,
            })
            self.assertGreater(manifest["images"], manifest["records"]["train"])
            for split in ("train", "validation", "test"):
                self.assertEqual(set(manifest["host_counts"][split]), set(HOSTS))
                self.assertTrue(all(value > 0 for value in manifest["host_counts"][split].values()))

            integrity = audit_corpus(root, TinyTokenizer(), require_test=True)
            self.assertEqual(integrity["status"], "PASS")
            self.assertEqual(integrity["cross_split_identity_leakage"], 0)
            self.assertEqual(integrity["cross_split_exact_model_input_leakage"], 0)
            self.assertEqual(integrity["missing_image_file_count"], 0)

            training_integrity = validate_training_splits(
                IndexedJSONL(root / "train.jsonl"),
                IndexedJSONL(root / "validation.jsonl"),
                IndexedJSONL(root / "test.jsonl"),
            )
            self.assertEqual(training_integrity["status"], "PASS")
            self.assertFalse(training_integrity["test_split_used_for_gradient_updates"])

            # Ensure the user-requested two-apartment intake example explicitly
            # asks bungalow vs upper floors instead of guessing from unit count.
            with (root / "train.jsonl").open(encoding="utf-8") as handle:
                rows = [__import__("json").loads(line) for line in handle if line.strip()]
            examples = [row for row in rows if row["topic"] == "bungalow_gate"]
            self.assertTrue(examples)
            for row in examples:
                target = __import__("json").loads(row["messages"][-1]["content"])
                clarification = target["brief_updates"]["required_clarification"].lower()
                self.assertIn("bungalow", clarification)
                self.assertIn("upper floors", clarification)


if __name__ == "__main__":
    unittest.main()
