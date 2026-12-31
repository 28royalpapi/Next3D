"""Validate a reviewed external structural result as a non-executed native drawing plan.

The validator binds the plan to the exact request, external result, independent review,
native document, live host tool schemas and reviewed semantic-to-tool mapping. It does
not execute tools, authorize mutation or verify engineering calculations mathematically.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from validate_structural_calculation_result import validate_structural_calculation_result

HERE = Path(__file__).resolve().parent
SCHEMA_PATH = HERE / "structural_native_drawing_plan.v1.schema.json"


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def _sha(value: Any) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _fail(message: str) -> None:
    raise ValueError(message)


def validate_structural_native_drawing_plan(
    plan: dict[str, Any],
    request: dict[str, Any],
    result: dict[str, Any],
    transmission_receipt: dict[str, Any],
) -> dict[str, Any]:
    schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    errors = sorted(Draft202012Validator(schema).iter_errors(plan), key=lambda item: list(item.path))
    if errors:
        _fail("structural native drawing plan schema failed: " + "; ".join(e.message for e in errors[:10]))

    # Re-run the user-consent and source-bound external-result gates; no plan can bypass them.
    result_gate = validate_structural_calculation_result(result, request, transmission_receipt)
    source = request["source_model_context"]
    binding = plan["source_binding"]
    if binding["request_id"] != request["request_id"] or binding["request_sha256"] != _sha(request):
        _fail("drawing plan does not bind to the exact structural calculation request")
    if binding["document_sha256"] != source["document_sha256"] or binding["drawing_bundle_sha256"] != source["drawing_bundle_sha256"]:
        _fail("drawing plan source hashes differ from the native source document/sheet bundle")
    if binding["result_id"] != result["result_id"] or binding["result_sha256"] != _sha(result):
        _fail("drawing plan does not bind to the exact external structural result payload")
    if binding["transmission_receipt_sha256"] != _sha(transmission_receipt):
        _fail("drawing plan does not bind to the exact user authorization/transmission receipt")
    review = result["independent_review"]
    if binding["independent_review_status"] != review["status"] or binding["independent_review_artifact_sha256"] != review["review_artifact_sha256"]:
        _fail("drawing plan independent-review evidence differs from the exact external result")

    target = plan["target_host"]
    catalogue = plan["live_host_tool_catalogue"]
    if target["host"] != source["native_host"] or catalogue["host"] != source["native_host"]:
        _fail("drawing plan host differs from the source model's native host")
    if target["application_version"] != source["application_version"] or catalogue["application_version"] != source["application_version"]:
        _fail("drawing plan host version differs from the source model's application version")
    if target["native_document_id"] != source["document_id"] or target["document_sha256"] != source["document_sha256"]:
        _fail("drawing plan is not bound to the exact active native document identity")
    tools = catalogue["tools"]
    if len({tool["tool_id"] for tool in tools}) != len(tools):
        _fail("live host tool catalogue contains duplicate tool IDs")
    if catalogue["snapshot_sha256"] != _sha(tools):
        _fail("live host tool catalogue snapshot hash is incorrect")

    tool_by_id: dict[str, dict[str, Any]] = {}
    for tool in tools:
        tool_schema = tool["input_schema"]
        Draft202012Validator.check_schema(tool_schema)
        if tool["input_schema_sha256"] != _sha(tool_schema):
            _fail("live host input-schema hash mismatch for tool " + tool["tool_id"])
        tool_by_id[tool["tool_id"]] = tool

    mapping = plan["reviewed_host_operation_mapping"]
    mapping_by_semantic: dict[str, dict[str, Any]] = {}
    for entry in mapping["entries"]:
        semantic = entry["semantic_action"]
        if semantic in mapping_by_semantic:
            _fail("reviewed host operation mapping repeats semantic action " + semantic)
        tool = tool_by_id.get(entry["tool_id"])
        if tool is None:
            _fail("reviewed host operation mapping references a tool absent from the live catalogue")
        if entry["input_schema_sha256"] != tool["input_schema_sha256"]:
            _fail("reviewed semantic-to-tool mapping schema hash is stale")
        mapping_by_semantic[semantic] = entry

    result_members = {member["element_id"]: member for member in result["member_results"]}
    result_bar_marks = {
        bar["bar_mark"] for bar in result["drawing_package"]["bar_bending_schedule"]
    }
    required_sheets = {
        sheet["sheet_type"] for sheet in result["drawing_package"]["sheet_register"]
        if sheet["status"] == "present"
    }
    covered_elements: set[str] = set()
    covered_bars: set[str] = set()
    covered_sheets: set[str] = set()
    action_ids: set[str] = set()
    for action in plan["actions"]:
        if action["action_id"] in action_ids:
            _fail("drawing plan repeats action_id " + action["action_id"])
        action_ids.add(action["action_id"])
        mapping_entry = mapping_by_semantic.get(action["semantic_action"])
        if mapping_entry is None:
            _fail("drawing action has no independently reviewed semantic-to-host-tool mapping: " + action["semantic_action"])
        if action["tool_id"] != mapping_entry["tool_id"] or action["input_schema_sha256"] != mapping_entry["input_schema_sha256"]:
            _fail("drawing action does not use the exact reviewed live-host tool/schema mapping")
        tool = tool_by_id[action["tool_id"]]
        if action["input_schema_sha256"] != tool["input_schema_sha256"]:
            _fail("drawing action uses a stale or mismatched live tool schema")
        if action["arguments"].get("semantic_action") != action["semantic_action"]:
            _fail("native tool arguments do not identify the same semantic drawing action")
        arg_errors = list(Draft202012Validator(tool["input_schema"]).iter_errors(action["arguments"]))
        if arg_errors:
            _fail("native tool arguments fail the exact live input schema: " + "; ".join(e.message for e in arg_errors[:5]))
        unknown_elements = set(action["element_ids"]) - set(result_members)
        if unknown_elements:
            _fail("drawing action references members absent from approved structural result: " + ", ".join(sorted(unknown_elements)))
        unknown_bars = set(action["bar_marks"]) - result_bar_marks
        if unknown_bars:
            _fail("drawing action references bar marks absent from the reviewed bar-bending schedule: " + ", ".join(sorted(unknown_bars)))
        if action["semantic_action"] == "create_bar_bending_schedule":
            covered_bars.update(action["bar_marks"])
        if action["semantic_action"] == "create_structural_sheet":
            if action["sheet_type"] not in required_sheets:
                _fail("drawing action creates a sheet not marked present in the reviewed result package")
        covered_elements.update(action["element_ids"])
        covered_sheets.add(action["sheet_type"])

    missing_elements = set(result_members) - covered_elements
    if missing_elements:
        _fail("drawing plan omits approved structural members: " + ", ".join(sorted(missing_elements)))
    missing_bars = result_bar_marks - covered_bars
    if missing_bars:
        _fail("drawing plan omits reviewed bar marks from the bar-bending schedule: " + ", ".join(sorted(missing_bars)))
    missing_sheets = required_sheets - covered_sheets
    if missing_sheets:
        _fail("drawing plan omits present structural drawing sheets: " + ", ".join(sorted(missing_sheets)))

    summary = plan["coverage_summary"]
    if set(summary["covered_element_ids"]) != covered_elements:
        _fail("coverage_summary element IDs do not match the actual drawing actions")
    if set(summary["covered_bar_marks"]) != covered_bars:
        _fail("coverage_summary bar marks do not match the actual drawing actions")
    if set(summary["covered_sheet_types"]) != covered_sheets:
        _fail("coverage_summary sheet types do not match the actual drawing actions")

    return {
        "status": "PASS",
        "plan_id": plan["plan_id"],
        "host": target["host"],
        "application_version": target["application_version"],
        "action_count": len(plan["actions"]),
        "covered_member_count": len(covered_elements),
        "covered_bar_mark_count": len(covered_bars),
        "covered_sheet_count": len(covered_sheets),
        "external_result_gate": result_gate["status"],
        "transmission_receipt_id": transmission_receipt["receipt_id"],
        "transmission_receipt_sha256": _sha(transmission_receipt),
        "independent_review": "APPROVED_HASH_BOUND",
        "drawing_plan_ready_for_user_approval": True,
        "native_mutation_permitted": False,
        "native_execution_authorized": False,
        "execution_status": "NOT_EXECUTED_PLANNING_ONLY",
    }
