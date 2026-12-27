from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))
MODULE_PATH = ROOT / "adapters" / "bimcraft" / "phase3_live_tools.py"
MODULE_SPEC = importlib.util.spec_from_file_location("nextai_bimcraft_phase3_live_tools", MODULE_PATH)
MODULE = importlib.util.module_from_spec(MODULE_SPEC)
assert MODULE_SPEC and MODULE_SPEC.loader
MODULE_SPEC.loader.exec_module(MODULE)
BIMCraftPhase3ManifestError = MODULE.BIMCraftPhase3ManifestError
build_bimcraft_phase3_session_manifest = MODULE.build_bimcraft_phase3_session_manifest


class BIMCraftPhase3LiveToolsTests(unittest.TestCase):
    def setUp(self):
        self.execute_schema = {
            "type": "object",
            "properties": {
                "command": {"type": "string"},
                "params": {"type": "object"},
            },
            "required": ["command"],
        }
        self.tools = [
            {"name": "execute", "inputSchema": self.execute_schema},
            {"name": "inspect_model", "inputSchema": {"type": "object"}},
            {"name": "list_commands", "inputSchema": {"type": "object"}},
            {"name": "query_elements", "inputSchema": {"type": "object"}},
            {"name": "script", "inputSchema": {"type": "object"}},
        ]
        self.commands = [
            {
                "id": "wall",
                "label": "Wall",
                "menu": "Architecture > Wall",
                "params": "{points: [[x,y], ...], closed?, type?, level?, height?}",
            },
            {
                "id": "door",
                "label": "Door",
                "menu": "Architecture > Door",
                "params": "{at: [x,y] | wall: id, offset?, type?}",
            },
        ]
        self.visual_source = {
            "source_type": "native_application_session",
            "terms_reviewed": True,
            "permission_status": "granted",
            "license": "User-authorized internal NextAI Phase 3 native application session",
        }

    def control(self, command_id="wall", label="Wall", rect=None):
        return {
            "command_id": command_id,
            "label": label,
            "visible": True,
            "enabled": True,
            "control_fully_visible": True,
            "control_type": "Button",
            "screen_rect": rect or {"x": 48, "y": 215, "width": 173, "height": 30},
        }

    def build(self, controls=None, commands=None, tools=None):
        return build_bimcraft_phase3_session_manifest(
            server_version="0.12.0",
            protocol_version="2025-03-26",
            mcp_tools=tools or self.tools,
            command_catalogue=commands or self.commands,
            visible_controls=controls or [self.control()],
            visual_source=self.visual_source,
            capture_bounds={"width": 1229, "height": 720},
        )

    def test_binds_visible_wall_control_to_live_execute_schema(self):
        manifest = self.build()
        self.assertEqual(manifest["host_id"], "bimcraft")
        self.assertEqual(manifest["application_version"], "0.12.0")
        self.assertEqual(manifest["mcp_protocol_version"], "2025-03-26")
        self.assertEqual(manifest["surface_bindings"][0]["surface_id"],
                         "bimcraft:Architecture:Wall:wall")
        surface = manifest["surface_bindings"][0]
        self.assertEqual(surface["native_command_identifier"], "wall")
        self.assertEqual(surface["native_tool_id"], "bimcraft.execute")
        self.assertEqual(surface["tool_schema_version"], "2025-03-26")
        self.assertEqual(surface["screen_rect"]["x"], 48)
        self.assertEqual(manifest["available_tools"][0]["schema"], self.execute_schema)
        self.assertTrue(manifest["read_only"])
        self.assertFalse(manifest["actions_invoked"])

    def test_rejects_command_not_in_live_command_catalogue(self):
        with self.assertRaisesRegex(BIMCraftPhase3ManifestError, "absent from live list_commands"):
            self.build(controls=[self.control("pipe", "Pipe")])

    def test_rejects_visible_label_that_does_not_match_native_command(self):
        with self.assertRaisesRegex(BIMCraftPhase3ManifestError, "label differs"):
            self.build(controls=[self.control("wall", "Exterior Wall")])

    def test_rejects_control_rectangle_outside_application_capture(self):
        rect = {"x": 1200, "y": 700, "width": 80, "height": 40}
        with self.assertRaisesRegex(BIMCraftPhase3ManifestError, "outside the captured"):
            self.build(controls=[self.control(rect=rect)])

    def test_rejects_hidden_or_disabled_control(self):
        control = self.control()
        control["enabled"] = False
        with self.assertRaisesRegex(BIMCraftPhase3ManifestError, "hidden or disabled"):
            self.build(controls=[control])

    def test_rejects_mcp_execute_schema_that_is_not_command_params(self):
        tools = [dict(x) for x in self.tools]
        tools[0] = {"name": "execute", "inputSchema": {"type": "object", "properties": {"script": {"type": "string"}}}}
        with self.assertRaisesRegex(BIMCraftPhase3ManifestError, "execute schema"):
            self.build(tools=tools)


if __name__ == "__main__":
    unittest.main(verbosity=2)
