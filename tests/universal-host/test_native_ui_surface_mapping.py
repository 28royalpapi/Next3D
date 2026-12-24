from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))
from native_ui_surface_mapping import (
    NativeUiSurfaceMappingError,
    build_native_ui_action_surface_catalogue,
)


def native_tool(host="autocad"):
    schema = {
        "type": "object",
        "properties": {"start": {"type": "array"}, "end": {"type": "array"}},
        "required": ["start", "end"],
    }
    return {
        "host": host,
        "tool_id": f"{host}.draw_line",
        "schema_version": f"{host}-native-v1",
        "schema": schema,
    }


def autodesk_capture():
    return {
        "schema_version": "1.0.0",
        "host_id": "autocad",
        "product": "AutoCAD",
        "application_version": "2027",
        "captured_at_utc": "2026-12-24T08:00:00+00:00",
        "read_only": True,
        "actions_invoked": False,
        "capture_status": "captured_from_active_autodesk_ribbon",
        "discovery_source": "Autodesk.Windows.ComponentManager.Ribbon",
        "tabs": [{
            "title": "Home",
            "panels": [{
                "title": "Draw",
                "items": [{
                    "id": "ID_LINE",
                    "text": "Line",
                    "tooltip": "Create a straight line",
                    "command_parameter": "LINE",
                    "is_visible": True,
                    "is_enabled": True,
                }],
            }],
        }],
        "catalogue_sha256": "a" * 64,
    }


