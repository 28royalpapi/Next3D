from __future__ import annotations

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
SERVICE = ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalBriefIntakeService.cs"
PROGRAM = ROOT / "apps" / "NextAI.McpServer" / "Program.cs"
WORKFLOW = ROOT / ".github" / "workflows" / "nextai-architectural-brief-intake.yml"
SCHEMA = ROOT / "schemas" / "nextai-architectural-design-brief.v1.schema.json"


class ArchitecturalBriefIntakeContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.service = SERVICE.read_text(encoding="utf-8")
        cls.program = PROGRAM.read_text(encoding="utf-8")
        cls.workflow = WORKFLOW.read_text(encoding="utf-8")
        cls.schema = __import__("json").loads(SCHEMA.read_text(encoding="utf-8"))

    def test_versioned_brief_schema_covers_global_style_context_and_venue_geometry(self):
        self.assertEqual(self.schema["$id"], "nextai.architectural-design-brief.v1")
        self.assertFalse(self.schema["additionalProperties"])
        props = self.schema["properties"]
        self.assertTrue({
            "building_use", "project", "site", "levels", "rooms", "entry",
            "design_preferences", "environmental_context", "accessibility_needs", "venue"
        }.issubset(props))
        design = props["design_preferences"]["properties"]
        self.assertTrue({
            "architectural_character", "form_preferences", "design_reference_precedents",
            "design_fidelity", "regional_cultural_context", "material_craft_preferences",
            "preserve_features", "reinterpret_features", "avoid_features", "unresolved_features"
        }.issubset(design))
        venue = props["venue"]["properties"]
        self.assertTrue({
            "venue_type", "sport_ids", "field_of_play", "target_spectator_capacity",
            "stand_configuration", "inner_semimajor_axis_mm", "inner_semiminor_axis_mm",
            "tiers", "concourse_depth_mm", "curve_tolerance_mm"
        }.issubset(venue))
        policy = self.schema["x-nextai-policy"]
        self.assertIn("must not be used to infer", policy["no_inferred_defaults"])
        self.assertIn("not code-compliant", policy["regulatory_separation"])

    def test_brief_schema_is_served_by_the_local_mcp_contract(self):
        schema_service = (ROOT / "apps" / "NextAI.McpServer" /
                          "ArchitecturalDesignBriefSchema.cs").read_text(encoding="utf-8")
        project = (ROOT / "apps" / "NextAI.McpServer" /
                   "NextAI.McpServer.csproj").read_text(encoding="utf-8")
        self.assertIn("NextAI.McpServer.nextai-architectural-design-brief.v1.schema.json", schema_service)
        self.assertIn("nextai-architectural-design-brief.v1.schema.json", project)
        self.assertIn('name = "nextai.get_architectural_design_brief_schema"', self.program)
        self.assertIn("ArchitecturalDesignBriefSchema.Get()", self.program)
        self.assertIn("first retrieve nextai.get_architectural_design_brief_schema", self.program)

    def test_brief_assessor_is_a_read_only_mcp_tool(self):
        self.assertIn('name = "nextai.assess_architectural_design_brief"', self.program)
        self.assertIn('ArchitecturalBriefIntakeService.Assess(', self.program)
        self.assertIn('brief_json = new { type = "string"', self.program)
        self.assertIn("geometry_created = false", self.service)
        self.assertIn("project_mutated = false", self.service)
        self.assertIn("mutation_permitted = false", self.service)

    def test_concept_planning_and_code_aware_review_are_separate_gates(self):
        self.assertIn("can_begin_concept_planning", self.service)
        self.assertIn("can_begin_code_aware_review", self.service)
        self.assertIn("BLOCKED_PENDING_REGULATORY_BASIS", self.service)
        self.assertIn("A missing code edition blocks code-aware review, not an explicitly labelled early concept", self.program)

    def test_user_questions_cover_the_major_architectural_inputs(self):
        for question_id in (
            "BUILDING_USE",
            "SITE_BOUNDARY",
            "SITE_ORIENTATION",
            "STOREY_AND_LEVEL_SCHEDULE",
            "LEVEL_ELEVATIONS",
            "ROOM_SCHEDULE",
            "ROOM_FUNCTIONS",
            "ROOM_AREAS",
            "ROOM_LEVEL_ASSIGNMENTS",
            "MIXED_USE_ZONING",
            "ENTRY_AND_APPROACH",
            "LEVEL_CIRCULATION_ORIGINS",
            "ARCHITECTURAL_CHARACTER",
            "ARCHITECTURAL_PRECEDENTS_AND_FIDELITY",
            "SITE_ENVIRONMENT",
            "ACCESSIBILITY_NEEDS",
            "SPORTS_VENUE_TYPE_AND_ACTIVITY",
            "STADIUM_FIELD_AND_SPECTATOR_BRIEF",
            "STADIUM_OVAL_BOWL_GEOMETRY_AND_SEATING_BRIEF",
            "REGULATORY_BASIS",
        ):
            self.assertIn('"' + question_id + '"', self.service)

    def test_brief_gate_accepts_freeform_geometry_intent_without_defaulting_to_rectangles(self):
        self.assertIn("regular polygons, radial forms, courtyards, wings, curves, freeform geometry", self.service)
        self.assertIn("regular polygons, triangles, pentagons, hexagons, radial/courtyard forms, curved or freeform geometry", self.program)

    def test_sports_venues_require_typed_activity_and_stadium_geometry_inputs(self):
        self.assertIn('buildingUse, "sports_recreation"', self.service)
        self.assertIn('venueType.Contains("stadium"', self.service)
        self.assertIn("venue.field_of_play.length_mm", self.service)
        self.assertIn("venue.target_spectator_capacity", self.service)
        self.assertIn("NextAI must not assume that every sports project is a football stadium", self.service)
        self.assertIn('standConfiguration.Contains("elliptical"', self.service)
        self.assertIn("STADIUM_OVAL_BOWL_GEOMETRY_AND_SEATING_BRIEF", self.service)
        self.assertIn("inner_semimajor_axis_mm", self.service)
        self.assertIn("venue.curve_tolerance_mm", self.service)

    def test_style_intent_requires_reference_fidelity_and_cultural_context(self):
        self.assertIn("A country is not a style", self.service)
        self.assertIn("ARCHITECTURAL_PRECEDENTS_AND_FIDELITY", self.service)
        self.assertIn("design_reference_precedents", self.service)
        self.assertIn("design_fidelity", self.service)
        self.assertIn("regional_cultural_context", self.service)
        self.assertIn("Do not infer climate or site measurements", self.service)

    def test_mcp_runtime_tests_partial_concept_ready_and_mixed_use_briefs(self):
        self.assertIn("NEXT3D_PARTIAL_BRIEF_ASKS_FOCUSED_QUESTIONS=PASS", self.workflow)
        self.assertIn("NEXT3D_CONCEPT_READINESS_SEPARATE_FROM_CODE_APPROVAL=PASS", self.workflow)
        self.assertIn("NEXT3D_MIXED_USE_ZONE_ASSIGNMENT_REQUIRED=PASS", self.workflow)
        self.assertIn("NEXT3D_ARCHITECTURAL_BRIEF_INTAKE_RUNTIME=PASS", self.workflow)


if __name__ == "__main__":
    unittest.main()
