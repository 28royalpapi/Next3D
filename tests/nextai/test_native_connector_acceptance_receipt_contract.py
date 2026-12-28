from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
VALIDATOR_PATH = ROOT / "scripts" / "validate_nextai_native_connector_acceptance.py"
AUTOCAD_RUNNER_PATH = ROOT / "adapters" / "autocad" / "NextAI.AutoCAD" / "NextAIHostAcceptanceCommands.cs"
REVIT_RUNNER_PATH = (
    ROOT / "adapters" / "revit" / "NextAI.Revit"
    / "NextAIRevitNativeLineAcceptanceCommands.cs"
)
FREECAD_RUNNER_PATH = ROOT / "scripts" / "accept_nextai_freecad_native_line.FCMacro"
BIMCRAFT_RUNNER_PATH = ROOT / "apps" / "NextAI.Desktop" / "BIMCraftMcpService.cs"
SCHEMA_HASH = "a" * 64
MODEL_HASH = "b" * 64

spec = importlib.util.spec_from_file_location("nextai_native_acceptance_validator", VALIDATOR_PATH)
if spec is None or spec.loader is None:
    raise RuntimeError("Could not load the native acceptance validator.")
validator = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = validator
spec.loader.exec_module(validator)


def write_project(path: Path) -> str:
    path.write_bytes(b"verified native acceptance project bytes")
    return hashlib.sha256(path.read_bytes()).hexdigest()


