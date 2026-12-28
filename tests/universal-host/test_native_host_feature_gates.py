"""Regression checks for native host feature gates.

These checks ensure a host cannot silently discard unsupported openings after
an approved proposal enters its independent native handoff queue. They are
source-contract tests; actual host GUI/API acceptance is tracked separately.
"""
from pathlib import Path
import json
import re
import unittest


ROOT = Path(__file__).resolve().parents[2]


class NativeHostFeatureGateTests(unittest.TestCase):
    def test_autocad_creates_validated_2d_openings_and_symbols(self):
        source = (ROOT / "adapters/autocad/NextAI.AutoCAD/FloorPlanBuilder.cs").read_text(encoding="utf-8")
        self.assertIn("public List<OpeningSpec> Openings", source)
        self.assertIn('opening.GetProperty("position")', source)
        self.assertIn("ValidateOpeningGeometry(spec, opening, sourceRoom)", source)
        self.assertIn("GetSegmentsWithOpenings(spec)", source)
        self.assertIn("AddOpeningSymbol(modelSpace, tr, spec, opening", source)
        self.assertIn('EnsureLayer(db, tr, "NEXTAI-DOOR-SWINGS"', source)
        self.assertIn('EnsureLayer(db, tr, "NEXTAI-WINDOWS"', source)
        self.assertIn("new Arc(hinge, opening.WidthMm, arcStart, arcEnd)", source)
        self.assertIn("overlap on the same wall", source)
        self.assertIn("Do not redraw closed room rectangles", source)
        self.assertNotIn("MakeRectangle(room.XMm", source)
        self.assertIn("private static bool IsFinite(double value)", source)
        self.assertIn("!IsFinite(opening.WidthMm)", source)
        self.assertIn("!IsFinite(room.XMm)", source)
        self.assertIn("raw.GroupBy(segment =>", source)
        self.assertIn("non-overlapping set of collinear wall segments", source)

    def test_autocad_has_approval_gated_native_mep_schematic_builder(self):
        builder = (ROOT / "adapters/autocad/NextAI.AutoCAD/MEPDrawingBuilder.cs").read_text(encoding="utf-8")
        extension = (ROOT / "adapters/autocad/NextAI.AutoCAD/NextAIExtension.cs").read_text(encoding="utf-8")
        cli = (ROOT / "adapters/universal-host/mep_drawing_cli.py").read_text(encoding="utf-8")
        for token in (
            "coordinated_mep_floor_plan", "approval_required", "not_performed",
            "required_before_construction", "NEXTAI-MEP-ROOM-REFERENCE",
            "E-LIGHTING", "E-POWER", "M-SUPPLY-DUCT", "P-COLD-WATER",
            "public static IReadOnlyDictionary<string, object> Build",
            "userApproved", "RouteSpec", "DeviceSpec",
        ):
            self.assertIn(token, builder)
        self.assertIn('CommandMethod("NEXTAIBUILDMEP")', extension)
        self.assertIn("Approve NextAI MEP schematic", extension)
        self.assertIn("NOT approved for construction", extension)
        self.assertIn("generate_mep_auto_layout", cli)
        self.assertIn("render_mep_svg", cli)
        self.assertIn("approval_required_before_native_host_write", cli)
        self.assertIn('"M-REFRIGERANT"', builder)
        self.assertIn('"P-RAINWATER"', builder)
        helper = (ROOT / "scripts/generate_nextai_mep.ps1").read_text(encoding="utf-8")
        self.assertIn("NEXTAI_PYTHON_PATH", helper)
        self.assertIn("approval_required_before_native_host_write", helper)
        self.assertIn("NEXTAIBUILDMEP", extension)

    def test_autocad_sdk_package_matrix_matches_autodesk_runtime_families(self):
        project = (ROOT / "adapters/autocad/NextAI.AutoCAD/NextAI.AutoCAD.csproj").read_text(encoding="utf-8")
        workflow = (ROOT / ".github/workflows/nextai-building-model-contract.yml").read_text(encoding="utf-8")
        self.assertIn("'$(AutoCADYear)' == '2027' and '$(AutoCADRuntime)' == 'net10'", project)
        for version in ("24.0.0", "24.1.51000", "24.2.0", "24.3.0", "25.0.1", "25.0.2", "25.1.0", "25.1.1", "26.0.0"):
            self.assertIn(version, project)
        self.assertIn('Include="AutoCAD.NET"', project)
        self.assertIn('ExcludeAssets="runtime"', project)
        self.assertIn("ValidateNextAISdkPackageVersion", project)
        self.assertIn("autocad-2014-api-build", workflow)
        self.assertIn("Autodesk_ObjectARX_2014_Win_64_and_32Bit.sfx.exe", workflow)
        self.assertIn("LegacyTargetFramework=net40", workflow)
        self.assertIn("NEXTAI_AUTOCAD_2014_API_COMPILE=PASS", workflow)
        for label in (
            "Build AutoCAD 2021 API with its exact 2021 SDK",
            "Build AutoCAD 2022 API with its exact 2022 SDK",
            "Build AutoCAD 2023 API with its exact 2023 SDK",
            "Build AutoCAD 2024 API with its exact 2024 SDK",
        ):
            self.assertIn(label, workflow)
        for label in (
            "Build AutoCAD 2025 base .NET 8 API",
            "Build AutoCAD 2025 Update 1.4+ .NET 10 API",
            "Build AutoCAD 2026 through Update 1.1 .NET 8 API",
            "Build AutoCAD 2026 Update 1.2+ .NET 10 API",
            "Build AutoCAD 2027 .NET 10 API",
        ):
            self.assertIn(label, workflow)

    def test_revit_target_framework_and_installed_sdk_guards(self):
        current = (ROOT / "adapters/revit/NextAI.Revit/NextAI.Revit.csproj").read_text(encoding="utf-8")
        legacy = (ROOT / "adapters/revit-legacy/NextAI.Revit.Legacy.csproj").read_text(encoding="utf-8")
        for framework in ("net48", "net8.0-windows", "net10.0-windows"):
            self.assertIn(f"<TargetFramework", current)
            self.assertIn(framework, current)
        self.assertIn("ValidateNextAIRevitTarget", current)
        for rule in (
            "2025.5", "2026.5", "Revit 2027 requires the .NET 10",
            "Revit 2021–2024 require the .NET Framework 4.8",
            "RevitAPI.dll", "RevitAPIUI.dll",
        ):
            self.assertIn(rule, current)
        self.assertIn("ValidateNextAILegacyRevitSdk", legacy)
        self.assertIn("$(InstallDir)\\RevitAPI.dll", legacy)
        self.assertIn("$(InstallDir)\\RevitAPIUI.dll", legacy)

    def test_revit_update_detection_and_version_matrix_are_explicit(self):
        build_script = (ROOT / "scripts/build-nextai-windows-addins.ps1").read_text(encoding="utf-8")
        package_script = (ROOT / "scripts/package_nextai_autodesk_addins.py").read_text(encoding="utf-8")
        for year in range(2017, 2028):
            self.assertIn(f'"{year}"', build_script)
        self.assertIn('if ($numbers[$index] -ge 5) { "net10" } else { "net8" }', build_script)
        self.assertIn('"2025": {"net8", "net10"}', package_script)
        self.assertIn('"2026": {"net8", "net10"}', package_script)
        self.assertIn('"2027": {"net10"}', package_script)
        self.assertIn('if int(year) <= 2020 else "NextAI.Revit.NextAIApplication"', package_script)

    def test_shared_designer_uses_host_specific_opening_capability_gates(self):
        source = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        self.assertIn('!string.Equals(_hostId, "autocad", StringComparison.OrdinalIgnoreCase)', source)
        self.assertIn("BIMCraft remains gated until its live native door/window command path passes acceptance.", source)
        self.assertIn("FreeCAD Arch hosted objects and Revit hosted family instances", source)

    def test_revit_preflights_family_types_then_creates_hosted_door_window_instances(self):
        source = (ROOT / "adapters/revit/NextAI.Revit/FloorPlanBuilder.cs").read_text(encoding="utf-8")
        build_start = source.index("public static IReadOnlyDictionary<string, object> Build(")
        transaction_start = source.index("using (Transaction transaction =", build_start)
        preflight = source[build_start:transaction_start]
        self.assertIn("BuiltInCategory.OST_Doors", preflight)
        self.assertIn("BuiltInCategory.OST_Windows", preflight)
        self.assertIn("no loaded {kind} family type", preflight)
        self.assertIn("CreateOpeningFamilySymbol(", source)
        self.assertIn("doc.Create.NewFamilyInstance(", source)
        self.assertIn("instance.Host.Id != host.Id", source)

    def test_freecad_creates_native_arch_hosted_openings_with_geometry_validation(self):
        source = (ROOT / "adapters/freecad/NextAIWorkbench/floorplan_builder.py").read_text(encoding="utf-8")
        self.assertIn("plan = validate_floor_plan(spec)", source)
        self.assertIn("Arch.makeWindowPreset(", source)
        self.assertIn("native_opening.Hosts = [host]", source)
        self.assertIn('native_opening.IfcType = "Door" if opening["kind"] == "door" else "Window"', source)
        self.assertIn('shape = getattr(native_opening, "Shape", None)', source)
        self.assertIn("shape.isValid()", source)
        self.assertIn("shape.Volume <= 0", source)

    def test_bimcraft_places_only_verified_native_opening_presets_before_atomic_mcp_dry_run(self):
        source = (ROOT / "apps/NextAI.Desktop/BIMCraftMcpService.cs").read_text(encoding="utf-8")
        helper_start = source.index("private static void AddOpeningSteps(")
        helper_end = source.index("private static string BuildScript(", helper_start)
        helper = source[helper_start:helper_end]
        self.assertIn('RequireCommand(records, "type", "category", "name", "width", "height")', helper)
        self.assertIn('RequireCommand(records, "door", "at", "type", "level")', helper)
        self.assertIn('RequireCommand(records, "window", "at", "type", "level", "sill")', helper)
        self.assertIn('preset != "Simple door"', helper)
        self.assertIn('preset != "Fixed"', helper)
        self.assertIn("Select a matching live family/type", helper)
        self.assertIn("AddOpeningSteps(openings, rooms, records, levelName, 0, 0, wallHeight, suffix, steps)", source)
        self.assertIn("AddOpeningSteps(openings, rooms, records, nativeLevelName, offsetX, offsetY, wallHeight, suffix, steps)", source)

        execution_start = source.index("private string ExecuteFloorPlanNativeAction(")
        execution_end = source.index("private void ValidateLiveBimCraftScript(", execution_start)
        execution = source[execution_start:execution_end]
        self.assertLess(execution.index("BuildScript(parsed.RootElement, records, requestId)"),
                        execution.index('CallTool("script", new { text = script, atomic = true, dry_run = true })'))
        self.assertLess(execution.index("ValidateLiveBimCraftScript(script)"),
                        execution.index('CallTool("script", new { text = script, atomic = true, dry_run = true })'))
        self.assertIn('CallTool("script", new { text = script, atomic = true, dry_run = false })', execution)


    def test_autocad_and_revit_have_native_multi_storey_orchestrators(self):
        autocad = (ROOT / "adapters/autocad/NextAI.AutoCAD/FloorPlanBuilder.cs").read_text(encoding="utf-8")
        autocad_entry = (ROOT / "adapters/autocad/NextAI.AutoCAD/NextAIExtension.cs").read_text(encoding="utf-8")
        revit = (ROOT / "adapters/revit/NextAI.Revit/FloorPlanBuilder.cs").read_text(encoding="utf-8")
        revit_entry = (ROOT / "adapters/revit/NextAI.Revit/NextAIApplication.cs").read_text(encoding="utf-8")
        self.assertIn("BuildMultiStorey(Document document", autocad)
        self.assertIn("PlacementOffsetXmm", autocad)
        self.assertIn("EraseCreatedEntities(document", autocad)
        self.assertIn("BuildMultiStorey(doc, json, userApproved: true)", autocad_entry)
        self.assertIn("BuildMultiStorey(UIApplication uiapp, string json", revit)
        self.assertIn("TransactionGroup group", revit)
        self.assertIn("Level.Create(doc, target)", revit)
        self.assertIn("BuildMultiStorey(uiapp, floorPlanJson, userApproved: true)", revit_entry)

    def test_bimcraft_builds_each_storey_in_one_approval_gated_atomic_mcp_script(self):
        source = (ROOT / "apps/NextAI.Desktop/BIMCraftMcpService.cs").read_text(encoding="utf-8")
        self.assertIn("BuildMultiStoreyScript", source)
        self.assertIn("requestedLevels.GetArrayLength() > 1", source)
        self.assertIn("floor_plan", source)
        self.assertIn('steps.Add(("level"', source)
        self.assertIn('steps.Add(("wall"', source)
        self.assertIn('steps.Add(("floor"', source)
        self.assertIn('steps.Add(("room"', source)
        self.assertIn('CallTool("script", new { text = script, atomic = true, dry_run = true })', source)
        self.assertIn('CallTool("script", new { text = script, atomic = true, dry_run = false })', source)

    def test_freecad_single_level_guard_and_multi_storey_orchestrator_are_separate(self):
        source = (ROOT / "adapters/freecad/NextAIWorkbench/floorplan_builder.py").read_text(encoding="utf-8")
        self.assertIn("def build_floor_plan(", source)
        self.assertIn("supports one level per operation", source)
        self.assertIn("def build_multistorey_building(", source)
        multi_storey = source.split("def build_multistorey_building(", 1)[1]
        self.assertIn("assemble_level_stack(plot=plot, levels=levels, voids=voids)", multi_storey)
        self.assertIn("world_offset_mm=level[\"floor_plate\"]", multi_storey)
        self.assertIn("base_elevation_mm=level[\"finished_floor_elevation_mm\"]", multi_storey)
        self.assertIn("def _create_checked_slab(", source)
        self.assertIn("def _create_native_staircase(", source)
        self.assertIn("NextAILevelId", source)
        self.assertNotIn("supports one level per operation", multi_storey)

    def test_multistorey_mep_is_a_separate_approved_native_queue_operation(self):
        handoff = (ROOT / "adapters/universal-host/host_handoff.py").read_text(encoding="utf-8")
        panel = (ROOT / "adapters/freecad/NextAIWorkbench/nextai_panel.py").read_text(encoding="utf-8")
        tools = (ROOT / "adapters/nextcad-ai/NextAI/next_ai/tool_registry.py").read_text(encoding="utf-8")
        native = (ROOT / "adapters/nextcad-ai/NextAI/next_ai/freecad_tools.py").read_text(encoding="utf-8")
        builder = (ROOT / "adapters/freecad/NextAIWorkbench/mep_native_builder.py").read_text(encoding="utf-8")
        self.assertIn("def publish_approved_multistorey_mep(", handoff)
        self.assertIn('"operation": "create_multistorey_mep_sheets"', handoff)
        self.assertIn('"name": "queue_multistorey_mep_sheets"', tools)
        self.assertIn('if tool == "queue_multistorey_mep_sheets":', native)
        self.assertIn('"create_multistorey_mep_sheets"', panel)
        self.assertIn("build_native_multistorey_mep_sheets(", panel)
        self.assertIn("document_level_ids", panel)
        self.assertIn("def build_native_multistorey_mep_sheets(", builder)
        self.assertIn("approval_required_before_native_host_write", builder)

    def test_live_designer_accepts_every_top_level_building_brief_schema_field(self):
        schema = json.loads((ROOT / "schemas/next-ai-building-design-brief.v1.schema.json").read_text(encoding="utf-8"))
        source = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        match = re.search(r'AllowedBriefFields = new\(StringComparer\.Ordinal\)\s*\{([\s\S]*?)\};', source)
        self.assertIsNotNone(match, "The live designer's allow-list declaration could not be located.")
        accepted = set(re.findall(r'"([^"]+)"', match.group(1)))
        schema_fields = set(schema["properties"])
        self.assertTrue(
            schema_fields.issubset(accepted),
            "The shared designer must preserve every declared building brief field.",
        )
        self.assertEqual(
            accepted - schema_fields,
            {"storey_intent", "door_count", "window_count", "opening_schedule",
             "level_room_programs", "level_opening_counts"},
            "Only intentional interview-derived fields may extend the shared allow-list.",
        )

    def test_shared_designer_preserves_and_confirms_glazing_and_void_schedules(self):
        source = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        for field in (
            '"upper_floor_voids"', '"upper_floor_voids_confirmed"',
            '"floor_to_ceiling_openings"', '"floor_to_ceiling_openings_confirmed"',
            '"upper_floor_floor_plate_mm"',
        ):
            self.assertIn(field, source)
        self.assertIn('HasConfirmedArray("upper_floor_voids", "upper_floor_voids_confirmed")', source)
        self.assertIn('HasConfirmedArray("floor_to_ceiling_openings", "floor_to_ceiling_openings_confirmed")', source)
        self.assertIn("confirmed glazing schedule is preserved", source)


if __name__ == "__main__":
    unittest.main()
