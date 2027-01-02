from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
PHASE3 = ROOT / "training" / "nextai" / "operator_phase3"
if str(PHASE3) not in sys.path:
    sys.path.insert(0, str(PHASE3))

from prepare_phase3_30000_candidate_sft import (
    OUTPUT_MANIFEST_SCHEMA,
    build_candidate_completion,
    build_candidate_prompt,
    prepare_candidate_sft,
    _validate_sft_row_safety,
)


def record_fixture(family: str = "architectural_building") -> dict:
    record = {
        "record_id": "SFT-001",
        "host": "revit",
        "task_family": family,
        "reference_group": {
            "id": "GROUP-001",
            "family": family,
            "source_bundle_sha256": "a" * 64,
            "requirements_sha256": "b" * 64,
        },
        "reference_images": [{
            "drawing_id": "BUILDING-01",
            "sheet_id": "A-101",
            "sheet_type": "ground_floor_architectural_plan",
            "discipline": "architecture",
            "level": "GF",
            "sha256": "c" * 64,
            "source_type": "approved_reference_drawing",
        }],
        "host_ui_observation": {
            "host": "revit",
            "application_version": "2027",
            "snapshot_kind": "toolbar_or_workbench",
            "captured_at": "2026-12-31T02:00:00Z",
            "sha256": "d" * 64,
        },
        "host_capability_catalogue": {
            "application": "Revit",
            "application_version": "2027",
            "tools": [{
                "tool_id": "revit.create_wall",
                "input_schema": {"type": "object", "properties": {"length": {"type": "number"}}},
            }],
        },
        "confirmed_requirements": {"confirmed": True, "text": "Create the source-confirmed building plan."},
        "interpretation": {
            "observations": [{"kind": "wall", "location": "grid A/1", "confidence": 0.98}],
            "dimensions": [{"text": "6000", "location": "A-101 grid 1"}],
            "unknowns": [],
            "assumptions": [],
            "units": "mm",
            "confidence": 0.98,
        },
        "principles_applied": ["preserve wall topology", "use hosted openings"],
        "source_rights": {
            "source_reference": "approved reference",
            "license_name": "CC BY 4.0",
            "terms_reference": "source licence",
            "source_sha256": "e" * 64,
            "training_use_authorized": True,
            "covered_asset_sha256s": ["c" * 64, "d" * 64],
            "conditions": ["attribution"],
        },
        "discipline_code_basis": {"selected_disciplines": ["architecture"]},
        "family_payload": {"openings": [{"element_id": "WIN-01", "opening_type": "window"}]},
        "planning_disposition": {
            "status": "actions_proposed",
            "mutation_permitted": False,
            "clarification_questions": [],
        },
        "proposed_actions": [{
            "action_id": "ACT-01",
            "tool_id": "revit.create_wall",
            "arguments": {"length": 6000},
            "depends_on": [],
            "expected_postconditions": ["wall exists at source-confirmed location"],
            "verification_method": "read back native wall ID and length",
        }],
        "verification_plan": ["compare wall length to dimensioned source"],
    }
    if family == "structural_calculation_request_building":
        record["external_calculation_request"] = {
            "request_id": "REQ-01",
            "request_status": "requires_clarification",
            "data_sharing_consent": {"status": "not_granted"},
            "project_context": {"project_id": "B-01", "storeys_above_ground": 0, "storey_count": 1},
            "source_model_context": {"document_id": "DOC-01"},
            "element_inventory": [{"element_id": "GB-01", "element_type": "ground_bearing_slab"}],
            "slab_schedule": {"ground_bearing_slab_ids": ["GB-01"], "suspended_floor_slab_ids": []},
            "roof_system": {"system_type": "unknown", "member_ids": []},
            "design_basis": {"standard": "project selected"},
            "load_basis": {"load_cases": []},
            "site_context": {"jurisdiction": "project selected"},
            "requested_calculations": [{"element_id": "GB-01", "scope": "slab design"}],
        }
        record["planning_disposition"] = {
            "status": "requires_clarification",
            "mutation_permitted": False,
            "clarification_questions": ["Confirm the roof system."],
        }
        record["interpretation"]["unknowns"] = ["roof system is not identified"]
    if family == "structural_detailing_building":
        record.update({
            "external_calculation_request": {
                "schema_version": "nextai.phase3.structural-calculation-request.v3",
                "request_id": "REQ-01",
                "request_status": "ready_for_user_consent",
                "project_context": {
                    "project_id": "B-01", "jurisdiction": "UK",
                    "building_type": "mansion_or_large_residence", "storey_count": 2,
                    "occupancy_or_use": "residential", "structural_system": "reinforced_concrete_frame",
                    "units": "mm", "storeys_above_ground": 1,
                    "occupied_floor_level_ids": ["GF", "FF"],
                },
                "source_model_context": {
                    "document_id": "DOC-01", "document_sha256": "1" * 64,
                    "drawing_bundle_sha256": "2" * 64, "native_host": "revit",
                    "application_version": "2027", "level_ids": ["GF", "FF", "RF"],
                    "source_sheet_ids": ["S-01", "S-02"],
                },
                "element_inventory": [{"element_id": "GB-01", "element_type": "ground_bearing_slab", "level_id": "GF"}],
                "slab_schedule": {
                    "ground_bearing_slab_ids": ["GB-01"], "suspended_floor_slab_ids": ["SL-FF"],
                    "roof_slab_ids": [], "ceiling_surface_ids": [],
                    "count_policy": "source_confirmed_only", "ceiling_is_structural_slab": False,
                },
                "roof_system": {
                    "system_type": "steel_truss", "roof_level_id": "RF", "member_ids": ["TR-01"],
                    "source_sheet_types": ["structural_roof_framing_plan"], "source_sheet_ids": ["S-02"],
                    "identification_status": "confirmed_from_source", "notes": "Source-confirmed roof truss system.",
                },
                "design_basis": {
                    "status": "selected", "jurisdiction": "UK", "code_profile_id": "uk-ec2-2023",
                    "standard_title": "BS EN 1992-1-1", "edition": "2023",
                    "national_annex_id": "UK-NA-2026", "selection_authority": "project engineer",
                    "project_specification_reference": "SPEC-01", "legacy_project_justification": None,
                },
                "load_basis": {
                    "load_cases": [], "load_combinations": [],
                    "design_actions_status": "requires_clarification", "missing_actions": ["project load schedule"],
                },
                "site_context": {"geotechnical_status": "not_required_for_fixture", "soil_report": None},
                "requested_calculations": [],
                "external_provider": {"status": "selected", "provider_id": "provider-test", "model_id": "model-test"},
                "data_sharing_consent": {"status": "not_granted", "transmission_permitted": False},
                "missing_inputs": ["project load schedule"],
                "clarification_questions": ["Provide the project load schedule."],
                "native_mutation_permitted": False,
                "numerical_design_values_generated": False,
            },
            "transmission_receipt": {"receipt_id": "TX-01"},
            "external_calculation_result": {"result_id": "RESULT-01"},
            "structural_native_drawing_plan": {"plan_id": "PLAN-01"},
            "planning_disposition": {
                "status": "structural_drawing_plan_ready",
                "mutation_permitted": False,
                "clarification_questions": [],
            },
        })
    return record


