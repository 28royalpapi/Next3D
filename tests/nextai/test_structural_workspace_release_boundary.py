from __future__ import annotations

import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
PROGRAM = ROOT / "apps" / "NextAI.McpServer" / "Program.cs"
CONTRACT = ROOT / "apps" / "NextAI.McpServer" / "StructuralDesignContract.cs"
BIMCRAFT_SERVICE = ROOT / "apps" / "NextAI.Desktop" / "BIMCraftMcpService.cs"
CURRICULUM = ROOT / "training" / "nextai" / "operator_phase3" / "NEXTAI_STRUCTURAL_PLANNING_CURRICULUM.v1.json"
METHOD_LIBRARY = ROOT / "training" / "nextai" / "operator_phase3" / "structural_calculation_method_library.v1.json"
README = ROOT / "README.md"
STRUCTURAL_DOC = ROOT / "apps" / "NextAI" / "STRUCTURAL_DESIGN.md"


class StructuralWorkspaceReleaseBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.program = PROGRAM.read_text(encoding="utf-8")
        cls.contract = CONTRACT.read_text(encoding="utf-8")
        cls.bimcraft_service = BIMCRAFT_SERVICE.read_text(encoding="utf-8")
        cls.curriculum = json.loads(CURRICULUM.read_text(encoding="utf-8"))
        cls.method_library = json.loads(METHOD_LIBRARY.read_text(encoding="utf-8"))
        cls.readme = README.read_text(encoding="utf-8")
        cls.structural_doc = STRUCTURAL_DOC.read_text(encoding="utf-8")

    def test_structural_workflow_is_owned_by_the_standalone_workspace(self):
        self.assertIn('execution_surface = "nextai_standalone_workspace"', self.contract)
        self.assertIn("structural_native_host_execution_available = false", self.contract)
        self.assertIn("deferred_native_structural_execution_hosts", self.contract)
        self.assertIn('"nextai_workspace"', self.contract)

    def test_structural_drawing_intent_tool_has_no_native_host_parameter(self):
        start = self.program.index('name = "nextai.prepare_structural_drawing_intent"')
        end = self.program.index("annotations =", start)
        tool = self.program[start:end]
        self.assertNotIn("host =", tool)
        self.assertIn("standalone NextAI workspace", tool)
        self.assertIn("must never be routed", tool)
        self.assertIn(
            "StructuralDesignContract.PrepareWorkspaceDrawingIntent",
            self.program,
        )
        self.assertNotIn("PrepareNativeDrawingIntent", self.program)

    def test_workspace_intent_cannot_authorize_native_structural_mutation(self):
        self.assertIn("workspace_structural_drawing_intent_prepared", self.contract)
        self.assertIn('target_surface = "nextai_standalone_workspace"', self.contract)
        self.assertIn("native_host_execution_available = false", self.contract)
        self.assertIn("native_mutation_permitted = false", self.contract)
        self.assertIn("Do not compile it into or submit it to any native host action sequence", self.contract)

    def test_bimcraft_rebar_mutation_is_rejected_before_live_execute(self):
        marker = 'if (string.Equals(commandId, "rebar_detail", StringComparison.OrdinalIgnoreCase))'
        guard = self.bimcraft_service.index(marker)
        execute = self.bimcraft_service.index('CallTool("execute", arguments.Clone())')
        self.assertLess(guard, execute)
        self.assertIn("deferred in this NextAI release", self.bimcraft_service)
        self.assertIn("architectural native commands remain available", self.bimcraft_service)

    def test_training_curriculum_does_not_teach_four_host_structural_mutation(self):
        boundary = self.curriculum["current_release_execution_boundary"]
        self.assertEqual(boundary["structural_execution_surface"], "nextai_standalone_workspace_only")
        self.assertFalse(boundary["native_structural_execution_available"])
        self.assertTrue(boundary["training_must_not_teach_native_structural_mutation"])
        self.assertNotIn("four_host_native_structural_drawing_plan", self.curriculum["task_families"])
        self.assertIn("workspace_structural_drawing_intent", self.curriculum["task_families"])

    def test_no_code_verified_calculation_is_claimed_without_an_admitted_method_pack(self):
        self.assertEqual(self.method_library["method_packs"], [])
        self.assertIn("zero admitted verified method packs", self.readme)
        self.assertIn("zero admitted verified method packs", self.structural_doc)

    def test_product_documentation_preserves_architecture_integrations_and_defers_native_structure(self):
        for host in ("AutoCAD", "Revit", "FreeCAD", "BIMCraft"):
            self.assertIn(host, self.readme)
            self.assertIn(host, self.structural_doc)
        self.assertIn("architectural integrations", self.readme)
        self.assertIn("deferred and unavailable", self.structural_doc)


if __name__ == "__main__":
    unittest.main(verbosity=2)
