import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[2] / "training" / "nextai" / "operator_phase3"),
)

from validate_action_plan_dataset import SCHEMA, validate_dataset, validate_record
from prepare_action_plan_sft import prepare_dataset
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "training" / "nextai"))
from train_nextai import validate_operator_phase3_planning_manifest


HOSTS = ("autocad", "revit", "freecad", "bimcraft")


def schema_and_hash():
    schema = {
        "type": "object",
        "properties": {
            "start": {
                "type": "array",
                "items": {"type": "number"},
                "minItems": 2,
                "maxItems": 2,
            }
        },
        "required": ["start"],
        "additionalProperties": False,
    }
    digest = hashlib.sha256(
        json.dumps(schema, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()
    ).hexdigest()
    return schema, digest


def reviewed_record(root: Path, split: str, host: str) -> dict:
    image = root / f"{split}.png"
    if not image.exists():
        image.write_bytes(b"reference-image-fixture-" + split.encode("ascii"))
    image_hash = hashlib.sha256(image.read_bytes()).hexdigest()
    schema, schema_hash = schema_and_hash()
    tool_id = f"{host}.create_line"
    return {
        "schema_version": SCHEMA,
        "record_id": f"{split}-{host}-001",
        "evidence_class": "planning_supervision",
        "native_execution_claim": False,
        "split": split,
        "task_family": "architectural_plan_interpretation",
        "drawing_id": f"fixture-building-{split}",
        "sheet_id": "A-101",
        "discipline": "architecture",
        "level": "ground_floor",
        "host": host,
        "reference_image": {"path": f"{split}.png", "sha256": image_hash},
        "interpretation": {
            "observations": [{"kind": "wall", "confidence": 0.99}],
            "dimensions": [{"text": "6000 mm", "location": "bottom dimension string"}],
            "unknowns": [],
            "assumptions": [],
            "units": "mm",
            "confidence": 0.99,
        },
        "principles_applied": ["wall-continuity", "shared-partition-single-instance"],
        "host_capability_catalogue": {
            "host": host,
            "application": {
                "autocad": "AutoCAD",
                "revit": "Revit",
                "freecad": "FreeCAD",
                "bimcraft": "BIMCraft",
            }[host],
            "application_version": "fixture-version",
            "catalogue_version": "fixture-catalogue-v1",
            "tools": [{
                "tool_id": tool_id,
                "schema_version": "1.0",
                "input_schema": schema,
                "schema_sha256": schema_hash,
                "purpose": "Create a native line in this host",
                "units": "mm",
                "preconditions": ["active writable document"],
                "side_effects": ["creates one native line object"],
                "limitations": ["does not create a wall or room"],
                "verification_method": "inspect returned native object",
            }],
        },
        "proposed_actions": [{
            "action_id": "a1",
            "tool_id": tool_id,
            "arguments": {"start": [0, 0]},
            "depends_on": [],
            "expected_postconditions": ["native line exists"],
            "verification_method": "inspect returned native object",
        }],
        "verification_plan": ["inspect native geometry"],
        "review": {
            "status": "approved",
            "reviewer": "independent-reviewer-fixture",
            "reviewed_at": "2026-12-28T12:00:00Z",
        },
    }


class ActionPlanDatasetTests(unittest.TestCase):
    def create_valid_source_dataset(self, root: Path) -> None:
        records_by_split = {}
        for split in ("train", "validation", "test"):
            records = [reviewed_record(root, split, host) for host in HOSTS]
            records_by_split[split] = records
            (root / f"{split}.jsonl").write_text(
                "".join(json.dumps(record) + "\n" for record in records),
                encoding="utf-8",
            )
        (root / "dataset_manifest.json").write_text(
            json.dumps({
                "schema_version": SCHEMA,
                "evidence_class": "planning_supervision",
                "split_counts": {split: len(records) for split, records in records_by_split.items()},
            }),
            encoding="utf-8",
        )

    def test_accepts_reviewed_plans_for_all_hosts_and_splits_without_execution_claim(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.create_valid_source_dataset(root)
            result = validate_dataset(root)
            self.assertEqual(result["status"], "PASS")
            self.assertEqual(result["record_count"], 12)
            self.assertFalse(result["native_execution_claimed"])
            self.assertTrue(all(
                result["host_split_counts"][split][host] == 1
                for split in ("train", "validation", "test")
                for host in HOSTS
            ))

    def test_converts_reviewed_plans_to_image_conditioned_sft_rows(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp) / "source"
            output = Path(temp) / "prepared"
            root.mkdir()
            self.create_valid_source_dataset(root)
            manifest = prepare_dataset(root, output)
            self.assertEqual(manifest["status"], "PASS")
            self.assertEqual(manifest["source_evidence_class"], "planning_supervision")
            self.assertFalse(manifest["native_execution_claimed"])
            self.assertEqual(manifest["split_counts"], {"train": 4, "validation": 4, "test": 4})
            row = json.loads((output / "train.jsonl").read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(row["phase"], "operator_phase3_planning")
            self.assertEqual(row["host_scope"], ["autocad"])
            self.assertEqual(row["messages"][-1]["role"], "assistant")
            self.assertIn("proposed_actions", row["messages"][-1]["content"])
            self.assertTrue((output / row["images"][0]).is_file())
            validation = validate_operator_phase3_planning_manifest(
                manifest,
                data_dir=output,
                source_data_dir=root,
                max_steps=6000,
            )
            self.assertEqual(validation["status"], "PASS")
            self.assertEqual(validation["evidence_class"], "planning_supervision")
            self.assertFalse(validation["native_execution_claimed"])

    def test_rejects_unreviewed_or_falsely_executed_records(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            image = root / "approved.png"
            image.write_bytes(b"x")
            record = {
                "schema_version": SCHEMA,
                "record_id": "bad",
                "evidence_class": "native_execution_trace",
                "native_execution_claim": True,
            }
            with self.assertRaises(ValueError):
                validate_record(record, root)


if __name__ == "__main__":
    unittest.main()
