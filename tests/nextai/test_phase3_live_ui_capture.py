from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "training" / "nextai" / "operator_phase3"))
from capture_live_ui_evidence import (
    Phase3UICaptureError,
    normalise_live_catalogue,
    _validate_privacy_review,
)


def digest(value):
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


class Phase3LiveUICaptureTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.screenshot = Path(self.temp.name) / "active-application.png"
        self.screenshot.write_bytes(b"actual-window-screenshot-fixture")
        self.schema = {
            "type": "object",
            "properties": {
                "start": {"type": "array", "items": {"type": "number"}},
                "end": {"type": "array", "items": {"type": "number"}},
            },
            "required": ["start", "end"],
            "additionalProperties": False,
        }
        self.manifest = {
            "host_id": "autocad",
            "application_version": "AutoCAD 2027",
            "expected_process_names": ["acad.exe"],
            "available_tools": [{
                "host": "autocad",
                "tool_id": "autocad.draw_line",
                "schema_version": "autocad-native-2027",
                "schema": self.schema,
            }],
            "surface_bindings": [{
                "surface_id": "autocad.home.draw.line",
                "surface_type": "ribbon_button",
                "label": "Line",
                "panel_path": ["Home", "Draw"],
                "native_command_identifier": "LINE",
                "native_tool_id": "autocad.draw_line",
                "tool_schema_version": "autocad-native-2027",
                "input_schema_sha256": digest(self.schema),
                "locator": {
                    "automation_id": "RibbonLineButton",
                    "control_type": "Button",
                },
            }],
        }
        self.controls = [{
            "automation_id": "RibbonLineButton",
            "name": "Line",
            "control_type": "Button",
            "parent_path": ["Home", "Draw"],
            "visible": True,
            "enabled": True,
            "screen_rect": {"left": 120, "top": 240, "right": 170, "bottom": 290},
        }]

    def tearDown(self):
        self.temp.cleanup()

    def capture(self, *, controls=None, manifest=None, process_name="acad.exe"):
        return normalise_live_catalogue(
            host_manifest=manifest or self.manifest,
            process_id=4321,
            process_name=process_name,
            window_title="Autodesk AutoCAD 2027 - Drawing1.dwg",
            window_rect=(100, 200, 1100, 900),
            screenshot_path=self.screenshot,
            screenshot_width=1000,
            screenshot_height=700,
            controls=self.controls if controls is None else controls,
            captured_at_utc="2026-12-27T08:00:00+00:00",
        )

    def test_captures_exact_live_control_to_native_tool_binding(self):
        catalogue = self.capture()
        self.assertEqual(catalogue["schema_version"], "nextai.native-ui-action-surface.v1")
        self.assertTrue(catalogue["read_only"])
        self.assertFalse(catalogue["actions_invoked"])
        self.assertTrue(catalogue["discovery_source"]["live_runtime"])
        self.assertEqual(catalogue["ui_capture"]["process_id"], 4321)
        self.assertEqual(catalogue["ui_capture"]["capture_source"], "active_application_window")
        self.assertEqual(catalogue["surface_items"][0]["native_tool_id"], "autocad.draw_line")
        self.assertEqual(catalogue["surface_items"][0]["screen_rect"],
                         {"x": 20, "y": 40, "width": 50, "height": 50})
        self.assertEqual(catalogue["surface_items"][0]["input_schema_sha256"], digest(self.schema))
        actual_hash = catalogue.pop("catalogue_sha256")
        self.assertEqual(actual_hash, digest(catalogue))

    def test_rejects_ambiguous_exact_locator_instead_of_guessing(self):
        duplicate = dict(self.controls[0])
        duplicate["screen_rect"] = {"left": 220, "top": 240, "right": 270, "bottom": 290}
        with self.assertRaisesRegex(Phase3UICaptureError, "exactly one"):
            self.capture(controls=[self.controls[0], duplicate])

    def test_rejects_hidden_or_disabled_toolbar_controls(self):
        hidden = dict(self.controls[0], visible=False)
        with self.assertRaisesRegex(Phase3UICaptureError, "hidden or disabled"):
            self.capture(controls=[hidden])

    def test_rejects_schema_drift_between_binding_and_live_tool(self):
        manifest = json.loads(json.dumps(self.manifest))
        manifest["surface_bindings"][0]["input_schema_sha256"] = "0" * 64
        with self.assertRaisesRegex(Phase3UICaptureError, "schema hash differs"):
            self.capture(manifest=manifest)

    def test_rejects_documentation_or_other_process_instead_of_active_host(self):
        with self.assertRaisesRegex(Phase3UICaptureError, "does not match"):
            self.capture(process_name="notepad.exe")

    def test_rejects_missing_live_tool_schema(self):
        manifest = json.loads(json.dumps(self.manifest))
        manifest["available_tools"] = []
        with self.assertRaisesRegex(Phase3UICaptureError, "did not provide live native tool schemas"):
            self.capture(manifest=manifest)


    def test_supports_bimcraft_live_mcp_tool_without_fabricating_a_toolbar_button(self):
        manifest = {
            "host_id": "bimcraft",
            "application_version": "BIMCraft 1.0.0-pre.1",
            "expected_process_names": ["bimcraft.exe"],
            "available_tools": [{
                "host": "bimcraft",
                "tool_id": "bimcraft.execute",
                "schema_version": "mcp-0.12.0",
                "schema": {
                    "type": "object",
                    "properties": {"command": {"type": "string"}, "parameters": {"type": "object"}},
                    "required": ["command", "parameters"],
                },
            }],
            "surface_bindings": [{
                "surface_id": "bimcraft.mcp.execute",
                "surface_type": "mcp_tool",
                "label": "execute",
                "panel_path": ["MCP tools"],
                "native_command_identifier": "execute",
                "native_tool_id": "bimcraft.execute",
                "tool_schema_version": "mcp-0.12.0",
                "visible": True,
                "enabled": True,
            }],
        }
        catalogue = normalise_live_catalogue(
            host_manifest=manifest,
            process_id=9876,
            process_name="bimcraft.exe",
            window_title="BIMCraft - Project1",
            window_rect=(100, 200, 1100, 900),
            screenshot_path=self.screenshot,
            screenshot_width=1000,
            screenshot_height=700,
            controls=[],
            captured_at_utc="2026-12-27T08:00:00+00:00",
        )
        surface = catalogue["surface_items"][0]
        self.assertEqual(surface["surface_type"], "mcp_tool")
        self.assertEqual(surface["native_tool_id"], "bimcraft.execute")
        self.assertNotIn("screen_rect", surface)
        self.assertFalse(catalogue["actions_invoked"])

    def test_requires_privacy_review_or_completed_redaction(self):
        with self.assertRaisesRegex(Phase3UICaptureError, "explicit privacy review"):
            _validate_privacy_review(None)
        with self.assertRaisesRegex(Phase3UICaptureError, "may contain personal data"):
            _validate_privacy_review({"contains_personal_data": True, "redaction_status": "pending"})
        self.assertEqual(
            _validate_privacy_review({"contains_personal_data": False, "redaction_status": "not_needed"}),
            {"contains_personal_data": False, "redaction_status": "not_needed"},
        )
        self.assertEqual(
            _validate_privacy_review({"contains_personal_data": True, "redaction_status": "complete"}),
            {"contains_personal_data": True, "redaction_status": "complete"},
        )

    def test_rejects_fuzzy_only_locator(self):
        manifest = json.loads(json.dumps(self.manifest))
        manifest["surface_bindings"][0]["locator"] = {"name": "Lin"}
        with self.assertRaisesRegex(Phase3UICaptureError, "exact name plus control_type"):
            self.capture(manifest=manifest)


if __name__ == "__main__":
    unittest.main(verbosity=2)
