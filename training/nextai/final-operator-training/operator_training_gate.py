"""Fail-closed evidence admission gate for final NextAI operator training.

Counts are never accepted as evidence. Every required capability must be backed
by a record-level receipt with immutable artifact hashes and host/version/
project lineage. L0 authored lessons remain reference material only.
"""
from __future__ import annotations

import re
from typing import Any, Mapping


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

TARGET_HOST_WEIGHTS = {
    "autocad": 0.40,
    "revit": 0.40,
    "freecad": 0.10,
    "bimcraft": 0.10,
}
MINIMUM_RECEIPTS_BY_HOST = {
    "autocad": 500,
    "revit": 500,
    "freecad": 250,
    "bimcraft": 250,
}
MINIMUM_SAVE_REOPEN_RECEIPTS_BY_HOST = {
    "autocad": 100,
    "revit": 100,
    "freecad": 50,
    "bimcraft": 50,
}

GATE_ID = "nextai-four-host-operator-training-admission-v2"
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


def _common_receipt_errors(
    receipt: Any, *, host: str, version: str, expected_kind: str
) -> list[str]:
    errors: list[str] = []
    if not isinstance(receipt, Mapping):
        return [f"{host} {expected_kind} receipt must be an object"]
    for key in ("evidence_id", "record_id", "artifact_path", "project_id_hash", "artifact_sha256"):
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
        if receipt.get("schema_source") != "live_host":
            errors.append(f"{host} tool-use receipt must use a live host schema")
        if receipt.get("schema_validation_pass") is not True:
            errors.append(f"{host} tool-use receipt must pass schema validation")
        if not str(receipt.get("tool_name", "")).strip():
            errors.append(f"{host} tool-use receipt needs the exact tool name")
    elif kind == "native_execution":
        if receipt.get("native_execution_confirmed") is not True:
            errors.append(f"{host} execution receipt must confirm native execution")
        if receipt.get("execution_status") != "succeeded":
            errors.append(f"{host} needs at least one successful native execution receipt")
    elif kind == "save_reopen":
        for flag in ("save_confirmed", "close_confirmed", "reopen_confirmed", "state_revalidated"):
            if receipt.get(flag) is not True:
                errors.append(f"{host} save/reopen receipt needs {flag}=true")

    return errors


def validate_operator_training_manifest(manifest: Mapping[str, Any]) -> dict[str, Any]:
    """Return a PASS receipt only when all four hosts have hashed evidence records.

    This is a minimum training-admission gate, not a claim of broad capability
    coverage or production readiness. Independent held-out acceptance remains
    a separate release requirement.
    """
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
            errors.append(
                f"{host} version must be {expected_version!r}; found {actual or 'missing'}"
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
                MINIMUM_SAVE_REOPEN_RECEIPTS_BY_HOST[host]
                if field == "save_reopen_receipts_by_host"
                else MINIMUM_RECEIPTS_BY_HOST[host]
            )
            if len(receipts) < minimum:
                errors.append(
                    f"{host} needs at least {minimum} {label} receipts; found {len(receipts)}"
                )
                continue
            record_ids = [
                str(item.get("record_id", "")).strip()
                for item in receipts
                if isinstance(item, Mapping)
            ]
            if len(set(record_ids)) < minimum:
                errors.append(
                    f"{host} needs at least {minimum} distinct training records for {label}; "
                    f"found {len(set(record_ids))}"
                )
            for index, receipt in enumerate(receipts):
                for error in _validate_receipt(
                    receipt,
                    host=host,
                    version=normalized_versions[host],
                    kind=kind_by_field[field],
                ):
                    errors.append(f"{field}[{host}][{index}]: {error}")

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
            errors.append(f"{host} training weight must equal {target:.2f}")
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
            "FINAL_OPERATOR_TRAINING_BLOCKED: record-level native operator evidence is "
            "incomplete or invalid. " + "; ".join(errors)
            + ". Keep L0 material as reference learning; do not fine-tune it as the "
              "final application-operator course."
        )

    return {
        "status": "PASS",
        "gate_id": GATE_ID,
        "training_allowed": True,
        "host_versions": dict(EXPECTED_HOST_VERSIONS),
        "evidence_counts": evidence_counts,
        "host_training_weights": normalized_weights,
        "record_level_artifact_hashes_verified": True,
        "minimum_evidence_only": True,
        "production_readiness_claimed": False,
    }
