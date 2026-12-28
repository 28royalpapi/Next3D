from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PACKAGE_ROOT = ROOT / "adapters" / "nextcad-ai" / "NextAI"
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))

from next_ai.response_parser import parse_response


class NextAIResponseParserTests(unittest.TestCase):
    def test_accepts_the_canonical_message_plan_contract(self):
        result = parse_response(
            '{"message":"Create a wall.","plan":[{"tool":"create_arch_wall","args":{"height":2700}}]}'
        )
        self.assertEqual(result["message"], "Create a wall.")
        self.assertEqual(result["plan"][0]["tool"], "create_arch_wall")
        self.assertEqual(result["plan"][0]["args"], {"height": 2700})

    def test_normalizes_answer_and_operations_response(self):
        result = parse_response(
            '{"answer":"I will build the bedroom.","operations":['
            '{"tool_name":"create_part_box","arguments":{"length":1800,"width":2100,"height":300}}]}'
        )
        self.assertEqual(result["message"], "I will build the bedroom.")
        self.assertEqual(result["plan"][0]["tool"], "create_part_box")
        self.assertEqual(result["plan"][0]["args"]["length"], 1800)

    def test_normalizes_openai_style_typed_tool_calls(self):
        result = parse_response(
            '{"message":"Proposed model.","tool_calls":[{"function":'
            '{"name":"create_part_box","arguments":"{\\"length\\":1200,\\"width\\":600,\\"height\\":750}"}}]}'
        )
        self.assertEqual(result["plan"][0]["tool"], "create_part_box")
        self.assertEqual(result["plan"][0]["args"]["height"], 750)

    def test_accepts_a_clarification_state_as_a_message_with_an_empty_plan(self):
        result = parse_response(
            '{"answer":"Please supply the missing length.","asking_for_clarification":true,'
            '"current_state":"unresolved_required_info"}'
        )
        self.assertEqual(result["message"], "Please supply the missing length.")
        self.assertEqual(result["plan"], [])

    def test_extracts_json_after_a_short_preamble_and_code_fence(self):
        fence = chr(96) * 3
        result = parse_response("Result follows:\n" + fence + "json\n" +
                                '{"message":"Ready.","plan":[]}\n' + fence)
        self.assertEqual(result, {"message": "Ready.", "plan": []})

    def test_rejects_generated_script_execution_requests(self):
        with self.assertRaises(ValueError):
            parse_response(
                '{"message":"Run this code.","plan":[{"tool":"run_script","args":{"code":"print(1)"}}]}'
            )

    def test_rejects_unknown_plan_item_shape_instead_of_silently_dropping_it(self):
        with self.assertRaises(ValueError):
            parse_response('{"message":"Bad plan.","plan":[{"action":"create_part_box"}]}')

    def test_empty_model_response_is_not_reported_as_a_valid_plan(self):
        with self.assertRaises(ValueError):
            parse_response("  ")


if __name__ == "__main__":
    unittest.main(verbosity=2)
