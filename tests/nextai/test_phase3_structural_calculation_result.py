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

from validate_structural_calculation_result import (
    validate_structural_calculation_result,
    _validate_rc_design_check_coverage,
    _validate_ribbed_slab_layout,
    _validate_slab_moment_results,
)


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canonical_sha(value: dict) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def request_fixture() -> dict:
    return {
        "request_status": "ready_for_user_consent",
        "data_sharing_consent": {"status": "not_granted", "transmission_permitted": False},
        "native_mutation_permitted": False,
        "numerical_design_values_generated": False,
        "request_id": "REQ-TEST-001",
        "project_context": {"project_id": "TEST-BUILDING-01"},
        "source_model_context": {
            "document_id": "NATIVE-DOC-TEST",
            "document_sha256": sha("source-model"),
            "drawing_bundle_sha256": sha("source-drawings"),
            "native_host": "revit",
            "application_version": "2027",
            "level_ids": ["L00", "L01", "ROOF"],
            "source_sheet_ids": ["S-STR-01", "S-ROOF-01"],
            "grid_ids": ["A/2", "B/2"],
        },
        "load_basis": {
            "load_combinations": [
                {"combination_id": "ULS-01"},
                {"combination_id": "SLS-01"}
            ]
        },
        "external_provider": {
            "status": "selected",
            "provider_id": "provider-test",
            "model_id": "structural-model-test",
        },
        "design_basis": {
            "code_profile_id": "test-code-profile",
            "standard_title": "Test structural standard",
            "edition": "2026 test edition",
            "national_annex_id": None,
        },
        "element_inventory": [
            {
                "element_id": "BM-01",
                "element_type": "beam",
                "level_id": "L01",
                "support_element_ids": ["COL-01"],
                "beam_stationing": {
                    "stationing_reference": "D-03 / S-S-02 beam B1 dimension string",
                    "axis_reference": "Beam B1 from Grid A/2 toward Grid B/2",
                    "beam_length_mm": 6000,
                    "supports": [
                        {
                            "support_id": "SUP-A",
                            "station_mm": 150,
                            "support_face_start_mm": 0,
                            "support_face_end_mm": 300,
                            "support_element_id": "COL-01",
                            "support_kind": "column",
                            "restraint_class": "fixed",
                            "support_reference": "Column C1 at Grid A/2",
                            "source_reference": "D-03 / S-S-02, Grid A/2"
                        },
                        {
                            "support_id": "SUP-B",
                            "station_mm": 5850,
                            "support_face_start_mm": 5700,
                            "support_face_end_mm": 6000,
                            "support_element_id": None,
                            "support_kind": "column",
                            "restraint_class": "fixed",
                            "support_reference": "Column at Grid B/2",
                            "source_reference": "D-03 / S-S-02, Grid B/2"
                        }
                    ],
                    "spans": [
                        {
                            "span_id": "SP-01",
                            "start_support_id": "SUP-A",
                            "end_support_id": "SUP-B",
                            "clear_station_start_mm": 300,
                            "clear_station_end_mm": 5700,
                            "clear_span_mm": 5400,
                            "span_type": "regular",
                            "source_reference": "D-03 / S-S-02, beam B1 clear span"
                        }
                    ]
                }
            },
            {
                "element_id": "COL-01",
                "element_type": "column",
                "level_id": "L00",
                "identification_status": "confirmed_from_source",
                "source_evidence": {
                    "drawing_id": "D-02",
                    "sheet_id": "S-STR-01",
                    "image_sha256": sha("column-source-elevation-and-schedule"),
                    "location": "Column C1, Grid A/2, Ground to First Floor",
                    "member_mark": "C1"
                },
                "support_element_ids": ["GBS-01"],
                "column_identification": {
                    "column_mark": "C1", "grid_reference": "A/2",
                    "bottom_level_id": "L00", "top_level_id": "L01",
                    "bottom_elevation_mm": 0, "top_elevation_mm": 3000, "storey_height_mm": 3000,
                    "section_shape": "rectangular", "section_width_mm": 300, "section_depth_mm": 400,
                    "orientation_degrees": 0,
                    "plan_source_sheet_id": "S-STR-01", "section_source_sheet_id": "S-STR-01",
                    "bracing_class_x": "braced", "bracing_class_y": "braced",
                    "bracing_source_sheet_id_x": "S-STR-01", "bracing_source_sheet_id_y": "S-STR-01",
                    "base_support_element_id": "GBS-01", "top_support_element_id": None,
                    "base_support_reference": "Ground support at Grid A/2",
                    "top_support_reference": "First-floor beam/wall connection at Grid A/2",
                    "section_reference": "S-STR-01, column schedule C1"
                }
            },
            {
                "element_id": "TR-01",
                "element_type": "roof_truss",
                "level_id": "ROOF",
            },
        ],
        "roof_system": {
            "system_type": "steel_truss",
            "roof_level_id": "ROOF",
            "member_ids": ["TR-01"],
            "source_sheet_types": ["structural_roof_framing_plan"],
            "source_sheet_ids": ["S-ROOF-01"],
        },
        "requested_calculations": [
            {
                "calculation_id": "CALC-BM-01",
                "element_ids": ["BM-01"],
                "required_outputs": ["beam flexure and shear checks", "top and bottom main bars", "shear links"],
            },
            {
                "calculation_id": "CALC-COL-01",
                "element_ids": ["COL-01"],
                "required_outputs": ["column axial-flexural checks", "longitudinal bars", "column ties"],
            },
            {
                "calculation_id": "CALC-TR-01",
                "scope": "roof_member",
                "element_ids": ["TR-01"],
                "required_outputs": [
                    "unit-bearing member resistance and stability checks",
                    "deflection/serviceability checks",
                    "connection/joint design and detailing",
                    "member schedule and fabrication/erection details"
                ],
            },
        ],
    }



def transmission_receipt_fixture(request: dict, result: dict) -> dict:
    return {
        "schema_version": "nextai.phase3.structural-calculation-transmission-receipt.v1",
        "receipt_id": "TX-RECEIPT-001",
        "request_id": request["request_id"],
        "request_sha256": canonical_sha(request),
        "document_sha256": request["source_model_context"]["document_sha256"],
        "drawing_bundle_sha256": request["source_model_context"]["drawing_bundle_sha256"],
        "provider_id": request["external_provider"]["provider_id"],
        "model_id": request["external_provider"]["model_id"],
        "user_authorization": {
            "status": "granted",
            "scope": "external_structural_calculation",
            "authorized_at": "2026-12-30T10:00:00Z",
            "actor_reference": "authenticated-user-session:test",
            "authorization_artifact_sha256": sha("user-approved-exact-request"),
        },
        "transmission": {
            "status": "response_received",
            "payload_sha256": canonical_sha(request),
            "sent_at": "2026-12-30T10:01:00Z",
            "received_at": "2026-12-30T10:05:00Z",
            "provider_response_sha256": result["provider_run"]["response_sha256"],
            "normalized_result_sha256": canonical_sha(result),
        },
        "native_mutation_permitted": False,
        "local_numerical_design_performed": False,
    }


