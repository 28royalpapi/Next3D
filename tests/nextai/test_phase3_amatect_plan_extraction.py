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
