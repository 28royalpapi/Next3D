from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
PACKAGER_PATH = ROOT / "scripts" / "package_nextai_autodesk_addins.py"
spec = importlib.util.spec_from_file_location("nextai_autodesk_packager", PACKAGER_PATH)
packager = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(packager)

sys.path.insert(0, str(ROOT / "adapters" / "bimcraft"))
from mcp_client import BIMCraftMCPClient, BIMCraftMCPError, _command_ids, build_atomic_command_script


class AutodeskPackagingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.dll = self.root / "build" / "NextAI.dll"
        self.dll.parent.mkdir(parents=True)
        self.dll.write_bytes(b"test assembly")

    def tearDown(self):
        self.temp.cleanup()

    def test_autocad_appbundle_loads_the_native_panel_at_application_startup(self):
        bundle = packager.build_autocad_bundle(self.dll, self.root / "dist", "2026", "net8")
        manifest = ET.parse(bundle / "PackageContents.xml").getroot()
        component = manifest.find("./Components/ComponentEntry")
        self.assertIsNotNone(component)
        self.assertEqual(component.attrib["LoadReasons"], "LoadOnAutoCADStartup")
        self.assertEqual(component.find("./Commands/Command").attrib["Global"], "NEXTAI")
        module = component.attrib["ModuleName"].removeprefix("./")
        self.assertTrue((bundle / module).is_file())
        self.assertEqual(manifest.find("./Components/RuntimeRequirements").attrib["SeriesMin"], "R25.1")

    def test_revit_addin_manifest_uses_application_entry_and_absolute_assembly_path(self):
        addins = packager.build_revit_addin(self.dll, self.root / "dist", "2027", "net10")
        manifest = ET.parse(addins / "NextAI-net10.addin").getroot()
        addin = manifest.find("./AddIn")
        self.assertIsNotNone(addin)
        self.assertEqual(addin.attrib["Type"], "Application")
        self.assertEqual(addin.findtext("FullClassName"), "NextAI.Revit.NextAIApplication")
        self.assertTrue(Path(manifest.findtext("./AddIn/Assembly")).is_file())

    def test_packager_rejects_runtime_mismatch(self):
        with self.assertRaises(SystemExit):
            packager.parse_args([
                "--host", "autocad", "--year", "2027", "--runtime", "net8",
                "--assembly", str(self.dll), "--destination-root", str(self.root / "out")
            ])

    def test_supported_year_matrix_covers_2014_through_2027(self):
        self.assertEqual(set(packager.AUTOCAD_RUNTIMES), {str(year) for year in range(2014, 2028)})
        self.assertEqual(packager.AUTOCAD_RUNTIMES["2014"], {"net40"})
        self.assertEqual(packager.AUTOCAD_RUNTIMES["2015"], {"net45"})
        self.assertEqual(packager.AUTOCAD_RUNTIMES["2016"], {"net45"})
        self.assertEqual(packager.AUTOCAD_RUNTIMES["2017"], {"net46"})
        self.assertEqual(packager.AUTOCAD_RUNTIMES["2018"], {"net46"})
        self.assertEqual(packager.AUTOCAD_RUNTIMES["2019"], {"net47"})
        self.assertEqual(packager.AUTOCAD_RUNTIMES["2020"], {"net47"})
        self.assertEqual(packager.AUTOCAD_RUNTIMES["2021"], {"net48"})
        self.assertEqual(packager.AUTOCAD_RUNTIMES["2024"], {"net48"})
        self.assertEqual(packager.AUTOCAD_RUNTIMES["2025"], {"net8", "net10"})
        self.assertEqual(packager.AUTOCAD_RUNTIMES["2026"], {"net8", "net10"})
        self.assertEqual(packager.AUTOCAD_RUNTIMES["2027"], {"net10"})
        self.assertEqual(set(packager.REVIT_RUNTIMES), {str(year) for year in range(2014, 2028)})
        self.assertEqual(packager.REVIT_RUNTIMES["2014"], {"net40"})
        self.assertEqual(packager.REVIT_RUNTIMES["2015"], {"net45"})
        self.assertEqual(packager.REVIT_RUNTIMES["2016"], {"net452"})
        self.assertEqual(packager.REVIT_RUNTIMES["2017"], {"net452"})
        self.assertEqual(packager.REVIT_RUNTIMES["2018"], {"net452"})
        self.assertEqual(packager.REVIT_RUNTIMES["2019"], {"net47"})
        self.assertEqual(packager.REVIT_RUNTIMES["2020"], {"net472"})
        self.assertEqual(packager.REVIT_RUNTIMES["2021"], {"net48"})
        self.assertEqual(packager.REVIT_RUNTIMES["2024"], {"net48"})
        self.assertEqual(packager.REVIT_RUNTIMES["2025"], {"net8", "net10"})
        self.assertEqual(packager.REVIT_RUNTIMES["2026"], {"net8", "net10"})
        self.assertEqual(packager.REVIT_RUNTIMES["2027"], {"net10"})

    def test_autocad_2025_packages_both_update_specific_runtimes(self):
        net8_bundle = packager.build_autocad_bundle(self.dll, self.root / "dist-2025-net8", "2025", "net8")
        net10_bundle = packager.build_autocad_bundle(self.dll, self.root / "dist-2025-net10", "2025", "net10")
        self.assertTrue((net8_bundle / "Contents/Windows/2025/net8/NextAI.dll").is_file())
        self.assertTrue((net10_bundle / "Contents/Windows/2025/net10/NextAI.dll").is_file())

    def test_legacy_autocad_appbundle_series_metadata(self):
        bundle = packager.build_autocad_bundle(self.dll, self.root / "legacy", "2024", "net48")
        manifest = ET.parse(bundle / "PackageContents.xml").getroot()
        runtime = manifest.find("./Components/RuntimeRequirements")
        self.assertEqual(runtime.attrib["SeriesMin"], "R24.3")
        self.assertTrue((bundle / "Contents/Windows/2024/net48/NextAI.dll").is_file())

    def test_legacy_revit_addin_manifest(self):
        addins = packager.build_revit_addin(self.dll, self.root / "legacy", "2024", "net48")
        manifest = ET.parse(addins / "NextAI-net48.addin").getroot()
        self.assertEqual(manifest.find("./AddIn").attrib["Type"], "Application")
        self.assertTrue(Path(manifest.findtext("./AddIn/Assembly")).is_file())

    def test_autocad_2014_legacy_appbundle_manifest(self):
        bundle = packager.build_autocad_bundle(self.dll, self.root / "legacy-2014", "2014", "net40")
        manifest = ET.parse(bundle / "PackageContents.xml").getroot()
        component = manifest.find("./Components/ComponentEntry")
        self.assertEqual(component.attrib["LoadReasons"], "LoadOnAutoCADStartup")
        self.assertEqual(manifest.find("./Components/RuntimeRequirements").attrib["SeriesMin"], "R19.1")
        self.assertTrue((bundle / "Contents/Windows/2014/net40/NextAI.dll").is_file())

    def test_revit_2014_legacy_addin_manifest(self):
        addins = packager.build_revit_addin(self.dll, self.root / "legacy-revit-2014", "2014", "net40")
        manifest = ET.parse(addins / "NextAI-net40.addin").getroot()
        self.assertEqual(manifest.find("./AddIn").attrib["Type"], "Application")
        self.assertTrue(Path(manifest.findtext("./AddIn/Assembly")).is_file())

    def test_revit_2014_uses_the_legacy_startup_entry_point(self):
        addins = packager.build_revit_addin(self.dll, self.root / "legacy-revit-entry", "2014", "net40")
        manifest = ET.parse(addins / "NextAI-net40.addin").getroot()
        self.assertEqual(
            manifest.findtext("./AddIn/FullClassName"),
            "NextAI.Revit.Legacy.NextAILegacyApplication",
        )

    def test_builder_selects_separate_framework_legacy_projects(self):
        build = (ROOT / "scripts/build-nextai-windows-addins.ps1").read_text(encoding="utf-8")
        self.assertIn("adapters/autocad-legacy/NextAI.AutoCAD.Legacy.csproj", build)
        self.assertIn("adapters/revit-legacy/NextAI.Revit.Legacy.csproj", build)
        self.assertIn("LegacyTargetFramework=$runtime", build)
        self.assertIn('"2014"', build)
        self.assertIn('"2027"', build)