class NativeUiSurfaceMappingTests(unittest.TestCase):
    def test_exact_live_autocad_ribbon_control_maps_to_discovered_schema(self):
        tool = native_tool("autocad")
        result = build_native_ui_action_surface_catalogue(
            host_id="autocad",
            application_version="2027",
            raw_capture=autodesk_capture(),
            available_tools=[tool],
            explicit_bindings=[{
                "selector_kind": "surface_id",
                "selector_value": "ID_LINE",
                "native_tool_id": tool["tool_id"],
                "tool_schema_version": tool["schema_version"],
            }],
            live_runtime_verified=True,
        )
        surface = result["surface_items"][0]
        self.assertEqual(surface["label"], "Line")
        self.assertEqual(surface["native_command_identifier"], "LINE")
        self.assertEqual(surface["panel_path"], "Home / Draw")
        self.assertEqual(surface["native_tool_id"], "autocad.draw_line")
        self.assertEqual(len(surface["input_schema_sha256"]), 64)
        self.assertTrue(result["discovery_source"]["live_runtime"])
        self.assertTrue(result["read_only"])
        self.assertFalse(result["actions_invoked"])
        self.assertEqual(
            result["catalogue_sha256"],
            hashlib.sha256(
                json.dumps(
                    {k: v for k, v in result.items() if k != "catalogue_sha256"},
                    ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False,
                ).encode("utf-8")
            ).hexdigest(),
        )

    def test_refuses_mapping_without_explicit_live_process_confirmation(self):
        tool = native_tool("autocad")
        with self.assertRaisesRegex(NativeUiSurfaceMappingError, "active native application process"):
            build_native_ui_action_surface_catalogue(
                host_id="autocad",
                application_version="2027",
                raw_capture=autodesk_capture(),
                available_tools=[tool],
                explicit_bindings=[{
                    "selector_kind": "surface_id", "selector_value": "ID_LINE",
                    "native_tool_id": tool["tool_id"],
                    "tool_schema_version": tool["schema_version"],
                }],
            )

    def test_refuses_static_or_failed_ribbon_capture(self):
        tool = native_tool("autocad")
        capture = autodesk_capture()
        capture["capture_status"] = "capture_failed"
        with self.assertRaisesRegex(NativeUiSurfaceMappingError, "failed UI inventory"):
            build_native_ui_action_surface_catalogue(
                host_id="autocad", application_version="2027", raw_capture=capture,
                available_tools=[tool], live_runtime_verified=True,
                explicit_bindings=[{
                    "selector_kind": "surface_id", "selector_value": "ID_LINE",
                    "native_tool_id": tool["tool_id"],
                    "tool_schema_version": tool["schema_version"],
                }],
            )

    def test_refuses_an_ambiguous_toolbar_or_ribbon_selector(self):
        tool = native_tool("autocad")
        capture = autodesk_capture()
        duplicate = json.loads(json.dumps(capture["tabs"][0]["panels"][0]["items"][0]))
        duplicate["id"] = "ID_LINE_SECOND"
        capture["tabs"][0]["panels"][0]["items"].append(duplicate)
        with self.assertRaisesRegex(NativeUiSurfaceMappingError, "resolved to 2 controls"):
            build_native_ui_action_surface_catalogue(
                host_id="autocad", application_version="2027", raw_capture=capture,
                available_tools=[tool], live_runtime_verified=True,
                explicit_bindings=[{
                    "selector_kind": "native_command_identifier", "selector_value": "LINE",
                    "native_tool_id": tool["tool_id"],
                    "tool_schema_version": tool["schema_version"],
                }],
            )

    def test_refuses_hidden_or_disabled_controls(self):
        tool = native_tool("autocad")
        capture = autodesk_capture()
        capture["tabs"][0]["panels"][0]["items"][0]["is_enabled"] = False
        with self.assertRaisesRegex(NativeUiSurfaceMappingError, "not visible and enabled"):
            build_native_ui_action_surface_catalogue(
                host_id="autocad", application_version="2027", raw_capture=capture,
                available_tools=[tool], live_runtime_verified=True,
                explicit_bindings=[{
                    "selector_kind": "surface_id", "selector_value": "ID_LINE",
                    "native_tool_id": tool["tool_id"],
                    "tool_schema_version": tool["schema_version"],
                }],
            )

    def test_refuses_version_mismatch_and_native_tool_not_discovered(self):
        tool = native_tool("autocad")
        with self.assertRaisesRegex(NativeUiSurfaceMappingError, "version does not match"):
            build_native_ui_action_surface_catalogue(
                host_id="autocad", application_version="2026", raw_capture=autodesk_capture(),
                available_tools=[tool], live_runtime_verified=True,
                explicit_bindings=[{
                    "selector_kind": "surface_id", "selector_value": "ID_LINE",
                    "native_tool_id": tool["tool_id"],
                    "tool_schema_version": tool["schema_version"],
                }],
            )
        with self.assertRaisesRegex(NativeUiSurfaceMappingError, "not discovered live"):
            build_native_ui_action_surface_catalogue(
                host_id="autocad", application_version="2027", raw_capture=autodesk_capture(),
                available_tools=[tool], live_runtime_verified=True,
                explicit_bindings=[{
                    "selector_kind": "surface_id", "selector_value": "ID_LINE",
                    "native_tool_id": "autocad.delete_everything",
                    "tool_schema_version": tool["schema_version"],
                }],
            )

    def test_freecad_maps_a_live_qaction_from_its_toolbar(self):
        tool = native_tool("freecad")
        capture = {
            "schema_version": "1.0.0",
            "host_id": "freecad",
            "application_version": "1.1.0",
            "captured_at_utc": "2026-12-24T08:10:00+00:00",
            "capture_status": "captured_from_active_freecad_toolbar",
            "discovery_source": {"read_only": True, "actions_invoked": False},
            "toolbars": [{
                "title": "2D Drafting",
                "visible": True,
                "enabled": True,
                "actions": [{
                    "object_name": "Draft_Line",
                    "text": "Line",
                    "tooltip": "Create line",
                    "command_data": "Draft_Line",
                    "visible": True,
                    "enabled": True,
                }],
            }],
            "catalogue_sha256": "b" * 64,
        }
        result = build_native_ui_action_surface_catalogue(
            host_id="freecad", application_version="1.1.0", raw_capture=capture,
            available_tools=[tool], live_runtime_verified=True,
            explicit_bindings=[{
                "selector_kind": "surface_id", "selector_value": "Draft_Line",
                "native_tool_id": tool["tool_id"],
                "tool_schema_version": tool["schema_version"],
            }],
        )
        self.assertEqual(result["surface_items"][0]["surface_type"], "toolbar_action")
        self.assertEqual(result["surface_items"][0]["label"], "Line")

    def test_bimcraft_maps_a_live_mcp_tool_name_to_its_discovered_schema(self):
        tool = native_tool("bimcraft")
        capture = {
            "schema_version": "1.0.0",
            "host_id": "bimcraft",
            "application_version": "1.0.0-pre.1",
            "captured_at_utc": "2026-12-24T08:15:00+00:00",
            "capture_status": "captured_from_live_bimcraft_mcp",
            "discovery_source": {"read_only": True, "actions_invoked": False},
            "mcp_tools": [{
                "name": "draw_line",
                "description": "Create a model line",
                "inputSchema": {"type": "object", "properties": {"points": {"type": "array"}}},
            }],
            "native_command_catalog": [],
        }
        result = build_native_ui_action_surface_catalogue(
            host_id="bimcraft", application_version="1.0.0-pre.1", raw_capture=capture,
            available_tools=[tool], live_runtime_verified=True,
            explicit_bindings=[{
                "selector_kind": "surface_id", "selector_value": "draw_line",
                "native_tool_id": tool["tool_id"],
                "tool_schema_version": tool["schema_version"],
            }],
        )
        self.assertEqual(result["surface_items"][0]["surface_type"], "mcp_tool")
        self.assertEqual(result["surface_items"][0]["label"], "draw_line")


if __name__ == "__main__":
    unittest.main(verbosity=2)
