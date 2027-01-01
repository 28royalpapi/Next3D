from __future__ import annotations

import unittest

from training.nextai.operator_phase3.architecture_vision_output import (
    ARCHITECTURE_VISION_RESPONSE_PREFIX,
    build_architecture_vision_messages,
    validate_architecture_vision_response,
)


class ArchitectureVisionOutputContractTests(unittest.TestCase):
    def test_builds_image_prompt_with_assistant_schema_prefix(self):
        image = object()
        messages = build_architecture_vision_messages(image)
        self.assertEqual(messages[0]["role"], "system")
        self.assertEqual(messages[1]["content"][0]["image"], image)
        self.assertEqual(messages[2]["role"], "assistant")
        self.assertEqual(messages[2]["content"], ARCHITECTURE_VISION_RESPONSE_PREFIX)

    def test_accepts_exact_production_language_trace_json(self):
        response = (
            '{"language":"nlp","trace":"Visible wall outlines and room divisions; '
            'door and window openings are present, while the staircase area is unclear."}'
        )
        structured, report = validate_architecture_vision_response(response)
        self.assertEqual(structured["language"], "nlp")
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["response_keys"], ["language", "trace"])
        self.assertTrue(report["evidence_categories"]["rooms"])
        self.assertFalse(report["is_architectural_semantic_accuracy_proof"])

    def test_accepts_uncertain_dimensions_without_inventing_values(self):
        response = (
            '{"language":"nlp","trace":"Walls and rooms are visible; dimensions are unclear."}'
        )
        _structured, report = validate_architecture_vision_response(response)
        self.assertTrue(report["dimensions_explicitly_uncertain"])
        self.assertFalse(report["measurement_unit_present"])

    def test_rejects_trailing_comma_in_first_response_object(self):
        response = '{"language":"nlp","trace":"Visible plan." ,}'
        with self.assertRaisesRegex(ValueError, "strict JSON"):
            validate_architecture_vision_response(response)

    def test_rejects_unrelated_metadata_fields(self):
        response = (
            '{"language":"nlp","trace":"Visible plan.","venue":"Delfti Corridor"}'
        )
        with self.assertRaisesRegex(ValueError, "one complete strict JSON object"):
            validate_architecture_vision_response(response)

    def test_rejects_non_trace_json_before_later_embedded_valid_object(self):
        response = (
            '{"record_key":"f46","value":"unrelated"} '
            '{"language":"nlp","trace":"Visible plan."}'
        )
        with self.assertRaisesRegex(ValueError, "exactly language and trace"):
            validate_architecture_vision_response(response)

    def test_rejects_trailing_reasoning_after_first_object(self):
        response = (
            '{"language":"nlp","trace":"Visible plan."} assistant<think>extra</think>'
        )
        with self.assertRaisesRegex(ValueError, "strict JSON"):
            validate_architecture_vision_response(response)

    def test_rejects_truncated_json(self):
        with self.assertRaisesRegex(ValueError, "strict JSON"):
            validate_architecture_vision_response('{"language":"nlp","trace":"unfinished')

    def test_rejects_wrong_root_schema_and_empty_trace(self):
        with self.assertRaisesRegex(ValueError, "exactly language and trace"):
            validate_architecture_vision_response('{"status":"ok"}')
        with self.assertRaisesRegex(ValueError, "too short"):
            validate_architecture_vision_response('{"language":"nlp","trace":""}')


if __name__ == "__main__":
    unittest.main()
