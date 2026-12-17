"""Fail-closed, scale-aware evidence gate for NextAI engineering-operator training."""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any, Mapping


PROFILE_PATH = Path(__file__).with_name("operator_training_profile.json")
TRAINING_PROFILE = json.loads(PROFILE_PATH.read_text(encoding="utf-8"))
if TRAINING_PROFILE.get("schema_version") != "nextai-operator-training-profile.v1":
    raise RuntimeError("Unsupported NextAI operator training profile.")

EXPECTED_HOST_VERSIONS = {
    "autocad": "2025",
    "revit": "2025",
    "freecad": "26.3",
    "bimcraft": "0.12",
}
REQUIRED_RECEIPT_FIELDS = {
    "workspace_observations_by_host": "live workspace observation",
    "tool_use_episodes_by_host": "schema-grounded tool-use episode",
    "native_execution_traces_by_host": "native execution trace",
    "save_reopen_receipts_by_host": "native save/close/reopen receipt",
}
TARGET_HOST_WEIGHTS = dict(TRAINING_PROFILE["host_training_weights"])
MAX_REPLAYS_PER_SOURCE = int(TRAINING_PROFILE["max_replays_per_distinct_native_trace"])
TARGET_OPERATOR_REPLAY_FRACTION = float(
    TRAINING_PROFILE["operator_replay_fraction_of_training_exposures"]
)
MAX_TRAINING_EXPOSURES = (
    int(TRAINING_PROFILE["max_optimizer_steps"])
    * int(TRAINING_PROFILE["per_device_batch_size"])
    * int(TRAINING_PROFILE["gradient_accumulation_steps"])
)
SAVE_REOPEN_FRACTION = float(
    TRAINING_PROFILE["minimum_save_reopen_fraction_of_native_traces"]
)
GATE_ID = "nextai-four-host-operator-training-admission-v3"
_SHA256 = re.compile(r"^[0-9a-f]{64}$")


class OperatorTrainingGateError(ValueError):
    """The final training corpus lacks independently traceable operator evidence."""


def _sha256(value: Any) -> bool:
    return isinstance(value, str) and _SHA256.fullmatch(value) is not None


def _host_version(versions: Mapping[str, Any], host: str) -> str:
    value = versions.get(host, "")
    if isinstance(value, Mapping):
        return str(value.get("version", "")).strip()
    return str(value).strip()


def _receipt_list(manifest: Mapping[str, Any], field: str, host: str) -> list[Any]:
    per_host = manifest.get(field)
    if not isinstance(per_host, Mapping):
        return []
    records = per_host.get(host)
    return records if isinstance(records, list) else []


def _minimum_record_counts(training_exposure_limit: int) -> tuple[int, dict[str, int], dict[str, int]]:
    if isinstance(training_exposure_limit, bool) or training_exposure_limit < 1:
        raise OperatorTrainingGateError("training_exposure_limit must be a positive integer.")
    operator_exposures = int(round(
        training_exposure_limit * TARGET_OPERATOR_REPLAY_FRACTION
    ))
    source_records: dict[str, int] = {}
    allocated_exposures: dict[str, int] = {}
    raw = {
        host: operator_exposures * weight
        for host, weight in TARGET_HOST_WEIGHTS.items()
    }
    for host, value in raw.items():
        allocated_exposures[host] = int(math.floor(value))
    remainder = operator_exposures - sum(allocated_exposures.values())
    for host in sorted(
        raw,
        key=lambda key: (raw[key] - allocated_exposures[key], -list(TARGET_HOST_WEIGHTS).index(key)),
        reverse=True,
    )[:remainder]:
        allocated_exposures[host] += 1
    for host, exposures in allocated_exposures.items():
        source_records[host] = int(math.ceil(exposures / MAX_REPLAYS_PER_SOURCE))
    save_records = {
        host: int(math.ceil(count * SAVE_REOPEN_FRACTION))
        for host, count in source_records.items()
    }
    return operator_exposures, source_records, save_records


