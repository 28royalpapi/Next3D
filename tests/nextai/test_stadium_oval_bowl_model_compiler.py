from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COMPILER = ROOT / "apps" / "NextAI.McpServer" / "StadiumOvalBowlModelCompiler.cs"
PROGRAM = ROOT / "apps" / "NextAI.McpServer" / "Program.cs"
COMPONENT_CATALOGUE = ROOT / "architecture" / "components" / "architectural-component-profiles.v1.json"
V2_SCHEMA = ROOT / "adapters" / "universal-host" / "architectural-building-model.v2.schema.json"


class StadiumOvalBowlModelCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.compiler = COMPILER.read_text(encoding="utf-8")
        cls.program = PROGRAM.read_text(encoding="utf-8")
        cls.components = json.loads(COMPONENT_CATALOGUE.read_text(encoding="utf-8"))
        cls.schema = json.loads(V2_SCHEMA.read_text(encoding="utf-8"))

    def test_compiler_emits_true_curved_v2_geometry_using_rational_nurbs(self):
        self.assertIn('kind = "nurbs"', self.compiler)
        self.assertIn("QuarterArcWeight", self.compiler)
        self.assertIn("control_points_mm", self.compiler)
        self.assertIn("weights", self.compiler)
        self.assertIn("EllipseGeometry", self.compiler)
        self.assertIn("BandGeometry", self.compiler)

    def test_v2_preview_includes_field_rows_transition_concourse_and_seat_arrays(self):
        for token in (
            'space_type = "field_of_play"',
            'space_type = "spectator_seating_row"',
            'space_type = "spectator_distribution_ring"',
            'space_type = "inter_tier_spectator_distribution"',
            'space_type = "spectator_concourse"',
            'component_profile_id = "stadium_seating_array"',
            "seat_elevation_mm = seatElevation",
        ):
            self.assertIn(token, self.compiler)
        self.assertIn("component_instances = seatingComponents", self.compiler)

    def test_compiler_clones_plan_json_before_returning_and_preserves_unresolved_gate(self):
        self.assertIn("planDocument.RootElement.Clone()", self.compiler)
        self.assertIn('planning_disposition = "requires_clarification"', self.compiler)

    def test_v2_overlap_validation_checks_both_polygon_hole_sets(self):
        validator = (ROOT / "apps" / "NextAI.McpServer" /
                     "ArchitecturalBuildingModelV2Validator.cs").read_text(encoding="utf-8")
        self.assertIn("PointInComponent", validator)
        self.assertIn("component.Holes.All", validator)
        self.assertIn("PointInComponent(p, x, tolerance) && PointInComponent(p, y, tolerance)", validator)
        self.assertIn("PointInComponent(p, y, tolerance) && PointInComponent(p, x, tolerance)", validator)

    def test_compiler_calls_the_real_building_model_v2_validator(self):
        self.assertIn("ArchitecturalBuildingModelV2Validator.Validate(modelJson)", self.compiler)
        self.assertIn("PASS_GEOMETRY_AND_SEMANTIC_CONTRACT", self.compiler)
        self.assertIn("PREVIEW_MODEL_VALIDATED_READY_FOR_REVIEW", self.compiler)
        self.assertIn("PREVIEW_MODEL_FAILED_VALIDATION", self.compiler)

    def test_preview_is_read_only_and_preserves_unresolved_architectural_gates(self):
        for token in (
            "mutation_permitted = false",
            'project_publication_status = "NOT_PUBLISHED"',
            "sightlines_and_C_values",
            "egress_and_crowd_flow",
            "stadium.accessibility",
            "stadium.public_facilities_and_services",
            "structural_design_performed = false",
        ):
            self.assertIn(token, self.compiler)

    def test_seating_array_has_a_registered_non_statutory_component_profile(self):
        self.assertEqual(self.components["profile_count"], len(self.components["profiles"]))
        profile = next(p for p in self.components["profiles"]
                       if p["profile_id"] == "stadium_seating_array")
        self.assertEqual(profile["component_type"], "furniture")
        self.assertFalse(profile["statutory"])
        self.assertTrue(profile["requires_project_confirmation"])
        self.assertIn("seat_elevation_mm", profile["parameters"])
        self.assertTrue(any("sightlines" in value.lower() for value in profile["unresolved"]))
        self.assertIn("furniture", self.schema["$defs"]["componentInstance"]["properties"]["component_type"]["enum"])

    def test_preview_tool_is_registered_and_does_not_publish_the_project(self):
        self.assertIn('name = "nextai.preview_stadium_oval_bowl_building_model_v2"', self.program)
        self.assertIn("StadiumOvalBowlModelCompiler.Preview(", self.program)
        self.assertIn("review-only candidate", self.program)


if __name__ == "__main__":
    unittest.main(verbosity=2)
