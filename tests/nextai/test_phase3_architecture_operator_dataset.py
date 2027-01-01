from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
PHASE3_DIR = ROOT / "training" / "nextai" / "operator_phase3"
sys.path.insert(0, str(PHASE3_DIR))
sys.path.insert(0, str(ROOT / "tests" / "nextai"))

import architecture_operator_dataset as architecture
from test_phase3_action_plan_dataset import reviewed_record
from prepare_action_plan_sft import build_completion


def geometry_fixture():
    source = {"sheet_id": "A-101", "region": "full sheet"}
    return {
        "schema_version": "nextai.phase3.architectural-geometry.v1",
        "coordinate_reference": {
            "coordinate_space": "image_pixels", "units": "px", "origin": "top_left",
            "scale_status": "unknown", "model_units_per_pixel": None, "confidence": 0.99,
        },
        "walls": [{
            "id": "w-exterior-1", "classification": "external_perimeter",
            "polyline": [[10, 10], [100, 10], [100, 80]],
            "thickness": {"status": "unknown", "value": None, "units": None},
            "evidence_status": "directly_observed", "source_location": source, "confidence": 0.98,
        }],
        "spaces": [{
            "id": "room-1", "room_type": "living_room", "label": "Living",
            "polygon": [[20, 20], [80, 20], [80, 60], [20, 60]],
            "area": {"status": "unknown", "value": None, "units": None},
            "adjacent_space_ids": [], "evidence_status": "directly_observed",
            "source_location": source, "confidence": 0.97,
        }],
        "openings": [{
            "id": "door-1", "kind": "door", "host_wall_id": "w-exterior-1", "position": [50, 10],
            "width": {"status": "unknown", "value": None, "units": None},
            "connects_space_ids": ["room-1"], "evidence_status": "directly_observed",
            "source_location": source, "confidence": 0.91,
        }],
        "staircases": [],
        "dimensions": [{"status": "visible", "text": "6000 mm", "source_location": source, "confidence": 0.99}],
        "circulation_graph": {"nodes": ["room-1"], "edges": []},
        "unknowns": ["Scale not established from the supplied sheet."],
    }


def add_architecture_fields(record, root, split):
    record["architectural_geometry"] = geometry_fixture()
    original = root / f"original-source-{split}.png"
    if not original.exists():
        original.write_bytes((b"reviewed-source-fixture-" + split.encode("ascii")) * 4)
    record["source_rights"] = {
        "source_id": "test-source", "permission_status": "approved_for_training",
        "commercial_training_allowed": True, "license_spdx": "CC0-1.0",
        "license_evidence_url": "https://example.org/license",
        "source_project_id": f"test-project-{split}", "source_version": "test-revision-1",
        "source_file_path": original.name,
        "source_file_sha256": hashlib.sha256(original.read_bytes()).hexdigest(),
        "attribution": "Test fixture; not a real drawing.", "reviewer": "independent-test-reviewer",
        "reviewed_at": "2027-01-01T00:00:00Z",
    }
    return record


