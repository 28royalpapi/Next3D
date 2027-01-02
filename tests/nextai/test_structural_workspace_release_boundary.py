from __future__ import annotations

import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
PROGRAM = ROOT / "apps" / "NextAI.McpServer" / "Program.cs"
CONTRACT = ROOT / "apps" / "NextAI.McpServer" / "StructuralDesignContract.cs"
BIMCRAFT_SERVICE = ROOT / "apps" / "NextAI.Desktop" / "BIMCraftMcpService.cs"
METHOD_LIBRARY = ROOT / "training" / "nextai" / "operator_phase3" / "structural_calculation_method_library.v1.json"
README = ROOT / "README.md"
STRUCTURAL_DOC = ROOT / "apps" / "NextAI" / "STRUCTURAL_DESIGN.md"
WORKSPACE_XAML = ROOT / "apps" / "NextAI.Desktop" / "MainWindow.xaml"
WORKSPACE_CODE = ROOT / "apps" / "NextAI.Desktop" / "MainWindow.xaml.cs"
CAPABILITY_MATRIX = ROOT / "docs" / "next-ai" / "CAPABILITY_MATRIX.md"
DESKTOP_README = ROOT / "apps" / "NextAI.Desktop" / "README.md"
AUTOCAD_DISPATCHER = ROOT / "adapters" / "autocad" / "NextAI.AutoCAD" / "AutoCADNativeToolDispatcher.cs"
REVIT_DISPATCHER = ROOT / "adapters" / "revit" / "NextAI.Revit" / "RevitNativeToolDispatcher.cs"
FREECAD_DISPATCHER = ROOT / "adapters" / "freecad" / "NextAIWorkbench" / "native_action_dispatcher.py"
REVIT_FLOORPLAN = ROOT / "adapters" / "revit" / "NextAI.Revit" / "FloorPlanBuilder.cs"
FREECAD_FLOORPLAN = ROOT / "adapters" / "freecad" / "NextAIWorkbench" / "floorplan_builder.py"


class StructuralWorkspaceReleaseBoundaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.program = PROGRAM.read_text(encoding="utf-8")
        cls.contract = CONTRACT.read_text(encoding="utf-8")
        cls.bimcraft_service = BIMCRAFT_SERVICE.read_text(encoding="utf-8")
        cls.method_library = json.loads(METHOD_LIBRARY.read_text(encoding="utf-8"))
        cls.readme = README.read_text(encoding="utf-8")
        cls.structural_doc = STRUCTURAL_DOC.read_text(encoding="utf-8")
        cls.workspace_xaml = WORKSPACE_XAML.read_text(encoding="utf-8")
        cls.workspace_code = WORKSPACE_CODE.read_text(encoding="utf-8")
        cls.capability_matrix = CAPABILITY_MATRIX.read_text(encoding="utf-8")
        cls.desktop_readme = DESKTOP_README.read_text(encoding="utf-8")
        cls.autocad_dispatcher = AUTOCAD_DISPATCHER.read_text(encoding="utf-8")
        cls.revit_dispatcher = REVIT_DISPATCHER.read_text(encoding="utf-8")
        cls.freecad_dispatcher = FREECAD_DISPATCHER.read_text(encoding="utf-8")
        cls.revit_floorplan = REVIT_FLOORPLAN.read_text(encoding="utf-8")
        cls.freecad_floorplan = FREECAD_FLOORPLAN.read_text(encoding="utf-8")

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

    def test_structural_runtime_requires_exact_admitted_method_pack_before_drawing_intent(self):
        self.assertIn("LoadMethodPackRegistry()", self.contract)
        self.assertIn("FindAdmittedMethodPack", self.contract)
        self.assertIn("method_pack_sha256", self.contract)
        self.assertIn("MethodCheckResolvesToPack", self.contract)
        self.assertIn("structural_drawing_intent_permitted = errors.Count == 0", self.contract)
        self.assertIn("method_library = MethodLibrarySummary()", self.contract)
        self.assertIn("unspecified_project_numerical_design_permitted = false", self.contract)
        self.assertIn("requires_exact_project_code_profile_standard_edition_national_annex_id_and_edition_member_family_and_pack_sha256_lookup", self.contract)
        self.assertEqual(self.method_library["method_packs"], [])
        self.assertIn("no admitted verified normative method pack", self.contract.lower())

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

    def test_bimcraft_raw_script_tool_is_not_exposed_as_a_generic_native_action(self):
        start = self.bimcraft_service.index("private IReadOnlyList<object> BuildLiveNativeTools()")
        end = self.bimcraft_service.index("private ", start + len("private IReadOnlyList<object> BuildLiveNativeTools()"))
        catalog_builder = self.bimcraft_service[start:end]
        self.assertNotIn('"script"', catalog_builder)
        self.assertIn('CallTool("script", new { text = script, atomic = true, dry_run = true })', self.bimcraft_service)
        self.assertIn("BIMCraft's live MCP server does not advertise required tool", self.bimcraft_service)

    def test_bimcraft_blocks_all_direct_structural_creation_and_reinforcement_commands(self):
        guard = self.bimcraft_service.index("RejectDeferredStructuralOperation(commandId, parameters);")
        execute = self.bimcraft_service.index('CallTool("execute", arguments.Clone())')
        self.assertLess(guard, execute)
        for command in (
            '"beam"', '"structural_column"', '"footing"', '"strip_footing"',
            '"rebar"', '"reinforce"', '"reinforcement_preset"', '"rebar_detail"',
        ):
            self.assertIn(command, self.bimcraft_service)
        self.assertIn('HasTrueProperty(parameters, "structural")', self.bimcraft_service)
        self.assertIn('"structural"', self.bimcraft_service)
        self.assertIn("Structural member types and their parameters cannot be created, changed or deleted", self.bimcraft_service)

    def test_bimcraft_checks_structural_targets_before_generic_native_element_edits(self):
        guard = self.bimcraft_service.index("RejectStructuralTargetMutation(commandId, parameters);")
        execute = self.bimcraft_service.index('CallTool("execute", arguments.Clone())')
        self.assertLess(guard, execute)
        self.assertIn("StructuralTargetMutationCommands", self.bimcraft_service)
        self.assertIn('CallTool("query_elements", new { })', self.bimcraft_service)
        self.assertIn("The selected BIMCraft element is structural", self.bimcraft_service)
        self.assertIn("could not classify every target", self.bimcraft_service)

    def test_bimcraft_internal_architectural_script_builder_applies_same_structural_gate(self):
        marker = "RejectDeferredStructuralOperation(commandId, parameters.RootElement);"
        self.assertIn(marker, self.bimcraft_service)
        script_guard = self.bimcraft_service.index(marker)
        live_script = self.bimcraft_service.index("private void ValidateLiveBimCraftScript")
        self.assertGreater(script_guard, live_script)

    def test_no_code_verified_calculation_is_claimed_without_an_admitted_method_pack(self):
        self.assertEqual(self.method_library["method_packs"], [])
        self.assertIn("zero admitted verified method packs", self.readme)
        self.assertIn("zero admitted verified method packs", self.structural_doc)

    def test_desktop_ui_and_capability_docs_explain_workspace_architecture_boundary(self):
        self.assertIn("ARCHITECTURE HOST", self.workspace_xaml)
        self.assertIn("Structural design stays in the NextAI workspace", self.workspace_xaml)
        self.assertIn("four architecture integrations", self.workspace_xaml)
        self.assertIn("Structural design requests stay in the standalone NextAI workspace", self.workspace_code)
        self.assertIn("Native structural member creation, structural drawing mutation and reinforcement/rebar editing are disabled/deferred", self.workspace_code)
        self.assertIn("source capability inventory, not a promise", self.capability_matrix)
        self.assertIn("architecture-only native integrations", self.desktop_readme)

    def test_autocad_revit_and_freecad_dispatchers_do_not_expose_structural_create_routes(self):
        forbidden_native_routes = (
            "create_structural_member", "create_structural_column", "create_beam",
            "create_footing", "create_rebar", "create_reinforcement",
            "structural.create_member", "structural.create_rebar",
        )
        for host, source in (
            ("AutoCAD", self.autocad_dispatcher),
            ("Revit", self.revit_dispatcher),
            ("FreeCAD", self.freecad_dispatcher),
        ):
            for route in forbidden_native_routes:
                self.assertNotIn(route, source, f"{host} must not expose {route} in this release")
        self.assertIn("StructuralType.NonStructural", self.revit_floorplan)
        self.assertIn("BuiltInParameter.FLOOR_PARAM_IS_STRUCTURAL", self.revit_floorplan)
        self.assertIn("structuralFlag.Set(0)", self.revit_floorplan)
        self.assertIn("AsInteger() != 0", self.revit_floorplan)
        self.assertIn('"structural_design": "not_included"', self.freecad_floorplan)

    def test_product_documentation_preserves_architecture_integrations_and_defers_native_structure(self):
        for host in ("AutoCAD", "Revit", "FreeCAD", "BIMCraft"):
            self.assertIn(host, self.readme)
            self.assertIn(host, self.structural_doc)
        self.assertIn("architectural integrations", self.readme)
        self.assertIn("deferred and unavailable", self.structural_doc)


if __name__ == "__main__":
    unittest.main(verbosity=2)
