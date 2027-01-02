from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
CORE_DIR = ROOT / "adapters" / "universal-host"
sys.path.insert(0, str(CORE_DIR))

from nextai_host_core import HostContractError, HostIdentity, HostSessionRegistry, validate_action_plan
from broker import BrokerState


class HostIdentityTests(unittest.TestCase):
    def test_four_host_card_matrix_exposes_distinct_release_and_api_compatibility(self):
        import json
        matrix = json.loads((ROOT / "adapters/universal-host/FOUR_HOST_WINDOWS_MATRIX.v1.json").read_text(encoding="utf-8"))
        hosts = {item["host_id"]: item for item in matrix["hosts"]}
        self.assertEqual(hosts["autocad"]["version_support"]["family"], "CAD")
        self.assertEqual(hosts["autocad"]["version_support"]["requested_range"], "AutoCAD 2014–2027")
        self.assertIn("2025", hosts["autocad"]["version_support"]["runtime_mapping"])
        self.assertIn("2026_Update_1.2_plus", hosts["autocad"]["version_support"]["runtime_mapping"])
        self.assertIn("2014–2020", " ".join(hosts["autocad"]["version_support"]["legacy_adapter_required"]))
        self.assertEqual(hosts["freecad"]["version_support"]["family"], "CAD")
        self.assertIn("embedded Python", hosts["freecad"]["version_support"]["runtime_mapping"])
        self.assertEqual(hosts["revit"]["version_support"]["family"], "BIM")
        self.assertEqual(hosts["revit"]["version_support"]["requested_range"], "Revit 2014–2027")
        self.assertIn("2014–2020", " ".join(hosts["revit"]["version_support"]["legacy_adapter_required"]))
        self.assertIn("2025.5_plus", hosts["revit"]["version_support"]["runtime_mapping"])
        self.assertIn("2026.5_plus", hosts["revit"]["version_support"]["runtime_mapping"])
        self.assertEqual(hosts["bimcraft"]["version_support"]["family"], "BIM")
        self.assertIn("live MCP", hosts["bimcraft"]["version_support"]["runtime_mapping"])
        for item in hosts.values():
            self.assertIn("native_api", item["version_support"])
            self.assertIn("acceptance_status", item["version_support"])

    def test_four_host_operation_profiles_keep_each_native_ui_and_api_distinct(self):
        profiles = json.loads((ROOT / "adapters/universal-host/HOST_OPERATION_PROFILES.v1.json").read_text(encoding="utf-8"))
        hosts = profiles["hosts"]
        self.assertEqual({key: value["family"] for key, value in hosts.items()}, {
            "autocad": "CAD", "freecad": "CAD", "revit": "BIM", "bimcraft": "BIM"
        })
        self.assertIn("PaletteSet", hosts["autocad"]["interface"]["nextai_surface"])
        self.assertIn("DatabaseServices", " ".join(hosts["autocad"]["native_api"]["namespaces"]))
        self.assertIn("Workbench", hosts["freecad"]["interface"]["primary_ui"])
        self.assertIn("embedded interpreter", hosts["freecad"]["native_api"]["language"])
        self.assertIn("DockablePane", hosts["revit"]["interface"]["nextai_surface"])
        self.assertIn("ExternalEvent", hosts["revit"]["native_api"]["write_boundary"])
        self.assertIn("existing Assistant palette", hosts["bimcraft"]["interface"]["nextai_surface"])
        self.assertIn("live list_commands", hosts["bimcraft"]["native_api"]["write_boundary"])

    def test_shared_wpf_workspace_uses_host_specific_engineering_prompt_and_visible_busy_state(self):
        source = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        self.assertIn("Designed by Yakub Muhammed Olajuwon", source)
        self.assertIn("HostOperationProfile(_hostId)", source)
        self.assertIn("ACTIVE HOST: AUTOCAD", source)
        self.assertIn("ACTIVE HOST: FREECAD", source)
        self.assertIn("ACTIVE HOST: AUTODESK REVIT", source)
        self.assertIn("ACTIVE HOST: BIMCRAFT", source)
        self.assertIn("ProgressBar _busyIndicator", source)
        self.assertIn("SetBusy(true)", source)
        self.assertIn("SetBusy(false)", source)

    def test_native_tool_palette_search_uses_plain_language_task_keywords(self):
        source = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NativeToolPaletteWindow.cs").read_text(encoding="utf-8")
        self.assertIn("BuildToolSearchTerms", source)
        self.assertIn("bungalow", source)
        self.assertIn("dog leg landing", source)
        self.assertIn("plumbing pipe water drainage", source)
        self.assertIn("mechanical part component assembly", source)
        self.assertIn("item.SearchTerms.IndexOf(filter", source)
        self.assertIn("tool.HostId.Length + 1", source)

    def test_canonical_designer_credit_is_used_by_freecad_and_nextcad_patches(self):
        standalone = (ROOT / "adapters/nextcad-ai/NextAI/next_ai/ui.py").read_text(encoding="utf-8")
        patch = (ROOT / "patches/nextcad.patch").read_text(encoding="utf-8")
        expected = "Designed by Yakub Muhammed Olajuwon"
        self.assertIn(expected, standalone)
        self.assertIn(expected, patch)
        self.assertNotIn("Designed by Yakub Mohammed Olajuwon", standalone)
        self.assertNotIn("Designed by Yakub Mohammed Olajuwon", patch)

    def test_autocad_palette_is_visible_on_extension_startup_without_waiting_for_a_drawing(self):
        source = (ROOT / "adapters/autocad/NextAI.AutoCAD/NextAIExtension.cs").read_text(encoding="utf-8")
        self.assertIn("Palette ??= BuildPalette();", source)
        self.assertIn("Palette.Visible = true;", source)
        self.assertIn("Some AutoCAD start-page states defer palette creation", source)

    def test_freecad_workbench_auto_opens_the_compact_native_panel_at_gui_startup(self):
        source = (ROOT / "adapters/freecad/NextAIWorkbench/InitGui.py").read_text(encoding="utf-8")
        self.assertIn("class NextAIWorkbench(Gui.Workbench):", source)
        self.assertIn("Gui.addWorkbench(NextAIWorkbench())", source)
        self.assertIn("QtCore.QTimer.singleShot(1800, _show_nextai_on_startup)", source)
        self.assertIn("QTimer.singleShot(", source)
        self.assertIn("attempt < 12", source)
        self.assertIn("FreeCAD's main window is not ready yet", source)
        self.assertIn("from nextai_panel import show_panel", source)
        self.assertIn("show_panel()", source)

    def test_each_target_has_a_native_identity_and_version(self):
        for host_id, product, adapter in (
            ("autocad", "AutoCAD", "autocad-managed-dotnet"),
            ("revit", "Autodesk Revit", "revit-dotnet"),
            ("freecad", "FreeCAD", "freecad-native-python"),
        ):
            with self.subTest(host_id=host_id):
                identity = HostIdentity(
                    host_id, product, "2027", adapter, "0.1.0", "windows", "2027"
                )
                self.assertEqual(HostIdentity.from_mapping(identity.to_dict()), identity)

    def test_rejects_unknown_hosts_and_missing_versions(self):
        with self.assertRaises(HostContractError):
            HostIdentity("unknown", "Unknown", "1", "x", "1", "windows").validate()
        with self.assertRaises(HostContractError):
            HostIdentity("revit", "Autodesk Revit", "", "revit-dotnet", "0.1", "windows").validate()

    def test_only_the_four_product_hosts_are_accepted(self):
        for host_id in ("nextcad", "nextbim", "civil3d", "xbim"):
            with self.subTest(host_id=host_id):
                with self.assertRaises(HostContractError):
                    HostIdentity(host_id, host_id, "1", "legacy", "0.1", "windows").validate()

    def test_native_host_marker_wins_over_file_extension_guessing(self):
        from nextai_host_core import detect_embedded_host
        self.assertEqual(detect_embedded_host({"NEXTAI_HOST_ID": "autocad"}), "autocad")
        self.assertEqual(detect_embedded_host({"NEXTAI_HOST_ID": "revit"}), "revit")
        self.assertIsNone(detect_embedded_host({}))


