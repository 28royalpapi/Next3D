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
    records = []
    plan_records = []
    for split, count in (("train", 200), ("validation", 40), ("test", 50)):
        for index in range(count):
            apartment_id = f"{split}-unit-{index:04d}"
            bedroom_count = index % 5 + 1 if split == "train" else 2
            signature = f"{bedroom_count}BR-{(index % 4) + 1}BA-1K-1L-{index % 3}D-{index % 5}B"
            stem = f"{split}-{index:04d}"
            paths = {
                "image_path": Path("apartment_units") / "images" / split / f"{stem}.png",
                "svg_path": Path("apartment_units") / "svg" / split / f"{stem}.svg",
                "geometry_path": Path("apartment_units") / "geometry" / split / f"{stem}.json",
            }
            hashes = {}
            for key, relative in paths.items():
                target = root / relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((f"{key}-{apartment_id}").encode())
                hash_key = {
                    "image_path": "image_sha256",
                    "svg_path": "svg_sha256",
                    "geometry_path": "geometry_sha256",
                }[key]
                hashes[hash_key] = hashlib.sha256(target.read_bytes()).hexdigest()
            if split == "train":
                plan_records.append({
                    "record_id": f"plan-{stem}",
                    "split": "train",
                    "site_id": 1,
                    "building_id": index + 1,
                    "plan_id": index + 1,
                    "apartment_count": 1,
                    "apartment_typologies": [{
                        "bedrooms": bedroom_count,
                        "typology_signature": signature,
                    }],
                    "apartment_typology_signatures": [signature],
                    "staircase_count": 1,
                    "paired_storey_group_id": f"pair-{index:04d}",
                    "paired_storey_role": "lower_storey_reference" if index % 2 == 0 else "upper_storey_reference",
                })
            records.append({
                "record_id": f"unit-{stem}",
                "split": split,
                "apartment_id": apartment_id,
                "apartment_unit_key": f"{ {'train': 1, 'validation': 2, 'test': 3}[split] }:{index + 1}:{index + 1}:{index + 100}:{apartment_id}",
                "site_id": {"train": 1, "validation": 2, "test": 3}[split],
                "building_id": index + 1,
                "plan_id": index + 1,
                "floor_id": index + 100,
                "source_revision": "fcf10091b7f8133a984cd5eb7778d48579f87673",
                "license": "CC-BY-4.0",
                "native_execution_evidence": False,
                "counts_toward_native_trace_quota": False,
                "typology_signature": signature,
                "bedrooms": bedroom_count,
                **{key: relative.as_posix() for key, relative in paths.items()},
                **hashes,
            })
    unit_manifest = {
        "schema_version": "nextai.apartment-unit-reference-pack.v1",
        "status": "PASS",
        "dataset_id": "philippds/modified-swiss-dwellings-enriched",
        "dataset_revision": "fcf10091b7f8133a984cd5eb7778d48579f87673",
        "license": "CC-BY-4.0",
        "training_apartment_unit_count": 200,
        "records": records,
    }
    canonical = json.dumps(unit_manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    unit_manifest["manifest_sha256"] = hashlib.sha256(canonical).hexdigest()
    unit_root.mkdir(parents=True, exist_ok=True)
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
        "records": plan_records,
        "selected_apartment_unit_count": 200,
        "distinct_apartment_unit_typology_count": 30,
        "apartment_unit_bedroom_count_coverage": [1, 2, 3, 4, 5],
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

    def test_official_operation_catalog_has_broad_revit_api_coverage(self):
        catalog = json.loads(
            (PHASE2 / "native_operation_reference_catalog.v1.json").read_text(encoding="utf-8")
        )
        revit_operations = [item for item in catalog["operations"] if item.get("host") == "revit"]
        revit_ids = {item["id"] for item in revit_operations}
        self.assertGreaterEqual(len(revit_operations), 25)
        self.assertTrue({
            "revit.level", "revit.grid", "revit.plan_view", "revit.door",
            "revit.window", "revit.ceiling", "revit.structural_column",
            "revit.beam", "revit.foundation", "revit.mep_fixture",
            "revit.load_family", "revit.section", "revit.dimension",
            "revit.sheet", "revit.viewport",
        }.issubset(revit_ids))
        sources = {source["id"]: source for source in catalog["sources"]}
        for operation in revit_operations:
            self.assertTrue(operation.get("native_identifier"))
            self.assertTrue(operation.get("parameters"))
            self.assertTrue(operation.get("source_ids"))
            self.assertTrue(all(source_id in sources for source_id in operation["source_ids"]))
            self.assertTrue(all(sources[source_id]["url"].startswith("https://") for source_id in operation["source_ids"]))


    def test_official_operation_catalog_has_broad_freecad_api_coverage(self):
        catalog = json.loads(
            (PHASE2 / "native_operation_reference_catalog.v1.json").read_text(encoding="utf-8")
        )
        freecad_operations = [item for item in catalog["operations"] if item.get("host") == "freecad"]
        freecad_ids = {item["id"] for item in freecad_operations}
        self.assertGreaterEqual(len(freecad_operations), 25)
        self.assertTrue({
            "freecad.sketch_geometry", "freecad.sketch_constraint", "freecad.body",
            "freecad.additive_pipe", "freecad.hole", "freecad.subtractive_loft",
            "freecad.draft_ortho_array", "freecad.draft_clone", "freecad.techdraw_page",
            "freecad.techdraw_section", "freecad.techdraw_dimension", "freecad.step_export",
        }.issubset(freecad_ids))
        sources = {source["id"]: source for source in catalog["sources"]}
        for operation in freecad_operations:
            self.assertTrue(operation.get("native_identifier"))
            self.assertTrue(operation.get("parameters"))
            self.assertTrue(operation.get("source_ids"))
            self.assertTrue(all(source_id in sources for source_id in operation["source_ids"]))
            self.assertTrue(all(sources[source_id]["url"].startswith("https://") for source_id in operation["source_ids"]))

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



    def test_7600_operation_corpus_does_not_require_separate_unit_crop_images(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            plan_pack = root / "plans"
            plan_pack.mkdir()
            make_plan_pack(plan_pack)

            # Keep the real building-level apartment graph summaries, but remove
            # the optional separately rendered unit-crop pack and its SHA pin.
            import shutil
            shutil.rmtree(plan_pack / "apartment_units")
            plan_manifest_path = plan_pack / "manifest.json"
            plan_manifest = json.loads(plan_manifest_path.read_text(encoding="utf-8"))
            for key in (
                "selected_apartment_unit_count",
                "distinct_apartment_unit_typology_count",
                "apartment_unit_bedroom_count_coverage",
                "apartment_unit_reference_manifest_sha256",
            ):
                plan_manifest.pop(key, None)
            plan_manifest_path.write_text(json.dumps(plan_manifest), encoding="utf-8")

            catalog_path = root / "catalog.json"
            make_catalog(catalog_path)
            manifest = build_dataset(
                catalog_path,
                plan_pack,
                root / "sft",
                train_allocation={"autocad": 2660, "revit": 2660, "freecad": 1140, "bimcraft": 1140},
            )
            self.assertEqual(manifest["status"], "PASS")
            self.assertEqual(manifest["training_record_count"], 7600)
            self.assertEqual(manifest["embedded_residential_apartment_instance_count"], 200)
            self.assertGreaterEqual(manifest["embedded_apartment_typology_count"], 30)
            self.assertTrue({1, 2, 3}.issubset(manifest["embedded_apartment_bedroom_count_coverage"]))
            self.assertEqual(manifest["apartment_unit_reference_pack_status"], "NOT_MATERIALIZED_OPTIONAL")
            self.assertEqual(manifest["selected_apartment_unit_count"], 0)
            self.assertIsNone(manifest["apartment_unit_reference_manifest_sha256"])

    def test_larger_apartment_bedroom_programmes_are_allowed_alongside_1_2_3_bedroom_coverage(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            pack = root / "plans"
            pack.mkdir()
            make_plan_pack(pack)
            catalog = make_catalog(root / "catalog.json")
            result = build_dataset(root / "catalog.json", pack, root / "sft")
            self.assertEqual(result["status"], "PASS")
            unit_manifest = json.loads(
                (pack / "apartment_units" / "manifest.json").read_text(encoding="utf-8")
            )
            self.assertEqual(unit_manifest["training_apartment_unit_count"], 200)
            self.assertTrue({1, 2, 3, 4, 5}.issubset(
                {
                    int(record["bedrooms"])
                    for record in unit_manifest["records"]
                    if record.get("split") == "train"
                }
            ))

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
