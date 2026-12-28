from __future__ import annotations

import base64
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "training" / "nextai" / "operator_phase3"))
sys.path.insert(0, str(ROOT / "training" / "nextai"))

import build_drawing_action_plan_dataset as action_plans
from train_nextai import validate_phase3_action_plan_manifest


# A tiny valid PNG payload is enough for path/hash/manifest tests. Production
# records use the full-resolution, hash-pinned reference images.
TINY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/l8sAAAAASUVORK5CYII="
)


def make_fake_msd_pack(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    records = []
    for split, count in (("train", 200), ("validation", 40), ("test", 50)):
        split_offset = {"train": 0, "validation": 10000, "test": 20000}[split]
        for index in range(count):
            name = f"{split}-{index:04d}.png"
            image_path = root / name
            image_path.write_bytes(TINY_PNG)
            records.append({
                "sheet_id": f"fake-{split}-{index:04d}",
                "split": split,
                "site_id": split_offset + index + 1,
                "building_id": split_offset + index + 1000,
                "plan_id": split_offset + index + 2000,
                "full_plan_image_path": name,
                "full_plan_image_sha256": action_plans.sha256_file(image_path),
                "source_coordinate_units": "not established; never convert to mm",
                "attribution": ["Pinned MSD/Swiss Dwellings attribution test fixture"],
                "interpretation_target": {
                    "interpretation_only": True,
                    "native_execution_evidence": False,
                    "source_coordinate_units": "not established",
                    "node_count": 5,
                    "room_type_counts": {"Bedroom": 2, "Kitchen": 1, "Bathroom": 1, "Living": 1},
                    "access_edge_count": 4,
                    "staircase_count": 1,
                },
            })
    manifest = {
        "schema_version": "nextai.architectural-reference-pack.v1",
        "status": "PASS",
        "dataset_id": "philippds/modified-swiss-dwellings-enriched",
        "dataset_revision": "fcf10091b7f8133a984cd5eb7778d48579f87673",
        "license": "CC-BY-4.0",
        "records": records,
    }
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return root


def make_fake_mechanical_pack(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    source_image = root / "drawing.png"
    source_image.write_bytes(TINY_PNG)
    records = []
    counts = {"train": 1342, "validation": 335, "test": 212}
    family_offsets = {"train": 0, "validation": 8, "test": 12}
    family_counts = {"train": 8, "validation": 4, "test": 5}
    for split, count in counts.items():
        for index in range(count):
            family = f"assembly-family-{family_offsets[split] + (index % family_counts[split]):02d}"
            records.append({
                "record_id": f"mechanical-{split}-{index:04d}",
                "split": split,
                "base_assembly_id": family,
                "variant_id": f"variant-{index % 20:02d}",
                "task": "interpret_mechanical_drawing",
                "unit_system": "mm",
                "template": "orthographic-plus-isometric",
                "image_path": "drawing.png",
                "image_sha256": action_plans.sha256_file(source_image),
                "license": "MIT",
                "attribution": "MIT test fixture",
                "generated_parametric_reference": True,
                "native_execution_evidence": False,
                "counts_toward_native_trace_quota": False,
            })
    manifest = {
        "schema_version": "nextai.mechanical-reference-pack.v1",
        "status": "PASS",
        "dataset_id": "Rokala/as9100d-asme-y145-vlm-dataset",
        "dataset_revision": "aae6781d732c4d53383ed7e56213f61a5184e288",
        "license": "MIT",
        "native_execution_evidence": False,
        "source_assembly_family_count": 17,
        "source_description": "Parametric drawing test fixture",
        "split_counts": counts,
        "records": records,
    }
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return root


class Phase3ActionPlanDatasetTests(unittest.TestCase):
    def test_builds_full_four_host_action_plan_data_from_approved_images_and_pinned_references(self):
        with tempfile.TemporaryDirectory() as temp:
            temp_root = Path(temp)
            msd = make_fake_msd_pack(temp_root / "msd")
            mechanical = make_fake_mechanical_pack(temp_root / "mechanical")
            output = temp_root / "action-plans"
            report = action_plans.build_action_plan_dataset(ROOT, output, msd, mechanical)

            manifest = json.loads((output / "dataset_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "PASS")
            self.assertEqual(manifest["schema_version"], action_plans.ACTION_PLAN_SCHEMA)
            self.assertEqual(manifest["approved_user_reference_sheet_ids"], ["A-201", "A-202", "E-101", "PL-DETAIL"])
            drawing_targets = manifest["approved_drawing_reading_targets"]
            self.assertEqual(
                [(item["value"], item["unit"]) for item in drawing_targets["A-201"]["dimension_schedule"]],
                [(17000, "mm"), (9000, "mm")],
            )
            self.assertEqual(
                [(item["value"], item["unit"]) for item in drawing_targets["A-202"]["dimension_schedule"]],
                [(10000, "mm"), (9000, "mm")],
            )
            self.assertEqual(
                [(item["value"], item["unit"]) for item in drawing_targets["E-101"]["dimension_schedule"]],
                [(10000, "mm"), (8000, "mm")],
            )
            self.assertEqual(
                [(item["value"], item["unit"]) for item in drawing_targets["PL-DETAIL"]["dimension_schedule"]],
                [(3000, "mm"), (3500, "mm"), (2500, "mm"), (2000, "mm")],
            )
            self.assertIn("garage roof is shown below", " ".join(drawing_targets["A-202"]["observed_relationships"]))
            self.assertIn("upper-floor footprint is distinct", " ".join(drawing_targets["A-202"]["observed_relationships"]))

            self.assertEqual(manifest["supplemental_architecture_source"]["dataset_id"], "philippds/modified-swiss-dwellings-enriched")
            self.assertEqual(manifest["supplemental_mechanical_source"]["dataset_id"], "Rokala/as9100d-asme-y145-vlm-dataset")
            self.assertEqual(manifest["mechanical_plan_counts"]["train"]["autocad"], 1342)
            self.assertEqual(manifest["mechanical_plan_counts"]["train"]["freecad"], 1342)
            self.assertEqual(manifest["mechanical_plan_counts"]["train"]["revit"], 0)
            self.assertEqual(manifest["mechanical_plan_counts"]["train"]["bimcraft"], 0)
            self.assertEqual(manifest["native_execution_records"], 0)
            self.assertEqual(manifest["native_trace_quota_contribution"], 0)
            mep_text = manifest["supplemental_mep_text_references"]
            self.assertEqual(mep_text["source_record_count"], 9)
            self.assertEqual(mep_text["license"], "CC0-1.0")
            self.assertFalse(mep_text["source_images_materialized"])
            self.assertFalse(mep_text["source_dxfs_materialized"])
            self.assertEqual(mep_text["native_execution_records"], 0)
            self.assertEqual(mep_text["native_trace_quota_contribution"], 0)
            self.assertEqual(
                mep_text["source_splits"],
                {
                    "train": {"hvac": 1, "electrical": 1, "plumbing": 1},
                    "validation": {"hvac": 1, "electrical": 1, "plumbing": 1},
                    "test": {"hvac": 1, "electrical": 1, "plumbing": 1},
                },
            )
            self.assertFalse(manifest["desktop_acceptance_required_before_training"])
            self.assertTrue(manifest["desktop_acceptance_required_before_native_operator_release"])
            self.assertEqual(manifest["mechanical_plan_counts"]["train"]["autocad"], 1342)
            self.assertEqual(manifest["mechanical_plan_counts"]["train"]["freecad"], 1342)
            self.assertEqual(manifest["mechanical_plan_counts"]["train"]["revit"], 0)
            self.assertEqual(manifest["mechanical_plan_counts"]["train"]["bimcraft"], 0)

            for split, per_host in (("train", 200), ("validation", 40), ("test", 50)):
                for host in action_plans.HOSTS:
                    self.assertGreaterEqual(manifest["quality_validation"]["drawing_plan_counts"][split][host], per_host)

            # Same user-approved 17x9 m image bytes are paired to each host,
            # while the generic plumbing detail stays a separate validation group.
            records = [
                json.loads(line)
                for line in (output / "train.jsonl").read_text(encoding="utf-8").splitlines()
                if line
            ]
            mep_text_rows = [row for row in records if row.get("record_type") == "mep_text_reference_action_plan"]
            self.assertEqual(len(mep_text_rows), 12)
            self.assertEqual({row["application"] for row in mep_text_rows}, set(action_plans.HOSTS))
            self.assertTrue(all(not row.get("images") for row in mep_text_rows))
            self.assertTrue(all(row.get("source_image_materialized") is False for row in mep_text_rows))
            self.assertTrue(all(row.get("training_evidence_class") == "proposed_native_action_plan_from_source_description" for row in mep_text_rows))
            bimcraft_mep = next(
                row for row in mep_text_rows
                if row["application"] == "bimcraft" and row["source_discipline"] == "hvac"
            )
            bimcraft_target = json.loads(bimcraft_mep["messages"][-1]["content"])
            self.assertEqual(bimcraft_target["candidate_tool_id"], "bimcraft.execute")
            self.assertEqual(bimcraft_target["discovery_tool_id"], "bimcraft.list_commands")
            self.assertIn("live_mcp_schema", bimcraft_target["candidate_tool_status"])

            a201 = [row for row in records if row.get("source_sheet_id") == "A-201"]
            self.assertEqual({row["application"] for row in a201}, set(action_plans.HOSTS))
            self.assertEqual(len({row["source_image_sha256"] for row in a201}), 1)
            self.assertEqual(len({row["images"][0] for row in a201}), 1)
            self.assertEqual(
                a201[0]["messages"][-1]["role"],
                "assistant",
            )
            plan = json.loads(a201[0]["messages"][-1]["content"])
            self.assertEqual(plan["native_builder_contract_reference"]["schema_version"], "1.0.0")
            self.assertIn("host_builder_capabilities_and_limits", plan)
            self.assertIn("multi_storey_contract_reference", plan)
            self.assertEqual(plan["execution_status"], "NOT_EXECUTED_PLAN_ONLY")

            validated = validate_phase3_action_plan_manifest(
                manifest, data_dir=output, max_steps=6000
            )
            self.assertEqual(validated["status"], "PASS")
            self.assertEqual(validated["native_execution_records"], 0)

    def test_bimcraft_and_revit_limitations_are_not_hidden(self):
        revit = next(
            item for item in action_plans.RUNTIME_TOOLS["revit"]
            if item["tool_id"] == "revit.create_mep_schematic"
        )
        self.assertIn("NOT connected", revit["purpose"])
        bimcraft = next(
            item for item in action_plans.RUNTIME_TOOLS["bimcraft"]
            if item["tool_id"] == "bimcraft.execute"
        )
        self.assertEqual(bimcraft["status"], "live_mcp_schema_and_command_required")

    def test_documented_operations_do_not_become_fabricated_callable_schemas(self):
        operation = {
            "id": "revit.pipe",
            "host": "revit",
            "label": "Create native pipe segment",
            "native_identifier": "Autodesk.Revit.DB.Plumbing.Pipe.Create",
            "parameters": [["system_type_id", "valid type"], ["start", "XYZ"], ["end", "XYZ"]],
            "source_ids": ["revit_pipe"],
        }
        rows = action_plans._operation_lesson_rows([operation], "principles")
        target = json.loads(rows[0]["messages"][-1]["content"])
        self.assertIsNone(target["runtime_binding"]["tool_id"])
        self.assertEqual(target["runtime_binding"]["binding_status"], "reference_only_adapter_gap_or_composite_operation")
        self.assertTrue(target["runtime_binding"]["static_reference_is_not_live_schema"])

    def test_plan_records_never_claim_native_execution(self):
        sample = {
            "record_id": "plan",
            "split": "train",
            "split_group": "one",
            "source_group_sha256": "a" * 64,
            "application": "autocad",
            "host_scope": ["autocad"],
            "domain": "architecture",
            "record_type": "drawing_to_native_action_plan",
            "native_execution_evidence": False,
            "native_trace_record": False,
            "counts_toward_native_trace_quota": False,
            "execution_status": "NOT_EXECUTED_PLAN_ONLY",
            "images": ["images/sample.png"],
            "messages": [{"role": "user", "content": "plan"}, {"role": "assistant", "content": "plan"}],
        }
        report = action_plans.validate_action_plan_records({"train": [sample], "validation": [], "test": []})
        self.assertEqual(report["native_execution_records"], 0)
        self.assertEqual(report["native_trace_quota_contribution"], 0)
        broken = dict(sample, native_execution_evidence=True)
        with self.assertRaises(action_plans.ActionPlanDatasetError):
            action_plans.validate_action_plan_records({"train": [broken], "validation": [], "test": []})

    def test_source_groups_cannot_cross_splits(self):
        first = {
            "record_id": "a", "split": "train", "split_group": "same",
            "source_group_sha256": "b" * 64, "application": "autocad", "host_scope": ["autocad"],
            "native_execution_evidence": False, "native_trace_record": False,
            "counts_toward_native_trace_quota": False, "execution_status": "NOT_EXECUTED_PLAN_ONLY",
            "record_type": "native_tool_capability_lesson", "images": [],
            "messages": [{"role": "user", "content": "q"}, {"role": "assistant", "content": "a"}],
        }
        second = dict(first, record_id="b", split="test")
        with self.assertRaises(action_plans.ActionPlanDatasetError):
            action_plans.validate_action_plan_records({"train": [first], "validation": [], "test": [second]})


if __name__ == "__main__":
    unittest.main()
