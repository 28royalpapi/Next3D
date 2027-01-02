from __future__ import annotations

import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PHASE3 = ROOT / "training" / "nextai" / "operator_phase3"
if str(PHASE3) not in sys.path:
    sys.path.insert(0, str(PHASE3))

from validate_structural_native_drawing_plan import validate_structural_native_drawing_plan
from test_phase3_structural_calculation_result import request_fixture, result_fixture, transmission_receipt_fixture


def canonical_sha(value: object) -> str:
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def plan_fixture(request: dict | None = None, result: dict | None = None) -> dict:
    request = request or request_fixture()
    request["source_model_context"].update({
        "document_id": "NATIVE-DOC-001",
        "native_host": "revit",
        "application_version": "2027",
    })
    result = result or result_fixture(request)
    semantic_actions = [
        "create_structural_sheet",
        "create_reinforcement_detail",
        "create_bar_bending_schedule",
        "create_member_detail",
    ]
    input_schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "additionalProperties": False,
        "required": ["semantic_action", "element_ids", "bar_marks", "sheet_type", "target_view"],
        "properties": {
            "semantic_action": {"enum": semantic_actions},
            "element_ids": {"type": "array", "minItems": 1, "items": {"type": "string"}},
            "bar_marks": {"type": "array", "items": {"type": "string"}},
            "sheet_type": {"type": "string"},
            "target_view": {"type": "string", "minLength": 1},
        },
    }
    tool = {
        "tool_id": "revit.structural_detailing.create",
        "description": "Synthetic unit-test tool schema; not a real host registration.",
        "input_schema": input_schema,
        "input_schema_sha256": canonical_sha(input_schema),
    }
    tools = [tool]
    tool_hash = tool["input_schema_sha256"]
    mapping_entries = [
        {
            "semantic_action": semantic,
            "tool_id": tool["tool_id"],
            "input_schema_sha256": tool_hash,
            "allowed": True,
        }
        for semantic in semantic_actions
    ]

    actions = []
    def add_action(action_id: str, semantic: str, element_ids: list[str], bar_marks: list[str], sheet_type: str):
        actions.append({
            "action_id": action_id,
            "semantic_action": semantic,
            "element_ids": element_ids,
            "bar_marks": bar_marks,
            "sheet_type": sheet_type,
            "target_view": "Structural/" + sheet_type,
            "tool_id": tool["tool_id"],
            "input_schema_sha256": tool_hash,
            "arguments": {
                "semantic_action": semantic,
                "element_ids": element_ids,
                "bar_marks": bar_marks,
                "sheet_type": sheet_type,
                "target_view": "Structural/" + sheet_type,
            },
            "preconditions": ["The exact native source document is still active and unchanged."],
            "postconditions": ["The host read-back identifies the created drawing/detail entities."],
            "verification_query": "Read back element IDs, bar marks, target sheet and geometry from the live host.",
        })

    bbs = result["drawing_package"]["bar_bending_schedule"]
    bbs_marks = sorted(bar["bar_mark"] for bar in bbs)
    bbs_elements = sorted({bar["element_id"] for bar in bbs})
    add_action("ACT-BM-01", "create_reinforcement_detail", ["BM-01"], ["B1-T", "B1-B", "B1-L"], "structural_reinforcement_details")
    add_action("ACT-COL-01", "create_reinforcement_detail", ["COL-01"], ["C1-M", "C1-M2", "C1-T"], "structural_reinforcement_details")
    add_action("ACT-TR-01", "create_member_detail", ["TR-01"], [], "structural_roof_framing_plan")
    add_action("ACT-BBS-01", "create_bar_bending_schedule", bbs_elements, bbs_marks, "structural_bar_bending_schedule")
    for index, sheet_type in enumerate((
        "structural_foundation_plan",
        "structural_column_layout",
        "structural_beam_framing_plan",
        "structural_slab_layout",
        "structural_sections_and_details",
        "structural_general_notes",
        "structural_roof_framing_plan",
    ), start=1):
        add_action("ACT-SHEET-" + str(index), "create_structural_sheet", ["BM-01", "COL-01"], [], sheet_type)

    covered_elements = sorted({element for action in actions for element in action["element_ids"]})
    covered_bars = sorted({mark for action in actions if action["semantic_action"] == "create_bar_bending_schedule" for mark in action["bar_marks"]})
    covered_sheets = sorted({action["sheet_type"] for action in actions})
    return {
        "schema_version": "nextai.phase3.structural-native-drawing-plan.v1",
        "plan_id": "PLAN-STRUCT-001",
        "status": "ready_for_user_approval",
        "source_binding": {
            "request_id": request["request_id"],
            "request_sha256": canonical_sha(request),
            "document_sha256": request["source_model_context"]["document_sha256"],
            "drawing_bundle_sha256": request["source_model_context"]["drawing_bundle_sha256"],
            "result_id": result["result_id"],
            "result_sha256": canonical_sha(result),
            "transmission_receipt_sha256": canonical_sha(transmission_receipt_fixture(request, result)),
            "independent_review_status": "approved",
            "independent_review_artifact_sha256": result["independent_review"]["review_artifact_sha256"],
        },
        "target_host": {
            "host": "revit",
            "application_version": "2027",
            "native_document_id": "NATIVE-DOC-001",
            "document_sha256": request["source_model_context"]["document_sha256"],
            "units": "mm",
        },
        "live_host_tool_catalogue": {
            "source": "live_native_tool_registry",
            "captured_at": "2026-12-30T13:00:00Z",
            "host": "revit",
            "application_version": "2027",
            "snapshot_sha256": canonical_sha(tools),
            "tools": tools,
        },
        "reviewed_host_operation_mapping": {
            "mapping_id": "REVIEWED-MAPPING-001",
            "status": "approved",
            "reviewer_name": "Independent host workflow reviewer",
            "reviewer_qualification": "Host integration engineer",
            "reviewed_at": "2026-12-30T14:00:00Z",
            "mapping_artifact_sha256": hashlib.sha256(b"mapping artifact").hexdigest(),
            "entries": mapping_entries,
        },
        "actions": actions,
        "coverage_summary": {
            "covered_element_ids": covered_elements,
            "covered_bar_marks": covered_bars,
            "covered_sheet_types": covered_sheets,
        },
        "execution_boundary": {
            "user_approval_status": "not_granted",
            "native_mutation_permitted": False,
            "native_execution_authorized": False,
            "execution_status": "NOT_EXECUTED_PLANNING_ONLY",
            "execution_receipts": [],
        },
    }


