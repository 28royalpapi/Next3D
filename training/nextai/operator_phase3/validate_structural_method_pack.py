"""Strict admission checks for Next3D structural calculation method packs.

This validates provenance and internal consistency. It does not reproduce or certify
the engineering standard; each admitted pack still requires licensed source review,
independent numerical verification and qualified engineer approval.
"""
from __future__ import annotations

import hashlib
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




def _finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _assert_variable_value(value: Any, variable: dict[str, Any], label: str) -> None:
    if not _finite_number(value):
        raise ValueError(label + " must be a finite numeric value for a calculation trace.")
    numeric = float(value)
    lower, upper = variable.get("minimum"), variable.get("maximum")
    if lower is not None and numeric < float(lower) - 1e-12:
        raise ValueError(label + " is outside its permitted range.")
    if upper is not None and numeric > float(upper) + 1e-12:
        raise ValueError(label + " is outside its permitted range.")
    permitted = variable.get("permitted_values") or []
    if permitted and value not in permitted:
        raise ValueError(label + " is not one of the explicitly permitted values.")


def _numbers_close(actual: Any, expected: Any, tolerance: float = 1e-12) -> bool:
    return (
        _finite_number(actual)
        and _finite_number(expected)
        and abs(float(actual) - float(expected)) <= max(tolerance, abs(float(expected)) * tolerance)
    )


