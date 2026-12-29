from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "training" / "nextai" / "operator_phase3"))
from four_host_reference_pairing import (
    ARCHITECTURE_CHECKS, validate_four_host_reference_groups, FourHostPairingError,
)

HOSTS = ("autocad", "revit", "freecad", "bimcraft")
MEP_CHECKS = (
    "electrical_plan_is_separate_and_matches_same_building_levels",
    "hvac_mechanical_services_plan_is_separate_and_matches_same_building_levels",
    "plumbing_plan_is_separate_and_matches_same_building_levels",
    "electrical_devices_routes_and_circuit_references_are_connected_where_native_system_support_exists",
    "hvac_equipment_supply_return_exhaust_and_terminals_are_connected_where_native_system_support_exists",
    "plumbing_fixtures_and_pipe_networks_are_connected_where_native_system_support_exists",
    "mep_risers_connect_the_correct_levels",
    "mep_routes_are_checked_against_rooms_shafts_stairs_slabs_voids_and_structure",
)


def canonical_hash(value):
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def make_four_host_group(family="architectural_building"):
    records = []
    formats = {"autocad": "DWG", "revit": "RVT", "freecad": "FCStd", "bimcraft": "BIMCraft-native"}
    versions = {"autocad": "AutoCAD 2026", "revit": "Revit 2026", "freecad": "FreeCAD 1.1", "bimcraft": "BIMCraft 2026"}
    for index, host in enumerate(HOSTS):
        visual_inputs = [
            {"sheet_id": "A-GF", "kind": "architectural_floor_plan", "discipline": "architecture", "level_id": "ground", "artifact": {"sha256": "a" * 64}},
            {"sheet_id": "A-FF", "kind": "architectural_floor_plan", "discipline": "architecture", "level_id": "upper", "artifact": {"sha256": "b" * 64}},
        ]
        if family == "coordinated_mep_building":
            visual_inputs.extend([
                {"sheet_id": "E-GF", "kind": "electrical_plan", "discipline": "electrical", "level_id": "ground", "artifact": {"sha256": "d" * 64}},
                {"sheet_id": "E-FF", "kind": "electrical_plan", "discipline": "electrical", "level_id": "upper", "artifact": {"sha256": "1" * 64}},
                {"sheet_id": "M-GF", "kind": "mechanical_plan", "discipline": "mechanical", "level_id": "ground", "artifact": {"sha256": "e" * 64}},
                {"sheet_id": "M-FF", "kind": "mechanical_plan", "discipline": "mechanical", "level_id": "upper", "artifact": {"sha256": "2" * 64}},
                {"sheet_id": "P-GF", "kind": "plumbing_plan", "discipline": "plumbing", "level_id": "ground", "artifact": {"sha256": "f" * 64}},
                {"sheet_id": "P-FF", "kind": "plumbing_plan", "discipline": "plumbing", "level_id": "upper", "artifact": {"sha256": "3" * 64}},
            ])
        drawing_visuals = [item for item in visual_inputs if item["kind"] != "workspace_snapshot"]
        source_hashes = [item["artifact"]["sha256"] for item in drawing_visuals]
        bundle_sheets = sorted([
            {
                "sheet_id": item["sheet_id"],
                "kind": item["kind"],
                "discipline": item["discipline"],
                "level_id": item.get("level_id"),
                "image_sha256": item["artifact"]["sha256"],
            }
            for item in drawing_visuals
        ], key=lambda item: item["sheet_id"])
        task = {
            "confirmed_specification": {"building_reference": "building-001", "building_id": "building-001"},
            "acceptance_requirements": ["preserve dimensions", "preserve room and service relationships"],
        }
        reference_bundle_hash = canonical_hash({"sheets": bundle_sheets})
        requirements_hash = canonical_hash({
            "confirmed_specification": task["confirmed_specification"],
            "acceptance_requirements": task["acceptance_requirements"],
        })
        output_hash = hashlib.sha256(f"native-output:{host}".encode("utf-8")).hexdigest()
        records.append({
            "record_id": f"{host}-record",
            "split": "train",
            "allocation_bucket": host,
            "phase3_task_family": family,
            "project_lineage_id": f"lineage-{host}",
            "visual_inputs": visual_inputs,
            "task": task,
            "native_ui_catalogue": {"application_version": versions[host], "ui_capture": {"process_id": index + 1}},
            "validation": {"checks": [
                {"check_id": item, "status": "PASS"}
                for item in (sorted(ARCHITECTURE_CHECKS) + (list(MEP_CHECKS) if family == "coordinated_mep_building" else []))
            ]},
            "round_trip": {"saved_file": {"sha256": output_hash}},
            "reference_pairing": {
                "task_family": family,
                "reference_group_id": "building-001",
                "reference_bundle_sha256": reference_bundle_hash,
                "source_image_sha256s": source_hashes,
                "requirements_sha256": requirements_hash,
                "confirmed_specification": task["confirmed_specification"],
                "acceptance_requirements": task["acceptance_requirements"],
                "host_application_version": versions[host],
                "same_building_id": "building-001" if family == "coordinated_mep_building" else "",
                "host_id": host,
                "required_hosts": list(HOSTS),
                "host_native_output_sha256": output_hash,
                "native_project_format": formats[host],
                "created_with_host_native_tools": True,
                "imported_from_other_host_output": False,
            },
        })
    return records


