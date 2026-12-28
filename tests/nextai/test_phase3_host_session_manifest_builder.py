from __future__ import annotations

from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "training/nextai/operator_phase3/build_phase3_host_session_manifest.py"
SPEC = importlib.util.spec_from_file_location("phase3_host_session_manifest_builder", SCRIPT)
BUILDER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILDER)


class Phase3HostSessionManifestBuilderTests(unittest.TestCase):
    def setUp(self):
        self.schema = {
            "type": "object",
            "properties": {"start": {"type": "array", "items": {"type": "number"}}},
            "required": ["start"],
            "additionalProperties": False,
        }
        self.schema_hash = BUILDER.sha256_json(self.schema)
        self.now = datetime.now(timezone.utc).isoformat()
        self.review = {
            "schema_version": "nextai.phase3.reviewed-surface-bindings.v1",
            "host_id": "autocad",
            "application_version": "AutoCAD 2027",
            "privacy": {"contains_personal_data": False, "redaction_status": "not_needed"},
            "visual_source": {
                "source_type": "native_application_session",
                "terms_reviewed": True,
                "permission_status": "granted",
                "license": "User-authorized internal native application session capture",
            },
            "bindings": [{
                "surface_id": "autocad.home.draw.line",
                "tab_title": "Home",
                "panel_title": "Draw",
                "item_selector": {"field": "command_parameter", "value": "LINE"},
                "label": "Line",
                "native_command_identifier": "LINE",
                "native_tool_id": "autocad.create_line",
                "tool_schema_version": "1.0.0",
                "locator": {"name": "Line", "control_type": "Button", "parent_path": ["Home", "Draw"]},
            }],
        }
        self.status = {
            "host_id": "autocad",
            "product_name": "AutoCAD",
            "application_version": "AutoCAD 2027",
            "status": "connected",
            "last_seen_utc": self.now,
            "session_id": "autocad-session",
            "document_id": "Drawing1.dwg",
            "available_native_tools": [{
                "host": "autocad",
                "tool_id": "autocad.create_line",
                "schema_version": "1.0.0",
                "schema": self.schema,
                "schema_sha256": self.schema_hash,
                "read_only": False,
            }],
            "native_ui_catalog": {
                "host_id": "autocad",
                "application_version": "AutoCAD 2027",
                "available": True,
                "capture_status": "captured_from_active_autodesk_ribbon",
                "read_only": True,
                "actions_invoked": False,
                "tabs": [{
                    "title": "Home",
                    "panels": [{
                        "title": "Draw",
                        "items": [{
                            "id": "RibbonLineButton",
                            "text": "Line",
                            "command_parameter": "LINE",
                            "is_visible": True,
                            "is_enabled": True,
                            "children": [],
                        }],
                    }],
                }],
            },
        }

    def test_candidate_export_preserves_exact_live_controls_without_fabricating_bindings(self):
        report = BUILDER.list_autodesk_surface_candidates(self.status, "autocad", 30)
        self.assertEqual(report["status"], "REVIEW_REQUIRED_NOT_AN_EXECUTABLE_HOST_MANIFEST")
        self.assertEqual(report["candidate_count"], 1)
        item = report["observed_ribbon_items"][0]
        self.assertEqual(item["tab_title"], "Home")
        self.assertEqual(item["panel_title"], "Draw")
        self.assertEqual(item["command_parameter"], "LINE")
        self.assertTrue(item["admissible_for_reviewed_binding"])
        self.assertFalse(report["actions_invoked"])
        self.assertNotIn("surface_bindings", report)

    def test_exact_active_autocad_ribbon_item_binds_to_live_tool_schema(self):
        result = BUILDER.build_autodesk_manifest(self.status, self.review, "autocad", 30)
        self.assertEqual(result["host_id"], "autocad")
        self.assertEqual(result["surface_bindings"][0]["native_tool_id"], "autocad.create_line")
        self.assertEqual(result["surface_bindings"][0]["input_schema_sha256"], self.schema_hash)
        self.assertEqual(result["surface_bindings"][0]["locator"]["parent_path"], ["Home", "Draw"])
        self.assertFalse(result["actions_invoked"])
        self.assertTrue(result["read_only"])

    def test_rejects_ambiguous_duplicate_ribbon_items(self):
        self.status["native_ui_catalog"]["tabs"][0]["panels"][0]["items"].append(
            dict(self.status["native_ui_catalog"]["tabs"][0]["panels"][0]["items"][0])
        )
        with self.assertRaisesRegex(BUILDER.ManifestBuildError, "must match one item; found 2"):
            BUILDER.build_autodesk_manifest(self.status, self.review, "autocad", 30)

    def test_rejects_hidden_or_disabled_ribbon_item(self):
        self.status["native_ui_catalog"]["tabs"][0]["panels"][0]["items"][0]["is_enabled"] = False
        with self.assertRaisesRegex(BUILDER.ManifestBuildError, "not positively visible and enabled"):
            BUILDER.build_autodesk_manifest(self.status, self.review, "autocad", 30)

    def test_rejects_label_mismatch_and_command_identity_drift(self):
        bad = json.loads(json.dumps(self.review))
        bad["bindings"][0]["label"] = "Line Tool"
        with self.assertRaisesRegex(BUILDER.ManifestBuildError, "label must exactly equal"):
            BUILDER.build_autodesk_manifest(self.status, bad, "autocad", 30)
        bad = json.loads(json.dumps(self.review))
        bad["bindings"][0]["native_command_identifier"] = "PLINE"
        with self.assertRaisesRegex(BUILDER.ManifestBuildError, "does not exactly match"):
            BUILDER.build_autodesk_manifest(self.status, bad, "autocad", 30)

    def test_rejects_schema_hash_drift_and_missing_live_tool(self):
        self.status["available_native_tools"][0]["schema_sha256"] = "0" * 64
        with self.assertRaisesRegex(BUILDER.ManifestBuildError, "fingerprint does not match"):
            BUILDER.build_autodesk_manifest(self.status, self.review, "autocad", 30)
        self.status["available_native_tools"] = []
        with self.assertRaisesRegex(BUILDER.ManifestBuildError, "not published live"):
            BUILDER.build_autodesk_manifest(self.status, self.review, "autocad", 30)

    def test_rejects_stale_disconnected_or_wrong_version_connector_status(self):
        old = dict(self.status)
        old["last_seen_utc"] = "2000-01-01T00:00:00+00:00"
        with self.assertRaisesRegex(BUILDER.ManifestBuildError, "stale"):
            BUILDER.build_autodesk_manifest(old, self.review, "autocad", 30)
        old = dict(self.status)
        old["status"] = "disconnected"
        with self.assertRaisesRegex(BUILDER.ManifestBuildError, "not currently connected"):
            BUILDER.build_autodesk_manifest(old, self.review, "autocad", 30)
        old = dict(self.status)
        old["application_version"] = "AutoCAD 2026"
        with self.assertRaisesRegex(BUILDER.ManifestBuildError, "exact currently connected"):
            BUILDER.build_autodesk_manifest(old, self.review, "autocad", 30)

    def test_bimcraft_uses_live_tools_list_and_list_commands_as_callable_mcp_surfaces(self):
        execute_schema = {
            "type": "object",
            "properties": {"command": {"type": "string"}, "params": {"type": "object"}},
            "required": ["command", "params"],
        }
        execute_hash = BUILDER.sha256_json(execute_schema)
        status = {
            "host_id": "bimcraft",
            "application_version": "1.0.0-pre.1",
            "status": "connected",
            "last_seen_utc": self.now,
            "session_id": "bimcraft-session",
            "document_id": "Project1",
            "available_native_tools": [{
                "host": "bimcraft", "tool_id": "bimcraft.execute",
                "schema_version": "mcp-2025-03-26-0.12.0",
                "schema": execute_schema, "schema_sha256": execute_hash, "read_only": False,
            }],
            "native_ui_catalog": {
                "host_id": "bimcraft",
                "capture_status": "captured_from_live_bimcraft_mcp",
                "read_only": True,
                "actions_invoked": False,
                "mcp_tools": [{"name": "execute", "inputSchema": execute_schema}],
                "native_command_catalog": {
                    "content": [{
                        "type": "text",
                        "text": json.dumps({
                            "commands": [{
                                "id": "wall", "label": "Wall", "menu": "Architecture>Wall",
                                "params": "points: Vec3[]; thickness?: number",
                            }]
                        }),
                    }]
                },
            },
        }
        privacy = {
            "privacy": {"contains_personal_data": False, "redaction_status": "not_needed"},
            "visual_source": {
                "source_type": "native_application_session",
                "terms_reviewed": True,
                "permission_status": "granted",
                "license": "User-authorized",
            },
        }
        manifest = BUILDER.build_bimcraft_manifest(status, privacy, ["BIMCraft.exe"], 30)
        commands = [x for x in manifest["surface_bindings"] if x["surface_type"] == "mcp_command"]
        self.assertEqual(len(commands), 1)
        self.assertEqual(commands[0]["native_command_identifier"], "wall")
        self.assertEqual(commands[0]["native_tool_id"], "bimcraft.execute")
        self.assertEqual(commands[0]["input_schema_sha256"], execute_hash)
        self.assertEqual(manifest["expected_process_names"], ["BIMCraft.exe"])

    def test_bimcraft_rejects_mcp_tool_schema_drift_from_connector_registry(self):
        execute_schema = {
            "type": "object",
            "properties": {"command": {"type": "string"}, "params": {"type": "object"}},
            "required": ["command", "params"],
        }
        altered_schema = {
            "type": "object",
            "properties": {"command": {"type": "string"}, "params": {"type": "object"}, "force": {"type": "boolean"}},
            "required": ["command", "params"],
        }
        status = {
            "host_id": "bimcraft", "application_version": "1.0.0-pre.1",
            "status": "connected", "last_seen_utc": self.now,
            "available_native_tools": [{
                "host": "bimcraft", "tool_id": "bimcraft.execute",
                "schema_version": "mcp-2025-03-26-0.12.0",
                "schema": execute_schema, "schema_sha256": BUILDER.sha256_json(execute_schema),
                "read_only": False,
            }],
            "native_ui_catalog": {
                "host_id": "bimcraft", "capture_status": "captured_from_live_bimcraft_mcp",
                "read_only": True, "actions_invoked": False,
                "mcp_tools": [{"name": "execute", "inputSchema": altered_schema}],
                "native_command_catalog": {"commands": [{
                    "id": "wall", "label": "Wall", "parameters": "points: Vec3[]",
                }]},
            },
        }
        review = {
            "privacy": {"contains_personal_data": False, "redaction_status": "not_needed"},
            "visual_source": {"source_type": "native_application_session", "terms_reviewed": True,
                              "permission_status": "granted", "license": "User-authorized"},
        }
        with self.assertRaisesRegex(BUILDER.ManifestBuildError, "schema differs from the active NextAI host-tool registry"):
            BUILDER.build_bimcraft_manifest(status, review, ["BIMCraft.exe"], 30)

    def test_bimcraft_rejects_missing_command_catalogue_or_execute_schema(self):
        status = {
            "host_id": "bimcraft", "application_version": "1.0",
            "status": "connected", "last_seen_utc": self.now,
            "native_ui_catalog": {
                "host_id": "bimcraft", "capture_status": "captured_from_live_bimcraft_mcp",
                "read_only": True, "actions_invoked": False,
                "mcp_tools": [{"name": "execute", "inputSchema": {
                    "type": "object",
                    "properties": {"command": {"type": "string"}, "params": {"type": "object"}},
                }}],
                "native_command_catalog": [],
            },
            "available_native_tools": [{
                "host": "bimcraft", "tool_id": "bimcraft.execute",
                "schema_version": "mcp-2025-03-26-0.12.0",
                "schema": {"type": "object", "properties": {"command": {"type": "string"}, "params": {"type": "object"}}},
                "read_only": False,
            }],
        }
        review = {
            "privacy": {"contains_personal_data": False, "redaction_status": "not_needed"},
            "visual_source": {"source_type": "native_application_session", "terms_reviewed": True,
                              "permission_status": "granted", "license": "User-authorized"},
        }
        with self.assertRaisesRegex(BUILDER.ManifestBuildError, "live list_commands catalogue"):
            BUILDER.build_bimcraft_manifest(status, review, ["BIMCraft.exe"], 30)


if __name__ == "__main__":
    unittest.main(verbosity=2)
