import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
CATALOG = ROOT / "docs/next-ai/catalogs/BIMCRAFT_NATIVE_COMMANDS.v1.json"
SERVICE = ROOT / "apps/NextAI.Desktop/BIMCraftMcpService.cs"


class BimCraftMepCommandSurfaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
        cls.commands = {item["id"]: item for item in cls.catalog["commands"]}
        cls.service = SERVICE.read_text(encoding="utf-8")

    def test_live_catalog_contains_native_mep_route_and_network_commands(self):
        for command_id in ("pipe", "duct", "wire", "ground_conductor", "down_conductor"):
            self.assertIn(command_id, self.commands)
            self.assertEqual(self.commands[command_id]["registration_kind"], "edit")
            self.assertTrue(self.commands[command_id]["undoable"])
        self.assertIn("network", self.commands)
        self.assertEqual(self.commands["network"]["registration_kind"], "other")
        self.assertFalse(self.commands["network"]["undoable"])

    def test_native_mep_route_schemas_are_described_by_live_catalog_not_invented(self):
        for command_id in ("pipe", "duct", "wire"):
            description = self.commands[command_id]["parameters"]
            for required_hint in ("points:", "type?", "level?", "offset?", "end_offset?", "system?"):
                self.assertIn(required_hint, description)
        self.assertIn("Revit has no tool for it", self.commands["network"]["parameters"])

    def test_nextai_executes_only_live_catalogue_command_ids(self):
        self.assertIn("ExecuteLiveBimCraftCommand", self.service)
        self.assertIn("ValidateLiveExecuteArguments(records, commandId, parameters)", self.service)
        self.assertIn('CallTool("execute", arguments.Clone())', self.service)
        self.assertIn("LoadCommandRecords()", self.service)

    def test_bimcraft_undo_is_receipt_bound_and_verifies_exact_snapshot_restore(self):
        self.assertIn("ExecuteNativeBimCraftUndo", self.service)
        self.assertIn("expectedAfter", self.service)
        self.assertIn("restoredHash", self.service)
        self.assertIn("native undo did not restore the exact pre-operation model snapshot", self.service)

    def test_limitations_distinguish_live_native_mep_commands_from_missing_orchestration(self):
        self.assertIn("live native pipe, duct, wire and network commands", self.service)
        self.assertIn("cross-host coordinated MEP orchestration", self.service)


if __name__ == "__main__":
    unittest.main(verbosity=2)
