from __future__ import annotations

import unittest

from training.nextai.operator_phase3.architecture_vision_output import (
    validate_architecture_vision_response,
)


class ArchitectureVisionOutputContractTests(unittest.TestCase):
    def test_accepts_production_language_trace_response(self):
        response = (
            '{"language":"nlp","trace":"The drawing shows a room-cell layout, an external '
            'wall outline and a staircase zone; individual openings are unclear."}'
        )
        structured, report = validate_architecture_vision_response(response)
        self.assertEqual(structured["language"], "nlp")
        self.assertEqual(report["status"], "PASS")
        self.assertTrue(report["evidence_categories"]["rooms"])
        self.assertTrue(report["evidence_categories"]["walls"])
        self.assertFalse(report["is_architectural_semantic_accuracy_proof"])
        self.assertIn("not a", report["limitation"])

    def test_accepts_explicitly_uncertain_dimensions_without_inventing_values(self):
        response = (
            '{"language":"nlp","trace":"Walls and rooms are visible; dimensions are not '
            'discernible, and door/window details are unclear."}'
        )
        _structured, report = validate_architecture_vision_response(response)
        self.assertEqual(report["dimensions_status"], "EXPLICITLY_UNCERTAIN")

    def test_does_not_reject_missing_category_mentions_as_accuracy_failure(self):
        response = (
            '{"language":"nlp","trace":"The image is a floor plan; several details are unclear."}'
        )
        _structured, report = validate_architecture_vision_response(response)
        self.assertEqual(report["status"], "PASS")
        self.assertFalse(report["evidence_categories"]["staircase_area"])
        self.assertFalse(report["is_architectural_semantic_accuracy_proof"])

    def test_rejects_truncated_or_invalid_json(self):
        with self.assertRaisesRegex(ValueError, "complete JSON"):
            validate_architecture_vision_response('{"language":"nlp","trace":"unfinished')

    def test_rejects_non_trace_json(self):
        with self.assertRaisesRegex(ValueError, "production language/trace"):
            validate_architecture_vision_response('{"status":"ok"}')

    def test_rejects_empty_trace(self):
        with self.assertRaisesRegex(ValueError, "too short"):
            validate_architecture_vision_response('{"language":"nlp","trace":""}')


if __name__ == "__main__":
    unittest.main()
