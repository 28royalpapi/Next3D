from __future__ import annotations

import unittest

from training.nextai.operator_phase3.evaluate_written_brief_to_plan import (
    ARCHITECTURAL_PLAN_TOOL_NAMES,
    make_cases,
    select_architectural_plan_schemas,
)


class WrittenBriefToolSelectionTests(unittest.TestCase):
    def test_both_production_architecture_tools_are_exposed(self):
        schemas = [
            {"name": "queue_unrelated_tool"},
            {"name": "queue_multistorey_building", "parameters": {"type": "object"}},
            {"name": "queue_architectural_floor_plan", "parameters": {"type": "object"}},
        ]

        selected = select_architectural_plan_schemas(schemas)

        self.assertEqual(
            tuple(schema["name"] for schema in selected),
            ARCHITECTURAL_PLAN_TOOL_NAMES,
        )

    def test_missing_production_tool_fails_closed(self):
        with self.assertRaises(RuntimeError):
            select_architectural_plan_schemas([
                {"name": "queue_architectural_floor_plan"},
            ])

    def test_duplicate_production_tool_fails_closed(self):
        with self.assertRaises(RuntimeError):
            select_architectural_plan_schemas([
                {"name": "queue_architectural_floor_plan"},
                {"name": "queue_architectural_floor_plan"},
                {"name": "queue_multistorey_building"},
            ])

    def test_acceptance_set_is_ten_detached_homes_and_ten_duplexes(self):
        cases = make_cases()
        counts = {
            name: sum(1 for case in cases if case["building_class"] == name)
            for name in {case["building_class"] for case in cases}
        }

        self.assertEqual(len(cases), 20)
        self.assertEqual(counts, {
            "single_storey_bungalow_or_detached_house": 10,
            "two_storey_duplex": 10,
        })


if __name__ == "__main__":
    unittest.main()