def member_result(calculation_id: str, element_id: str, element_type: str, level_id: str) -> dict:
    is_beam = element_type == "beam"
    categories = (
        [
            "flexural_resistance", "shear_resistance", "torsional_resistance",
            "deflection_serviceability", "crack_control", "longitudinal_steel",
            "shear_link_diameter", "shear_link_spacing", "bar_clear_spacing", "cover_anchorage_laps",
        ] if is_beam else [
            "axial_resistance", "bending_interaction", "slenderness_x", "slenderness_y",
            "second_order_effects", "minimum_eccentricity", "shear_resistance", "longitudinal_steel",
            "transverse_reinforcement", "transverse_bar_diameter", "tie_spacing_confinement",
            "bar_clear_spacing", "cover_anchorage_laps",
        ]
    )
    not_applicable = {"torsional_resistance"} if is_beam else {"second_order_effects"}
    design_checks = [
        {
            "check_id": f"{category}-01",
            "check_category": category,
            "applicability": "not_applicable" if category in not_applicable else "applicable",
            **({"not_applicable_reason": "Not required for this source-confirmed action case."}
               if category in not_applicable else {}),
            "description": category.replace("_", " ").title() + " verification",
            "result_status": "not_evaluated" if category in not_applicable else "pass",
            "governing_combination": "ULS-01",
            "reference_clause": "Test standard clause 6.1",
            "demand_value": 0.0 if category in not_applicable else 120.0,
            "capacity_value": 0.0 if category in not_applicable else 150.0,
            "units": "kN or kNm as applicable",
            "utilisation_ratio": None if category in not_applicable else 0.8,
        }
        for category in categories
    ]
    if not is_beam:
        steel_area=8*3.141592653589793*16**2/4.0
        for check in design_checks:
            category=check["check_category"]
            if category in {"slenderness_x","slenderness_y"}:
                ratio=20.0 if category.endswith("_x") else 18.0
                check.update({"demand_value":ratio,"capacity_value":25.0,
                              "units":"dimensionless","utilisation_ratio":ratio/25.0})
            elif category=="longitudinal_steel":
                check.update({"demand_value":1200.0,"capacity_value":steel_area,
                              "units":"mm2","utilisation_ratio":1200.0/steel_area})
            elif category=="transverse_bar_diameter":
                check.update({"demand_value":8.0,"capacity_value":8.0,
                              "units":"mm","utilisation_ratio":1.0})
            elif category=="tie_spacing_confinement":
                check.update({"demand_value":150.0,"capacity_value":200.0,
                              "units":"mm","utilisation_ratio":0.75})
    return {
        "calculation_id": calculation_id,
        "element_id": element_id,
        "element_type": element_type,
        "member_mark": "B1" if is_beam else "C1",
        "level_id": level_id,
        "result_status": "complete",
        "units": "kN, kNm, mm",
        "provided_outputs": (
            ["beam flexure and shear checks", "top and bottom main bars", "shear links"]
            if is_beam else
            ["column axial-flexural checks", "longitudinal bars", "column ties"]
        ),
        "design_checks": (
            design_checks + ([
                {
                    "check_id":"bending_interaction_x-01","check_category":"bending_interaction_x",
                    "applicability":"applicable","description":"Uniaxial X-axis axial-flexural interaction",
                    "result_status":"pass","governing_combination":"ULS-01",
                    "reference_clause":"Test standard clause 6.1",
                    "demand_value":0.72,"capacity_value":1.0,"units":"dimensionless","utilisation_ratio":0.72
                },
                *[
                    {
                        "check_id":category+"-01","check_category":category,
                        "applicability":"not_applicable",
                        "not_applicable_reason":"The source-bound action classification has no Y-axis moment or biaxial action.",
                        "description":category.replace("_"," ")+" not applicable for uniaxial X action",
                        "result_status":"not_evaluated","governing_combination":"ULS-01",
                        "reference_clause":"Test standard clause 6.1",
                        "demand_value":0.0,"capacity_value":1.0,"units":"dimensionless","utilisation_ratio":None
                    }
                    for category in ("bending_interaction_y","biaxial_interaction")
                ]
            ] if not is_beam else [])
        ),
        **({
            "column_design_classification": {
                "action_state":"uniaxial_x","bracing_class_x":"braced","bracing_class_y":"braced",
                "slenderness_ratio_x":20.0,"slenderness_ratio_y":18.0,
                "slenderness_limit_x":25.0,"slenderness_limit_y":25.0,
                "slenderness_class_x":"short","slenderness_class_y":"short",
                "effective_length_factor_x":0.7,"effective_length_factor_y":0.7,
                "effective_length_x_mm":2100.0,"effective_length_y_mm":2100.0,
                "axial_force_kN":1000.0,"moment_x_kNm":80.0,"moment_y_kNm":0.0,
                "governing_combination":"ULS-01",
                "effective_length_reference_x":"Test effective-length method X",
                "effective_length_reference_y":"Test effective-length method Y",
                "slenderness_reference_x":"Test standard clause 6.1",
                "slenderness_reference_y":"Test standard clause 6.1",
                "action_source_reference":"S-STR-01, Column C1 action schedule"
            }
        } if not is_beam else {}),
        "reinforcement_detailing": {
            "main_bar_groups": [
                {
                    "face": "top",
                    "direction": "longitudinal",
                    "bar_mark": ("B1-T" if is_beam else "C1-M"),
                    "bar_diameter_mm": 16,
                    "spacing_mm": 150,
                    "quantity": 4,
                    "zone": "support zone" if is_beam else "full column height",
                    **({"zone_type": "hogging_support"} if is_beam else {}),
                    **({} if is_beam else {"face": "perimeter", "bar_positions_mm": [
                        {"x_mm": -109, "y_mm": -159}, {"x_mm": 109, "y_mm": -159},
                        {"x_mm": 109, "y_mm": 159}, {"x_mm": -109, "y_mm": 159},
                    ]}),
                },
                {
                    "face": "bottom",
                    "direction": "longitudinal",
                    "bar_mark": ("B1-B" if is_beam else "C1-M2"),
                    "bar_diameter_mm": 16,
                    "spacing_mm": 150,
                    "quantity": 4,
                    "zone": "span zone" if is_beam else "full column height",
                    **({"zone_type": "sagging_span"} if is_beam else {}),
                    **({} if is_beam else {"face": "perimeter", "bar_positions_mm": [
                        {"x_mm": 0, "y_mm": -159}, {"x_mm": 109, "y_mm": 0},
                        {"x_mm": 0, "y_mm": 159}, {"x_mm": -109, "y_mm": 0},
                    ]}),
                },
            ],
            "distribution_bar_groups": [],
            "shear_link_tie_groups": [
                {
                    "bar_mark": "B1-L" if is_beam else "C1-T",
                    "bar_diameter_mm": 8,
                    "spacing_mm": 150,
                    "quantity": 12 if is_beam else 20,
                    "link_type": "stirrup" if is_beam else "column_tie",
                    "zone": "end zones" if is_beam else "confinement zone",
                    **({"span_id": "SP-01", "zone_start_mm": 300, "zone_end_mm": 5700} if is_beam else {}),
                    **({} if is_beam else {
                        "tie_shape": "rectangular_closed",
                        "transverse_leg_count": 4,
                        "cross_tie_count": 2,
                        "zone_start_mm": 0,
                        "zone_end_mm": 3000,
                        "tie_centerline_path_mm": [
                            {"x_mm": -121, "y_mm": -171},
                            {"x_mm": 121, "y_mm": -171},
                            {"x_mm": 121, "y_mm": 171},
                            {"x_mm": -121, "y_mm": 171},
                            {"x_mm": -121, "y_mm": -171},
                        ],
                    }),
                }
            ],
            "cover_mm": 25,
            "anchorage_and_lap_details": ["See approved detail D-01."],
            "section_detail_ids": ["D-01"],
            "bar_schedule_ids": ["BBS-01"],
            "column_cage_layout": None if is_beam else {
                "section_shape": "rectangular",
                "section_width_mm": 300,
                "section_depth_mm": 400,
                "coordinate_system": "member_local_section_axes_origin_at_centroid",
                "section_geometry_source_reference": "S-STR-01, column schedule C1",
                "section_orientation_degrees": 0,
            },
            "cantilever_detail": None,
        },
        "connection_detailing": None,
        **({
            "beam_reinforcement_zones": [
                {
                    "zone_id": "SPAN-SP-01-BOTTOM",
                    "zone_type": "sagging_span",
                    "face": "bottom",
                    "span_id": "SP-01",
                    "station_start_mm": 300,
                    "station_end_mm": 5700,
                    "bar_marks": ["B1-B"],
                    "link_bar_marks": [],
                    "design_check_ids": ["flexural_resistance-01"],
                    "source_reference": "D-03 / S-S-02, beam B1 span"
                },
                {
                    "zone_id": "SUP-SUP-A-TOP",
                    "zone_type": "hogging_support",
                    "face": "top",
                    "support_id": "SUP-A",
                    "station_start_mm": 0,
                    "station_end_mm": 450,
                    "bar_marks": ["B1-T"],
                    "link_bar_marks": [],
                    "design_check_ids": ["flexural_resistance-01"],
                    "source_reference": "D-03 / S-S-02, Grid A/2 support"
                },
                {
                    "zone_id": "SUP-SUP-B-TOP",
                    "zone_type": "hogging_support",
                    "face": "top",
                    "support_id": "SUP-B",
                    "station_start_mm": 5550,
                    "station_end_mm": 6000,
                    "bar_marks": ["B1-T"],
                    "link_bar_marks": [],
                    "design_check_ids": ["flexural_resistance-01"],
                    "source_reference": "D-03 / S-S-02, Grid B/2 support"
                },
                {
                    "zone_id": "SHEAR-SP-01",
                    "zone_type": "shear_link_zone",
                    "face": "not_applicable",
                    "span_id": "SP-01",
                    "station_start_mm": 300,
                    "station_end_mm": 5700,
                    "bar_marks": [],
                    "link_bar_marks": ["B1-L"],
                    "design_check_ids": ["shear_resistance-01"],
                    "source_reference": "D-03 / S-S-02, beam B1 link zoning"
                }
            ]
        } if is_beam else {}),
    }