class LegacyNativeConnectorSourceTests(unittest.TestCase):
    def test_legacy_autocad_has_startup_palette_local_inference_and_approved_transaction(self):
        source = (ROOT / "adapters/autocad-legacy/LegacyAutoCADExtension.cs").read_text(encoding="utf-8")
        project = (ROOT / "adapters/autocad-legacy/NextAI.AutoCAD.Legacy.csproj").read_text(encoding="utf-8")
        self.assertIn("IExtensionApplication", source)
        self.assertIn("ShowWorkspace();", source)
        self.assertIn("Palette.Visible = true", source)
        self.assertIn("LoadOnAutoCADStartup", (ROOT / "scripts/package_nextai_autodesk_addins.py").read_text(encoding="utf-8"))
        self.assertIn("127.0.0.1:8001/v1/chat/completions", source)
        self.assertIn("json_schema", source)
        self.assertIn("Approve & Create", source)
        self.assertIn("TransactionManager.StartTransaction()", source)
        self.assertIn("LegacyTargetFramework", project)
        self.assertIn("Designed by Yakub Muhammed Olajuwon", source)
        self.assertIn("Inside AutoCAD", source)
        self.assertIn('GetSystemVariable("ACADVER")', source)

    def test_legacy_revit_registers_startup_dock_and_external_event_wall_transaction(self):
        source = (ROOT / "adapters/revit-legacy/LegacyRevitExtension.cs").read_text(encoding="utf-8")
        project = (ROOT / "adapters/revit-legacy/NextAI.Revit.Legacy.csproj").read_text(encoding="utf-8")
        self.assertIn("IExternalApplication", source)
        self.assertIn("RegisterDockablePane", source)
        self.assertIn("application.Idling += ShowOnFirstIdle", source)
        self.assertIn("GetDockablePane(new DockablePaneId(PaneGuid)).Show()", source)
        self.assertIn("_externalEvent.Raise()", source)
        self.assertIn("Wall.Create(doc, axis", source)
        self.assertIn("tx.Commit()", source)
        self.assertIn("Approve & Create", source)
        self.assertIn("127.0.0.1:8001/v1/chat/completions", source)
        self.assertIn("LegacyTargetFramework", project)
        self.assertIn("Designed by Yakub Muhammed Olajuwon", source)
        self.assertIn("Inside Revit", source)
        self.assertIn("application.ControlledApplication.VersionNumber", source)

