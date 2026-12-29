from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "validate_nextai_multistorey_building_acceptance.py"
spec = importlib.util.spec_from_file_location("nextai_multistorey_building_acceptance", SCRIPT)
if spec is None or spec.loader is None:
    raise RuntimeError("Could not load the multi-storey building acceptance validator.")
gate = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = gate
spec.loader.exec_module(gate)

DIGEST = "a" * 64


class MultiStoreyBuildingAcceptanceTests(unittest.TestCase):
    def make_receipt(self, directory: Path, host: str) -> dict:
        native_project = directory / f"{host}.native"
        screenshot = directory / f"{host}.png"
        native_project.write_bytes((host + " native project").encode())
        screenshot.write_bytes(b"actual desktop screenshot evidence")
        return {
            "schema_version": "nextai.multistorey-native-acceptance.v1",
            "status": "PASS",
            "host_id": host,
            "native_geometry_kind": gate.EXPECTED_GEOMETRY_KIND[host],
            "host_version": "2027",
            "host_process_id": 24680,
            "native_application_visible": True,
            "native_document_reopened": True,
            "document_id": f"{host}-document-123",
            "reopened_document_id": f"{host}-document-123",
            "source_building_intent_sha256": DIGEST,
            "native_operations": {
                "create": {
                    "status": "PASS", "request_id": "create-request",
                    "operation_id": "create-op", "tool_id": f"{host}.create_building",
                    "schema_hash": DIGEST, "native_object_ids": ["wall-1", "level-1", "roof-1"],
                },
                "edit": {
                    "status": "PASS", "request_id": "edit-request",
                    "operation_id": "edit-op", "tool_id": f"{host}.modify_wall",
                    "schema_hash": DIGEST, "native_object_ids": ["wall-1"],
                },
                "undo": {
                    "status": "PASS", "request_id": "undo-request",
                    "operation_id": "undo-op", "undo_of_request_id": "edit-request",
                    "pre_edit_model_sha256": DIGEST, "restored_model_sha256": DIGEST,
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
            "reopened_native_project": str(native_project),
            "reopened_native_project_sha256": hashlib.sha256(native_project.read_bytes()).hexdigest(),
            "native_application_screenshot": str(screenshot),
            "native_application_screenshot_sha256": hashlib.sha256(screenshot.read_bytes()).hexdigest(),
        }

    def write_all(self, directory: Path) -> None:
        for host in gate.HOSTS:
            receipt = self.make_receipt(directory, host)
            (directory / f"nextai-{host}-multistorey-building-acceptance.json").write_text(
                json.dumps(receipt), encoding="utf-8"
            )

    def test_requires_all_four_real_host_receipts(self):
        with tempfile.TemporaryDirectory() as temp:
            report = gate.validate_acceptance_directory(Path(temp))
            self.assertEqual(report["status"], "BLOCKED")
            self.assertFalse(report["phase3_training_authorized_by_building_gate"])
            self.assertEqual(set(report["hosts"]), set(gate.HOSTS))
            self.assertTrue(all(item["status"] == "PENDING" for item in report["hosts"].values()))

    def test_accepts_only_full_multistorey_native_geometry_after_reopen(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            self.write_all(directory)
            report = gate.validate_acceptance_directory(directory)
            self.assertEqual(report["status"], "PASS", report)
            self.assertTrue(report["phase3_training_authorized_by_building_gate"])

    def test_rejects_two_dimensional_stair_annotation_instead_of_native_stair_solid(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            self.write_all(directory)
            path = directory / "nextai-autocad-multistorey-building-acceptance.json"
            receipt = json.loads(path.read_text(encoding="utf-8"))
            receipt["geometry_after_reopen"]["stair_geometry_kind"] = "2d_plan_detail"
            path.write_text(json.dumps(receipt), encoding="utf-8")
            report = gate.validate_acceptance_directory(directory)
            self.assertEqual(report["hosts"]["autocad"]["status"], "FAIL")
            self.assertTrue(any("native_3d_solid" in e for e in report["hosts"]["autocad"]["errors"]))
            self.assertEqual(report["status"], "BLOCKED")

    def test_rejects_missing_slab_void_and_roof_geometry(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            self.write_all(directory)
            path = directory / "nextai-revit-multistorey-building-acceptance.json"
            receipt = json.loads(path.read_text(encoding="utf-8"))
            receipt["geometry_after_reopen"]["slab_opening_count"] = 0
            receipt["geometry_after_reopen"]["roof_solid_count"] = 0
            path.write_text(json.dumps(receipt), encoding="utf-8")
            report = gate.validate_acceptance_directory(directory)
            errors = report["hosts"]["revit"]["errors"]
            self.assertTrue(any("slab_opening_count" in e for e in errors))
            self.assertTrue(any("roof_solid_count" in e for e in errors))
            self.assertEqual(report["status"], "BLOCKED")

    def test_rejects_nonreturning_half_turn_stair(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            self.write_all(directory)
            path = directory / "nextai-freecad-multistorey-building-acceptance.json"
            receipt = json.loads(path.read_text(encoding="utf-8"))
            receipt["geometry_after_reopen"]["stair_landing_turns_degrees"] = [90]
            path.write_text(json.dumps(receipt), encoding="utf-8")
            report = gate.validate_acceptance_directory(directory)
            self.assertTrue(any("180-degree" in e for e in report["hosts"]["freecad"]["errors"]))
            self.assertEqual(report["status"], "BLOCKED")

    def test_rejects_edit_of_a_different_object_and_invalid_undo_snapshot(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            self.write_all(directory)
            path = directory / "nextai-bimcraft-multistorey-building-acceptance.json"
            receipt = json.loads(path.read_text(encoding="utf-8"))
            receipt["native_operations"]["edit"]["native_object_ids"] = ["different-wall"]
            receipt["native_operations"]["undo"]["restored_model_sha256"] = "b" * 64
            path.write_text(json.dumps(receipt), encoding="utf-8")
            report = gate.validate_acceptance_directory(directory)
            errors = report["hosts"]["bimcraft"]["errors"]
            self.assertTrue(any("exact native object" in e for e in errors))
            self.assertTrue(any("exact pre-edit model snapshot" in e for e in errors))
            self.assertEqual(report["status"], "BLOCKED")

    def test_rejects_missing_or_tampered_native_application_evidence(self):
        with tempfile.TemporaryDirectory() as temp:
            directory = Path(temp)
            self.write_all(directory)
            path = directory / "nextai-freecad-multistorey-building-acceptance.json"
            receipt = json.loads(path.read_text(encoding="utf-8"))
            receipt["native_application_visible"] = False
            receipt["native_application_screenshot_sha256"] = "b" * 64
            path.write_text(json.dumps(receipt), encoding="utf-8")
            report = gate.validate_acceptance_directory(directory)
            errors = report["hosts"]["freecad"]["errors"]
            self.assertTrue(any("native_application_visible" in e for e in errors))
            self.assertTrue(any("screenshot hash mismatch" in e for e in errors))
            self.assertEqual(report["status"], "BLOCKED")


if __name__ == "__main__":
    unittest.main(verbosity=2)
