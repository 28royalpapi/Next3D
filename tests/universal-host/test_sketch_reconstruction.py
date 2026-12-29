import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))

from sketch_geometry import (
    SketchReconstructionError,
    reconstruct_sketch_geometry,
)


SOURCE_HASH = "a" * 64


def base_observation():
    return {
        "schema_version": "nextai.sketch-observation.v1",
        "source_image": {
            "path": "reference_images/hand_sketch.png",
            "sha256": SOURCE_HASH,
        },
        "page": {
            "width_px": 1000,
            "height_px": 1000,
            "perspective_corrected": True,
        },
        "calibration": {
            "known_dimension": {
                "start_px": [0, 0],
                "end_px": [100, 0],
                "length_mm": 1000,
                "confirmed_by_user": True,
            }
        },
        "options": {
            "snap_tolerance_mm": 30,
            "orthogonal_snap_degrees": 7,
        },
        "strokes": [
            {
                "id": "north-wall",
                "role": "wall_centerline",
                "points_px": [[100, 100], [300, 102]],
                "confidence": 0.96,
            },
            {
                "id": "east-wall",
                "role": "wall_centerline",
                "points_px": [[302, 102], [304, 300]],
                "confidence": 0.94,
            },
            {
                "id": "door-mark",
                "role": "opening",
                "points_px": [[200, 100], [220, 100]],
                "confidence": 0.9,
            },
        ],
        "confirmed_specification": {
            "wall_thickness_mm": 150,
            "wall_thickness_confirmed_by_user": True,
        },
    }


class SketchGeometryTests(unittest.TestCase):
    def test_calibrates_snaps_near_coincident_and_orthogonal_walls(self):
        result = reconstruct_sketch_geometry(base_observation())

        self.assertEqual(result["calibration"]["status"], "user_confirmed")
        self.assertEqual(result["calibration"]["drawing_units"], "mm")
        self.assertEqual(len(result["wall_centerline_segments"]), 2)
        self.assertEqual(result["topology"]["connected_components"], 1)
        self.assertEqual(result["snap"]["endpoints_clustered"], 1)
        self.assertGreaterEqual(result["snap"]["horizontal_segments_aligned"], 1)
        self.assertGreaterEqual(result["snap"]["vertical_segments_aligned"], 1)
        self.assertEqual(result["confirmed_specification"]["wall_thickness_mm"], 150)
        self.assertEqual(result["auxiliary_strokes"][0]["role"], "opening")
        self.assertTrue(result["requires_human_review"])
        self.assertFalse(result["mutation_permitted"])
        self.assertFalse(result["native_action_plan_ready"])

    def test_rejects_unconfirmed_dimension(self):
        observation = base_observation()
        observation["calibration"]["known_dimension"]["confirmed_by_user"] = False
        with self.assertRaisesRegex(SketchReconstructionError, "user-confirmed reference dimension"):
            reconstruct_sketch_geometry(observation)

    def test_rejects_missing_perspective_correction(self):
        observation = base_observation()
        observation["page"]["perspective_corrected"] = False
        with self.assertRaisesRegex(SketchReconstructionError, "four confirmed page corners"):
            reconstruct_sketch_geometry(observation)

    def test_rectifies_four_confirmed_page_corners_before_scaling(self):
        observation = base_observation()
        observation["page"]["perspective_corrected"] = False
        observation["rectification"] = {
            "image_quad_px": [[50, 50], [950, 50], [950, 950], [50, 950]],
            "target_width_units": 900,
            "target_height_units": 900,
            "confirmed_by_user": True,
            "aspect_ratio_confirmed_by_user": True,
        }
        result = reconstruct_sketch_geometry(observation)
        self.assertEqual(
            result["calibration"]["method"],
            "user_confirmed_four_corner_rectification",
        )
        self.assertEqual(result["calibration"]["status"], "user_confirmed")

    def test_rejects_unconfirmed_page_aspect_ratio(self):
        observation = base_observation()
        observation["page"]["perspective_corrected"] = False
        observation["rectification"] = {
            "image_quad_px": [[50, 50], [950, 50], [950, 950], [50, 950]],
            "target_width_units": 900,
            "target_height_units": 900,
            "confirmed_by_user": True,
            "aspect_ratio_confirmed_by_user": False,
        }
        with self.assertRaisesRegex(SketchReconstructionError, "aspect ratio must be confirmed"):
            reconstruct_sketch_geometry(observation)

    def test_detects_crossing_wall_segments(self):
        observation = base_observation()
        observation["strokes"] = [
            {
                "id": "horizontal",
                "role": "wall_centerline",
                "points_px": [[100, 400], [500, 400]],
                "confidence": 0.95,
            },
            {
                "id": "vertical",
                "role": "wall_centerline",
                "points_px": [[300, 200], [300, 600]],
                "confidence": 0.95,
            },
        ]
        result = reconstruct_sketch_geometry(observation)
        self.assertEqual(len(result["topology"]["unresolved_crossings"]), 1)
        self.assertTrue(any("crossing" in item for item in result["warnings"]))

    def test_wall_thickness_is_not_guessed(self):
        observation = base_observation()
        observation["confirmed_specification"] = {}
        result = reconstruct_sketch_geometry(observation)
        self.assertIsNone(result["confirmed_specification"]["wall_thickness_mm"])
        self.assertTrue(any("Wall thickness is not confirmed" in item for item in result["warnings"]))
        self.assertFalse(result["mutation_permitted"])

    def test_rejects_invalid_source_hash(self):
        observation = base_observation()
        observation["source_image"]["sha256"] = "not-a-hash"
        with self.assertRaisesRegex(SketchReconstructionError, "64-character SHA-256"):
            reconstruct_sketch_geometry(observation)


if __name__ == "__main__":
    unittest.main()
