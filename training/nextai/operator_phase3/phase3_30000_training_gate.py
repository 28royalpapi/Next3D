#!/usr/bin/env python3
"""Fail-closed dataset and checkpoint-window gates for the separate 30k candidate."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Any


HERE = Path(__file__).resolve().parent
NEXTAI_DIR = str(HERE.parent)
if NEXTAI_DIR not in sys.path:
    sys.path.insert(0, NEXTAI_DIR)
CANDIDATE_PATH = HERE / "phase3_training_30000_candidate.v1.json"


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read required candidate manifest {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"candidate manifest must be a JSON object: {path}")
    return value


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_candidate_step_window(
    max_steps: int,
    resume_checkpoint_step: int | None,
    *,
    benchmark_pilot: bool = False,
) -> str:
    """Return a permitted target; max_steps is HF Trainer's absolute global-step target."""
    candidate = _read_json(CANDIDATE_PATH)
    total = int(candidate["model"]["planned_phase3_additional_steps"])
    first_window = int(candidate["quota_plan"]["desired_split"]["current_window_step_target"])
    second_window = int(candidate["quota_plan"]["desired_split"]["january_2_window_step_target"])
    if first_window + second_window != total:
        raise ValueError("candidate quota windows do not add to the exact 30,000-step target")
    if resume_checkpoint_step is None:
        if benchmark_pilot:
            if max_steps != 100:
                raise ValueError("the timed throughput pilot must target exactly 100 optimizer updates")
            return "benchmark_pilot_100"
        if max_steps != first_window:
            raise ValueError(f"a fresh candidate run must target exactly {first_window:,} global steps")
        return "first_window_20000"
    if benchmark_pilot:
        raise ValueError("the timed throughput pilot cannot be used when resuming a checkpoint")
    if resume_checkpoint_step < 1:
        raise ValueError("resume checkpoint must contain a positive global_step")
    if resume_checkpoint_step < first_window:
        if max_steps != first_window:
            raise ValueError("an interrupted first-window checkpoint must resume to the same 20,000-step target")
        return "resume_first_window_to_20000"
    if resume_checkpoint_step == first_window:
        if max_steps != total:
            raise ValueError("the January 2 continuation must target global_step 30,000, not add 10,000 to a fresh counter")
        return "second_window_resume_to_30000"
    raise ValueError("candidate resume checkpoint is beyond the permitted 20,000-step handoff point")


def validate_candidate_training_inputs(sft_data_dir: Path, source_data_dir: Path) -> dict[str, Any]:
    """Revalidate source records, rights, group splits, images, SFT rows and all immutable hashes."""
    sft_root = sft_data_dir.resolve()
    source_root = source_data_dir.resolve()
    if sft_root == source_root or sft_root in source_root.parents or source_root in sft_root.parents:
        raise ValueError("30k candidate source and prepared SFT directories must be disjoint")

    from operator_phase3.validate_phase3_30000_candidate_dataset import verify_candidate_manifest
    from operator_phase3.prepare_phase3_30000_candidate_sft import verify_candidate_sft_manifest

    source_manifest_path = source_root / "candidate_dataset_manifest.json"
    sft_manifest_path = sft_root / "candidate_sft_manifest.json"
    if not source_manifest_path.is_file() or not (source_root / "candidate_dataset_manifest.sha256").is_file():
        raise FileNotFoundError("30k candidate source corpus requires its immutable manifest and SHA-256 sidecar")
    if not sft_manifest_path.is_file() or not (sft_root / "candidate_sft_manifest.sha256").is_file():
        raise FileNotFoundError("30k candidate SFT package requires its immutable manifest and SHA-256 sidecar")

    source_receipt = verify_candidate_manifest(source_root)
    sft_receipt = verify_candidate_sft_manifest(sft_root)
    source_manifest_sha = _sha256(source_manifest_path)
    sft_manifest_sha = _sha256(sft_manifest_path)
    source_manifest = _read_json(source_manifest_path)
    sft_manifest = _read_json(sft_manifest_path)
    candidate = _read_json(CANDIDATE_PATH)
    coverage = candidate["data_coverage"]
    expected_splits = coverage["split_record_targets"]

    if source_manifest.get("status") != "PASS" or source_manifest.get("immutable") is not True:
        raise ValueError("30k candidate source manifest is not an immutable PASS")
    if sft_manifest.get("status") != "PASS" or sft_manifest.get("immutable") is not True:
        raise ValueError("30k candidate SFT manifest is not an immutable PASS")
    if sft_manifest.get("candidate_training_authorized") is not False:
        raise ValueError("candidate SFT data package must not self-authorize training")
    if sft_manifest.get("kaggle_submission_allowed") is not False:
        raise ValueError("candidate SFT data package must not self-authorize Kaggle submission")
    if sft_manifest.get("source_candidate_manifest_sha256") != source_manifest_sha:
        raise ValueError("candidate SFT manifest does not bind the exact source-corpus manifest bytes")
    if source_receipt.get("record_total") != coverage.get("expected_total_records"):
        raise ValueError("candidate source record total differs from the 15,000-record contract")
    if source_receipt.get("reference_group_total") != coverage.get("expected_total_reference_groups"):
        raise ValueError("candidate source reference-group total differs from the 3,915-group contract")
    if source_receipt.get("split_counts") != expected_splits:
        raise ValueError("candidate source split counts differ from the 12,000/1,500/1,500 contract")
    if sft_receipt.get("split_record_counts") != expected_splits:
        raise ValueError("candidate SFT split counts differ from the 12,000/1,500/1,500 contract")
    if sft_manifest.get("split_record_counts") != expected_splits:
        raise ValueError("candidate SFT manifest split counts differ from the 12,000/1,500/1,500 contract")
    if sft_manifest.get("all_eleven_families_present") is not True:
        raise ValueError("candidate SFT manifest does not attest all eleven task families")
    if sft_manifest.get("native_execution_claimed") is not False:
        raise ValueError("candidate SFT package cannot claim native host execution")

    for split in ("train", "validation", "test"):
        source_hash = _sha256(source_root / f"{split}.jsonl")
        sft_hash = _sha256(sft_root / f"{split}.jsonl")
        if source_manifest.get("source_split_sha256", {}).get(split) != source_hash:
            raise ValueError(f"candidate {split} source split changed after manifest creation")
        if sft_manifest.get("source_split_sha256", {}).get(split) != source_hash:
            raise ValueError(f"candidate SFT {split} source hash does not match original candidate corpus")
        if sft_manifest.get("split_sha256", {}).get(split) != sft_hash:
            raise ValueError(f"candidate SFT {split} bytes do not match its manifest")

    return {
        "status": "PASS",
        "source_candidate_manifest_sha256": source_manifest_sha,
        "candidate_sft_manifest_sha256": sft_manifest_sha,
        "record_total": source_receipt["record_total"],
        "reference_group_total": source_receipt["reference_group_total"],
        "split_record_counts": expected_splits,
        "source_manifest_receipt": source_receipt,
        "sft_manifest_receipt": sft_receipt,
        "candidate_training_authorized_by_dataset": False,
        "kaggle_submission_allowed_by_dataset": False,
    }
