from __future__ import annotations

import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
REGISTRY = ROOT / "adapters" / "universal-host" / "bimcraft-mep-command-contracts.v1.json"
CONTRACTS = ROOT / "adapters" / "dotnet-workspace" / "NextAI.DotNetWorkspace" / "BimCraftMepCommandContracts.cs"
MCP = ROOT / "apps" / "NextAI.McpServer" / "Program.cs"
SERVICE = ROOT / "apps" / "NextAI.Desktop" / "BIMCraftMcpService.cs"


class BimCraftMepCommandContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
        cls.contracts = CONTRACTS.read_text(encoding="utf-8")
        cls.mcp = MCP.read_text(encoding="utf-8")
        cls.service = SERVICE.read_text(encoding="utf-8")

    def test_registry_is_pinned_and_explicitly_nextai_authored(self):
        upstream = self.registry["upstream"]
        self.assertEqual(upstream["repository"], "https://github.com/IPedrax/BIMCraft")
        self.assertEqual(upstream["commit"], "e589172ce701d087185d8e83b665591dda675a1f")
        self.assertEqual(upstream["source_path"], "crates/core/src/commands.rs")
        self.assertEqual(self.registry["evidence_class"], "NEXTAI_LOCAL_TYPED_PARAMETER_CONTRACTS")
        self.assertIn("not claimed to be an upstream-published JSON Schema", upstream["semantics"])

    def test_only_real_native_wire_duct_pipe_routes_are_typed(self):
        commands = self.registry["commands"]
        self.assertEqual(set(commands), {"wire", "duct", "pipe"})
        self.assertEqual(commands["wire"]["discipline"], "electrical")
        self.assertEqual(commands["duct"]["discipline"], "mechanical")
        self.assertEqual(commands["pipe"]["discipline"], "plumbing")
        for command in commands.values():
            schema = command["parameter_schema"]
            self.assertEqual(schema["type"], "object")
            self.assertIn("points", schema["required"])
            self.assertFalse(schema["additionalProperties"])

    def test_route_coordinates_require_explicit_level_for_2d_and_consistent_dimension(self):
        self.assertIn('if (dimension == 2)', self.contracts)
        self.assertIn('A 2D BIMCraft MEP route must name its exact native level.', self.contracts)
        self.assertIn('A BIMCraft MEP route cannot mix 2D and 3D points.', self.contracts)
        self.assertIn('3D BIMCraft MEP coordinates already include absolute height', self.contracts)

    def test_pipe_slope_and_duct_roll_limits_are_enforced(self):
        self.assertIn('hasSlope && (commandId != "pipe"', self.contracts)
        self.assertIn('hasEndOffset)', self.contracts)
        self.assertIn('Only a BIMCraft pipe accepts slope_arrow.', self.contracts)
        self.assertIn('Only a BIMCraft duct accepts roll.', self.contracts)
        duct_schema = self.registry["commands"]["duct"]["parameter_schema"]
        self.assertEqual(duct_schema["properties"]["roll"]["enum"], [0, 90, 180, 270])
        self.assertTrue(self.registry["commands"]["pipe"]["parameter_schema"]["properties"]["slope_arrow"]["type"] == "boolean")

    def test_planner_requires_all_requested_live_undoable_commands_with_local_contracts(self):
        self.assertIn("BimCraftMepCommandContracts.CommandsForDiscipline(discipline)", self.mcp)
        self.assertIn("BimCraftMepCommandContracts.LiveContractCompatible(", self.mcp)
        self.assertIn("all_requested_disciplines_have_nextai_local_parameter_contracts", self.mcp)
        self.assertIn("parameter_contract_evidence = \"NEXTAI_LOCAL_SCHEMA_DERIVED_FROM_PINNED_BIMCRAFT_SOURCE\"", self.mcp)
        self.assertIn("native_server_publishes_per_command_json_schema = bimCraftNativeMepSchemasPublished", self.mcp)
        self.assertIn('TryGetProperty("parameter_schema"', self.mcp)
        self.assertIn("command.ParameterSchema", self.mcp)
        self.assertIn("parameter_schema_source", self.mcp)
        self.assertIn("parameter_description = command.Parameters", self.mcp)
        self.assertIn("BimCraftMepCommandContracts.LiveContractCompatible(", self.mcp)

    def test_live_command_prose_and_provider_json_schema_are_separate_evidence(self):
        self.assertIn("string Parameters", self.mcp)
        self.assertIn("string ParameterSchema", self.mcp)
        self.assertIn('TryGetProperty("parameter_schema"', self.mcp)
        self.assertIn("HasJsonObjectParameterSchema(command.ParameterSchema)", self.mcp)
        self.assertIn("parameter_description = command.Parameters", self.mcp)
        self.assertIn("parameter_schema_available = typedParameters", self.mcp)
        self.assertIn("native_server_publishes_per_command_json_schema = bimCraftNativeMepSchemasPublished", self.mcp)

    def test_desktop_revalidates_live_command_before_direct_and_atomic_script_writes(self):
        self.assertIn("BimCraftMepCommandContracts.Validate(commandId, parameters, records[commandId])", self.service)
        self.assertIn("BimCraftMepCommandContracts.Validate(commandId, parameters.RootElement, record)", self.service)
        self.assertIn("ValidateLiveBimCraftScript(script)", self.service)

    def test_runtime_loads_the_same_embedded_registry_used_by_reviewers(self):
        project = (ROOT / "adapters" / "dotnet-workspace" / "NextAI.DotNetWorkspace" / "NextAI.DotNetWorkspace.csproj").read_text(encoding="utf-8")
        self.assertIn('EmbeddedResource Include="../../universal-host/bimcraft-mep-command-contracts.v1.json"', project)
        self.assertIn("GetManifestResourceStream", self.contracts)
        self.assertIn("Registry.Value.RootElement", self.contracts)

    def test_native_schema_readiness_is_not_conflated_with_nextai_local_contract_readiness(self):
        self.assertIn("direct_typed_execution_ready = described.Any(command => command.direct_typed_execution_ready)", self.mcp)
        self.assertIn("nextai_local_parameter_contract_ready = executable", self.mcp)
        self.assertIn("nextai_native_route_eligible = executable", self.mcp)

    def test_multistorey_mep_units_read_canonical_building_intent_level_identity(self):
        self.assertIn('TryGetProperty("id", out JsonElement idNode)', self.mcp)
        self.assertIn('TryGetProperty("name", out JsonElement nameNode)', self.mcp)
        self.assertIn('TryGetProperty("level_id", out JsonElement compiledIdNode)', self.mcp)
        self.assertIn('TryGetProperty("level_name", out JsonElement compiledNameNode)', self.mcp)
        self.assertIn('execution_unit_id = $"{level.LevelId}-{discipline}-mep"', self.mcp)

    def test_bimcraft_network_and_engineering_sizing_are_not_claimed(self):
        safety = self.registry["safety"]
        limitations = self.registry["limitations"]
        self.assertFalse(safety["engineering_sizing_or_code_compliance_claimed"])
        self.assertFalse(safety["cross_level_network_coordination_claimed"])
        self.assertTrue(any("does not size cables, ducts or pipes" in item for item in limitations))
        self.assertTrue(any("connected or calculated" in item for item in limitations))


if __name__ == "__main__":
    unittest.main()
