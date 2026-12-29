from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[2] / "training/nextai/operator_phase3/extract_amatect_plans.py"
SPEC = importlib.util.spec_from_file_location("phase3_amatect_extract", SCRIPT)
EXTRACTOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(EXTRACTOR)


class AmatectDimensionAuditTests(unittest.TestCase):
    def test_dimension_schedule_preserves_measurements_and_source_handles(self):
        records = [
            {
                "handle": "A1",
                "layer": "A-DIMS",
                "entity_type": "DIMENSION",
                "geometry": {
                    "dimension_type": 32,
                    "measurement_in": 384.0,
                    "measurement_mm": 9753.6,
                    "text_override": "32'",
                    "extension_point_1": {"local_mm": [0.0, 0.0, 0.0]},
                    "extension_point_2": {"local_mm": [9753.6, 0.0, 0.0]},
                    "dimension_line_point": {"local_mm": [9753.6, -3000.0, 0.0]},
                },
            },
            {
                "handle": "A2",
                "layer": "A-DIMS",
                "entity_type": "DIMENSION",
                "geometry": {
                    "dimension_type": 32,
                    "measurement_in": 192.0,
                    "measurement_mm": 4876.8,
                    "text_override": "",
                    "extension_point_1": {"local_mm": [0.0, 0.0, 0.0]},
                    "extension_point_2": {"local_mm": [0.0, 4876.8, 0.0]},
                    "dimension_line_point": {"local_mm": [-2000.0, 4876.8, 0.0]},
                },
            },
            {"handle": "A3", "layer": "1", "entity_type": "LINE", "geometry": {}},
        ]
        result = EXTRACTOR.summarise_dimensions(records)
        self.assertEqual(result["count"], 2)
        self.assertEqual(result["measured_count"], 2)
        self.assertEqual(result["unmeasured_count"], 0)
        self.assertEqual(result["unique_measurements_in"], [192.0, 384.0])
        self.assertEqual([item["handle"] for item in result["schedule"]], ["A1", "A2"])
        self.assertEqual(result["schedule"][0]["measurement_mm"], 9753.6)
        self.assertEqual(result["semantic_assignment_status"],
                         "NOT_REVIEWED_DIMENSIONS_ARE_SOURCE_GEOMETRY_NOT_ROOM_OR_WALL_LABELS")

    def test_source_marker_schedule_classifies_named_blocks_and_annotations(self):
        records = [
            {
                "handle": "D1", "layer": "2", "entity_type": "INSERT",
                "geometry": {"block_name": "door plan 30", "insert": {"local_mm": [1, 2, 0], "wcs_in": [10, 20, 0]},
                             "rotation_degrees": 90.0, "xscale": 1.0, "yscale": 1.0, "zscale": 1.0},
                "bbox": {"min_wcs_in": [10, 20], "max_wcs_in": [12, 24]},
            },
            {
                "handle": "W1", "layer": "0", "entity_type": "INSERT",
                "geometry": {"block_name": "window plan 24", "insert": {"local_mm": [3, 4, 0]},
                             "rotation_degrees": 0.0, "xscale": -1.0, "yscale": 1.0, "zscale": 1.0},
            },
            {
                "handle": "P1", "layer": "5", "entity_type": "INSERT",
                "geometry": {"block_name": "Sink - Kitchen - 2", "insert": {"local_mm": [5, 6, 0]},
                             "rotation_degrees": 0.0, "xscale": 1.0, "yscale": 1.0, "zscale": 1.0},
            },
            {
                "handle": "T1", "layer": "A-TEXT", "entity_type": "MTEXT",
                "geometry": {"text": "16 RISERS @ 7.5\\"", "position": {"local_mm": [7, 8, 0]}},
            },
            {
                "handle": "R1", "layer": "0", "entity_type": "MTEXT",
                "geometry": {"text": "LIVING ROOM", "position": {"local_mm": [9, 10, 0]}},
            },
        ]
        result = EXTRACTOR.summarise_source_markers(records, [0.0, 0.0])
        self.assertEqual(result["insert_count"], 3)
        self.assertEqual(result["insert_category_counts"]["door_symbol"], 1)
        self.assertEqual(result["insert_category_counts"]["window_symbol"], 1)
        self.assertEqual(result["insert_category_counts"]["plumbing_fixture_symbol"], 1)
        self.assertEqual(result["room_label_count"], 1)
        self.assertEqual(result["stair_annotation_count"], 1)
        self.assertEqual(result["insert_schedule"][0]["handle"], "D1")
        self.assertEqual(result["insert_schedule"][0]["rotation_degrees"], 90.0)
        self.assertEqual(result["insert_schedule"][0]["transformed_source_bbox_local_mm"], [254.0, 508.0, 304.8, 609.6])
        self.assertIn("bounding box", result["insert_schedule"][0]["placement_basis"])
        self.assertIn("HUMAN_RECONCILIATION", result["semantic_review_status"])

    def test_dimension_schedule_keeps_unmeasured_dimensions_explicit(self):
        result = EXTRACTOR.summarise_dimensions([
            {
                "handle": "B1",
                "layer": "A-DIMS",
                "entity_type": "DIMENSION",
                "geometry": {
                    "dimension_type": 32,
                    "measurement_in": None,
                    "measurement_mm": None,
                    "text_override": "EQ",
                },
            }
        ])
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["measured_count"], 0)
        self.assertEqual(result["unmeasured_count"], 1)
        self.assertEqual(result["schedule"][0]["text_override"], "EQ")


if __name__ == "__main__":
    unittest.main(verbosity=2)
