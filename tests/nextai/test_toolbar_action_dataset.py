from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "training" / "nextai" / "operator_phase3"))
from build_toolbar_action_dataset import Phase3DatasetError, validate_toolbar_action_trace


def canonical_hash(value):
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    ).hexdigest()


def make_record(**overrides):
    host = "autocad"
    tool_id = "autocad.draw_line"
    schema_version = "autocad-native-v1"
    schema = {
        "type": "object",
        "properties": {"start": {"type": "array"}, "end": {"type": "array"}},
        "required": ["start", "end"],
    }
    tool = {
        "host": host,
        "tool_id": tool_id,
        "schema_version": schema_version,
        "schema": schema,
    }
    surface = {
        "surface_id": "ID_LINE",
        "surface_type": "ribbon_button",
        "label": "Line",
        "panel_path": "Home / Draw",
        "native_command_identifier": "LINE",
        "native_tool_id": tool_id,
        "tool_schema_version": schema_version,
        "input_schema_sha256": canonical_hash(schema),
        "visible": True,
        "enabled": True,
        "screenshot_sha256": "a" * 64,
        "screen_rect": {"x": 24, "y": 84, "width": 34, "height": 34},
    }
    catalogue = {
        "schema_version": "nextai.native-ui-action-surface.v1",
        "host_id": host,
        "application_version": "2027",
        "captured_at_utc": "2026-12-24T08:00:00+00:00",
        "read_only": True,
        "actions_invoked": False,
        "ui_capture": {
            "capture_source": "active_application_window",
            "process_id": 321,
            "window_title": "Autodesk AutoCAD 2027",
            "captured_at_utc": "2026-12-24T08:00:00+00:00",
            "image_width": 1920,
            "image_height": 1080,
            "visual_input_sheet_id": "autocad-ui-screen",
            "screenshot_sha256": "a" * 64,
        },
        "discovery_source": {
            "live_runtime": True,
            "method": "Autodesk.Windows.ComponentManager.Ribbon",
        },
        "surface_items": [surface],
    }
    catalogue["catalogue_sha256"] = canonical_hash(catalogue)
    arguments = {"start": [0, 0], "end": [5000, 0]}
    ui_ref = {
        "surface_id": "ID_LINE",
        "surface_type": "ribbon_button",
        "label": "Line",
        "panel_path": "Home / Draw",
        "native_command_identifier": "LINE",
        "native_tool_id": tool_id,
        "tool_schema_version": schema_version,
        "input_schema_sha256": canonical_hash(schema),
        "catalogue_sha256": catalogue["catalogue_sha256"],
    }
    record = {
        "record_id": "phase3-autocad-trace-001",
        "toolbar_action_training_ready": True,
        "allocation_bucket": host,
        "host_scope": [host],
        "project_lineage_id": "project-lineage-A",
        "runtime": {
            "hosts": {host: {"application_version": "2027", "process_id": 321}},
            "available_tools": [tool],
        },
        "native_ui_catalogue": catalogue,
        "visual_inputs": [{
            "sheet_id": "autocad-ui-screen",
            "kind": "workspace_snapshot",
            "discipline": "architecture",
            "title": "AutoCAD 2027 Home ribbon and active drawing",
            "scale": "screen pixels",
            "artifact": {"path": "visuals/autocad-ui-screen.png", "sha256": "a" * 64},
            "source": {
                "source_type": "native_application_session",
                "terms_reviewed": True,
                "permission_status": "granted",
                "license": "Internal live application capture",
            },
        }],
        "actions": [{
            "sequence": 0,
            "host": host,
            "tool_id": tool_id,
            "tool_schema_version": schema_version,
            "arguments": arguments,
            "status": "succeeded",
            "ui_surface_ref": ui_ref,
        }],
        "model_io": {
            "contract": "nextai_action_plan.v2",
            "input": {
                "available_native_tools": [tool],
                "native_ui_catalogue": catalogue,
            },
            "target": {
                "schema_version": "2.0.0",
                "steps": [{
                    "tool": tool_id,
                    "tool_schema_version": schema_version,
                    "arguments": arguments,
                }],
            },
        },
    }
    record.update(overrides)
    return record


