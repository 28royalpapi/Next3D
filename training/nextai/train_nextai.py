#!/usr/bin/env python3
"""LoRA SFT trainer for the single Qwen3.5-0.8B NextAI student."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import random
import sqlite3
import tempfile
from array import array
from pathlib import Path
from typing import Any, Iterable


PROFILE_PATH = Path(__file__).with_name("operator_phase2") / "operator_training_profile.v2.json"
TRAINING_PROFILE = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
PHASE2_OPERATOR_STEPS = int(TRAINING_PROFILE["phase2"]["additional_optimizer_steps"])
PHASE2_OPERATION_REFERENCE_TRAIN_RECORDS = int(TRAINING_PROFILE["native_operation_reference_training_records"])
PHASE2_NATIVE_ALLOCATION = {
    str(host): int(count)
    for host, count in TRAINING_PROFILE["host_allocation"].items()
}
PHASE2_MIN_DISTINCT_ARCHITECTURAL_PLANS = int(
    TRAINING_PROFILE["min_distinct_architectural_reference_plans"]
)
PHASE2_MIN_APARTMENT_UNIT_PLANS = int(TRAINING_PROFILE.get("min_distinct_apartment_unit_plans", 200))
PHASE2_MIN_APARTMENT_UNIT_TYPOLOGIES = int(TRAINING_PROFILE.get("min_distinct_apartment_unit_typologies", 30))
PHASE2_REQUIRED_APARTMENT_BEDROOM_COUNTS = set(
    int(value) for value in TRAINING_PROFILE.get("required_apartment_bedroom_counts", [1, 2, 3])
)
PHASE2_MIN_PAIRED_STOREY_GROUPS = int(TRAINING_PROFILE.get("min_paired_storey_reference_groups", 30))
PHASE2_MIN_STAIR_REFERENCE_PLANS = int(TRAINING_PROFILE.get("min_stair_reference_floorplans", 30))
PHASE2_REQUIRED_FOOTPRINT_SHAPES = set(TRAINING_PROFILE["required_footprint_shapes"])

PHASE3_PROFILE_PATH = Path(__file__).with_name("operator_phase3") / "phase3_training_budget.v1.json"
PHASE3_ARCHITECTURE_PROFILE_PATH = Path(__file__).with_name("operator_phase3") / "architecture_operator_profile.v1.json"
PHASE3_TRAINING_PROFILE = json.loads(PHASE3_PROFILE_PATH.read_text(encoding="utf-8"))
PHASE3_OPERATOR_STEPS = int(PHASE3_TRAINING_PROFILE["optimizer_steps"]["planned_additional_steps"])
PHASE3_MINIMUM_RECORDS = PHASE3_TRAINING_PROFILE["data_collection"]["minimums_for_full_6000_step_run"]
PHASE3_MINIMUM_PAIRED_GROUPS = PHASE3_TRAINING_PROFILE["data_collection"]["minimum_paired_reference_groups_per_split"]
PHASE3_MINIMUM_PAIRED_GROUPS_BY_FAMILY = PHASE3_TRAINING_PROFILE["data_collection"]["minimum_paired_reference_groups_by_family_per_split"]

# The 30k candidate has an independent contract, corpus and checkpoint policy.
# Do not alter PHASE3_OPERATOR_STEPS: the active 6k safety guard remains separate.
PHASE3_30000_CANDIDATE_PATH = Path(__file__).with_name("operator_phase3") / "phase3_training_30000_candidate.v1.json"
PHASE3_30000_CANDIDATE = json.loads(PHASE3_30000_CANDIDATE_PATH.read_text(encoding="utf-8"))
PHASE3_30000_CANDIDATE_STEPS = int(PHASE3_30000_CANDIDATE["model"]["planned_phase3_additional_steps"])
PHASE3_30000_FIRST_WINDOW_STEPS = int(PHASE3_30000_CANDIDATE["quota_plan"]["desired_split"]["current_window_step_target"])
PHASE3_30000_CUMULATIVE_TARGET = int(PHASE3_30000_CANDIDATE["model"]["target_cumulative_optimizer_step"])
PHASE3_30000_STAGE_ORDER = tuple(stage["name"] for stage in PHASE3_30000_CANDIDATE["stages"])


def phase2_resume_provenance(
    previous_config: dict[str, Any],
    *,
    current_phase2_manifest_sha256: str,
) -> dict[str, Any] | None:
    """Recover and verify Phase 2 identity when resuming a saved Trainer checkpoint."""
    if previous_config.get("phase") != "operator_phase2":
        return None

    expected = {
        "phase1_optimizer_steps": 6000,
        "phase2_optimizer_steps_target": PHASE2_OPERATOR_STEPS,
        "cumulative_optimizer_step_target": 6000 + PHASE2_OPERATOR_STEPS,
    }
    mismatches = {
        key: {"expected": value, "actual": previous_config.get(key)}
        for key, value in expected.items()
        if previous_config.get(key) != value
    }
    previous_manifest_sha256 = str(
        previous_config.get("phase2_dataset_manifest_sha256") or ""
    )
    if previous_manifest_sha256 != current_phase2_manifest_sha256:
        mismatches["phase2_dataset_manifest_sha256"] = {
            "expected": previous_manifest_sha256 or "present",
            "actual": current_phase2_manifest_sha256,
        }

    fingerprint = previous_config.get("initial_adapter_fingerprint")
    if not isinstance(fingerprint, dict) or not all(
        fingerprint.get(key)
        for key in ("adapter_config_sha256", "adapter_weights_sha256", "base_model_name_or_path")
    ):
        mismatches["initial_adapter_fingerprint"] = {
            "expected": "verified Phase 1 adapter fingerprint",
            "actual": fingerprint,
        }

    if mismatches:
        raise ValueError(
            "Phase 2 checkpoint provenance does not match the original run: "
            + json.dumps(mismatches, ensure_ascii=False, sort_keys=True)
        )

    return {
        "phase": "operator_phase2",
        "phase1_optimizer_steps": 6000,
        "phase2_optimizer_steps_target": PHASE2_OPERATOR_STEPS,
        "cumulative_optimizer_step_target": 6000 + PHASE2_OPERATOR_STEPS,
        "initial_adapter_fingerprint": fingerprint,
        "phase2_dataset_manifest_sha256": previous_manifest_sha256,
        # Phase 1's optimizer was intentionally not carried into Phase 2.
        "optimizer_state_restored": False,
        # This flag records that this continuation restores Phase 2's own Trainer state.
        "phase2_resume_optimizer_state_restored": True,
    }


def validate_operator_phase2_manifest(
    manifest: dict[str, Any],
    *,
    max_steps: int,
    cross_host_mep_approved: bool = False,
) -> None:
    """Validate the reference-derived pretraining corpus and defer desktop evidence to release.

    Reference-derived operation procedures are deliberately not native execution
    traces. A separate actual desktop acceptance suite remains mandatory after
    model training and before release.
    """
    if max_steps != PHASE2_OPERATOR_STEPS:
        raise ValueError(
            f"Phase 2 requires exactly {PHASE2_OPERATOR_STEPS} additional optimizer steps; "
            f"received {max_steps}."
        )
    if cross_host_mep_approved:
        raise ValueError("The extra 400-record cross-host MEP allocation has not been approved.")

    expected = {
        "schema_version": "nextai.operator-phase2-dataset.v1",
        "status": "PASS",
        "training_is_operator_only": True,
        "training_evidence_class": "reference_derived_native_operation_procedure",
        "training_record_count": PHASE2_OPERATION_REFERENCE_TRAIN_RECORDS,
        "training_allocation_actual": PHASE2_NATIVE_ALLOCATION,
        "training_allocation_target": PHASE2_NATIVE_ALLOCATION,
        "native_trace_training_records": 0,
        "reference_derived_operation_training_records": PHASE2_OPERATION_REFERENCE_TRAIN_RECORDS,
        "operation_reference_records_are_native_traces": False,
        "native_trace_evidence_required": False,
        "native_execution_evidence": False,
        "native_execution_trace_count": 0,
        "execution_receipts_present": False,
        "native_host_acceptance_status": "DEFERRED_POST_TRAINING",
        "native_host_acceptance_actual_desktop": False,
        "native_host_acceptance_required_before_gpu_submission": False,
        "training_requires_post_training_desktop_release_gate": True,
        "architectural_reference_pack_status": "PASS",
        "architectural_reference_license": "CC-BY-4.0",
        "cross_host_mep_allocation_confirmed": False,
        "phase_two_optimizer_steps_target": PHASE2_OPERATOR_STEPS,
    }
    mismatches = {
        key: {"expected": value, "actual": manifest.get(key)}
        for key, value in expected.items()
        if manifest.get(key) != value
    }
    if mismatches:
        raise ValueError(
            "Reference-derived operator Phase 2 manifest does not satisfy the "
            "7,600-record/four-host/10,000-step contract: "
            + json.dumps(mismatches, ensure_ascii=False, sort_keys=True)
        )

    plan_count = int(manifest.get("distinct_architectural_reference_plan_count", 0))
    if plan_count < PHASE2_MIN_DISTINCT_ARCHITECTURAL_PLANS:
        raise ValueError(
            f"Operator corpus requires at least {PHASE2_MIN_DISTINCT_ARCHITECTURAL_PLANS} "
            f"distinct licensed architectural floor plans; found {plan_count}."
        )
    apartment_count = int(manifest.get("selected_apartment_unit_count", 0))
    if apartment_count < PHASE2_MIN_APARTMENT_UNIT_PLANS:
        raise ValueError(
            f"Operator corpus requires at least {PHASE2_MIN_APARTMENT_UNIT_PLANS} "
            f"individual apartment unit plans; found {apartment_count}."
        )
    apartment_typology_count = int(manifest.get("distinct_apartment_unit_typology_count", 0))
    if apartment_typology_count < PHASE2_MIN_APARTMENT_UNIT_TYPOLOGIES:
        raise ValueError(
            f"Operator corpus requires at least {PHASE2_MIN_APARTMENT_UNIT_TYPOLOGIES} "
            f"distinct apartment unit typologies; found {apartment_typology_count}."
        )
    bedroom_coverage = set(
        int(value) for value in manifest.get("apartment_unit_bedroom_count_coverage", [])
    )
    if not PHASE2_REQUIRED_APARTMENT_BEDROOM_COUNTS.issubset(bedroom_coverage):
        raise ValueError(
            "Apartment unit corpus must include one-, two- and three-bedroom plans: "
            + json.dumps(sorted(bedroom_coverage))
        )
    paired_storey_groups = int(manifest.get("paired_storey_group_count", 0))
    if paired_storey_groups < PHASE2_MIN_PAIRED_STOREY_GROUPS:
        raise ValueError(
            f"Operator corpus requires at least {PHASE2_MIN_PAIRED_STOREY_GROUPS} "
            f"same-building paired storey references; found {paired_storey_groups}."
        )
    stair_plans = int(manifest.get("staircase_reference_records", 0))
    if stair_plans < PHASE2_MIN_STAIR_REFERENCE_PLANS:
        raise ValueError(
            f"Operator corpus requires at least {PHASE2_MIN_STAIR_REFERENCE_PLANS} "
            f"stair-containing floorplans; found {stair_plans}."
        )
    unit_manifest_hash = str(manifest.get("apartment_unit_reference_manifest_sha256") or "")
    if len(unit_manifest_hash) != 64 or any(ch not in "0123456789abcdef" for ch in unit_manifest_hash.lower()):
        raise ValueError("The 200-plan apartment-unit manifest must be SHA-256 pinned.")
    paired_duplex_claim = manifest.get("paired_storeys_are_same_duplex_unit")
    if paired_duplex_claim is not False:
        raise ValueError("Paired storeys must not be misrepresented as a verified duplex apartment.")
    shapes = set(manifest.get("footprint_shape_coverage", []))
    if shapes != PHASE2_REQUIRED_FOOTPRINT_SHAPES:
        raise ValueError(
            "Operator corpus does not cover all required footprint shapes: "
            + json.dumps({
                "missing": sorted(PHASE2_REQUIRED_FOOTPRINT_SHAPES - shapes),
                "unexpected": sorted(shapes - PHASE2_REQUIRED_FOOTPRINT_SHAPES),
            })
        )
    catalog_hash = str(manifest.get("operation_reference_catalog_sha256") or "")
    if len(catalog_hash) != 64 or any(ch not in "0123456789abcdef" for ch in catalog_hash.lower()):
        raise ValueError("Operation reference catalog must be SHA-256 pinned in the dataset manifest.")
    if not manifest.get("source_register"):
        raise ValueError("Reference-derived operations must retain their source register.")
    if len({item.get("id") for item in manifest["source_register"] if isinstance(item, dict)}) != len(manifest["source_register"]):
        raise ValueError("Operation reference source register contains duplicate or malformed entries.")
    if any(not isinstance(item, dict) or not str(item.get("url", "")).startswith("https://") for item in manifest["source_register"]):
        raise ValueError("Every operation reference source must retain a valid HTTPS URL.")


def validate_operator_phase3_manifest(
    manifest: dict[str, Any],
    *,
    data_dir: Path,
    max_steps: int,
) -> dict[str, Any]:
    """Fail closed unless Phase 3 contains real, versioned native execution traces."""
    if max_steps != PHASE3_OPERATOR_STEPS:
        raise ValueError(
            f"Phase 3 requires exactly {PHASE3_OPERATOR_STEPS} additional optimizer steps; "
            f"received {max_steps}."
        )
    expected = {
        "schema_version": "nextai.phase3.toolbar-action-dataset.v1",
        "status": "PASS",
        "phase": "operator_phase3",
        "all_actions_have_exact_ui_surface_refs": True,
        "all_actions_match_live_native_tool_schema_hashes": True,
        "all_records_pass_native_save_close_reopen": True,
        "four_host_reference_pairing_status": "PASS",
        "all_paired_reference_groups_have_independent_native_outputs": True,
        "phase2_dataset_modified": False,
        "phase2_source_fingerprint": "unchanged-and-not-imported",
    }
    mismatches = {
        key: {"expected": value, "actual": manifest.get(key)}
        for key, value in expected.items()
        if manifest.get(key) != value
    }
    if mismatches:
        raise ValueError(
            "Phase 3 native execution manifest failed its evidence contract: "
            + json.dumps(mismatches, ensure_ascii=False, sort_keys=True)
        )

    minimums = PHASE3_MINIMUM_RECORDS["per_host"]
    host_counts = manifest.get("host_counts") or {}
    split_counts = manifest.get("split_counts") or {}
    expected_hosts = {"autocad", "revit", "freecad", "bimcraft"}
    for split in ("train", "validation", "test"):
        counts = host_counts.get(split) or {}
        missing = expected_hosts - set(counts)
        if missing:
            raise ValueError(
                f"Phase 3 {split} split is missing hosts: {sorted(missing)}."
            )
        target = int(minimums[split])
        deficient = {
            host: {"required": target, "actual": int(counts.get(host, 0))}
            for host in sorted(expected_hosts)
            if int(counts.get(host, 0)) < target
        }
        if deficient:
            raise ValueError(
                f"Phase 3 {split} split does not meet its full 6,000-step data-volume gate: "
                + json.dumps(deficient, sort_keys=True)
            )
        if int(split_counts.get(split, 0)) != sum(int(v) for v in counts.values()):
            raise ValueError(
                f"Phase 3 {split} split count does not equal its native host allocations."
            )

    required_totals = PHASE3_MINIMUM_RECORDS["total"]
    for split in ("train", "validation", "test"):
        actual = int(split_counts.get(split, 0))
        target = int(required_totals[split])
        if actual < target:
            raise ValueError(
                f"Phase 3 {split} needs at least {target} unique verified task-session records; "
                f"found {actual}."
            )

    pairing_report = manifest.get("four_host_reference_pairing")
    if manifest.get("four_host_reference_pairing_status") != "PASS" or not isinstance(pairing_report, dict):
        raise ValueError(
            "Phase 3 manifest is missing a passing same-reference native pairing report."
        )
    if pairing_report.get("status") != "PASS" or set(pairing_report.get("required_hosts") or []) != expected_hosts:
        raise ValueError("Phase 3 paired reference report does not cover the four required applications.")
    expected_hosts_by_family = {
        "architectural_building": {"autocad", "revit", "freecad", "bimcraft"},
        "coordinated_mep_building": {"autocad", "revit", "freecad", "bimcraft"},
        "mechanical_component_assembly": {"autocad", "freecad"},
    }
    declared_hosts_by_family = pairing_report.get("required_hosts_by_family") or {}
    for family, required_family_hosts in expected_hosts_by_family.items():
        if set(declared_hosts_by_family.get(family) or []) != required_family_hosts:
            raise ValueError(
                f"Phase 3 {family} pairing must use exactly {sorted(required_family_hosts)}."
            )
    pairing_splits = pairing_report.get("splits") or {}
    for split in ("train", "validation", "test"):
        report = pairing_splits.get(split) or {}
        group_count = int(report.get("paired_reference_group_count", 0))
        required_group_count = int(PHASE3_MINIMUM_PAIRED_GROUPS[split])
        if group_count < required_group_count:
            raise ValueError(
                f"Phase 3 {split} needs at least {required_group_count} complete paired reference groups; "
                f"found {group_count}."
            )
        family_counts = report.get("groups_by_family") or {}
        family_minimums = PHASE3_MINIMUM_PAIRED_GROUPS_BY_FAMILY[split]
        deficient_families = {
            family: {"required": int(required), "actual": int(family_counts.get(family, 0))}
            for family, required in family_minimums.items()
            if int(family_counts.get(family, 0)) < int(required)
        }
        if deficient_families:
            raise ValueError(
                f"Phase 3 {split} does not meet the required architecture, same-building MEP and mechanical paired-group quotas: "
                + json.dumps(deficient_families, sort_keys=True)
            )
        if sum(int(value) for value in family_counts.values()) != group_count:
            raise ValueError(
                f"Phase 3 {split} paired-group family counts do not equal the total group count."
            )

    action_count = int(manifest.get("native_action_count", 0))
    if action_count <= 0:
        raise ValueError("Phase 3 manifest contains no verified native actions.")
    total_records = sum(int(split_counts[split]) for split in ("train", "validation", "test"))
    if int(manifest.get("toolbar_action_training_ready_records", 0)) != total_records:
        raise ValueError("Phase 3 training-ready record count does not match the split totals.")
    if int(manifest.get("distinct_visual_hash_count", 0)) <= 0:
        raise ValueError("Phase 3 manifest contains no distinct visual evidence.")

    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, dict):
        raise ValueError("Phase 3 manifest is missing split artifact hashes.")
    verified_artifacts: dict[str, dict[str, str]] = {}
    evidence_records_by_split: dict[str, list[dict[str, Any]]] = {
        split: [] for split in ("train", "validation", "test")
    }
    for split in ("train", "validation", "test"):
        entry = artifacts.get(split)
        if not isinstance(entry, dict):
            raise ValueError(f"Phase 3 manifest is missing the {split} artifacts.")
        verified_artifacts[split] = {}
        for key, hash_key in (("sft_path", "sft_sha256"), ("evidence_path", "evidence_sha256")):
            relative = Path(str(entry.get(key) or ""))
            if not relative.parts or relative.is_absolute() or ".." in relative.parts:
                raise ValueError(f"Phase 3 {split} {key} must be a safe relative path.")
            artifact_path = (data_dir / relative).resolve()
            try:
                artifact_path.relative_to(data_dir.resolve())
            except ValueError as exc:
                raise ValueError(f"Phase 3 {split} {key} escapes the dataset root.") from exc
            if not artifact_path.is_file():
                raise FileNotFoundError(f"Phase 3 {split} artifact is missing: {relative}")
            actual_sha = hashlib.sha256(artifact_path.read_bytes()).hexdigest()
            expected_sha = str(entry.get(hash_key) or "").lower()
            if len(expected_sha) != 64 or actual_sha != expected_sha:
                raise ValueError(f"Phase 3 {split} {key} SHA-256 mismatch.")
            verified_artifacts[split][key] = actual_sha
            if key == "sft_path":
                with artifact_path.open("r", encoding="utf-8") as sft_file:
                    actual_sft_records = sum(1 for line in sft_file if line.strip())
                if actual_sft_records != int(split_counts[split]):
                    raise ValueError(
                        f"Phase 3 {split} SFT file contains {actual_sft_records} records; "
                        f"manifest declares {split_counts[split]}."
                    )
            if key == "evidence_path":
                seen_evidence_ids: set[str] = set()
                with artifact_path.open("r", encoding="utf-8") as evidence_file:
                    for line_number, line in enumerate(evidence_file, 1):
                        if not line.strip():
                            continue
                        try:
                            evidence_record = json.loads(line)
                        except json.JSONDecodeError as exc:
                            raise ValueError(
                                f"Phase 3 {split} native evidence line {line_number} is invalid JSON."
                            ) from exc
                        if not isinstance(evidence_record, dict):
                            raise ValueError(
                                f"Phase 3 {split} native evidence line {line_number} is not an object."
                            )
                        evidence_id = str(evidence_record.get("record_id") or "")
                        if not evidence_id or evidence_id in seen_evidence_ids:
                            raise ValueError(
                                f"Phase 3 {split} native evidence has a missing or duplicate record ID."
                            )
                        seen_evidence_ids.add(evidence_id)
                        if evidence_record.get("split") != split:
                            raise ValueError(
                                f"Phase 3 {split} native evidence contains a record from another split."
                            )
                        evidence_records_by_split[split].append(evidence_record)
                if len(evidence_records_by_split[split]) != int(split_counts[split]):
                    raise ValueError(
                        f"Phase 3 {split} native evidence count does not match the SFT record count."
                    )
        if int(entry.get("records", -1)) != int(split_counts[split]):
            raise ValueError(f"Phase 3 {split} artifact record count mismatch.")

    # Recompute the paired-reference gate from the hashed evidence sidecars,
    # rather than trusting a summary copied into dataset_manifest.json.
    try:
        from operator_phase3.four_host_reference_pairing import validate_four_host_reference_groups
    except ImportError as exc:
        raise RuntimeError("The Phase 3 four-host pairing validator is unavailable to the trainer.") from exc
    recomputed_pairing_report = validate_four_host_reference_groups(evidence_records_by_split)
    if recomputed_pairing_report != pairing_report:
        raise ValueError(
            "Phase 3 four-host pairing manifest does not match the hashed native evidence sidecars."
        )

    fingerprint = hashlib.sha256(
        "".join(artifacts[split]["sft_sha256"] for split in ("train", "validation", "test")).encode("ascii")
    ).hexdigest()
    if manifest.get("data_fingerprint") != fingerprint:
        raise ValueError("Phase 3 dataset fingerprint does not match its verified SFT artifacts.")

    return {
        "status": "PASS",
        "phase": "operator_phase3",
        "optimizer_steps_target": PHASE3_OPERATOR_STEPS,
        "split_counts": {split: int(split_counts[split]) for split in ("train", "validation", "test")},
        "host_counts": host_counts,
        "four_host_reference_pairing": pairing_report,
        "native_action_count": action_count,
        "distinct_visual_hash_count": int(manifest["distinct_visual_hash_count"]),
        "data_fingerprint": fingerprint,
        "verified_artifacts": verified_artifacts,
        "held_out_test_used_for_gradient_updates": False,
    }


def validate_operator_phase3_planning_manifest(
    manifest: dict[str, Any],
    *,
    data_dir: Path,
    source_data_dir: Path,
    max_steps: int,
    enforce_full_training_coverage: bool = True,
) -> dict[str, Any]:
    """Validate paired, multi-sheet planning SFT apart from execution traces.

    The default path always enforces the full 6,000-step planning corpus budget.
    The optional false setting exists only so unit tests can exercise the
    converter/trainer interface with small synthetic fixtures; it is not exposed
    by the training CLI or Kaggle notebook.
    """
    if max_steps != PHASE3_OPERATOR_STEPS:
        raise ValueError(
            f"Phase 3 planning requires exactly {PHASE3_OPERATOR_STEPS} additional optimizer steps; "
            f"received {max_steps}."
        )
    expected = {
        "schema_version": "nextai.phase3.action-plan-sft.v3",
        "record_schema_version": "nextai.phase3.action-plan-sft-record.v3",
        "status": "PASS",
        "phase": "operator_phase3_planning",
        "source_evidence_class": "planning_supervision",
        "native_execution_claimed": False,
        "native_execution_receipts_required_for_training": False,
        "native_connector_acceptance_remains_separate_release_gate": True,
        "training_rows_are_multimodal": True,
        "supporting_sheet_images_preserved": True,
        "tool_catalogues_embedded_in_user_context": True,
        "full_training_coverage": bool(enforce_full_training_coverage),
    }
    mismatches = {
        key: {"expected": value, "actual": manifest.get(key)}
        for key, value in expected.items()
        if manifest.get(key) != value
    }
    if mismatches:
        raise ValueError(
            "Phase 3 planning SFT manifest failed its evidence contract: "
            + json.dumps(mismatches, ensure_ascii=False, sort_keys=True)
        )

    from operator_phase3.validate_action_plan_dataset import validate_dataset

    source_root = source_data_dir.resolve()
    source_manifest_path = source_root / "dataset_manifest.json"
    if not source_manifest_path.is_file():
        raise FileNotFoundError("Original planning_supervision dataset_manifest.json is missing.")
    source_manifest_sha = hashlib.sha256(source_manifest_path.read_bytes()).hexdigest()
    if source_manifest_sha != str(manifest.get("source_dataset_manifest_sha256") or ""):
        raise ValueError("The source planning dataset manifest SHA-256 changed after SFT preparation.")
    source_validation = validate_dataset(
        source_root,
        require_full_training_coverage=enforce_full_training_coverage,
    )
    if manifest.get("source_validation") != source_validation:
        raise ValueError("Prepared SFT manifest does not match the revalidated paired source planning corpus.")
    source_split_hashes = manifest.get("source_split_sha256") or {}
    for split in ("train", "validation", "test"):
        source_path = source_root / f"{split}.jsonl"
        if not source_path.is_file():
            raise FileNotFoundError(f"Original planning source {split}.jsonl is missing.")
        actual_source_hash = hashlib.sha256(source_path.read_bytes()).hexdigest()
        if source_split_hashes.get(split) != actual_source_hash:
            raise ValueError(f"Original planning source {split}.jsonl SHA-256 changed after SFT preparation.")

    expected_hosts = {"autocad", "revit", "freecad", "bimcraft"}
    split_counts = manifest.get("split_counts") or {}
    host_split_counts = manifest.get("host_split_counts") or {}
    if manifest.get("group_counts") != source_validation["group_counts"]:
        raise ValueError("Prepared SFT group counts do not match the paired source corpus.")
    if manifest.get("family_group_counts") != source_validation["family_group_counts"]:
        raise ValueError("Prepared SFT family/group counts do not match the paired source corpus.")
    if host_split_counts != source_validation["host_split_counts"]:
        raise ValueError("Prepared SFT host/split counts do not match the paired source corpus.")
    artifacts = manifest.get("artifacts") or {}
    verified_artifacts: dict[str, str] = {}
    seen_records: set[str] = set()
    group_split: dict[str, str] = {}
    image_split: dict[str, str] = {}
    from operator_phase3.prepare_action_plan_sft import (
        NESTED_CONTRACTS_PATH,
        STRUCTURAL_REQUEST_SCHEMA_PATH,
        STRUCTURAL_CODE_PROFILES_PATH,
        STRUCTURAL_TASK_FAMILY,
        build_completion,
        build_prompt,
        nested_contracts_for_record,
    )

    nested_contract_registry_sha256 = hashlib.sha256(
        NESTED_CONTRACTS_PATH.read_bytes()
    ).hexdigest()
    if manifest.get("nested_contract_registry_sha256") != nested_contract_registry_sha256:
        raise ValueError("Nested native-tool payload contract registry SHA-256 mismatch.")
    if manifest.get("nested_contracts_embedded_in_user_context") is not True:
        raise ValueError("Prepared SFT does not declare embedded nested native-tool contracts.")

    structural_schema_sha256 = hashlib.sha256(STRUCTURAL_REQUEST_SCHEMA_PATH.read_bytes()).hexdigest()
    structural_code_profiles_sha256 = hashlib.sha256(STRUCTURAL_CODE_PROFILES_PATH.read_bytes()).hexdigest()
    structural_manifest_flags = {
        "structural_request_contract_embedded_in_user_context": True,
        "structural_rows_are_request_only": True,
        "structural_training_consent_always_not_granted": True,
        "structural_request_schema_sha256": structural_schema_sha256,
        "structural_code_profile_registry_sha256": structural_code_profiles_sha256,
    }
    structural_manifest_mismatches = {
        key: {"expected": expected_value, "actual": manifest.get(key)}
        for key, expected_value in structural_manifest_flags.items()
        if manifest.get(key) != expected_value
    }
    if structural_manifest_mismatches:
        raise ValueError(
            "Prepared SFT structural-orchestration contract mismatch: "
            + json.dumps(structural_manifest_mismatches, ensure_ascii=False, sort_keys=True)
        )

    planning_budget = json.loads(
        (Path(__file__).with_name("operator_phase3") / "phase3_training_budget.v1.json").read_text(encoding="utf-8")
    )["planning_supervision"]
    task_family_to_stage = planning_budget["task_family_to_stage"]

    for split in ("train", "validation", "test"):
        source_count = int(source_validation["split_counts"].get(split, 0))
        source_records: dict[str, dict[str, Any]] = {}
        source_path = source_root / f"{split}.jsonl"
        with source_path.open("r", encoding="utf-8") as source_handle:
            for source_line_number, source_line in enumerate(source_handle, 1):
                if not source_line.strip():
                    continue
                source_record = json.loads(source_line)
                source_record_id = str(source_record.get("record_id") or "")
                if not source_record_id or source_record_id in source_records:
                    raise ValueError(
                        f"Original planning source {split}:{source_line_number} has a duplicate/missing record ID."
                    )
                source_records[source_record_id] = source_record
        if int(split_counts.get(split, -1)) != source_count or source_count <= 0:
            raise ValueError(f"Prepared Phase 3 planning {split} count does not match the reviewed source.")
        counts = host_split_counts.get(split) or {}
        missing = {
            host: int(counts.get(host, 0))
            for host in expected_hosts
            if int(counts.get(host, 0)) < 1
        }
        if missing:
            raise ValueError(f"Prepared Phase 3 planning {split} lacks all-host coverage: {missing}")
        entry = artifacts.get(split)
        if not isinstance(entry, dict):
            raise ValueError(f"Prepared Phase 3 planning manifest is missing {split} artifact metadata.")
        relative = Path(str(entry.get("path") or ""))
        if not relative.parts or relative.is_absolute() or ".." in relative.parts:
            raise ValueError(f"Prepared Phase 3 planning {split} path is unsafe.")
        artifact_path = (data_dir / relative).resolve()
        try:
            artifact_path.relative_to(data_dir.resolve())
        except ValueError as exc:
            raise ValueError(f"Prepared Phase 3 planning {split} path escapes the dataset root.") from exc
        if not artifact_path.is_file():
            raise FileNotFoundError(f"Prepared Phase 3 planning {split} SFT file is missing.")
        actual_sha = hashlib.sha256(artifact_path.read_bytes()).hexdigest()
        if actual_sha != str(entry.get("sha256") or ""):
            raise ValueError(f"Prepared Phase 3 planning {split} SFT SHA-256 mismatch.")
        row_count = 0
        with artifact_path.open("r", encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                row = json.loads(line)
                rid = str(row.get("record_id") or "")
                if not rid or rid in seen_records:
                    raise ValueError(f"Prepared Phase 3 planning {split}:{line_number} has a duplicate/missing record ID.")
                seen_records.add(rid)
                source_record = source_records.get(rid)
                if source_record is None:
                    raise ValueError(f"{rid}: prepared SFT row has no matching original reviewed source record.")
                if row.get("source_planning_record_id") != rid:
                    raise ValueError(f"{rid}: prepared SFT source-record identity mismatch.")
                expected_nested_contracts = nested_contracts_for_record(source_record)
                if row.get("nested_contracts") != expected_nested_contracts:
                    raise ValueError(f"{rid}: prepared nested native-tool payload contracts differ from the versioned registry.")
                if row.get("nested_contract_registry_sha256") != nested_contract_registry_sha256:
                    raise ValueError(f"{rid}: prepared nested native-tool contract registry hash mismatch.")
                source_group = source_record.get("reference_group") or {}
                if (
                    row.get("source_reference_group_id") != source_group.get("id")
                    or row.get("source_group_sha256") != source_group.get("source_bundle_sha256")
                    or row.get("confirmed_requirements_sha256") != source_group.get("requirements_sha256")
                    or row.get("reference_group_family") != source_group.get("family")
                ):
                    raise ValueError(f"{rid}: prepared SFT reference-group provenance differs from reviewed source.")
                if row.get("domain") != f"phase3_action_plan_{source_record['host']}_{source_record['task_family']}":
                    raise ValueError(f"{rid}: prepared SFT domain/host differs from reviewed source.")
                expected_stage = task_family_to_stage.get(source_record["task_family"])
                if row.get("curriculum_stage") != expected_stage:
                    raise ValueError(f"{rid}: prepared SFT curriculum stage differs from reviewed source task family.")
                if row.get("host_scope") != [source_record["host"]]:
                    raise ValueError(f"{rid}: prepared SFT host scope differs from reviewed source.")
                if row.get("schema_version") != "nextai.phase3.action-plan-sft-record.v3":
                    raise ValueError(f"{rid}: unsupported prepared SFT row schema.")
                if row.get("phase") != "operator_phase3_planning" or row.get("split") != split:
                    raise ValueError(f"{rid}: prepared SFT phase/split mismatch.")
                scope = row.get("host_scope")
                if not isinstance(scope, list) or len(scope) != 1 or scope[0] not in expected_hosts:
                    raise ValueError(f"{rid}: prepared SFT row must target exactly one native host.")
                images = row.get("images")
                metadata = row.get("image_metadata")
                source_images = source_record.get("reference_images") or []
                if not isinstance(images, list) or not images or not isinstance(metadata, list) or len(images) != len(metadata):
                    raise ValueError(f"{rid}: prepared SFT row lost one or more source images.")
                if len(images) != len(source_images):
                    raise ValueError(f"{rid}: prepared SFT image count differs from the reviewed source bundle.")
                for source_image, image_data in zip(source_images, metadata):
                    for field in ("sha256", "drawing_id", "sheet_id", "sheet_type", "discipline", "level"):
                        if image_data.get(field) != source_image.get(field):
                            raise ValueError(f"{rid}: prepared SFT sheet metadata differs from source for {field}.")
                user_messages = [m for m in row.get("messages", []) if m.get("role") == "user"]
                assistant_messages = [m for m in row.get("messages", []) if m.get("role") == "assistant"]
                if len(user_messages) != 1 or len(assistant_messages) != 1:
                    raise ValueError(f"{rid}: prepared SFT row must have one user and one assistant message.")
                user_content = user_messages[0].get("content")
                if not isinstance(user_content, list):
                    raise ValueError(f"{rid}: image-conditioned user content is not a list.")
                placeholders = sum(
                    1 for item in user_content
                    if isinstance(item, dict) and item.get("type") == "image"
                )
                if placeholders != len(images):
                    raise ValueError(f"{rid}: image placeholder count does not match reference bundle.")
                user_text = [
                    part.get("text", "")
                    for part in user_content
                    if isinstance(part, dict) and part.get("type") == "text"
                ]
                if len(user_text) != 1 or user_text[0] != build_prompt(source_record):
                    raise ValueError(f"{rid}: prepared SFT prompt differs from the reviewed source interpretation/catalogue.")
                assistant_content = assistant_messages[0].get("content")
                try:
                    target = json.loads(assistant_content)
                except (TypeError, json.JSONDecodeError) as exc:
                    raise ValueError(f"{rid}: assistant target is not valid JSON.") from exc
                expected_target = json.loads(build_completion(source_record))
                if target != expected_target:
                    raise ValueError(f"{rid}: prepared SFT action-plan target differs from the reviewed source record.")
                is_structural_request = source_record.get("task_family") == STRUCTURAL_TASK_FAMILY
                if row.get("structural_request_only") is not is_structural_request:
                    raise ValueError(f"{rid}: prepared SFT structural request-only marker differs from source task family.")
                expected_request_schema_hash = structural_schema_sha256 if is_structural_request else None
                expected_code_registry_hash = structural_code_profiles_sha256 if is_structural_request else None
                if row.get("structural_request_schema_sha256") != expected_request_schema_hash:
                    raise ValueError(f"{rid}: prepared SFT structural request schema hash mismatch.")
                if row.get("structural_code_profile_registry_sha256") != expected_code_registry_hash:
                    raise ValueError(f"{rid}: prepared SFT structural code-profile registry hash mismatch.")
                if is_structural_request:
                    request = target.get("external_calculation_request") or {}
                    consent = request.get("data_sharing_consent") or {}
                    if (
                        target.get("proposed_actions") != []
                        or target.get("native_mutation_permitted") is not False
                        or target.get("numerical_design_values_generated") is not False
                        or consent.get("status") != "not_granted"
                        or consent.get("transmission_permitted") is not False
                        or target.get("external_submission_status") != "NOT_SUBMITTED_PLANNING_ONLY"
                    ):
                        raise ValueError(f"{rid}: structural request target must remain request-only, untransmitted and non-mutating.")
                if target.get("execution_status") != "NOT_EXECUTED_PLANNING_ONLY":
                    raise ValueError(f"{rid}: prepared target falsely claims native execution.")
                source_group_id = str(row.get("source_reference_group_id") or "")
                if not source_group_id:
                    raise ValueError(f"{rid}: prepared target lost its paired reference-group ID.")
                prior_group_split = group_split.setdefault(source_group_id, split)
                if prior_group_split != split:
                    raise ValueError(f"Prepared SFT reference group leaks across splits: {source_group_id}")
                for image_ref, image_data in zip(images, metadata):
                    image_path = (data_dir / str(image_ref)).resolve()
                    try:
                        image_path.relative_to(data_dir.resolve())
                    except ValueError as exc:
                        raise ValueError(f"{rid}: prepared image path escapes SFT data root.") from exc
                    if not image_path.is_file():
                        raise FileNotFoundError(f"{rid}: prepared reference image is missing: {image_ref}")
                    image_hash = hashlib.sha256(image_path.read_bytes()).hexdigest()
                    if image_hash != str(image_data.get("sha256") or ""):
                        raise ValueError(f"{rid}: prepared reference image hash mismatch.")
                    prior_image_split = image_split.setdefault(image_hash, split)
                    if prior_image_split != split:
                        raise ValueError(f"Prepared SFT image leaks across splits: {image_hash}")
                row_count += 1
        if row_count != source_count or int(entry.get("records", -1)) != source_count:
            raise ValueError(f"Prepared Phase 3 planning {split} SFT record count mismatch.")
        verified_artifacts[split] = actual_sha

    fingerprint = hashlib.sha256(
        "".join(verified_artifacts[split] for split in ("train", "validation", "test")).encode("ascii")
    ).hexdigest()
    if manifest.get("data_fingerprint") != fingerprint:
        raise ValueError("Prepared Phase 3 planning SFT fingerprint mismatch.")
    if int(manifest.get("distinct_reference_image_count", 0)) < 1:
        raise ValueError("Prepared Phase 3 planning SFT contains no drawing images.")

    return {
        "status": "PASS",
        "phase": "operator_phase3_planning",
        "evidence_class": "planning_supervision",
        "optimizer_steps_target": PHASE3_OPERATOR_STEPS,
        "split_counts": {split: int(split_counts[split]) for split in ("train", "validation", "test")},
        "host_split_counts": host_split_counts,
        "group_counts": manifest.get("group_counts"),
        "family_group_counts": manifest.get("family_group_counts"),
        "source_dataset_manifest_sha256": source_manifest_sha,
        "data_fingerprint": fingerprint,
        "verified_artifacts": verified_artifacts,
        "native_execution_claimed": False,
        "full_training_coverage": bool(enforce_full_training_coverage),
        "held_out_test_used_for_gradient_updates": False,
    }


class IndexedJSONL:
    """Random-access JSONL dataset backed by a compact byte-offset index.

    Records are parsed on demand. The full corpus is never materialized as a
    Python list, which keeps memory use predictable for million-record training.
    Each worker process lazily owns its own file handle.
    """

    def __init__(self, path: Path):
        self.path = Path(path)
        if not self.path.is_file():
            raise FileNotFoundError(self.path)
        self.offsets = array("Q")
        with self.path.open("rb") as handle:
            while True:
                offset = handle.tell()
                line = handle.readline()
                if not line:
                    break
                if line.strip():
                    self.offsets.append(offset)
        self._handle = None
        self._pid = None

    def __len__(self) -> int:
        return len(self.offsets)

    def __getitem__(self, index: int) -> dict[str, Any]:
        if index < 0:
            index += len(self.offsets)
        if index < 0 or index >= len(self.offsets):
            raise IndexError(index)
        pid = os.getpid()
        if self._handle is None or self._pid != pid:
            self.close()
            self._handle = self.path.open("rb")
            self._pid = pid
        self._handle.seek(self.offsets[index])
        line = self._handle.readline()
        row = json.loads(line)
        if not isinstance(row, dict):
            raise ValueError(f"{self.path} record {index} is not a JSON object.")
        return row

    def __iter__(self):
        for index in range(len(self)):
            yield self[index]

    def close(self) -> None:
        if self._handle is not None:
            self._handle.close()
        self._handle = None
        self._pid = None

    def __getstate__(self):
        state = self.__dict__.copy()
        state["_handle"] = None
        state["_pid"] = None
        return state

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass


def validate_training_splits(
    train_rows: Iterable[dict[str, Any]],
    validation_rows: Iterable[dict[str, Any]],
    test_rows: Iterable[dict[str, Any]],
) -> dict[str, Any]:
    """Fail closed on invalid records, duplicate IDs and cross-split leakage.

    Identity indexes are held in a temporary SQLite file, not large Python sets.
    This keeps validation memory bounded when the corpus grows to hundreds of
    thousands or millions of records.
    """
    splits = {
        "train": train_rows,
        "validation": validation_rows,
        "test": test_rows,
    }
    summaries = {}
    with tempfile.TemporaryDirectory(prefix="nextai-integrity-") as temp_dir:
        db_path = Path(temp_dir) / "identities.sqlite3"
        connection = sqlite3.connect(str(db_path))
        try:
            connection.execute("PRAGMA journal_mode=OFF")
            connection.execute("PRAGMA synchronous=OFF")
            connection.execute("PRAGMA temp_store=FILE")
            connection.execute("PRAGMA cache_size=-16384")
            connection.execute(
                "CREATE TABLE identities ("
                "identity TEXT NOT NULL, split TEXT NOT NULL, "
                "PRIMARY KEY (identity, split)) WITHOUT ROWID"
            )
            connection.execute(
                "CREATE TABLE record_ids ("
                "record_id TEXT NOT NULL, split TEXT NOT NULL, "
                "PRIMARY KEY (record_id, split)) WITHOUT ROWID"
            )
            connection.execute(
                "CREATE TABLE group_ids ("
                "group_type TEXT NOT NULL, group_id TEXT NOT NULL, split TEXT NOT NULL, "
                "PRIMARY KEY (group_type, group_id, split)) WITHOUT ROWID"
            )

            for split_name, rows in splits.items():
                source_path = getattr(rows, "path", None)
                corpus_root = Path(source_path).parent if source_path is not None else Path.cwd()
                record_count = 0
                image_count = 0
                domains: set[str] = set()
                split_fingerprint = hashlib.sha256()

                for index, row in enumerate(rows):
                    if not isinstance(row, dict):
                        raise ValueError(f"{split_name}[{index}] is not a JSON object.")
                    record_count += 1
                    canonical_record = json.dumps(
                        row, sort_keys=True, ensure_ascii=False, separators=(",", ":")
                    )
                    split_fingerprint.update(canonical_record.encode("utf-8"))
                    split_fingerprint.update(b"\n")
                    record_id = str(row.get("record_id") or "").strip()
                    if record_id:
                        cursor = connection.execute(
                            "INSERT OR IGNORE INTO record_ids(record_id, split) VALUES (?, ?)",
                            (record_id, split_name),
                        )
                        if cursor.rowcount == 0:
                            raise ValueError(
                                f"Duplicate record_id {record_id!r} within {split_name}."
                            )
                        connection.execute(
                            "INSERT OR IGNORE INTO identities(identity, split) VALUES (?, ?)",
                            ("record_id:" + record_id, split_name),
                        )

                    for key, group_type in (
                        ("split_group", "split_group"),
                        ("source_group_sha256", "source_group_sha256"),
                    ):
                        value = str(row.get(key) or "").strip()
                        if value:
                            connection.execute(
                                "INSERT OR IGNORE INTO group_ids(group_type, group_id, split) "
                                "VALUES (?, ?, ?)",
                                (group_type, value, split_name),
                            )
                            connection.execute(
                                "INSERT OR IGNORE INTO identities(identity, split) VALUES (?, ?)",
                                (key + ":" + value, split_name),
                            )

                    domains.add(str(row.get("domain") or "unknown"))
                    messages = row.get("messages")
                    if isinstance(messages, list):
                        roles = {
                            message.get("role")
                            for message in messages
                            if isinstance(message, dict)
                        }
                        if "user" not in roles or "assistant" not in roles:
                            raise ValueError(
                                f"{split_name} record {record_id or index!r} must contain user and assistant messages."
                            )
                        last_assistant = next(
                            (
                                message for message in reversed(messages)
                                if isinstance(message, dict) and message.get("role") == "assistant"
                            ),
                            None,
                        )
                        assistant_content = (last_assistant or {}).get("content")
                        has_text = (
                            isinstance(assistant_content, str) and bool(assistant_content.strip())
                        ) or (
                            isinstance(assistant_content, list)
                            and any(
                                isinstance(part, dict)
                                and part.get("type") in {"text", "tool_call"}
                                and (part.get("text") or part.get("tool_call"))
                                for part in assistant_content
                            )
                        ) or bool((last_assistant or {}).get("tool_calls"))
                        if not has_text:
                            raise ValueError(
                                f"{split_name} record {record_id or index!r} has no assistant target."
                            )
                        conversation_row_for_collator(row)
                    else:
                        prompt = str(row.get("prompt") or "").strip()
                        completion = str(row.get("completion") or "").strip()
                        if not prompt or not completion:
                            raise ValueError(
                                f"{split_name} record {record_id or index!r} needs non-empty prompt and completion."
                            )

                    images = row.get("images") or []
                    if not isinstance(images, list):
                        raise ValueError(
                            f"{split_name} record {record_id or index!r} images must be a JSON array."
                        )
                    for image_path in images:
                        candidate = Path(str(image_path))
                        if not candidate.is_absolute():
                            candidate = corpus_root / candidate
                        if not candidate.is_file():
                            raise FileNotFoundError(
                                f"{split_name} record {record_id or index!r} references missing image: {image_path}"
                            )
                        image_count += 1

                connection.commit()
                unique_record_ids = connection.execute(
                    "SELECT COUNT(*) FROM record_ids WHERE split = ?",
                    (split_name,),
                ).fetchone()[0]
                split_group_count = connection.execute(
                    "SELECT COUNT(*) FROM group_ids WHERE split = ? AND group_type = 'split_group'",
                    (split_name,),
                ).fetchone()[0]
                source_group_count = connection.execute(
                    "SELECT COUNT(*) FROM group_ids WHERE split = ? AND group_type = 'source_group_sha256'",
                    (split_name,),
                ).fetchone()[0]
                summaries[split_name] = {
                    "records": record_count,
                    "records_sha256": split_fingerprint.hexdigest(),
                    "unique_record_ids": unique_record_ids,
                    "split_groups": split_group_count,
                    "source_groups": source_group_count,
                    "image_files": image_count,
                    "domains": sorted(domains),
                }

            conflicts = connection.execute(
                "SELECT identity, GROUP_CONCAT(split) AS splits "
                "FROM identities GROUP BY identity HAVING COUNT(*) > 1 LIMIT 8"
            ).fetchall()
            if conflicts:
                sample = [
                    {"identity": identity, "splits": sorted(str(splits_value).split(","))}
                    for identity, splits_value in conflicts
                ]
                raise ValueError(
                    "Data leakage detected: record IDs or source/split groups occur in more than one split: "
                    + json.dumps(sample, ensure_ascii=False)
                )
        finally:
            connection.close()

    return {
        "status": "PASS",
        "cross_split_identity_conflicts": 0,
        "identity_index_storage": "temporary_disk_backed_sqlite",
        "splits": summaries,
        "test_used_for_gradient_updates": False,
    }



PHASE2_CURRICULUM_PATH = Path(__file__).with_name("operator_phase2") / "operator_step_curriculum.v1.json"
PHASE2_CURRICULUM = json.loads(PHASE2_CURRICULUM_PATH.read_text(encoding="utf-8"))
PHASE2_STAGE_ORDER = tuple(PHASE2_CURRICULUM["curriculum_stage_order"])
PHASE3_CURRICULUM_PATH = Path(__file__).with_name("operator_phase3") / "phase3_training_budget.v1.json"
PHASE3_CURRICULUM = json.loads(PHASE3_CURRICULUM_PATH.read_text(encoding="utf-8"))
PHASE3_STAGE_ORDER = tuple(stage["name"] for stage in PHASE3_CURRICULUM["stages"])
# Phase 3 planning rows carry the six exact stages declared in the Phase 3
# budget. Add them to the progressive order so these examples are never
# silently routed into the generic engineering_disciplines fallback stage.
# Legacy stages remain available to old non-Phase-2/Phase-3 callers.
LEGACY_CURRICULUM_STAGES = (
    "cad_bim_fluency",
    "operator_methods",
    "foundations",
    "engineering_disciplines",
    "integrated_projects",
)
CURRICULUM_STAGE_ORDER = PHASE2_STAGE_ORDER + PHASE3_STAGE_ORDER + PHASE3_30000_STAGE_ORDER + LEGACY_CURRICULUM_STAGES


def curriculum_stage_for_record(row: dict[str, Any]) -> str:
    """Map a record to the progressive engineering learning stage."""
    explicit = str(row.get("curriculum_stage") or "").strip()
    if explicit in CURRICULUM_STAGE_ORDER:
        return explicit
    if row.get("phase") == "operator_phase2":
        raise ValueError(
            "Phase 2 native operator record is missing an explicit staged curriculum label: "
            + str(row.get("record_id") or "<unknown>")
        )

    domain = str(row.get("domain") or "unknown").strip().lower()
    foundation_prefixes = (
        "engineering_statics_",
        "engineering_structural_axial_",
        "engineering_structural_euler_column_",
        "engineering_mechanical_torsion",
        "engineering_hydraulics_",
        "engineering_geotechnical_",
        "engineering_mechanical_gear_ratio",
        "engineering_electrical_",
        "engineering_surveying_",
        "engineering_structural_section_",
        "engineering_beam_reactions_",
        "engineering_fem_axial_",
        "engineering_pipe_continuity_",
        "civil_earthwork_",
        "construction_concrete_quantity",
        "construction_reinforcement_mass",
    )
    if domain.startswith(foundation_prefixes):
        return "foundations"

    if domain.startswith(("cad_", "bim_", "ifc_")) or domain in {
        "swiss_dwellings_floorplan",
        "ifc_model_summary",
        "ifc_element_inventory",
    }:
        return "cad_bim_fluency"

    if domain in {"nextcad_native", "nextbim_native"}:
        return "integrated_projects"
    if domain.startswith(("design_execution_", "bim_execution_")):
        return "integrated_projects"

    if domain in {"nextcad_capability_knowledge", "nextbim_capability_knowledge"}:
        return "operator_methods"
    if domain == "engineering_skill_knowledge" or domain.startswith("design_intake_"):
        return "operator_methods"

    if domain.startswith(("engineering_", "civil_", "construction_")):
        return "engineering_disciplines"

    return "engineering_disciplines"


def build_progressive_curriculum_order(
    rows: Iterable[dict[str, Any]],
    *,
    seed: int = 3407,
    replay_fraction: float = 0.10,
    replay_chunk_size: int = 32,
) -> tuple[list[int], dict[str, Any]]:
    """Order one epoch as a progressive course with spaced rehearsal.

    Every unique record is used once in its assigned stage. At each later stage,
    a small random sample of earlier stages is inserted after each new-data chunk.
    This introduces spaced rehearsal without materializing record contents.
    """
    if not 0.0 <= replay_fraction <= 0.5:
        raise ValueError("replay_fraction must be between 0 and 0.5.")
    if replay_chunk_size < 1:
        raise ValueError("replay_chunk_size must be positive.")

    stage_indices: dict[str, list[int]] = {
        stage: [] for stage in CURRICULUM_STAGE_ORDER
    }
    domain_counts: dict[str, dict[str, int]] = {
        stage: {} for stage in CURRICULUM_STAGE_ORDER
    }
    host_stage_counts: dict[str, dict[str, int]] = {
        host: {stage: 0 for stage in PHASE2_STAGE_ORDER}
        for host in ("autocad", "revit", "freecad", "bimcraft")
    }
    phase2_record_count = 0
    non_phase2_record_count = 0
    record_fingerprint = hashlib.sha256()
    for index, row in enumerate(rows):
        stage = curriculum_stage_for_record(row)
        stage_indices[stage].append(index)
        if row.get("phase") == "operator_phase2":
            phase2_record_count += 1
            if stage not in PHASE2_STAGE_ORDER:
                raise ValueError(
                    f"Phase 2 record {row.get('record_id', index)!r} uses non-operator stage {stage!r}."
                )
            for host in row.get("host_scope", []):
                host_id = str(host).strip().lower()
                if host_id in host_stage_counts:
                    host_stage_counts[host_id][stage] += 1
        else:
            non_phase2_record_count += 1
        domain = str(row.get("domain") or "unknown")
        domain_counts[stage][domain] = domain_counts[stage].get(domain, 0) + 1
        # Hash the full canonical JSON record so a resumed checkpoint cannot
        # silently attach to a changed corpus with the same number of rows.
        canonical_record = json.dumps(
            row, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        )
        record_fingerprint.update(canonical_record.encode("utf-8"))
        record_fingerprint.update(b"\n")

    rng = random.Random(seed)
    for stage_index, stage in enumerate(CURRICULUM_STAGE_ORDER):
        random.Random(seed + 1009 * (stage_index + 1)).shuffle(stage_indices[stage])

    ordered_indices: list[int] = []
    prior_indices: list[int] = []
    unique_row_count = len(rows)  # IndexedJSONL exposes an inexpensive constant-time length.
    stage_reports: dict[str, Any] = {}
    replay_total = 0

    for stage in CURRICULUM_STAGE_ORDER:
        current = stage_indices[stage]
        stage_start = len(ordered_indices)
        replay_count = 0

        for offset in range(0, len(current), replay_chunk_size):
            chunk = current[offset:offset + replay_chunk_size]
            ordered_indices.extend(chunk)
            if prior_indices and replay_fraction > 0 and chunk:
                replay_size = max(1, int(round(len(chunk) * replay_fraction)))
                replay = [rng.choice(prior_indices) for _ in range(replay_size)]
                ordered_indices.extend(replay)
                replay_count += len(replay)

        replay_total += replay_count
        stage_reports[stage] = {
            "unique_records": len(current),
            "replay_records_inserted_after_stage_chunks": replay_count,
            "ordered_positions_added": len(ordered_indices) - stage_start,
            "domain_counts": dict(sorted(domain_counts[stage].items())),
        }
        prior_indices.extend(current)

    if phase2_record_count and non_phase2_record_count:
        raise RuntimeError(
            "The Phase 2 native operator corpus cannot be mixed with non-Phase-2 training records."
        )
    if phase2_record_count:
        missing_host_stages = {
            host: [stage for stage, count in stages.items() if count == 0]
            for host, stages in host_stage_counts.items()
        }
        missing_host_stages = {
            host: missing for host, missing in missing_host_stages.items() if missing
        }
        if missing_host_stages:
            raise RuntimeError(
                "Phase 2 curriculum lacks one or more stages for a supported host: "
                + json.dumps(missing_host_stages, ensure_ascii=False, sort_keys=True)
            )

    assigned_record_count = sum(len(stage_indices[stage]) for stage in CURRICULUM_STAGE_ORDER)
    if assigned_record_count != unique_row_count:
        raise RuntimeError(
            f"Progressive curriculum assigned {assigned_record_count} of {unique_row_count} records."
        )
    if len(ordered_indices) < unique_row_count:
        raise RuntimeError("Progressive curriculum ordering dropped one or more training records.")

    order_digest = hashlib.sha256()
    for index in ordered_indices:
        order_digest.update(str(index).encode("ascii"))
        order_digest.update(b",")

    manifest = {
        "schedule_version": 1,
        "stage_order": list(CURRICULUM_STAGE_ORDER),
        "phase2_operator_stage_order": list(PHASE2_STAGE_ORDER),
        "phase2_host_stage_record_counts": host_stage_counts,
        "phase2_schedule_reference": str(PHASE2_CURRICULUM_PATH.name),
        "optimizer_step_windows_are_targets_not_guaranteed": True,
        "stages": stage_reports,
        "unique_training_records": len(rows),
        "training_records_sha256": record_fingerprint.hexdigest(),
        "ordered_training_exposures": len(ordered_indices),
        "spaced_replay_exposures": replay_total,
        "replay_fraction_per_chunk": replay_fraction,
        "replay_chunk_size": replay_chunk_size,
        "sampler": "sequential",
        "seed": seed,
        "ordered_index_sha256": order_digest.hexdigest(),
        "method": "Progressive stage blocks with deterministic spaced rehearsal of prior stages",
    }
    return ordered_indices, manifest


def validate_resume_compatibility(
    previous_config: dict[str, Any],
    current_config: dict[str, Any],
) -> None:
    """Require the identical model, data, schedule and optimizer setup on resume."""
    scalar_keys = (
        "base_model",
        "num_train_epochs",
        "max_seq_length",
        "batch_size",
        "gradient_accumulation",
        "learning_rate",
        "lora_rank",
        "precision",
        "seed",
        "train_sampling_strategy",
    )
    differences = [
        key for key in scalar_keys
        if previous_config.get(key) != current_config.get(key)
    ]

    # A resumed run may extend its positive optimizer-step ceiling, but must
    # never reduce it or silently switch between bounded and full-epoch modes.
    previous_max_steps = int(previous_config.get("max_steps", -1))
    current_max_steps = int(current_config.get("max_steps", -1))
    if previous_max_steps != current_max_steps:
        extending_bounded_run = (
            previous_max_steps > 0 and current_max_steps > previous_max_steps
        )
        if not extending_bounded_run:
            differences.append("max_steps")

    previous_schedule = previous_config.get("curriculum_schedule") or {}
    current_schedule = current_config.get("curriculum_schedule") or {}
    schedule_keys = (
        "stage_order",
        "training_records_sha256",
        "ordered_index_sha256",
        "replay_fraction_per_chunk",
        "replay_chunk_size",
        "seed",
    )
    differences.extend(
        "curriculum_schedule." + key
        for key in schedule_keys
        if previous_schedule.get(key) != current_schedule.get(key)
    )

    previous_splits = (previous_config.get("data_integrity") or {}).get("splits") or {}
    current_splits = (current_config.get("data_integrity") or {}).get("splits") or {}
    for split in ("train", "validation", "test"):
        if previous_splits.get(split, {}).get("records_sha256") != current_splits.get(split, {}).get("records_sha256"):
            differences.append("data_integrity.splits." + split + ".records_sha256")

    if differences:
        raise ValueError(
            "Checkpoint resume refused because the run configuration or corpus changed: "
            + ", ".join(sorted(set(differences)))
        )

def conversation_row_for_collator(
    row: dict[str, Any],
    image_loader=None,
) -> dict[str, Any]:
    """Preserve tool schemas and attach real image assets when a message record has them."""
    messages = row.get("messages")
    if not isinstance(messages, list):
        raise ValueError("A conversational training record must contain a messages list.")
    normalized = []
    for message in messages:
        if not isinstance(message, dict) or not isinstance(message.get("role"), str):
            raise ValueError("Each conversational message needs a role.")
        item = dict(message)
        if isinstance(item.get("content"), str):
            item["content"] = [{"type": "text", "text": item["content"]}]
        normalized.append(item)

    image_paths = [str(path) for path in (row.get("images") or [])]
    if image_paths and image_loader is not None:
        user_index = next(
            (index for index, message in enumerate(normalized) if message["role"] == "user"),
            None,
        )
        if user_index is None:
            raise ValueError("A multimodal conversational record must contain a user message.")
        user_message = normalized[user_index]
        content = user_message.get("content")
        if isinstance(content, str):
            content = [{"type": "text", "text": content}]
        if not isinstance(content, list):
            raise ValueError("A multimodal user message must have string or list content.")

        loaded_images = [
            {"type": "image", "image": image_loader(path)}
            for path in image_paths
        ]
        rebuilt = []
        image_index = 0
        placeholder_count = 0
        for part in content:
            if isinstance(part, dict) and part.get("type") == "image":
                placeholder_count += 1
                if image_index >= len(loaded_images):
                    raise ValueError("The message contains more image placeholders than image assets.")
                rebuilt.append(loaded_images[image_index])
                image_index += 1
            else:
                rebuilt.append(part)
        if placeholder_count == 0:
            rebuilt = loaded_images + rebuilt
        elif image_index < len(loaded_images):
            rebuilt = loaded_images[image_index:] + rebuilt
        user_message["content"] = rebuilt

    result = {"messages": normalized}
    template_kwargs = dict(row.get("chat_template_kwargs") or {})
    tools = row.get("tools")
    if tools is not None:
        if not isinstance(tools, list) or not tools:
            raise ValueError("The tools field must be a non-empty function-schema list.")
        template_kwargs["tools"] = tools
    if template_kwargs:
        result["chat_template_kwargs"] = template_kwargs
    return result



def conversation_batch_for_collator(
    conversations: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build a Hugging Face transform batch in the per-example shape Unsloth expects.

    Dataset.set_transform receives and returns batches. Each output row must expose
    its messages as a list of role-bearing message objects. Wrapping the existing
    conversation object inside another messages list creates a nested dictionary
    after Dataset scalar unbatching and makes Unsloth fail before optimizer step 1.
    """
    batch_messages: list[list[dict[str, Any]]] = []
    batch_template_kwargs: list[dict[str, Any]] = []
    for index, conversation in enumerate(conversations):
        if not isinstance(conversation, dict):
            raise ValueError(f"Collator conversation {index} must be an object.")
        messages = conversation.get("messages")
        if not isinstance(messages, list) or not messages:
            raise ValueError(
                f"Collator conversation {index} must contain a non-empty messages list."
            )
        if not isinstance(messages[0], dict) or not messages[0].get("role"):
            raise ValueError(
                f"Collator conversation {index} must start with a role-bearing message."
            )
        template_kwargs = conversation.get("chat_template_kwargs") or {}
        if not isinstance(template_kwargs, dict):
            raise ValueError(
                f"Collator conversation {index} chat_template_kwargs must be an object."
            )
        batch_messages.append(messages)
        batch_template_kwargs.append(dict(template_kwargs))
    return {
        "messages": batch_messages,
        "chat_template_kwargs": batch_template_kwargs,
    }