class FourHostPairingTests(unittest.TestCase):
    def test_rejects_architecture_trace_missing_door_window_wall_validation(self):
        records = make_four_host_group()
        records[0]["validation"]["checks"] = [
            item for item in records[0]["validation"]["checks"]
            if item["check_id"] != "doors_are_hosted_in_correct_wall_openings_and_connect_intended_spaces"
        ]
        with self.assertRaisesRegex(FourHostPairingError, "architectural reconstruction lacks passing wall/opening/topology checks"):
            validate_four_host_reference_groups({"train": records, "validation": [], "test": []})

    def test_rejects_architecture_trace_when_opening_validation_fails(self):
        records = make_four_host_group()
        for item in records[0]["validation"]["checks"]:
            if item["check_id"] == "windows_are_hosted_in_correct_wall_openings":
                item["status"] = "FAIL"
        with self.assertRaisesRegex(FourHostPairingError, "not_passed=.*windows_are_hosted_in_correct_wall_openings"):
            validate_four_host_reference_groups({"train": records, "validation": [], "test": []})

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

    def test_accepts_same_dimensioned_mechanical_reference_in_autocad_and_freecad_only(self):
        records = make_four_host_group("mechanical_component_assembly")[:2]
        expected_hosts = ("autocad", "freecad")
        formats = ("DWG", "FCStd")
        versions = ("AutoCAD 2026", "FreeCAD 1.1")
        for index, record in enumerate(records):
            host = expected_hosts[index]
            output_hash = hashlib.sha256(f"native-{host}".encode()).hexdigest()
            record["allocation_bucket"] = host
            record["phase3_task_family"] = "mechanical_component_assembly"
            record["project_lineage_id"] = f"mechanical-lineage-{host}"
            record["task"]["confirmed_specification"]["mechanical_part_or_assembly_id"] = "PART-001"
            record["task"]["confirmed_specification"].pop("building_id", None)
            record["reference_pairing"]["confirmed_specification"] = record["task"]["confirmed_specification"]
            record["reference_pairing"]["acceptance_requirements"] = record["task"]["acceptance_requirements"]
            record["native_ui_catalogue"]["application_version"] = versions[index]
            record["reference_pairing"].update({
                "task_family": "mechanical_component_assembly",
                "source_family_id": "mechanical-step-family-01",
                "host_id": host,
                "required_hosts": list(expected_hosts),
                "host_application_version": versions[index],
                "native_project_format": formats[index],
                "host_native_output_sha256": output_hash,
                "same_building_id": "",
            })
            record["visual_inputs"] = [{
                "sheet_id": "MECH-001",
                "kind": "detail",
                "discipline": "mechanical",
                "level_id": None,
                "artifact": {"sha256": "8" * 64},
            }]
            record["reference_pairing"]["source_image_sha256s"] = ["8" * 64]
            record["reference_pairing"]["reference_bundle_sha256"] = canonical_hash({
                "sheets": [{
                    "sheet_id": "MECH-001",
                    "kind": "detail",
                    "discipline": "mechanical",
                    "level_id": None,
                    "image_sha256": "8" * 64,
                }]
            })
            record["reference_pairing"]["requirements_sha256"] = canonical_hash({
                "confirmed_specification": record["task"]["confirmed_specification"],
                "acceptance_requirements": record["task"]["acceptance_requirements"],
            })
            record["round_trip"]["saved_file"]["sha256"] = output_hash
            record["validation"]["checks"] = [
                {"check_id": "dimensioned_geometry_matches_reference", "status": "PASS"},
                {"check_id": "orthographic_views_and_datums_are_consistent", "status": "PASS"},
                {"check_id": "native_geometry_or_feature_structure_is_valid", "status": "PASS"},
            ]
        summary = validate_four_host_reference_groups({"train": records, "validation": [], "test": []})
        self.assertEqual(summary["splits"]["train"]["paired_reference_group_count"], 1)
        self.assertEqual(
            summary["required_hosts_by_family"]["mechanical_component_assembly"],
            ["autocad", "freecad"],
        )

    def test_rejects_mechanical_reference_without_freecad_reconstruction(self):
        records = make_four_host_group("mechanical_component_assembly")[:1]
        for record in records:
            record["phase3_task_family"] = "mechanical_component_assembly"
            record["reference_pairing"]["task_family"] = "mechanical_component_assembly"
            record["reference_pairing"]["source_family_id"] = "mechanical-step-family-01"
            record["reference_pairing"]["required_hosts"] = ["autocad", "freecad"]
            record["task"]["confirmed_specification"]["mechanical_part_or_assembly_id"] = "PART-001"
            record["task"]["confirmed_specification"].pop("building_id", None)
            record["reference_pairing"]["confirmed_specification"] = record["task"]["confirmed_specification"]
            record["reference_pairing"]["acceptance_requirements"] = record["task"]["acceptance_requirements"]
            record["visual_inputs"] = [{
                "sheet_id": "MECH-001", "kind": "detail", "discipline": "mechanical",
                "level_id": None, "artifact": {"sha256": "8" * 64},
            }]
            record["reference_pairing"]["source_image_sha256s"] = ["8" * 64]
            record["reference_pairing"]["reference_bundle_sha256"] = canonical_hash({
                "sheets": [{"sheet_id": "MECH-001", "kind": "detail", "discipline": "mechanical",
                            "level_id": None, "image_sha256": "8" * 64}]
            })
            record["reference_pairing"]["requirements_sha256"] = canonical_hash({
                "confirmed_specification": record["task"]["confirmed_specification"],
                "acceptance_requirements": record["task"]["acceptance_requirements"],
            })
            record["validation"]["checks"] = [
                {"check_id": "dimensioned_geometry_matches_reference", "status": "PASS"},
                {"check_id": "orthographic_views_and_datums_are_consistent", "status": "PASS"},
                {"check_id": "native_geometry_or_feature_structure_is_valid", "status": "PASS"},
            ]
        with self.assertRaisesRegex(FourHostPairingError, "incomplete"):
            validate_four_host_reference_groups({"train": records, "validation": [], "test": []})

    def test_rejects_a_missing_source_sheet_identifier(self):
        records = make_four_host_group()
        records[0]["visual_inputs"][0]["sheet_id"] = ""
        with self.assertRaisesRegex(FourHostPairingError, "non-empty source sheet_id"):
            validate_four_host_reference_groups({"train": records, "validation": [], "test": []})

    def test_rejects_an_mep_bundle_missing_upper_floor_plumbing(self):
        records = make_four_host_group("coordinated_mep_building")
        for record in records:
            record["visual_inputs"] = [
                item for item in record["visual_inputs"] if item["sheet_id"] != "P-FF"
            ]
            sheets = sorted([
                {
                    "sheet_id": item["sheet_id"],
                    "kind": item["kind"],
                    "discipline": item["discipline"],
                    "level_id": item.get("level_id"),
                    "image_sha256": item["artifact"]["sha256"],
                }
                for item in record["visual_inputs"]
            ], key=lambda item: item["sheet_id"])
            record["reference_pairing"]["source_image_sha256s"] = [
                item["artifact"]["sha256"] for item in record["visual_inputs"]
            ]
            record["reference_pairing"]["reference_bundle_sha256"] = canonical_hash({"sheets": sheets})
        with self.assertRaisesRegex(FourHostPairingError, "missing plumbing_plan for level 'upper'"):
            validate_four_host_reference_groups({"train": records, "validation": [], "test": []})

    def test_rejects_missing_host_recreation(self):
        records = make_four_host_group()
        with self.assertRaisesRegex(FourHostPairingError, "incomplete"):
            validate_four_host_reference_groups({"train": records[:3], "validation": [], "test": []})

    def test_rejects_different_source_hashes_between_hosts(self):
        records = make_four_host_group()
        records[1]["reference_pairing"]["source_image_sha256s"] = ["0" * 64, "b" * 64]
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

    def test_rejects_modified_confirmed_requirements_hash(self):
        records = make_four_host_group()
        records[0]["reference_pairing"]["requirements_sha256"] = "9" * 64
        with self.assertRaisesRegex(FourHostPairingError, "does not fingerprint the actual confirmed requirements"):
            validate_four_host_reference_groups({"train": records, "validation": [], "test": []})


if __name__ == "__main__":
    unittest.main(verbosity=2)
