from __future__ import annotations

import importlib.util
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PHASE3 = ROOT / "training" / "nextai" / "operator_phase3"
if str(PHASE3) not in sys.path:
    sys.path.insert(0, str(PHASE3))

from validate_structural_orchestration import validate_structural_calculation_request


def sha(seed: str) -> str:
    import hashlib
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()


def base_request() -> dict:
    element_inventory = [
        {
            "element_id": "GBS-01",
            "element_type": "ground_bearing_slab",
            "slab_system_type": "solid",
            "slab_system_selection_basis": "confirmed_from_source",
            "level_id": "L00",
            "identification_status": "confirmed_from_source",
            "source_evidence": {
                "drawing_id": "D-01",
                "sheet_id": "S-A-01",
                "image_sha256": sha("ground-plan"),
                "location": "Ground floor plan, grid A/1-5",
                "member_mark": "S0",
            },
            "support_element_ids": ["ground"],
            "notes": ["Ground-bearing slab, not a suspended floor."],
        },
        {
            "element_id": "COL-01",
            "element_type": "column",
            "level_id": "L00",
            "identification_status": "confirmed_from_source",
            "column_identification": {
                "column_mark":"C1","grid_reference":"A/2",
                "bottom_level_id":"L00","top_level_id":"ROOF",
                "bottom_elevation_mm":0,"top_elevation_mm":3000,"storey_height_mm":3000,
                "section_shape":"rectangular","section_width_mm":300,"section_depth_mm":400,
                "orientation_degrees":0,"plan_source_sheet_id":"S-S-01","section_source_sheet_id":"S-S-01",
                "bracing_class_x":"braced","bracing_class_y":"braced",
                "bracing_source_sheet_id_x":"S-S-01","bracing_source_sheet_id_y":"S-S-01",
                "base_support_element_id":"GBS-01","top_support_element_id":None,
                "base_support_reference":"Ground support at Grid A/2",
                "top_support_reference":"First-floor beam/wall connection at Grid A/2",
                "section_reference":"S-S-01, column schedule C1"
            },
            "source_evidence": {
                "drawing_id": "D-02",
                "sheet_id": "S-S-01",
                "image_sha256": sha("column-plan"),
                "location": "Column layout, grid A/2",
                "member_mark": "C1",
            },
            "support_element_ids": ["GBS-01"],
        },
        {
            "element_id": "BM-01",
            "element_type": "beam",
            "level_id": "ROOF",
            "identification_status": "confirmed_from_source",
            "beam_stationing": {
                "stationing_reference": "D-03 / S-S-02 beam B1",
                "axis_reference": "Beam B1 from Grid A/2 toward Grid B/2",
                "beam_length_mm": 6000,
                "supports": [
                    {
                        "support_id": "SUP-A", "station_mm": 150,
                        "support_face_start_mm": 0, "support_face_end_mm": 300,
                        "support_element_id": "COL-01", "support_kind": "column",
                        "restraint_class": "fixed", "support_reference": "Column C1 at Grid A/2",
                        "source_reference": "D-03 / S-S-02, Grid A/2"
                    },
                    {
                        "support_id": "SUP-B", "station_mm": 5850,
                        "support_face_start_mm": 5700, "support_face_end_mm": 6000,
                        "support_element_id": None, "support_kind": "column",
                        "restraint_class": "fixed", "support_reference": "Column at Grid B/2",
                        "source_reference": "D-03 / S-S-02, Grid B/2"
                    }
                ],
                "spans": [{
                    "span_id": "SP-01", "start_support_id": "SUP-A", "end_support_id": "SUP-B",
                    "clear_station_start_mm": 300, "clear_station_end_mm": 5700,
                    "clear_span_mm": 5400, "span_type": "regular",
                    "source_reference": "D-03 / S-S-02, beam B1 clear span"
                }]
            },
            "source_evidence": {
                "drawing_id": "D-03",
                "sheet_id": "S-S-02",
                "image_sha256": sha("beam-plan"),
                "location": "Roof framing, grid A-B/2",
                "member_mark": "B1",
            },
            "support_element_ids": ["COL-01"],
        },
    ]
    missing_inputs = {
        "project_selected_design_code_and_exact_edition",
        "user_selected_external_provider_and_model",
        "complete_project_load_cases_and_combinations",
        "load_case:dead",
        "load_case:live",
        "load_combination:ULS-01",
        "slab_role",
        "clear_spans_x_y",
        "support_edges",
        "continuity",
        "openings",
        "dead_loads",
        "live_loads",
        "load_combinations",
        "concrete_grade",
        "reinforcement_grade",
        "confirmed load schedule and combinations",
        "span_mm", "section_geometry", "support_conditions", "tributary_loads",
    }
    return {
        "schema_version": "nextai.phase3.structural-calculation-request.v3",
        "request_id": "REQ-BUNGALOW-001",
        "request_status": "requires_clarification",
        "project_context": {
            "project_id": "BUNGALOW-001",
            "jurisdiction": "Nigeria",
            "building_type": "bungalow",
            "storey_count": 1,
            "storeys_above_ground": 0,
            "occupied_floor_level_ids": ["L00"],
            "occupancy_or_use": "single-family residence",
            "structural_system": "reinforced_concrete_frame",
            "units": "mm",
        },
        "source_model_context": {
            "document_id": "MODEL-001",
            "document_sha256": sha("model"),
            "drawing_bundle_sha256": sha("bundle"),
            "native_host": "revit",
            "application_version": "2027",
            "level_ids": ["L00", "ROOF"],
            "grid_ids": ["A", "B", "1", "2"],
            "source_sheet_ids": ["S-A-01", "S-S-01", "S-S-02", "S-S-03", "S-S-04", "S-S-05"],
        },
        "element_inventory": element_inventory,
        "slab_schedule": {
            "ground_bearing_slab_ids": ["GBS-01"],
            "suspended_floor_slab_ids": [],
            "roof_slab_ids": [],
            "ceiling_surface_ids": ["CEIL-01"],
            "count_policy": "explicit_source_only",
            "ceiling_is_structural_slab": False,
        },
        "design_basis": {
            "status": "unresolved",
            "jurisdiction": "Nigeria",
            "code_profile_id": None,
            "standard_title": None,
            "edition": None,
            "national_annex_id": None,
            "selection_authority": None,
            "project_specification_reference": None,
            "legacy_project_justification": None,
        },
        "load_basis": {
            "load_cases": [
                {"action_type": "dead", "value_status": "missing", "source_reference": None},
                {"action_type": "live", "value_status": "missing", "source_reference": None},
            ],
            "load_combinations": [
                {"combination_id": "ULS-01", "source_reference": "project brief pending", "status": "missing"}
            ],
            "design_actions_status": "incomplete",
            "missing_actions": ["confirmed load schedule and combinations"],
        },
        "site_context": {"geotechnical_status": "not_required_for_requested_scope", "soil_report": None},
        "requested_calculations": [
            {
                "calculation_id": "SLAB-GBS-01",
                "scope": "slab",
                "element_ids": ["GBS-01"],
                "confirmed_inputs": [],
                "request_inputs": [],
                "missing_input_ids": [
                    "slab_role", "clear_spans_x_y", "support_edges", "continuity", "openings",
                    "dead_loads", "live_loads", "load_combinations", "concrete_grade", "reinforcement_grade",
                    "span_mm", "section_geometry", "support_conditions", "tributary_loads",
                ],
                "required_outputs": [
                    "unit-bearing flexural/shear effects and design checks",
                    "reinforcement by required face and direction",
                    "bar diameter/spacing/cover/anchorage/development/laps",
                    "sections and bar schedule",
                ],
                "clarification_questions": [
                    "Confirm the slab support and ground preparation details.",
                    "Provide the project-selected structural code and load basis.",
                ],
            },
            {
                "calculation_id": "BEAM-BM-01",
                "scope": "beam",
                "element_ids": ["BM-01"],
                "confirmed_inputs": [],
                "request_inputs": [],
                "missing_input_ids": [
                    "span_mm", "section_geometry", "support_conditions", "tributary_loads",
                    "load_combinations", "concrete_grade", "reinforcement_grade"
                ],
                "required_outputs": [
                    "unit-bearing flexure/shear/torsion checks as applicable",
                    "top/bottom longitudinal bars",
                    "stirrups or shear links",
                    "anchorage/development and beam schedule",
                    "sections and bar schedule"
                ],
                "clarification_questions": ["Confirm source-backed roof beam span, supports, section and load take-down."]
            }
        ],
        "roof_system": {
            "system_type": "reinforced_concrete_beam_roof",
            "roof_level_id": "ROOF",
            "member_ids": ["BM-01"],
            "source_sheet_types": ["structural_roof_framing_plan"],
            "source_sheet_ids": ["S-S-02"],
            "identification_status": "confirmed_from_source",
            "notes": "Test fixture only: source drawing identifies a reinforced-concrete beam roof framing system."
        },
        "external_provider": {"status": "not_selected", "provider_id": None, "model_id": None},
        "data_sharing_consent": {"status": "not_granted", "transmission_permitted": False},
        "missing_inputs": sorted(missing_inputs | {"complete source-backed load cases and combinations"}),
        "clarification_questions": [
            "Which structural design standard and exact edition does the project specification select?",
            "Please confirm the slab support, thickness/system and load basis.",
        ],
        "native_mutation_permitted": False,
        "numerical_design_values_generated": False,
    }