class NativeAcceptanceReceiptContractTests(unittest.TestCase):
    def make_autocad_receipt(self, path: Path) -> dict:
        file_hash = write_project(path)
        return {
            "status": "PASS", "host_id": "autocad", "host_version": "2027",
            "host_process_id": 12345, "reopened_document": str(path),
            "native_object_handle": "2A", "edit_native_object_handle": "2A",
            "create_request_id": "create-request", "create_operation_id": "create-operation",
            "create_schema_hash": SCHEMA_HASH,
            "edit_request_id": "edit-request", "edit_operation_id": "edit-operation",
            "edit_schema_hash": SCHEMA_HASH,
            "undo_operation_id": "undo-operation", "undo_of_request_id": "edit-request",
            "native_create": "PASS", "native_edit": "PASS", "previous_real_undo": "PASS",
            "save": "PASS",
            "close_reopen": "PASS_USER_CLOSED_AND_REOPENED_DOCUMENT_THEN_RAN_THIS_COMMAND",
            "geometry_verified_after_reopen": {
                "start_mm": [0, 0, 0], "end_mm": [5000, 0, 0], "length_mm": 5000,
            },
            "saved_dwg_sha256": file_hash,
        }

    def make_revit_receipt(self, path: Path) -> dict:
        file_hash = write_project(path)
        return {
            "schema_version": "nextai.revit.native-line-acceptance.v1",
            "status": "PASS", "host_id": "revit", "host_version": "2027",
            "host_process_id": 12345, "reopened_project": str(path),
            "native_element_id": "42", "edit_native_element_id": "42",
            "create_request_id": "create-request", "create_operation_id": "create-operation",
            "create_schema_hash": SCHEMA_HASH,
            "edit_request_id": "edit-request", "edit_operation_id": "edit-operation",
            "edit_schema_hash": SCHEMA_HASH,
            "undo_operation_id": "undo-operation", "undo_of_request_id": "edit-request",
            "created_geometry_mm": {"length": 5000.0},
            "edited_geometry_mm": {"length": 6000.0},
            "native_object_type": "Autodesk.Revit.DB.ModelCurve",
            "restored_geometry": {"length_mm": 5000.0},
            "geometry_after_reopen": {"length_mm": 5000.0},
            "native_undo": "PASS_REAL_REVIT_POSTABLECOMMAND_UNDO",
            "save": "PASS",
            "close_reopen": "PASS_USER_CLOSED_AND_REOPENED_DOCUMENT_THEN_RAN_THIS_COMMAND",
            "saved_rvt_sha256": file_hash,
        }

    def make_freecad_receipt(self, path: Path) -> dict:
        file_hash = write_project(path)
        return {
            "status": "PASS", "host_id": "freecad", "host_version": "1.0",
            "host_process_id": 12345, "acceptance_project": str(path),
            "native_operations": [
                {"phase": "create", "request_id": "create-request",
                 "operation_id": "create-operation", "tool_id": "freecad.create_draft_line",
                 "schema_hash": SCHEMA_HASH, "native_object_ids": ["Line001"], "status": "PASS",
                 "geometry_mm": {"start": [0, 0, 0], "end": [5000, 0, 0], "length": 5000}},
                {"phase": "edit", "request_id": "edit-request",
                 "operation_id": "edit-operation", "tool_id": "freecad.modify_draft_line",
                 "schema_hash": SCHEMA_HASH, "native_object_ids": ["Line001"], "status": "PASS",
                 "geometry_mm": {"start": [0, 0, 0], "end": [6000, 0, 0], "length": 6000}},
            ],
            "real_gui_undo": "PASS", "undo_operation_id": "undo-operation",
            "undo_of_request_id": "edit-request", "save": "PASS", "close_reopen": "PASS",
            "saved_fcstd_sha256": file_hash, "reopened_fcstd_sha256": file_hash,
            "reopened_native_object": {
                "name": "Line001", "start_mm": [0, 0, 0],
                "end_mm": [5000, 0, 0], "length_mm": 5000,
            },
        }

    def make_bimcraft_receipt(self, path: Path) -> dict:
        file_hash = write_project(path)
        return {
            "status": "PASS", "host_id": "bimcraft", "host_version": "1.0.0",
            "host_process_id": 12345, "reopened_project": str(path),
            "native_operations": [
                {"phase": "create", "request_id": "create-request",
                 "operation_id": "create-operation", "tool_id": "bimcraft.execute",
                 "native_command_id": "wall", "schema_hash": SCHEMA_HASH,
                 "native_object_ids": ["native-guid-1"], "status": "PASS"},
                {"phase": "edit", "request_id": "edit-request",
                 "operation_id": "edit-operation", "tool_id": "bimcraft.execute",
                 "native_command_id": "modify", "schema_hash": SCHEMA_HASH,
                 "native_object_ids": ["native-guid-1"], "status": "PASS"},
            ],
            "native_undo": "PASS", "undo_request_id": "undo-request",
            "undo_operation_id": "undo-operation", "undo_of_request_id": "edit-request",
            "pre_edit_model_sha256": MODEL_HASH, "restored_model_sha256": MODEL_HASH,
            "save": "PASS",
            "close_reopen": "PASS_USER_CONFIRMED_SAVED_PROJECT_CLOSED_AND_REOPENED",
            "saved_bimcraft_sha256": file_hash,
        }

    def test_all_four_host_receipt_contracts_accept_well_formed_evidence(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cases = [
                (validator.validate_autocad, self.make_autocad_receipt(root / "acceptance.dwg")),
                (validator.validate_revit, self.make_revit_receipt(root / "acceptance.rvt")),
                (validator.validate_freecad, self.make_freecad_receipt(root / "acceptance.FCStd")),
                (validator.validate_bimcraft, self.make_bimcraft_receipt(root / "acceptance.bimc")),
            ]
            for validate, receipt in cases:
                with self.subTest(host=receipt["host_id"]):
                    self.assertEqual([], validate(receipt))

    def test_autocad_rejects_edit_on_a_different_native_handle(self):
        with tempfile.TemporaryDirectory() as directory:
            receipt = self.make_autocad_receipt(Path(directory) / "acceptance.dwg")
            receipt["edit_native_object_handle"] = "2B"
            errors = validator.validate_autocad(receipt)
            self.assertTrue(any("exact native LINE handle" in error for error in errors), errors)

    def test_autocad_rejects_non_restored_reopen_geometry(self):
        with tempfile.TemporaryDirectory() as directory:
            receipt = self.make_autocad_receipt(Path(directory) / "acceptance.dwg")
            receipt["geometry_verified_after_reopen"]["length_mm"] = 6000
            errors = validator.validate_autocad(receipt)
            self.assertTrue(any("5,000 mm" in error for error in errors), errors)

    def test_revit_rejects_missing_undo_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            receipt = self.make_revit_receipt(Path(directory) / "acceptance.rvt")
            receipt.pop("undo_operation_id")
            receipt.pop("undo_of_request_id")
            errors = validator.validate_revit(receipt)
            self.assertTrue(any("undo operation ID/target request" in error for error in errors), errors)

    def test_revit_rejects_edit_on_a_different_element_id(self):
        with tempfile.TemporaryDirectory() as directory:
            receipt = self.make_revit_receipt(Path(directory) / "acceptance.rvt")
            receipt["edit_native_element_id"] = "99"
            errors = validator.validate_revit(receipt)
            self.assertTrue(any("exact native ModelCurve ElementId" in error for error in errors), errors)

    def test_freecad_rejects_edit_on_a_different_object(self):
        with tempfile.TemporaryDirectory() as directory:
            receipt = self.make_freecad_receipt(Path(directory) / "acceptance.FCStd")
            receipt["native_operations"][1]["native_object_ids"] = ["Line002"]
            errors = validator.validate_freecad(receipt)
            self.assertTrue(any("same native Draft object" in error for error in errors), errors)

    def test_freecad_rejects_wrong_reopened_geometry(self):
        with tempfile.TemporaryDirectory() as directory:
            receipt = self.make_freecad_receipt(Path(directory) / "acceptance.FCStd")
            receipt["reopened_native_object"]["length_mm"] = 6000
            errors = validator.validate_freecad(receipt)
            self.assertTrue(any("5,000 mm" in error for error in errors), errors)

    def test_bimcraft_rejects_edit_on_a_different_native_object(self):
        with tempfile.TemporaryDirectory() as directory:
            receipt = self.make_bimcraft_receipt(Path(directory) / "acceptance.bimc")
            receipt["native_operations"][1]["native_object_ids"] = ["native-guid-2"]
            errors = validator.validate_bimcraft(receipt)
            self.assertTrue(any("native object IDs returned by create" in error for error in errors), errors)

    def test_revit_final_reopen_serializer_preserves_undo_and_schema_identity(self):
        source = REVIT_RUNNER_PATH.read_text(encoding="utf-8")
        class_start = source.index(
            "public sealed class NextAIRevitVerifyNativeReopenCommand"
        )
        result_start = source.index("var result = new", class_start)
        write_start = source.index(
            "File.WriteAllText(RevitNativeLineAcceptance.ManifestPath", result_start
        )
        final_receipt_block = source[result_start:write_start]
        for field in (
            'undo_operation_id = state.GetProperty("undo_operation_id").GetString()',
            'undo_of_request_id = state.GetProperty("undo_of_request_id").GetString()',
            'create_schema_hash = state.GetProperty("create_schema_hash").GetString()',
            'edit_schema_hash = state.GetProperty("edit_schema_hash").GetString()',
            'edit_native_element_id = state.GetProperty("edit_native_element_id").GetString()',
            'restored_geometry = state.GetProperty("restored_geometry").Clone()',
        ):
            self.assertIn(field, final_receipt_block)

    def test_autocad_final_reopen_serializer_preserves_schema_and_object_identity(self):
        source = AUTOCAD_RUNNER_PATH.read_text(encoding="utf-8")
        class_start = source.index('[CommandMethod("NEXTAIACCEPTANCEVERIFY"')
        result_start = source.index("var result = new", class_start)
        write_start = source.index("File.WriteAllText(AcceptanceManifestPath", result_start)
        final_receipt_block = source[result_start:write_start]
        self.assertIn('create_schema_hash = state.GetProperty("create_schema_hash").GetString()', final_receipt_block)
        self.assertIn('edit_schema_hash = state.GetProperty("edit_schema_hash").GetString()', final_receipt_block)
        self.assertIn('edit_native_object_handle = state.GetProperty("edit_native_object_handle").GetString()', final_receipt_block)

    def test_freecad_macro_records_same_created_and_edited_native_object(self):
        source = FREECAD_RUNNER_PATH.read_text(encoding="utf-8")
        self.assertIn('"native_object_ids": created_result["native_object_ids"]', source)
        self.assertIn('"native_object_ids": edited["result"]["native_object_ids"]', source)
        self.assertIn('"schema_hash": created["request"]["schema_hash"]', source)
        self.assertIn('"schema_hash": edited["request"]["schema_hash"]', source)

    def test_bimcraft_acceptance_stage_persists_live_schema_hashes_and_native_ids(self):
        source = BIMCRAFT_RUNNER_PATH.read_text(encoding="utf-8")
        method_start = source.index("private void TryWriteBimCraftNativeAcceptanceStage")
        stage_start = source.index("var stage = new", method_start)
        stage_end = source.index("File.WriteAllText(BimCraftAcceptancePendingPath", stage_start)
        stage = source[stage_start:stage_end]
        self.assertIn("schema_hash = createSchemaHash", stage)
        self.assertIn('schema_hash = ReadJsonString(editRequest, "schema_hash")', stage)
        self.assertIn("native_object_ids = createObjectIds", stage)
        self.assertIn("native_object_ids = editObjectIds", stage)


if __name__ == "__main__":
    unittest.main()
