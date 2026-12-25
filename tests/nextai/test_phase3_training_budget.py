from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "training" / "nextai"))
sys.path.insert(0, str(ROOT / "training" / "nextai" / "operator_phase3"))
from train_nextai import (
    PHASE3_OPERATOR_STEPS,
    PHASE3_TRAINING_PROFILE,
    validate_operator_phase3_manifest,
)
from four_host_reference_pairing import ARCHITECTURE_CHECKS, validate_four_host_reference_groups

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


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _canonical_digest(value: object) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _paired_evidence_records(split: str, family_counts: dict[str, int]) -> list[dict]:
    records = []
    formats = {"autocad": "DWG", "revit": "RVT", "freecad": "FCStd", "bimcraft": "BIMCraft-native"}
    versions = {"autocad": "AutoCAD 2026", "revit": "Revit 2026", "freecad": "FreeCAD 1.1", "bimcraft": "BIMCraft 2026"}
    for family, group_count in family_counts.items():
        for group_index in range(group_count):
            group_id = f"{split}-{family}-{group_index:04d}"
            sheet_kinds = [
                ("architectural_floor_plan", "architecture", "ground"),
                ("architectural_floor_plan", "architecture", "upper"),
            ]
            if family == "coordinated_mep_building":
                sheet_kinds.extend([
                    ("electrical_plan", "electrical", "ground"),
                    ("electrical_plan", "electrical", "upper"),
                    ("mechanical_plan", "mechanical", "ground"),
                    ("mechanical_plan", "mechanical", "upper"),
                    ("plumbing_plan", "plumbing", "ground"),
                    ("plumbing_plan", "plumbing", "upper"),
                ])
            elif family == "mechanical_component_assembly":
                sheet_kinds = [("detail", "mechanical", None)]
            source_hashes = [
                _digest(f"source:{group_id}:{kind}:{level or 'detail'}")
                for kind, _discipline, level in sheet_kinds
            ]
            visual_inputs = []
            for sheet_index, ((kind, discipline, level), image_hash) in enumerate(zip(sheet_kinds, source_hashes)):
                visual_inputs.append({
                    "sheet_id": f"sheet-{sheet_index}",
                    "kind": kind,
                    "discipline": discipline,
                    "level_id": level,
                    "artifact": {"sha256": image_hash},
                })
            bundle_sheets = sorted([
                {
                    "sheet_id": item["sheet_id"],
                    "kind": item["kind"],
                    "discipline": item["discipline"],
                    "level_id": item.get("level_id"),
                    "image_sha256": item["artifact"]["sha256"],
                }
                for item in visual_inputs
            ], key=lambda item: item["sheet_id"])
            bundle_hash = _canonical_digest({"sheets": bundle_sheets})
            confirmed_specification = {"reference_group": group_id}
            if family == "coordinated_mep_building":
                confirmed_specification["building_id"] = group_id
            elif family == "mechanical_component_assembly":
                confirmed_specification["mechanical_part_or_assembly_id"] = group_id
            task = {
                "confirmed_specification": confirmed_specification,
                "acceptance_requirements": ["preserve source dimensions", "preserve host-native model semantics"],
            }
            requirements_hash = _canonical_digest({
                "confirmed_specification": task["confirmed_specification"],
                "acceptance_requirements": task["acceptance_requirements"],
            })
            group_hosts = ("autocad", "freecad") if family == "mechanical_component_assembly" else HOSTS
            for host_index, host in enumerate(group_hosts):
                output_hash = _digest(f"native-output:{group_id}:{host}")
                app_version = versions[host]
                pairing = {
                    "task_family": family,
                    "reference_group_id": group_id,
                    "source_family_id": (
                        f"{split}-mechanical-source-family-{group_index % 10}"
                        if family == "mechanical_component_assembly" else ""
                    ),
                    "reference_bundle_sha256": bundle_hash,
                    "source_image_sha256s": source_hashes,
                    "requirements_sha256": requirements_hash,
                    "confirmed_specification": task["confirmed_specification"],
                    "acceptance_requirements": task["acceptance_requirements"],
                    "host_application_version": app_version,
                    "same_building_id": group_id if family == "coordinated_mep_building" else "",
                    "host_id": host,
                    "required_hosts": list(group_hosts),
                    "host_native_output_sha256": output_hash,
                    "native_project_format": formats[host],
                    "created_with_host_native_tools": True,
                    "imported_from_other_host_output": False,
                }
                if family == "coordinated_mep_building":
                    validation_checks = tuple(sorted(ARCHITECTURE_CHECKS)) + MEP_CHECKS
                elif family == "mechanical_component_assembly":
                    validation_checks = (
                        "dimensioned_geometry_matches_reference",
                        "orthographic_views_and_datums_are_consistent",
                        "native_geometry_or_feature_structure_is_valid",
                    )
                else:
                    validation_checks = tuple(sorted(ARCHITECTURE_CHECKS))
                records.append({
                    "record_id": f"{group_id}-{host}",
                    "split": split,
                    "allocation_bucket": host,
                    "project_lineage_id": f"lineage:{group_id}:{host}",
                    "phase3_task_family": family,
                    "reference_pairing": pairing,
                    "visual_inputs": visual_inputs,
                    "task": task,
                    "native_ui_catalogue": {
                        "application_version": app_version,
                        "ui_capture": {"process_id": f"{group_id}:{host}"},
                    },
                    "round_trip": {"saved_file": {"sha256": output_hash}},
                    "validation": {
                        "checks": [
                            {"check_id": check_id, "status": "PASS"}
                            for check_id in validation_checks
                        ]
                    },
                })
    return records