class StructuralOrchestrationContractTests(unittest.TestCase):
    def test_bungalow_ceiling_is_not_an_intermediate_slab(self):
        request = base_request()
        result = validate_structural_calculation_request(request)
        self.assertEqual(result["status"], "PASS")
        self.assertEqual(request["project_context"]["storey_count"], 1)
        self.assertEqual(request["slab_schedule"]["ground_bearing_slab_ids"], ["GBS-01"])
        self.assertEqual(request["slab_schedule"]["suspended_floor_slab_ids"], [])
        self.assertEqual(request["slab_schedule"]["ceiling_is_structural_slab"], False)
        self.assertEqual(result["external_submission_status"], "NOT_SUBMITTED_PLANNING_ONLY")

    def test_ground_first_second_is_two_upper_storeys_and_three_occupied_levels(self):
        request = base_request()
        request["project_context"].update({
            "building_type": "multi_storey_residential",
            "storey_count": 3,
            "storeys_above_ground": 2,
            "occupied_floor_level_ids": ["L00", "L01", "L02"],
        })
        request["source_model_context"]["level_ids"] = ["L00", "L01", "L02", "ROOF"]
        suspended_ids = []
        base_missing = list(request["requested_calculations"][0]["missing_input_ids"])
        base_outputs = list(request["requested_calculations"][0]["required_outputs"])
        for level in ("L01", "L02"):
            element_id = "SUS-" + level
            suspended_ids.append(element_id)
            request["element_inventory"].append({
                "element_id": element_id,
                "element_type": "suspended_floor_slab",
                "slab_system_type": "solid",
                "slab_system_selection_basis": "confirmed_from_source",
                "level_id": level,
                "identification_status": "confirmed_from_source",
                "source_evidence": {
                    "drawing_id": "D-04",
                    "sheet_id": "S-S-04",
                    "image_sha256": sha("suspended-" + level),
                    "location": "Suspended slab layout at " + level,
                },
                "support_element_ids": ["BM-01"],
            })
            request["requested_calculations"].append({
                "calculation_id": "SLAB-" + level,
                "scope": "slab",
                "element_ids": [element_id],
                "confirmed_inputs": [],
                "request_inputs": [],
                "missing_input_ids": base_missing,
                "required_outputs": base_outputs,
                "clarification_questions": ["Confirm source-backed slab spans and loading at " + level + "."],
            })
        request["slab_schedule"]["suspended_floor_slab_ids"] = suspended_ids
        request["missing_inputs"] = sorted(
            set(request["missing_inputs"]).union(base_missing)
        )
        validated = validate_structural_calculation_request(request)
        self.assertEqual(validated["status"], "PASS")
        self.assertEqual(request["project_context"]["storeys_above_ground"], 2)
        self.assertEqual(len(request["project_context"]["occupied_floor_level_ids"]), 3)

    def test_multistorey_request_cannot_omit_an_elevated_suspended_floor(self):
        request = base_request()
        request["project_context"].update({
            "building_type": "multi_storey_residential",
            "storey_count": 2,
            "storeys_above_ground": 1,
            "occupied_floor_level_ids": ["L00", "L01"],
        })
        request["source_model_context"]["level_ids"] = ["L00", "L01", "ROOF"]
        with self.assertRaisesRegex(ValueError, "each occupied floor above ground"):
            validate_structural_calculation_request(request)


    def test_column_requires_source_confirmed_identity_and_resolved_bracing(self):
        request=base_request()
        column=next(item for item in request["element_inventory"] if item["element_type"]=="column")
        column.pop("column_identification")
        with self.assertRaisesRegex(ValueError,"column_identification"):
            validate_structural_calculation_request(request)

        request=base_request()
        column=next(item for item in request["element_inventory"] if item["element_type"]=="column")
        column["column_identification"]["bracing_class_y"]="requires_clarification"
        with self.assertRaisesRegex(ValueError,"resolve lateral bracing"):
            validate_structural_calculation_request(request)

        request=base_request()
        column=next(item for item in request["element_inventory"] if item["element_type"]=="column")
        column["column_identification"]["grid_reference"]="B/9"
        with self.assertRaisesRegex(ValueError,"grid reference"):
            validate_structural_calculation_request(request)

    def test_storey_count_must_equal_upper_storeys_plus_one(self):
        request = base_request()
        request["project_context"]["storeys_above_ground"] = 2
        with self.assertRaisesRegex(ValueError, "storey_count must equal"):
            validate_structural_calculation_request(request)

    def test_candidate_limit_is_five_storeys_above_ground(self):
        from jsonschema import Draft202012Validator
        schema = json.loads(
            (PHASE3 / "structural_calculation_request.v3.schema.json").read_text(encoding="utf-8")
        )
        request = base_request()
        request["project_context"]["storeys_above_ground"] = 6
        request["project_context"]["storey_count"] = 7
        request["project_context"]["occupied_floor_level_ids"] = [
            "L00", "L01", "L02", "L03", "L04", "L05", "L06"
        ]
        errors = list(Draft202012Validator(schema).iter_errors(request))
        self.assertTrue(errors, "Six storeys above ground must be rejected by the initial five-storey limit.")

    def test_bungalow_requires_source_confirmed_roof_system_separate_from_ceiling(self):
        request = base_request()
        request["roof_system"]["identification_status"] = "unresolved"
        with self.assertRaisesRegex(ValueError, "roof system must be identified"):
            validate_structural_calculation_request(request)

    def test_roof_member_must_be_included_in_external_calculation_request(self):
        request = base_request()
        request["requested_calculations"] = [
            calc for calc in request["requested_calculations"]
            if "BM-01" not in calc["element_ids"]
        ]
        with self.assertRaisesRegex(ValueError, "every identified roof-system member"):
            validate_structural_calculation_request(request)

    def test_framed_roof_type_must_match_source_identified_member_types(self):
        request = base_request()
        request["roof_system"]["system_type"] = "steel_truss"
        with self.assertRaisesRegex(ValueError, "trussed roof requires at least one source-confirmed truss member"):
            validate_structural_calculation_request(request)

    def test_reinforced_concrete_roof_beam_requires_roof_framing_sheet(self):
        request = base_request()
        request["roof_system"]["source_sheet_types"] = ["structural_roof_slab_plan"]
        with self.assertRaisesRegex(ValueError, "roof-system drawing sheets do not match"):
            validate_structural_calculation_request(request)

    def test_ceiling_surface_cannot_be_promoted_to_structural_element(self):
        request = base_request()
        request["element_inventory"].append({
            "element_id": "CEIL-01",
            "element_type": "other",
            "level_id": "L00",
            "identification_status": "confirmed_from_source",
            "source_evidence": {
                "drawing_id": "D-01", "sheet_id": "S-A-01",
                "image_sha256": sha("ground-plan"), "location": "Reflected ceiling plan",
            },
            "support_element_ids": [],
        })
        with self.assertRaisesRegex(ValueError, "ceiling surfaces"):
            validate_structural_calculation_request(request)

    def test_one_slab_cannot_be_counted_in_two_roles(self):
        request = base_request()
        request["slab_schedule"]["roof_slab_ids"] = ["GBS-01"]
        with self.assertRaisesRegex(ValueError, "more than one"):
            validate_structural_calculation_request(request)

    def test_structural_slab_requires_explicit_source_bound_system_family(self):
        request = base_request()
        request["element_inventory"][0].pop("slab_system_type")
        with self.assertRaisesRegex(ValueError, "slab_system_type"):
            validate_structural_calculation_request(request)

    def test_structural_slab_requires_source_or_user_selection_basis(self):
        request = base_request()
        request["element_inventory"][0].pop("slab_system_selection_basis")
        with self.assertRaisesRegex(ValueError, "slab_system_selection_basis"):
            validate_structural_calculation_request(request)

    def test_structural_slab_unresolved_family_requires_clarification(self):
        request = base_request()
        request["element_inventory"][0]["slab_system_selection_basis"] = "requires_clarification"
        with self.assertRaisesRegex(ValueError, "slab system is unresolved"):
            validate_structural_calculation_request(request)

    def test_structural_slab_system_family_must_be_supported(self):
        request = base_request()
        request["element_inventory"][0]["slab_system_type"] = "mystery_slab"
        with self.assertRaisesRegex(ValueError, "mystery_slab.*not one of|not one of.*mystery_slab"):
            validate_structural_calculation_request(request)

    def test_slab_request_cannot_target_a_column(self):
        request = base_request()
        request["requested_calculations"][0]["element_ids"] = ["COL-01"]
        with self.assertRaisesRegex(ValueError, "scope does not match"):
            validate_structural_calculation_request(request)

    def test_national_annex_is_required_for_selected_uk_eurocode_profile(self):
        request = base_request()
        request["design_basis"].update({
            "status": "selected",
            "jurisdiction": "United Kingdom",
            "code_profile_id": "uk-eurocode2-second-generation",
            "standard_title": "BS EN 1992-1-1",
            "edition": "BS EN 1992-1-1:2023",
        })
        request["missing_inputs"] = sorted(set(request["missing_inputs"]) - {"project_selected_design_code_and_exact_edition"})
        with self.assertRaisesRegex(ValueError, "National Annex"):
            validate_structural_calculation_request(request)

    def test_withdrawn_bs8110_requires_legacy_justification(self):
        request = base_request()
        request["design_basis"].update({
            "status": "selected",
            "jurisdiction": "United Kingdom",
            "code_profile_id": "uk-bs8110-legacy",
            "standard_title": "BS 8110-1",
            "edition": "BS 8110-1:1997",
        })
        request["missing_inputs"] = sorted(set(request["missing_inputs"]) - {"project_selected_design_code_and_exact_edition"})
        with self.assertRaisesRegex(ValueError, "legacy_project_justification"):
            validate_structural_calculation_request(request)

    def test_provider_consent_must_remain_not_granted(self):
        request = base_request()
        request["data_sharing_consent"] = {"status": "granted", "transmission_permitted": True}
        with self.assertRaises(ValueError):
            validate_structural_calculation_request(request)

    def test_structural_request_cannot_mutate_native_model(self):
        request = base_request()
        request["native_mutation_permitted"] = True
        with self.assertRaises(ValueError):
            validate_structural_calculation_request(request)

    def test_structural_request_cannot_generate_numerical_design_values(self):
        request = base_request()
        request["numerical_design_values_generated"] = True
        with self.assertRaises(ValueError):
            validate_structural_calculation_request(request)

    def test_foundation_scope_requires_engineer_reviewed_soil_evidence(self):
        request = base_request()
        request["element_inventory"].append({
            "element_id": "FTG-01",
            "element_type": "foundation",
            "level_id": "L00",
            "identification_status": "confirmed_from_source",
            "source_evidence": {
                "drawing_id": "D-04", "sheet_id": "S-S-03",
                "image_sha256": sha("foundation-plan"), "location": "Footing F1",
            },
            "support_element_ids": ["COL-01"],
        })
        request["requested_calculations"].append({
            "calculation_id": "FOUND-01", "scope": "foundation", "element_ids": ["FTG-01"],
            "confirmed_inputs": [], "request_inputs": [],
            "missing_input_ids": [
                "support_reactions","ground_model","groundwater","foundation_level","foundation_type",
                "settlement_criteria","geotechnical_report","load_combinations",
            ],
            "required_outputs": [
                "bearing and settlement checks","stability checks as applicable",
                "foundation reinforcement and sections",
            ],
            "clarification_questions": ["Provide the engineer-reviewed soil investigation report."],
        })
        request["missing_inputs"] = sorted(set(request["missing_inputs"]) | {
            "engineer_reviewed_source_hashed_geotechnical_report"
        })
        request["site_context"]["geotechnical_status"] = "missing"
        with self.assertRaisesRegex(ValueError, "top-level missing_inputs"):
            request["missing_inputs"].remove("engineer_reviewed_source_hashed_geotechnical_report")
            validate_structural_calculation_request(request)

    def test_selected_code_edition_must_match_versioned_profile(self):
        request = base_request()
        request["design_basis"].update({
            "status": "selected",
            "jurisdiction": "United Kingdom",
            "code_profile_id": "uk-eurocode2-second-generation",
            "standard_title": "BS EN 1992-1-1",
            "edition": "BS EN 1992-1-1:2004+A1:2014",
            "national_annex_id": "NA to BS EN 1992-1-1:2023:2026",
        })
        request["missing_inputs"] = sorted(set(request["missing_inputs"]) - {"project_selected_design_code_and_exact_edition"})
        with self.assertRaisesRegex(ValueError, "edition differs"):
            validate_structural_calculation_request(request)


if __name__ == "__main__":
    unittest.main()
