import hashlib
import importlib.util
import tempfile
import unittest
from pathlib import Path

MODULE = Path(__file__).resolve().parents[2] / "apps" / "NextAI" / "4d" / "build_4d_scene.py"
spec = importlib.util.spec_from_file_location("nextai_4d_scene", MODULE)
scene = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(scene)


class NextAI4DManifestTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        glb = self.root / "building.glb"
        glb.write_bytes(b"glTF-placeholder-test-bytes")
        self.manifest = {
            "schema_version": "nextai.4d-scene.v1",
            "native_source": {
                "host_id": "revit",
                "application_version": "2027",
                "document_id": "doc-1",
                "document_sha256": "a" * 64,
            },
            "render_model": {
                "path": "building.glb",
                "sha256": hashlib.sha256(glb.read_bytes()).hexdigest(),
            },
            "render": {"fps": 24, "seconds_per_workday": 2.0},
            "element_bindings": [
                {"native_element_id": "Wall-17", "glb_object_name": "IfcWall/17"}
            ],
            "activities": [{
                "activity_id": "wall",
                "start_workday": 0,
                "finish_workday_exclusive": 2,
                "native_element_ids": ["Wall-17"],
                "crew_counts": {"MASON": 3, "CARP": 1},
                "equipment_ids": ["mixer-1"],
                "progress_percent": 35,
                "progress_status": "in_progress",
                "progress_updated_at_utc": "2026-12-30T15:00:00Z",
            }],
        }

    def tearDown(self):
        self.tmp.cleanup()

    def test_valid_host_linked_schedule_and_hash_pass(self):
        self.assertEqual([], scene.validate_scene_manifest(self.manifest, self.root))

    def test_glb_byte_change_breaks_hash_binding(self):
        (self.root / "building.glb").write_bytes(b"changed-after-review")
        self.assertTrue(any("sha256" in error for error in scene.validate_scene_manifest(self.manifest, self.root)))

    def test_unknown_native_element_reference_is_blocked(self):
        self.manifest["activities"][0]["native_element_ids"] = ["not-bound"]
        self.assertTrue(any("no GLB binding" in error for error in scene.validate_scene_manifest(self.manifest, self.root)))

    def test_invalid_crew_counts_are_blocked(self):
        self.manifest["activities"][0]["crew_counts"] = {"MASON": -1}
        self.assertTrue(any("crew_counts" in error for error in scene.validate_scene_manifest(self.manifest, self.root)))

    def test_progress_outside_range_is_blocked(self):
        self.manifest["activities"][0]["progress_percent"] = 101
        self.assertTrue(any("progress_percent" in error for error in scene.validate_scene_manifest(self.manifest, self.root)))

    def test_progress_status_must_match_user_reported_percent(self):
        self.manifest["activities"][0]["progress_status"] = "complete"
        self.assertTrue(any("progress_status" in error for error in scene.validate_scene_manifest(self.manifest, self.root)))

    def test_nonzero_progress_requires_update_timestamp(self):
        self.manifest["activities"][0].pop("progress_updated_at_utc")
        self.assertTrue(any("is required when progress_percent" in error for error in scene.validate_scene_manifest(self.manifest, self.root)))

    def test_progress_timestamp_must_be_utc(self):
        self.manifest["activities"][0]["progress_updated_at_utc"] = "2026-12-30T15:00:00"
        self.assertTrue(any("progress_updated_at_utc" in error for error in scene.validate_scene_manifest(self.manifest, self.root)))

    def test_duplicate_equipment_assignment_is_blocked(self):
        self.manifest["activities"][0]["equipment_ids"] = ["mixer-1", "mixer-1"]
        self.assertTrue(any("equipment_ids" in error for error in scene.validate_scene_manifest(self.manifest, self.root)))

    def test_ambiguous_duplicate_element_binding_is_blocked(self):
        self.manifest["element_bindings"].append(
            {"native_element_id": "Wall-17", "glb_object_name": "IfcWall/18"}
        )
        self.assertTrue(any("unique" in error for error in scene.validate_scene_manifest(self.manifest, self.root)))


if __name__ == "__main__":
    unittest.main()