class StructuralNativeDrawingPlanTests(unittest.TestCase):
    def setUp(self):
        self.request = request_fixture()
        self.request["source_model_context"].update({
            "document_id": "NATIVE-DOC-001",
            "native_host": "revit",
            "application_version": "2027",
        })
        self.result = result_fixture(self.request)
        self.plan = plan_fixture(self.request, self.result)

    def test_complete_reviewed_result_maps_to_exact_live_host_schemas_as_proposal_only(self):
        response = validate_structural_native_drawing_plan(self.plan, self.request, self.result, transmission_receipt_fixture(self.request, self.result))
        self.assertEqual(response["status"], "PASS")
        self.assertEqual(response["covered_member_count"], 3)
        self.assertEqual(response["covered_bar_mark_count"], 6)
        self.assertEqual(response["covered_sheet_count"], 9)
        self.assertTrue(response["drawing_plan_ready_for_user_approval"])
        self.assertFalse(response["native_mutation_permitted"])
        self.assertFalse(response["native_execution_authorized"])

    def test_missing_member_action_is_rejected(self):
        self.plan["actions"] = [a for a in self.plan["actions"] if "COL-01" not in a["element_ids"]]
        self.plan["coverage_summary"]["covered_element_ids"] = ["BM-01"]
        with self.assertRaisesRegex(ValueError, "omits approved structural members"):
            validate_structural_native_drawing_plan(self.plan, self.request, self.result, transmission_receipt_fixture(self.request, self.result))

    def test_missing_bar_bending_schedule_mark_is_rejected(self):
        action = next(a for a in self.plan["actions"] if a["semantic_action"] == "create_bar_bending_schedule")
        action["bar_marks"] = []
        action["arguments"]["bar_marks"] = []
        self.plan["coverage_summary"]["covered_bar_marks"] = []
        with self.assertRaisesRegex(ValueError, "omits reviewed bar marks"):
            validate_structural_native_drawing_plan(self.plan, self.request, self.result, transmission_receipt_fixture(self.request, self.result))

    def test_missing_required_drawing_sheet_is_rejected(self):
        self.plan["actions"] = [a for a in self.plan["actions"] if a["sheet_type"] != "structural_column_layout"]
        self.plan["coverage_summary"]["covered_sheet_types"] = sorted({a["sheet_type"] for a in self.plan["actions"]})
        with self.assertRaisesRegex(ValueError, "omits present structural drawing sheets"):
            validate_structural_native_drawing_plan(self.plan, self.request, self.result, transmission_receipt_fixture(self.request, self.result))

    def test_host_or_application_version_mismatch_is_rejected(self):
        self.plan["target_host"]["host"] = "freecad"
        with self.assertRaisesRegex(ValueError, "host differs"):
            validate_structural_native_drawing_plan(self.plan, self.request, self.result, transmission_receipt_fixture(self.request, self.result))

        self.plan = plan_fixture(self.request, self.result)
        self.plan["live_host_tool_catalogue"]["application_version"] = "2026"
        with self.assertRaisesRegex(ValueError, "host version differs"):
            validate_structural_native_drawing_plan(self.plan, self.request, self.result, transmission_receipt_fixture(self.request, self.result))

    def test_live_schema_hash_or_arguments_mismatch_is_rejected(self):
        self.plan["live_host_tool_catalogue"]["tools"][0]["input_schema_sha256"] = "0" * 64
        self.plan["live_host_tool_catalogue"]["snapshot_sha256"] = canonical_sha(self.plan["live_host_tool_catalogue"]["tools"])
        with self.assertRaisesRegex(ValueError, "schema hash mismatch"):
            validate_structural_native_drawing_plan(self.plan, self.request, self.result, transmission_receipt_fixture(self.request, self.result))

        self.plan = plan_fixture(self.request, self.result)
        self.plan["actions"][0]["arguments"]["unexpected"] = True
        with self.assertRaisesRegex(ValueError, "arguments fail the exact live input schema"):
            validate_structural_native_drawing_plan(self.plan, self.request, self.result, transmission_receipt_fixture(self.request, self.result))

    def test_only_reviewed_semantic_to_tool_mapping_is_accepted(self):
        self.plan["reviewed_host_operation_mapping"]["status"] = "pending"
        with self.assertRaises(ValueError):
            validate_structural_native_drawing_plan(self.plan, self.request, self.result, transmission_receipt_fixture(self.request, self.result))

        self.plan = plan_fixture(self.request, self.result)
        self.plan["reviewed_host_operation_mapping"]["entries"][0]["tool_id"] = "other.tool"
        with self.assertRaisesRegex(ValueError, "absent from the live catalogue"):
            validate_structural_native_drawing_plan(self.plan, self.request, self.result, transmission_receipt_fixture(self.request, self.result))

    def test_unapproved_result_cannot_be_used_for_a_drawing_plan(self):
        self.result["independent_review"]["status"] = "pending"
        self.plan["source_binding"]["result_sha256"] = canonical_sha(self.result)
        self.plan["source_binding"]["independent_review_status"] = "pending"
        with self.assertRaises(ValueError):
            validate_structural_native_drawing_plan(self.plan, self.request, self.result, transmission_receipt_fixture(self.request, self.result))

    def test_drawing_plan_never_authorizes_execution(self):
        self.plan["execution_boundary"]["native_execution_authorized"] = True
        with self.assertRaises(ValueError):
            validate_structural_native_drawing_plan(self.plan, self.request, self.result, transmission_receipt_fixture(self.request, self.result))



    def test_drawing_plan_is_bound_to_the_exact_transmission_authorization_receipt(self):
        receipt = transmission_receipt_fixture(self.request, self.result)
        receipt["receipt_id"] = "TX-OTHER"
        with self.assertRaisesRegex(ValueError, "does not bind to the exact user authorization/transmission receipt"):
            validate_structural_native_drawing_plan(
                self.plan, self.request, self.result, receipt
            )

if __name__ == "__main__":
    unittest.main()
