from __future__ import annotations

import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
REGISTRY = ROOT / "adapters" / "universal-host" / "bimcraft-structural-command-contracts.v1.json"
CONTRACTS = ROOT / "adapters" / "dotnet-workspace" / "NextAI.DotNetWorkspace" / "BimCraftStructuralCommandContracts.cs"
PROJECT = ROOT / "adapters" / "dotnet-workspace" / "NextAI.DotNetWorkspace" / "NextAI.DotNetWorkspace.csproj"
SERVICE = ROOT / "apps" / "NextAI.Desktop" / "BIMCraftMcpService.cs"


class BimCraftStructuralCommandContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
        cls.contracts = CONTRACTS.read_text(encoding="utf-8")
        cls.project = PROJECT.read_text(encoding="utf-8")
        cls.service = SERVICE.read_text(encoding="utf-8")

    def test_source_pin_and_schema_ownership_are_explicit(self):
        source = self.registry["upstream"]
        self.assertEqual(source["repository"], "https://github.com/IPedrax/BIMCraft")
        self.assertEqual(source["commit"], "e589172ce701d087185d8e83b665591dda675a1f")
        self.assertEqual(source["source_path"], "crates/core/src/commands.rs")
        self.assertIn("NextAI-authored schemas", source["semantics"])

    def test_rebar_detail_contract_is_undoable_and_uses_only_verified_arguments(self):
        command = self.registry["commands"]["rebar_detail"]
        self.assertEqual(command["registration_kind"], "edit")
        self.assertTrue(command["undoable"])
        self.assertEqual(set(command["supported_parameter_subset"]), {"host", "hosts", "stations", "scale", "list"})
        schema = command["parameter_schema"]
        self.assertEqual(schema["type"], "object")
        self.assertFalse(schema["additionalProperties"])
        self.assertEqual(schema["properties"]["stations"]["maxItems"], 6)
        self.assertEqual(schema["properties"]["scale"]["minimum"], 1)
        self.assertIn("host or hosts", " ".join(command["semantic_guards"]))

    def test_steel_list_is_read_only_internal_readback(self):
        command = self.registry["commands"]["steel_list"]
        self.assertEqual(command["registration_kind"], "read_only_other")
        self.assertFalse(command["undoable"])
        self.assertTrue(command["readback_only"])
        self.assertIn("changes nothing", " ".join(command["semantic_guards"]).lower())
        self.assertIn("JsonValueKind.False", self.contracts)

    def test_registry_is_embedded_in_dotnet_workspace(self):
        self.assertIn('EmbeddedResource Include="../../universal-host/bimcraft-structural-command-contracts.v1.json"', self.project)
        self.assertIn("NextAI.DotNetWorkspace.bimcraft-structural-command-contracts.v1.json", self.contracts)
        self.assertIn("GetManifestResourceStream", self.contracts)

    def test_live_execute_revalidates_structural_command_contract(self):
        self.assertIn("BimCraftStructuralCommandContracts.Validate(commandId, parameters, records[commandId])", self.service)
        self.assertIn("return LiveContractCompatible(ReadDescription(liveCommand), undoable, commandId);", self.contracts)
        self.assertIn("if (!Supports(commandId) || !undoable", self.contracts)
        self.assertIn("upstream Command record exposes undoable, not registration_kind", self.contracts)

    def test_readback_cross_checks_detail_sets_against_native_steel_list_ids(self):
        self.assertIn("VerifyBimCraftRebarDetailReadback", self.service)
        self.assertIn('command = "steel_list"', self.service)
        self.assertIn("detail_view_sets_match_steel_list", self.service)
        self.assertIn("BarIds.SetEquals(actual.BarIds)", self.service)
        self.assertIn("nativeHostIds.Add(host)", self.service)
        self.assertIn("views.GetArrayLength() != requestedHostIds.Length", self.service)
        self.assertIn("ids = requestedHostIds", self.service)
        self.assertIn("BIMCraft accepts an element ID or GUID as input", self.service)
        self.assertIn("BimCraftStructuralCommandContracts.ValidateSteelListReadbackCommand", self.service)

    def test_current_release_blocks_native_rebar_detail_before_bimcraft_execute(self):
        policy_start = self.service.index("DeferredStructuralNativeCommandIds")
        policy_end = self.service.index("};", policy_start)
        self.assertIn('"rebar_detail"', self.service[policy_start:policy_end])
        guard = self.service.index("RejectDeferredStructuralOperation(commandId, parameters);")
        execute = self.service.index('CallTool("execute", arguments.Clone())')
        self.assertLess(guard, execute)
        self.assertIn("native structural member/reinforcement execution is unavailable", self.service)
        self.assertIn("standalone NextAI workspace", self.service)

    def test_detail_views_are_native_objects_but_save_reopen_is_not_claimed(self):
        self.assertIn('"views"', self.service)
        self.assertIn('save_reopen = "not_performed"', self.service)
        self.assertFalse(self.registry["safety"]["save_close_reopen_acceptance_claimed"])

    def test_no_local_calculation_or_reinforcement_sizing_is_claimed(self):
        safety = self.registry["safety"]
        self.assertFalse(safety["local_structural_calculation_performed"])
        self.assertFalse(safety["reinforcement_sizing_or_code_approval_claimed"])
        self.assertFalse(safety["reinforcement_bar_creation_performed_by_rebar_detail"])
        self.assertTrue(any("external-result-to-native-bar compiler" in item for item in self.registry["limitations"]))


if __name__ == "__main__":
    unittest.main()
