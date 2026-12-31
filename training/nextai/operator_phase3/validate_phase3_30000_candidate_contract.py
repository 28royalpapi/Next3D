#!/usr/bin/env python3
"""Validate the 30,000-step Phase 3 candidate contract without authorising training.

This checks the proposed curriculum, split/group arithmetic, host allocations,
quota-window bookkeeping and protection of the active 6,000-step budget. It does
not validate a 15,000-record dataset, create an SFT package or permit Kaggle launch.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
CANDIDATE_PATH = HERE / "phase3_training_30000_candidate.v1.json"
ACTIVE_BUDGET_PATH = HERE / "phase3_training_budget.v1.json"
HOSTS = {"autocad", "revit", "freecad", "bimcraft"}
SPLITS = {"train", "validation", "test"}
EXPECTED_FAMILIES = {
    "tool_capability_grounding",
    "architectural_building",
    "architectural_edit_building",
    "electrical_building",
    "plumbing_building",
    "coordinated_mep_building",
    "mechanical_component_assembly",
    "edit_recovery_planning",
    "integrated_operator_planning",
    "structural_calculation_request_building",
    "structural_detailing_building",
}
EXPECTED_RECORDS = {"train": 12000, "validation": 1500, "test": 1500}
EXPECTED_GROUPS = {"train": 3125, "validation": 395, "test": 395}


def _fail(message: str) -> None:
    raise ValueError(message)


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        _fail(f"cannot read {path}: {exc}")
    if not isinstance(value, dict):
        _fail(f"{path} must contain a JSON object")
    return value


def validate_candidate_contract(
    repo_root: Path,
    candidate_path: Path | None = None,
) -> dict[str, Any]:
    """Validate the versioned candidate and return a non-launch readiness receipt."""
    root = repo_root.resolve()
    candidate_file = (candidate_path or CANDIDATE_PATH).resolve()
    candidate = _read_json(candidate_file)
    if candidate.get("schema_version") != "nextai.phase3.30000-step-candidate.v1":
        _fail("unsupported 30k candidate schema_version")
    if candidate.get("status") != "CANDIDATE_DEFINED_DATASET_AND_GPU_PREFLIGHT_NOT_YET_PASSED_LAUNCH_NOT_AUTHORIZED":
        _fail("candidate must remain explicitly not authorised until all launch gates pass")
    if candidate.get("training_evidence_class") != "planning_supervision":
        _fail("30k candidate must remain planning_supervision, not native execution evidence")

    model = candidate.get("model") or {}
    if model.get("planned_phase3_additional_steps") != 30000:
        _fail("candidate must allocate exactly 30,000 additional optimizer updates")
    if model.get("train_examples") != EXPECTED_RECORDS["train"]:
        _fail("candidate model train_examples differs from the 12,000-record train target")
    if model.get("validation_examples") != EXPECTED_RECORDS["validation"]:
        _fail("candidate model validation_examples differs from the 1,500-record target")
    if model.get("test_examples") != EXPECTED_RECORDS["test"]:
        _fail("candidate model test_examples differs from the 1,500-record target")
    if model.get("held_out_validation_test_used_for_gradient_updates") is not False:
        _fail("validation and held-out test records must never contribute gradient updates")

    stages = candidate.get("stages")
    if not isinstance(stages, list) or len(stages) != 10:
        _fail("candidate must contain the ten reviewed learning stages")
    expected_start = 1
    host_totals = {host: 0 for host in HOSTS}
    for index, stage in enumerate(stages):
        name = str(stage.get("name") or f"stage[{index}]")
        start, end, steps = stage.get("start"), stage.get("end"), stage.get("steps")
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in (start, end, steps)):
            _fail(f"{name}: stage boundaries and steps must be integers")
        if start != expected_start or end < start or end - start + 1 != steps:
            _fail(f"{name}: stage ranges must be contiguous and match their optimizer-step count")
        host_steps = stage.get("host_steps")
        if not isinstance(host_steps, dict) or set(host_steps) != HOSTS:
            _fail(f"{name}: every stage must explicitly allocate all four native hosts")
        if any(not isinstance(v, int) or isinstance(v, bool) or v < 0 for v in host_steps.values()):
            _fail(f"{name}: host step allocations must be non-negative integers")
        if sum(host_steps.values()) != steps:
            _fail(f"{name}: host allocations do not sum to the stage optimizer-step count")
        for host, count in host_steps.items():
            host_totals[host] += count
        expected_start = end + 1
    if expected_start != 30001:
        _fail("the ten stage ranges must end at optimizer update 30,000")
    if sum(host_totals.values()) != 30000:
        _fail("the four host allocations do not sum to 30,000")

    coverage = candidate.get("data_coverage") or {}
    record_targets = coverage.get("split_record_targets") or {}
    group_targets = coverage.get("split_reference_group_targets") or {}
    if record_targets != EXPECTED_RECORDS:
        _fail("candidate split record targets must be exactly 12,000/1,500/1,500")
    if group_targets != EXPECTED_GROUPS:
        _fail("candidate split reference-group targets must be exactly 3,125/395/395")
    if coverage.get("expected_total_records") != 15000:
        _fail("candidate total record target must be 15,000")
    if coverage.get("expected_total_reference_groups") != 3915:
        _fail("candidate total reference-group target must be 3,915")

    family_hosts = coverage.get("reference_group_family_hosts") or {}
    if set(family_hosts) != EXPECTED_FAMILIES:
        _fail("candidate must define host coverage for all eleven task families")
    for family, hosts in family_hosts.items():
        if not isinstance(hosts, list) or not hosts or len(hosts) != len(set(hosts)):
            _fail(f"{family}: expected host list must be non-empty and unique")
        if not set(hosts).issubset(HOSTS):
            _fail(f"{family}: unsupported native host in reference-group allocation")
        if family == "mechanical_component_assembly":
            if set(hosts) != {"autocad", "freecad"}:
                _fail("machining/component part training is restricted to AutoCAD and FreeCAD")
        elif set(hosts) != HOSTS:
            _fail(f"{family}: this candidate family requires independent records for all four hosts")

    family_counts = coverage.get("family_group_targets") or {}
    if set(family_counts) != SPLITS:
        _fail("family_group_targets must define train, validation and test")
    for split, targets in family_counts.items():
        if set(targets) != EXPECTED_FAMILIES:
            _fail(f"{split}: family quota table must contain all eleven task families")
        if any(not isinstance(value, int) or isinstance(value, bool) or value < 0 for value in targets.values()):
            _fail(f"{split}: family quotas must be non-negative integer group counts")
        calculated_groups = sum(targets.values())
        calculated_records = sum(targets[family] * len(family_hosts[family]) for family in EXPECTED_FAMILIES)
        if calculated_groups != group_targets[split]:
            _fail(f"{split}: family quotas sum to {calculated_groups}, expected {group_targets[split]} groups")
        if calculated_records != record_targets[split]:
            _fail(f"{split}: family/host quotas produce {calculated_records}, expected {record_targets[split]} records")

    quota = candidate.get("quota_plan") or {}
    if quota.get("user_reported_current_window_gpu_hours") != 19:
        _fail("current reported GPU window must remain separately recorded as 19 hours")
    if quota.get("user_reported_new_january_2_window_gpu_hours") != 30:
        _fail("the Jan 2 GPU window must remain separately recorded as 30 hours")
    split = quota.get("desired_split") or {}
    if split != {"current_window_step_target": 20000, "january_2_window_step_target": 10000}:
        _fail("the proposed quota split must be 20,000 current-window plus 10,000 Jan 2 updates")
    if quota.get("windows_are_separate_not_stacked") is not True:
        _fail("separate GPU quota windows must never be represented as stacked/accumulated time")
    if quota.get("no_runtime_estimate_without_benchmark") is not True:
        _fail("quota targets must not be presented as a runtime promise without a timed benchmark")

    guard = candidate.get("active_guard_policy") or {}
    active_path = root / "training" / "nextai" / "operator_phase3" / ACTIVE_BUDGET_PATH.name
    active = _read_json(active_path)
    active_steps = (active.get("optimizer_steps") or {}).get("planned_additional_steps")
    if active_steps != 6000 or guard.get("current_active_phase3_additional_step_guard") != 6000:
        _fail("the active 6,000-step guard must remain unchanged while the 30k candidate is prepared")
    if guard.get("change_active_guard") is not False:
        _fail("candidate validation must not change the active 6,000-step guard")
    if guard.get("do_not_submit_to_kaggle_until_all_launch_gates_pass") is not True:
        _fail("candidate must retain the Kaggle preflight/launch gate")

    readiness = candidate.get("implementation_readiness") or {}
    candidate_readiness = readiness.get("30000_candidate_only") or {}
    required_unfinished = {
        "candidate_specific_dataset_validator",
        "candidate_specific_sft_builder_for_all_11_task_families",
        "candidate_kaggle_notebook_and_resume_receipt",
        "reviewed_source_records_and_images",
    }
    # The contract checker is not a substitute for these missing delivery items.
    if not required_unfinished.issubset(candidate_readiness):
        _fail("candidate implementation-readiness declaration omits a required workstream")
    missing_work = [
        name for name in sorted(required_unfinished)
        if str(candidate_readiness[name]).startswith("NOT_YET")
    ]
    # Keep the receipt explicit: the validator does not silently promote readiness.
    structural = candidate.get("structural_coverage") or {}
    if structural.get("storeys_above_ground_supported") != [0, 1, 2, 3, 4, 5]:
        _fail("structural curriculum must retain bungalow through five upper storeys")
    candidate_data_paths = (
        "candidate_record_schema",
        "candidate_dataset_validator",
        "candidate_manifest_schema",
    )
    for key in candidate_data_paths:
        relative = coverage.get(key)
        if not isinstance(relative, str) or not (root / relative).is_file():
            _fail("candidate data workflow is missing its linked contract: " + key)
    structural_contract_paths = (
        "request_schema",
        "calculation_result_schema",
        "calculation_result_validator",
        "transmission_receipt_schema",
        "transmission_receipt_validator",
        "native_drawing_plan_schema",
        "native_drawing_plan_validator",
    )
    for key in structural_contract_paths:
        relative = structural.get(key)
        if not isinstance(relative, str) or not (root / relative).is_file():
            _fail("candidate structural workflow is missing its linked contract: " + key)
    structural_rules = candidate.get("structural_drawing_package_rules") or {}
    bungalow = structural_rules.get("bungalow") or {}
    if bungalow.get("storeys_above_ground") != 0:
        _fail("bungalow must be represented as one occupied ground level and zero upper storeys")
    if "no invented intermediate suspended floor slab" not in bungalow.get("required_understanding", []):
        _fail("bungalow rules must prevent an invented intermediate suspended slab")
    if not structural_rules.get("cantilever", {}).get("mandatory_external_checks"):
        _fail("cantilever workflow must retain external design checks")
    code_policy = candidate.get("code_basis_policy") or {}
    if code_policy.get("selection_rule", "").find("No universal or remembered-code default") < 0:
        _fail("multi-discipline code basis must not silently choose a universal default")

    return {
        "status": "CANDIDATE_CONTRACT_PASS_NOT_DATASET_READY",
        "planned_additional_optimizer_updates": 30000,
        "stage_count": len(stages),
        "split_record_targets": record_targets,
        "split_reference_group_targets": group_targets,
        "host_step_allocations": host_totals,
        "quota_window_targets": split,
        "active_phase3_guard": active_steps,
        "dataset_validator_complete": False,
        "all_family_sft_complete": False,
        "reviewed_dataset_present": False,
        "kaggle_launch_authorized": False,
        "not_yet_implemented_workstreams": missing_work,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=Path.cwd())
    parser.add_argument("--candidate", type=Path, default=CANDIDATE_PATH)
    args = parser.parse_args()
    receipt = validate_candidate_contract(args.repo_root, args.candidate)
    print(json.dumps(receipt, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