class NativeWorkspaceLaunchTests(unittest.TestCase):
    def test_autodesk_panel_uses_flexible_schema_constrained_floor_plan_response(self):
        source = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        self.assertIn("minItems = requestedRoomCount", source)
        self.assertIn("maxItems = requestedRoomCount", source)
        self.assertIn("residential_unit_mix", source)
        self.assertIn("commercial_office_sizes_m2", source)
        self.assertIn("plot_dimensions_mm", source)
        self.assertIn("vertical_circulation", source)
        self.assertIn("level_vertical_dimensions", source)
        self.assertIn("level_floor_plates", source)
        self.assertIn("clear_ceiling_height_mm", source)
        self.assertIn("HasValidLevelVerticalDimensions", source)
        self.assertIn("HasValidLevelFloorPlates", source)
        self.assertIn("independently designed", source)
        self.assertIn("requiredClarification", source)
        self.assertIn("Before I prepare the drawing, I need this clarification", source)
        self.assertIn('room["dimension_status"] = "proposed"', source)
        self.assertIn("Do NOT use a fixed 3-by-3 grid", source)
        self.assertNotIn("useCentralStairGrid", source)
        self.assertNotIn("occupiedCells.Add((column, row))", source)

    def test_grid_mansion_layout_is_expanded_deterministically_from_confirmed_brief(self):
        source = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        bridge = (ROOT / "adapters/universal-host/planscript_bridge.mjs").read_text(encoding="utf-8")
        capacity = (ROOT / "scripts/test_nextai_grid_bridge_capacity.mjs").read_text(encoding="utf-8")
        self.assertIn("BuildConfirmedGridFloorPlanFromBrief", source)
        self.assertIn("GRID-ALLOCATION EXECUTION CONTRACT", source)
        self.assertIn("Return floor_plan as null in grid mode", source)
        self.assertIn("confirmedProgram", source)
        self.assertIn("confirmedAllocations", source)
        self.assertIn("gridPlanResult", bridge)
        self.assertIn("const roomCount = 500", capacity)
        self.assertIn("connected_room_count", capacity)
        self.assertIn('@enum = new[] { "proposed" }', source)

    def test_model_brief_updates_are_allowlisted_and_do_not_create_unrequested_fields(self):
        source = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        self.assertIn("BuildBriefUpdatesSchema()", source)
        self.assertIn('"additionalProperties": false', source)
        self.assertIn('"required_clarification"', source)
        self.assertIn("Do not invent", source)
        self.assertIn('@enum = new[] { "proposed" }', source)

    def test_freecad_model_provider_uses_bounded_typed_plan_schema(self):
        sys.path.insert(0, str(ROOT / "adapters" / "nextcad-ai" / "NextAI" / "next_ai"))
        import provider
        payload = provider.build_payload([{"role": "user", "content": "Draft a room."}])
        response = payload["response_format"]
        self.assertEqual(response["type"], "json_schema")
        schema = response["json_schema"]["schema"]
        self.assertEqual(schema["required"], ["message", "plan", "brief_updates"])
        self.assertEqual(schema["properties"]["plan"]["maxItems"], 20)
        self.assertFalse(schema["additionalProperties"])
        self.assertIn("tool", schema["properties"]["plan"]["items"]["properties"])
        self.assertIn("args", schema["properties"]["plan"]["items"]["properties"])

    def test_nextcad_runtime_smoke_uses_the_same_plan_response_shape(self):
        source = (ROOT / "scripts/smoke_nextai_model.py").read_text(encoding="utf-8")
        self.assertIn('"type": "json_schema"', source)
        self.assertIn("response_schema_for_tools", source)
        self.assertIn("available_tools_from_messages", source)
        provider = (ROOT / "adapters/nextcad-ai/NextAI/next_ai/provider.py").read_text(encoding="utf-8")
        self.assertIn('"maxItems": 20', provider)
        self.assertIn("def response_schema_for_tools", provider)
        self.assertIn("parse_response(content)", source)

    def test_revit_registered_pane_has_a_ribbon_button_command(self):
        source = (ROOT / "adapters/revit/NextAI.Revit/NextAIApplication.cs").read_text(encoding="utf-8")
        self.assertIn("CreateRibbonTab(tabName)", source)
        self.assertIn('CreateRibbonPanel(tabName, "Engineering Assistant")', source)
        self.assertIn("NextAIShowWorkspaceCommand", source)
        self.assertIn("GetDockablePane(new DockablePaneId(NextAIApplication.PaneGuid)).Show()", source)

    def test_freecad_toolbar_command_is_registered(self):
        source = (ROOT / "adapters/freecad/NextAIWorkbench/InitGui.py").read_text(encoding="utf-8")
        self.assertIn('Gui.addCommand("NextAI_ShowWorkspace", NextAIShowWorkspaceCommand())', source)
        self.assertIn("class NextAIWorkbench(Gui.Workbench):", source)
        self.assertIn("Gui.addWorkbench(NextAIWorkbench())", source)
        self.assertIn('self.appendToolbar("NextAI", ["NextAI_ShowWorkspace"])', source)

    def test_shared_agent_uses_active_host_label(self):
        source = (ROOT / "adapters/nextcad-ai/NextAI/next_ai/ui.py").read_text(encoding="utf-8")
        self.assertIn("Live NextCAD context and typed native tools", source)

    def test_nextai_panels_show_exact_brand_author_and_host_identity(self):
        freecad = (ROOT / "adapters/nextcad-ai/NextAI/next_ai/ui.py").read_text(encoding="utf-8")
        shared = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        bim_patch = (ROOT / "scripts/apply-nextbim-assistant-workspace.py").read_text(encoding="utf-8")
        self.assertIn('QLabel("NextAI")', freecad)
        self.assertIn("Inside FreeCAD", freecad)
        self.assertIn("Designed by Yakub Muhammed Olajuwon", freecad)
        self.assertIn('Text = "Designed by Yakub Muhammed Olajuwon"', shared)
        self.assertIn('"Inside " + _hostId', shared)
        self.assertIn('Palette::Assistant => msg!("NextAI")', bim_patch)
        self.assertIn("Designed by Yakub Muhammed Olajuwon", bim_patch)

    def test_freecad_connector_installs_without_python_or_manual_workbench_search(self):
        install = (ROOT / "scripts/Install-NextAI-Connectors.ps1").read_text(encoding="utf-8")
        self.assertIn("Get-NextAIFreeCADConfig", install)
        self.assertIn('Join-Path $installation.user_config_dir "user.cfg"', install)
        self.assertIn('Join-Path $installation.user_app_data_dir "Mod"', install)
        self.assertIn("BackgroundAutoloadModules", install)
        self.assertIn('$parameterRoot = Get-OrCreateFreeCADGroup $xml $xml.DocumentElement "Root"', install)
        self.assertIn('$baseApp = Get-OrCreateFreeCADGroup $xml $parameterRoot "BaseApp"', install)
        self.assertIn("/FCParameters/FCParamGroup[@Name='Root']/FCParamGroup[@Name='BaseApp']", install)
        self.assertNotIn("/FCParameters/FCParamGroup[@Name='BaseApp']", install)
        self.assertIn('"NextAIWorkbench"', install)
        self.assertIn('adapters/freecad/NextAIWorkbench', install)
        self.assertNotIn('& python $freecadInstaller', install)
        self.assertIn("NEXTAI_FREECAD_BACKGROUND_AUTOLOAD=PASS", install)
        self.assertNotIn('Join-Path $env:APPDATA "FreeCAD/user.cfg"', install)
        self.assertIn("Ensure-NextAIBuildTools", install)
        self.assertIn("dotnet-install.ps1", install)
        self.assertIn(' -Channel "10.0" ', install)
        self.assertIn("python-3.12.16", install)
        self.assertIn("-PythonExe", install)
        builder = (ROOT / "scripts/build-nextai-windows-addins.ps1").read_text(encoding="utf-8")
        self.assertIn('[string]$PythonExe = "python"', builder)
        self.assertIn("& $PythonExe @packageArgs", builder)

    def test_required_line_length_is_preflighted_and_text_labels_require_position(self):
        sys.path.insert(0, str(ROOT / "adapters" / "nextcad-ai" / "NextAI"))
        from next_ai import provider as nextai_provider
        from next_ai import tool_registry
        line = next(item for item in tool_registry.TOOLS if item["name"] == "create_draft_line_by_length")
        self.assertEqual(
            nextai_provider.clarification_for_missing_required_input("Draw a horizontal line.", [line]),
            "What length should the line be in millimetres?",
        )
        self.assertIsNone(nextai_provider.clarification_for_missing_required_input(
            "Create a horizontal line 500 mm long.", [line]
        ))
        annotation = next(item for item in tool_registry.TOOLS if item["name"] == "create_draft_text")
        self.assertIn("position", annotation["parameters"]["required"])


