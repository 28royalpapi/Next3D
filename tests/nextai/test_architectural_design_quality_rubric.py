from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CATALOGUE = ROOT / "architecture" / "design-quality" / "assessment-rubric.v1.json"
SCHEMA = ROOT / "schemas" / "nextai-architectural-design-quality-rubric.v1.schema.json"
SERVICE = ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalDesignQualityRubric.cs"
PROGRAM = ROOT / "apps" / "NextAI.McpServer" / "Program.cs"
PROJECT = ROOT / "apps" / "NextAI.McpServer" / "NextAI.McpServer.csproj"


class ArchitecturalDesignQualityRubricTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalogue = json.loads(CATALOGUE.read_text(encoding="utf-8"))
        cls.schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        cls.service = SERVICE.read_text(encoding="utf-8")
        cls.program = PROGRAM.read_text(encoding="utf-8")
        cls.project = PROJECT.read_text(encoding="utf-8")

    def test_rubric_is_versioned_and_schema_aligned(self):
        self.assertEqual(self.catalogue["schema_version"], "nextai.architectural-design-quality-rubric.v1")
        self.assertEqual(self.schema["$id"], self.catalogue["schema_version"])
        self.assertEqual(self.catalogue["catalogue_status"],
                         "design_review_guidance_not_a_code_or_approval_standard")
        self.assertEqual(len(self.catalogue["checks"]), 26)
        self.assertEqual(len({x["check_id"] for x in self.catalogue["checks"]}), 26)

    def test_rubric_covers_major_architectural_quality_dimensions(self):
        ids = {x["check_id"] for x in self.catalogue["checks"]}
        self.assertTrue({
            "design_intent_fidelity", "functional_programme_completeness",
            "room_adjacency_logic", "public_private_service_zoning",
            "circulation_and_wayfinding", "inclusive_accessibility",
            "egress_and_fire_strategy", "daylight_and_sunlight",
            "natural_ventilation_and_air", "thermal_comfort_and_climate",
            "geometry_and_spatial_integrity", "area_and_capacity_budget",
            "furniture_equipment_and_clearance", "vertical_circulation_and_level_change",
            "structure_interface_readiness", "building_services_coordination",
            "material_and_craft_integrity", "maintenance_and_lifecycle",
            "site_context_and_public_realm", "adaptability_and_resilience",
            "security_and_safeguarding", "construction_and_phasing",
        }.issubset(ids))

    def test_non_compensatory_gates_and_unknown_regulatory_states(self):
        self.assertIn("Do not calculate a compensating weighted score",
                      self.catalogue["decision_policy"])
        self.assertEqual(set(self.catalogue["assessment_statuses"]),
                         {"PASS", "FAIL", "UNKNOWN", "NOT_APPLICABLE"})
        checks = {x["check_id"]: x for x in self.catalogue["checks"]}
        self.assertEqual(checks["geometry_and_spatial_integrity"]["gate"],
                         "blocking_before_concept_approval")
        self.assertEqual(checks["egress_and_fire_strategy"]["gate"],
                         "specialist_verification_required")
        self.assertFalse(any(x["statutory"] for x in self.catalogue["checks"]))
        for check in self.catalogue["checks"]:
            self.assertTrue(check["required_evidence"])
            self.assertEqual(check["rule_status"],
                             "review_guidance_not_executable_regulatory_rule")

    def test_rubric_is_embedded_and_exposed_through_mcp(self):
        self.assertIn("architectural-design-quality-rubric.v1.json", self.project)
        self.assertIn("NextAI.McpServer.architectural-design-quality-rubric.v1.json",
                      self.service)
        self.assertIn('name = "nextai.get_architectural_design_quality_rubric"', self.program)
        self.assertIn("ArchitecturalDesignQualityRubric.Get()", self.program)
        self.assertIn("do not produce a weighted average", self.program)


if __name__ == "__main__":
    unittest.main(verbosity=2)
