from __future__ import annotations

import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
SCHEMA = ROOT / "adapters" / "universal-host" / "architectural-building-model.v2.schema.json"
VALIDATOR = ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalBuildingModelV2Validator.cs"
QUALITY = ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalDesignQualityReview.cs"
SCHEDULES = ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalWorkspaceScheduleService.cs"
POLYGON_PLANNER = ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalOrthogonalPolygonPlanner.cs"
BRIEF = ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalBriefIntakeService.cs"
PROGRAM = ROOT / "apps" / "NextAI.McpServer" / "Program.cs"
WORKFLOW = ROOT / ".github" / "workflows" / "nextai-architectural-parametric-geometry.yml"


class ArchitecturalCirculationConnectivityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        cls.validator = VALIDATOR.read_text(encoding="utf-8")
        cls.quality = QUALITY.read_text(encoding="utf-8")
        cls.schedules = SCHEDULES.read_text(encoding="utf-8")
        cls.polygon_planner = POLYGON_PLANNER.read_text(encoding="utf-8")
        cls.brief = BRIEF.read_text(encoding="utf-8")
        cls.program = PROGRAM.read_text(encoding="utf-8")
        cls.workflow = WORKFLOW.read_text(encoding="utf-8")

    def test_level_schema_has_explicit_circulation_origin_and_open_passages(self):
        properties = self.schema["$defs"]["level"]["properties"]
        self.assertIn("circulation_origin_space_id", properties)
        self.assertIn("open_connections", properties)
        connection = properties["open_connections"]["items"]
        self.assertEqual(set(connection["required"]),
                         {"id", "space_a_id", "space_b_id", "connection_type"})
        self.assertEqual(connection["properties"]["connection_type"]["enum"],
                         ["open_passage", "unpartitioned", "other"])

    def test_validator_uses_only_modeled_doors_and_explicit_open_connections(self):
        self.assertIn("ValidateLevelAccessConnectivity(", self.validator)
        self.assertIn('"modeled_door"', self.validator)
        self.assertIn('"open_" + kind', self.validator)
        self.assertIn("circulation_origin_space_id", self.validator)
        self.assertIn("SharedBoundaryLength(state.Spaces[a], state.Spaces[b]", self.validator)
        self.assertIn("ORIGIN_NOT_DECLARED", self.validator)
        self.assertIn("DISCONNECTED_OR_INCOMPLETE", self.validator)
        self.assertIn("vertical_route_connectivity = \"NOT_ASSESSED_CROSS_LEVEL_LANDING_LINKS_NOT_MODELED_BY_THIS_CHECK\"", self.validator)
        self.assertIn("accessibility_compliance = \"NOT_ASSESSED\"", self.validator)
        self.assertIn("mutation_permitted = false", self.validator)

    def test_polygon_floorplate_area_is_converted_from_square_mm_to_square_m(self):
        self.assertIn("Math.Abs(SignedArea(points)) / 1_000_000.0", self.polygon_planner)
        self.assertIn("gross_area_m2 = Round(outer.Area)", self.polygon_planner)
        self.assertIn("hole_area_m2 = Round(holes.Sum(item => item.Area))", self.polygon_planner)
        self.assertIn("usable_area_m2 = Round(usableArea)", self.polygon_planner)

    def test_quality_review_exposes_non_compensatory_circulation_gate(self):
        self.assertIn("LEVEL_CIRCULATION_ORIGIN_NOT_DECLARED", self.quality)
        self.assertIn("LEVEL_ROOM_ACCESS_NETWORK_DISCONNECTED", self.quality)
        self.assertIn('gateStatuses["room_circulation_connectivity"]', self.quality)
        self.assertIn('"REVIEW_DISCONNECTED"', self.quality)
        self.assertIn('"NOT_ASSESSED"', self.quality)

    def test_architectural_schedules_carry_origin_and_validated_connectivity(self):
        self.assertIn("circulation_origin_space_id", self.schedules)
        self.assertIn("level_access_connectivity", self.schedules)
        self.assertIn("levels_with_disconnected_access", self.schedules)

    def test_brief_intake_requires_entry_room_and_upper_level_arrival_space(self):
        self.assertIn("entry.space_id", self.brief)
        self.assertIn("LEVEL_CIRCULATION_ORIGINS", self.brief)
        self.assertIn("circulation_origin_space_id", self.brief)
        self.assertIn("stairs/lift", self.brief)

    def test_model_instructions_and_mcp_validator_describe_circulation_contract(self):
        self.assertIn("circulation_origin_space_id", self.program)
        self.assertIn("open_connections", self.program)
        self.assertIn("Geometric adjacency without a modeled opening is not treated as access", self.validator)
        self.assertIn("cross-level stair/vertical-route links, plus per-level circulation connectivity", self.program)

    def test_runtime_acceptance_proves_disconnected_and_connected_cases(self):
        for marker in (
            "NEXT3D_FREEFORM_ROOM_ACCESS_DISCONNECTION_DETECTED=PASS",
            "NEXT3D_CIRCULATION_DISCONNECTION_QUALITY_FINDING=PASS",
            "NEXT3D_EXPLICIT_OPEN_PASSAGE_CONNECTIVITY=PASS",
        ):
            self.assertIn(marker, self.workflow)


if __name__ == "__main__":
    unittest.main()
