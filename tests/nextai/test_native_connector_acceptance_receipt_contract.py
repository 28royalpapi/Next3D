from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
VALIDATOR_PATH = ROOT / "scripts" / "validate_nextai_native_connector_acceptance.py"
REVIT_RUNNER_PATH = (
    ROOT / "adapters" / "revit" / "NextAI.Revit"
    / "NextAIRevitNativeLineAcceptanceCommands.cs"
)

spec = importlib.util.spec_from_file_location("nextai_native_acceptance_validator", VALIDATOR_PATH)
if spec is None or spec.loader is None:
    raise RuntimeError("Could not load the native acceptance validator.")
validator = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = validator
spec.loader.exec_module(validator)


class RevitAcceptanceReceiptContractTests(unittest.TestCase):
    def make_valid_receipt(self, project_path: Path) -> dict:
        project_path.write_bytes(b"verified Revit acceptance project")
        return {
            "schema_version": "nextai.revit.native-line-acceptance.v1",
            "status": "PASS",
            "host_id": "revit",
            "host_version": "2027",
            "host_process_id": 12345,
            "reopened_project": str(project_path),
            "native_element_id": "42",
            "create_request_id": "create-request",
            "create_operation_id": "create-operation",
            "edit_request_id": "edit-request",
            "edit_operation_id": "edit-operation",
            "undo_operation_id": "undo-operation",
            "undo_of_request_id": "edit-request",
            "created_geometry_mm": {"length": 5000.0},
            "edited_geometry_mm": {"length": 6000.0},
            "native_object_type": "Autodesk.Revit.DB.ModelCurve",
            "geometry_after_reopen": {"length_mm": 5000.0},
            "native_undo": "PASS_REAL_REVIT_POSTABLECOMMAND_UNDO",
            "save": "PASS",
            "close_reopen": "PASS_USER_CLOSED_AND_REOPENED_DOCUMENT_THEN_RAN_THIS_COMMAND",
            "saved_rvt_sha256": hashlib.sha256(project_path.read_bytes()).hexdigest(),
        }

    def test_validator_accepts_revit_receipt_with_exact_undo_target(self):
        with tempfile.TemporaryDirectory() as directory:
            receipt = self.make_valid_receipt(Path(directory) / "acceptance.rvt")
            self.assertEqual([], validator.validate_revit(receipt))

    def test_validator_rejects_missing_revit_undo_identity(self):
        with tempfile.TemporaryDirectory() as directory:
            receipt = self.make_valid_receipt(Path(directory) / "acceptance.rvt")
            receipt.pop("undo_operation_id")
            receipt.pop("undo_of_request_id")
            errors = validator.validate_revit(receipt)
            self.assertTrue(
                any("undo operation ID/target request" in error for error in errors),
                errors,
            )

    def test_revit_final_reopen_serializer_preserves_undo_identity(self):
        source = REVIT_RUNNER_PATH.read_text(encoding="utf-8")
        class_start = source.index(
            "public sealed class NextAIRevitVerifyNativeReopenCommand"
        )
        result_start = source.index("var result = new", class_start)
        write_start = source.index(
            "File.WriteAllText(RevitNativeLineAcceptance.ManifestPath", result_start
        )
        final_receipt_block = source[result_start:write_start]
        self.assertIn(
            'undo_operation_id = state.GetProperty("undo_operation_id").GetString()',
            final_receipt_block,
        )
        self.assertIn(
            'undo_of_request_id = state.GetProperty("undo_of_request_id").GetString()',
            final_receipt_block,
        )


if __name__ == "__main__":
    unittest.main()
