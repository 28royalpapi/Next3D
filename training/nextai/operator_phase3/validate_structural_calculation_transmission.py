"""Validate explicit user consent and transmission provenance for an external calculation.

A calculation request is a draft and keeps consent ungranted. This separate receipt
records authorization for one exact request, the provider/model it was sent to, and
the exact provider response received. It does not approve engineering or native edits.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

HERE = Path(__file__).resolve().parent
SCHEMA_PATH = HERE / "structural_calculation_transmission_receipt.v1.schema.json"


def _canonical(value: Any) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def _sha(value: Any) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _fail(message: str) -> None:
    raise ValueError(message)


def _timestamp(value: str, label: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise ValueError(label + " must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        _fail(label + " must include a timezone")
    return parsed


def validate_structural_calculation_transmission(
    receipt: dict[str, Any],
    request: dict[str, Any],
    result: dict[str, Any],
) -> dict[str, Any]:
    """Verify that this exact request was explicitly authorised and returned by its provider."""
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    errors = sorted(Draft202012Validator(schema).iter_errors(receipt), key=lambda item: list(item.path))
    if errors:
        _fail("structural transmission receipt schema failed: " + "; ".join(error.message for error in errors[:10]))

    if request.get("request_status") != "ready_for_user_consent":
        _fail("only a complete structural request marked ready_for_user_consent may be transmitted")
    # The request payload itself remains an immutable pre-transmission draft; consent
    # is recorded in this separate receipt and never silently written into the draft.
    consent = request.get("data_sharing_consent") or {}
    if consent.get("status") != "not_granted" or consent.get("transmission_permitted") is not False:
        _fail("structural request draft must retain not_granted consent; use the separate authorization receipt")
    if request.get("native_mutation_permitted") is not False:
        _fail("structural calculation request must never permit native mutation")
    if request.get("numerical_design_values_generated") is not False:
        _fail("NextAI must not generate local numerical structural design values")

    provider = request.get("external_provider") or {}
    if provider.get("status") != "selected" or not provider.get("provider_id") or not provider.get("model_id"):
        _fail("external provider and model must be selected before transmission")
    source = request.get("source_model_context") or {}
    expected = {
        "request_id": request.get("request_id"),
        "request_sha256": _sha(request),
        "document_sha256": source.get("document_sha256"),
        "drawing_bundle_sha256": source.get("drawing_bundle_sha256"),
        "provider_id": provider.get("provider_id"),
        "model_id": provider.get("model_id"),
    }
    for key, value in expected.items():
        if receipt.get(key) != value:
            _fail("transmission receipt " + key + " does not match the exact request/provider")

    authorization = receipt["user_authorization"]
    if authorization["status"] != "granted" or authorization["scope"] != "external_structural_calculation":
        _fail("explicit user authorization for external structural calculation is required")
    authorized_at = _timestamp(authorization["authorized_at"], "user authorization timestamp")
    transmission = receipt["transmission"]
    sent_at = _timestamp(transmission["sent_at"], "provider transmission sent_at")
    received_at = _timestamp(transmission["received_at"], "provider transmission received_at")
    if authorized_at > sent_at:
        _fail("provider transmission cannot precede explicit user authorization")
    if received_at < sent_at:
        _fail("provider response receipt timestamp cannot precede transmission")

    request_sha = expected["request_sha256"]
    if transmission["payload_sha256"] != request_sha:
        _fail("transmitted payload hash does not match the exact authorised request")
    provider_response_sha = result.get("provider_run", {}).get("response_sha256")
    if not provider_response_sha or transmission["provider_response_sha256"] != provider_response_sha:
        _fail("transmission receipt response hash does not match the external calculation result")
    if transmission["normalized_result_sha256"] != _sha(result):
        _fail("transmission receipt normalized-result hash does not match the exact structural result package")
    if receipt["native_mutation_permitted"] is not False:
        _fail("external calculation transmission receipt cannot authorize native mutation")
    if receipt["local_numerical_design_performed"] is not False:
        _fail("NextAI must not perform local numerical structural design")

    return {
        "status": "PASS",
        "receipt_id": receipt["receipt_id"],
        "request_id": request["request_id"],
        "request_sha256": request_sha,
        "provider_id": provider["provider_id"],
        "model_id": provider["model_id"],
        "authorization": "EXPLICIT_USER_AUTHORIZATION_RECORDED",
        "transmission": "PROVIDER_RESPONSE_HASH_BOUND",
        "native_mutation_permitted": False,
        "local_numerical_design_performed": False,
    }
