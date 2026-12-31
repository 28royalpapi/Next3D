from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PHASE3 = ROOT / "training" / "nextai" / "operator_phase3"
MCP_PROGRAM = ROOT / "apps" / "NextAI.McpServer" / "Program.cs"
MCP_PROJECT = ROOT / "apps" / "NextAI.McpServer" / "NextAI.McpServer.csproj"
CATALOG = ROOT / "apps" / "NextAI.McpServer" / "EngineeringPlaybookCatalog.cs"


class SharedEngineeringPlaybookTests(unittest.TestCase):
    def test_every_discipline_playbook_is_installed_as_a_system_resource(self):
        cross = json.loads((PHASE3 / "NEXTAI_CROSS_DISCIPLINE_DRAWING_CURRICULUM.v1.json").read_text(encoding="utf-8"))
        structural = json.loads((PHASE3 / "NEXTAI_STRUCTURAL_PLANNING_CURRICULUM.v1.json").read_text(encoding="utf-8"))
        codes = json.loads((PHASE3 / "engineering_discipline_code_profiles.v1.json").read_text(encoding="utf-8"))
        native = json.loads((PHASE3 / "nested_native_tool_contracts.v1.json").read_text(encoding="utf-8"))

        self.assertIn("architecture", cross)
        self.assertIn("electrical", cross)
        self.assertIn("plumbing", cross)
        self.assertIn("hvac_mechanical_services", cross)
        self.assertIn("mechanical_components", cross)
        self.assertIn("shared_verification", cross)
        self.assertIn("local_model_responsibilities", structural)
        self.assertIn("external_model_responsibilities", structural)
        self.assertIn("supported_disciplines", codes)
        self.assertIn("contracts", native)

    def test_mcp_resource_is_independent_of_model_weights_and_exposed_to_any_reasoner(self):
        source = CATALOG.read_text(encoding="utf-8")
        program = MCP_PROGRAM.read_text(encoding="utf-8")
        project = MCP_PROJECT.read_text(encoding="utf-8")
        self.assertIn("requires_nextai_model_weights = false", source)
        self.assertIn("reasoning_mode_independent = true", source)
        self.assertIn('"nextai.get_engineering_playbook" => EngineeringPlaybookCatalog.Get', program)
        self.assertIn('name = "nextai.get_engineering_playbook"', program)
        self.assertIn("external model", program.lower())
        for resource in (
            "NEXTAI_CROSS_DISCIPLINE_DRAWING_CURRICULUM.v1.json",
            "NEXTAI_STRUCTURAL_PLANNING_CURRICULUM.v1.json",
            "engineering_discipline_code_profiles.v1.json",
            "nested_native_tool_contracts.v1.json",
        ):
            self.assertIn(resource, project)
            self.assertIn(resource, source)

    def test_structural_playbook_keeps_calculation_and_approval_with_external_roles(self):
        structural = json.loads((PHASE3 / "NEXTAI_STRUCTURAL_PLANNING_CURRICULUM.v1.json").read_text(encoding="utf-8"))
        local = " ".join(structural["local_model_responsibilities"]).lower()
        external = " ".join(structural["external_model_responsibilities"]).lower()
        self.assertIn("external calculation requests", local)
        self.assertIn("independent engineering review", local)
        self.assertIn("perform requested structural analysis/calculation", external)
        self.assertIn("never self-approve", external)
        self.assertIn("do not train it to calculate", structural["training_role"].lower())

    def test_architectural_playbook_preserves_hosted_opening_and_edit_invariants(self):
        cross = json.loads((PHASE3 / "NEXTAI_CROSS_DISCIPLINE_DRAWING_CURRICULUM.v1.json").read_text(encoding="utf-8"))
        architecture = cross["architecture"]
        self.assertIn("hosted openings remain attached to the intended wall", architecture["topology_invariants"])
        self.assertIn("resize_existing_window", architecture["editing_tasks"])
        self.assertIn("multiple independent source and native cues", architecture["recognition"]["rule"])


if __name__ == "__main__":
    unittest.main()
