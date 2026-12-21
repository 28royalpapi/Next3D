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

from build_native_operation_reference_dataset import (  # noqa: E402
    ALLOCATION,
    build_dataset,
)


def make_plan_pack(root: Path) -> None:
    unit_root = root / "apartment_units"
    unit_root.mkdir(parents=True)
    unit_manifest = {
        "schema_version": "nextai.apartment-unit-reference-pack.v1",
        "status": "PASS",
        "training_apartment_unit_count": 200,
        "records": [],
    }
    canonical = json.dumps(unit_manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    unit_manifest["manifest_sha256"] = hashlib.sha256(canonical).hexdigest()
    (unit_root / "manifest.json").write_text(json.dumps(unit_manifest), encoding="utf-8")
    manifest = {
        "schema_version": "nextai.architectural-reference-pack.v1",
        "status": "PASS",
        "license": "CC-BY-4.0",
        "selected_training_plan_count": 200,
        "distinct_apartment_typology_count": 30,
        "paired_storey_group_count": 30,
        "apartment_bedroom_count_coverage": [1, 2, 3],
        "staircase_reference_records": 30,
        "paired_storeys_are_same_duplex_unit": False,
        "selected_apartment_unit_count": 200,
        "distinct_apartment_unit_typology_count": 30,
        "apartment_unit_bedroom_count_coverage": [1, 2, 3],
        "apartment_unit_reference_manifest_sha256": unit_manifest["manifest_sha256"],
    }
    (root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")


def make_catalog(path: Path) -> dict:
    catalog = {
        "schema_version": "nextai.native-operation-reference-catalog.v1",
        "sources": [
            {"id": "doc-autocad", "url": "https://help.autodesk.com/autocad", "title": "AutoCAD command reference"},
            {"id": "doc-revit", "url": "https://help.autodesk.com/revit", "title": "Revit API reference"},
            {"id": "doc-freecad", "url": "https://wiki.freecad.org", "title": "FreeCAD documentation"},
            {"id": "doc-bimcraft", "url": "https://github.com/IPedrax/BIMCraft/wiki/All-Commands", "title": "BIMCraft command reference"},
        ],
        "operations": [
            {
                "id": f"{host}.test-operation",
                "host": host,
                "label": f"{host} test operation",
                "native_identifier": f"{host.upper()}_TEST",
                "source_ids": [f"doc-{host}"],
                "ui_surface": "documented native command/API",
                "parameters": [{"name": "geometry", "type": "native geometry"}],
            }
            for host in ("autocad", "revit", "freecad", "bimcraft")
        ],
    }
    path.write_text(json.dumps(catalog, indent=2), encoding="utf-8")
    return catalog


class NativeOperationReferenceDatasetTests(unittest.TestCase):
    def test_builds_exact_7600_reference_derived_records_without_native_trace_claims(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            plan_pack = root / "plans"
            plan_pack.mkdir()
            make_plan_pack(plan_pack)
            catalog_path = root / "catalog.json"
            make_catalog(catalog_path)
            output = root / "sft"
            manifest = build_dataset(
                catalog_path,
                plan_pack,
                output,
                train_allocation={"autocad": 2660, "revit": 2660, "freecad": 1140, "bimcraft": 1140},
            )
            self.assertEqual(manifest["status"], "PASS")
            self.assertEqual(manifest["training_record_count"], 7600)
            self.assertEqual(manifest["training_allocation_actual"], ALLOCATION)
            self.assertEqual(manifest["native_trace_training_records"], 0)
            self.assertEqual(manifest["reference_derived_operation_training_records"], 7600)
            self.assertIs(manifest["operation_reference_records_are_native_traces"], False)
            self.assertIs(manifest["native_host_acceptance_required_before_gpu_submission"], False)
            self.assertEqual(manifest["native_host_acceptance_status"], "DEFERRED_POST_TRAINING")
            train_rows = [json.loads(line) for line in (output / "train.jsonl").read_text().splitlines()]
            self.assertEqual(len(train_rows), 7600)
            self.assertEqual(
                {host: sum(row["application"] == host for row in train_rows) for host in ALLOCATION},
                ALLOCATION,
            )
            self.assertTrue(all(row["native_execution_evidence"] is False for row in train_rows))
            self.assertTrue(all(row["counts_toward_native_trace_quota"] is False for row in train_rows))
            self.assertEqual(
                set(manifest["footprint_shape_coverage"]),
                {"rectangular", "l_shaped", "c_shaped", "u_shaped", "t_shaped",
                 "stepped", "irregular_polygon", "asymmetric", "cut_through"},
            )

    def test_small_fixture_exercises_split_and_per_host_shape_coverage(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            plan_pack = root / "plans"
            plan_pack.mkdir()
            make_plan_pack(plan_pack)
            catalog_path = root / "catalog.json"
            make_catalog(catalog_path)
            output = root / "sft"
            manifest = build_dataset(
                catalog_path, plan_pack, output,
                train_allocation={"autocad": 70, "revit": 70, "freecad": 70, "bimcraft": 70},
            )
            self.assertEqual(manifest["training_record_count"], 280)
            self.assertEqual(manifest["validation_record_count"], 28)
            self.assertEqual(manifest["test_record_count"], 28)
            for host in ALLOCATION:
                self.assertEqual(
                    set(manifest["host_footprint_shape_coverage"][host]),
                    {"rectangular", "l_shaped", "c_shaped", "u_shaped", "t_shaped",
                     "stepped", "irregular_polygon", "asymmetric", "cut_through"},
                )


if __name__ == "__main__":
    unittest.main()