class RegistryAndActionTests(unittest.TestCase):
    def setUp(self):
        self.registry = HostSessionRegistry()
        self.hello = {
            "host": {
                "host_id": "autocad", "product_name": "AutoCAD", "application_version": "26.0",
                "adapter_id": "autocad-managed-dotnet", "adapter_version": "0.1.0",
                "api_version": "26.0", "operating_system": "windows"
            },
            "capabilities": [
                {"id": "autocad.inspect_drawing", "access": "observe", "status": "implemented"},
                {"id": "autocad.create_line", "access": "create", "status": "implemented"}
            ]
        }
        self.session = self.registry.register(self.hello)

    def plan(self, tool="autocad.inspect_drawing", risk="read_only", approved=False, confirmation="none"):
        return {
            "schema_version": "2.0.0",
            "host": {
                "host_id": "autocad", "application_version": "26.0",
                "adapter_id": "autocad-managed-dotnet", "adapter_version": "0.1.0",
                "operating_system": "windows"
            },
            "steps": [{
                "tool": tool, "arguments": {}, "risk": risk,
                "confirmation": confirmation
            }],
            "approved_by_user": approved
        }

    def test_read_only_plan_routes_to_advertised_host_tool(self):
        validate_action_plan(self.plan(), self.session)

    def test_mutation_requires_explicit_approval_and_confirmation(self):
        with self.assertRaises(HostContractError):
            validate_action_plan(self.plan("autocad.create_line", "reversible_change"), self.session)
        with self.assertRaises(HostContractError):
            validate_action_plan(self.plan("autocad.create_line", "reversible_change", True), self.session)
        validate_action_plan(
            self.plan("autocad.create_line", "reversible_change", True, "before_step"),
            self.session,
        )

    def test_rejects_wrong_host_version_and_unknown_capability(self):
        bad = self.plan()
        bad["host"]["application_version"] = "25.1"
        with self.assertRaises(HostContractError):
            validate_action_plan(bad, self.session)
        with self.assertRaises(HostContractError):
            validate_action_plan(self.plan("autocad.delete_everything"), self.session)

    def test_rejects_arbitrary_code_tools(self):
        for tool in ("execute_code", "run_shell", "python.exec"):
            with self.subTest(tool=tool):
                with self.assertRaises(HostContractError):
                    validate_action_plan(self.plan(tool), self.session)

    def test_rejects_unimplemented_capabilities(self):
        pending = dict(self.session)
        pending["capabilities"] = [{"id": "autocad.future_tool", "status": "planned", "access": "create"}]
        bad = self.plan("autocad.future_tool", "reversible_change", True, "before_step")
        with self.assertRaises(HostContractError):
            validate_action_plan(bad, pending)

    def test_broker_routes_approved_plan_to_detected_native_host_and_returns_receipt(self):
        state = BrokerState()
        state.registry.register(self.hello)
        plan = self.plan("autocad.create_line", "reversible_change", True, "before_step")
        queued = state.submit(plan)
        self.assertEqual(queued["status"], "queued")
        action = state.next_action("autocad")
        self.assertEqual(action["action_id"], queued["action_id"])
        result = state.complete(queued["action_id"], {
            "status": "succeeded",
            "created_object_ids": ["42"],
            "summary": "Created native AutoCAD line."
        })
        self.assertEqual(result["status"], "succeeded")
        self.assertEqual(result["created_object_ids"], ["42"])

    def test_broker_rejects_unapproved_mutation(self):
        state = BrokerState()
        state.registry.register(self.hello)
        with self.assertRaises(HostContractError):
            state.submit(self.plan("autocad.create_line", "reversible_change", False, "before_step"))