def framed_roof_member_result() -> dict:
    return {
        "calculation_id": "CALC-TR-01",
        "element_id": "TR-01",
        "element_type": "roof_truss",
        "member_mark": "TR1",
        "level_id": "ROOF",
        "result_status": "complete",
        "units": "kN, kNm, mm",
        "provided_outputs": [
            "unit-bearing member resistance and stability checks",
            "deflection/serviceability checks",
            "connection/joint design and detailing",
            "member schedule and fabrication/erection details",
        ],
        "design_checks": [
            {
                "check_id": "TR-ULS-01",
                "check_category": "member_resistance",
                "applicability": "applicable",
                "description": "Truss member resistance and buckling stability check",
                "result_status": "pass",
                "governing_combination": "ULS-01",
                "reference_clause": "Test standard clause 7.1",
                "demand_value": 120.0,
                "capacity_value": 150.0,
                "units": "kN",
                "utilisation_ratio": 0.8,
            },
            {
                "check_id": "TR-SLS-01",
                "check_category": "serviceability",
                "applicability": "applicable",
                "description": "Roof truss deflection and serviceability check",
                "result_status": "pass",
                "governing_combination": "SLS-01",
                "reference_clause": "Test standard clause 7.2",
                "demand_value": 12.0,
                "capacity_value": 18.0,
                "units": "mm",
                "utilisation_ratio": 0.67,
            },
        ],
        "reinforcement_detailing": None,
        "connection_detailing": {
            "material_specification": "Project-selected structural steel grade",
            "section_profile": "Source-bound truss member section profile",
            "connection_groups": [
                {
                    "connection_id": "TR1-J01",
                    "connection_type": "bolted",
                    "fastener_or_weld_specification": "As specified in the approved calculation output",
                    "design_check_ids": ["TR-ULS-01"],
                    "detail_id": "TR-DET-01",
                    "fabrication_notes": "Fabricate to the reviewed member and connection schedule.",
                }
            ],
            "fabrication_schedule_ids": ["TR-FAB-01"],
            "section_detail_ids": ["TR-DET-01"],
        },
    }


def result_fixture(request: dict | None = None) -> dict:
    request = request or request_fixture()
    return {
        "schema_version": "nextai.phase3.structural-calculation-result.v2",
        "result_id": "RESULT-TEST-001",
        "result_status": "complete_and_independently_reviewed",
        "request_binding": {
            "request_id": request["request_id"],
            "project_id": request["project_context"]["project_id"],
            "document_sha256": request["source_model_context"]["document_sha256"],
            "drawing_bundle_sha256": request["source_model_context"]["drawing_bundle_sha256"],
            "request_sha256": canonical_sha(request),
        },
        "provider_run": {
            "provider_id": request["external_provider"]["provider_id"],
            "model_id": request["external_provider"]["model_id"],
            "run_id": "RUN-001",
            "model_version": "1.0",
            "calculation_software": "Independent structural solver",
            "calculation_software_version": "1.0",
            "method_statement": "Calculation method stated by the selected provider.",
            "generated_at": "2026-12-30T12:00:00Z",
            "response_sha256": sha("provider-response"),
        },
        "design_basis": request["design_basis"].copy(),
        "roof_system": request["roof_system"].copy(),
        "member_results": [
            member_result("CALC-BM-01", "BM-01", "beam", "L01"),
            member_result("CALC-COL-01", "COL-01", "column", "L00"),
            framed_roof_member_result(),
        ],
        "drawing_package": {
            "sheet_register": [
                {
                    "sheet_id": "S-STR-01",
                    "sheet_type": sheet_type,
                    "level_id": "L00",
                    "status": "present",
                    "source_or_output_reference": "reviewed structural drawing package",
                }
                for sheet_type in (
                    "structural_foundation_plan",
                    "structural_column_layout",
                    "structural_beam_framing_plan",
                    "structural_slab_layout",
                    "structural_reinforcement_details",
                    "structural_sections_and_details",
                    "structural_bar_bending_schedule",
                    "structural_general_notes",
                    "structural_roof_framing_plan",
                )
            ],
            "bar_bending_schedule": [
                {
                    "bar_mark": "B1-T", "element_id": "BM-01", "bar_type": "top",
                    "diameter_mm": 16, "cut_length_mm": 4200, "quantity": 4,
                    "shape_reference": "Straight top main bar",
                },
                {
                    "bar_mark": "B1-B", "element_id": "BM-01", "bar_type": "bottom",
                    "diameter_mm": 16, "cut_length_mm": 3900, "quantity": 4,
                    "shape_reference": "Straight bottom main bar",
                },
                {
                    "bar_mark": "B1-L", "element_id": "BM-01", "bar_type": "stirrup",
                    "diameter_mm": 8, "cut_length_mm": 1450, "quantity": 12,
                    "shape_reference": "Closed beam stirrup",
                },
                {
                    "bar_mark": "C1-M", "element_id": "COL-01", "bar_type": "main",
                    "diameter_mm": 16, "cut_length_mm": 3000, "quantity": 4,
                    "shape_reference": "Straight column main bar",
                },
                {
                    "bar_mark": "C1-M2", "element_id": "COL-01", "bar_type": "main",
                    "diameter_mm": 16, "cut_length_mm": 3000, "quantity": 4,
                    "shape_reference": "Straight column main bar group 2",
                },
                {
                    "bar_mark": "C1-T", "element_id": "COL-01", "bar_type": "tie",
                    "diameter_mm": 8, "cut_length_mm": 900, "quantity": 20,
                    "shape_reference": "Closed column tie",
                },
            ],
            "artifact_hashes": [sha("structural-drawing-pdf")],
        },
        "independent_review": {
            "status": "approved",
            "reviewer_name": "Independent reviewer",
            "reviewer_qualification": "Registered structural engineer",
            "registration_reference": "TEST-REG-001",
            "jurisdiction": "Test jurisdiction",
            "reviewed_at": "2026-12-30T13:00:00Z",
            "review_artifact_sha256": sha("signed-review-artifact"),
            "review_comments": "Reviewed for schema and test purposes.",
        },
        "native_mutation_permitted": False,
        "native_execution_authorized": False,
    }


