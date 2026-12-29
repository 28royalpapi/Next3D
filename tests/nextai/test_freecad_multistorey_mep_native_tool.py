from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
DISPATCHER_PATH = ROOT / "adapters/freecad/NextAIWorkbench/native_action_dispatcher.py"
BUILDER_PATH = ROOT / "adapters/freecad/NextAIWorkbench/mep_native_builder.py"

SPEC = importlib.util.spec_from_file_location("nextai_freecad_native_dispatcher", DISPATCHER_PATH)
DISPATCHER = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(DISPATCHER)


class FreeCADMultiStoreyMepNativeToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dispatcher_source = DISPATCHER_PATH.read_text(encoding="utf-8")
        cls.builder_source = BUILDER_PATH.read_text(encoding="utf-8")

    def test_multistorey_mep_is_advertised_as_an_exact_write_tool(self):
        tools = DISPATCHER.build_live_tools()
        matches = [item for item in tools if item["tool_id"] == "freecad.create_multistorey_mep_sheets"]
        self.assertEqual(len(matches), 1)
        tool = matches[0]
        self.assertEqual(tool["host"], "freecad")
        self.assertFalse(tool["read_only"])
        schema = tool["schema"]
        self.assertEqual(schema["type"], "object")
        self.assertEqual(schema["required"], ["mep_package_json"])
        self.assertEqual(schema["properties"]["mep_package_json"]["type"], "string")
        self.assertEqual(schema["properties"]["mep_package_json"]["maxLength"], 1_000_000)
        self.assertFalse(schema["additionalProperties"])
        expected_hash = hashlib.sha256(DISPATCHER._canonical(schema)).hexdigest()
        self.assertEqual(tool["schema_sha256"], expected_hash)

    def test_native_action_dispatch_calls_the_existing_multistorey_builder(self):
        self.assertIn('if tool_id == "freecad.create_multistorey_mep_sheets":', self.dispatcher_source)
        self.assertIn('arguments.get("mep_package_json")', self.dispatcher_source)
        self.assertIn("build_native_multistorey_mep_sheets(", self.dispatcher_source)
        self.assertIn("user_approved=True", self.dispatcher_source)
        self.assertIn("expected_sheet_count", self.dispatcher_source)
        self.assertIn("sheet_receipts", self.dispatcher_source)
        self.assertIn("native_object_ids", self.dispatcher_source)
        self.assertIn('"saved": bool(doc.FileName)', self.dispatcher_source)

    def test_receipt_verifies_each_sheet_and_each_new_native_object(self):
        self.assertIn("mep_receipt.get(\"sheet_count\") != expected_sheet_count", self.dispatcher_source)
        self.assertIn("len(sheet_receipts) != expected_sheet_count", self.dispatcher_source)
        self.assertIn("obj.Name in before_names", self.dispatcher_source)
        self.assertIn("not shape.isNull() and shape.isValid()", self.dispatcher_source)
        self.assertIn('"sheet_receipts_verified": len(sheet_receipts)', self.dispatcher_source)

    def test_multistorey_mep_action_is_receipt_bound_undoable(self):
        self.assertIn('"freecad.create_multistorey_mep_sheets", "freecad.create_mechanical_part"', self.dispatcher_source)
        self.assertIn("target_tool in {", self.dispatcher_source)
        self.assertIn("target_action_reversed", self.dispatcher_source)

    def test_builder_requires_separate_mep_approval_and_rejects_construction_claims(self):
        start = self.builder_source.index("def build_native_multistorey_mep_sheets(")
        method = self.builder_source[start:]
        self.assertIn("user_approved is not True", method)
        self.assertIn('mep_package.get("drawing_type") != "multi_storey_mep_sheet_package"', method)
        self.assertIn('mep_package.get("approval_required_before_native_host_write") is not True', method)
        self.assertIn('mep_package.get("construction_approved") is not False', method)
        self.assertIn('mep_package.get("engineering_compliance_certified") is not False', method)
        self.assertIn("Each multi-storey MEP sheet must contain exactly its labelled discipline", method)
        self.assertIn("doc.abortTransaction()", method)


if __name__ == "__main__":
    unittest.main(verbosity=2)
