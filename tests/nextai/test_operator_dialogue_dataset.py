from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PHASE2_DIR = ROOT / "training" / "nextai" / "operator_phase2"
sys.path.insert(0, str(PHASE2_DIR))

from build_operator_dialogue_dataset import (  # noqa: E402
    DialogueDatasetError,
    append_dialogue_examples,
)


class OperatorDialogueDatasetTests(unittest.TestCase):
    def make_native_sft_fixture(self, root: Path) -> None:
        manifest = {
            "schema_version": "nextai.operator-phase2-dataset.v1",
            "status": "PASS",
            "training_record_count": 7600,
            "training_allocation_actual": {
                "autocad": 2660,
                "revit": 2660,
                "freecad": 1140,
                "bimcraft": 1140,
            },
            "training_evidence_class": "reference_derived_native_operation_procedure",
            "native_trace_training_records": 0,
            "native_host_acceptance_status": "DEFERRED_POST_TRAINING",
            "native_host_acceptance_actual_desktop": False,
            "native_host_acceptance_required_before_gpu_submission": False,
        }
        (root / "dataset_manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        for split in ("train", "validation", "test"):
            row = {
                "record_id": f"operation-fixture-{split}",
                "record_type": "reference_derived_native_operation_procedure",
                "split_group": f"operation-fixture-group-{split}",
                "messages": [
                    {"role": "user", "content": "Inspect the model."},
                    {"role": "assistant", "content": "I will inspect the current model."},
                ],
                "images": [],
            }
            (root / f"{split}.jsonl").write_text(json.dumps(row) + "\n", encoding="utf-8")

    def test_corpus_expands_to_host_specific_dialogue_rows_not_native_receipts(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.make_native_sft_fixture(root)
            result = append_dialogue_examples(root)
            self.assertEqual(result["status"], "PASS")
            self.assertEqual(result["dialogue_source_scenarios"], 37)
            self.assertEqual(result["dialogue_only_records_added"], {"train": 84, "validation": 32, "test": 32})
            self.assertEqual(result["native_operation_training_records"], 7600)
            self.assertEqual(result["native_execution_records_added"], 0)
            self.assertIs(result["dialogue_examples_are_native_execution_evidence"], False)
            train_rows = [
                json.loads(line)
                for line in (root / "train.jsonl").read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            dialogue_rows = [row for row in train_rows if row.get("record_type") == "operator_dialogue_only"]
            self.assertEqual(len(dialogue_rows), 84)
            self.assertTrue(all(row["native_execution_evidence"] is False for row in dialogue_rows))
            self.assertTrue(all(row["native_trace_record"] is False for row in dialogue_rows))
            self.assertTrue(all(row["messages"][0]["role"] == "system" for row in dialogue_rows))
            for host in ("autocad", "revit", "freecad", "bimcraft"):
                host_rows = [row for row in dialogue_rows if row["application"] == host]
                self.assertEqual(len(host_rows), 21)
                stages = {}
                for row in host_rows:
                    stages[row["curriculum_stage"]] = stages.get(row["curriculum_stage"], 0) + 1
                self.assertEqual(len(stages), 7)
                self.assertTrue(all(count >= 2 for count in stages.values()))

    def test_augmentation_is_idempotent_only_if_files_are_unchanged(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.make_native_sft_fixture(root)
            first = append_dialogue_examples(root)
            second = append_dialogue_examples(root)
            self.assertIs(second["already_applied"], True)
            self.assertEqual(first["combined_split_sha256"], second["combined_split_sha256"])
            with (root / "train.jsonl").open("a", encoding="utf-8") as handle:
                handle.write("{}\n")
            with self.assertRaisesRegex(DialogueDatasetError, "changed after dialogue augmentation"):
                append_dialogue_examples(root)

    def test_actual_desktop_acceptance_is_explicitly_deferred_until_after_training(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.make_native_sft_fixture(root)
            manifest_path = root / "dataset_manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertIs(manifest["native_host_acceptance_actual_desktop"], False)
            self.assertEqual(manifest["native_host_acceptance_status"], "DEFERRED_POST_TRAINING")
            self.assertIs(manifest["native_host_acceptance_required_before_gpu_submission"], False)
            result = append_dialogue_examples(root)
            self.assertEqual(result["status"], "PASS")

    def test_training_corpus_must_keep_exact_native_host_allocation(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.make_native_sft_fixture(root)
            manifest_path = root / "dataset_manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["training_allocation_actual"]["revit"] = 2659
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            with self.assertRaisesRegex(DialogueDatasetError, "allocation"):
                append_dialogue_examples(root)

    def test_mansion_intake_distinguishes_plot_area_envelope_coverage_and_gfa(self):
        corpus_path = PHASE2_DIR / "operator_dialogue_examples.v1.json"
        corpus = json.loads(corpus_path.read_text(encoding="utf-8"))
        example = next(
            item for item in corpus["examples"]
            if item["id"] == "ten-bedroom-mansion-plot-to-floorplate-and-gfa"
        )
        dialogue = "\\n".join(message[1] for message in example["messages"])
        self.assertIn("2,000 m²", dialogue)
        self.assertIn("1,320 m²", dialogue)
        self.assertIn("700 m²", dialogue)
        self.assertIn("FAR", dialogue)
        self.assertIn("does not establish total gross floor area", dialogue)
        self.assertIn("five bedrooms on each level", dialogue)

    def test_dialogue_prose_may_discuss_schemas_but_execution_receipt_fields_are_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self.make_native_sft_fixture(root)
            corpus_path = PHASE2_DIR / "operator_dialogue_examples.v1.json"
            corpus = json.loads(corpus_path.read_text(encoding="utf-8"))
            corpus["examples"][0]["native_result"] = {"object_id": "not-allowed"}
            bad_corpus = root / "bad-dialogue-corpus.json"
            bad_corpus.write_text(json.dumps(corpus), encoding="utf-8")
            with self.assertRaisesRegex(DialogueDatasetError, "cannot contain native execution evidence"):
                append_dialogue_examples(root, bad_corpus)


if __name__ == "__main__":
    unittest.main()
