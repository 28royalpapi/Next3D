from __future__ import annotations

import hashlib
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PHASE2 = ROOT / "training/nextai/operator_phase2"
import sys
sys.path.insert(0, str(PHASE2))
import phase2_dataset


HOST_FAMILIES = phase2_dataset.REQUIRED_DESKTOP_ACCEPTANCE_FAMILIES
HOSTS = ("autocad", "freecad", "revit", "bimcraft")


def write_artifact(root: Path, relative: str, content: bytes) -> dict[str, str]:
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    return {
        "path": relative,
        "sha256": hashlib.sha256(content).hexdigest(),
    }


def make_acceptance_report(root: Path, *, omit_family: tuple[str, str] | None = None) -> None:
    hosts = {}
    for host_index, host in enumerate(HOSTS, 1):
        app_version = f"{host}-test-version"
        addon_version = "test-addon-1.0"
        process_id = 1000 + host_index
        tool_id = f"{host}.test_native_operation"
        input_schema = {"type": "object", "properties": {"target": {"type": "string"}}, "required": ["target"]}
        schema_hash = hashlib.sha256(
            json.dumps(input_schema, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        catalogue = {
            "schema_version": "1.0.0",
            "host_id": host,
            "capture_mode": "live_application",
            "host_version": app_version,
            "tools": [{
                "tool_id": tool_id,
                "executable": True,
                "input_schema": input_schema,
                "schema_sha256": schema_hash,
            }],
        }
        catalogue_bytes = json.dumps(catalogue, sort_keys=True).encode("utf-8")
        catalogue_ref = write_artifact(root, f"host-acceptance/{host}/live-tools.json", catalogue_bytes)

        test_runs = []
        for index, family in enumerate(sorted(HOST_FAMILIES[host]), 1):
            if omit_family == (host, family):
                continue
            test_id = f"{host}-acceptance-{index:02d}"
            receipt = {
                "host_id": host,
                "test_id": test_id,
                "application_version": app_version,
                "host_process_id": process_id,
                "status": "succeeded",
                "native_object_ids": [f"{host}-object-{index}"],
                "geometry_validation": "PASS",
                "operations": [{
                    "tool_id": tool_id,
                    "arguments": {"target": f"{host}-acceptance-target-{index}"},
                    "schema_sha256": schema_hash,
                    "status": "succeeded",
                    "native_object_ids": [f"{host}-object-{index}"],
                }],
            }
            receipt_ref = write_artifact(
                root,
                f"host-acceptance/{host}/receipts/{test_id}.json",
                json.dumps(receipt, sort_keys=True).encode("utf-8"),
            )
            project_ref = write_artifact(
                root,
                f"host-acceptance/{host}/projects/{test_id}.native",
                f"native project {host} {test_id}".encode("utf-8"),
            )
            test_runs.append({
                "test_id": test_id,
                "capability_family": family,
                "status": "PASS",
                "actual_desktop_run": True,
                "host_process_observed": True,
                "host_process_id": process_id,
                "native_result_verified": True,
                "geometry_validation_pass": True,
                "tools_used": [tool_id],
                "tool_schema_hashes": {tool_id: schema_hash},
                "native_execution_receipt": receipt_ref,
                "saved_project": project_ref,
                "save_close_reopen": {
                    "save_pass": True,
                    "close_confirmed": True,
                    "reopen_confirmed": True,
                    "post_reopen_validation_pass": True,
                },
            })
        hosts[host] = {
            "application_version": app_version,
            "addon_version": addon_version,
            "actual_desktop_run": True,
            "simulation": False,
            "host_process_observed": True,
            "host_process_id": process_id,
            "active_document": f"{host}-acceptance-document",
            "units": "mm",
            "live_tool_catalogue": catalogue_ref,
            "test_runs": test_runs,
        }
    report = {
        "schema_version": "nextai.native-host-acceptance.v1",
        "status": "PASS",
        "captured_at_utc": "2026-12-21T00:00:00Z",
        "actual_desktop_acceptance": True,
        "simulation": False,
        "hosts": hosts,
    }
    (root / "native_host_acceptance.v1.json").write_text(
        json.dumps(report, indent=2), encoding="utf-8"
    )


class NativeHostAcceptanceGateTests(unittest.TestCase):
    def test_missing_desktop_acceptance_report_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(phase2_dataset.DatasetError, "Actual four-host desktop acceptance is missing"):
                phase2_dataset._validate_native_host_acceptance(Path(temporary))

    def test_simulated_desktop_report_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_acceptance_report(root)
            report_path = root / "native_host_acceptance.v1.json"
            report = json.loads(report_path.read_text(encoding="utf-8"))
            report["simulation"] = True
            report_path.write_text(json.dumps(report), encoding="utf-8")
            with self.assertRaisesRegex(phase2_dataset.DatasetError, "Simulated/CI-only"):
                phase2_dataset._validate_native_host_acceptance(root)

    def test_missing_native_test_family_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_acceptance_report(root, omit_family=("revit", "native_3d_stairs"))
            with self.assertRaisesRegex(phase2_dataset.DatasetError, "required desktop acceptance tests are missing"):
                phase2_dataset._validate_native_host_acceptance(root)

    def test_live_schema_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_acceptance_report(root)
            report_path = root / "native_host_acceptance.v1.json"
            report = json.loads(report_path.read_text(encoding="utf-8"))
            first = report["hosts"]["autocad"]["test_runs"][0]
            first["tool_schema_hashes"][first["tools_used"][0]] = "0" * 64
            report_path.write_text(json.dumps(report), encoding="utf-8")
            with self.assertRaisesRegex(phase2_dataset.DatasetError, "does not match live discovery"):
                phase2_dataset._validate_native_host_acceptance(root)

    def test_all_four_actual_desktop_hosts_pass_with_hashed_round_trip_evidence(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            make_acceptance_report(root)
            result = phase2_dataset._validate_native_host_acceptance(root)
            self.assertEqual(result["status"], "PASS")
            self.assertEqual(set(result["host_results"]), set(HOSTS))
            for host in HOSTS:
                with self.subTest(host=host):
                    self.assertGreaterEqual(
                        result["host_results"][host]["passed_test_count"],
                        len(HOST_FAMILIES[host]),
                    )


if __name__ == "__main__":
    unittest.main()
