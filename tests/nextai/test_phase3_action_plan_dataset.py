import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from validate_action_plan_dataset import SCHEMA, validate_dataset


class ActionPlanDatasetTests(unittest.TestCase):
    def test_accepts_reviewed_plan_without_claiming_execution(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            image = root / "approved.png"
            image.write_bytes(b"reference-image-fixture")
            image_hash = hashlib.sha256(image.read_bytes()).hexdigest()
            schema = {"type": "object", "properties": {"start": {"type": "array"}}}
            schema_hash = hashlib.sha256(
                json.dumps(schema, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
            ).hexdigest()
            record = {
                "schema_version": SCHEMA,
                "record_id": "plan-001",
                "evidence_class": "planning_supervision",
                "native_execution_claim": False,
                "split": "train",
                "host": "autocad",
                "reference_image": {"path": "approved.png", "sha256": image_hash},
                "interpretation": {"observations": [{"kind": "wall"}], "unknowns": [], "units": "mm"},
                "principles_applied": ["wall-continuity"],
                "host_capability_catalogue": {
                    "host": "autocad",
                    "tools": [{
                        "tool_id": "autocad.create_line",
                        "schema_version": "1.0",
                        "input_schema": schema,
                        "schema_sha256": schema_hash,
                        "purpose": "Create a native line",
                        "preconditions": [],
                        "limitations": []
                    }]
                },
                "proposed_actions": [{
                    "action_id": "a1", "tool_id": "autocad.create_line",
                    "arguments": {"start": [0, 0]}, "depends_on": [],
                    "expected_postconditions": ["native line exists"],
                    "verification_method": "inspect entity"
                }],
                "review": {"status": "approved", "reviewer": "fixture"}
            }
            for split in ("train", "validation", "test"):
                (root / f"{split}.jsonl").write_text(
                    (json.dumps(record) + "\n") if split == "train" else "",
                    encoding="utf-8"
                )
            (root / "dataset_manifest.json").write_text(json.dumps({
                "schema_version": SCHEMA,
                "evidence_class": "planning_supervision",
                "split_counts": {"train": 1, "validation": 0, "test": 0}
            }), encoding="utf-8")
            result = validate_dataset(root)
            self.assertEqual(result["status"], "PASS")
            self.assertFalse(result["native_execution_claimed"])

    def test_rejects_unreviewed_or_falsely_executed_records(self):
        # The validator's contract explicitly rejects these labels before counting
        # a record as planning supervision.
        from validate_action_plan_dataset import validate_record
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            image = root / "approved.png"
            image.write_bytes(b"x")
            record = {
                "schema_version": SCHEMA, "record_id": "bad",
                "evidence_class": "native_execution_trace",
                "native_execution_claim": True
            }
            with self.assertRaises(ValueError):
                validate_record(record, root)


if __name__ == "__main__":
    unittest.main()
