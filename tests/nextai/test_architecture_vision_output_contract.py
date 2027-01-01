from __future__ import annotations

import unittest

from training.nextai.operator_phase3.architecture_vision_output import (
    validate_architecture_vision_response,
)


class ArchitectureVisionOutputContractTests(unittest.TestCase):
    def test_accepts_complete_architectural_trace_evidence(self):
        response = (
            '{"language":"nlp","trace":"External walls: visible perimeter lines. '
            'Rooms: room cells R1, R2 and living area. Doors/openings: door openings '
            'shown at shared boundaries. Windows/glazing: window openings on outer walls. '
            'Staircase area: stairs visible near the core. Dimensions: 275 mm, 540 mm, 180 mm and 260 mm."}'
        )
        structured, report = validate_architecture_vision_response(response)
        self.assertEqual(structured["language"], "nlp")
        self.assertEqual(report["status"], "PASS")
        self.assertTrue(all(report["evidence_categories"].values()))
        self.assertGreaterEqual(report["numeric_value_count"], 4)
        self.assertTrue(report["measurement_unit_present"])
        self.assertFalse(report["is_architectural_semantic_accuracy_proof"])

    def test_rejects_trace_missing_a_required_visual_category(self):
        response = (
            '{"language":"nlp","trace":"Walls visible. Rooms: kitchen and living. '
            'Doors: openings shown. Stairs in core. Dimensions: 1200 mm."}'
        )
        with self.assertRaisesRegex(ValueError, "windows_or_glazing"):
            validate_architecture_vision_response(response)

    def test_rejects_non_trace_json(self):
        with self.assertRaisesRegex(ValueError, "production language/trace"):
            validate_architecture_vision_response('{"status":"ok"}')

    def test_accepts_uncertain_dimensions_without_inventing_measurements(self):
        response = (
            '{"language":"nlp","trace":"Walls: perimeter visible. Rooms: room cells visible. '
            'Doors/openings: some openings visible. Windows/glazing: visible on outer walls. '
            'Staircase area: stair region visible. Dimensions: not discernible in this image."}'
        )
        _structured, report = validate_architecture_vision_response(response)
        self.assertEqual(report["dimensions_status"], "EXPLICITLY_UNCERTAIN")
        self.assertTrue(report["dimensions_explicitly_uncertain"])
        self.assertFalse(report["measurement_unit_present"])

    def test_rejects_trace_without_dimension_section_or_uncertainty(self):
        response = (
            '{"language":"nlp","trace":"Walls: visible. Rooms: visible. Doors: visible. '
            'Windows: visible. Staircase: visible."}'
        )
        with self.assertRaisesRegex(ValueError, "did not explicitly mark"):
            validate_architecture_vision_response(response)


if __name__ == "__main__":
    unittest.main()
