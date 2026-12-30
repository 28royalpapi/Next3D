"""Validate explicit multi-discipline project code bases for Phase 3.

This verifies selection, edition and reference provenance. It is not a code-compliance
checker and does not calculate engineering design values.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

HERE = Path(__file__).resolve().parent
SCHEMA_PATH = HERE / "engineering_discipline_code_basis.v1.schema.json"
PROFILES_PATH = HERE / "engineering_discipline_code_profiles.v1.json"


def _fail(message: str) -> None:
    raise ValueError(message)


def validate_engineering_discipline_code_basis(basis: dict[str, Any]) -> dict[str, Any]:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    registry = json.loads(PROFILES_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    errors = sorted(Draft202012Validator(schema).iter_errors(basis), key=lambda item: list(item.path))
    if errors:
        _fail("engineering code-basis schema failed: " + "; ".join(error.message for error in errors[:10]))

    project = basis["project_context"]
    required = set(basis["required_disciplines"])
    profiles = basis["discipline_profiles"]
    by_discipline: dict[str, dict[str, Any]] = {}
    for profile in profiles:
        discipline = profile["discipline"]
        if discipline in by_discipline:
            _fail("duplicate discipline code profile: " + discipline)
        by_discipline[discipline] = profile
        if profile["jurisdiction"] != project["jurisdiction"]:
            _fail("discipline jurisdiction differs from the project jurisdiction: " + discipline)
        if profile["status"] == "selected":
            if not profile["standards"]:
                _fail("selected discipline requires at least one exact standard and edition: " + discipline)
            if not profile.get("authority_reference") or not profile.get("selection_source_reference"):
                _fail("selected discipline requires approving-authority and selection-source evidence: " + discipline)
            for standard in profile["standards"]:
                if standard["effective_status"] == "unverified":
                    _fail("unverified standard cannot make a discipline ready: " + discipline)
                if not standard["referenced_clauses"]:
                    _fail("selected standard needs the exact clauses used: " + discipline)
                if standard["effective_status"] == "transition_requires_authority_confirmation" and not profile.get("authority_reference"):
                    _fail("transitioning standard requires authority confirmation: " + discipline)
        elif profile["status"] == "unresolved":
            _fail("unresolved code selection blocks readiness: " + discipline)
        elif profile["status"] == "not_in_scope":
            reason = profile.get("not_in_scope_justification")
            if not reason or not reason.strip():
                _fail("not-in-scope discipline requires a project-specific reason: " + discipline)
            if profile["standards"]:
                _fail("not-in-scope discipline must not contain active standards: " + discipline)

    missing_profiles = required - set(by_discipline)
    if missing_profiles:
        _fail("required discipline code profiles are missing: " + ", ".join(sorted(missing_profiles)))
    extra_profiles = set(by_discipline) - required
    if extra_profiles:
        _fail("code profiles exist for disciplines not listed in required_disciplines: " + ", ".join(sorted(extra_profiles)))

    selected_standards = {
        (profile["discipline"], standard["standard_title"], standard["edition"])
        for profile in profiles if profile["status"] == "selected"
        for standard in profile["standards"]
    }
    method_keys: set[tuple[str, str, str, str]] = set()
    for method in basis["design_method_references"]:
        discipline = method["discipline"]
        profile = by_discipline.get(discipline)
        if profile is None or profile["status"] != "selected":
            _fail("design method references a discipline without a selected code profile: " + discipline)
        exact = (discipline, method["standard_title"], method["edition"])
        if exact not in selected_standards:
            _fail("formula/method reference does not match the exact selected standard and edition: " + discipline)
        key = (discipline, method["method_or_formula_name"], method["standard_title"], method["clause_reference"])
        if key in method_keys:
            _fail("duplicate design method/clause reference: " + repr(key))
        method_keys.add(key)
        if not method["input_symbols_and_units"] or not method["output_units"]:
            _fail("formula reference must state input symbols/units and output units: " + discipline)
        if not method["assumptions"] or not method["applicability_statement"].strip():
            _fail("formula reference must state assumptions and applicability: " + discipline)

    if basis["decision_status"] == "ready_for_user_confirmation":
        if any(profile["status"] != "selected" for profile in profiles):
            _fail("ready_for_user_confirmation requires every required discipline to have a selected code basis")
    if basis["native_mutation_permitted"] is not False or basis["local_numerical_design_performed"] is not False:
        _fail("code-basis validation cannot authorize native mutation or local numerical design")

    return {
        "status": "PASS",
        "project_id": project["project_id"],
        "jurisdiction": project["jurisdiction"],
        "required_disciplines": sorted(required),
        "selected_disciplines": sorted(p["discipline"] for p in profiles if p["status"] == "selected"),
        "not_in_scope_disciplines": sorted(p["discipline"] for p in profiles if p["status"] == "not_in_scope"),
        "design_method_reference_count": len(method_keys),
        "universal_default_used": False,
        "local_numerical_design_performed": False,
        "native_mutation_permitted": False,
    }
