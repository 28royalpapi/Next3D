from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "training" / "nextai"))
import train_nextai

VALIDATOR_PATH = ROOT / "scripts" / "validate_nextai_multistorey_building_acceptance.py"
spec = importlib.util.spec_from_file_location("nextai_multistorey_acceptance_validator_test", VALIDATOR_PATH)
if spec is None or spec.loader is None:
    raise RuntimeError("Could not load the strict multi-storey acceptance validator.")
validator = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = validator
spec.loader.exec_module(validator)

HOSTS = ("autocad", "revit", "freecad", "bimcraft")
DIGEST = "a" * 64


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Phase3MultistoreyGateAuthorizationTests(unittest.TestCase):
    def make_receipt(self, directory: Path, host: str) -> dict:
        project = directory / f"{host}-native-project.bin"
        screenshot = directory / f"{host}-desktop.png"
        project.write_bytes((host + "-saved-native-project").encode())
        screenshot.write_bytes((host + "-visible-native-application-screenshot").encode())
        return {
            "schema_version": "nextai.multistorey-native-acceptance.v1",
            "status": "PASS",
            "host_id": host,
            "native_geometry_kind": validator.EXPECTED_GEOMETRY_KIND[host],
            "host_version": "2027",
            "host_process_id": 12345,
            "native_application_visible": True,
            "native_document_reopened": True,
            "document_id": host + "-document",
            "reopened_document_id": host + "-document",
            "source_building_intent_sha256": DIGEST,
            "native_operations": {
                "create": {
                    "status": "PASS",
                    "request_id": "create-" + host,
                    "operation_id": "create-op-" + host,
                    "tool_id": host + ".create_building",
                    "schema_hash": DIGEST,
                    "native_object_ids": ["native-wall-" + host, "native-level-" + host],
                },
                "edit": {
                    "status": "PASS",
                    "request_id": "edit-" + host,
                    "operation_id": "edit-op-" + host,
                    "tool_id": host + ".modify_wall",
                    "schema_hash": DIGEST,
                    "native_object_ids": ["native-wall-" + host],
                },
                "undo": {
                    "status": "PASS",
                    "request_id": "undo-" + host,
                    "operation_id": "undo-op-" + host,
                    "undo_of_request_id": "edit-" + host,
                    "pre_edit_model_sha256": DIGEST,
                    "restored_model_sha256": DIGEST,
                },
            },
            "geometry_after_reopen": {
                "storey_count": 2,
                "storey_ids": ["ground", "first"],
                "room_count_by_storey": {"ground": 3, "first": 2},
                "wall_count": 18,
                "door_count": 5,
                "window_count": 8,
                "floor_slab_count": 2,
                "slab_opening_count": 1,
                "stair_3d_solid_count": 1,
                "stair_geometry_kind": "native_3d_solid",
                "stair_shape": "half_turn",
                "stair_landing_turns_degrees": [180],
                "roof_solid_count": 1,
                "shape_validity": "ALL_VALID",
                "interference_check": "PASS",
                "geometry_digest": DIGEST,
                "native_model_digest": DIGEST,
            },
            "save": "PASS",
            "close_reopen": "PASS",
            "reopened_native_project": str(project),
            "reopened_native_project_sha256": sha256(project),
            "native_application_screenshot": str(screenshot),
            "native_application_screenshot_sha256": sha256(screenshot),
        }

    def make_building_gate(self, directory: Path) -> dict:
        hosts = {}
        for host in HOSTS:
            receipt = self.make_receipt(directory, host)
            path = directory / f"nextai-{host}-multistorey-building-acceptance.json"
            path.write_text(json.dumps(receipt), encoding="utf-8")
            hosts[host] = {"status": "PASS", "receipt": str(path), "errors": []}
        return {
            "schema_version": "nextai.multistorey-native-acceptance-gate.v1",
            "status": "PASS",
            "required_hosts": list(HOSTS),
            "hosts": hosts,
            "phase3_training_authorized_by_building_gate": True,
        }

    def write_gate(self, directory: Path, gate: dict) -> Path:
        path = directory / "multistorey-native-building-gate.json"
        path.write_text(json.dumps(gate), encoding="utf-8")
        return path

    def test_accepts_four_hosts_and_revalidates_underlying_receipts(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            gate_path = self.write_gate(directory, self.make_building_gate(directory))
            gate, digest = train_nextai.validate_multistorey_building_acceptance_gate(gate_path)
            self.assertEqual("PASS", gate["status"])
            self.assertEqual(64, len(digest))
            self.assertEqual(set(HOSTS), set(gate["hosts"]))

    def test_rejects_overall_pass_with_one_missing_host(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            gate = self.make_building_gate(directory)
            gate["hosts"].pop("revit")
            path = self.write_gate(directory, gate)
            with self.assertRaisesRegex(ValueError, "exactly AutoCAD, Revit, FreeCAD and BIMCraft"):
                train_nextai.validate_multistorey_building_acceptance_gate(path)

    def test_rejects_pass_report_if_underlying_native_receipt_is_missing(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            gate = self.make_building_gate(directory)
            Path(gate["hosts"]["bimcraft"]["receipt"]).unlink()
            path = self.write_gate(directory, gate)
            with self.assertRaisesRegex(ValueError, "no longer exists"):
                train_nextai.validate_multistorey_building_acceptance_gate(path)

    def test_rejects_pass_report_if_underlying_native_project_was_tampered(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            gate = self.make_building_gate(directory)
            receipt_path = Path(gate["hosts"]["freecad"]["receipt"])
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            project = Path(receipt["reopened_native_project"])
            project.write_bytes(b"tampered native project")
            path = self.write_gate(directory, gate)
            with self.assertRaisesRegex(ValueError, "reopened native project hash mismatch"):
                train_nextai.validate_multistorey_building_acceptance_gate(path)

    def test_rejects_fake_pass_report_with_a_2d_stair(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            gate = self.make_building_gate(directory)
            receipt_path = Path(gate["hosts"]["autocad"]["receipt"])
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            receipt["geometry_after_reopen"]["stair_geometry_kind"] = "2d_plan_detail"
            receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
            path = self.write_gate(directory, gate)
            with self.assertRaisesRegex(ValueError, "native_3d_solid"):
                train_nextai.validate_multistorey_building_acceptance_gate(path)

    def test_rejects_receipt_report_that_does_not_authorize_phase3(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            gate = self.make_building_gate(directory)
            gate["phase3_training_authorized_by_building_gate"] = False
            path = self.write_gate(directory, gate)
            with self.assertRaisesRegex(ValueError, "overall multi-storey building PASS"):
                train_nextai.validate_multistorey_building_acceptance_gate(path)

    def test_rejects_missing_gate_report(self):
        with tempfile.TemporaryDirectory() as temp:
            with self.assertRaisesRegex(ValueError, "report does not exist"):
                train_nextai.validate_multistorey_building_acceptance_gate(
                    Path(temp) / "missing.json"
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
