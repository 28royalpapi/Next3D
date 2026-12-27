from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))
from nextai_host_core import (
    HostContractError,
    HostSessionRegistry,
    _schema_error,
)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(canonical(value).encode("utf-8")).hexdigest()


class NativeToolSchemaValidationTests(unittest.TestCase):
    def setUp(self):
        self.schema = {
            "type": "object",
            "properties": {
                "start": {
                    "type": "array",
                    "items": {"type": "number"},
                    "minItems": 2,
                    "maxItems": 3,
                },
                "end": {
                    "type": "array",
                    "items": {"type": "number"},
                    "minItems": 2,
                    "maxItems": 3,
                },
                "layer": {"type": "string", "maxLength": 120},
            },
            "required": ["start", "end"],
            "additionalProperties": False,
        }
        self.tool = {
            "host": "autocad",
            "tool_id": "autocad.draw_line",
            "schema_version": "autocad-2027-native-tools-1.0.0",
            "schema": self.schema,
            "read_only": False,
        }
        self.ui = {
            "schema_version": "nextai.native-ui-action-surface.v1",
            "host_id": "autocad",
            "application_version": "2027",
            "captured_at_utc": "2026-12-27T09:00:00+00:00",
            "read_only": True,
            "actions_invoked": False,
            "discovery_source": {"live_runtime": True, "source": "AutoCAD live ribbon and UIA"},
            "surface_items": [{
                "surface_id": "autocad.home.draw.line",
                "surface_type": "ribbon_button",
                "label": "Line",
                "visible": True,
                "enabled": True,
                "native_tool_id": self.tool["tool_id"],
                "tool_schema_version": self.tool["schema_version"],
                "input_schema_sha256": digest(self.schema),
            }],
            "ui_capture": {
                "capture_source": "active_application_window",
                "process_id": 1234,
                "image_width": 1280,
                "image_height": 720,
                "screenshot_sha256": "b" * 64,
            },
        }
        self.ui["catalogue_sha256"] = digest(self.ui)

    def hello(self):
        return {
            "host": {
                "host_id": "autocad",
                "product_name": "AutoCAD",
                "application_version": "2027",
                "adapter_id": "autocad-managed-dotnet",
                "adapter_version": "0.1.0",
                "operating_system": "windows",
                "api_version": "26.0",
            },
            "capabilities": [
                {"id": "autocad.draw_line", "access": "create", "status": "implemented"},
            ],
            "available_native_tools": [self.tool],
            "phase3_capture_mode": True,
            "phase3_native_ui_catalogue": self.ui,
        }

    def plan(self, arguments=None, *, tool_version=None, tool="autocad.draw_line"):
        return {
            "schema_version": "2.0.0",
            "host": {
                "host_id": "autocad",
                "application_version": "2027",
                "adapter_id": "autocad-managed-dotnet",
                "adapter_version": "0.1.0",
                "operating_system": "windows",
            },
            "steps": [{
                "tool": tool,
                "tool_schema_version": tool_version or self.tool["schema_version"],
                "arguments": arguments or {"start": [0, 0], "end": [1000, 0]},
                "risk": "reversible_change",
                "confirmation": "before_step",
            }],
            "approved_by_user": True,
        }

    def test_validates_nested_native_tool_arguments(self):
        self.assertIsNone(_schema_error({"start": [0, 0], "end": [100, 100]}, self.schema))

    def test_rejects_missing_required_argument(self):
        error = _schema_error({"start": [0, 0]}, self.schema)
        self.assertIn("missing required", error)

    def test_rejects_wrong_array_type_and_too_few_points(self):
        self.assertIn("expected JSON type", _schema_error({"start": "0,0", "end": [1, 1]}, self.schema))
        self.assertIn("minItems", _schema_error({"start": [0], "end": [1, 1]}, self.schema))

    def test_rejects_unrecognized_extra_argument(self):
        self.assertIn("additional property", _schema_error(
            {"start": [0, 0], "end": [1, 1], "eval": "bad"}, self.schema
        ))

    def test_phase3_registration_publishes_live_tool_and_ui_catalogue(self):
        registry = HostSessionRegistry()
        session = registry.register(self.hello())
        self.assertTrue(session["phase3_capture_mode"])
        self.assertEqual(session["available_native_tools"][0]["tool_id"], "autocad.draw_line")
        self.assertEqual(session["available_native_tools"][0]["schema_sha256"], digest(self.schema))
        self.assertEqual(session["phase3_native_ui_catalogue"]["catalogue_sha256"], self.ui["catalogue_sha256"])

    def test_phase3_plan_requires_exact_native_tool_schema_and_valid_arguments(self):
        registry = HostSessionRegistry()
        session = registry.register(self.hello())
        from nextai_host_core import validate_action_plan
        validate_action_plan(self.plan(), session)
        with self.assertRaisesRegex(HostContractError, "schema version"):
            validate_action_plan(self.plan(tool_version="autocad-2026-tools-1.0.0"), session)
        with self.assertRaisesRegex(HostContractError, "Invalid arguments"):
            validate_action_plan(self.plan(arguments={"start": [0, 0], "end": [1, 1], "script": "x"}), session)

    def test_phase3_plan_cannot_use_tool_missing_from_live_catalogue(self):
        registry = HostSessionRegistry()
        session = registry.register(self.hello())
        from nextai_host_core import validate_action_plan
        bad = self.plan(tool="autocad.execute_python")
        with self.assertRaisesRegex(HostContractError, "does not advertise capability"):
            validate_action_plan(bad, session)

    def test_phase3_registration_rejects_catalogue_schema_hash_drift(self):
        registry = HostSessionRegistry()
        hello = self.hello()
        hello["phase3_native_ui_catalogue"]["surface_items"][0]["input_schema_sha256"] = "0" * 64
        hello["phase3_native_ui_catalogue"]["catalogue_sha256"] = digest({
            key: value for key, value in hello["phase3_native_ui_catalogue"].items()
            if key != "catalogue_sha256"
        })
        with self.assertRaisesRegex(HostContractError, "schema hash"):
            registry.register(hello)

    def test_phase3_registration_rejects_hidden_or_disabled_surface(self):
        registry = HostSessionRegistry()
        hello = self.hello()
        hello["phase3_native_ui_catalogue"]["surface_items"][0]["enabled"] = False
        hello["phase3_native_ui_catalogue"]["catalogue_sha256"] = digest({
            key: value for key, value in hello["phase3_native_ui_catalogue"].items()
            if key != "catalogue_sha256"
        })
        with self.assertRaisesRegex(HostContractError, "not visible and enabled"):
            registry.register(hello)

    def test_phase3_registration_rejects_foreign_or_arbitrary_code_tool(self):
        registry = HostSessionRegistry()
        hello = self.hello()
        hello["available_native_tools"][0]["tool_id"] = "revit.draw_line"
        with self.assertRaisesRegex(HostContractError, "host-prefixed"):
            registry.register(hello)
        hello = self.hello()
        hello["available_native_tools"][0]["tool_id"] = "autocad.execute_code"
        with self.assertRaisesRegex(HostContractError, "arbitrary-code"):
            registry.register(hello)

    def test_accepts_existing_read_only_autodesk_ribbon_catalogue_shape(self):
        hello = {
            "host": {
                "host_id": "autocad",
                "product_name": "AutoCAD",
                "application_version": "26.0",
                "adapter_id": "autocad-managed-dotnet",
                "adapter_version": "0.1.0",
                "operating_system": "windows",
            },
            "capabilities": [
                {"id": "autocad.inspect_drawing", "access": "observe", "status": "implemented"}
            ],
            "native_ui_catalog": {
                "schema_version": "1.0.0",
                "host_id": "autocad",
                "application_version": "26.0",
                "read_only": True,
                "actions_invoked": False,
                "discovery_source": "Autodesk.Windows.ComponentManager.Ribbon via reflection",
                "available": True,
                "tabs": [],
                "catalogue_sha256": "c" * 64,
            },
        }
        registry = HostSessionRegistry()
        session = registry.register(hello)
        self.assertEqual(session["native_ui_catalog"]["host_id"], "autocad")
        self.assertFalse(session["phase3_capture_mode"])

    def test_phase3_registration_requires_complete_live_inputs_and_surfaces(self):
        registry = HostSessionRegistry()
        hello = self.hello()
        hello.pop("available_native_tools")
        with self.assertRaisesRegex(HostContractError, "live executable native tool schemas"):
            registry.register(hello)
        hello = self.hello()
        hello["phase3_native_ui_catalogue"]["surface_items"] = []
        hello["phase3_native_ui_catalogue"]["catalogue_sha256"] = digest({
            key: value for key, value in hello["phase3_native_ui_catalogue"].items()
            if key != "catalogue_sha256"
        })
        with self.assertRaisesRegex(HostContractError, "actual observed"):
            registry.register(hello)


if __name__ == "__main__":
    unittest.main(verbosity=2)