class StructuralCalculationResultTests(unittest.TestCase):
    def test_complete_request_bound_result_and_review_passes_for_drawing_plan_preparation_only(self):
        request = request_fixture()
        result = result_fixture(request)
        validated = validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))
        self.assertEqual(validated["status"], "PASS")
        self.assertEqual(validated["member_result_count"], 3)
        self.assertEqual(validated["independent_review"], "APPROVED_HASH_BOUND")
        self.assertTrue(validated["drawing_plan_preparation_permitted"])
        self.assertFalse(validated["native_mutation_permitted"])
        self.assertFalse(validated["native_execution_authorized"])
        self.assertFalse(validated["local_structural_calculation_performed"])

    def test_framed_roof_requires_external_member_stability_and_connection_outputs(self):
        request = request_fixture()
        result = result_fixture(request)
        truss = result["member_results"][2]
        self.assertEqual(truss["element_type"], "roof_truss")
        self.assertIsNone(truss["reinforcement_detailing"])
        self.assertIsNotNone(truss["connection_detailing"])
        validated = validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))
        self.assertEqual(validated["status"], "PASS")

        result["member_results"][2]["connection_detailing"] = None
        with self.assertRaisesRegex(ValueError, "framed roof member requires external connection"):
            validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))

    def test_framed_roof_without_deflection_or_stability_check_is_rejected(self):
        request = request_fixture()
        result = result_fixture(request)
        result["member_results"][2]["design_checks"] = [
            check for check in result["member_results"][2]["design_checks"]
            if "deflection" not in check["description"].lower()
        ]
        with self.assertRaisesRegex(ValueError, "deflection/serviceability"):
            validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))

        result = result_fixture(request)
        result["member_results"][2]["design_checks"] = [
            check for check in result["member_results"][2]["design_checks"]
            if "resistance" not in check["description"].lower()
            and "stability" not in check["description"].lower()
            and "buckling" not in check["description"].lower()
        ]
        # Keep the connection package internally consistent so this test reaches
        # the intended missing resistance/stability gate rather than failing on
        # a dangling reference to the deliberately removed check.
        result["member_results"][2]["connection_detailing"]["connection_groups"][0]["design_check_ids"] = ["TR-SLS-01"]
        with self.assertRaisesRegex(ValueError, "resistance/stability"):
            validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))

    def test_external_roof_classification_must_match_the_request(self):
        request = request_fixture()
        result = result_fixture(request)
        result["roof_system"]["system_type"] = "timber_truss"
        with self.assertRaisesRegex(ValueError, "roof-system classification/provenance differs"):
            validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))

    def test_missing_requested_member_result_is_rejected(self):
        request = request_fixture()
        result = result_fixture(request)
        result["member_results"].pop()
        with self.assertRaisesRegex(ValueError, "omits requested structural members"):
            validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))

    def test_provider_model_or_code_edition_mismatch_is_rejected(self):
        request = request_fixture()
        result = result_fixture(request)
        result["provider_run"]["model_id"] = "different-model"
        with self.assertRaisesRegex(ValueError, "provider/model"):
            validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))

        result = result_fixture(request)
        result["design_basis"]["edition"] = "different edition"
        with self.assertRaisesRegex(ValueError, "code basis"):
            validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))

    def test_missing_external_calculation_output_is_rejected(self):
        request = request_fixture()
        result = result_fixture(request)
        result["member_results"][0]["provided_outputs"].remove("shear links")
        with self.assertRaisesRegex(ValueError, "omits requested outputs"):
            validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))

    def test_beam_top_bottom_and_shear_link_details_are_required(self):
        request = request_fixture()
        result = result_fixture(request)
        result["member_results"][0]["reinforcement_detailing"]["shear_link_tie_groups"] = []
        with self.assertRaisesRegex(ValueError, "beam top/bottom bars and shear links"):
            validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))

        result = result_fixture(request)
        result["member_results"][0]["reinforcement_detailing"]["main_bar_groups"] = [
            result["member_results"][0]["reinforcement_detailing"]["main_bar_groups"][0]
        ]
        with self.assertRaisesRegex(ValueError, "beam top/bottom bars"):
            validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))




    def test_beam_zones_require_source_support_and_span_station_references(self):
        request = request_fixture()
        result = result_fixture(request)
        beam = result["member_results"][0]
        self.assertEqual(len(beam["beam_reinforcement_zones"]), 4)
        validate_structural_calculation_result(
            result, request, transmission_receipt_fixture(request, result)
        )

        bad = result_fixture(request)
        bad["member_results"][0]["beam_reinforcement_zones"][0]["span_id"] = "SP-UNKNOWN"
        with self.assertRaisesRegex(ValueError, "unknown source span"):
            validate_structural_calculation_result(
                bad, request, transmission_receipt_fixture(request, bad)
            )

        bad = result_fixture(request)
        bad["member_results"][0]["beam_reinforcement_zones"][1]["support_id"] = "SUP-UNKNOWN"
        with self.assertRaisesRegex(ValueError, "unknown source support"):
            validate_structural_calculation_result(
                bad, request, transmission_receipt_fixture(request, bad)
            )

        bad = result_fixture(request)
        bad["member_results"][0]["beam_reinforcement_zones"][0]["station_end_mm"] = 5600
        with self.assertRaisesRegex(ValueError, "must cover the measured clear span"):
            validate_structural_calculation_result(
                bad, request, transmission_receipt_fixture(request, bad)
            )

        bad = result_fixture(request)
        bad["member_results"][0]["reinforcement_detailing"]["shear_link_tie_groups"][0]["zone_end_mm"] = 5600
        with self.assertRaisesRegex(ValueError, "does not match its measured link-group stations"):
            validate_structural_calculation_result(
                bad, request, transmission_receipt_fixture(request, bad)
            )

    def test_beam_stationing_clear_span_must_reconcile_to_support_faces(self):
        request = request_fixture()
        request["element_inventory"][0]["beam_stationing"]["spans"][0]["clear_span_mm"] = 5200
        result = result_fixture(request)
        with self.assertRaisesRegex(ValueError, "clear span does not reconcile"):
            validate_structural_calculation_result(
                result, request, transmission_receipt_fixture(request, result)
            )

    def test_beam_reinforcement_groups_must_retain_support_and_span_semantics(self):
        request = request_fixture()
        result = result_fixture(request)
        top, bottom = result["member_results"][0]["reinforcement_detailing"]["main_bar_groups"]
        self.assertEqual(top["zone_type"], "hogging_support")
        self.assertEqual(bottom["zone_type"], "sagging_span")

        result = result_fixture(request)
        result["member_results"][0]["reinforcement_detailing"]["main_bar_groups"][0]["zone_type"] = "sagging_span"
        with self.assertRaisesRegex(ValueError, "top beam bars must be assigned"):
            validate_structural_calculation_result(
                result, request, transmission_receipt_fixture(request, result)
            )

        result = result_fixture(request)
        result["member_results"][0]["reinforcement_detailing"]["main_bar_groups"][1]["zone_type"] = "other"
        with self.assertRaisesRegex(ValueError, "bottom-face sagging-span"):
            validate_structural_calculation_result(
                result, request, transmission_receipt_fixture(request, result)
            )

    def test_column_tie_path_rejects_self_intersection(self):
        request = request_fixture()
        result = result_fixture(request)
        tie = result["member_results"][1]["reinforcement_detailing"]["shear_link_tie_groups"][0]
        tie["tie_centerline_path_mm"] = [
            {"x_mm": -121, "y_mm": -171},
            {"x_mm": 121, "y_mm": 171},
            {"x_mm": 121, "y_mm": -171},
            {"x_mm": -121, "y_mm": 171},
            {"x_mm": -121, "y_mm": -171},
        ]
        with self.assertRaisesRegex(ValueError, "self-intersects"):
            validate_structural_calculation_result(
                result, request, transmission_receipt_fixture(request, result)
            )

    def test_column_cage_requires_bar_positions_matching_each_group_quantity(self):
        request = request_fixture()
        result = result_fixture(request)
        result["member_results"][1]["reinforcement_detailing"]["main_bar_groups"][0]["bar_positions_mm"].pop()
        with self.assertRaisesRegex(ValueError, "position count must equal"):
            validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))

    def test_column_cage_rejects_overlapping_or_out_of_core_bar_positions(self):
        request = request_fixture()
        result = result_fixture(request)
        groups = result["member_results"][1]["reinforcement_detailing"]["main_bar_groups"]
        groups[1]["bar_positions_mm"][0] = dict(groups[0]["bar_positions_mm"][0])
        with self.assertRaisesRegex(ValueError, "duplicate longitudinal bar coordinates"):
            validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))

        result = result_fixture(request)
        result["member_results"][1]["reinforcement_detailing"]["main_bar_groups"][0]["bar_positions_mm"][0] = {
            "x_mm": 145, "y_mm": 190
        }
        with self.assertRaisesRegex(ValueError, "outside the cover/tie-bounded"):
            validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))

    def test_column_tie_path_must_be_closed_and_cover_bounded(self):
        request = request_fixture()
        result = result_fixture(request)
        tie = result["member_results"][1]["reinforcement_detailing"]["shear_link_tie_groups"][0]
        tie["tie_centerline_path_mm"][-1]["x_mm"] = -110
        with self.assertRaisesRegex(ValueError, "must be a closed section path"):
            validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))

        result = result_fixture(request)
        tie = result["member_results"][1]["reinforcement_detailing"]["shear_link_tie_groups"][0]
        tie["zone_end_mm"] = 0
        with self.assertRaisesRegex(ValueError, "zone_end_mm"):
            validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))

        result = result_fixture(request)
        tie = result["member_results"][1]["reinforcement_detailing"]["shear_link_tie_groups"][0]
        tie["tie_centerline_path_mm"][1]["x_mm"] = 135
        with self.assertRaisesRegex(ValueError, "tie path exceeds the cover-bounded section"):
            validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))



    def test_column_drawing_identity_section_and_bracing_must_match_result(self):
        request=request_fixture()
        result=result_fixture(request)
        validate_structural_calculation_result(result,request,transmission_receipt_fixture(request,result))

        bad=request_fixture()
        bad["element_inventory"][1]["column_identification"]["grid_reference"]="B/9"
        result_bad=result_fixture(bad)
        with self.assertRaisesRegex(ValueError,"grid reference"):
            validate_structural_calculation_result(
                result_bad,bad,transmission_receipt_fixture(bad,result_bad)
            )

        bad=request_fixture()
        bad["element_inventory"][1]["column_identification"]["bracing_class_x"]="unbraced"
        result_bad=result_fixture(bad)
        with self.assertRaisesRegex(ValueError,"bracing result conflicts"):
            validate_structural_calculation_result(result_bad,bad,transmission_receipt_fixture(bad,result_bad))

        bad=request_fixture()
        result_bad=result_fixture(bad)
        result_bad["member_results"][1]["reinforcement_detailing"]["column_cage_layout"]["section_width_mm"]=350
        with self.assertRaisesRegex(ValueError,"cage dimensions/orientation"):
            validate_structural_calculation_result(result_bad,bad,transmission_receipt_fixture(bad,result_bad))

    def test_column_short_slender_class_and_second_order_disposition_reconcile(self):
        request=request_fixture()
        result=result_fixture(request)
        column=result["member_results"][1]
        column["column_design_classification"]["slenderness_ratio_x"]=30.0
        column["column_design_classification"]["slenderness_class_x"]="short"
        column["design_checks"][2]["demand_value"]=30.0
        column["design_checks"][2]["utilisation_ratio"]=30.0/25.0
        with self.assertRaisesRegex(ValueError,"short/slender class"):
            validate_structural_calculation_result(result,request,transmission_receipt_fixture(request,result))

        result=result_fixture(request)
        column=result["member_results"][1]
        column["column_design_classification"]["slenderness_ratio_x"]=30.0
        column["column_design_classification"]["slenderness_class_x"]="slender"
        column["design_checks"][2]["demand_value"]=30.0
        column["design_checks"][2]["utilisation_ratio"]=30.0/25.0
        with self.assertRaisesRegex(ValueError,"second-order effects check"):
            validate_structural_calculation_result(result,request,transmission_receipt_fixture(request,result))

    def test_column_action_state_requires_matching_axis_interaction_checks(self):
        request=request_fixture()
        result=result_fixture(request)
        column=result["member_results"][1]
        column["column_design_classification"]["action_state"]="biaxial"
        column["column_design_classification"]["moment_y_kNm"]=25.0
        with self.assertRaisesRegex(ValueError,"active column action axis"):
            validate_structural_calculation_result(result,request,transmission_receipt_fixture(request,result))

    def test_column_longitudinal_steel_check_must_match_actual_provided_bar_area(self):
        request=request_fixture()
        result=result_fixture(request)
        check=next(
            item for item in result["member_results"][1]["design_checks"]
            if item["check_category"]=="longitudinal_steel"
        )
        check["capacity_value"]-=100.0
        check["utilisation_ratio"]=check["demand_value"]/check["capacity_value"]
        with self.assertRaisesRegex(ValueError,"actual provided bar area"):
            validate_structural_calculation_result(result,request,transmission_receipt_fixture(request,result))

    def test_column_cage_layout_is_required_only_for_columns(self):
        request = request_fixture()
        result = result_fixture(request)
        result["member_results"][1]["reinforcement_detailing"]["column_cage_layout"] = None
        with self.assertRaisesRegex(ValueError, "column_cage_layout"):
            validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))

    def test_column_ties_and_main_bars_are_required(self):
        request = request_fixture()
        result = result_fixture(request)
        result["member_results"][1]["reinforcement_detailing"]["shear_link_tie_groups"] = []
        with self.assertRaisesRegex(ValueError, "column main bars and ties"):
            validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))

    def test_failed_or_unchecked_design_check_blocks_drawing_translation(self):
        request = request_fixture()
        result = result_fixture(request)
        result["member_results"][0]["design_checks"][0]["result_status"] = "not_evaluated"
        with self.assertRaisesRegex(ValueError, "failed or unchecked design check"):
            validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))

    def test_column_requires_each_family_specific_design_check(self):
        request = request_fixture()
        result = result_fixture(request)
        checks = result["member_results"][1]["design_checks"]
        result["member_results"][1]["design_checks"] = [
            item for item in checks if item["check_category"] != "slenderness_y"
        ]
        with self.assertRaisesRegex(ValueError, "column design check coverage incomplete.*slenderness_y"):
            validate_structural_calculation_result(
                result, request, transmission_receipt_fixture(request, result)
            )

    def test_mandatory_column_check_cannot_be_waived_as_not_applicable(self):
        request = request_fixture()
        result = result_fixture(request)
        axial = next(
            item for item in result["member_results"][1]["design_checks"]
            if item["check_category"] == "axial_resistance"
        )
        axial["applicability"] = "not_applicable"
        axial["result_status"] = "not_evaluated"
        axial["not_applicable_reason"] = "Test-only attempted waiver."
        with self.assertRaisesRegex(ValueError, "mandatory design check cannot be marked not applicable"):
            validate_structural_calculation_result(
                result, request, transmission_receipt_fixture(request, result)
            )

    def test_not_applicable_check_requires_explicit_reason(self):
        request = request_fixture()
        result = result_fixture(request)
        torsion = next(
            item for item in result["member_results"][0]["design_checks"]
            if item["check_category"] == "torsional_resistance"
        )
        torsion.pop("not_applicable_reason")
        with self.assertRaisesRegex(ValueError, "not-applicable check requires"):
            validate_structural_calculation_result(
                result, request, transmission_receipt_fixture(request, result)
            )

    def test_design_check_utilisation_must_match_demand_over_capacity(self):
        request = request_fixture()
        result = result_fixture(request)
        check = result["member_results"][0]["design_checks"][0]
        check["capacity_value"] = 100.0
        with self.assertRaisesRegex(ValueError, "does not reconcile to demand/capacity"):
            validate_structural_calculation_result(
                result, request, transmission_receipt_fixture(request, result)
            )

    def test_slab_check_matrix_requires_both_directions_and_explicit_punching_disposition(self):
        categories = [
            "flexural_resistance_x", "flexural_resistance_y", "shear_resistance",
            "punching_shear", "deflection_serviceability", "crack_control",
            "main_reinforcement", "distribution_reinforcement", "bar_clear_spacing",
            "cover_anchorage_laps",
        ]
        checks = []
        for category in categories:
            not_applicable = category == "punching_shear"
            row = {
                "check_id": category + "-01",
                "check_category": category,
                "applicability": "not_applicable" if not_applicable else "applicable",
                "description": category,
                "result_status": "not_evaluated" if not_applicable else "pass",
                "governing_combination": "ULS-01",
                "reference_clause": "Selected code method reference",
                "demand_value": 0.0 if not_applicable else 120.0,
                "capacity_value": 0.0 if not_applicable else 150.0,
                "units": "kN, kNm, mm",
                "utilisation_ratio": None if not_applicable else 0.8,
            }
            if not_applicable:
                row["not_applicable_reason"] = "No column support perimeter exists in this source-confirmed panel."
            checks.append(row)
        _validate_rc_design_check_coverage("suspended_floor_slab", "SLAB-01", checks, "solid")
        no_flexure = [dict(row) for row in checks]
        for row in no_flexure:
            if row["check_category"] in {"flexural_resistance_x", "flexural_resistance_y"}:
                row["applicability"] = "not_applicable"
                row["result_status"] = "not_evaluated"
                row["not_applicable_reason"] = "Attempted to waive both principal directions."
                row["demand_value"] = 0.0
                row["capacity_value"] = 0.0
                row["utilisation_ratio"] = None
        with self.assertRaisesRegex(ValueError, "governing principal flexural design direction"):
            _validate_rc_design_check_coverage("suspended_floor_slab", "SLAB-01", no_flexure, "solid")
        incomplete = [row for row in checks if row["check_category"] != "flexural_resistance_y"]
        with self.assertRaisesRegex(ValueError, "slab design check coverage incomplete.*flexural_resistance_y"):
            _validate_rc_design_check_coverage("suspended_floor_slab", "SLAB-01", incomplete, "solid")

    def test_flat_waffle_and_ribbed_slab_require_their_family_specific_checks(self):
        base_categories = [
            "flexural_resistance_x", "flexural_resistance_y", "shear_resistance",
            "punching_shear", "deflection_serviceability", "crack_control",
            "main_reinforcement", "distribution_reinforcement", "bar_clear_spacing",
            "cover_anchorage_laps",
        ]
        system_categories = {
            "flat": ["slab_column_integrity"],
            "waffle": [
                "topping_flexure", "rib_flexure_x", "rib_flexure_y",
                "rib_shear_x", "rib_shear_y", "rib_topping_interface",
            ],
            "ribbed": ["topping_flexure", "rib_flexure_x", "rib_shear_x"],
        }
        for system, extra in system_categories.items():
            checks = []
            for category in base_categories + extra:
                checks.append({
                    "check_id": category + "-01",
                    "check_category": category,
                    "applicability": "applicable",
                    "description": category,
                    "result_status": "pass",
                    "governing_combination": "ULS-01",
                    "reference_clause": "Selected method clause",
                    "demand_value": 100.0,
                    "capacity_value": 125.0,
                    "units": "kN/kNm/mm as applicable",
                    "utilisation_ratio": 0.8,
                })
            if system == "ribbed":
                # The actual rib direction is determined from geometry later.
                # This category-only contract must also receive explicit N/A
                # records for the unused principal axis.
                for category in ("rib_flexure_y", "rib_shear_y"):
                    checks.append({
                        "check_id": category + "-NA-01",
                        "check_category": category,
                        "applicability": "not_applicable",
                        "description": category + " is not the primary rib direction",
                        "result_status": "not_evaluated",
                        "not_applicable_reason": "No source-confirmed rib set exists in the orthogonal direction.",
                    })
            _validate_rc_design_check_coverage(
                "suspended_floor_slab", "SLAB-" + system.upper(), checks, system
            )
            missing_category = extra[-1]
            incomplete = [row for row in checks if row["check_category"] != missing_category]
            with self.assertRaisesRegex(ValueError, "slab design check coverage incomplete"):
                _validate_rc_design_check_coverage(
                    "suspended_floor_slab", "SLAB-" + system.upper(), incomplete, system
                )




    def _two_way_slab_moment_fixture(self):
        bars = [
            {"bar_mark":"MX-POS-B","direction":"X","face":"bottom","zone_type":"sagging_span"},
            {"bar_mark":"MX-NEG-T","direction":"X","face":"top","zone_type":"hogging_support"},
            {"bar_mark":"MY-POS-B","direction":"Y","face":"bottom","zone_type":"sagging_span"},
            {"bar_mark":"MY-NEG-T","direction":"Y","face":"top","zone_type":"hogging_support"},
        ]
        components = [
            ("MX+","X","positive","span","bottom","MIDSPAN-X",None,"MX-POS-B",12.0,"CK-MX-POS"),
            ("MX-","X","negative","support","top","SUPPORT-X","GRID-A","MX-NEG-T",15.0,"CK-MX-NEG"),
            ("MY+","Y","positive","span","bottom","MIDSPAN-Y",None,"MY-POS-B",10.0,"CK-MY-POS"),
            ("MY-","Y","negative","support","top","SUPPORT-Y","GRID-1","MY-NEG-T",14.0,"CK-MY-NEG"),
        ]
        moments, checks = [], []
        for cid,direction,sign,region,face,location,support,mark,value,check_id in components:
            moments.append({
                "component_id":cid,"direction":direction,"moment_sign":sign,
                "analysis_region":region,"tension_face":face,
                "moment_value_kNm_per_m":value,"units":"kNm/m",
                "governing_combination":"ULS-01","design_check_id":check_id,
                "location_reference":location,
                **({"support_reference":support} if support else {}),
                "reinforcement_bar_marks":[mark],
            })
            checks.append({
                "check_id":check_id,"check_category":"flexural_resistance_"+direction.lower(),
                "applicability":"applicable","description":cid+" flexural resistance",
                "result_status":"pass","governing_combination":"ULS-01",
                "reference_clause":"Test-only clause","demand_value":value,
                "capacity_value":value*1.25,"units":"kNm/m","utilisation_ratio":0.8,
            })
        member={
            "element_id":"SLAB-01","element_type":"suspended_floor_slab",
            "slab_system_type":"solid","slab_moment_results":moments,
            "design_checks":checks,"reinforcement_detailing":{"main_bar_groups":bars},
        }
        source={"element_type":"suspended_floor_slab","slab_system_type":"solid","slab_behaviour":"two_way"}
        request={"load_basis":{"load_combinations":[{"combination_id":"ULS-01"}]}}
        return source,member,request

    def test_two_way_slab_requires_all_four_signed_directional_moment_components(self):
        source,member,request=self._two_way_slab_moment_fixture()
        _validate_slab_moment_results(source,member,request)
        self.assertEqual(
            {(row["direction"],row["moment_sign"]) for row in member["slab_moment_results"]},
            {("X","positive"),("X","negative"),("Y","positive"),("Y","negative")},
        )
        bad={**member,"slab_moment_results":member["slab_moment_results"][:-1]}
        with self.assertRaisesRegex(ValueError,"y_negative"):
            _validate_slab_moment_results(source,bad,request)

    def test_two_way_slab_moment_rejects_wrong_face_or_direction_bar_mapping(self):
        source,member,request=self._two_way_slab_moment_fixture()
        member["slab_moment_results"][0]["reinforcement_bar_marks"]=["MX-NEG-T"]
        with self.assertRaisesRegex(ValueError,"matching direction, tension face and zone"):
            _validate_slab_moment_results(source,member,request)
        source,member,request=self._two_way_slab_moment_fixture()
        member["reinforcement_detailing"]["main_bar_groups"][0]["direction"]="Y"
        with self.assertRaisesRegex(ValueError,"matching direction, tension face and zone"):
            _validate_slab_moment_results(source,member,request)

    def test_two_way_slab_moment_must_bind_to_source_combination_and_design_check(self):
        source,member,request=self._two_way_slab_moment_fixture()
        member["slab_moment_results"][0]["governing_combination"]="ULS-99"
        with self.assertRaisesRegex(ValueError,"absent from the source-bound request"):
            _validate_slab_moment_results(source,member,request)
        source,member,request=self._two_way_slab_moment_fixture()
        member["slab_moment_results"][0]["moment_value_kNm_per_m"]=13.0
        with self.assertRaisesRegex(ValueError,"does not reconcile"):
            _validate_slab_moment_results(source,member,request)

    def test_one_way_slab_requires_both_signs_on_main_axis_and_orthogonal_na(self):
        source,member,request=self._two_way_slab_moment_fixture()
        source={"element_type":"suspended_floor_slab","slab_system_type":"solid",
                "slab_behaviour":"one_way","main_span_direction":"Y"}
        member["slab_moment_results"]=[row for row in member["slab_moment_results"] if row["direction"]=="Y"]
        member["design_checks"]=[
            check for check in member["design_checks"]
            if check["check_category"]!="flexural_resistance_x"
        ]
        member["design_checks"].append({
            "check_id":"CK-FLEX-X-NA","check_category":"flexural_resistance_x",
            "applicability":"not_applicable","not_applicable_reason":"Source-confirmed support conditions.",
            "description":"Orthogonal flexure not applicable","result_status":"not_evaluated",
            "governing_combination":"ULS-01","reference_clause":"Test-only clause",
            "demand_value":0,"capacity_value":0,"units":"kNm/m","utilisation_ratio":None,
        })
        _validate_slab_moment_results(source,member,request)



    def test_cantilever_without_backspan_requires_negative_root_moment_only(self):
        source, member, request = self._two_way_slab_moment_fixture()
        source = {
            "element_type": "suspended_floor_slab",
            "slab_system_type": "solid",
            "slab_behaviour": "cantilever",
            "main_span_direction": "X",
            "cantilever_backspan_status": "none",
        }
        member["slab_moment_results"] = [
            row for row in member["slab_moment_results"]
            if row["direction"] == "X" and row["moment_sign"] == "negative"
        ]
        member["design_checks"] = [
            check for check in member["design_checks"]
            if check["check_category"] != "flexural_resistance_y"
        ]
        member["design_checks"].append({
            "check_id":"CK-FLEX-Y-NA","check_category":"flexural_resistance_y",
            "applicability":"not_applicable","not_applicable_reason":"Source-confirmed one-way cantilever.",
            "description":"Orthogonal flexure not applicable","result_status":"not_evaluated",
            "governing_combination":"ULS-01","reference_clause":"Test-only clause",
            "demand_value":0,"capacity_value":0,"units":"kNm/m","utilisation_ratio":None,
        })
        _validate_slab_moment_results(source, member, request)

        source["cantilever_backspan_status"] = "confirmed"
        with self.assertRaisesRegex(ValueError, "x_positive"):
            _validate_slab_moment_results(source, member, request)

    def _rib_layout_fixture(self, system="waffle", primary_direction="X"):
        directions = ["X", "Y"] if system == "waffle" else [primary_direction]
        ribs, zones, groups, checks = [], [], [], []
        for direction in directions:
            lower = direction.lower()
            transverse = [800, 2400, 4000] if direction == "X" else [750, 2250, 3750, 5250]
            pitch = 1600 if direction == "X" else 1500
            rib_id = "RIB-" + direction
            ribs.append({
                "rib_set_id": rib_id, "direction": direction, "rib_count": len(transverse),
                "centreline_transverse_positions_mm": transverse, "nominal_spacing_mm": pitch,
                "rib_width_mm": 150, "rib_overall_depth_mm": 400, "run_start_mm": 0,
                "run_end_mm": 6000 if direction == "X" else 4800,
                "void_former_type": "rectangular",
                "void_former_width_mm": 1400 if direction == "X" else 1300,
                "void_former_depth_mm": 250, "source_reference": "S-101 section " + direction,
            })
            zone_id = "SUP-" + direction
            shear_id = "RIB-SHEAR-" + direction
            moment_id = "FLEX-" + direction
            zone_type = "column_band" if system == "waffle" and direction == "Y" else "beam_support_band"
            zone = {
                "zone_id": zone_id, "rib_set_id": rib_id, "direction": direction,
                "zone_type": zone_type, "support_reference": "Grid " + direction,
                "start_station_mm": 0, "end_station_mm": 300, "shear_check_id": shear_id,
                "support_reinforcement_required": True,
                "support_moment_sign": "negative_hogging" if direction == "X" else "positive_sagging",
                "support_moment_check_id": moment_id, "source_reference": "S-101 support plan",
            }
            if zone_type == "column_band":
                zone["punching_check_id"] = "PUNCH-1"
            zones.append(zone)

            active = system == "waffle" or direction == primary_direction
            for check_id, category in [
                (shear_id, "rib_shear_" + lower),
                ("RIB-FLEX-" + direction, "rib_flexure_" + lower),
                (moment_id, "flexural_resistance_" + lower),
            ]:
                checks.append({
                    "check_id": check_id, "check_category": category,
                    "applicability": "applicable" if active else "not_applicable",
                    "result_status": "pass" if active else "not_evaluated",
                    **({} if active else {"not_applicable_reason": "Not the selected primary rib direction."}),
                })
            groups.extend([
                {
                    "face": "bottom", "direction": direction, "bar_mark": "SPAN-" + direction,
                    "bar_diameter_mm": 16, "spacing_mm": 150, "quantity": 4,
                    "zone": "span", "zone_type": "rib_span", "rib_set_id": rib_id,
                },
                {
                    "face": "top" if direction == "X" else "bottom",
                    "direction": direction, "bar_mark": "SUPPORT-" + direction,
                    "bar_diameter_mm": 16, "spacing_mm": 150, "quantity": 4,
                    "zone": zone_id, "zone_type": "rib_support",
                    "rib_set_id": rib_id, "support_zone_id": zone_id,
                },
            ])

        for direction in ("X", "Y"):
            active = system == "waffle" or direction == primary_direction
            checks.append({
                "check_id": "P-FLEX-" + direction,
                "check_category": "flexural_resistance_" + direction.lower(),
                "applicability": "applicable" if active else "not_applicable",
                "result_status": "pass" if active else "not_evaluated",
                **({} if active else {"not_applicable_reason": "Not the selected primary rib direction."}),
            })
            if not active:
                checks.extend([
                    {
                        "check_id": "RIB-FLEX-NA-" + direction,
                        "check_category": "rib_flexure_" + direction.lower(),
                        "applicability": "not_applicable",
                        "result_status": "not_evaluated",
                        "not_applicable_reason": "No rib set exists in this orthogonal direction.",
                    },
                    {
                        "check_id": "RIB-SHEAR-NA-" + direction,
                        "check_category": "rib_shear_" + direction.lower(),
                        "applicability": "not_applicable",
                        "result_status": "not_evaluated",
                        "not_applicable_reason": "No rib set exists in this orthogonal direction.",
                    },
                ])
        if system == "waffle":
            checks.append({
                "check_id": "PUNCH-1", "check_category": "punching_shear",
                "applicability": "applicable", "result_status": "pass",
            })
        detail = {
            "slab_layout_geometry": {
                "panel_id": "PANEL-01", "panel_span_x_mm": 6000, "panel_span_y_mm": 4800,
                "coordinate_system": "panel_local_xy_origin_at_lower_left",
                "source_reference": "S-101", "topping_thickness_mm": 120,
                "topping_material_reference": "Concrete schedule reference",
                "rib_sets": ribs, "support_zones": zones,
            },
            "main_bar_groups": groups,
            "distribution_bar_groups": [
                {"zone_type": "topping", "direction": "X"},
                {"zone_type": "topping", "direction": "Y"},
            ],
        }
        return detail, checks

    def test_waffle_requires_measured_two_way_ribs_topping_and_support_detail(self):
        detail, checks = self._rib_layout_fixture("waffle")
        _validate_ribbed_slab_layout("waffle", "SLAB-W1", detail, checks)

        bad = {**detail, "slab_layout_geometry": {**detail["slab_layout_geometry"]}}
        bad["slab_layout_geometry"]["rib_sets"] = [
            rib for rib in bad["slab_layout_geometry"]["rib_sets"] if rib["direction"] == "X"
        ]
        with self.assertRaisesRegex(ValueError, "both X and Y directions"):
            _validate_ribbed_slab_layout("waffle", "SLAB-W1", bad, checks)

        bad, checks = self._rib_layout_fixture("waffle")
        bad["slab_layout_geometry"]["rib_sets"][0]["centreline_transverse_positions_mm"] = [800, 2300, 4000]
        with self.assertRaisesRegex(ValueError, "do not reconcile to nominal spacing"):
            _validate_ribbed_slab_layout("waffle", "SLAB-W1", bad, checks)

        bad, checks = self._rib_layout_fixture("waffle")
        bad["distribution_bar_groups"] = [{"zone_type": "topping", "direction": "X"}]
        with self.assertRaisesRegex(ValueError, "topping requires explicit reinforcement groups"):
            _validate_ribbed_slab_layout("waffle", "SLAB-W1", bad, checks)

        bad, checks = self._rib_layout_fixture("waffle")
        bad["main_bar_groups"] = [
            group for group in bad["main_bar_groups"] if group.get("support_zone_id") != "SUP-X"
        ]
        with self.assertRaisesRegex(ValueError, "missing its correctly faced rib support bars"):
            _validate_ribbed_slab_layout("waffle", "SLAB-W1", bad, checks)

        bad, checks = self._rib_layout_fixture("waffle")
        bad["slab_layout_geometry"]["support_zones"][0]["shear_check_id"] = "P-FLEX-Y"
        with self.assertRaisesRegex(ValueError, "passed rib shear check"):
            _validate_ribbed_slab_layout("waffle", "SLAB-W1", bad, checks)

    def test_ribbed_slab_uses_measured_primary_direction_not_a_hardcoded_axis(self):
        for direction in ("X", "Y"):
            detail, checks = self._rib_layout_fixture("ribbed", direction)
            _validate_ribbed_slab_layout("ribbed", "SLAB-R1", detail, checks)

    def test_slab_result_requires_source_bound_system_identity(self):
        checks = []
        with self.assertRaisesRegex(ValueError, "source-bound slab_system_type"):
            _validate_rc_design_check_coverage(
                "suspended_floor_slab", "SLAB-UNKNOWN", checks, None
            )

    def test_independent_engineer_approval_and_hash_are_mandatory(self):
        request = request_fixture()
        result = result_fixture(request)
        result["independent_review"]["status"] = "pending"
        with self.assertRaisesRegex(ValueError, "not approved"):
            validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))

        result = result_fixture(request)
        result["independent_review"]["review_artifact_sha256"] = ""
        with self.assertRaises(ValueError):
            validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))

    def test_native_mutation_is_never_authorized_by_a_calculation_result(self):
        request = request_fixture()
        result = result_fixture(request)
        result["native_execution_authorized"] = True
        with self.assertRaises(ValueError):
            validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))

    def test_cantilever_requires_anchorage_backspan_and_deflection_check(self):
        request = request_fixture()
        request["element_inventory"][0]["element_type"] = "suspended_floor_slab"
        request["element_inventory"][0].pop("beam_stationing", None)
        request["element_inventory"][0]["slab_system_type"] = "solid"
        request["element_inventory"][0]["slab_system_selection_basis"] = "user_selected"
        request["element_inventory"][0]["slab_behaviour"] = "cantilever"
        request["element_inventory"][0]["main_span_direction"] = "X"
        request["element_inventory"][0]["cantilever_backspan_status"] = "confirmed"
        request["load_basis"] = {"load_combinations": [{"combination_id": "ULS-01"}]}
        request["requested_calculations"][0]["required_outputs"] = [
            "cantilever geometry", "top reinforcement", "deflection check"
        ]
        result = result_fixture(request)
        slab = result["member_results"][0]
        slab["element_type"] = "suspended_floor_slab"
        slab.pop("beam_reinforcement_zones", None)
        slab["slab_system_type"] = "solid"
        slab["structural_role"] = "cantilever balcony"
        slab["provided_outputs"] = request["requested_calculations"][0]["required_outputs"]
        slab_categories = [
            "flexural_resistance_x", "flexural_resistance_y", "shear_resistance",
            "punching_shear", "deflection_serviceability", "crack_control",
            "main_reinforcement", "distribution_reinforcement", "bar_clear_spacing",
            "cover_anchorage_laps",
        ]
        slab["design_checks"] = [
            {
                "check_id": f"{category}-SLAB-01",
                "check_category": category,
                "applicability": "not_applicable" if category in {"flexural_resistance_y", "punching_shear"} else "applicable",
                **({"not_applicable_reason": "The source-confirmed cantilever panel has no action/support condition requiring this check."}
                   if category in {"flexural_resistance_y", "punching_shear"} else {}),
                "description": category.replace("_", " ").title(),
                "result_status": "not_evaluated" if category in {"flexural_resistance_y", "punching_shear"} else "pass",
                "governing_combination": "ULS-01",
                "reference_clause": "Test standard clause 6.1",
                "demand_value": 0.0 if category in {"flexural_resistance_y", "punching_shear"} else 120.0,
                "capacity_value": 0.0 if category in {"flexural_resistance_y", "punching_shear"} else 150.0,
                "units": "kN, kNm or mm as applicable",
                "utilisation_ratio": None if category in {"flexural_resistance_y", "punching_shear"} else 0.8,
            }
            for category in slab_categories
        ]
        for bar_group in slab["reinforcement_detailing"]["main_bar_groups"]:
            bar_group["direction"] = "X"
        slab["design_checks"] = [
            check for check in slab["design_checks"]
            if check["check_category"] != "flexural_resistance_x"
        ]
        slab["design_checks"].extend([
            {
                "check_id": "CANTILEVER-MX-POS-CHECK",
                "check_category": "flexural_resistance_x",
                "applicability": "applicable",
                "description": "Positive backspan flexural resistance",
                "result_status": "pass",
                "governing_combination": "ULS-01",
                "reference_clause": "Test standard clause 6.1",
                "demand_value": 40.0,
                "capacity_value": 50.0,
                "units": "kNm/m",
                "utilisation_ratio": 0.8,
            },
            {
                "check_id": "CANTILEVER-MX-NEG-CHECK",
                "check_category": "flexural_resistance_x",
                "applicability": "applicable",
                "description": "Negative cantilever root flexural resistance",
                "result_status": "pass",
                "governing_combination": "ULS-01",
                "reference_clause": "Test standard clause 6.1",
                "demand_value": 120.0,
                "capacity_value": 150.0,
                "units": "kNm/m",
                "utilisation_ratio": 0.8,
            },
        ])
        slab["slab_moment_results"] = [
            {
                "component_id": "CANTILEVER-MX-POS",
                "direction": "X",
                "moment_sign": "positive",
                "analysis_region": "span",
                "tension_face": "bottom",
                "moment_value_kNm_per_m": 40.0,
                "units": "kNm/m",
                "governing_combination": "ULS-01",
                "design_check_id": "CANTILEVER-MX-POS-CHECK",
                "location_reference": "Backspan midspan behind Grid A/1",
                "reinforcement_bar_marks": ["B1-B"],
            },
            {
                "component_id": "CANTILEVER-MX-NEG",
                "direction": "X",
                "moment_sign": "negative",
                "analysis_region": "support",
                "tension_face": "top",
                "moment_value_kNm_per_m": 120.0,
                "units": "kNm/m",
                "governing_combination": "ULS-01",
                "design_check_id": "CANTILEVER-MX-NEG-CHECK",
                "location_reference": "Cantilever root, Grid A/1",
                "support_reference": "Grid A/1",
                "reinforcement_bar_marks": ["B1-T"],
            },
        ]
        slab["reinforcement_detailing"]["cantilever_detail"] = {
            "free_edge_reference": "Grid A/1 free edge",
            "support_condition": "continuous into backspan",
            "backspan_mm": 1800,
            "anchorage_reference": "Detail D-07",
            "deflection_check_id": "SLS-DEF-01",
        }
        slab["reinforcement_detailing"]["distribution_bar_groups"] = [
            {
                "face": "bottom", "direction": "Y", "bar_mark": "S1-D",
                "bar_diameter_mm": 10, "spacing_mm": 200, "quantity": 10, "zone": "distribution"
            }
        ]
        result["drawing_package"]["bar_bending_schedule"].append({
            "bar_mark": "S1-D", "element_id": "BM-01", "bar_type": "distribution",
            "diameter_mm": 10, "cut_length_mm": 1800, "quantity": 10,
            "shape_reference": "Straight cantilever distribution bar",
        })
        next(
            check for check in slab["design_checks"]
            if check["check_category"] == "deflection_serviceability"
        )["description"] = "Cantilever deflection/serviceability check"
        validated = validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))
        self.assertEqual(validated["status"], "PASS")

        result["member_results"][0]["reinforcement_detailing"]["cantilever_detail"] = None
        with self.assertRaisesRegex(ValueError, "cantilever support, backspan"):
            validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))



    def test_bar_bending_schedule_covers_every_reinforcement_group_and_matches_member_data(self):
        request = request_fixture()
        result = result_fixture(request)
        result["drawing_package"]["bar_bending_schedule"] = [
            bar for bar in result["drawing_package"]["bar_bending_schedule"]
            if bar["bar_mark"] != "B1-L"
        ]
        with self.assertRaisesRegex(ValueError, "omits reinforcement bar marks.*B1-L"):
            validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))

        result = result_fixture(request)
        result["drawing_package"]["bar_bending_schedule"][0]["diameter_mm"] = 20
        with self.assertRaisesRegex(ValueError, "diameter differs from reinforcement group"):
            validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))

        result = result_fixture(request)
        result["drawing_package"]["bar_bending_schedule"][0]["element_id"] = "COL-01"
        with self.assertRaisesRegex(ValueError, "element binding differs"):
            validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))

        result = result_fixture(request)
        result["drawing_package"]["bar_bending_schedule"][0]["quantity"] = 8
        with self.assertRaisesRegex(ValueError, "quantity differs from reinforcement group"):
            validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))

    def test_structural_reinforcement_bbs_and_general_notes_sheets_are_mandatory(self):
        request = request_fixture()
        for missing_sheet in (
            "structural_reinforcement_details",
            "structural_bar_bending_schedule",
            "structural_general_notes",
        ):
            result = result_fixture(request)
            result["drawing_package"]["sheet_register"] = [
                item for item in result["drawing_package"]["sheet_register"]
                if item["sheet_type"] != missing_sheet
            ]
            with self.subTest(missing_sheet=missing_sheet):
                with self.assertRaisesRegex(ValueError, "lacks sheet-register entry"):
                    validate_structural_calculation_result(result, request, transmission_receipt_fixture(request, result))


    def test_external_result_requires_a_separate_user_authorization_and_transmission_receipt(self):
        request = request_fixture()
        result = result_fixture(request)
        receipt = transmission_receipt_fixture(request, result)
        validated = validate_structural_calculation_result(result, request, receipt)
        self.assertEqual(validated["transmission_receipt_id"], receipt["receipt_id"])
        self.assertEqual(validated["transmission_receipt_sha256"], canonical_sha(receipt))

        with self.assertRaisesRegex(ValueError, "transmission receipt schema failed"):
            validate_structural_calculation_result(result, request, {})

    def test_transmission_receipt_rejects_request_provider_and_response_mismatch(self):
        request = request_fixture()
        result = result_fixture(request)
        receipt = transmission_receipt_fixture(request, result)
        receipt["request_sha256"] = "0" * 64
        with self.assertRaisesRegex(ValueError, "request_sha256 does not match"):
            validate_structural_calculation_result(result, request, receipt)

        receipt = transmission_receipt_fixture(request, result)
        receipt["provider_id"] = "different-provider"
        with self.assertRaisesRegex(ValueError, "provider_id does not match"):
            validate_structural_calculation_result(result, request, receipt)

        receipt = transmission_receipt_fixture(request, result)
        receipt["transmission"]["provider_response_sha256"] = sha("different-response")
        with self.assertRaisesRegex(ValueError, "response hash does not match"):
            validate_structural_calculation_result(result, request, receipt)

        receipt = transmission_receipt_fixture(request, result)
        result["provider_run"]["model_version"] = "tampered-after-receipt"
        with self.assertRaisesRegex(ValueError, "normalized-result hash does not match"):
            validate_structural_calculation_result(result, request, receipt)

    def test_transmission_receipt_requires_authorization_before_send_and_response_after_send(self):
        request = request_fixture()
        result = result_fixture(request)
        receipt = transmission_receipt_fixture(request, result)
        receipt["user_authorization"]["authorized_at"] = "2026-12-30T10:02:00Z"
        with self.assertRaisesRegex(ValueError, "cannot precede explicit user authorization"):
            validate_structural_calculation_result(result, request, receipt)

        receipt = transmission_receipt_fixture(request, result)
        receipt["transmission"]["received_at"] = "2026-12-30T10:00:00Z"
        with self.assertRaisesRegex(ValueError, "cannot precede transmission"):
            validate_structural_calculation_result(result, request, receipt)

    def test_incomplete_request_cannot_be_sent_even_with_a_consent_receipt(self):
        request = request_fixture()
        request["request_status"] = "requires_clarification"
        result = result_fixture(request)
        receipt = transmission_receipt_fixture(request, result)
        with self.assertRaisesRegex(ValueError, "only a complete structural request"):
            validate_structural_calculation_result(result, request, receipt)


    def test_structural_links_and_ties_require_reported_quantities(self):
        request = request_fixture()
        result = result_fixture(request)
        del result["member_results"][0]["reinforcement_detailing"]["shear_link_tie_groups"][0]["quantity"]
        with self.assertRaisesRegex(ValueError, "structural calculation result schema failed"):
            validate_structural_calculation_result(
                result, request, transmission_receipt_fixture(request, result)
            )

    def test_bar_bending_schedule_rejects_unreferenced_or_wrong_bar_type(self):
        request = request_fixture()
        result = result_fixture(request)
        result["drawing_package"]["bar_bending_schedule"].append({
            "bar_mark": "UNUSED-99", "element_id": "BM-01", "bar_type": "main",
            "diameter_mm": 12, "cut_length_mm": 1000, "quantity": 2,
            "shape_reference": "Unreferenced bar",
        })
        with self.assertRaisesRegex(ValueError, "marks absent from member reinforcement groups"):
            validate_structural_calculation_result(
                result, request, transmission_receipt_fixture(request, result)
            )

        result = result_fixture(request)
        result["drawing_package"]["bar_bending_schedule"][0]["bar_type"] = "tie"
        with self.assertRaisesRegex(ValueError, "bar_type conflicts with reinforcement group"):
            validate_structural_calculation_result(
                result, request, transmission_receipt_fixture(request, result)
            )


    def test_external_transmission_gate_rejects_unsafe_request_draft_flags(self):
        request = request_fixture()
        result = result_fixture(request)
        request["native_mutation_permitted"] = True
        receipt = transmission_receipt_fixture(request, result)
        with self.assertRaisesRegex(ValueError, "must never permit native mutation"):
            validate_structural_calculation_result(result, request, receipt)

        request = request_fixture()
        result = result_fixture(request)
        request["numerical_design_values_generated"] = True
        receipt = transmission_receipt_fixture(request, result)
        with self.assertRaisesRegex(ValueError, "must not generate local numerical"):
            validate_structural_calculation_result(result, request, receipt)

if __name__ == "__main__":
    unittest.main()
