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
from prepare_architecture_operator_sft_impl import build_completion


def geometry_fixture():
    ground_sheet = {"sheet_id": "A-101", "region": "full ground-floor sheet"}
    upper_sheet = {"sheet_id": "A-201", "region": "full first-floor sheet"}
    return {
        "schema_version": "nextai.phase3.architectural-geometry.v2",
        "coordinate_reference": {"coordinate_space": "image_pixels", "units": "px", "origin": "top_left",
                                 "scale_status": "unknown", "model_units_per_pixel": None, "confidence": 0.99},
        "coordinate_frames": [
            {"id": "frame-ground", "sheet_id": "A-101", "coordinate_space": "image_pixels", "units": "px",
             "origin": "top_left", "scale_status": "unknown", "model_units_per_pixel": None, "confidence": 0.99},
            {"id": "frame-upper", "sheet_id": "A-201", "coordinate_space": "image_pixels", "units": "px",
             "origin": "top_left", "scale_status": "unknown", "model_units_per_pixel": None, "confidence": 0.98},
        ],
        "levels": [
            {"id": "ground", "kind": "ground_floor", "label": "Ground floor",
             "elevation": {"status": "unknown", "value": None, "units": None},
             "coordinate_frame_id": "frame-ground", "evidence_status": "directly_observed",
             "source_location": ground_sheet, "confidence": 0.99},
            {"id": "first", "kind": "upper_floor", "label": "First floor",
             "elevation": {"status": "unknown", "value": None, "units": None},
             "coordinate_frame_id": "frame-upper", "evidence_status": "directly_observed",
             "source_location": upper_sheet, "confidence": 0.98},
        ],
        "walls": [{
            "id": "w-exterior-1", "level_id": "ground", "classification": "external_perimeter",
            "polyline": [[10, 10], [100, 10], [100, 80]],
            "thickness": {"status": "unknown", "value": None, "units": None},
            "evidence_status": "directly_observed", "source_location": ground_sheet, "confidence": 0.98,
        }],
        "spaces": [
            {"id": "room-1", "level_id": "ground", "room_type": "living_room", "label": "Living",
             "polygon": [[20, 20], [80, 20], [80, 60], [20, 60]],
             "area": {"status": "unknown", "value": None, "units": None}, "adjacent_space_ids": [],
             "evidence_status": "directly_observed", "source_location": ground_sheet, "confidence": 0.97},
            {"id": "room-2", "level_id": "first", "room_type": "bedroom", "label": "Bedroom",
             "polygon": [[20, 20], [80, 20], [80, 60], [20, 60]],
             "area": {"status": "unknown", "value": None, "units": None}, "adjacent_space_ids": [],
             "evidence_status": "directly_observed", "source_location": upper_sheet, "confidence": 0.96},
        ],
        "openings": [{
            "id": "door-1", "kind": "door", "level_id": "ground",
            "host_wall_id": "w-exterior-1", "position": [50, 10],
            "width": {"status": "unknown", "value": None, "units": None},
            "connects_space_ids": ["room-1"], "evidence_status": "directly_observed",
            "source_location": ground_sheet, "confidence": 0.91,
        }],
        "staircases": [{
            "id": "stair-1", "type": "dog_leg", "from_level_id": "ground", "to_level_id": "first",
            "start_point": [40, 40], "termination_point": [70, 70], "travel_direction": "up",
            "flights": [
                {"level_id": "ground", "source_location": ground_sheet,
                 "path": [[40, 40], [55, 40], [55, 55]]},
                {"level_id": "first", "source_location": upper_sheet,
                 "path": [[55, 55], [70, 55], [70, 70]]},
            ],
            "landings": [
                {"level_id": "ground", "source_location": ground_sheet,
                 "polygon": [[35, 35], [50, 35], [50, 45], [35, 45]]},
                {"level_id": "first", "source_location": upper_sheet,
                 "polygon": [[60, 60], [75, 60], [75, 75], [60, 75]]},
            ],
            "evidence_status": "directly_observed", "source_location": ground_sheet, "confidence": 0.90,
        }],
        "dimensions": [{"level_id": "ground", "status": "visible", "text": "6000 mm",
                        "source_location": ground_sheet, "confidence": 0.99}],
        "circulation_graph": {
            "nodes": ["room-1", "room-2"],
            "edges": [{"from_space_id": "room-1", "to_space_id": "room-2",
                       "connection_type": "stair", "staircase_id": "stair-1"}],
        },
        "unknowns": ["Scale and floor-to-floor elevation are not established from the supplied sheets."],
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
            "level_count": 2, "wall_count": 1, "space_count": 2, "opening_count": 1,
            "staircase_count": 1, "dimension_count": 1,
        })

    def test_wall_must_reference_a_declared_building_level(self):
        geometry = geometry_fixture()
        geometry["walls"][0]["level_id"] = "attic"
        with self.assertRaisesRegex(ValueError, "level_id must reference a declared building level"):
            architecture.validate_architectural_geometry(geometry, "wall-level-fixture")

    def test_room_adjacency_cannot_cross_building_levels(self):
        geometry = geometry_fixture()
        geometry["spaces"][0]["adjacent_space_ids"] = ["room-2"]
        with self.assertRaisesRegex(ValueError, "room adjacency cannot cross building levels"):
            architecture.validate_architectural_geometry(geometry, "cross-level-adjacency-fixture")

    def test_opening_level_must_match_its_host_wall(self):
        geometry = geometry_fixture()
        geometry["openings"][0]["level_id"] = "first"
        geometry["openings"][0]["source_location"] = {"sheet_id": "A-201", "region": "door"}
        with self.assertRaisesRegex(ValueError, "opening level must match its host wall level"):
            architecture.validate_architectural_geometry(geometry, "opening-level-fixture")

    def test_stair_must_connect_two_distinct_declared_levels(self):
        geometry = geometry_fixture()
        geometry["staircases"][0]["to_level_id"] = "ground"
        with self.assertRaisesRegex(ValueError, "stair must connect two distinct building levels"):
            architecture.validate_architectural_geometry(geometry, "stair-level-fixture")

    def test_cross_level_circulation_must_use_a_stair_not_an_opening(self):
        geometry = geometry_fixture()
        geometry["circulation_graph"]["edges"][0] = {
            "from_space_id": "room-1", "to_space_id": "room-2",
            "connection_type": "opening", "opening_id": "door-1",
        }
        with self.assertRaisesRegex(ValueError, "opening circulation cannot cross building levels"):
            architecture.validate_architectural_geometry(geometry, "cross-level-opening-fixture")

    def test_stair_flight_geometry_must_match_its_level_source_sheet(self):
        geometry = geometry_fixture()
        geometry["staircases"][0]["flights"][1]["source_location"] = {
            "sheet_id": "A-101", "region": "wrong floor flight"
        }
        with self.assertRaisesRegex(ValueError, "source sheet does not match the level coordinate frame"):
            architecture.validate_architectural_geometry(geometry, "stair-flight-sheet-fixture")

    def test_stair_landing_geometry_must_match_its_level_source_sheet(self):
        geometry = geometry_fixture()
        geometry["staircases"][0]["landings"][1]["source_location"] = {
            "sheet_id": "A-101", "region": "wrong floor landing"
        }
        with self.assertRaisesRegex(ValueError, "source sheet does not match the level coordinate frame"):
            architecture.validate_architectural_geometry(geometry, "stair-landing-sheet-fixture")

    def test_architecture_sft_converter_isolated_from_mixed_domain_converter(self):
        wrapper_path = PHASE3_DIR / "prepare_architecture_operator_sft.py"
        source = wrapper_path.read_text(encoding="utf-8")
        self.assertIn("prepare_architecture_operator_sft_impl", source)
        self.assertNotIn("from prepare_action_plan_sft import", source)

    def test_source_sheet_frames_must_not_be_silently_reused(self):
        geometry = geometry_fixture()
        geometry["levels"][1]["coordinate_frame_id"] = "frame-ground"
        with self.assertRaisesRegex(ValueError, "level source sheet must match its coordinate frame"):
            architecture.validate_architectural_geometry(geometry, "sheet-frame-fixture")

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
        from prepare_architecture_operator_sft_impl import build_prompt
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
        self.assertIn("from_level_id", prompt)
        self.assertIn("coordinate_frame_id", prompt)
        self.assertIn("source_location", prompt)
        self.assertIn("Do not silently redesign", prompt)
        self.assertNotIn("mep_drawing_json", prompt)
        self.assertNotIn("structural calculation", prompt.lower())

    def test_sft_completion_preserves_architectural_semantic_geometry(self):
        temp = Path(tempfile.mkdtemp())
        record = add_architecture_fields(reviewed_record(temp, "train", "autocad"), temp, "train")
        payload = json.loads(build_completion(record))
        self.assertEqual(payload["architectural_geometry"]["schema_version"],
                         "nextai.phase3.architectural-geometry.v2")
        self.assertEqual(len(payload["architectural_geometry"]["levels"]), 2)
        self.assertEqual(payload["architectural_geometry"]["staircases"][0]["from_level_id"], "ground")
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


class ArchitectureSourceRegisterTests(unittest.TestCase):
    def test_buildingsmart_duplex_candidate_is_not_training_approved(self):
        register = json.loads(architecture.SOURCE_REGISTER_PATH.read_text(encoding="utf-8"))
        candidate = next(
            item for item in register["sources"]
            if item["id"] == "buildingsmart-duplex-architecture-ifc"
        )
        self.assertEqual(candidate["admission_status"], "CANDIDATE_REVIEW_REQUIRED")
        self.assertIs(candidate["training_allowed"], False)
        self.assertNotIn("approved_source_files", candidate)
        self.assertEqual(
            candidate["source_files"][0]["source_file_sha256"],
            "b347a2c8aa8fff6db896a4417a9c50c22ac0ccd7c5cfc22b99b8d29336c606ed",
        )
        self.assertEqual(
            candidate["visual_review"]["status"],
            "ASSISTANT_PRELIMINARY_VISUAL_REVIEW_WITH_FINAL_RENDER_INSPECTION",
        )
        self.assertFalse(candidate["training_allowed"])
        self.assertTrue(
            any("one building group" in item.lower() for item in candidate["blockers"])
        )
        self.assertTrue(
            any("human approval" in item.lower() for item in candidate["blockers"])
        )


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