def _common_receipt_errors(
    receipt: Any, *, host: str, version: str, expected_kind: str
) -> list[str]:
    errors: list[str] = []
    if not isinstance(receipt, Mapping):
        return [f"{host} {expected_kind} receipt must be an object"]
    for key in (
        "evidence_id", "record_id", "artifact_path",
        "project_id_hash", "artifact_sha256",
    ):
        value = receipt.get(key)
        if not isinstance(value, str) or not value.strip():
            errors.append(f"{host} {expected_kind} needs {key}")
    if not _sha256(receipt.get("project_id_hash")):
        errors.append(f"{host} {expected_kind} project_id_hash must be SHA-256")
    if not _sha256(receipt.get("artifact_sha256")):
        errors.append(f"{host} {expected_kind} artifact_sha256 must be SHA-256")
    if str(receipt.get("application", "")).lower() != host:
        errors.append(f"{host} {expected_kind} application lineage mismatch")
    if str(receipt.get("application_version", "")).strip() != version:
        errors.append(f"{host} {expected_kind} application version mismatch")
    if receipt.get("split") != "train":
        errors.append(f"{host} {expected_kind} receipt must belong to the training split")
    if receipt.get("source_type") != "native_host_capture":
        errors.append(f"{host} {expected_kind} must originate from a native host capture")
    if receipt.get("synthetic") is not False:
        errors.append(f"{host} {expected_kind} must explicitly declare synthetic=false")
    return errors


def _validate_receipt(
    receipt: Any, *, host: str, version: str, kind: str
) -> list[str]:
    errors = _common_receipt_errors(
        receipt, host=host, version=version, expected_kind=kind
    )
    if not isinstance(receipt, Mapping):
        return errors
    hash_fields = {
        "workspace": ("workspace_state_sha256",),
        "tool_use": ("tool_schema_sha256", "arguments_sha256", "tool_result_sha256"),
        "native_execution": ("before_state_sha256", "after_state_sha256", "tool_result_sha256"),
        "save_reopen": ("saved_file_sha256", "reopened_state_sha256"),
    }[kind]
    for field in hash_fields:
        if not _sha256(receipt.get(field)):
            errors.append(f"{host} {kind} receipt needs a valid {field}")
    if kind == "workspace":
        if receipt.get("live_observation") is not True:
            errors.append(f"{host} workspace receipt must prove live_observation=true")
        if receipt.get("viewport_or_native_state_captured") is not True:
            errors.append(f"{host} workspace receipt needs viewport or native state capture")
    elif kind == "tool_use":
        expected_schema_source = "installed_native_adapter" if host in {"autocad", "revit"} else "live_host"
        if receipt.get("schema_source") != expected_schema_source:
            errors.append(
                f"{host} tool-use receipt must use {expected_schema_source!r} schema provenance"
            )
        if receipt.get("schema_validation_pass") is not True:
            errors.append(f"{host} tool-use receipt must pass schema validation")
        if not str(receipt.get("tool_name", "")).strip():
            errors.append(f"{host} tool-use receipt needs the exact tool name")
    elif kind == "native_execution":
        if receipt.get("native_execution_confirmed") is not True:
            errors.append(f"{host} execution receipt must confirm native execution")
        if receipt.get("execution_status") != "succeeded":
            errors.append(f"{host} needs a successful native execution receipt")
    elif kind == "save_reopen":
        for flag in ("save_confirmed", "close_confirmed", "reopen_confirmed", "state_revalidated"):
            if receipt.get(flag) is not True:
                errors.append(f"{host} save/reopen receipt needs {flag}=true")
    return errors


