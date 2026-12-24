from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
PHASE3 = ROOT / "training" / "nextai" / "operator_phase3"
IMAGE_DIR = PHASE3 / "reference_images"
MANIFEST_PATH = IMAGE_DIR / "reference_image_bundle_manifest.v1.json"
GEOMETRY_PATH = IMAGE_DIR / "source_geometry.v1.json"
RENDERER_PATH = PHASE3 / "render_phase3_reference_images.py"


class Phase3ReferenceImageBundleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
        cls.geometry = json.loads(GEOMETRY_PATH.read_text(encoding="utf-8"))

    def test_manifest_contains_full_sheet_reconstruction_matrix(self):
        self.assertEqual(len(self.manifest["sheets"]), 10)
        by_id = {item["sheet"]: item for item in self.manifest["sheets"]}
        for sheet in ("A-101", "A-102", "S-101", "E-101", "E-102", "M-101", "M-102", "P-101", "P-102"):
            self.assertEqual(
                by_id[sheet]["required_hosts"],
                ["autocad", "revit", "freecad", "bimcraft"],
                sheet,
            )
        self.assertEqual(by_id["MC-101"]["required_hosts"], ["autocad", "freecad"])
        self.assertTrue(self.manifest["image_policy"]["same_reference_file_sha256_must_be_identical_across_host_sessions"])
        self.assertTrue(self.manifest["image_policy"]["png_rendered_from_svg_without_crop"])

    def test_every_sheet_is_a_large_parseable_vector_image(self):
        self.assertEqual(self.manifest["image_policy"]["canvas_px"], [2400, 1700])
        for item in self.manifest["sheets"]:
            path = IMAGE_DIR / Path(item["repository_path"]).name
            self.assertTrue(path.is_file(), str(path))
            root = ET.parse(path).getroot()
            self.assertEqual(root.attrib.get("width"), "2400")
            self.assertEqual(root.attrib.get("height"), "1700")
            self.assertEqual(root.attrib.get("viewBox"), "0 0 2400 1700")

    def test_building_geometry_has_two_levels_and_a_shared_stair_core(self):
        self.assertEqual(self.geometry["reference_bundle_id"], self.manifest["building_bundle_id"])
        self.assertEqual(self.geometry["overall_external_grid"], {"width": 20, "depth": 16})
        levels = {item["level"]: item for item in self.geometry["storeys"]}
        self.assertEqual(set(levels), {"GROUND", "FIRST"})
        self.assertEqual(levels["GROUND"]["elevation_m"], 0)
        self.assertEqual(levels["FIRST"]["elevation_m"], 3.3)
        self.assertGreaterEqual(len(levels["GROUND"]["rooms"]), 10)
        self.assertGreaterEqual(len(levels["FIRST"]["rooms"]), 10)
        self.assertEqual(self.geometry["staircase"]["type"], "dog-leg U-turn")
        self.assertTrue(self.geometry["service_core"]["continues_between_levels"])

    def test_full_sheet_png_renderer_produces_hashed_images_without_cropping(self):
        spec = importlib.util.spec_from_file_location("phase3_reference_renderer", RENDERER_PATH)
        module = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as tmp:
            output = module.render(MANIFEST_PATH, Path(tmp))
            self.assertEqual(len(output["rendered_images"]), 10)
            self.assertTrue(all(not item["crop_applied"] for item in output["rendered_images"]))
            self.assertTrue(all(len(item["rendered_png_sha256"]) == 64 for item in output["rendered_images"]))
            self.assertTrue(all(item["width"] == 2400 and item["height"] == 1700 for item in output["rendered_images"]))


if __name__ == "__main__":
    unittest.main()
