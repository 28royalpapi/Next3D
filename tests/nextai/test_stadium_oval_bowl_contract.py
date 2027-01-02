from __future__ import annotations

import json
import math
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "schemas" / "nextai-stadium-oval-bowl-request.v1.schema.json"
FIXTURE_PATH = ROOT / "tests" / "nextai" / "fixtures" / "stadium_oval_bowl_request.v1.json"
PLANNER_PATH = ROOT / "apps" / "NextAI.McpServer" / "StadiumOvalBowlPlanner.cs"
PROGRAM_PATH = ROOT / "apps" / "NextAI.McpServer" / "Program.cs"


def ellipse_circumference(a: float, b: float) -> float:
    h = ((a - b) / (a + b)) ** 2
    return math.pi * (a + b) * (1 + 3 * h / (10 + math.sqrt(4 - 3 * h)))


def fixture_capacity(request: dict) -> tuple[int, list[int]]:
    a = request["inner_semimajor_axis_mm"]
    b = request["inner_semiminor_axis_mm"]
    capacity_by_tier = []
    for tier in request["tiers"]:
        total = 0
        for row_index in range(tier["row_count"]):
            offset = (tier["front_offset_mm"] +
                      row_index * tier["row_depth_mm"] +
                      tier["row_depth_mm"] / 2)
            perimeter = ellipse_circumference(a + offset, b + offset)
            aisle_count = tier.get("aisle_count", 0)
            usable = perimeter - aisle_count * tier.get("aisle_width_mm", 0)
            bays = aisle_count + 1
            seats_per_bay = math.floor((usable / bays) / tier["seat_pitch_mm"] + 0.001 / tier["seat_pitch_mm"])
            total += seats_per_bay * bays
        capacity_by_tier.append(total)
    return sum(capacity_by_tier), capacity_by_tier


class StadiumOvalBowlContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        cls.request = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
        cls.planner = PLANNER_PATH.read_text(encoding="utf-8")
        cls.program = PROGRAM_PATH.read_text(encoding="utf-8")

    def test_request_and_fixture_are_typed_and_versioned(self):
        self.assertEqual(self.schema["$id"], "nextai.stadium-oval-bowl-request.v1")
        self.assertEqual(self.request["schema_version"], self.schema["$id"])
        self.assertFalse(self.schema["additionalProperties"])
        self.assertEqual(len(self.request["tiers"]), 2)
        self.assertGreaterEqual(self.request["inner_semimajor_axis_mm"],
                                self.request["inner_semiminor_axis_mm"])

    def test_pitch_is_enclosed_and_capacity_is_independently_reproducible(self):
        pitch = self.request["field_of_play"]
        self.assertGreater(self.request["inner_semimajor_axis_mm"], pitch["length_mm"] / 2)
        self.assertGreater(self.request["inner_semiminor_axis_mm"], pitch["width_mm"] / 2)
        total, by_tier = fixture_capacity(self.request)
        self.assertEqual(by_tier, [16272, 13002])
        self.assertEqual(total, 29274)
        self.assertGreaterEqual(total, self.request["target_spectator_capacity"])

    def test_geometry_is_analytic_and_curve_sampling_is_only_for_site_fit(self):
        for token in (
            "ellipse_annulus_band",
            "exact_parametric_geometry = true",
            "EllipseCircumference",
            "Ramanujan",
            "EllipseSampleCount",
            "PolygonInsideSite",
            "curveTolerance",
            "front_of_bowl_transition",
            "front_of_bowl_transition_area_m2",
            "inter_tier_landing_area_m2",
            "EllipseAnnulusArea",
            "inter_tier_landings",
            "CANDIDATE_BLOCKED_BY_SITE_ENVELOPE",
            "CANDIDATE_REQUIRES_CAPACITY_REDESIGN",
        ):
            self.assertIn(token, self.planner)

    def test_planner_stays_review_only_and_non_structural(self):
        for token in (
            "mutation_permitted = false",
            "structural_design_performed = false",
            "code_compliance_status = \"NOT_ASSESSED\"",
            "sightline_status = \"NOT_ASSESSED\"",
            "accessible seating quotas",
            "never publishes or mutates the canonical building model",
        ):
            self.assertIn(token, self.planner)

    def test_local_mcp_tool_and_reasoning_route_are_registered(self):
        self.assertIn('name = "nextai.plan_stadium_oval_bowl"', self.program)
        self.assertIn("StadiumOvalBowlPlanner.Plan(", self.program)
        self.assertIn("call nextai.plan_stadium_oval_bowl", self.program)
        self.assertIn("Do not translate an oval or horseshoe request into four stands", self.program)


if __name__ == "__main__":
    unittest.main()
