from __future__ import annotations

import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "training" / "nextai" / "operator_phase3"))
from four_host_reference_pairing import validate_four_host_reference_groups, FourHostPairingError

HOSTS = ("autocad", "revit", "freecad", "bimcraft")
HASH_A = "a" * 64
HASH_B = "b" * 64
HASH_C = "c" * 64


def canonical_hash(value):
    import hashlib
    import json
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def make_four_host_group(family="architectural_building"):
    records = []
    for index, host in enumerate(HOSTS):
        visual_inputs = [
            {"kind": "architectural_floor_plan", "level_id": "ground", "artifact": {"sha256": HASH_A}},
            {"kind": "architectural_floor_plan", "level_id": "upper", "artifact": {"sha256": HASH_B}},
            {"kind": "workspace_snapshot", "artifact": {"sha256": HASH_C}},
        ]
        if family == "coordinated_mep_building":
            visual_inputs.extend([
                {"kind": "electrical_plan", "artifact": {"sha256": "d" * 64}},
                {"kind": "mechanical_plan", "artifact": {"sha256": "e" * 64}},
                {"kind": "plumbing_plan", "artifact": {"sha256": "f" * 64}},
            ])
        hashes = [item["artifact"]["sha256"] for item in visual_inputs if item["kind"] != "workspace_snapshot"]
        mep_checks = [
            "electrical_plan_is_separate_and_matches_same_building_levels",
            "hvac_mechanical_services_plan_is_separate_and_matches_same_building_levels",
            "plumbing_plan_is_separate_and_matches_same_building_levels",
            "electrical_devices_routes_and_circuit_references_are_connected_where_native_system_support_exists",
            "hvac_equipment_supply_return_exhaust_and_terminals_are_connected_where_native_system_support_exists",
            "plumbing_fixtures_and_pipe_networks_are_connected_where_native_system_support_exists",
            "mep_risers_connect_the_correct_levels",
            "mep_routes_are_checked_against_rooms_shafts_stairs_slabs_voids_and_structure",
        ] if family == "coordinated_mep_building" else []
        records.append({
            "record_id": f"{host}-record",
            "split": "train",
            "allocation_bucket": host,
            "phase3_task_family": family,
            "project_lineage_id": f"lineage-{host}",
            "visual_inputs": visual_inputs,
            "task": task,
            "native_ui_catalogue": {"application_version": app_version, "ui_capture": {"process_id": index + 1}},
            "validation": {"checks": [{"check_id": item, "status": "PASS"} for item in mep_checks]},
            "round_trip": {"saved_file": {"sha256": str(index + 1) * 64}},
            "reference_pairing": {
                "task_family": family,
                "reference_group_id": "building-001",
                "reference_bundle_sha256": reference_bundle_hash,
                "source_image_sha256s": hashes,
                "requirements_sha256": requirements_hash,
                "host_application_version": app_version,
                "same_building_id": "building-001" if family == "coordinated_mep_building" else "",
                "host_id": host,
                "required_hosts": list(HOSTS),
                "host_native_output_sha256": str(index + 1) * 64,
                "native_project_format": {"autocad": "DWG", "revit": "RVT", "freecad": "FCStd", "bimcraft": "BIMCraft"}[host],
                "created_with_host_native_tools": True,
                "imported_from_other_host_output": False,
            },
        })
    return records


class FourHostPairingTests(unittest.TestCase):
    def test_accepts_one_identical_architecture_reference_rebuilt_independently_in_all_hosts(self):
        summary = validate_four_host_reference_groups({
            "train": make_four_host_group(),
            "validation": [],
            "test": [],
        })
        self.assertEqual(summary["splits"]["train"]["paired_reference_group_count"], 1)
        self.assertEqual(summary["splits"]["train"]["paired_record_count"], 4)

    def test_accepts_same_building_architecture_electrical_hvac_and_plumbing_bundle(self):
        summary = validate_four_host_reference_groups({
            "train": make_four_host_group("coordinated_mep_building"),
            "validation": [],
            "test": [],
        })
        self.assertEqual(summary["splits"]["train"]["groups_by_family"]["coordinated_mep_building"], 1)

    def test_rejects_missing_host_recreation(self):
        records = make_four_host_group()
        with self.assertRaisesRegex(FourHostPairingError, "incomplete"):
            validate_four_host_reference_groups({"train": records[:3], "validation": [], "test": []})

    def test_rejects_different_source_hashes_between_hosts(self):
        records = make_four_host_group()
        records[1]["reference_pairing"]["source_image_sha256s"] = ["0" * 64, HASH_B]
        with self.assertRaisesRegex(FourHostPairingError, "do not match"):
            validate_four_host_reference_groups({"train": records, "validation": [], "test": []})

    def test_rejects_reusing_another_hosts_native_output(self):
        records = make_four_host_group()
        records[1]["reference_pairing"]["host_native_output_sha256"] = records[0]["reference_pairing"]["host_native_output_sha256"]
        records[1]["round_trip"]["saved_file"]["sha256"] = records[0]["round_trip"]["saved_file"]["sha256"]
        with self.assertRaisesRegex(FourHostPairingError, "reuses a native output"):
            validate_four_host_reference_groups({"train": records, "validation": [], "test": []})

    def test_rejects_cross_host_conversion_as_native_reconstruction(self):
        records = make_four_host_group()
        records[0]["reference_pairing"]["imported_from_other_host_output"] = True
        with self.assertRaisesRegex(FourHostPairingError, "cannot be used"):
            validate_four_host_reference_groups({"train": records, "validation": [], "test": []})


if __name__ == "__main__":
    unittest.main(verbosity=2)
