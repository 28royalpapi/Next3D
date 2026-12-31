"""Strict admission checks for Next3D structural calculation method packs.

This validates provenance and internal consistency. It does not reproduce or certify
the engineering standard; each admitted pack still requires licensed source review,
independent numerical verification and qualified engineer approval.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator, FormatChecker

HERE = Path(__file__).resolve().parent
SCHEMA_PATH = HERE / "structural_calculation_method_pack.v1.schema.json"
CODE_PROFILE_PATH = HERE / "structural_code_profiles.v1.json"


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _is_hash(value: Any) -> bool:
    if not isinstance(value, str) or len(value) != 64:
        return False
    return all(char in "0123456789abcdef" for char in value)


def validate_structural_method_pack(
    pack: dict[str, Any],
    code_profiles: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate a candidate pack and return an admission receipt or raise ValueError."""
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    errors = sorted(
        Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(pack),
        key=lambda item: list(item.path),
    )
    if errors:
        raise ValueError(
            "method-pack schema failed: "
            + "; ".join(f"{'/'.join(map(str, error.path))}: {error.message}" for error in errors[:12])
        )

    profiles_doc = code_profiles or json.loads(CODE_PROFILE_PATH.read_text(encoding="utf-8"))
    profiles = {
        item["id"]: item
        for item in profiles_doc.get("profiles", [])
        if isinstance(item, dict) and _text(item.get("id"))
    }
    basis = pack["code_basis"]
    profile = profiles.get(basis["code_profile_id"])
    if profile is None:
        raise ValueError("method pack code_profile_id is not registered in Next3D.")
    expected_edition = _text(profile.get("edition"))
    if expected_edition and "exact " not in expected_edition.lower() and basis["edition"] != expected_edition:
        raise ValueError("method pack edition conflicts with its registered code profile.")
    if "exact " in expected_edition.lower() and (
        not basis["edition"] or "exact " in basis["edition"].lower()
    ):
        raise ValueError("method pack must provide a concrete, exact code edition.")
    expected_title = _text(profile.get("standard_title"))
    if expected_title and not any(
        phrase in expected_title.lower()
        for phrase in ("project-selected", "national implementation", "project/authority-selected")
    ) and basis["standard_title"] != expected_title:
        raise ValueError("method pack standard_title conflicts with the selected code profile.")
    jurisdiction_values = profile.get("jurisdiction", [])
    if jurisdiction_values and "Any" not in jurisdiction_values and basis["jurisdiction"] not in jurisdiction_values:
        raise ValueError("method pack jurisdiction is outside the registered profile.")
    if profile.get("national_annex_required") is True:
        if not _text(basis.get("national_annex_id")) or not _text(basis.get("national_annex_edition")):
            raise ValueError("selected code profile requires an exact National Annex/local adoption.")
    expected_annex_edition = _text(profile.get("national_annex_edition"))
    if expected_annex_edition and basis.get("national_annex_edition") != expected_annex_edition:
        raise ValueError("method pack National Annex edition conflicts with the registered profile.")
    if profile.get("legacy_only") is True:
        if not _text(basis.get("legacy_use_justification")):
            raise ValueError("legacy code pack requires a project-specific legacy-use justification.")
    if profile.get("required_project_authority_reference") is True and not _text(basis.get("project_authority_reference")):
        raise ValueError("selected profile requires a project authority reference.")

    source_docs = pack["source_documents"]
    docs_by_id: dict[str, dict[str, Any]] = {}
    for doc in source_docs:
        doc_id = doc["source_document_id"]
        if doc_id in docs_by_id:
            raise ValueError("source_document_id values must be unique.")
        if not _is_hash(doc["source_sha256"]):
            raise ValueError("source document SHA-256 must be lowercase hexadecimal.")
        docs_by_id[doc_id] = doc
    primary_docs = [d for d in source_docs if d["document_role"] == "primary_standard"]
    if not primary_docs:
        raise ValueError("at least one primary_standard source document is required.")
    if any(d["edition"] != basis["edition"] for d in primary_docs):
        raise ValueError("primary standard source edition differs from code_basis.edition.")
    if profile.get("national_annex_required") is True:
        annex_docs = [d for d in source_docs if d["document_role"] in {"national_annex", "authority_adoption"}]
        if not annex_docs:
            raise ValueError("a source document for the required National Annex/local adoption is missing.")
        if not any(d["edition"] == basis["national_annex_edition"] for d in annex_docs):
            raise ValueError("National Annex/local adoption source edition does not match code_basis.")

    refs = pack["method_references"]
    refs_by_id: dict[str, dict[str, Any]] = {}
    for ref in refs:
        ref_id = ref["method_reference_id"]
        if ref_id in refs_by_id:
            raise ValueError("method_reference_id values must be unique.")
        if ref["source_document_id"] not in docs_by_id:
            raise ValueError("method reference points to a source document absent from the pack.")
        refs_by_id[ref_id] = ref

    variables = {item["variable_id"]: item for item in pack["inputs"]}
    if len(variables) != len(pack["inputs"]):
        raise ValueError("input variable_id values must be unique.")
    for item in pack["inputs"]:
        lower, upper, allowed = item["minimum"], item["maximum"], item["permitted_values"]
        if lower is None and upper is None and not allowed:
            raise ValueError("each input needs a permitted range or explicit permitted_values.")
        if lower is not None and upper is not None and lower > upper:
            raise ValueError("input minimum must not exceed maximum.")
        if item["range_basis_reference"] not in refs_by_id:
            raise ValueError("input range basis must resolve to a method reference.")

    equations = pack["equations"]
    equations_by_id: dict[str, dict[str, Any]] = {}
    for equation in equations:
        equation_id = equation["equation_id"]
        if equation_id in equations_by_id:
            raise ValueError("equation_id values must be unique.")
        if equation["method_reference_id"] not in refs_by_id:
            raise ValueError("equation points to an unknown method reference.")
        if any(name not in variables for name in equation["input_variables"]):
            raise ValueError("equation references an undefined input variable.")
        if equation["output_variable"] not in variables:
            raise ValueError("equation output variable is not defined in the variable catalogue.")
        if equation_id not in refs_by_id[equation["method_reference_id"]]["equation_ids"]:
            raise ValueError("equation is not listed under its exact clause reference.")
        equations_by_id[equation_id] = equation

    table_ids: set[str] = set()
    for table in pack["tables"]:
        table_id = table["table_id"]
        if table_id in table_ids:
            raise ValueError("table_id values must be unique.")
        if table["method_reference_id"] not in refs_by_id:
            raise ValueError("table points to an unknown method reference.")
        if table_id not in refs_by_id[table["method_reference_id"]]["table_ids"]:
            raise ValueError("table is not listed under its exact clause reference.")
        table_ids.add(table_id)

    for ref in refs:
        if any(eq_id not in equations_by_id for eq_id in ref["equation_ids"]):
            raise ValueError("clause reference lists an equation absent from the pack.")
        if any(table_id not in table_ids for table_id in ref["table_ids"]):
            raise ValueError("clause reference lists a table absent from the pack.")

    combination_ids: set[str] = set()
    for combination in pack["load_combinations"]:
        combo_id = combination["combination_id"]
        if combo_id in combination_ids:
            raise ValueError("load combination IDs must be unique.")
        combination_ids.add(combo_id)
        for key in ("code_profile_id", "edition", "national_annex_id"):
            if combination.get(key) != basis.get(key):
                raise ValueError("load combination code basis differs from the method pack: " + key)
        if combination["method_reference_id"] not in refs_by_id:
            raise ValueError("load combination references an unknown clause.")
        actions: set[str] = set()
        for factor in combination["action_factors"]:
            action = factor["action_case_type"]
            if action in actions:
                raise ValueError("load combination repeats an action case type.")
            actions.add(action)
            if factor["method_reference_id"] not in refs_by_id:
                raise ValueError("load combination factor has no resolvable clause reference.")
            if not math.isfinite(float(factor["factor"])):
                raise ValueError("load combination factors must be finite.")

    steps = pack["calculation_steps"]
    sequences = [step["sequence"] for step in steps]
    if sequences != list(range(1, len(steps) + 1)):
        raise ValueError("calculation step sequence must be contiguous and ordered from 1.")
    step_ids: set[str] = set()
    for step in steps:
        if step["step_id"] in step_ids:
            raise ValueError("calculation step IDs must be unique.")
        step_ids.add(step["step_id"])
        if step["equation_id"] not in equations_by_id:
            raise ValueError("calculation step references an unknown equation.")
        if any(name not in variables for name in step["input_variables"] + step["output_variables"]):
            raise ValueError("calculation step references an undefined variable.")

    example_ids: set[str] = set()
    for example in pack["verification_examples"]:
        if example["example_id"] in example_ids:
            raise ValueError("verification example IDs must be unique.")
        example_ids.add(example["example_id"])
        if any(name not in variables for name in example["input_values"]):
            raise ValueError("verification example contains an undefined input variable.")
        if any(item["result_variable"] not in variables for item in example["expected_results"]):
            raise ValueError("verification example expects an undefined result variable.")

    required_group_fields = set(pack["reinforcement_outputs"]["required_group_fields"])
    mandatory_fields = {
        "bar_diameter_mm", "face", "direction", "zone", "cover_mm",
        "anchorage_requirements", "lap_requirements",
    }
    if not mandatory_fields.issubset(required_group_fields):
        raise ValueError("reinforcement output contract omits required bar identity/anchorage/lap fields.")
    if not ({"quantity", "spacing_mm"} & required_group_fields):
        raise ValueError("reinforcement output contract must specify quantity or spacing.")
    if not pack["reinforcement_outputs"]["required_bar_groups"]:
        raise ValueError("reinforcement output contract contains no required bar groups.")
    if not pack["drawing_outputs"]:
        raise ValueError("method pack contains no native drawing outputs.")

    review = pack["independent_review"]
    if review["approval_status"] != "approved" or not _is_hash(review["review_artifact_sha256"]):
        raise ValueError("qualified independent engineer review must be approved and hash-bound.")

    return {
        "status": "VERIFIED_METHOD_PACK",
        "method_pack_id": pack["method_pack_id"],
        "code_profile_id": basis["code_profile_id"],
        "standard_title": basis["standard_title"],
        "edition": basis["edition"],
        "member_family": pack["member_family"],
        "source_document_count": len(source_docs),
        "method_reference_count": len(refs),
        "equation_count": len(equations),
        "table_count": len(pack["tables"]),
        "calculation_step_count": len(steps),
        "verification_example_count": len(pack["verification_examples"]),
        "review_artifact_sha256": review["review_artifact_sha256"],
        "native_mutation_permitted": False,
    }


if __name__ == "__main__":
    raise SystemExit("Import validate_structural_method_pack() and supply a candidate pack; this module does not auto-admit files.")
