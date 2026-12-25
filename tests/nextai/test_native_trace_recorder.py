from __future__ import annotations

import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[2] / "adapters/universal-host/native_trace_recorder.py"
SPEC = importlib.util.spec_from_file_location("native_trace_recorder", MODULE_PATH)
recorder_module = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
sys.modules[SPEC.name] = recorder_module
SPEC.loader.exec_module(recorder_module)

NativeHostIdentity = recorder_module.NativeHostIdentity
NativeTraceRecorder = recorder_module.NativeTraceRecorder
NativeTraceCaptureError = recorder_module.NativeTraceCaptureError
aggregate_trace_records = recorder_module.aggregate_trace_records


def write_image(path: Path, seed: int = 0) -> Path:
    """Write a lightweight PNG header fixture with distinct, hashable bytes."""
    width = height = 512
    payload = bytearray(bytes([137]) + b"PNG" + bytes([13, 10, 26, 10]))
    payload.extend((13).to_bytes(4, "big"))
    payload.extend(b"IHDR")
    payload.extend(width.to_bytes(4, "big"))
    payload.extend(height.to_bytes(4, "big"))
    payload.extend(bytes([8, 2, 0, 0, 0]))
    payload.extend(bytes([seed % 256]) * 1024)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)
    return path


def base_task(**updates):
    task = {
        "prompt": "Inspect the current two-bedroom floor plan and prepare the approved native edits.",
        "task_type": "inspect",
        "domain": "workflow",
        "scenario_family": "workspace_inspection",
        "confirmed_specification": {"plot_width_mm": 20000, "plot_depth_mm": 15000},
        "acceptance_requirements": ["native_recompute", "save_close_reopen"],
    }
    task.update(updates)
    return task


def designer_target():
    return {
        "message": "I have prepared the reviewed native operation proposal.",
        "brief_updates": {},
        "floor_plan": {
            "schema_version": "1.0.0",
            "units": "mm",
            "envelope": {"width_mm": 12000, "depth_mm": 9000},
            "wall_height_mm": 3000,
            "wall_thickness_mm": 200,
            "grid": None,
            "rooms": [{
                "id": "living", "name": "Living Room", "space_type": "living",
                "rect": {"x_mm": 0, "y_mm": 0, "width_mm": 5000, "depth_mm": 4000},
            }],
            "openings": [],
            "roof": {"type": "flat", "pitch_degrees": 0, "thickness_mm": 150,
                     "overhang_mm": 0, "ridge_direction": "x"},
        },
        "building_spec": None,
    }


class NativeTraceRecorderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.project = self.root / "source-project.FCStd"
        self.project.write_bytes(b"native FreeCAD project bytes")
        self.image = write_image(self.root / "ground.png", 9)
        self.identity = NativeHostIdentity(
            host_id="freecad",
            application_version="1.0.0",
            tool_schema_version="freecad-native-v1",
            session_id="session-freecad-001",
            process_id=4321,
            adapter_id="freecad-native-workbench",
            adapter_version="0.2.0",
        )
        self.tool = {
            "host": "freecad",
            "tool_id": "freecad.create_floor_plan",
            "schema_version": "freecad-native-v1",
            "schema": {
                "type": "object",
                "properties": {"plan": {"type": "object"}},
                "required": ["plan"],
            },
        }
        self.recorder = NativeTraceRecorder(
            self.root / "collection",
            identity=self.identity,
            split="train",
            allocation_bucket="freecad",
            project_lineage_id="freecad-project-lineage-001",
            task=base_task(),
            model_contract="nextai_designer_control.v1",
            model_input={
                "host_context": {"host_id": "freecad", "application_version": "1.0.0"},
                "confirmed_brief": {"bedrooms": 2},
                "user_message": "Inspect this native plan and prepare the requested edits.",
            },
            model_target=designer_target(),
            initial_workspace_state={"document": "Apartment.FCStd", "object_count": 2},
            available_tools=[self.tool],
            project_source={
                "source_type": "user_owned",
                "terms_reviewed": True,
                "permission_status": "granted",
                "license": "user-consented-private-training",
                "user_consent": True,
            },
            privacy={"contains_personal_data": False, "redaction_status": "not_needed"},
            visual_inputs=[{
                "sheet_id": "ground-plan",
                "kind": "architectural_floor_plan",
                "discipline": "architecture",
                "level_id": "ground",
                "title": "Ground floor plan",
                "scale": "1:100",
                "image_path": str(self.image),
                "source": {
                    "source_type": "user_owned",
                    "terms_reviewed": True,
                    "permission_status": "granted",
                    "license": "user-consented-private-training",
                    "user_consent": True,
                },
            }],
            record_id="freecad-trace-record-001",
        )

    def tearDown(self):
        self.temp.cleanup()

    def make_domain_recorder(self, host, domain, service_discipline=None):
        identity = NativeHostIdentity(
            host_id=host,
            application_version="2026.0",
            tool_schema_version=host + "-native-v1",
            session_id="session-" + host + "-scope",
            process_id=5000,
            adapter_id=host + "-native-adapter",
            adapter_version="0.3.0",
        )
        task = base_task(
            prompt="Reconstruct the dimensioned engineering reference using this native host.",
            task_type="create",
            domain=domain,
            scenario_family="mechanical_scope_guard" if domain in ("mechanical_design", "mechanical_parts") else "mep_scope_guard",
        )
        if service_discipline is not None:
            task["service_discipline"] = service_discipline
        tool = {
            "host": host,
            "tool_id": host + ".create_test_native_geometry",
            "schema_version": host + "-native-v1",
            "schema": {
                "type": "object",
                "properties": {"geometry": {"type": "object"}},
                "required": ["geometry"],
            },
        }
        return NativeTraceRecorder(
            self.root / ("collection-" + host + "-" + domain),
            identity=identity,
            split="train",
            allocation_bucket=host,
            project_lineage_id=host + "-scope-lineage",
            task=task,
            model_contract="nextai_action_plan.v2",
            model_input={
                "host_context": {"host_id": host, "application_version": "2026.0"},
                "user_message": "Reconstruct the requested engineering drawing.",
            },
            model_target={"task_family": domain, "native_operation_plan": {"operations": []}},
            initial_workspace_state={"document": "ScopeTest", "object_count": 1},
            available_tools=[tool],
            project_source={
                "source_type": "user_owned",
                "terms_reviewed": True,
                "permission_status": "granted",
                "license": "user-consented-private-training",
                "user_consent": True,
            },
            privacy={"contains_personal_data": False, "redaction_status": "not_needed"},
            visual_inputs=[{
                "sheet_id": "mechanical-source",
                "kind": "mechanical_plan",
                "discipline": "mechanical",
                "title": "Dimensioned mechanical reference",
                "scale": "1:1",
                "image_path": str(self.image),
                "source": {
                    "source_type": "user_owned",
                    "terms_reviewed": True,
                    "permission_status": "granted",
                    "license": "user-consented-private-training",
                    "user_consent": True,
                },
            }],
            record_id=host + "-" + domain + "-scope-record",
        )

    def test_mechanical_machining_parts_are_admitted_only_for_autocad_and_freecad(self):
        for host in ("autocad", "freecad"):
            with self.subTest(host=host):
                recorder = self.make_domain_recorder(host, "mechanical_parts")
                self.assertEqual(recorder.identity.host_id, host)
        for host in ("revit", "bimcraft"):
            with self.subTest(host=host):
                with self.assertRaisesRegex(NativeTraceCaptureError, "only in AutoCAD and FreeCAD"):
                    self.make_domain_recorder(host, "mechanical_parts")

    def test_mechanical_parts_trace_schema_restricts_host_scope(self):
        schema_path = Path(__file__).resolve().parents[2] / (
            "training/nextai/operator_phase2/native-operator-trace-v1.schema.json"
        )
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        domains = schema["properties"]["task"]["properties"]["domain"]["enum"]
        self.assertIn("mechanical_parts", domains)
        restrictions = [
            item for item in schema.get("allOf", [])
            if item.get("if", {}).get("properties", {}).get("task", {})
            .get("properties", {}).get("domain", {}).get("enum")
            == ["mechanical_design", "mechanical_parts"]
        ]
        self.assertTrue(restrictions, "Machining-part host restriction must be encoded in the trace schema.")
        allowed_hosts = restrictions[0]["then"]["properties"]["host_scope"]["items"]["enum"]
        self.assertEqual(allowed_hosts, ["autocad", "freecad"])

    def test_legacy_mechanical_design_domain_cannot_bypass_machining_host_scope(self):
        for host in ("revit", "bimcraft"):
            with self.subTest(host=host):
                with self.assertRaisesRegex(NativeTraceCaptureError, "only in AutoCAD and FreeCAD"):
                    self.make_domain_recorder(host, "mechanical_design")

    def test_mechanical_building_services_mep_remains_valid_in_all_four_hosts(self):
        for host in ("autocad", "revit", "freecad", "bimcraft"):
            with self.subTest(host=host):
                recorder = self.make_domain_recorder(host, "mep", service_discipline="mechanical")
                self.assertEqual(recorder.task["service_discipline"], "mechanical")

    def record_one_success(self):
        self.recorder.record_action(
            tool_id="freecad.create_floor_plan",
            tool_schema_version="freecad-native-v1",
            arguments={"plan": {"schema_version": "1.0.0"}},
            native_result={"created_object_ids": ["Wall001", "Room001"], "recompute": "PASS"},
            transaction_id="freecad-transaction-001",
            before_state={"document": "Apartment.FCStd", "object_count": 2},
            after_state={"document": "Apartment.FCStd", "object_count": 6},
        )

    def finalize_ok(self):
        self.record_one_success()
        record_path = self.recorder.finalize(
            saved_native_project=self.project,
            round_trip_evidence={
                "close_confirmed": True,
                "reopen_confirmed": True,
                "reopened_process_id": self.identity.process_id,
                "reopened_document_identity": "Apartment.FCStd",
                "reopened_project_path": str(self.project),
                "reopened_state": {"document": "Apartment.FCStd", "object_count": 6},
            },
            validation_checks=[
                {"check_id": "native_recompute", "status": "PASS"},
                {"check_id": "save_close_reopen", "status": "PASS"},
            ],
        )
        return record_path

    def test_record_is_written_only_after_successful_native_action_and_round_trip(self):
        record_path = self.finalize_ok()
        record = json.loads(record_path.read_text(encoding="utf-8"))
        self.assertEqual(record["schema_version"], "nextai.native-operator-trace.v1")
        self.assertEqual(record["allocation_bucket"], "freecad")
        self.assertEqual(record["actions"][0]["native_result"]["created_object_ids"], ["Wall001", "Room001"])
        self.assertTrue(record["round_trip"]["close_confirmed"])
        self.assertTrue(record["round_trip"]["reopen_confirmed"])
        self.assertTrue((self.root / "collection" / record["provenance"]["capture_receipt"]["path"]).is_file())

    def test_failed_native_operation_is_never_recorded_as_positive_training(self):
        with self.assertRaisesRegex(NativeTraceCaptureError, "Only a successful native operation"):
            self.recorder.record_action(
                tool_id="freecad.create_floor_plan",
                tool_schema_version="freecad-native-v1",
                arguments={"plan": {}},
                native_result={"error": "operation failed"},
                transaction_id="failed-tx",
                before_state={"document": "Apartment.FCStd", "object_count": 2},
                after_state={"document": "Apartment.FCStd", "object_count": 2},
                status="failed",
            )

    def test_queued_plan_without_native_action_cannot_be_finalized(self):
        with self.assertRaisesRegex(NativeTraceCaptureError, "without successful native host actions"):
            self.recorder.finalize(
                saved_native_project=self.project,
                round_trip_evidence={
                    "close_confirmed": True,
                    "reopen_confirmed": True,
                    "reopened_process_id": self.identity.process_id,
                    "reopened_project_path": str(self.project),
                    "reopened_state": {"document": "Apartment.FCStd", "object_count": 2},
                },
                validation_checks=[
                    {"check_id": "native_recompute", "status": "PASS"},
                    {"check_id": "save_close_reopen", "status": "PASS"},
                ],
            )

    def test_close_or_reopen_missing_prevents_trace_publication(self):
        self.record_one_success()
        with self.assertRaisesRegex(NativeTraceCaptureError, "must be closed and reopened"):
            self.recorder.finalize(
                saved_native_project=self.project,
                round_trip_evidence={
                    "close_confirmed": True,
                    "reopen_confirmed": False,
                    "reopened_process_id": self.identity.process_id,
                    "reopened_project_path": str(self.project),
                    "reopened_state": {"document": "Apartment.FCStd", "object_count": 6},
                },
                validation_checks=[
                    {"check_id": "native_recompute", "status": "PASS"},
                    {"check_id": "save_close_reopen", "status": "PASS"},
                ],
            )

    def test_reopened_project_bytes_must_match_the_saved_native_file(self):
        self.record_one_success()
        reopened = self.root / "different.FCStd"
        reopened.write_bytes(b"some other project")
        with self.assertRaisesRegex(NativeTraceCaptureError, "reopened project bytes differ"):
            self.recorder.finalize(
                saved_native_project=self.project,
                round_trip_evidence={
                    "close_confirmed": True,
                    "reopen_confirmed": True,
                    "reopened_process_id": self.identity.process_id,
                    "reopened_project_path": str(reopened),
                    "reopened_state": {"document": "Apartment.FCStd", "object_count": 6},
                },
                validation_checks=[
                    {"check_id": "native_recompute", "status": "PASS"},
                    {"check_id": "save_close_reopen", "status": "PASS"},
                ],
            )

    def test_reopened_state_must_match_last_native_action(self):
        self.record_one_success()
        with self.assertRaisesRegex(NativeTraceCaptureError, "does not match the recorded post-operation state"):
            self.recorder.finalize(
                saved_native_project=self.project,
                round_trip_evidence={
                    "close_confirmed": True,
                    "reopen_confirmed": True,
                    "reopened_process_id": self.identity.process_id,
                    "reopened_project_path": str(self.project),
                    "reopened_state": {"document": "Apartment.FCStd", "object_count": 99},
                },
                validation_checks=[
                    {"check_id": "native_recompute", "status": "PASS"},
                    {"check_id": "save_close_reopen", "status": "PASS"},
                ],
            )

    def test_live_actions_must_use_the_discovered_tool_catalogue(self):
        with self.assertRaisesRegex(NativeTraceCaptureError, "was not discovered"):
            self.recorder.record_action(
                tool_id="freecad.not_a_real_tool",
                tool_schema_version="freecad-native-v1",
                arguments={},
                native_result={"created": True},
                transaction_id="tx-001",
                before_state={"document": "Apartment.FCStd", "object_count": 2},
                after_state={"document": "Apartment.FCStd", "object_count": 3},
            )

    def test_native_action_state_chain_must_be_contiguous(self):
        self.record_one_success()
        with self.assertRaisesRegex(NativeTraceCaptureError, "state chain is discontinuous"):
            self.recorder.record_action(
                tool_id="freecad.create_floor_plan",
                tool_schema_version="freecad-native-v1",
                arguments={"plan": {}},
                native_result={"created_object_ids": ["Wall002"]},
                transaction_id="freecad-transaction-002",
                before_state={"document": "Apartment.FCStd", "object_count": 99},
                after_state={"document": "Apartment.FCStd", "object_count": 7},
            )

    def make_live_ui_catalogue(self, **overrides):
        schema_bytes = json.dumps(
            self.tool["schema"], ensure_ascii=False, sort_keys=True,
            separators=(",", ":"), allow_nan=False,
        ).encode("utf-8")
        payload = {
            "schema_version": "nextai.native-ui-action-surface.v1",
            "host_id": "freecad",
            "application_version": self.identity.application_version,
            "captured_at_utc": "2026-12-24T08:00:00+00:00",
            "source_capture_status": "captured_from_active_freecad_toolbar",
            "read_only": True,
            "actions_invoked": False,
            "discovery_source": {
                "live_runtime": True,
                "method": "FreeCADGui.listCommands and live QToolBar/QAction enumeration",
                "raw_capture_sha256": "a" * 64,
                "explicit_binding_count": 1,
            },
            "surface_items": [{
                "surface_id": "Draft_Line",
                "surface_type": "toolbar_action",
                "label": "Line",
                "panel_path": "Draft / 2D Drafting",
                "native_command_identifier": "Draft_Line",
                "native_tool_id": self.tool["tool_id"],
                "tool_schema_version": self.tool["schema_version"],
                "input_schema_sha256": hashlib.sha256(schema_bytes).hexdigest(),
                "visible": True,
                "enabled": True,
            }],
        }
        payload.update(overrides)
        payload["catalogue_sha256"] = recorder_module.native_ui_catalogue_sha256(payload)
        return payload

    def make_toolbar_recorder(self, catalogue=None, *, require_mapping=True, record_id="freecad-toolbar-record-001"):
        return NativeTraceRecorder(
            self.root / "toolbar-collection",
            identity=self.identity,
            split="train",
            allocation_bucket="freecad",
            project_lineage_id="freecad-project-lineage-toolbar-001",
            task=base_task(
                prompt="Use the observed Draft toolbar Line tool to redraw the approved wall baseline.",
                task_type="create",
                domain="architecture",
                scenario_family="toolbar_redraw",
            ),
            model_contract="nextai_designer_control.v1",
            model_input={
                "host_context": {"host_id": "freecad", "application_version": "1.0.0"},
                "native_ui_catalogue": catalogue or self.make_live_ui_catalogue(),
                "user_message": "Redraw the measured wall using the live Draft Line tool.",
            },
            model_target=designer_target(),
            initial_workspace_state={"document": "Apartment.FCStd", "object_count": 2},
            available_tools=[self.tool],
            project_source={
                "source_type": "user_owned",
                "terms_reviewed": True,
                "permission_status": "granted",
                "license": "user-consented-private-training",
                "user_consent": True,
            },
            privacy={"contains_personal_data": False, "redaction_status": "not_needed"},
            visual_inputs=[{
                "sheet_id": "ground-plan",
                "kind": "architectural_floor_plan",
                "discipline": "architecture",
                "level_id": "ground",
                "title": "Ground floor plan",
                "scale": "1:100",
                "image_path": str(self.image),
                "source": {
                    "source_type": "user_owned",
                    "terms_reviewed": True,
                    "permission_status": "granted",
                    "license": "user-consented-private-training",
                    "user_consent": True,
                },
            }],
            record_id=record_id,
            native_ui_catalogue=catalogue or self.make_live_ui_catalogue(),
            require_ui_surface_mapping=require_mapping,
        )

    def test_phase3_toolbar_trace_requires_live_surface_reference_for_each_positive_action(self):
        recorder = self.make_toolbar_recorder()
        with self.assertRaisesRegex(NativeTraceCaptureError, "require an observed live toolbar/ribbon/MCP surface reference"):
            recorder.record_action(
                tool_id=self.tool["tool_id"],
                tool_schema_version=self.tool["schema_version"],
                arguments={"plan": {"schema_version": "1.0.0"}},
                native_result={"created_object_ids": ["Wall001"]},
                transaction_id="toolbar-transaction-missing-ui",
                before_state={"document": "Apartment.FCStd", "object_count": 2},
                after_state={"document": "Apartment.FCStd", "object_count": 3},
            )

    def test_phase3_toolbar_trace_records_exact_live_control_and_catalogue_fingerprint(self):
        catalogue = self.make_live_ui_catalogue()
        recorder = self.make_toolbar_recorder(catalogue)
        action = recorder.record_action(
            tool_id=self.tool["tool_id"],
            tool_schema_version=self.tool["schema_version"],
            arguments={"plan": {"schema_version": "1.0.0"}},
            native_result={"created_object_ids": ["Wall001", "Room001"], "recompute": "PASS"},
            transaction_id="toolbar-transaction-001",
            before_state={"document": "Apartment.FCStd", "object_count": 2},
            after_state={"document": "Apartment.FCStd", "object_count": 6},
            ui_surface_ref={"surface_id": "Draft_Line"},
        )
        self.assertEqual(action["ui_surface_ref"]["label"], "Line")
        self.assertEqual(action["ui_surface_ref"]["panel_path"], "Draft / 2D Drafting")
        self.assertEqual(action["ui_surface_ref"]["catalogue_sha256"], catalogue["catalogue_sha256"])
        record_path = recorder.finalize(
            saved_native_project=self.project,
            round_trip_evidence={
                "close_confirmed": True,
                "reopen_confirmed": True,
                "reopened_process_id": self.identity.process_id,
                "reopened_document_identity": "Apartment.FCStd",
                "reopened_project_path": str(self.project),
                "reopened_state": {"document": "Apartment.FCStd", "object_count": 6},
            },
            validation_checks=[
                {"check_id": "native_recompute", "status": "PASS"},
                {"check_id": "save_close_reopen", "status": "PASS"},
                {"check_id": "geometry_validation", "status": "PASS"},
            ],
        )
        record = json.loads(record_path.read_text(encoding="utf-8"))
        self.assertTrue(record["toolbar_action_training_ready"])
        self.assertEqual(record["native_ui_catalogue"]["catalogue_sha256"], catalogue["catalogue_sha256"])
        self.assertEqual(record["actions"][0]["ui_surface_ref"]["surface_id"], "Draft_Line")

    def test_phase3_toolbar_trace_rejects_wrong_or_uncaptured_surface(self):
        recorder = self.make_toolbar_recorder()
        with self.assertRaisesRegex(NativeTraceCaptureError, "was not captured"):
            recorder.record_action(
                tool_id=self.tool["tool_id"],
                tool_schema_version=self.tool["schema_version"],
                arguments={"plan": {}},
                native_result={"created_object_ids": ["Wall001"]},
                transaction_id="toolbar-transaction-unknown-ui",
                before_state={"document": "Apartment.FCStd", "object_count": 2},
                after_state={"document": "Apartment.FCStd", "object_count": 3},
                ui_surface_ref={"surface_id": "Not_A_Real_Toolbar_Control"},
            )

    def test_phase3_toolbar_trace_rejects_ui_control_bound_to_a_different_native_tool(self):
        catalogue = self.make_live_ui_catalogue()
        catalogue["surface_items"][0]["native_tool_id"] = "freecad.not_discovered"
        catalogue["catalogue_sha256"] = recorder_module.native_ui_catalogue_sha256(catalogue)
        with self.assertRaisesRegex(NativeTraceCaptureError, "undiscovered native tool"):
            self.make_toolbar_recorder(catalogue, record_id="freecad-toolbar-record-invalid-tool")

    def test_phase3_toolbar_trace_rejects_ui_catalogue_from_another_application_version(self):
        catalogue = self.make_live_ui_catalogue(application_version="0.21.2")
        with self.assertRaisesRegex(NativeTraceCaptureError, "does not match the running host"):
            self.make_toolbar_recorder(catalogue, record_id="freecad-toolbar-record-old-version")

    def test_phase3_toolbar_trace_rejects_modified_catalogue_after_hash_capture(self):
        catalogue = self.make_live_ui_catalogue()
        catalogue["surface_items"][0]["label"] = "Fabricated Line"
        with self.assertRaisesRegex(NativeTraceCaptureError, "SHA-256 does not match"):
            self.make_toolbar_recorder(catalogue, record_id="freecad-toolbar-record-tampered")

    def test_legacy_trace_capture_remains_available_but_is_not_marked_toolbar_action_ready(self):
        record_path = self.finalize_ok()
        record = json.loads(record_path.read_text(encoding="utf-8"))
        self.assertNotIn("toolbar_action_training_ready", record)
        self.assertNotIn("native_ui_catalogue", record)

    def test_aggregator_uses_only_finalized_records_and_preserves_lineage(self):
        self.finalize_ok()
        result = aggregate_trace_records(self.root / "collection")
        self.assertEqual(result["counts"], {"train": 1, "validation": 0, "test": 0})
        rows = (self.root / "collection" / "train.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(rows), 1)
        record = json.loads(rows[0])
        self.assertEqual(record["project_lineage_id"], "freecad-project-lineage-001")
        self.assertIn("images", record) if "images" in record else self.assertIn("visual_inputs", record)

    def test_cross_host_mep_records_name_one_service_and_one_active_host(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / "project.FCStd"
            project.write_bytes(b"native mep project")
            image_a = write_image(root / "architecture.png", 1)
            image_b = write_image(root / "plumbing.png", 2)
            recorder = NativeTraceRecorder(
                root / "collection",
                identity=self.identity,
                split="train",
                allocation_bucket="cross_host_mep",
                project_lineage_id="mep-project-lineage-001",
                task=base_task(
                    prompt="Create the approved plumbing riser and branch routes.",
                    task_type="create",
                    domain="mep_coordination",
                    scenario_family="mep_coordination",
                    service_discipline="plumbing",
                ),
                model_contract="nextai_action_plan.v2",
                model_input={
                    "host_context": {"host_id": "freecad"},
                    "service_discipline": "plumbing",
                    "available_native_tools": [self.tool],
                },
                model_target={
                    "schema_version": "2.0.0",
                    "host": {"host_id": "freecad"},
                    "steps": [{
                        "tool": "freecad.create_floor_plan",
                        "tool_schema_version": "freecad-native-v1",
                        "arguments": {"plan": {}},
                    }],
                },
                initial_workspace_state={"document": "Mansion.FCStd", "object_count": 4},
                available_tools=[self.tool],
                project_source={
                    "source_type": "user_owned", "terms_reviewed": True,
                    "permission_status": "granted", "license": "consented",
                    "user_consent": True,
                },
                privacy={"contains_personal_data": False, "redaction_status": "not_needed"},
                visual_inputs=[
                    {
                        "sheet_id": "architecture-ground", "kind": "architectural_floor_plan",
                        "discipline": "architecture", "level_id": "ground",
                        "title": "Ground floor", "scale": "1:100",
                        "image_path": str(image_a),
                        "source": {"source_type": "user_owned", "terms_reviewed": True,
                                   "permission_status": "granted", "license": "consented",
                                   "user_consent": True},
                    },
                    {
                        "sheet_id": "plumbing-ground", "kind": "plumbing_plan",
                        "discipline": "plumbing", "level_id": "ground",
                        "title": "Ground floor plumbing", "scale": "1:100",
                        "image_path": str(image_b),
                        "source": {"source_type": "user_owned", "terms_reviewed": True,
                                   "permission_status": "granted", "license": "consented",
                                   "user_consent": True},
                    },
                ],
                record_id="freecad-mep-record-001",
            )
            recorder.record_action(
                tool_id="freecad.create_floor_plan",
                tool_schema_version="freecad-native-v1",
                arguments={"plan": {}},
                native_result={"created_object_ids": ["Pipe001"]},
                transaction_id="freecad-mep-tx-001",
                before_state={"document": "Mansion.FCStd", "object_count": 4},
                after_state={"document": "Mansion.FCStd", "object_count": 5},
            )
            path = recorder.finalize(
                saved_native_project=project,
                round_trip_evidence={
                    "close_confirmed": True, "reopen_confirmed": True,
                    "reopened_process_id": self.identity.process_id,
                    "reopened_project_path": str(project),
                    "reopened_state": {"document": "Mansion.FCStd", "object_count": 5},
                },
                validation_checks=[
                    {"check_id": "native_recompute", "status": "PASS"},
                    {"check_id": "save_close_reopen", "status": "PASS"},
                    {"check_id": "mep_routes_connected", "status": "PASS"},
                    {"check_id": "mep_vertical_riser_continuity", "status": "PASS"},
                    {"check_id": "mep_floor_sheet_coverage", "status": "PASS"},
                ],
            )
            row = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(row["allocation_bucket"], "cross_host_mep")
            self.assertEqual(row["task"]["service_discipline"], "plumbing")


if __name__ == "__main__":
    unittest.main()
