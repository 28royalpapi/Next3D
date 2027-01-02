from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "schemas" / "nextai-stadium-architecture-request.v1.schema.json"
FIXTURE_PATH = ROOT / "tests" / "nextai" / "fixtures" / "stadium_architecture_four_stand_request.v1.json"
PLANNER_PATH = ROOT / "apps" / "NextAI.McpServer" / "StadiumArchitecturePlanner.cs"
PROGRAM_PATH = ROOT / "apps" / "NextAI.McpServer" / "Program.cs"


class StadiumArchitectureContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        cls.request = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
        cls.planner = PLANNER_PATH.read_text(encoding="utf-8")
        cls.program = PROGRAM_PATH.read_text(encoding="utf-8")

    def test_schema_and_fixture_are_typed_and_versioned(self):
        self.assertEqual(self.schema["$id"], "nextai.stadium-architecture-request.v1")
        self.assertEqual(self.request["schema_version"], self.schema["$id"])
        self.assertFalse(self.schema["additionalProperties"])
        self.assertEqual(self.request["stand_layout"], "four_independent_stands")
        self.assertEqual({s["side"] for s in self.request["stands"]},
                         {"north", "south", "east", "west"})

    def test_fixture_capacity_is_independently_reproducible(self):
        pitch = self.request["field_of_play"]
        total = 0
        for stand in self.request["stands"]:
            span = pitch["length_mm"] if stand["side"] in {"north", "south"} else pitch["width_mm"]
            for tier in stand["tiers"]:
                bay_count = tier.get("aisle_count", 0) + 1
                bay_width = (span - tier.get("aisle_count", 0) * tier.get("aisle_width_mm", 0)) / bay_count
                seats_per_row = bay_count * int(bay_width // tier["seat_pitch_mm"])
                total += tier["row_count"] * seats_per_row
        self.assertEqual(total, 10800)
        self.assertGreaterEqual(total, self.request["target_spectator_capacity"])

    def test_all_dimensions_are_project_inputs_and_not_regulatory_defaults(self):
        policy = self.schema["x-nextai-policy"]
        self.assertIn("user/project inputs", policy["non_statutory"])
        self.assertIn("spectator sightlines and C-values", policy["not_assessed"])
        self.assertIn("jurisdictional code compliance", policy["not_assessed"])
        self.assertIn("structural design", policy["not_assessed"])
        self.assertIn("target_spectator_capacity", self.schema["required"])
        self.assertIn("seat_pitch_mm", self.schema["$defs"]["tier"]["required"])
        self.assertIn("row_depth_mm", self.schema["$defs"]["tier"]["required"])
        self.assertIn("riser_height_mm", self.schema["$defs"]["tier"]["required"])

    def test_runtime_contract_generates_parametric_rows_and_fails_closed(self):
        for token in (
            "nextai.stadium-architecture-request.v1",
            "four_independent_stands",
            "BuildSeatBlocks",
            "BuildRowPolygon",
            "capacity_shortfall",
            "PolygonInteriorsOverlap",
            "stand_and_pitch_geometry_interiors_do_not_overlap",
            "CANDIDATE_BLOCKED_BY_STAND_OVERLAP",
            "CANDIDATE_BLOCKED_BY_SITE_ENVELOPE",
            "CANDIDATE_REQUIRES_CAPACITY_REDESIGN",
            "mutation_permitted = false",
        ):
            self.assertIn(token, self.planner)
        self.assertIn('"nextai.plan_stadium_architecture"', self.program)
        self.assertIn("StadiumArchitecturePlanner.Plan", self.program)
        self.assertIn("Never infer these dimensions", self.program)
        self.assertIn("continuous curved bowls", self.program)


if __name__ == "__main__":
    unittest.main()