def validate_structural_method_pack(
    pack: dict[str, Any],
    source_document_bytes: dict[str, bytes],
    evidence_artifact_bytes: dict[str, bytes],
    code_profiles: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate pack metadata against the actual source and evidence bytes supplied.

    evidence_artifact_bytes must contain independent_engine:<example_id>,
    independent_result:<example_id>, verification:<example_id>, and
    independent_review. Independent results are UTF-8 JSON containing example_id,
    engine, engine_version, result_values and units.
    """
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
    generic_eurocode_jurisdiction = "Project jurisdiction in a Eurocode-adopting country"
    if (
        jurisdiction_values
        and "Any" not in jurisdiction_values
        and generic_eurocode_jurisdiction not in jurisdiction_values
        and basis["jurisdiction"] not in jurisdiction_values
    ):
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
        actual_source_bytes = source_document_bytes.get(doc_id)
        if not isinstance(actual_source_bytes, bytes) or not actual_source_bytes:
            raise ValueError("actual source document bytes are required for " + doc_id + ".")
        if hashlib.sha256(actual_source_bytes).hexdigest() != doc["source_sha256"]:
            raise ValueError("source document bytes SHA-256 mismatch for " + doc_id + ".")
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

    if pack["member_family"] == "column":
        stability_rules = pack["column_stability_rules"]
        factor_keys: set[tuple[str, str, str]] = set()
        factor_axes: set[str] = set()
        for row in stability_rules["effective_length_factor_table"]:
            key = (row["axis"], row["bracing_class"], row["restraint_class_id"])
            if key in factor_keys:
                raise ValueError("column effective-length factor rows must be unique by axis/bracing/restraint class.")
            factor_keys.add(key)
            factor_axes.add(row["axis"])
            if row["method_reference_id"] not in refs_by_id:
                raise ValueError("column effective-length factor must resolve to an exact method reference.")
        limits_by_axis: dict[str, dict[str, Any]] = {}
        for row in stability_rules["short_column_slenderness_limits"]:
            axis = row["axis"]
            if axis in limits_by_axis:
                raise ValueError("column short/slender limits must contain exactly one limit per principal axis.")
            if row["method_reference_id"] not in refs_by_id:
                raise ValueError("column short/slender limit must resolve to an exact method reference.")
            limits_by_axis[axis] = row
        if set(limits_by_axis) != {"x", "y"}:
            raise ValueError("column stability pack must provide separate short/slender limits for both axes.")
        if factor_axes != {"x", "y"}:
            raise ValueError("column effective-length table must cover both principal axes.")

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
        equation = equations_by_id.get(step["equation_id"])
        if equation is None:
            raise ValueError("calculation step references an unknown equation.")
        if any(name not in variables for name in step["input_variables"] + step["output_variables"]):
            raise ValueError("calculation step references an undefined variable.")
        if set(step["input_variables"]) != set(equation["input_variables"]):
            raise ValueError("calculation step inputs differ from the referenced equation inputs.")
        if step["output_variables"] != [equation["output_variable"]]:
            raise ValueError("calculation step output differs from the referenced equation output.")
        if len(step["output_units"]) != len(step["output_variables"]):
            raise ValueError("calculation step output_units must align one-for-one with output_variables.")
        for variable_id, output_unit in zip(step["output_variables"], step["output_units"]):
            if output_unit != variables[variable_id]["unit"] or output_unit != equation["output_unit"]:
                raise ValueError("calculation step output unit differs from the variable catalogue or equation unit.")

    example_ids: set[str] = set()
    for example in pack["verification_examples"]:
        if example["example_id"] in example_ids:
            raise ValueError("verification example IDs must be unique.")
        example_ids.add(example["example_id"])
        if any(name not in variables for name in example["input_values"]):
            raise ValueError("verification example contains an undefined input variable.")
        if any(item["result_variable"] not in variables for item in example["expected_results"]):
            raise ValueError("verification example expects an undefined result variable.")

        available_values = dict(example["input_values"])
        for variable_id, raw_value in example["input_values"].items():
            if variable_id in variables and _finite_number(raw_value):
                _assert_variable_value(raw_value, variables[variable_id], "verification example input " + variable_id)

        trace = example["calculation_trace"]
        if len(trace) != len(steps):
            raise ValueError("verification calculation trace must contain exactly one row for every ordered calculation step.")
        for trace_row, step in zip(trace, steps):
            if trace_row["step_id"] != step["step_id"] or trace_row["equation_id"] != step["equation_id"]:
                raise ValueError("verification calculation trace does not match the ordered calculation step and equation.")
            input_values = trace_row["input_values"]
            output_values = trace_row["output_values"]
            output_units = trace_row["output_units"]
            output_tolerances = trace_row["output_tolerances"]
            if set(input_values) != set(step["input_variables"]):
                raise ValueError("calculation trace input values do not exactly cover the step inputs.")
            if set(output_values) != set(step["output_variables"]):
                raise ValueError("calculation trace output values do not exactly cover the step outputs.")
            if set(output_units) != set(step["output_variables"]) or set(output_tolerances) != set(step["output_variables"]):
                raise ValueError("calculation trace output units/tolerances must cover every step output.")
            if trace_row["tolerance_basis_reference"] not in refs_by_id:
                raise ValueError("calculation trace tolerance basis must resolve to an exact method reference.")
            for variable_id in step["input_variables"]:
                value = input_values[variable_id]
                _assert_variable_value(value, variables[variable_id], "calculation trace input " + variable_id)
                if variable_id not in available_values or not _numbers_close(value, available_values[variable_id]):
                    raise ValueError("calculation trace input value does not reconcile to example inputs or the preceding step output.")
            for variable_id in step["output_variables"]:
                value = output_values[variable_id]
                _assert_variable_value(value, variables[variable_id], "calculation trace intermediate " + variable_id)
                if output_units[variable_id] != variables[variable_id]["unit"]:
                    raise ValueError("calculation trace output unit differs from the variable catalogue.")
                tolerance = output_tolerances[variable_id]
                if not _finite_number(tolerance) or float(tolerance) < 0:
                    raise ValueError("calculation trace output tolerance must be finite and non-negative.")
                available_values[variable_id] = value

        for expected in example["expected_results"]:
            variable_id = expected["result_variable"]
            expected_value = expected["expected_value"]
            actual_value = available_values.get(variable_id)
            if actual_value is None or not _finite_number(actual_value):
                raise ValueError("verification expected result is absent from the ordered calculation trace: " + variable_id)
            if expected["unit"] != variables[variable_id]["unit"]:
                raise ValueError("verification expected result unit differs from the variable catalogue: " + variable_id)
            if abs(float(actual_value) - float(expected_value)) > float(expected["acceptance_tolerance"]):
                raise ValueError("verification expected result does not reconcile with the calculation trace: " + variable_id)

        example_id = example["example_id"]
        engine_bytes = evidence_artifact_bytes.get("independent_engine:" + example_id)
        result_bytes = evidence_artifact_bytes.get("independent_result:" + example_id)
        verification_bytes = evidence_artifact_bytes.get("verification:" + example_id)
        if not isinstance(engine_bytes, bytes) or not engine_bytes:
            raise ValueError("independent calculation engine bytes/evidence are required for " + example_id + ".")
        if hashlib.sha256(engine_bytes).hexdigest() != example["engine_sha256"]:
            raise ValueError("independent calculation engine SHA-256 mismatch for " + example_id + ".")
        if not isinstance(result_bytes, bytes) or not result_bytes:
            raise ValueError("actual independent calculation result bytes are required for " + example_id + ".")
        if hashlib.sha256(result_bytes).hexdigest() != example["independent_result_sha256"]:
            raise ValueError("independent calculation result SHA-256 mismatch for " + example_id + ".")
        if not isinstance(verification_bytes, bytes) or not verification_bytes:
            raise ValueError("independent verification artifact bytes are required for " + example_id + ".")
        if hashlib.sha256(verification_bytes).hexdigest() != example["verification_artifact_sha256"]:
            raise ValueError("independent verification artifact SHA-256 mismatch for " + example_id + ".")
        try:
            independent_result = json.loads(result_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ValueError("independent result must be UTF-8 JSON for " + example_id + ".") from error
        if independent_result.get("example_id") != example_id:
            raise ValueError("independent result example ID mismatch for " + example_id + ".")
        if (
            independent_result.get("engine") != example["independent_engine"]
            or independent_result.get("engine_version") != example["engine_version"]
        ):
            raise ValueError("independent result engine identity/version mismatch for " + example_id + ".")
        result_values = independent_result.get("result_values")
        result_units = independent_result.get("units")
        if not isinstance(result_values, dict) or not isinstance(result_units, dict):
            raise ValueError("independent result must provide result_values and units maps for " + example_id + ".")
        for expected in example["expected_results"]:
            variable = expected["result_variable"]
            actual = result_values.get(variable)
            if not _finite_number(actual):
                raise ValueError("independent result value is missing/non-finite for " + example_id + "/" + variable + ".")
            if result_units.get(variable) != expected["unit"]:
                raise ValueError("independent result unit mismatch for " + example_id + "/" + variable + ".")
            if abs(float(actual) - float(expected["expected_value"])) > float(expected["acceptance_tolerance"]):
                raise ValueError("independent result does not match expected result within tolerance for " + example_id + "/" + variable + ".")

        independent_trace = independent_result.get("calculation_trace")
        expected_trace = example["calculation_trace"]
        if not isinstance(independent_trace, list) or len(independent_trace) != len(expected_trace):
            raise ValueError("independent result omits the complete ordered intermediate calculation trace for " + example_id + ".")
        for trace_index, (actual_step, expected_step) in enumerate(zip(independent_trace, expected_trace), start=1):
            if not isinstance(actual_step, dict):
                raise ValueError("independent result calculation trace row must be an object for " + example_id + ".")
            for key in ("step_id", "equation_id"):
                if actual_step.get(key) != expected_step[key]:
                    raise ValueError("independent result calculation trace step/equation mismatch for " + example_id + " at step " + str(trace_index) + ".")
            for map_name in ("input_values", "output_values", "output_units"):
                actual_map = actual_step.get(map_name)
                expected_map = expected_step[map_name]
                if not isinstance(actual_map, dict) or set(actual_map) != set(expected_map):
                    raise ValueError("independent result calculation trace " + map_name + " does not cover the expected variables for " + example_id + ".")
                if map_name == "output_units":
                    if actual_map != expected_map:
                        raise ValueError("independent result calculation trace output units mismatch for " + example_id + ".")
                    continue
                for variable_id, expected_value in expected_map.items():
                    if not _finite_number(actual_map[variable_id]):
                        raise ValueError("independent result calculation trace contains a missing/non-finite value for " + example_id + "/" + variable_id + ".")
                    if map_name == "input_values":
                        matches = _numbers_close(actual_map[variable_id], expected_value)
                    else:
                        tolerance = float(expected_step["output_tolerances"][variable_id])
                        matches = abs(float(actual_map[variable_id]) - float(expected_value)) <= tolerance
                    if not matches:
                        raise ValueError("intermediate calculation output does not match independent result for " + example_id + "/" + variable_id + ".")

    required_group_fields = set(pack["reinforcement_outputs"]["required_group_fields"])
    mandatory_fields = {
        "bar_mark", "bar_diameter_mm", "face", "direction", "zone", "cover_mm",
        "anchorage_requirements", "lap_requirements",
    }
    if not mandatory_fields.issubset(required_group_fields):
        raise ValueError("reinforcement output contract omits required bar identity/anchorage/lap fields.")
    if not {"quantity", "spacing_mm"}.issubset(required_group_fields):
        raise ValueError("reinforcement output contract must specify both bar quantity and spacing.")
    required_column_fields = set(pack["reinforcement_outputs"]["required_column_cage_fields"])
    column_cage_fields = {
        "section_shape", "section_width_mm", "section_depth_mm", "bar_positions_mm",
        "tie_centerline_path_mm", "transverse_leg_count", "cross_tie_count",
        "tie_zone_start_end_mm",
    }
    if pack["member_family"] == "column":
        if not column_cage_fields.issubset(required_column_fields):
            raise ValueError("column method pack omits cage geometry and tie detailing outputs.")
    elif required_column_fields:
        raise ValueError("non-column method pack must not declare column-only cage fields.")
    if not pack["reinforcement_outputs"]["required_bar_groups"]:
        raise ValueError("reinforcement output contract contains no required bar groups.")
    if not pack["drawing_outputs"]:
        raise ValueError("method pack contains no native drawing outputs.")

    review = pack["independent_review"]
    if review["approval_status"] != "approved" or not _is_hash(review["review_artifact_sha256"]):
        raise ValueError("qualified independent engineer review must be approved and hash-bound.")
    review_bytes = evidence_artifact_bytes.get("independent_review")
    if not isinstance(review_bytes, bytes) or not review_bytes:
        raise ValueError("actual independent engineer review artifact bytes are required.")
    if hashlib.sha256(review_bytes).hexdigest() != review["review_artifact_sha256"]:
        raise ValueError("independent engineer review artifact SHA-256 mismatch.")

    # Synthetic fixtures may exercise every structural/provenance check, but they
    # must never receive the same status as an admissible engineering method.
    # Detect the marker from the pack itself so a test-only source cannot be
    # relabelled by changing only the caller or receipt.
    test_only = (
        "TEST_ONLY" in set(pack["limit_states"])
        or "TEST FIXTURE ONLY" in _text(pack.get("method_title")).upper()
        or any(
            "TEST ONLY" in _text(document.get("publisher")).upper()
            or "TEST FIXTURE ONLY" in _text(document.get("rights_record_reference")).upper()
            for document in source_docs
        )
    )
    return {
        "status": "TEST_ONLY_VALIDATION" if test_only else "VERIFIED_METHOD_PACK",
        "admission_eligible": not test_only,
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