def make_manifest(root: Path, *, train_per_host: int = 750) -> dict:
    minimums = {"train": train_per_host, "validation": 75, "test": 75}
    split_counts = {}
    host_counts = {}
    artifacts = {}
    evidence_records = {}
    for split, per_host in minimums.items():
        if split == "train" and per_host >= 750:
            family_counts = {
                "architectural_building": 469,
                "coordinated_mep_building": 281,
                "mechanical_component_assembly": 250,
            }
        elif split == "train":
            family_counts = {
                "architectural_building": (per_host * 5 + 3) // 8,
                "coordinated_mep_building": per_host - ((per_host * 5 + 3) // 8),
            }
        else:
            family_counts = {
                "architectural_building": 47,
                "coordinated_mep_building": 28,
                "mechanical_component_assembly": 25,
            }
        evidence_records[split] = _paired_evidence_records(split, family_counts)
        base_host_count = sum(
            count for family, count in family_counts.items()
            if family != "mechanical_component_assembly"
        )
        mechanical_groups = family_counts.get("mechanical_component_assembly", 0)
        host_counts[split] = {
            "autocad": base_host_count + mechanical_groups,
            "revit": base_host_count,
            "freecad": base_host_count + mechanical_groups,
            "bimcraft": base_host_count,
        }
        count = sum(host_counts[split].values())
        split_counts[split] = count
        sft_name = f"{split}.jsonl"
        evidence_name = f"{split}.native-evidence.jsonl"
        with (root / sft_name).open("w", encoding="utf-8", newline="\n") as handle:
            for index in range(count):
                handle.write(json.dumps({"record_id": f"{split}-sft-{index}", "split": split}) + "\n")
        with (root / evidence_name).open("w", encoding="utf-8", newline="\n") as handle:
            for record in evidence_records[split]:
                handle.write(json.dumps(record, sort_keys=True) + "\n")
        artifacts[split] = {
            "sft_path": sft_name,
            "sft_sha256": hashlib.sha256((root / sft_name).read_bytes()).hexdigest(),
            "evidence_path": evidence_name,
            "evidence_sha256": hashlib.sha256((root / evidence_name).read_bytes()).hexdigest(),
            "records": count,
        }

    pairing_report = validate_four_host_reference_groups(evidence_records)
    visual_hashes = {
        item["artifact"]["sha256"]
        for split_records in evidence_records.values()
        for record in split_records
        for item in record.get("visual_inputs", [])
    }
    fingerprint = hashlib.sha256(
        "".join(artifacts[split]["sft_sha256"] for split in ("train", "validation", "test")).encode("ascii")
    ).hexdigest()
    return {
        "schema_version": "nextai.phase3.toolbar-action-dataset.v1",
        "status": "PASS",
        "phase": "operator_phase3",
        "split_counts": split_counts,
        "host_counts": host_counts,
        "artifacts": artifacts,
        "data_fingerprint": fingerprint,
        "native_action_count": 15000,
        "distinct_visual_hash_count": len(visual_hashes),
        "toolbar_action_training_ready_records": sum(split_counts.values()),
        "all_actions_have_exact_ui_surface_refs": True,
        "all_actions_match_live_native_tool_schema_hashes": True,
        "all_records_pass_native_save_close_reopen": True,
        "four_host_reference_pairing_status": pairing_report["status"],
        "four_host_reference_pairing": pairing_report,
        "all_paired_reference_groups_have_independent_native_outputs": True,
        "phase2_dataset_modified": False,
        "phase2_source_fingerprint": "unchanged-and-not-imported",
    }

class Phase3TrainingBudgetTests(unittest.TestCase):
    def test_budget_is_exactly_six_thousand_steps_and_stage_windows_are_contiguous(self):
        self.assertEqual(PHASE3_OPERATOR_STEPS, 6000)
        stages = PHASE3_TRAINING_PROFILE["stages"]
        self.assertEqual(sum(stage["steps"] for stage in stages), 6000)
        self.assertEqual(stages[0]["start"], 1)
        self.assertEqual(stages[-1]["end"], 6000)
        for previous, current in zip(stages, stages[1:]):
            self.assertEqual(current["start"], previous["end"] + 1)

    def test_budget_has_all_four_hosts_and_stage_step_totals_match(self):
        expected_hosts = set(HOSTS)
        for stage in PHASE3_TRAINING_PROFILE["stages"]:
            self.assertEqual(set(stage["host_steps"]), expected_hosts)
            self.assertEqual(sum(stage["host_steps"].values()), stage["steps"])

    def test_phase3_requires_real_native_traces_and_protects_phase2(self):
        contract = PHASE3_TRAINING_PROFILE["data_contract"]
        self.assertTrue(contract["actual_host_execution_required"])
        self.assertTrue(contract["active_application_screenshots_required"])
        self.assertTrue(contract["action_to_visible_control_binding_required"])
        self.assertTrue(contract["save_close_reopen_evidence_required"])
        self.assertTrue(contract["train_validation_test_project_lineage_isolation_required"])
        self.assertTrue(contract["documentation_derived_operation_procedures_are_not_positive_native_traces"])
        self.assertTrue(contract["same_reference_bundle_required_for_architecture_and_mep"])
        self.assertTrue(contract["independent_native_reconstruction_in_all_four_hosts_required"])
        self.assertTrue(contract["engineering_reference_images_not_required_for_edit_undo_recovery"])
        self.assertTrue(contract["door_window_wall_host_and_room_adjacency_verification_required"])
        self.assertEqual(
            contract["required_architecture_validation_checks"],
            sorted(ARCHITECTURE_CHECKS),
        )

    def test_accepts_full_run_manifest_with_verified_artifact_hashes_and_sidecar_pairing(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = make_manifest(root)
            report = validate_operator_phase3_manifest(manifest, data_dir=root, max_steps=6000)
            self.assertEqual(report["status"], "PASS")
            self.assertEqual(report["split_counts"]["train"], 3500)
            self.assertEqual(report["native_action_count"], 15000)
            self.assertEqual(report["four_host_reference_pairing"]["splits"]["train"]["paired_reference_group_count"], 1000)

    def test_rejects_missing_four_host_reference_pairing_report(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = make_manifest(root)
            manifest.pop("four_host_reference_pairing")
            manifest.pop("four_host_reference_pairing_status")
            with self.assertRaisesRegex(ValueError, "native execution manifest failed its evidence contract"):
                validate_operator_phase3_manifest(manifest, data_dir=root, max_steps=6000)

    def test_rejects_underfilled_same_building_mep_pair_quota(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = make_manifest(root)
            manifest["four_host_reference_pairing"]["splits"]["train"]["groups_by_family"]["coordinated_mep_building"] = 280
            with self.assertRaisesRegex(ValueError, "required architecture, same-building MEP and mechanical paired-group quotas"):
                validate_operator_phase3_manifest(manifest, data_dir=root, max_steps=6000)

    def test_rejects_pair_count_below_full_run_gate(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = make_manifest(root)
            manifest["four_host_reference_pairing"]["splits"]["test"]["paired_reference_group_count"] = 99
            with self.assertRaisesRegex(ValueError, "at least 100 complete paired reference groups"):
                validate_operator_phase3_manifest(manifest, data_dir=root, max_steps=6000)

    def test_rejects_a_smaller_training_corpus_even_when_it_meets_the_builder_floor(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = make_manifest(root, train_per_host=50)
            with self.assertRaisesRegex(ValueError, "full 6,000-step data-volume gate"):
                validate_operator_phase3_manifest(manifest, data_dir=root, max_steps=6000)

    def test_rejects_a_non_phase3_step_target(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = make_manifest(root)
            with self.assertRaisesRegex(ValueError, "requires exactly 6000"):
                validate_operator_phase3_manifest(manifest, data_dir=root, max_steps=5000)

    def test_rejects_modified_sft_artifact(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            manifest = make_manifest(root)
            (root / "train.jsonl").write_text("tampered\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                validate_operator_phase3_manifest(manifest, data_dir=root, max_steps=6000)


if __name__ == "__main__":
    unittest.main(verbosity=2)