class ToolbarActionDatasetTests(unittest.TestCase):
    def test_accepts_a_versioned_live_toolbar_trace_with_exact_tool_and_schema_link(self):
        report = validate_toolbar_action_trace(make_record())
        self.assertEqual(report["host"], "autocad")
        self.assertEqual(report["application_version"], "2027")
        self.assertEqual(report["ui_surface_count"], 1)
        self.assertEqual(report["surface_count_used"], 1)
        self.assertEqual(report["action_count"], 1)

    def test_rejects_a_trace_without_a_real_application_screenshot_receipt(self):
        record = make_record()
        del record["native_ui_catalogue"]["ui_capture"]
        payload = dict(record["native_ui_catalogue"])
        payload.pop("catalogue_sha256")
        record["native_ui_catalogue"]["catalogue_sha256"] = canonical_hash(payload)
        record["model_io"]["input"]["native_ui_catalogue"] = record["native_ui_catalogue"]
        record["actions"][0]["ui_surface_ref"]["catalogue_sha256"] = record["native_ui_catalogue"]["catalogue_sha256"]
        with self.assertRaisesRegex(Phase3DatasetError, "missing its active-application screenshot receipt"):
            validate_toolbar_action_trace(record)

    def test_rejects_a_control_without_pixel_grounding_in_the_screenshot(self):
        record = make_record()
        del record["native_ui_catalogue"]["surface_items"][0]["screen_rect"]
        payload = dict(record["native_ui_catalogue"])
        payload.pop("catalogue_sha256")
        record["native_ui_catalogue"]["catalogue_sha256"] = canonical_hash(payload)
        record["model_io"]["input"]["native_ui_catalogue"] = record["native_ui_catalogue"]
        record["actions"][0]["ui_surface_ref"]["catalogue_sha256"] = record["native_ui_catalogue"]["catalogue_sha256"]
        with self.assertRaisesRegex(Phase3DatasetError, "no pixel rectangle"):
            validate_toolbar_action_trace(record)

    def test_rejects_a_trace_not_marked_toolbar_action_ready(self):
        record = make_record(toolbar_action_training_ready=False)
        with self.assertRaisesRegex(Phase3DatasetError, "not finalized as toolbar-action training-ready"):
            validate_toolbar_action_trace(record)

    def test_rejects_a_toolbar_action_without_the_exact_observed_surface_reference(self):
        record = make_record()
        del record["actions"][0]["ui_surface_ref"]
        with self.assertRaisesRegex(Phase3DatasetError, "has no exact UI surface reference"):
            validate_toolbar_action_trace(record)

    def test_rejects_a_tool_schema_hash_that_does_not_match_the_live_tool(self):
        record = make_record()
        record["native_ui_catalogue"]["surface_items"][0]["input_schema_sha256"] = "f" * 64
        payload = dict(record["native_ui_catalogue"])
        payload.pop("catalogue_sha256")
        record["native_ui_catalogue"]["catalogue_sha256"] = canonical_hash(payload)
        record["model_io"]["input"]["native_ui_catalogue"] = record["native_ui_catalogue"]
        action_ref = record["actions"][0]["ui_surface_ref"]
        action_ref["catalogue_sha256"] = record["native_ui_catalogue"]["catalogue_sha256"]
        with self.assertRaisesRegex(Phase3DatasetError, "schema hash differs"):
            validate_toolbar_action_trace(record)

    def test_rejects_ui_catalogue_from_another_host_or_version(self):
        record = make_record()
        record["native_ui_catalogue"]["application_version"] = "2026"
        payload = dict(record["native_ui_catalogue"])
        payload.pop("catalogue_sha256")
        record["native_ui_catalogue"]["catalogue_sha256"] = canonical_hash(payload)
        record["model_io"]["input"]["native_ui_catalogue"] = record["native_ui_catalogue"]
        with self.assertRaisesRegex(Phase3DatasetError, "application version differs"):
            validate_toolbar_action_trace(record)

    def test_rejects_model_input_catalogue_that_differs_from_the_executed_surface_catalogue(self):
        record = make_record()
        record["model_io"]["input"]["native_ui_catalogue"] = {"schema_version": "fake"}
        with self.assertRaisesRegex(Phase3DatasetError, "model saw a different UI catalogue"):
            validate_toolbar_action_trace(record)

    def test_rejects_action_plan_step_that_does_not_match_the_successful_native_action(self):
        record = make_record()
        record["model_io"]["target"]["steps"][0]["tool"] = "autocad.delete_all"
        with self.assertRaisesRegex(Phase3DatasetError, "does not match the successfully executed native tool"):
            validate_toolbar_action_trace(record)

    def test_rejects_a_non_action_plan_contract_for_phase3_toolbar_action_training(self):
        record = make_record()
        record["model_io"]["contract"] = "nextai_designer_control.v1"
        with self.assertRaisesRegex(Phase3DatasetError, "requires the native action-plan v2 contract"):
            validate_toolbar_action_trace(record)


if __name__ == "__main__":
    unittest.main(verbosity=2)
