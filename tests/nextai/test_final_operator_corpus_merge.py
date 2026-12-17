from __future__ import annotations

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


class FinalOperatorMergeTests(unittest.TestCase):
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