class BIMCraftMCPContractTests(unittest.TestCase):
    def test_bimcraft_model_writes_are_guarded_by_live_schema_dry_run_and_approval(self):
        source = (ROOT / "adapters/bimcraft/mcp_client.py").read_text(encoding="utf-8")
        for token in ("list_commands", "_command_ids", "build_atomic_command_script",
                      '"dry_run": True', "awaiting_user_approval", "approved: bool = False",
                      "FORBIDDEN_COMMANDS"):
            self.assertIn(token, source)
        self.assertIn("Direct mutation calls are disabled", source)

    def test_extracts_only_live_command_catalogue_entries(self):
        payload = {
            "commands": [
                {"id": "wall", "label": "Wall", "params": {"points": "array"}},
                {"id": "door", "label": "Door", "params_doc": "Door placement"},
            ],
            "other": {"id": "not_a_command"},
        }
        self.assertEqual(_command_ids(payload), {"wall", "door"})

    def test_atomic_script_uses_only_discovered_command_ids(self):
        text = build_atomic_command_script(
            [{"command": "wall", "params": {"points": [[0, 0], [5000, 0]]}}],
            {"wall"},
        )
        self.assertEqual(text, 'wall {"points":[[0,0],[5000,0]]}')

    def test_rejects_unknown_and_project_lifecycle_commands(self):
        with self.assertRaises(BIMCraftMCPError):
            build_atomic_command_script([{"command": "window", "params": {}}], {"wall"})
        with self.assertRaises(BIMCraftMCPError):
            build_atomic_command_script([{"command": "save", "params": {}}], {"save"})


    def test_standalone_windows_bimcraft_adapter_uses_official_live_mcp_tools(self):
        service = (ROOT / "apps/NextAI.Desktop/BIMCraftMcpService.cs").read_text(encoding="utf-8")
        for token in ("mcp", "--connect", "tools/list", "list_commands", "inspect_model",
                      "query_elements", "dry_run = true", "dry_run = false",
                      "HostHandoffStore.TryClaimNext", "HostHandoffStore.Complete",
                      "ResolveServerCompatibility"):
            if token == "ResolveServerCompatibility":
                self.assertIn("ValidateServerCompatibility", service)
            else:
                self.assertIn(token, service)

    def test_standalone_windows_ui_starts_bimcraft_and_consumes_its_queue(self):
        source = (ROOT / "apps/NextAI.Desktop/MainWindow.xaml.cs").read_text(encoding="utf-8")
        self.assertIn("EnsureSelectedHostConnectedAsync", source)
        self.assertIn("PollApprovedQueueAsync", source)
        self.assertIn("new BIMCraftMcpService()", source)

    def test_direct_mutation_tool_calls_are_blocked(self):
        client = BIMCraftMCPClient(executable="bimcraft-cli")
        client._tools = {"execute": {"name": "execute"}}
        with self.assertRaises(BIMCraftMCPError):
            client.call_tool("execute", {"command": "wall", "params": {}}, approved=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
