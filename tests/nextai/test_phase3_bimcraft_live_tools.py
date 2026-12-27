from __future__ import annotations

from pathlib import Path
import hashlib
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "bimcraft"))
from phase3_live_tools import (
    BIMCraftPhase3ManifestError,
    build_bimcraft_phase3_session_manifest,
)
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))
from mcp_client import BIMCraftMCPClient, BIMCraftMCPError


class BIMCraftPhase3LiveManifestTests(unittest.TestCase):
    def setUp(self):
        self.live = {
            "host_id": "bimcraft",
            "server": {"name": "BIMCraft", "version": "0.12.0"},
            "protocol_version": "2025-06-18",
            "read_only": True,
            "actions_invoked": False,
            "discovery_source": {
                "mcp_tools": "live MCP tools/list",
                "native_commands": "live BIMCraft list_commands",
                "read_only": True,
                "actions_invoked": False,
            },
            "mcp_tools": [{
                "name": "script",
                "description": "Execute an atomic native command batch",
                "input_schema": {
                    "type": "object",
                    "properties": {
                        "text": {"type": "string"},
                        "atomic": {"type": "boolean"},
                        "dry_run": {"type": "boolean"},
                    },
                    "required": ["text", "atomic", "dry_run"],
                },
            }],
            "native_command_catalog": {
                "commands": [
                    {
                        "id": "wall",
                        "label": "Wall",
                        "params": [
                            {"name": "start", "type": "array", "items": {"type": "number"}, "required": True},
                            {"name": "end", "type": "array", "items": {"type": "number"}, "required": True},
                            {"name": "height", "type": "number", "required": True},
                        ],
                    },
                    {
                        "id": "room",
                        "label": "Room",
                        "parameters": {
                            "type": "object",
                            "properties": {"name": {"type": "string"}},
                            "required": ["name"],
                            "additionalProperties": False,
                        },
                    },
                    {
                        "id": "script",
                        "label": "Script",
                        "params": [{"name": "text", "type": "string"}],
                    },
                    {
                        "id": "unknown_valued",
                        "label": "Unknown",
                        "params": [{"name": "mystery", "type": "maybe"}],
                    },
                    {
                        "id": "documented_only",
                        "label": "Documented only",
                        "params_doc": "x: wall length in millimetres",
                    },
                ]
            },
            "project_snapshot": {"project": "Test Project"},
        }
        self.privacy = {
            "contains_personal_data": False,
            "redaction_status": "not_needed",
            "permission_status": "granted",
            "license": "User-authorized internal BIMCraft test project",
        }

    def build(self, *, live=None, privacy=None):
        return build_bimcraft_phase3_session_manifest(
            live_surface=live or self.live,
            privacy_review=privacy or self.privacy,
        )

    def normalized_ui_catalogue(self, manifest):
        surfaces = []
        for binding in manifest["surface_bindings"]:
            surfaces.append({
                **binding,
                "screenshot_sha256": "c" * 64,
            })
        catalogue = {
            "schema_version": "nextai.native-ui-action-surface.v1",
            "host_id": "bimcraft",
            "application_version": manifest["application_version"],
            "captured_at_utc": "2026-12-27T08:30:00+00:00",
            "read_only": True,
            "actions_invoked": False,
            "discovery_source": {
                "live_runtime": True,
                "source": "BIMCraft live MCP tools/list and list_commands",
            },
            "ui_capture": {
                "capture_source": "active_application_window",
                "process_id": 4321,
                "process_name": "BIMCraft.exe",
                "window_title": "BIMCraft - Test Project",
                "image_width": 1280,
                "image_height": 720,
                "screenshot_sha256": "c" * 64,
                "visual_input_sheet_id": "workspace_snapshot",
            },
            "surface_items": surfaces,
        }
        catalogue["catalogue_sha256"] = hashlib.sha256(
            json.dumps(catalogue, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":"), allow_nan=False).encode("utf-8")
        ).hexdigest()
        return catalogue

    def test_admits_only_live_native_commands_with_explicit_parameter_types(self):
        result = self.build()
        self.assertEqual(result["host_id"], "bimcraft")
        self.assertEqual(result["application_version"], "0.12.0")
        self.assertEqual(result["protocol_version"], "2025-06-18")
        self.assertEqual(
            {item["native_command_identifier"] for item in result["available_tools"]},
            {"wall", "room"},
        )
        wall = next(item for item in result["available_tools"] if item["native_command_identifier"] == "wall")
        self.assertEqual(wall["tool_id"], "bimcraft.command.wall")
        self.assertEqual(wall["schema"]["required"], ["start", "end", "height"])
        self.assertEqual(result["admitted_command_count"], 2)
        self.assertEqual(len(result["rejected_commands"]), 3)

    def test_every_admitted_command_maps_to_its_live_mcp_command_surface(self):
        result = self.build()
        ids = {item["native_tool_id"] for item in result["surface_bindings"]}
        self.assertEqual(ids, {item["tool_id"] for item in result["available_tools"]})
        self.assertTrue(all(item["surface_type"] == "mcp_command" for item in result["surface_bindings"]))
        self.assertTrue(all(item["visible"] and item["enabled"] for item in result["surface_bindings"]))
        self.assertEqual(len(result["script_mcp_schema_sha256"]), 64)
        self.assertFalse(result["actions_invoked"])

    def test_rejects_untrusted_script_schema_or_missing_live_tools(self):
        live = dict(self.live)
        live["mcp_tools"] = []
        with self.assertRaisesRegex(BIMCraftPhase3ManifestError, "tools/list result is missing"):
            self.build(live=live)

    def test_rejects_unknown_types_instead_of_guessing_from_description(self):
        live = {
            **self.live,
            "native_command_catalog": {
                "commands": [{
                    "id": "only_unknown",
                    "label": "Unknown",
                    "params": [{"name": "value", "type": "custom-unknown"}],
                }]
            },
        }
        with self.assertRaisesRegex(BIMCraftPhase3ManifestError, "no native commands"):
            self.build(live=live)

    def test_rejects_a_prose_only_command_catalogue(self):
        live = {**self.live, "native_command_catalog": {
            "commands": [{
                "id": "documented_only",
                "label": "Documented",
                "params_doc": "width: dimension in mm",
            }]
        }}
        with self.assertRaisesRegex(BIMCraftPhase3ManifestError, "no native commands"):
            self.build(live=live)

    def test_requires_explicit_privacy_and_training_permission(self):
        with self.assertRaisesRegex(BIMCraftPhase3ManifestError, "Permission to use the active BIMCraft workspace"):
            self.build(privacy={**self.privacy, "permission_status": "pending"})
        with self.assertRaisesRegex(BIMCraftPhase3ManifestError, "absent of personal data"):
            self.build(privacy={**self.privacy, "contains_personal_data": True, "redaction_status": "pending"})

    def test_native_dispatch_requires_user_approval_and_exact_live_tool_schema(self):
        manifest = self.build()
        wall = next(item for item in manifest["available_tools"] if item["native_command_identifier"] == "wall")
        calls = []
        states = iter([{"elements": 1}, {"elements": 2}])
        client = object.__new__(BIMCraftMCPClient)
        client.read_only = False
        client.build_phase3_session_manifest = lambda **kwargs: manifest
        client.inspect_model = lambda: next(states)
        client.execute_atomic = lambda steps, approved=False: calls.append((steps, approved)) or {"status": "dry_run_and_execute_passed"}

        pending = client.execute_phase3_native_tool(
            tool_id=wall["tool_id"],
            tool_schema_version=wall["schema_version"],
            arguments={"start": [0, 0], "end": [1000, 0], "height": 3000},
            approved=False,
            session_manifest=manifest,
            native_ui_catalogue=self.normalized_ui_catalogue(manifest),
        )
        self.assertEqual(pending["status"], "awaiting_user_approval")
        self.assertEqual(calls, [])

        result = client.execute_phase3_native_tool(
            tool_id=wall["tool_id"],
            tool_schema_version=wall["schema_version"],
            arguments={"start": [0, 0], "end": [1000, 0], "height": 3000},
            approved=True,
            session_manifest=manifest,
            native_ui_catalogue=self.normalized_ui_catalogue(manifest),
        )
        self.assertEqual(result["status"], "succeeded")
        self.assertTrue(result["observable_model_change"])
        self.assertEqual(result["ui_surface_ref"]["surface_id"], "bimcraft.command.wall")
        self.assertEqual(
            result["ui_surface_ref"]["catalogue_sha256"],
            self.normalized_ui_catalogue(manifest)["catalogue_sha256"],
        )
        self.assertEqual(calls[0][0], [{
            "command": "wall",
            "params": {"start": [0, 0], "end": [1000, 0], "height": 3000},
        }])
        self.assertTrue(calls[0][1])

    def test_native_dispatch_rejects_stale_schema_or_invalid_arguments(self):
        manifest = self.build()
        wall = next(item for item in manifest["available_tools"] if item["native_command_identifier"] == "wall")
        client = object.__new__(BIMCraftMCPClient)
        client.read_only = False
        client.build_phase3_session_manifest = lambda **kwargs: manifest
        client.inspect_model = lambda: {"elements": 1}
        client.execute_atomic = lambda *args, **kwargs: self.fail("Must reject before execution.")
        with self.assertRaisesRegex(BIMCraftMCPError, "schema version changed"):
            client.execute_phase3_native_tool(
                tool_id=wall["tool_id"],
                tool_schema_version="stale-version",
                arguments={"start": [0, 0], "end": [1, 1], "height": 3},
                approved=True,
                session_manifest=manifest,
                native_ui_catalogue=self.normalized_ui_catalogue(manifest),
            )
        with self.assertRaisesRegex(BIMCraftMCPError, "Invalid arguments"):
            client.execute_phase3_native_tool(
                tool_id=wall["tool_id"],
                tool_schema_version=wall["schema_version"],
                arguments={"start": [0, 0], "height": 3},
                approved=True,
                session_manifest=manifest,
                native_ui_catalogue=self.normalized_ui_catalogue(manifest),
            )

    def test_native_dispatch_rejects_unobserved_or_disabled_mcp_command_surface(self):
        manifest = self.build()
        wall = next(item for item in manifest["available_tools"] if item["native_command_identifier"] == "wall")
        catalogue = self.normalized_ui_catalogue(manifest)
        catalogue["surface_items"][0]["enabled"] = False
        payload = {key: value for key, value in catalogue.items() if key != "catalogue_sha256"}
        catalogue["catalogue_sha256"] = hashlib.sha256(
            json.dumps(payload, ensure_ascii=False, sort_keys=True,
                       separators=(",", ":"), allow_nan=False).encode("utf-8")
        ).hexdigest()
        client = object.__new__(BIMCraftMCPClient)
        client.read_only = False
        client.build_phase3_session_manifest = lambda **kwargs: manifest
        client.inspect_model = lambda: self.fail("Must reject before inspection.")
        client.execute_atomic = lambda *args, **kwargs: self.fail("Must reject before execution.")
        with self.assertRaisesRegex(BIMCraftMCPError, "not present as an enabled surface"):
            client.execute_phase3_native_tool(
                tool_id=wall["tool_id"],
                tool_schema_version=wall["schema_version"],
                arguments={"start": [0, 0], "end": [1000, 0], "height": 3000},
                approved=True,
                session_manifest=manifest,
                native_ui_catalogue=catalogue,
            )

    def test_native_dispatch_rejects_live_mcp_script_schema_drift(self):
        manifest = self.build()
        wall = next(item for item in manifest["available_tools"] if item["native_command_identifier"] == "wall")
        current = dict(manifest, script_mcp_schema_sha256="0" * 64)
        client = object.__new__(BIMCraftMCPClient)
        client.read_only = False
        client.build_phase3_session_manifest = lambda **kwargs: current
        client.inspect_model = lambda: self.fail("Should reject before inspection.")
        client.execute_atomic = lambda *args, **kwargs: self.fail("Should reject before execution.")
        with self.assertRaisesRegex(BIMCraftMCPError, "command catalogue changed"):
            client.execute_phase3_native_tool(
                tool_id=wall["tool_id"],
                tool_schema_version=wall["schema_version"],
                arguments={"start": [0, 0], "end": [1000, 0], "height": 3000},
                approved=True,
                session_manifest=manifest,
                native_ui_catalogue=self.normalized_ui_catalogue(manifest),
            )

    def test_native_dispatch_does_not_issue_positive_receipt_without_observable_change(self):
        manifest = self.build()
        wall = next(item for item in manifest["available_tools"] if item["native_command_identifier"] == "wall")
        states = iter([{"elements": 1}, {"elements": 1}])
        client = object.__new__(BIMCraftMCPClient)
        client.read_only = False
        client.build_phase3_session_manifest = lambda **kwargs: manifest
        client.inspect_model = lambda: next(states)
        client.execute_atomic = lambda *args, **kwargs: {"result": "returned"}
        result = client.execute_phase3_native_tool(
            tool_id=wall["tool_id"],
            tool_schema_version=wall["schema_version"],
            arguments={"start": [0, 0], "end": [1000, 0], "height": 3000},
            approved=True,
            session_manifest=manifest,
            native_ui_catalogue=self.normalized_ui_catalogue(manifest),
        )
        self.assertEqual(result["status"], "execution_unverified_no_observable_change")
        self.assertFalse(result["observable_model_change"])

    def test_rejects_a_command_catalogue_without_server_or_protocol_identity(self):
        live = {**self.live, "protocol_version": ""}
        with self.assertRaisesRegex(BIMCraftPhase3ManifestError, "serverInfo version"):
            self.build(live=live)


if __name__ == "__main__":
    unittest.main(verbosity=2)