class ArchitectureGeometryTests(unittest.TestCase):
    def test_valid_geometry_counts_walls_rooms_openings_and_dimensions(self):
        result = architecture.validate_architectural_geometry(geometry_fixture(), "geometry-fixture")
        self.assertEqual(result, {
            "wall_count": 1, "space_count": 1, "opening_count": 1,
            "staircase_count": 0, "dimension_count": 1,
        })

    def test_wall_cannot_be_marked_load_bearing_from_appearance(self):
        geometry = geometry_fixture()
        geometry["walls"][0]["load_bearing"] = True
        with self.assertRaisesRegex(ValueError, "must not assert structural load-bearing"):
            architecture.validate_architectural_geometry(geometry, "load-bearing-fixture")

    def test_unknown_scale_cannot_contain_invented_conversion_factor(self):
        geometry = geometry_fixture()
        geometry["coordinate_reference"]["model_units_per_pixel"] = 2.0
        with self.assertRaisesRegex(ValueError, "unknown scale cannot contain"):
            architecture.validate_architectural_geometry(geometry, "scale-fixture")

    def test_opening_must_reference_an_identified_host_wall(self):
        geometry = geometry_fixture()
        geometry["openings"][0]["host_wall_id"] = "missing-wall"
        with self.assertRaisesRegex(ValueError, "identified host wall"):
            architecture.validate_architectural_geometry(geometry, "opening-fixture")

    def test_room_boundary_requires_closed_polygon_shape(self):
        geometry = geometry_fixture()
        geometry["spaces"][0]["polygon"] = [[0, 0], [1, 1]]
        with self.assertRaisesRegex(ValueError, "at least 3 points"):
            architecture.validate_architectural_geometry(geometry, "room-fixture")

    def test_architecture_prompt_teaches_reference_reconstruction_without_other_disciplines(self):
        from prepare_action_plan_sft import build_prompt
        temp = Path(tempfile.mkdtemp())
        record = add_architecture_fields(reviewed_record(temp, "train", "autocad"), temp, "train")
        record["task_family"] = "architectural_plan_interpretation"
        record["host_capability_catalogue"] = {"tools": [], "catalogue_complete": True, "coverage_scope": ["architectural_plan_interpretation"]}
        record["interpretation"] = {"observations": [], "dimensions": [], "unknowns": []}
        record["reference_group"] = {"id":"building-1","family":"architectural_building","source_bundle_sha256":"a"*64,"requirements_sha256":"b"*64}
        record["reference_images"] = [{"drawing_id":"d1","sheet_id":"A-101","sheet_type":"floor_plan","discipline":"architecture","level":"ground","source_type":"approved_reference_drawing"}]
        record["confirmed_requirements"] = {"brief":"three-bedroom bungalow"}
        record["principles_applied"] = ["preserve source geometry"]
        prompt = build_prompt(record)
        self.assertIn("external walls", prompt)
        self.assertIn("internal partitions", prompt)
        self.assertIn("room polygons", prompt)
        self.assertIn("stair flights", prompt)
        self.assertIn("Do not silently redesign", prompt)
        self.assertNotIn("mep_drawing_json", prompt)
        self.assertNotIn("structural calculation", prompt.lower())

    def test_sft_completion_preserves_architectural_semantic_geometry(self):
        temp = Path(tempfile.mkdtemp())
        record = add_architecture_fields(reviewed_record(temp, "train", "autocad"), temp, "train")
        payload = json.loads(build_completion(record))
        self.assertEqual(payload["architectural_geometry"]["schema_version"],
                         "nextai.phase3.architectural-geometry.v1")
        self.assertEqual(payload["architectural_geometry"]["walls"][0]["classification"],
                         "external_perimeter")


class ArchitectureDatasetGateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.original_profile = architecture.PROFILE_PATH
        self.original_registry = architecture.SOURCE_REGISTER_PATH
        self.profile = self.root / "test-profile.json"
        self.registry = self.root / "test-source-register.json"
        self.profile.write_text(json.dumps(architecture.PROFILE), encoding="utf-8")
        approved_files = []
        for split in ("train", "validation", "test"):
            source_path = self.root / f"original-source-{split}.png"
            source_bytes = (b"reviewed-source-fixture-" + split.encode("ascii")) * 4
            source_path.write_bytes(source_bytes)
            approved_files.append({
                "source_project_id": f"test-project-{split}",
                "source_version": "test-revision-1",
                "source_file_path": source_path.name,
                "source_file_sha256": hashlib.sha256(source_bytes).hexdigest(),
            })
        self.registry.write_text(json.dumps({
            "schema_version": "nextai.phase3.architecture-reference-source-register.v1",
            "sources": [{
                "id": "test-source", "admission_status": "APPROVED_FOR_TRAINING",
                "training_allowed": True, "approved_license_spdx": "CC0-1.0",
                "approved_source_files": approved_files,
            }],
        }), encoding="utf-8")

    def tearDown(self):
        architecture.PROFILE_PATH = self.original_profile
        architecture.SOURCE_REGISTER_PATH = self.original_registry
        self.temp.cleanup()

    def _make_small_paired_dataset(self):
        for split in ("train", "validation", "test"):
            for host in ("autocad", "revit", "freecad", "bimcraft"):
                record = add_architecture_fields(
                    reviewed_record(self.root, split, host), self.root, split
                )
                with (self.root / f"{split}.jsonl").open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(record, ensure_ascii=False) + "\n")

    def _patched_targets(self):
        return (
            patch.object(architecture, "PROFILE_PATH", self.profile),
            patch.object(architecture, "SOURCE_REGISTER_PATH", self.registry),
            patch.object(architecture, "EXPECTED_SPLIT_COUNTS", {"train": 4, "validation": 4, "test": 4}),
            patch.object(architecture, "EXPECTED_GROUP_COUNTS", {"train": 1, "validation": 1, "test": 1}),
        )

    def test_unapproved_source_is_rejected(self):
        source = json.loads(self.registry.read_text(encoding="utf-8"))
        source["sources"][0]["admission_status"] = "CANDIDATE_REVIEW_REQUIRED"
        record = add_architecture_fields(
            reviewed_record(self.root, "train", "autocad"), self.root, "train"
        )
        with self.assertRaisesRegex(ValueError, "has not been approved"):
            architecture.validate_architecture_record(record, self.root, source)

    def test_non_architecture_task_is_rejected(self):
        source = json.loads(self.registry.read_text(encoding="utf-8"))
        record = add_architecture_fields(
            reviewed_record(self.root, "train", "autocad"), self.root, "train"
        )
        record["task_family"] = "structural_design_orchestration"
        with self.assertRaisesRegex(ValueError, "only architectural_plan_interpretation"):
            architecture.validate_architecture_record(record, self.root, source)

    def test_original_source_file_hash_is_verified(self):
        source = json.loads(self.registry.read_text(encoding="utf-8"))
        record = add_architecture_fields(
            reviewed_record(self.root, "train", "autocad"), self.root, "train"
        )
        record["source_rights"]["source_file_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "original source file SHA-256 mismatch"):
            architecture.validate_architecture_record(record, self.root, source)

    def test_four_host_paired_architecture_dataset_builds_and_verifies(self):
        self._make_small_paired_dataset()
        patches = self._patched_targets()
        with patches[0], patches[1], patches[2], patches[3]:
            result = architecture.build_architecture_manifest(self.root)
            self.assertEqual(result["status"], "PASS")
            self.assertTrue(result["architecture_only"])
            validated = architecture.validate_architecture_operator_dataset(
                self.root, require_full_training_coverage=True
            )
            self.assertTrue(validated["all_groups_paired_across_four_hosts"])
            self.assertEqual(validated["record_counts"], {"train": 4, "validation": 4, "test": 4})
            self.assertTrue((self.root / "dataset_manifest.sha256").is_file())

    def test_source_project_cannot_leak_across_splits(self):
        self._make_small_paired_dataset()
        val = self.root / "validation.jsonl"
        rows = [json.loads(line) for line in val.read_text(encoding="utf-8").splitlines()]
        for row in rows:
            row["source_rights"]["source_project_id"] = "test-project-train"
            row["source_rights"]["source_file_path"] = "original-source-train.png"
            row["source_rights"]["source_file_sha256"] = hashlib.sha256(
                (self.root / "original-source-train.png").read_bytes()
            ).hexdigest()
        val.write_text("\n".join(json.dumps(row) for row in rows) + "\n", encoding="utf-8")
        patches = self._patched_targets()
        with patches[0], patches[1], patches[2], patches[3]:
            with self.assertRaisesRegex(ValueError, "Source project leakage across splits"):
                architecture.build_architecture_manifest(self.root)


class ArchitectureTrainerModeTests(unittest.TestCase):
    def test_architecture_only_training_is_a_separate_trainer_mode(self):
        trainer = (ROOT / "training" / "nextai" / "train_nextai.py").read_text(encoding="utf-8")
        self.assertIn('"--phase3-architecture-only"', trainer)
        self.assertIn('"--source-architecture-data-dir"', trainer)
        self.assertIn("explicit_multi_family_planning", trainer)
        self.assertIn("operator_phase3_architecture_only", trainer)
        self.assertIn("architecture_only_planning_supervision", trainer)
        self.assertIn("require_full_training_coverage=True", trainer)
        self.assertIn("enforce_full_training_coverage=not args.phase3_architecture_only", trainer)


if __name__ == "__main__":
    unittest.main()
