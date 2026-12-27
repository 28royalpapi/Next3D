from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
MODULE_PATH = ROOT / "adapters" / "freecad" / "NextAIWorkbench" / "phase3_live_tools.py"
MODULE_SPEC = importlib.util.spec_from_file_location("nextai_freecad_phase3_live_tools", MODULE_PATH)
MODULE = importlib.util.module_from_spec(MODULE_SPEC)
assert MODULE_SPEC and MODULE_SPEC.loader
MODULE_SPEC.loader.exec_module(MODULE)
FreeCADPhase3ManifestError = MODULE.FreeCADPhase3ManifestError
build_freecad_phase3_session_manifest = MODULE.build_freecad_phase3_session_manifest


class FreeCADPhase3LiveToolManifestTests(unittest.TestCase):
    def setUp(self):
        self.catalogue = {
            "host_id": "freecad",
            "application_version": "1.1.0",
            "active_workbench": "DraftWorkbench",
            "captured_at_utc": "2026-12-27T08:30:00+00:00",
            "catalogue_sha256": "a" * 64,
            "capture_bounds": {"x": 0, "y": 0, "width": 1000, "height": 700},
            "discovery_source": {
                "registered_commands": "FreeCADGui.listCommands",
                "toolbars": "live QMainWindow.findChildren(QToolBar)/QAction",
                "control_geometry": "QToolBar.widgetForAction/mapTo(main_window)/visibleRegion",
                "read_only": True,
                "actions_invoked": False,
            },
            "toolbars": [{
                "title": "Draft tray",
                "object_name": "Draft tray",
                "visible": True,
                "enabled": True,
                "actions": [{
                    "object_name": "Draft_Line",
                    "text": "Line",
                    "tooltip": "Create a line",
                    "command_data": "Draft_Line",
                    "visible": True,
                    "enabled": True,
                    "control_fully_visible": True,
                    "screen_rect": {"x": 20, "y": 30, "width": 40, "height": 30},
                }],
            }],
        }
        self.registry = [{
            "name": "create_draft_line",
            "description": "Create native Draft line",
            "parameters": {
                "type": "object",
                "properties": {
                    "start": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 3},
                    "end": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 3},
                },
                "required": ["start", "end"],
                "additionalProperties": False,
            },
            "read_only": False,
        }]
        self.visual_source = {
            "source_type": "native_application_session",
            "terms_reviewed": True,
            "permission_status": "granted",
            "license": "internal native application session capture",
        }

    def build(self, *, catalogue=None, registry=None, tool_registry_schema_version="1.0.0"):
        return build_freecad_phase3_session_manifest(
            application_version="1.1.0",
            native_ui_catalogue=catalogue or self.catalogue,
            registry_tools=registry or self.registry,
            visual_source=self.visual_source,
            tool_registry_schema_version=tool_registry_schema_version,
        )

    def test_exposes_only_visible_live_toolbar_actions_with_matching_typed_schemas(self):
        manifest = self.build()
        self.assertEqual(manifest["host_id"], "freecad")
        self.assertEqual(manifest["active_workbench"], "DraftWorkbench")
        self.assertEqual([x["tool_id"] for x in manifest["available_tools"]], ["freecad.create_draft_line"])
        surface = manifest["surface_bindings"][0]
        self.assertEqual(surface["native_command_identifier"], "Draft_Line")
        self.assertEqual(surface["locator"], {
            "name": "Line", "control_type": "Button",
            "screen_rect": {"x": 20, "y": 30, "width": 40, "height": 30},
        })
        self.assertEqual(surface["screen_rect"], {"x": 20, "y": 30, "width": 40, "height": 30})
        self.assertEqual(surface["coordinate_space"], "active_main_window_capture")
        self.assertEqual(surface["tool_schema_version"], "1.0.0")
        self.assertEqual(len(surface["input_schema_sha256"]), 64)
        self.assertTrue(manifest["read_only"])
        self.assertFalse(manifest["actions_invoked"])

    def test_tool_schema_version_matches_the_execution_registry_version(self):
        manifest = self.build(tool_registry_schema_version="2.4.1")
        self.assertEqual(manifest["available_tools"][0]["schema_version"], "2.4.1")
        self.assertEqual(manifest["surface_bindings"][0]["tool_schema_version"], "2.4.1")

    def test_excludes_inactive_or_disabled_workbench_controls(self):
        catalogue = dict(self.catalogue)
        catalogue["toolbars"] = [{
            "title": "Part Design",
            "visible": True,
            "enabled": True,
            "actions": [{
                "object_name": "PartDesign_Pad",
                "text": "Pad",
                "visible": False,
                "enabled": False,
            }],
        }]
        with self.assertRaisesRegex(FreeCADPhase3ManifestError, "no visible, enabled toolbar actions"):
            self.build(catalogue=catalogue)

    def test_excludes_qt_visible_but_offscreen_toolbar_button(self):
        catalogue = json.loads(json.dumps(self.catalogue))
        action = catalogue["toolbars"][0]["actions"][0]
        action["control_fully_visible"] = False
        action["screen_rect"] = {"x": 1379, "y": 61, "width": 33, "height": 33}
        with self.assertRaisesRegex(FreeCADPhase3ManifestError, "no visible, enabled toolbar actions"):
            self.build(catalogue=catalogue)

    def test_excludes_control_rect_that_exceeds_capture_bounds_even_when_flagged_visible(self):
        catalogue = json.loads(json.dumps(self.catalogue))
        catalogue["toolbars"][0]["actions"][0]["screen_rect"] = {
            "x": 980, "y": 680, "width": 40, "height": 30,
        }
        with self.assertRaisesRegex(FreeCADPhase3ManifestError, "no visible, enabled toolbar actions"):
            self.build(catalogue=catalogue)

    def test_excludes_distinct_commands_sharing_one_toolbar_button_rectangle(self):
        catalogue = json.loads(json.dumps(self.catalogue))
        rectangle = dict(catalogue["toolbars"][0]["actions"][0])
        rectangle.update({
            "object_name": "Draft_Rectangle",
            "text": "Rectangle",
            "command_data": "Draft_Rectangle",
        })
        catalogue["toolbars"][0]["actions"].append(rectangle)
        rectangle_tool = {
            "name": "create_draft_rectangle",
            "description": "Create native Draft rectangle",
            "parameters": {
                "type": "object",
                "properties": {
                    "length": {"type": "number"},
                    "width": {"type": "number"},
                },
                "required": ["length", "width"],
                "additionalProperties": False,
            },
            "read_only": False,
        }
        with self.assertRaisesRegex(FreeCADPhase3ManifestError, "no visible, enabled toolbar actions"):
            self.build(catalogue=catalogue, registry=self.registry + [rectangle_tool])

    def test_rejects_duplicate_toolbar_command_in_current_workbench(self):
        catalogue = dict(self.catalogue)
        duplicate = dict(self.catalogue["toolbars"][0]["actions"][0])
        catalogue["toolbars"] = [{
            "title": "Draft",
            "visible": True,
            "enabled": True,
            "actions": [self.catalogue["toolbars"][0]["actions"][0], duplicate],
        }]
        with self.assertRaisesRegex(FreeCADPhase3ManifestError, "appears more than once"):
            self.build(catalogue=catalogue)

    def test_rejects_missing_or_untyped_native_operation(self):
        bad_registry = [{
            "name": "create_draft_line",
            "parameters": {},
            "read_only": False,
        }]
        with self.assertRaisesRegex(FreeCADPhase3ManifestError, "actual parameter schema"):
            self.build(registry=bad_registry)

    def test_rejects_version_mismatch_between_ui_and_live_tools(self):
        with self.assertRaisesRegex(FreeCADPhase3ManifestError, "same FreeCAD release"):
            build_freecad_phase3_session_manifest(
                application_version="1.0.0",
                native_ui_catalogue=self.catalogue,
                registry_tools=self.registry,
                visual_source=self.visual_source,
            )

    def test_rejects_unreviewed_or_unpermitted_workspace_capture(self):
        source = dict(self.visual_source, permission_status="pending")
        with self.assertRaisesRegex(FreeCADPhase3ManifestError, "permission must be reviewed"):
            build_freecad_phase3_session_manifest(
                application_version="1.1.0",
                native_ui_catalogue=self.catalogue,
                registry_tools=self.registry,
                visual_source=source,
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