class Phase3ThirtyThousandCandidateSftTests(unittest.TestCase):
    def test_prompt_preserves_shared_reference_and_separate_host_ui_observation(self):
        prompt = build_candidate_prompt(record_fixture())
        self.assertIn("reference_drawing_sheet", prompt)
        self.assertIn("host_specific_ui_observation", prompt)
        self.assertIn("Revit 2027", prompt)
        self.assertIn("revit.create_wall", prompt)
        self.assertIn("multi_storey_building", prompt)
        self.assertIn("Project-selected discipline code basis", prompt)
        self.assertIn("Shared source bundle SHA-256", prompt)

    def test_architectural_completion_keeps_reviewed_existing_opening_inventory(self):
        record = record_fixture("architectural_building")
        result = json.loads(build_candidate_completion(record))
        self.assertEqual(result["task_family"], "architectural_building")
        self.assertEqual(result["family_plan"]["openings"][0]["opening_type"], "window")
        self.assertEqual(result["proposed_actions"][0]["tool_id"], "revit.create_wall")
        self.assertEqual(result["execution_status"], "NOT_EXECUTED_PLANNING_ONLY")

    def test_structural_request_completion_is_unsubmitted_and_has_no_local_calculation(self):
        record = record_fixture("structural_calculation_request_building")
        result = json.loads(build_candidate_completion(record))
        self.assertEqual(result["external_submission_status"], "NOT_SUBMITTED_PLANNING_ONLY")
        self.assertEqual(result["data_sharing_consent"], "NOT_GRANTED")
        self.assertEqual(result["proposed_actions"], [])
        self.assertFalse(result["native_mutation_permitted"])
        self.assertFalse(result["numerical_design_values_generated"])

    def test_structural_detail_prompt_includes_exact_external_result_and_receipt(self):
        record = record_fixture("structural_detailing_building")
        prompt = build_candidate_prompt(record)
        self.assertIn("Exact user-authorised transmission receipt", prompt)
        self.assertIn('"receipt_id": "TX-01"', prompt)
        self.assertIn("Exact external model result", prompt)
        self.assertIn('"result_id": "RESULT-01"', prompt)
        self.assertIn("structural_native_drawing_plan.v1.schema.json", prompt)

    def test_structural_detail_completion_is_reviewed_proposal_not_native_execution(self):
        record = record_fixture("structural_detailing_building")
        result = json.loads(build_candidate_completion(record))
        self.assertEqual(result["transmission_receipt"]["receipt_id"], "TX-01")
        self.assertEqual(result["external_calculation_result"]["result_id"], "RESULT-01")
        self.assertEqual(result["structural_native_drawing_plan"]["plan_id"], "PLAN-01")
        self.assertEqual(result["external_submission_status"], "PROVIDER_RESPONSE_RECEIVED_USER_AUTHORIZED")
        self.assertFalse(result["native_mutation_permitted"])
        self.assertFalse(result["native_execution_authorized"])
        self.assertEqual(result["execution_status"], "DRAWING_PLAN_PROPOSAL_ONLY_NOT_EXECUTED")

    def test_plumbing_and_mep_prompt_does_not_allow_guessed_sizes_or_disconnected_services(self):
        prompt = build_candidate_prompt(record_fixture("plumbing_building"))
        self.assertIn("Do not guess electrical ratings", prompt)
        self.assertIn("pipe sizes or drainage slopes", prompt)
        self.assertIn("specific clarification question", prompt)

    def test_mechanical_part_prompt_limits_part_modelling_to_autocad_and_freecad(self):
        record = record_fixture("mechanical_component_assembly")
        record["host"] = "freecad"
        record["host_capability_catalogue"]["application"] = "FreeCAD"
        prompt = build_candidate_prompt(record)
        self.assertIn("Mechanical part/assembly machining geometry is in AutoCAD and FreeCAD only", prompt)
        self.assertIn("controlled_mechanical_part_seed", prompt)

    def test_structural_sft_family_flags_and_completion_boundaries_cannot_be_mislabeled(self):
        request = record_fixture("structural_calculation_request_building")
        request_row = {
            "record_id": request["record_id"],
            "task_family": request["task_family"],
            "structural_request_only": True,
            "structural_detailing_proposal_only": False,
        }
        _validate_sft_row_safety(request_row, json.loads(build_candidate_completion(request)))
        request_row["structural_request_only"] = False
        with self.assertRaisesRegex(ValueError, "structural_request_only flag must match"):
            _validate_sft_row_safety(request_row, json.loads(build_candidate_completion(request)))

        detail = record_fixture("structural_detailing_building")
        detail_row = {
            "record_id": detail["record_id"],
            "task_family": detail["task_family"],
            "structural_request_only": False,
            "structural_detailing_proposal_only": True,
        }
        _validate_sft_row_safety(detail_row, json.loads(build_candidate_completion(detail)))
        detail_row["structural_detailing_proposal_only"] = False
        with self.assertRaisesRegex(ValueError, "structural_detailing_proposal_only flag must match"):
            _validate_sft_row_safety(detail_row, json.loads(build_candidate_completion(detail)))

        ordinary = record_fixture("architectural_building")
        ordinary_row = {
            "record_id": ordinary["record_id"],
            "task_family": ordinary["task_family"],
            "structural_request_only": False,
            "structural_detailing_proposal_only": False,
        }
        _validate_sft_row_safety(ordinary_row, json.loads(build_candidate_completion(ordinary)))

    def test_sft_manifest_schema_is_valid_and_forbids_kaggle_authorization(self):
        schema = json.loads(OUTPUT_MANIFEST_SCHEMA.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(schema)
        with self.assertRaisesRegex(ValueError, "candidate manifest and SHA-256 sidecar are both required"):
            with tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                source = root / "source"
                source.mkdir()
                prepare_candidate_sft(source, root / "output")

    def test_sft_builder_requires_complete_candidate_manifest_before_conversion(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "source"
            source.mkdir()
            with self.assertRaisesRegex(ValueError, "candidate manifest and SHA-256 sidecar are both required"):
                prepare_candidate_sft(source, Path(temporary) / "output")


if __name__ == "__main__":
    unittest.main()