def validate_operator_training_manifest(
    manifest: Mapping[str, Any],
    *,
    training_exposure_limit: int = MAX_TRAINING_EXPOSURES,
) -> dict[str, Any]:
    """Validate trace volume against the actual bounded training-exposure target."""
    if not isinstance(manifest, Mapping):
        raise OperatorTrainingGateError("Operator corpus manifest must be an object.")
    errors: list[str] = []
    if manifest.get("operator_evidence_artifacts_verified") is not True:
        errors.append("operator_evidence_artifacts_verified must be true after base-corpus file/hash validation")

    versions = manifest.get("host_versions")
    if not isinstance(versions, Mapping):
        versions = {}
    normalized_versions: dict[str, str] = {}
    for host, expected_version in EXPECTED_HOST_VERSIONS.items():
        actual = _host_version(versions, host)
        normalized_versions[host] = actual
        if actual != expected_version:
            errors.append(f"{host} version must be {expected_version!r}; found {actual or 'missing'}")

    operator_exposures, minimum_traces, minimum_saves = _minimum_record_counts(
        training_exposure_limit
    )
    evidence_counts: dict[str, dict[str, int]] = {}
    kind_by_field = {
        "workspace_observations_by_host": "workspace",
        "tool_use_episodes_by_host": "tool_use",
        "native_execution_traces_by_host": "native_execution",
        "save_reopen_receipts_by_host": "save_reopen",
    }
    for field, label in REQUIRED_RECEIPT_FIELDS.items():
        evidence_counts[field] = {}
        for host in EXPECTED_HOST_VERSIONS:
            receipts = _receipt_list(manifest, field, host)
            evidence_counts[field][host] = len(receipts)
            minimum = (
                minimum_saves[host]
                if field == "save_reopen_receipts_by_host"
                else minimum_traces[host]
            )
            if len(receipts) < minimum:
                errors.append(
                    f"{host} needs at least {minimum} {label} receipts; found {len(receipts)}"
                )
                continue
            record_ids = [
                str(item.get("record_id", "")).strip()
                for item in receipts if isinstance(item, Mapping)
            ]
            if len(set(record_ids)) < minimum:
                errors.append(
                    f"{host} needs at least {minimum} distinct training records for {label}; "
                    f"found {len(set(record_ids))}"
                )
            for index, item in enumerate(receipts):
                for error in _validate_receipt(
                    item, host=host, version=normalized_versions[host],
                    kind=kind_by_field[field],
                ):
                    errors.append(f"{field}[{host}][{index}]: {error}")

    # A successful host operation is replayable only as a complete decision
    # episode: the same training record must also carry the live workspace
    # observation and the live-schema tool-use episode that preceded it.
    for host in EXPECTED_HOST_VERSIONS:
        workspace_ids = {
            str(item.get("record_id", "")).strip()
            for item in _receipt_list(manifest, "workspace_observations_by_host", host)
            if isinstance(item, Mapping)
        }
        tool_use_ids = {
            str(item.get("record_id", "")).strip()
            for item in _receipt_list(manifest, "tool_use_episodes_by_host", host)
            if isinstance(item, Mapping)
        }
        execution_ids = {
            str(item.get("record_id", "")).strip()
            for item in _receipt_list(manifest, "native_execution_traces_by_host", host)
            if isinstance(item, Mapping)
        }
        missing_context = execution_ids - (workspace_ids & tool_use_ids)
        if missing_context:
            errors.append(
                f"{host} has {len(missing_context)} successful execution receipts "
                "without matching workspace observation and live-schema tool-use receipts "
                "on the same training record"
            )

    weights = manifest.get("host_training_weights")
    if not isinstance(weights, Mapping):
        weights = {}
    normalized_weights: dict[str, float] = {}
    for host, target in TARGET_HOST_WEIGHTS.items():
        try:
            weight = float(weights.get(host, 0.0))
        except (TypeError, ValueError):
            weight = 0.0
        if abs(weight - target) > 1e-6:
            errors.append(f"{host} training weight must equal {target:.4f}")
        normalized_weights[host] = weight
    if abs(sum(normalized_weights.values()) - 1.0) > 1e-6:
        errors.append("host_training_weights must sum to exactly 1.0")

    integrity = manifest.get("split_integrity")
    if not isinstance(integrity, Mapping):
        integrity = {}
    for key in ("cross_split_project_leakage", "cross_split_skill_leakage"):
        if integrity.get(key) != 0:
            errors.append(f"split_integrity.{key} must be 0")
    for key in ("heldout_used_for_gradient_updates", "heldout_used_for_retrieval"):
        if integrity.get(key) is not False:
            errors.append(f"split_integrity.{key} must be false")

    if errors:
        raise OperatorTrainingGateError(
            "FINAL_OPERATOR_TRAINING_BLOCKED: native operator evidence is insufficient "
            "for the requested exposure budget. " + "; ".join(errors)
            + ". Collect more distinct real host trajectories; do not increase replay "
              "repetition to compensate."
        )

    return {
        "status": "PASS",
        "gate_id": GATE_ID,
        "training_allowed": True,
        "host_versions": dict(EXPECTED_HOST_VERSIONS),
        "host_training_weights": normalized_weights,
        "training_exposure_limit": training_exposure_limit,
        "target_native_operator_exposures": operator_exposures,
        "minimum_native_records_by_host": minimum_traces,
        "minimum_save_reopen_records_by_host": minimum_saves,
        "evidence_counts": evidence_counts,
        "max_replays_per_source": MAX_REPLAYS_PER_SOURCE,
        "record_level_artifact_hashes_verified": True,
        "production_readiness_claimed": False,
    }
