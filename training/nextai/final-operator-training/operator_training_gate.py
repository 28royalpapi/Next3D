"""Fail-closed admission gate for final NextAI engineering-operator training.

L0 authored lessons are useful background, but cannot by themselves train or
certify a native application operator. This gate requires per-host observed
workspaces, schema-grounded tool-use episodes, real native execution traces,
and save/reopen receipts before a final operator fine-tune can start.
"""
from __future__ import annotations

from typing import Any, Mapping


EXPECTED_HOST_VERSIONS = {
    "autocad": "2025",
    "revit": "2025",
    "freecad": "26.3",
    "bimcraft": "0.12",
}

REQUIRED_EVIDENCE_COUNTS = (
    ("workspace_observation_records_by_host", "live workspace observations"),
    ("tool_use_records_by_host", "schema-grounded tool-use episodes"),
    ("native_execution_trace_records_by_host", "real native execution traces"),
    ("save_reopen_records_by_host", "native save/reopen receipts"),
)

MINIMUM_HOST_WEIGHTS = {
    "autocad": 0.30,
    "revit": 0.30,
    "freecad": 0.10,
    "bimcraft": 0.10,
}

GATE_ID = "nextai-four-host-operator-training-admission-v1"


class OperatorTrainingGateError(ValueError):
    """The final training corpus lacks the evidence required for operator SFT."""


def _positive_count(mapping: Any, host: str, field: str) -> int:
    if not isinstance(mapping, Mapping):
        return 0
    value = mapping.get(host, 0)
    if isinstance(value, bool):
        return 0
    try:
        count = int(value)
    except (TypeError, ValueError):
        return 0
    return count if count > 0 else 0


def validate_operator_training_manifest(manifest: Mapping[str, Any]) -> dict[str, Any]:
    """Return a PASS receipt or raise when the course is still L0-only/incomplete.

    Counts are minimum admission evidence, not claims of broad capability
    coverage. Production promotion still requires held-out native acceptance.
    """
    if not isinstance(manifest, Mapping):
        raise OperatorTrainingGateError("Operator corpus manifest must be an object.")

    errors: list[str] = []
    versions = manifest.get("host_versions")
    if not isinstance(versions, Mapping):
        versions = {}
    for host, expected_version in EXPECTED_HOST_VERSIONS.items():
        raw_version = versions.get(host, "")
        actual = (
            str(raw_version.get("version", "")).strip()
            if isinstance(raw_version, Mapping)
            else str(raw_version).strip()
        )
        if actual != expected_version:
            errors.append(
                f"{host} version must be {expected_version!r}; found {actual or 'missing'}"
            )

    evidence_counts: dict[str, dict[str, int]] = {}
    for field, label in REQUIRED_EVIDENCE_COUNTS:
        values = manifest.get(field)
        evidence_counts[field] = {}
        for host in EXPECTED_HOST_VERSIONS:
            count = _positive_count(values, host, field)
            evidence_counts[field][host] = count
            if count < 1:
                errors.append(f"{host} needs at least one {label} record")

    weights = manifest.get("host_training_weights")
    if not isinstance(weights, Mapping):
        weights = {}
    normalized_weights: dict[str, float] = {}
    for host, minimum in MINIMUM_HOST_WEIGHTS.items():
        try:
            weight = float(weights.get(host, 0.0))
        except (TypeError, ValueError):
            weight = 0.0
        if weight < minimum:
            errors.append(f"{host} training weight must be at least {minimum:.2f}")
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
            "FINAL_OPERATOR_TRAINING_BLOCKED: native operator evidence is incomplete. "
            + "; ".join(errors)
            + ". Keep the material as L0 reference learning; do not fine-tune it as "
              "the final application-operator course."
        )

    return {
        "status": "PASS",
        "gate_id": GATE_ID,
        "training_allowed": True,
        "host_versions": dict(EXPECTED_HOST_VERSIONS),
        "evidence_counts": evidence_counts,
        "host_training_weights": normalized_weights,
        "minimum_evidence_only": True,
        "production_readiness_claimed": False,
    }