def validate_multistorey_building_acceptance_gate(path: Path) -> tuple[dict[str, Any], str]:
    """Revalidate every real desktop multi-storey receipt before native Phase 3 training."""
    gate_path = path.resolve()
    if not gate_path.is_file():
        raise ValueError("The four-host multi-storey native-building acceptance gate report does not exist.")
    try:
        gate = json.loads(gate_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read the multi-storey native-building acceptance gate report: {exc}") from exc
    if not isinstance(gate, dict):
        raise ValueError("The multi-storey native-building acceptance gate report must be a JSON object.")

    required_hosts = {"autocad", "revit", "freecad", "bimcraft"}
    host_results = gate.get("hosts")
    if (
        gate.get("schema_version") != "nextai.multistorey-native-acceptance-gate.v1"
        or gate.get("status") != "PASS"
        or gate.get("phase3_training_authorized_by_building_gate") is not True
        or not isinstance(host_results, dict)
        or set(host_results) != required_hosts
    ):
        raise ValueError(
            "Native-execution Phase 3 requires an overall multi-storey building PASS "
            "covering exactly AutoCAD, Revit, FreeCAD and BIMCraft."
        )

    validator_path = Path(__file__).resolve().parents[2] / "scripts" / "validate_nextai_multistorey_building_acceptance.py"
    if not validator_path.is_file():
        raise ValueError("The strict multi-storey native-building receipt validator is missing from this source revision.")
    spec = importlib.util.spec_from_file_location("nextai_multistorey_building_acceptance_gate", validator_path)
    if spec is None or spec.loader is None:
        raise ValueError("Cannot load the strict multi-storey native-building receipt validator.")
    validator_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(validator_module)

    for host in sorted(required_hosts):
        result = host_results.get(host)
        if (
            not isinstance(result, dict)
            or result.get("status") != "PASS"
            or result.get("errors") not in ([], None)
            or not isinstance(result.get("receipt"), str)
            or not result.get("receipt", "").strip()
        ):
            raise ValueError(f"The multi-storey native-building acceptance gate is not a valid PASS for {host}.")
        receipt_path = Path(result["receipt"]).expanduser().resolve()
        if not receipt_path.is_file():
            raise ValueError(f"The accepted multi-storey native-building receipt for {host} no longer exists.")
        try:
            receipt = validator_module.load_json(receipt_path)
            receipt_errors = validator_module.validate_host(host, receipt)
        except Exception as exc:
            raise ValueError(f"Cannot revalidate the {host} multi-storey native-building receipt: {exc}") from exc
        if receipt_errors:
            raise ValueError(
                f"The {host} multi-storey native-building receipt failed fresh verification: "
                + "; ".join(receipt_errors)
            )

    return gate, hashlib.sha256(gate_path.read_bytes()).hexdigest()


def validate_native_connector_acceptance_gate(path: Path) -> tuple[dict[str, Any], str]:
    """Require a machine-readable PASS from the real four-host desktop receipt validator."""
    gate_path = path.resolve()
    if not gate_path.is_file():
        raise ValueError("The four-host native connector acceptance gate report does not exist.")
    try:
        gate = json.loads(gate_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Cannot read the four-host native acceptance gate report: {exc}") from exc
    if not isinstance(gate, dict):
        raise ValueError("The four-host native acceptance gate report must be a JSON object.")

    required_hosts = {"autocad", "revit", "freecad", "bimcraft"}
    host_results = gate.get("hosts")
    if (
        gate.get("schema_version") != "nextai.native-connector-acceptance-gate.v1"
        or gate.get("status") != "PASS"
        or gate.get("phase3_gpu_training_authorized_by_native_gate") is not True
        or not isinstance(host_results, dict)
        or set(host_results) != required_hosts
    ):
        raise ValueError("Phase 3 requires an overall PASS covering exactly AutoCAD, Revit, FreeCAD and BIMCraft.")

    for host in sorted(required_hosts):
        result = host_results.get(host)
        if (
            not isinstance(result, dict)
            or result.get("status") != "PASS"
            or result.get("errors") not in ([], None)
            or not isinstance(result.get("receipt"), str)
            or not result.get("receipt", "").strip()
        ):
            raise ValueError(f"The native desktop acceptance gate is not a valid PASS for {host}.")

    return gate, hashlib.sha256(gate_path.read_bytes()).hexdigest()


def run_phase3_multimodal_smoke_test(trainer: Any, torch_module: Any | None = None) -> dict[str, Any]:
    """Run one real image-conditioned forward/backward batch without an optimizer update."""
    if torch_module is None:
        import torch as torch_module

    model = trainer.model
    if getattr(trainer, "optimizer", None) is not None:
        raise RuntimeError("Phase 3 smoke test must run before Trainer creates an optimizer.")
    starting_global_step = int(getattr(trainer.state, "global_step", 0))
    if starting_global_step != 0:
        raise RuntimeError(
            "The Phase 3 smoke test must run before optimizer step 1; "
            f"Trainer global_step is already {starting_global_step}."
        )

    batch = None
    inputs = None
    loss = None
    model.zero_grad(set_to_none=True)
    try:
        try:
            batch = next(iter(trainer.get_train_dataloader()))
        except StopIteration as exc:
            raise RuntimeError("Phase 3 multimodal smoke test received an empty training dataloader.") from exc

        inputs = trainer._prepare_inputs(batch)
        if not isinstance(inputs, dict) or not isinstance(inputs.get("pixel_values"), torch_module.Tensor):
            raise RuntimeError(
                "Phase 3 smoke test batch did not contain Qwen3.5 pixel_values. "
                "A text-only batch cannot validate the multimodal image-to-native path."
            )
        if inputs["pixel_values"].numel() == 0:
            raise RuntimeError("Phase 3 smoke test received an empty pixel_values tensor.")

        with trainer.compute_loss_context_manager():
            loss = trainer.compute_loss(model, inputs)
        if not isinstance(loss, torch_module.Tensor):
            raise RuntimeError(
                "Phase 3 multimodal smoke test did not return a tensor loss; "
                f"received {type(loss).__name__}."
            )
        if loss.numel() != 1:
            loss = loss.mean()
        if not bool(torch_module.isfinite(loss.detach()).all().item()):
            raise RuntimeError("Phase 3 multimodal smoke test produced a non-finite loss.")

        # Delegate backward to Accelerate so the smoke test uses the same
        # mixed-precision loss-scaling path as Trainer (notably on NVIDIA T4).
        # This backward pass creates no optimizer and performs no parameter update.
        trainer.accelerator.backward(loss)
        trainable_lora = [
            (name, parameter)
            for name, parameter in model.named_parameters()
            if parameter.requires_grad and "lora_" in name.lower()
        ]
        if not trainable_lora:
            raise RuntimeError("Phase 3 smoke test found no trainable LoRA parameters.")

        gradients_present = [
            name for name, parameter in trainable_lora
            if parameter.grad is not None
        ]
        if not gradients_present:
            raise RuntimeError(
                "Phase 3 multimodal smoke test completed backward without any LoRA gradients."
            )

        torch_module.cuda.synchronize()
        final_global_step = int(getattr(trainer.state, "global_step", 0))
        if final_global_step != starting_global_step:
            raise RuntimeError(
                "The Phase 3 smoke test unexpectedly changed Trainer global_step "
                f"from {starting_global_step} to {final_global_step}."
            )
        if getattr(trainer, "optimizer", None) is not None:
            raise RuntimeError("Phase 3 smoke test unexpectedly created an optimizer.")
        return {
            "status": "PASS",
            "mode": "single_image_conditioned_multimodal_forward_backward",
            "optimizer_steps_added": 0,
            "global_step_before": starting_global_step,
            "global_step_after": final_global_step,
            "loss": float(loss.detach().float().cpu().item()),
            "pixel_values_shape": list(inputs["pixel_values"].shape),
            "trainable_lora_parameter_count": len(trainable_lora),
            "lora_parameters_with_gradients": len(gradients_present),
            "optimizer_step_called": False,
            "optimizer_created": False,
        }
    finally:
        # Start the real 6,000-step run with clean gradients and no cached image
        # batch. Trainer step 1 will fetch the record again normally.
        model.zero_grad(set_to_none=True)
        del loss, inputs, batch
        torch_module.cuda.empty_cache()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", required=True, type=Path)
    parser.add_argument("--phase3", action="store_true",
                        help="Run Phase 3 from actual native-execution traces; the four-host desktop gate remains mandatory.")
    parser.add_argument("--phase3-planning", action="store_true",
                        help="Run the existing 6,000-step multi-family drawing-to-native-action-plan supervision path.")
    parser.add_argument("--source-planning-data-dir", type=Path,
                        help="Original multi-family planning_supervision dataset used to prepare the multimodal SFT --data-dir.")
    parser.add_argument("--phase3-architecture-only", action="store_true",
                        help="Run the isolated 6,000-step architecture-only multimodal operator curriculum; excludes MEP, mechanical and structural tasks.")
    parser.add_argument("--source-architecture-data-dir", type=Path,
                        help="Original rights-approved architecture-only four-host dataset; requires its own PASS manifest.")
    parser.add_argument("--phase3-30000-candidate", action="store_true",
                        help="Run the separately validated 30,000-step candidate; requires its own corpus, SFT package and explicit launch approval.")
    parser.add_argument("--source-candidate-data-dir", type=Path,
                        help="Original 15,000-record/3,915-group candidate dataset used to prepare --data-dir.")
    parser.add_argument("--authorize-30k-candidate-training", action="store_true",
                        help="Explicitly authorize this 30k candidate training process after all external launch gates have passed.")
    parser.add_argument("--candidate-throughput-pilot", action="store_true",
                        help="Run only the first 100 optimizer updates to measure the real multimodal T4 throughput; resume that same run to 20,000.")
    parser.add_argument("--phase2-final-receipt", type=Path,
                        help="Verified Phase 2 10,000-step Kaggle receipt required to initialize a new Phase 3 run.")
    parser.add_argument("--native-acceptance-gate", type=Path,
                        help="Four-host real-desktop PASS report from validate_nextai_native_connector_acceptance.py; mandatory for Phase 3 runs.")
    parser.add_argument("--multistorey-building-acceptance-gate", type=Path,
                        help="Strict four-host native multi-storey building PASS report with reopened geometry, real native create/edit/undo, saved projects and application screenshots; mandatory for native-execution Phase 3.")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument(
        "--initial-adapter", type=Path,
        help="Load an existing local LoRA adapter as Phase 2 initialization. This starts a fresh Trainer, optimizer and scheduler; it is not a Trainer resume.",
    )
    parser.add_argument(
        "--confirm-cross-host-mep-allocation", action="store_true",
        help="Explicitly approve the proposed 400-record cross-host MEP remainder in the operator dataset manifest.",
    )
    parser.add_argument("--base-model", default="Qwen/Qwen3.5-0.8B")
    parser.add_argument("--max-steps", type=int, default=-1,
                        help="Set -1 to train for complete epochs; a positive value runs a bounded smoke/debug pass.")
    parser.add_argument("--num-train-epochs", type=float, default=1.0)
    parser.add_argument("--max-seq-length", type=int, default=2048)
    parser.add_argument("--batch-size", type=int, default=1)
    parser.add_argument("--gradient-accumulation", type=int, default=8)
    parser.add_argument("--learning-rate", type=float, default=1.0e-4)
    parser.add_argument("--lora-rank", type=int, default=16)
    parser.add_argument("--seed", type=int, default=3407)
    parser.add_argument("--curriculum-replay-fraction", type=float, default=0.10)
    parser.add_argument("--curriculum-replay-chunk-size", type=int, default=32)
    parser.add_argument("--skip-gguf", action="store_true")
    parser.add_argument(
        "--skip-evaluation",
        action="store_true",
        help="Skip the full held-out validation sweep for a bounded GPU pilot; training loss and optimizer-step evidence are still recorded.",
    )
    parser.add_argument(
        "--resume-from-checkpoint", type=Path,
        help="Resume the same training run from a Trainer checkpoint directory.",
    )
    parser.add_argument("--save-merged-model", action="store_true",
                        help="Save a temporary merged 16-bit checkpoint for vision-projector Q8 export.")
    args = parser.parse_args()
    explicit_multi_family_planning = bool(args.phase3_planning)
    if args.phase3_architecture_only:
        if explicit_multi_family_planning or args.source_planning_data_dir is not None:
            parser.error("--phase3-architecture-only is a separate curriculum; do not combine it with --phase3-planning or --source-planning-data-dir.")
        if args.source_architecture_data_dir is None:
            parser.error("--phase3-architecture-only requires --source-architecture-data-dir.")
        args.phase3_planning = True
        args.source_planning_data_dir = args.source_architecture_data_dir
    elif args.source_architecture_data_dir is not None:
        parser.error("--source-architecture-data-dir is only valid with --phase3-architecture-only.")
    selected_phase3_modes = sum(bool(value) for value in (
        args.phase3, args.phase3_planning, args.phase3_30000_candidate
    ))
    if selected_phase3_modes > 1:
        parser.error("Choose exactly one Phase 3 mode: native execution, 6k planning supervision, or 30k candidate planning supervision.")
    is_phase3_run = bool(args.phase3 or args.phase3_planning or args.phase3_30000_candidate)
    if args.phase3_planning and args.source_planning_data_dir is None:
        parser.error("--phase3-planning requires --source-planning-data-dir.")
    if not args.phase3_planning and args.source_planning_data_dir is not None:
        parser.error("--source-planning-data-dir is only valid with --phase3-planning.")
    if args.phase3_30000_candidate and args.source_candidate_data_dir is None:
        parser.error("--phase3-30000-candidate requires --source-candidate-data-dir.")
    if not args.phase3_30000_candidate and args.source_candidate_data_dir is not None:
        parser.error("--source-candidate-data-dir is only valid with --phase3-30000-candidate.")
    if args.phase3_30000_candidate and not args.authorize_30k_candidate_training:
        parser.error("The 30k candidate is not authorized by dataset readiness; pass --authorize-30k-candidate-training only after every launch gate and explicit approval.")
    if not args.phase3_30000_candidate and args.authorize_30k_candidate_training:
        parser.error("--authorize-30k-candidate-training is only valid with --phase3-30000-candidate.")
    if args.candidate_throughput_pilot and not args.phase3_30000_candidate:
        parser.error("--candidate-throughput-pilot is only valid with --phase3-30000-candidate.")
    if args.phase3_30000_candidate and args.max_steps == PHASE3_30000_CANDIDATE_STEPS and args.skip_evaluation:
        parser.error("The final 30k window must run the complete held-out validation sweep.")
    if args.phase3_30000_candidate and (args.native_acceptance_gate is not None or args.multistorey_building_acceptance_gate is not None):
        parser.error("The 30k planning-supervision candidate must not claim native desktop execution acceptance.")
    if args.phase3_planning and args.native_acceptance_gate is not None:
        parser.error("Planning-supervision training must not claim or require a native desktop acceptance gate.")

    if args.max_steps == 0 or args.max_steps < -1 or args.num_train_epochs <= 0:
        parser.error("max-steps must be -1 or positive, and epochs must be positive")
    if args.batch_size < 1 or args.gradient_accumulation < 1:
        parser.error("batch size and gradient accumulation must be positive")

    phase2_manifest = None
    phase2_manifest_sha256 = None
    phase3_manifest = None
    phase3_manifest_sha256 = None
    selected_phase3_profile = (
        PHASE3_30000_CANDIDATE_PATH if args.phase3_30000_candidate
        else (PHASE3_ARCHITECTURE_PROFILE_PATH if args.phase3_architecture_only else PHASE3_PROFILE_PATH)
    )
    phase3_profile_sha256 = hashlib.sha256(selected_phase3_profile.read_bytes()).hexdigest()
    phase2_final_receipt = None
    phase2_final_receipt_sha256 = None
    phase2_final_steps_completed = None
    phase2_cumulative_steps_completed = None
    phase2_receipt_adapter_fingerprint = None
    candidate_training_validation = None
    candidate_source_manifest_sha256 = None
    candidate_window_name = None
    candidate_resume_checkpoint_validation = None
    candidate_checkpoint_receipts = []
    candidate_final_checkpoint_receipt = None
    candidate_adapter_fingerprint = None
    native_connector_acceptance_gate = None
    native_connector_acceptance_gate_sha256 = None
    multistorey_building_acceptance_gate = None
    multistorey_building_acceptance_gate_sha256 = None
    initial_adapter_fingerprint = None
    resume_previous_config = None
    resume_checkpoint_step = 0

    if args.resume_from_checkpoint is not None:
        resume_checkpoint = args.resume_from_checkpoint.resolve()
        if not resume_checkpoint.is_dir():
            parser.error(f"Resume checkpoint directory does not exist: {resume_checkpoint}")
        trainer_state_path = resume_checkpoint / "trainer_state.json"
        if not trainer_state_path.is_file():
            parser.error("Resume checkpoint is missing trainer_state.json.")
        try:
            resume_state = json.loads(trainer_state_path.read_text(encoding="utf-8"))
            resume_checkpoint_step = int(resume_state.get("global_step", 0))
        except (OSError, ValueError, TypeError, json.JSONDecodeError) as exc:
            parser.error(f"Cannot read the checkpoint Trainer state: {exc}")
        if resume_checkpoint_step < 1 or (
            args.max_steps > 0 and resume_checkpoint_step >= args.max_steps
        ):
            parser.error(
                f"Resume checkpoint step {resume_checkpoint_step} must be positive and below "
                f"the requested max_steps ({args.max_steps}) when max_steps is bounded."
            )
        previous_config_path = args.output_dir.resolve() / "training_config.json"
        if not previous_config_path.is_file():
            parser.error(
                "Safe resume requires the original training_config.json alongside the recovered checkpoint."
            )
        try:
            resume_previous_config = json.loads(previous_config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            parser.error(f"Cannot read the original training_config.json: {exc}")

    is_phase2_resume = bool(
        resume_previous_config
        and resume_previous_config.get("phase") == "operator_phase2"
    )
    is_phase3_resume = bool(
        resume_previous_config
        and resume_previous_config.get("phase") == "operator_phase3"
    )
    is_phase3_planning_resume = bool(
        resume_previous_config
        and resume_previous_config.get("phase") in {
            "operator_phase3_planning", "operator_phase3_architecture_only"
        }
    )
    is_phase3_30000_candidate_resume = bool(
        resume_previous_config
        and resume_previous_config.get("phase") == "operator_phase3_30000_candidate"
    )
    if is_phase3_resume and not args.phase3:
        parser.error("A native-execution Phase 3 checkpoint can only be resumed with --phase3.")
    if is_phase3_planning_resume and not args.phase3_planning:
        parser.error("A 6k planning Phase 3 checkpoint can only be resumed with --phase3-planning.")
    if is_phase3_30000_candidate_resume and not args.phase3_30000_candidate:
        parser.error("A 30k candidate checkpoint can only be resumed with --phase3-30000-candidate.")
    if args.phase3_30000_candidate and args.resume_from_checkpoint is None and is_phase3_30000_candidate_resume:
        parser.error("A 30k candidate resume config requires --resume-from-checkpoint.")
    if args.phase3_30000_candidate:
        try:
            from operator_phase3.phase3_30000_training_gate import validate_candidate_step_window
            candidate_window_name = validate_candidate_step_window(
                args.max_steps,
                resume_checkpoint_step if args.resume_from_checkpoint is not None else None,
                benchmark_pilot=args.candidate_throughput_pilot,
            )
        except (ImportError, ValueError) as exc:
            parser.error(f"30k candidate checkpoint window rejected: {exc}")
    elif is_phase3_30000_candidate_resume:
        parser.error("A 30k candidate checkpoint cannot be resumed with another training mode.")
    if is_phase3_run and args.initial_adapter is None and not (
        is_phase3_resume or is_phase3_planning_resume or is_phase3_30000_candidate_resume
    ):
        parser.error("Phase 3 requires the verified Phase 2 final adapter or a same-run Phase 3 resume checkpoint.")
    if is_phase3_run and args.phase2_final_receipt is None and not (
        is_phase3_resume or is_phase3_planning_resume or is_phase3_30000_candidate_resume
    ):
        parser.error("A new Phase 3 run requires --phase2-final-receipt from the completed 10,000-step Phase 2 run.")
    if args.phase3 and args.native_acceptance_gate is None:
        parser.error("Native-execution Phase 3 requires the four-host native desktop acceptance PASS report.")
    if args.phase3 and args.multistorey_building_acceptance_gate is None:
        parser.error("Native-execution Phase 3 requires the full four-host multi-storey native-building acceptance PASS report.")
    if args.phase3:
        try:
            native_connector_acceptance_gate, native_connector_acceptance_gate_sha256 = (
                validate_native_connector_acceptance_gate(args.native_acceptance_gate)
            )
            multistorey_building_acceptance_gate, multistorey_building_acceptance_gate_sha256 = (
                validate_multistorey_building_acceptance_gate(args.multistorey_building_acceptance_gate)
            )
        except ValueError as exc:
            parser.error(str(exc))
    elif args.native_acceptance_gate is not None:
        parser.error("--native-acceptance-gate is only valid with native-execution --phase3.")
    elif args.multistorey_building_acceptance_gate is not None:
        parser.error("--multistorey-building-acceptance-gate is only valid with native-execution --phase3.")

    if not is_phase3_run and args.phase2_final_receipt is not None:
        parser.error("--phase2-final-receipt is only valid with a Phase 3 training mode.")
    if args.initial_adapter is not None and args.resume_from_checkpoint is not None:
        parser.error("--initial-adapter and --resume-from-checkpoint are mutually exclusive.")

    if is_phase3_run:
        if args.max_seq_length < 4096:
            parser.error("Phase 3 image-to-native operator training requires --max-seq-length of at least 4096.")
        try:
            if args.phase3_30000_candidate:
                from operator_phase3.phase3_30000_training_gate import validate_candidate_training_inputs
                candidate_training_validation = validate_candidate_training_inputs(
                    args.data_dir,
                    args.source_candidate_data_dir,
                )
                manifest_path = args.data_dir / "candidate_sft_manifest.json"
                phase3_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                phase3_manifest_sha256 = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
                candidate_source_manifest_sha256 = candidate_training_validation["source_candidate_manifest_sha256"]
                if is_phase3_30000_candidate_resume:
                    from operator_phase3.phase3_30000_training_gate import verify_candidate_checkpoint_receipt
                    candidate_resume_checkpoint_validation = verify_candidate_checkpoint_receipt(
                        args.resume_from_checkpoint,
                        expected_global_step=resume_checkpoint_step,
                        source_candidate_manifest_sha256=candidate_source_manifest_sha256,
                        candidate_sft_manifest_sha256=phase3_manifest_sha256,
                        candidate_profile_sha256=phase3_profile_sha256,
                    )
            else:
                manifest_path = args.data_dir / "dataset_manifest.json"
                if not manifest_path.is_file():
                    raise FileNotFoundError("Phase 3 requires a validated dataset manifest.")
                phase3_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                phase3_manifest_sha256 = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
                if args.phase3_planning:
                    if args.phase3_architecture_only:
                        from operator_phase3.architecture_operator_dataset import validate_architecture_operator_dataset
                        validate_architecture_operator_dataset(
                            args.source_architecture_data_dir,
                            require_full_training_coverage=True,
                            require_passing_manifest=True,
                        )
                    validate_operator_phase3_planning_manifest(
                        phase3_manifest,
                        data_dir=args.data_dir,
                        source_data_dir=args.source_planning_data_dir,
                        max_steps=args.max_steps,
                        enforce_full_training_coverage=not args.phase3_architecture_only,
                    )
                else:
                    validate_operator_phase3_manifest(
                        phase3_manifest,
                        data_dir=args.data_dir,
                        max_steps=args.max_steps,
                    )
            if is_phase3_resume or is_phase3_planning_resume or is_phase3_30000_candidate_resume:
                previous_phase3_manifest = str(resume_previous_config.get("phase3_dataset_manifest_sha256") or "")
                previous_profile = str(resume_previous_config.get("phase3_profile_sha256") or "")
                if previous_phase3_manifest != phase3_manifest_sha256:
                    raise ValueError("Phase 3 resume dataset fingerprint differs from the original run.")
                if previous_profile != phase3_profile_sha256:
                    raise ValueError("Phase 3 resume training profile differs from the original run.")
                previous_gate_sha256 = str(
                    resume_previous_config.get("native_connector_acceptance_gate_sha256") or ""
                )
                if args.phase3 and previous_gate_sha256 != native_connector_acceptance_gate_sha256:
                    raise ValueError("Phase 3 resume native desktop acceptance gate differs from the original verified run.")
                previous_building_gate_sha256 = str(
                    resume_previous_config.get("multistorey_building_acceptance_gate_sha256") or ""
                )
                if args.phase3 and previous_building_gate_sha256 != multistorey_building_acceptance_gate_sha256:
                    raise ValueError("Phase 3 resume multi-storey building acceptance gate differs from the original verified run.")
                if (args.phase3_planning or args.phase3_30000_candidate) and (previous_gate_sha256 or previous_building_gate_sha256):
                    raise ValueError("Planning-supervision resume must not carry native desktop or multi-storey building acceptance gate claims.")
                if args.phase3_30000_candidate:
                    if resume_previous_config.get("phase3_candidate_source_manifest_sha256") != candidate_source_manifest_sha256:
                        raise ValueError("30k candidate resume source dataset manifest fingerprint differs from the original run.")
                    if resume_previous_config.get("phase3_candidate_training_authorized") is not True:
                        raise ValueError("30k candidate checkpoint is missing its explicit launch-authorization record.")
                    prior_smoke = resume_previous_config.get("phase3_multimodal_smoke_test")
                    if resume_previous_config.get("phase3_multimodal_smoke_test_status") != "PASS" or not isinstance(prior_smoke, dict) or prior_smoke.get("status") != "PASS":
                        raise ValueError("30k candidate resume is missing the original image-conditioned no-optimizer smoke PASS.")
                initial_adapter_fingerprint = resume_previous_config.get("phase2_final_adapter_fingerprint")
                phase2_final_steps_completed = int(resume_previous_config.get("phase2_final_steps_completed", 0))
                phase2_cumulative_steps_completed = int(resume_previous_config.get("phase2_cumulative_steps_completed", 0))
                phase2_final_receipt_sha256 = resume_previous_config.get("phase2_final_receipt_sha256")
                if not isinstance(initial_adapter_fingerprint, dict):
                    raise ValueError("Phase 3 resume is missing its Phase 2 final-adapter fingerprint.")
                if phase2_final_steps_completed != 10000 or phase2_cumulative_steps_completed != 16000:
                    raise ValueError("Phase 3 resume is not pinned to the completed Phase 2 10,000-step final result.")
            else:
                receipt_path = args.phase2_final_receipt.resolve()
                if not receipt_path.is_file():
                    raise FileNotFoundError("The Phase 2 final execution receipt does not exist.")
                phase2_final_receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
                phase2_final_receipt_sha256 = hashlib.sha256(receipt_path.read_bytes()).hexdigest()
                phase2_result = phase2_final_receipt.get("training_result") or {}
                phase2_receipt_adapter_fingerprint = phase2_final_receipt.get("final_adapter_fingerprint")
                if not isinstance(phase2_receipt_adapter_fingerprint, dict) or not all(
                    phase2_receipt_adapter_fingerprint.get(key)
                    for key in ("adapter_config_sha256", "adapter_weights_sha256", "base_model_name_or_path")
                ):
                    raise ValueError("Phase 2 receipt is missing the final adapter SHA-256 fingerprint.")
                phase2_final_steps_completed = int(phase2_final_receipt.get("phase2_steps_completed", 0))
                phase2_cumulative_steps_completed = int(phase2_final_receipt.get("cumulative_steps_completed", 0))
                if (
                    phase2_final_receipt.get("status") != "PASS"
                    or int(phase2_final_receipt.get("phase2_steps_completed", 0)) != 10000
                    or int(phase2_final_receipt.get("cumulative_steps_completed", 0)) != 16000
                    or phase2_result.get("phase") != "operator_phase2"
                    or int(phase2_result.get("global_step", 0)) != 10000
                ):
                    raise ValueError("Phase 3 may start only from a receipt-verified 10,000-step Phase 2 result (16,000 cumulative).")
        except (ValueError, FileNotFoundError) as exc:
            parser.error(str(exc))

    if not is_phase3_run and (args.initial_adapter is not None or is_phase2_resume):
        if args.max_seq_length < 4096:
            parser.error("Phase 2 native floor-plan/building proposals require --max-seq-length of at least 4096.")
        manifest_path = args.data_dir / "dataset_manifest.json"
        if not manifest_path.is_file():
            parser.error("Phase 2 requires a validated dataset_manifest.json from phase2_dataset.py.")
        phase2_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        phase2_manifest_sha256 = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
        try:
            validate_operator_phase2_manifest(
                phase2_manifest,
                max_steps=args.max_steps,
                cross_host_mep_approved=args.confirm_cross_host_mep_allocation,
            )
            if is_phase2_resume:
                resume_provenance = phase2_resume_provenance(
                    resume_previous_config,
                    current_phase2_manifest_sha256=phase2_manifest_sha256,
                )
                if resume_provenance is None:
                    raise ValueError("The recovered checkpoint is not a verified Phase 2 run.")
                initial_adapter_fingerprint = resume_provenance["initial_adapter_fingerprint"]
        except ValueError as exc:
            parser.error(str(exc))
        if args.confirm_cross_host_mep_allocation:
            parser.error("The additional 400 cross-host MEP records were not approved; do not pass this flag.")

    if args.initial_adapter is not None:
        adapter_dir = args.initial_adapter.resolve()
        adapter_config_path = adapter_dir / "adapter_config.json"
        adapter_files = [
            adapter_dir / "adapter_model.safetensors",
            adapter_dir / "adapter_model.bin",
        ]
        adapter_weights = next((item for item in adapter_files if item.is_file()), None)
        if not adapter_config_path.is_file() or adapter_weights is None:
            parser.error(
                "--initial-adapter must be a local adapter directory containing adapter_config.json "
                "and adapter_model.safetensors or adapter_model.bin."
            )
        adapter_config = json.loads(adapter_config_path.read_text(encoding="utf-8"))
        adapter_base = str(adapter_config.get("base_model_name_or_path") or "").strip()
        if adapter_base != args.base_model:
            parser.error(
                f"Initial adapter base model {adapter_base!r} does not match --base-model {args.base_model!r}."
            )
        initial_adapter_fingerprint = {
            "adapter_config_sha256": hashlib.sha256(adapter_config_path.read_bytes()).hexdigest(),
            "adapter_weights_sha256": hashlib.sha256(adapter_weights.read_bytes()).hexdigest(),
            "adapter_weights_file": adapter_weights.name,
            "base_model_name_or_path": adapter_base,
        }
        if is_phase3_run:
            if not isinstance(phase2_receipt_adapter_fingerprint, dict):
                parser.error("The completed Phase 2 receipt did not provide its final adapter fingerprint.")
            actual_fingerprint = {
                "adapter_config_sha256": initial_adapter_fingerprint["adapter_config_sha256"],
                "adapter_weights_sha256": initial_adapter_fingerprint["adapter_weights_sha256"],
                "base_model_name_or_path": adapter_base,
            }
            expected_fingerprint = {
                key: phase2_receipt_adapter_fingerprint.get(key)
                for key in ("adapter_config_sha256", "adapter_weights_sha256", "base_model_name_or_path")
            }
            if actual_fingerprint != expected_fingerprint:
                parser.error("The supplied Phase 2 adapter does not match the final adapter SHA-256 recorded in the Phase 2 Kaggle receipt.")

    train_rows = IndexedJSONL(args.data_dir / "train.jsonl")
    validation_rows = IndexedJSONL(args.data_dir / "validation.jsonl")
    test_path = args.data_dir / "test.jsonl"
    test_rows = IndexedJSONL(test_path) if test_path.is_file() else []
    if not train_rows or not validation_rows:
        raise RuntimeError("Training and validation JSONL must both be non-empty.")
    integrity = validate_training_splits(train_rows, validation_rows, test_rows)
    print("NEXTAI DATA INTEGRITY PASS: " + json.dumps(integrity, ensure_ascii=False))
    training_indices, curriculum_manifest = build_progressive_curriculum_order(
        train_rows,
        seed=args.seed,
        replay_fraction=args.curriculum_replay_fraction,
        replay_chunk_size=args.curriculum_replay_chunk_size,
    )
    print("NEXTAI PROGRESSIVE CURRICULUM: " + json.dumps(curriculum_manifest, ensure_ascii=False))

    # Fail before downloading the model if no CUDA device is available.
    import torch
    if not torch.cuda.is_available():
        raise RuntimeError(
            "CUDA GPU not available. Qwen3.5 LoRA must run in an authorised GPU "
            "environment; no CPU fallback or QLoRA substitution is attempted."
        )

    from PIL import Image
    from unsloth import FastVisionModel
    from unsloth.trainer import UnslothVisionDataCollator
    from trl import SFTConfig, SFTTrainer
    from datasets import Dataset

    def resolve_image_path(path: str | Path) -> Path:
        candidate = Path(path)
        return candidate if candidate.is_absolute() else args.data_dir / candidate

    class ConversationDataset:
        """Hugging Face Arrow Dataset with lazy conversation/image materialization.

        TRL's SFTTrainer validates the dataset type and rejects a plain PyTorch
        Dataset. Keep only compact row indices in Arrow storage; decode JSONL
        records and load image files on demand during collation.
        """
        def __new__(cls, rows, indices=None):
            selected_indices = (
                list(indices) if indices is not None else list(range(len(rows)))
            )
            dataset = Dataset.from_dict({"row_index": selected_indices})

            def materialize(batch):
                conversations = []
                for row_index in batch["row_index"]:
                    row = rows[int(row_index)]
                    if isinstance(row.get("messages"), list):
                        def load_image(path):
                            with Image.open(resolve_image_path(path)) as image:
                                return image.convert("RGB").copy()
                        conversation = conversation_row_for_collator(
                            row,
                            image_loader=load_image if row.get("images") else None,
                        )
                    else:
                        content = []
                        for image_path in row.get("images") or []:
                            with Image.open(resolve_image_path(image_path)) as image:
                                content.append({
                                    "type": "image",
                                    "image": image.convert("RGB").copy(),
                                })
                        prompt = str(row.get("prompt") or "")
                        completion = str(row.get("completion") or "")
                        if content:
                            content.append({"type": "text", "text": prompt})
                            user_content = content
                        else:
                            user_content = prompt
                        messages = []
                        system = str(row.get("system") or "")
                        if system:
                            messages.append({"role": "system", "content": system})
                        messages.extend([
                            {"role": "user", "content": user_content},
                            {
                                "role": "assistant",
                                "content": [{"type": "text", "text": completion}],
                            },
                        ])
                        conversation = {"messages": messages}
                    conversations.append(conversation)
                return conversation_batch_for_collator(conversations)

            dataset.set_transform(materialize)
            return dataset


    if args.initial_adapter is not None:
        # Unsloth detects adapter_config.json and loads the saved base + LoRA
        # weights as a trainable model. Do not call get_peft_model here: that
        # would stack a second adapter and no longer continue Phase 1 weights.
        model, tokenizer = FastVisionModel.from_pretrained(
            model_name=str(args.initial_adapter.resolve()),
            max_seq_length=args.max_seq_length,
            load_in_4bit=False,
            use_gradient_checkpointing="unsloth",
        )
        trainable_lora = [
            name for name, parameter in model.named_parameters()
            if parameter.requires_grad and "lora_" in name.lower()
        ]
        if not trainable_lora:
            raise RuntimeError(
                "The Phase 1 adapter loaded without trainable LoRA parameters. "
                "Refusing to start a fresh Phase 2 run."
            )
    elif args.resume_from_checkpoint is not None:
        # Load the exact adapter architecture/weights saved at the interrupted
        # Phase 2 step. Trainer.train(resume_from_checkpoint=...) below then
        # restores that same run's optimizer, scheduler, RNG and Trainer state.
        model, tokenizer = FastVisionModel.from_pretrained(
            model_name=str(args.resume_from_checkpoint.resolve()),
            max_seq_length=args.max_seq_length,
            load_in_4bit=False,
            use_gradient_checkpointing="unsloth",
        )
        trainable_lora = [
            name for name, parameter in model.named_parameters()
            if parameter.requires_grad and "lora_" in name.lower()
        ]
        if not trainable_lora:
            raise RuntimeError(
                "The saved Trainer checkpoint did not load trainable LoRA parameters. "
                "Refusing to resume with a randomly initialized adapter."
            )
    else:
        model, tokenizer = FastVisionModel.from_pretrained(
            model_name=args.base_model,
            max_seq_length=args.max_seq_length,
            load_in_4bit=False,
            use_gradient_checkpointing="unsloth",
        )
        model = FastVisionModel.get_peft_model(
            model,
            # CAD is visual as well as parametric. Adapt the vision pathway with
            # LoRA too, while preserving the frozen base weights and compact export.
            finetune_vision_layers=True,
            finetune_language_layers=True,
            finetune_attention_modules=True,
            finetune_mlp_modules=True,
            r=args.lora_rank,
            lora_alpha=args.lora_rank,
            lora_dropout=0,
            bias="none",
            random_state=args.seed,
            use_rslora=False,
        )
    FastVisionModel.for_training(model)

    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=True)
    gpu_capability = torch.cuda.get_device_capability(0)
    # T4 is compute capability 7.5: it supports FP16, but not native BF16.
    # is_bf16_supported() may report emulation on some PyTorch builds, so gate
    # BF16 on native hardware capability instead of that broad helper alone.
    use_bf16 = gpu_capability[0] >= 8 and bool(torch.cuda.is_bf16_supported())
    use_fp16 = not use_bf16
    if gpu_capability[0] < 7:
        raise RuntimeError(f"Unsupported CUDA capability for this training profile: {gpu_capability}")
    starting_global_step = 0
    if args.resume_from_checkpoint is not None:
        state_path = args.resume_from_checkpoint / "trainer_state.json"
        if state_path.is_file():
            state_data = json.loads(state_path.read_text(encoding="utf-8"))
            starting_global_step = int(state_data.get("global_step", 0))
    is_phase2_run = (not is_phase3_run) and (args.initial_adapter is not None or is_phase2_resume)
    phase3_phase_name = (
        "operator_phase3_30000_candidate" if args.phase3_30000_candidate
        else ("operator_phase3_architecture_only" if args.phase3_architecture_only
              else ("operator_phase3_planning" if args.phase3_planning else "operator_phase3"))
    )
    phase3_training_mode_name = (
        "candidate_30000_planning_supervision" if args.phase3_30000_candidate
        else ("architecture_only_planning_supervision" if args.phase3_architecture_only
              else ("planning_supervision" if args.phase3_planning else ("native_execution_trace" if args.phase3 else None)))
    )
    phase3_resume = is_phase3_resume or is_phase3_planning_resume or is_phase3_30000_candidate_resume
    candidate_resume_smoke = (
        resume_previous_config.get("phase3_multimodal_smoke_test")
        if is_phase3_30000_candidate_resume else None
    )
    run_config = {
        "base_model": args.base_model,
        "phase": phase3_phase_name if is_phase3_run else ("operator_phase2" if is_phase2_run else "base_or_legacy_training"),
        "phase3_training_mode": phase3_training_mode_name,
        "phase3_optimizer_steps_target": (
            PHASE3_30000_CANDIDATE_STEPS if args.phase3_30000_candidate
            else (PHASE3_OPERATOR_STEPS if is_phase3_run else None)
        ),
        "phase3_dataset_manifest_sha256": phase3_manifest_sha256 if is_phase3_run else None,
        "phase3_profile_sha256": phase3_profile_sha256 if is_phase3_run else None,
        "phase3_candidate_source_manifest_sha256": candidate_source_manifest_sha256 if args.phase3_30000_candidate else None,
        "phase3_candidate_sft_manifest_sha256": phase3_manifest_sha256 if args.phase3_30000_candidate else None,
        "phase3_candidate_training_authorized": True if args.phase3_30000_candidate else None,
        "phase3_candidate_window": candidate_window_name if args.phase3_30000_candidate else None,
        "phase3_candidate_window_target_global_step": args.max_steps if args.phase3_30000_candidate else None,
        "phase3_candidate_total_optimizer_steps_target": PHASE3_30000_CANDIDATE_STEPS if args.phase3_30000_candidate else None,
        "phase3_candidate_cumulative_optimizer_steps_target": (
            (phase2_cumulative_steps_completed or 0) + args.max_steps
            if args.phase3_30000_candidate else None
        ),
        "phase3_candidate_final_cumulative_step_target": PHASE3_30000_CUMULATIVE_TARGET if args.phase3_30000_candidate else None,
        "native_connector_acceptance_gate_sha256": native_connector_acceptance_gate_sha256 if args.phase3 else None,
        "multistorey_building_acceptance_gate_sha256": (
            multistorey_building_acceptance_gate_sha256 if args.phase3 else None
        ),
        "multistorey_building_acceptance_gate_schema_version": (
            multistorey_building_acceptance_gate.get("schema_version")
            if args.phase3 and multistorey_building_acceptance_gate else None
        ),
        "native_connector_acceptance_gate_schema_version": (
            native_connector_acceptance_gate.get("schema_version")
            if args.phase3 and native_connector_acceptance_gate else None
        ),
        "phase3_source_planning_manifest_sha256": (
            phase3_manifest.get("source_dataset_manifest_sha256") if args.phase3_planning else None
        ),
        "phase3_candidate_resume_checkpoint_receipt": candidate_resume_checkpoint_validation,
        "phase3_candidate_checkpoint_receipts": candidate_checkpoint_receipts if args.phase3_30000_candidate else None,
        "phase3_candidate_final_checkpoint_receipt": candidate_final_checkpoint_receipt,
        "phase3_candidate_final_adapter_fingerprint": candidate_adapter_fingerprint,
        "phase3_native_execution_evidence_claimed": False if (args.phase3_planning or args.phase3_30000_candidate) else None,
        "phase3_multimodal_smoke_test_status": (
            "PASS" if is_phase3_30000_candidate_resume else ("PENDING" if is_phase3_run else None)
        ),
        "phase3_multimodal_smoke_test": candidate_resume_smoke,
        "phase3_multimodal_smoke_test_carried_forward": True if is_phase3_30000_candidate_resume else False,
        "phase3_multimodal_smoke_test_optimizer_steps_added": 0 if is_phase3_run else None,
        "phase2_final_adapter_fingerprint": initial_adapter_fingerprint if is_phase3_run else None,
        "phase2_final_receipt_sha256": phase2_final_receipt_sha256 if is_phase3_run else None,
        "phase2_final_steps_completed": phase2_final_steps_completed if is_phase3_run else None,
        "phase2_cumulative_steps_completed": phase2_cumulative_steps_completed if is_phase3_run else None,
        "phase1_optimizer_steps": 6000 if (is_phase2_run or is_phase3_run) else None,
        "phase2_optimizer_steps_target": (
            args.max_steps if is_phase2_run else (phase2_final_steps_completed if is_phase3_run else None)
        ),
        "phase2_final_steps_completed": phase2_final_steps_completed if is_phase3_run else None,
        "phase2_cumulative_steps_completed": phase2_cumulative_steps_completed if is_phase3_run else None,
        "cumulative_optimizer_step_target": (
            6000 + args.max_steps if is_phase2_run
            else ((phase2_cumulative_steps_completed or 0) + args.max_steps if is_phase3_run else None)
        ),
        "phase3_optimizer_state_restored": phase3_resume if is_phase3_run else None,
        "phase3_optimizer_initialized_fresh": (not phase3_resume) if is_phase3_run else None,
        "initial_adapter_fingerprint": initial_adapter_fingerprint,
        "phase2_dataset_manifest_sha256": phase2_manifest_sha256 if is_phase2_run else None,
        "optimizer_state_restored": False if is_phase2_run else None,
        "phase2_resume_optimizer_state_restored": is_phase2_resume,
        "method": "LoRA supervised fine-tuning with Unsloth-managed precision",
        "max_steps": args.max_steps,
        "global_step_at_start": starting_global_step,
        "num_train_epochs": args.num_train_epochs,
        "max_seq_length": args.max_seq_length,
        "resume_from_checkpoint": str(args.resume_from_checkpoint) if args.resume_from_checkpoint else None,
        "batch_size": args.batch_size,
        "gradient_accumulation": args.gradient_accumulation,
        "effective_batch_size": args.batch_size * args.gradient_accumulation,
        "learning_rate": args.learning_rate,
        "lora_rank": args.lora_rank,
        "precision": "bf16" if use_bf16 else "fp16",
        "gpu_compute_capability": list(gpu_capability),
        "bf16_enabled": use_bf16,
        "fp16_enabled": use_fp16,
        "seed": args.seed,
        "curriculum_schedule": curriculum_manifest,
        "unique_training_records": len(train_rows),
        "ordered_training_exposures": len(training_indices),
        "spaced_replay_exposures": curriculum_manifest["spaced_replay_exposures"],
        "train_sampling_strategy": "sequential",
        "data_integrity": integrity,
        "data_loading_strategy": "Indexed JSONL byte offsets with on-demand record parsing",
        "training_record_count": len(train_rows),
        "validation_record_count": len(validation_rows),
        "held_out_test_record_count": len(test_rows),
        "test_set_used_for_training": False,
    }
    if args.resume_from_checkpoint is not None:
        previous_config_path = output / "training_config.json"
        if not previous_config_path.is_file():
            raise FileNotFoundError(
                "Cannot safely resume without the original training_config.json in the run output directory."
            )
        previous_config = json.loads(previous_config_path.read_text(encoding="utf-8"))
        validate_resume_compatibility(previous_config, run_config)

    (output / "curriculum_schedule.json").write_text(
        json.dumps(curriculum_manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (output / "training_config.json").write_text(
        json.dumps(run_config, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    config = SFTConfig(
        output_dir=str(output / "checkpoints"),
        max_length=args.max_seq_length,
        max_steps=args.max_steps,
        num_train_epochs=args.num_train_epochs,
        bf16=use_bf16,
        # Use native BF16 on Ampere+ and FP16 on T4/Turing and earlier
        # supported CUDA devices. Never rely on BF16 emulation for T4.
        fp16=use_fp16,
        per_device_train_batch_size=args.batch_size,
        gradient_accumulation_steps=args.gradient_accumulation,
        learning_rate=args.learning_rate,
        warmup_steps=20,
        logging_steps=10,
        save_strategy="steps",
        save_steps=100,
        save_total_limit=2,
        optim="adamw_8bit",
        weight_decay=0.01,
        lr_scheduler_type="cosine",
        seed=args.seed,
        train_sampling_strategy="sequential",
        shuffle_dataset=False,
        report_to="none",
        remove_unused_columns=False,
        dataset_text_field="",
        dataset_kwargs={"skip_prepare_dataset": True},
    )
    trainer = SFTTrainer(
        model=model,
        tokenizer=tokenizer,
        data_collator=UnslothVisionDataCollator(model, tokenizer),
        train_dataset=ConversationDataset(train_rows, indices=training_indices),
        eval_dataset=ConversationDataset(validation_rows),
        args=config,
    )
    if args.phase3_30000_candidate:
        from transformers.trainer_callback import TrainerCallback
        from operator_phase3.phase3_30000_training_gate import write_candidate_checkpoint_receipt

        class CandidateCheckpointReceiptCallback(TrainerCallback):
            def on_save(self, callback_args, state, control, **kwargs):
                checkpoint_dir = Path(callback_args.output_dir) / f"checkpoint-{int(state.global_step)}"
                receipt = write_candidate_checkpoint_receipt(
                    checkpoint_dir,
                    source_candidate_manifest_sha256=candidate_source_manifest_sha256,
                    candidate_sft_manifest_sha256=phase3_manifest_sha256,
                    candidate_profile_sha256=phase3_profile_sha256,
                )
                record = {
                    "global_step": int(receipt["global_step"]),
                    "checkpoint_tree_sha256": receipt["checkpoint_tree_sha256"],
                    "receipt_sha256": hashlib.sha256(
                        (checkpoint_dir / "nextai_candidate_checkpoint_receipt.json").read_bytes()
                    ).hexdigest(),
                }
                candidate_checkpoint_receipts.append(record)
                print("NEXTAI_30K_CHECKPOINT_RECEIPT=PASS " + json.dumps(record, ensure_ascii=False))
                return control

        trainer.add_callback(CandidateCheckpointReceiptCallback())
    phase3_multimodal_smoke_test = None
    if is_phase3_run:
        if is_phase3_30000_candidate_resume:
            # The original 20k-window image-conditioned smoke was already run
            # before optimizer step 1. Carry that receipt forward; never try to
            # reset a resumed Trainer or claim a second no-optimizer smoke PASS.
            phase3_multimodal_smoke_test = candidate_resume_smoke
            run_config["phase3_multimodal_smoke_test_status"] = "PASS"
            run_config["phase3_multimodal_smoke_test_carried_forward"] = True
        else:
            # Use the actual Phase 3 image/tool dataset and multimodal collator.
            # This performs forward/backward only: no optimizer is created or stepped.
            phase3_multimodal_smoke_test = run_phase3_multimodal_smoke_test(trainer, torch)
            run_config["phase3_multimodal_smoke_test_status"] = "PASS"
            run_config["phase3_multimodal_smoke_test"] = phase3_multimodal_smoke_test
        (output / "training_config.json").write_text(
            json.dumps(run_config, indent=2, ensure_ascii=False) + "\\n",
            encoding="utf-8",
        )
        print(
            "PHASE3_MULTIMODAL_SMOKE_TEST=PASS "
            + json.dumps(phase3_multimodal_smoke_test, ensure_ascii=False)
        )

    if args.resume_from_checkpoint is not None and not args.resume_from_checkpoint.is_dir():
        raise FileNotFoundError(
            f"Resume checkpoint directory does not exist: {args.resume_from_checkpoint}"
        )
    train_metrics = trainer.train(
        resume_from_checkpoint=(
            str(args.resume_from_checkpoint) if args.resume_from_checkpoint else None
        )
    )
    if args.phase3_30000_candidate:
        from operator_phase3.phase3_30000_training_gate import (
            write_candidate_checkpoint_receipt,
            verify_candidate_checkpoint_receipt,
        )
        if int(trainer.state.global_step) != int(args.max_steps):
            raise RuntimeError(
                "30k candidate run stopped before its exact absolute global-step target: "
                f"{trainer.state.global_step} != {args.max_steps}"
            )
        final_checkpoint_dir = output / "checkpoints" / f"checkpoint-{int(trainer.state.global_step)}"
        receipt_path = final_checkpoint_dir / "nextai_candidate_checkpoint_receipt.json"
        if not receipt_path.is_file():
            write_candidate_checkpoint_receipt(
                final_checkpoint_dir,
                source_candidate_manifest_sha256=candidate_source_manifest_sha256,
                candidate_sft_manifest_sha256=phase3_manifest_sha256,
                candidate_profile_sha256=phase3_profile_sha256,
            )
        candidate_final_checkpoint_receipt = verify_candidate_checkpoint_receipt(
            final_checkpoint_dir,
            expected_global_step=int(trainer.state.global_step),
            source_candidate_manifest_sha256=candidate_source_manifest_sha256,
            candidate_sft_manifest_sha256=phase3_manifest_sha256,
            candidate_profile_sha256=phase3_profile_sha256,
        )
        candidate_final_checkpoint_receipt["receipt_sha256"] = hashlib.sha256(
            receipt_path.read_bytes()
        ).hexdigest()
        candidate_final_checkpoint_receipt["receipt_path"] = str(receipt_path)
        print("NEXTAI_30K_FINAL_CHECKPOINT_RECEIPT=PASS " + json.dumps(candidate_final_checkpoint_receipt, ensure_ascii=False))
    eval_metrics = (
        {
            "status": "SKIPPED_FOR_BOUNDED_PILOT",
            "evaluated_records": 0,
            "reason": "Full-corpus validation is deferred so the bounded GPU pilot can complete within the free runtime window.",
        }
        if args.skip_evaluation
        else trainer.evaluate()
    )

    # Domain-level generative evaluation runs once after training, in the
    # orchestration stage. Do not run a second full validation pass for every
    # domain from inside the trainer.
    validation_by_domain = {
        "status": "PENDING_POST_TRAINING_EVALUATION",
        "domains": integrity["splits"]["validation"]["domains"],
    }
    # Do not inspect held-out test outputs during fine-tuning. The independent
    # base-versus-candidate test comparison is run only after the candidate is
    # fully trained, using the separate post-training evaluation orchestrator.
    test_by_domain = {
        "status": "PENDING_POST_TRAINING",
        "records": len(test_rows),
        "evaluated_during_training": False,
    }

    adapter_dir = output / "adapter"
    model.save_pretrained(str(adapter_dir))
    tokenizer.save_pretrained(str(adapter_dir))

    merged_dir = None
    if args.save_merged_model:
        merged_dir = output / "merged_16bit"
        model.save_pretrained_merged(
            str(merged_dir), tokenizer, save_method="merged_16bit"
        )

    candidate_adapter_fingerprint = None
    if args.phase3_30000_candidate:
        candidate_adapter_weights = next((
            item for item in (adapter_dir / "adapter_model.safetensors", adapter_dir / "adapter_model.bin")
            if item.is_file()
        ), None)
        if candidate_adapter_weights is None:
            raise RuntimeError("30k candidate final adapter weights were not saved; refusing a PASS result.")
        candidate_adapter_fingerprint = {
            "adapter_config_sha256": hashlib.sha256((adapter_dir / "adapter_config.json").read_bytes()).hexdigest(),
            "adapter_weights_sha256": hashlib.sha256(candidate_adapter_weights.read_bytes()).hexdigest(),
            "adapter_weights_file": candidate_adapter_weights.name,
            "base_model_name_or_path": args.base_model,
        }

    if args.phase3_30000_candidate:
        run_config["phase3_candidate_resume_checkpoint_receipt"] = candidate_resume_checkpoint_validation
        run_config["phase3_candidate_checkpoint_receipts"] = candidate_checkpoint_receipts
        run_config["phase3_candidate_final_checkpoint_receipt"] = candidate_final_checkpoint_receipt
        run_config["phase3_candidate_final_adapter_fingerprint"] = candidate_adapter_fingerprint
        (output / "training_config.json").write_text(
            json.dumps(run_config, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    result = {
        "base_model": args.base_model,
        "phase": phase3_phase_name if is_phase3_run else ("operator_phase2" if is_phase2_run else "base_or_legacy_training"),
        "phase3_training_mode": phase3_training_mode_name,
        "phase3_optimizer_steps_completed": int(trainer.state.global_step) if is_phase3_run else None,
        "phase3_optimizer_steps_target": (
            PHASE3_30000_CANDIDATE_STEPS if args.phase3_30000_candidate
            else (PHASE3_OPERATOR_STEPS if is_phase3_run else None)
        ),
        "phase3_dataset_manifest_sha256": phase3_manifest_sha256 if is_phase3_run else None,
        "phase3_profile_sha256": phase3_profile_sha256 if is_phase3_run else None,
        "phase3_source_planning_manifest_sha256": (
            phase3_manifest.get("source_dataset_manifest_sha256") if args.phase3_planning else None
        ),
        "phase3_candidate_source_manifest_sha256": candidate_source_manifest_sha256 if args.phase3_30000_candidate else None,
        "phase3_candidate_sft_manifest_sha256": phase3_manifest_sha256 if args.phase3_30000_candidate else None,
        "phase3_candidate_training_authorized": True if args.phase3_30000_candidate else None,
        "phase3_candidate_window": candidate_window_name if args.phase3_30000_candidate else None,
        "phase3_candidate_optimizer_steps_completed": int(trainer.state.global_step) if args.phase3_30000_candidate else None,
        "phase3_candidate_optimizer_steps_target": PHASE3_30000_CANDIDATE_STEPS if args.phase3_30000_candidate else None,
        "phase3_candidate_cumulative_optimizer_steps_completed": (
            int(phase2_cumulative_steps_completed or 0) + int(trainer.state.global_step)
            if args.phase3_30000_candidate else None
        ),
        "phase3_candidate_final_cumulative_step_target": PHASE3_30000_CUMULATIVE_TARGET if args.phase3_30000_candidate else None,
        "phase3_native_execution_evidence_claimed": False if (args.phase3_planning or args.phase3_30000_candidate) else None,
        "native_connector_acceptance_gate_sha256": native_connector_acceptance_gate_sha256 if args.phase3 else None,
        "native_connector_acceptance_gate_schema_version": (
            native_connector_acceptance_gate.get("schema_version")
            if args.phase3 and native_connector_acceptance_gate else None
        ),
        "multistorey_building_acceptance_gate_sha256": (
            multistorey_building_acceptance_gate_sha256 if args.phase3 else None
        ),
        "multistorey_building_acceptance_gate_schema_version": (
            multistorey_building_acceptance_gate.get("schema_version")
            if args.phase3 and multistorey_building_acceptance_gate else None
        ),
        "phase3_multimodal_smoke_test": phase3_multimodal_smoke_test,
        "phase3_multimodal_smoke_test_status": (
            phase3_multimodal_smoke_test.get("status")
            if phase3_multimodal_smoke_test else None
        ),
        "phase3_multimodal_smoke_test_carried_forward": (
            True if (args.phase3_30000_candidate and is_phase3_30000_candidate_resume) else False
        ),
        "phase2_final_adapter_fingerprint": initial_adapter_fingerprint if is_phase3_run else None,
        "phase2_final_receipt_sha256": phase2_final_receipt_sha256 if is_phase3_run else None,
        "phase2_final_steps_completed": phase2_final_steps_completed if is_phase3_run else None,
        "phase2_cumulative_steps_completed": phase2_cumulative_steps_completed if is_phase3_run else None,
        "phase1_optimizer_steps": 6000 if (is_phase2_run or is_phase3_run) else None,
        "phase2_optimizer_steps_completed": (
            int(trainer.state.global_step) if is_phase2_run
            else (phase2_final_steps_completed if is_phase3_run else None)
        ),
        "cumulative_optimizer_steps_completed": (
            6000 + int(trainer.state.global_step) if is_phase2_run
            else (
                int(phase2_cumulative_steps_completed or 0) + int(trainer.state.global_step)
                if is_phase3_run else int(trainer.state.global_step)
            )
        ),
        "optimizer_state_restored": False if is_phase2_run else None,
        "phase2_resume_optimizer_state_restored": is_phase2_resume,
        "initial_adapter_fingerprint": initial_adapter_fingerprint,
        "phase2_dataset_manifest": str(args.data_dir / "dataset_manifest.json") if is_phase2_run else None,
        "phase3_dataset_manifest": (
            str(args.data_dir / ("candidate_sft_manifest.json" if args.phase3_30000_candidate else "dataset_manifest.json"))
            if is_phase3_run else None
        ),
        "phase3_candidate_source_manifest": (
            str(args.source_candidate_data_dir / "candidate_dataset_manifest.json")
            if args.phase3_30000_candidate else None
        ),
        "global_step": int(trainer.state.global_step),
        "optimizer_steps_completed": int(trainer.state.global_step),
        "method": "LoRA SFT with Unsloth-managed precision",
        "vision_encoder_weights_frozen": False,
        "vision_encoder_lora_adapted": True,
        "language_layers_trainable": True,
        "train_records": len(train_rows),
        "training_exposures": len(training_indices),
        "spaced_replay_exposures": curriculum_manifest["spaced_replay_exposures"],
        "curriculum_schedule": str(output / "curriculum_schedule.json"),
        "validation_records": len(validation_rows),
        "held_out_test_records": len(test_rows),
        "data_integrity": integrity,
        "training_config": str(output / "training_config.json"),
        "max_steps": args.max_steps,
        "num_train_epochs": args.num_train_epochs,
        "precision": "bf16" if use_bf16 else "fp16",
        "gpu_compute_capability": list(gpu_capability),
        "bf16_enabled": use_bf16,
        "fp16_enabled": use_fp16,
        "max_seq_length": args.max_seq_length,
        "lora_rank": args.lora_rank,
        "training_metrics": train_metrics.metrics,
        "evaluation_metrics": eval_metrics,
        "validation_metrics_by_domain": validation_by_domain,
        "held_out_test_metrics_by_domain": test_by_domain,
        "test_set_used_for_training": False,
        "adapter": str(adapter_dir),
        "merged_16bit_checkpoint": str(merged_dir) if merged_dir else None,
        "gguf_export": "pending",
        "native_engine_benchmark": "pending",
        "package_size_validation": "pending",
    }
    (output / "training_result.json").write_text(
        json.dumps(result, indent=2, default=str) + "\n", encoding="utf-8"
    )
    if not args.skip_gguf:
        gguf_dir = output / "gguf_q4_k_m"
        model.save_pretrained_gguf(
            str(gguf_dir), tokenizer, quantization_method="q4_k_m"
        )
        result["gguf_export"] = str(gguf_dir)
        gguf_files = []
        for file_path in sorted(gguf_dir.rglob("*.gguf")):
            digest = hashlib.sha256()
            with file_path.open("rb") as handle:
                for block in iter(lambda: handle.read(1024 * 1024), b""):
                    digest.update(block)
            gguf_files.append({
                "file": str(file_path.relative_to(gguf_dir)),
                "size_bytes": file_path.stat().st_size,
                "sha256": digest.hexdigest(),
            })
        result["gguf_files"] = gguf_files
        result["gguf_total_bytes"] = sum(item["size_bytes"] for item in gguf_files)
        (output / "training_result.json").write_text(
            json.dumps(result, indent=2, default=str) + "\n", encoding="utf-8"
        )
    print(json.dumps(result, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
