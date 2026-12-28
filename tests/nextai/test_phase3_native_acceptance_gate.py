from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
TRAINING_DIR = ROOT / "training" / "nextai"
sys.path.insert(0, str(TRAINING_DIR))
import train_nextai


HOSTS = ("autocad", "revit", "freecad", "bimcraft")


def make_gate() -> dict:
    return {
        "schema_version": "nextai.native-connector-acceptance-gate.v1",
        "status": "PASS",
        "phase3_gpu_training_authorized_by_native_gate": True,
        "hosts": {
            host: {
                "status": "PASS",
                "receipt": f"C:/NextAI/acceptance/{host}-acceptance.json",
                "errors": [],
            }
            for host in HOSTS
        },
    }


class Phase3NativeAcceptanceGateTests(unittest.TestCase):
    def write_gate(self, directory: str, value: dict) -> Path:
        path = Path(directory) / "native_connector_acceptance_gate.json"
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def test_accepts_only_complete_four_host_pass_report_and_returns_hash(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_gate(directory, make_gate())
            gate, digest = train_nextai.validate_native_connector_acceptance_gate(path)
            self.assertEqual("PASS", gate["status"])
            self.assertEqual(64, len(digest))
            self.assertEqual(set(HOSTS), set(gate["hosts"]))

    def test_rejects_missing_host(self):
        with tempfile.TemporaryDirectory() as directory:
            gate = make_gate()
            gate["hosts"].pop("revit")
            path = self.write_gate(directory, gate)
            with self.assertRaisesRegex(ValueError, "exactly AutoCAD, Revit, FreeCAD and BIMCraft"):
                train_nextai.validate_native_connector_acceptance_gate(path)

    def test_rejects_failed_host_even_when_top_level_status_is_pass(self):
        with tempfile.TemporaryDirectory() as directory:
            gate = make_gate()
            gate["hosts"]["autocad"]["status"] = "FAIL"
            gate["hosts"]["autocad"]["errors"] = ["native undo failed"]
            path = self.write_gate(directory, gate)
            with self.assertRaisesRegex(ValueError, "not a valid PASS for autocad"):
                train_nextai.validate_native_connector_acceptance_gate(path)

    def test_rejects_host_without_underlying_receipt_reference(self):
        with tempfile.TemporaryDirectory() as directory:
            gate = make_gate()
            gate["hosts"]["freecad"]["receipt"] = ""
            path = self.write_gate(directory, gate)
            with self.assertRaisesRegex(ValueError, "not a valid PASS for freecad"):
                train_nextai.validate_native_connector_acceptance_gate(path)

    def test_rejects_report_that_does_not_authorize_phase3(self):
        with tempfile.TemporaryDirectory() as directory:
            gate = make_gate()
            gate["phase3_gpu_training_authorized_by_native_gate"] = False
            path = self.write_gate(directory, gate)
            with self.assertRaisesRegex(ValueError, "overall PASS"):
                train_nextai.validate_native_connector_acceptance_gate(path)

    def test_rejects_missing_gate_file(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "report does not exist"):
                train_nextai.validate_native_connector_acceptance_gate(
                    Path(directory) / "missing.json"
                )


if __name__ == "__main__":
    unittest.main()
