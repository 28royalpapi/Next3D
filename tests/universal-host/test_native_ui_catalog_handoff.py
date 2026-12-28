from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))
import host_handoff


class NativeUiCatalogHandoffTests(unittest.TestCase):
    def test_connector_status_carries_only_matching_read_only_ui_observations(self):
        catalog = {
            "schema_version": "1.0.0",
            "host_id": "autocad",
            "capture_status": "captured_from_active_autodesk_ribbon",
            "discovery_source": {"read_only": True, "actions_invoked": False},
            "tabs": [{"title": "Home", "panels": [{"title": "Draw", "items": [{"text": "Line"}]}]}],
        }
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(host_handoff, "root_dir", return_value=Path(temp)):
                status = host_handoff.write_connector_status(
                    "autocad", "AutoCAD", "2027", "autocad-managed-dotnet", "0.1.0",
                    native_ui_catalog=catalog,
                )
                saved = json.loads(
                    (Path(temp) / "connectors" / "autocad.json").read_text(encoding="utf-8")
                )
        self.assertEqual(saved["native_ui_catalog"]["tabs"][0]["panels"][0]["items"][0]["text"], "Line")
        self.assertEqual(status["native_ui_catalog"]["host_id"], "autocad")

    def test_connector_status_rejects_ui_catalogues_that_could_have_invoked_actions(self):
        catalogue = {
            "host_id": "freecad",
            "discovery_source": {"read_only": True, "actions_invoked": True},
        }
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(host_handoff, "root_dir", return_value=Path(temp)):
                with self.assertRaisesRegex(host_handoff.HandoffError, "must not invoke"):
                    host_handoff.write_connector_status(
                        "freecad", "FreeCAD", "1.1", "freecad", "0.1",
                        native_ui_catalog=catalogue,
                    )

    def test_connector_status_rejects_cross_host_ui_catalogues(self):
        catalogue = {
            "host_id": "revit",
            "discovery_source": {"read_only": True, "actions_invoked": False},
        }
        with tempfile.TemporaryDirectory() as temp:
            with patch.object(host_handoff, "root_dir", return_value=Path(temp)):
                with self.assertRaisesRegex(host_handoff.HandoffError, "host_id must match"):
                    host_handoff.write_connector_status(
                        "autocad", "AutoCAD", "2027", "autocad", "0.1",
                        native_ui_catalog=catalogue,
                    )

    def test_autocad_and_revit_capture_the_active_native_ribbon_without_executing_it(self):
        ribbon = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NativeRibbonCatalog.cs").read_text(encoding="utf-8")
        for token in (
            "Autodesk.Windows.ComponentManager",
            "Ribbon",
            "Tabs",
            "Panels",
            "CommandParameter",
            "ToolTip",
            "read_only",
            "actions_invoked",
        ):
            self.assertIn(token, ribbon)
        for forbidden in ("PerformClick(", "RaiseEvent(", ".Invoke(", "Execute("):
            self.assertNotIn(forbidden, ribbon)

        autocad = (ROOT / "adapters/autocad/NextAI.AutoCAD/NextAIExtension.cs").read_text(encoding="utf-8")
        revit = (ROOT / "adapters/revit/NextAI.Revit/NextAIApplication.cs").read_text(encoding="utf-8")
        self.assertIn('NativeRibbonCatalog.Capture("autocad", HostInfo.Version())', autocad)
        self.assertIn("RefreshNativeUiCatalog();", autocad)
        auto_poll = autocad.split("private static void PollApprovedHandoff()", 1)[1].split(
            "internal static void HandoffFinished", 1
        )[0]
        self.assertIn("RefreshNativeUiCatalog();", auto_poll)
        self.assertIn("nativeUiCatalog: _nativeUiCatalog", auto_poll)
        self.assertIn("TimeSpan.FromSeconds(5)", autocad)

        self.assertIn('NativeRibbonCatalog.Capture("revit", version)', revit)
        self.assertIn("RefreshNativeUiCatalog(application.ControlledApplication.VersionNumber);", revit)
        revit_poll = revit.split("private static void PollApprovedHandoff(string version)", 1)[1].split(
            "internal static void HandoffFinished", 1
        )[0]
        self.assertIn("RefreshNativeUiCatalog(version);", revit_poll)
        self.assertIn("nativeUiCatalog: _nativeUiCatalog", revit_poll)
        self.assertIn("TimeSpan.FromSeconds(5)", revit)

    def test_freecad_captures_live_toolbars_and_commands_and_installs_the_collector(self):
        collector = (ROOT / "adapters/nextcad-ai/NextAI/next_ai/native_ui_catalog.py").read_text(encoding="utf-8")
        for token in (
            "FreeCADGui.listCommands",
            "getMainWindow",
            "findChildren(toolbar_type)",
            "QToolBar",
            "actions",
            "toolTip",
            "shortcut",
            "actions_invoked",
        ):
            self.assertIn(token, collector)

        panel = (ROOT / "adapters/freecad/NextAIWorkbench/nextai_panel.py").read_text(encoding="utf-8")
        self.assertIn("capture_freecad_ui_catalog", panel)
        self.assertIn('native_ui_catalog=state["native_ui_catalog"]', panel)

        installer = (ROOT / "scripts/install-nextai-freecad-workbench.py").read_text(encoding="utf-8")
        self.assertIn('shared_ai_source / "native_ui_catalog.py"', installer)

    def test_bimcraft_captures_live_mcp_tool_schemas_and_native_commands(self):
        source = (ROOT / "apps/NextAI.Desktop/BIMCraftMcpService.cs").read_text(encoding="utf-8")
        self.assertIn('Request("tools/list"', source)
        self.assertIn('CallTool("list_commands"', source)
        self.assertIn("public object CaptureNativeUiCatalog()", source)
        self.assertIn("native_command_catalog = _nativeCommandCatalog.ValueKind", source)
        self.assertIn(": _nativeCommandCatalog.Clone()", source)
        self.assertIn("connected ? CaptureNativeUiCatalog() : null", source)

    def test_standalone_operator_receives_a_task_relevant_live_ui_inventory(self):
        main = (ROOT / "apps/NextAI.Desktop/MainWindow.xaml.cs").read_text(encoding="utf-8")
        designer = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        self.assertIn("BuildLiveHostQuestionContext", main)
        self.assertIn("SelectNativeCommands(commandCatalog, tokens, 90)", main)
        self.assertIn("observed_controls = rankedControls", main)
        self.assertIn("native_ui_catalog = compactCatalog", main)
        self.assertIn("Func<string, string>? questionContext", designer)
        self.assertIn("_questionContext?.Invoke(question)", designer)
        self.assertIn("LIVE NATIVE UI INVENTORY CONTRACT", designer)
        self.assertIn("UI item is observation only", designer)
        self.assertIn("native_ui_catalog", designer)

    def test_native_ui_discovery_is_not_promoted_to_an_executable_capability(self):
        registry = (ROOT / "adapters/universal-host/nextai_host_core.py").read_text(encoding="utf-8")
        self.assertIn("UI inventories are observations, never executable capabilities.", registry)
        self.assertIn('discovery.get("read_only") is not True', registry)
        self.assertIn('discovery.get("actions_invoked") is not False', registry)
        self.assertIn("capabilities_raw", registry)
        self.assertIn("capability = capabilities.get(tool)", registry)


if __name__ == "__main__":
    unittest.main(verbosity=2)