class SourceContractTests(unittest.TestCase):
    def test_freecad_adapter_is_python_only_and_transactional(self):
        path = ROOT / "adapters/freecad/NextAIWorkbench/adapter.py"
        source = path.read_text(encoding="utf-8")
        compile(source, str(path), "exec")
        self.assertIn("openTransaction", source)
        self.assertIn("abortTransaction", source)
        self.assertIn("Arch Wall objects", (ROOT / "adapters/universal-host/README.md").read_text(encoding="utf-8"))

    def test_autocad_adapter_uses_native_transaction_and_dockable_palette(self):
        source = (ROOT / "adapters/autocad/NextAI.AutoCAD/NextAIExtension.cs").read_text(encoding="utf-8")
        self.assertIn("PaletteSet", source)
        self.assertIn("StartTransaction", source)
        self.assertIn("NEXTAI_HOST_ID", source)
        self.assertIn("wall-strip polylines", (ROOT / "adapters/universal-host/README.md").read_text(encoding="utf-8"))

    def test_revit_adapter_uses_external_event_and_transaction(self):
        source = (ROOT / "adapters/revit/NextAI.Revit/NextAIApplication.cs").read_text(encoding="utf-8")
        self.assertIn("IExternalEventHandler", source)
        self.assertIn(".Raise()", source)
        self.assertIn("new Transaction", source)
        self.assertIn("Wall.Create", source)

    def test_versioned_dotnet_targets_are_explicit(self):
        autocad = (ROOT / "adapters/autocad/NextAI.AutoCAD/NextAI.AutoCAD.csproj").read_text(encoding="utf-8")
        revit = (ROOT / "adapters/revit/NextAI.Revit/NextAI.Revit.csproj").read_text(encoding="utf-8")
        self.assertIn("net10.0-windows", autocad)
        self.assertIn("net8.0-windows", autocad)
        self.assertIn("net10.0-windows", revit)
        self.assertIn("net8.0-windows", revit)


if __name__ == "__main__":
    unittest.main(verbosity=2)
