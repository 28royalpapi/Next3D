from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[2]
PHASE3 = ROOT / "training" / "nextai" / "operator_phase3"
if str(PHASE3) not in sys.path:
    sys.path.insert(0, str(PHASE3))
if str(ROOT / "tests" / "nextai") not in sys.path:
    sys.path.insert(0, str(ROOT / "tests" / "nextai"))

from compile_structural_bimcraft_reinforcement_layout import (
    compile_structural_bimcraft_reinforcement_layout,
    canonical_sha256,
)
from test_phase3_structural_calculation_result import (
    request_fixture,
    result_fixture,
    transmission_receipt_fixture,
)


UPSTREAM_COMMIT = "e589172ce701d087185d8e83b665591dda675a1f"


def sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _refresh_reviewed_layout(request, result, receipt, layout):
    receipt = transmission_receipt_fixture(request, result)
    layout["source_binding"]["result_sha256"] = canonical_sha256(result)
    layout["source_binding"]["transmission_receipt_sha256"] = canonical_sha256(receipt)
    layout["independent_review"]["reviewed_layout_sha256"] = canonical_sha256({
        key: value for key, value in layout.items() if key != "independent_review"
    })
    return receipt


def beam_case():
    request = request_fixture()
    result = result_fixture(request)
    beam = result["member_results"][0]
    groups = beam["reinforcement_detailing"]
    groups["main_bar_groups"][0]["zone"] = "full_member"
    groups["main_bar_groups"][1]["zone"] = "full_member"
    # Four bars across a 300 mm rectangular section, with 25 mm cover,
    # 8 mm stirrups and 16 mm main bars, give a BIMCraft row pitch of 218/3 mm.
    row_spacing = 218.0 / 3.0
    groups["main_bar_groups"][0]["spacing_mm"] = row_spacing
    groups["main_bar_groups"][1]["spacing_mm"] = row_spacing
    groups["shear_link_tie_groups"][0]["zone"] = "full_member"
    bbs = {row["bar_mark"]: row for row in result["drawing_package"]["bar_bending_schedule"]}
    bbs["B1-T"]["cut_length_mm"] = 1700
    bbs["B1-B"]["cut_length_mm"] = 1700
    bbs["B1-T"]["shape_reference"] = "Straight top beam bar"
    bbs["B1-B"]["shape_reference"] = "Straight bottom beam bar"
    bbs["B1-L"]["cut_length_mm"] = 1450
    bbs["B1-L"]["shape_reference"] = "Closed rectangular beam stirrup"

    receipt = transmission_receipt_fixture(request, result)
    target_member = {
        "source_element_id": "BM-01",
        "native_host_id": "BIMCRAFT-BEAM-0001",
        "native_member_kind": "beam",
        "geometry_sha256": sha("beam geometry 01"),
        "geometry": {
            "shape": "rectangular",
            "length_mm": 1700,
            "width_mm": 300,
            "depth_mm": 541,
        },
    }
    manifest = {
        "schema_version": "nextai.bimcraft.readonly-model-manifest.v1",
        "application": "BIMCraft",
        "upstream_commit": UPSTREAM_COMMIT,
        "document_id": "BC-DOC-01",
        "document_sha256": sha("bimcraft project"),
        "source_model_document_sha256": request["source_model_context"]["document_sha256"],
        "drawing_bundle_sha256": request["source_model_context"]["drawing_bundle_sha256"],
        "members": [target_member],
    }
    layout = {
        "schema_version": "nextai.phase3.structural-bimcraft-reinforcement-layout.v1",
        "layout_id": "LAYOUT-01",
        "status": "complete_and_independently_reviewed",
        "source_binding": {
            "request_id": request["request_id"],
            "request_sha256": canonical_sha256(request),
            "result_id": result["result_id"],
            "result_sha256": canonical_sha256(result),
            "transmission_receipt_sha256": canonical_sha256(receipt),
            "provider_id": request["external_provider"]["provider_id"],
            "model_id": request["external_provider"]["model_id"],
            "provider_run_id": result["provider_run"]["run_id"],
            "source_document_sha256": request["source_model_context"]["document_sha256"],
            "drawing_bundle_sha256": request["source_model_context"]["drawing_bundle_sha256"],
        },
        "bimcraft_target": {
            "application": "BIMCraft",
            "upstream_commit": UPSTREAM_COMMIT,
            "document_id": manifest["document_id"],
            "document_sha256": manifest["document_sha256"],
            "source_model_document_sha256": manifest["source_model_document_sha256"],
            "drawing_bundle_sha256": manifest["drawing_bundle_sha256"],
            "model_manifest_sha256": canonical_sha256(manifest),
        },
        "independent_review": {
            "status": "approved",
            "reviewer_name": "Independent structural reviewer",
            "reviewer_qualification": "Registered structural engineer",
            "registration_reference": "REG-TEST-001",
            "jurisdiction": "Test jurisdiction",
            "reviewed_at": "2026-12-31T00:00:00Z",
            "review_artifact_sha256": sha("layout approval"),
            "reviewed_layout_sha256": "",
        },
        "member_layouts": [{
            "calculation_id": "CALC-BM-01",
            "result_element_id": "BM-01",
            "native_host_id": target_member["native_host_id"],
            "native_host_kind": "beam",
            "native_host_geometry_sha256": target_member["geometry_sha256"],
            "native_geometry": copy.deepcopy(target_member["geometry"]),
            "parameters": {
                "cover": {"top": 25, "bottom": 25, "sides": 25},
                "grade": "B500B",
                "grade_stirrup": "B500B",
                "bottom": {"count": 4, "diameter": 16},
                "top": {"count": 4, "diameter": 16},
                "stirrup": {"diameter": 8, "spacing": 150},
                "anchor": {"start": 0, "end": 0},
            },
            "bar_group_bindings": [
                {
                    "bar_mark": "B1-T", "native_layer": "top", "parameter_pointer": "/top",
                    "native_shape_class": "straight_beam_top", "expected_quantity": 4,
                    "expected_diameter_mm": 16, "expected_spacing_mm": row_spacing,
                    "expected_cut_length_mm": 1700, "expected_shape_reference": "Straight top beam bar",
                },
                {
                    "bar_mark": "B1-B", "native_layer": "bottom", "parameter_pointer": "/bottom",
                    "native_shape_class": "straight_beam_bottom", "expected_quantity": 4,
                    "expected_diameter_mm": 16, "expected_spacing_mm": row_spacing,
                    "expected_cut_length_mm": 1700, "expected_shape_reference": "Straight bottom beam bar",
                },
                {
                    "bar_mark": "B1-L", "native_layer": "stirrup", "parameter_pointer": "/stirrup",
                    "native_shape_class": "closed_rectangular_stirrup", "expected_quantity": 12,
                    "expected_diameter_mm": 8, "expected_spacing_mm": 150,
                    "expected_cut_length_mm": 1450, "expected_shape_reference": "Closed rectangular beam stirrup",
                },
            ],
        }],
        "native_mutation_permitted": False,
        "native_execution_authorized": False,
    }
    layout["independent_review"]["reviewed_layout_sha256"] = canonical_sha256({
        key: value for key, value in layout.items() if key != "independent_review"
    })
    return request, result, receipt, layout, manifest


class StructuralBimCraftReinforcementLayoutTests(unittest.TestCase):
    def test_reviewed_rectangular_beam_compiles_to_non_authorizing_native_proposal(self):
        request, result, receipt, layout, manifest = beam_case()
        proposal = compile_structural_bimcraft_reinforcement_layout(request, result, receipt, layout, manifest)
        self.assertEqual(proposal["status"], "READY_FOR_NATIVE_HOST_USER_APPROVAL")
        self.assertEqual(proposal["supported_member_count"], 1)
        self.assertFalse(proposal["native_mutation_permitted"])
        self.assertFalse(proposal["native_execution_authorized"])
        self.assertFalse(proposal["local_structural_calculation_performed"])
        self.assertEqual(proposal["unsupported_scope_not_compiled"], ["COL-01", "TR-01"])
        native = proposal["native_command_proposals"][0]
        self.assertEqual(native["command"], "reinforce")
        self.assertEqual(native["parameters"]["host"], "BIMCRAFT-BEAM-0001")
        self.assertEqual(native["parameters"]["bottom"], {"count": 4, "diameter": 16})
        self.assertEqual(native["parameters"]["top"], {"count": 4, "diameter": 16})
        self.assertEqual(native["parameters"]["stirrup"], {"diameter": 8, "spacing": 150})
        self.assertEqual(native["post_action_verification"]["required_commands"], ["rebar_detail", "steel_list"])
        self.assertTrue(native["post_action_verification"]["rollback_required_on_any_mismatch"])

    def test_changed_external_result_is_rejected_even_when_layout_reviewer_hash_is_recomputed(self):
        request, result, receipt, layout, manifest = beam_case()
        result["provider_run"]["model_version"] = "changed-after-review"
        # Keep the receipt internally consistent with the modified provider
        # result, while deliberately retaining the stale result hash in the
        # independently reviewed layout. The compiler must then reject the
        # result-to-layout binding, not merely the earlier receipt mismatch.
        receipt = transmission_receipt_fixture(request, result)
        layout["source_binding"]["transmission_receipt_sha256"] = canonical_sha256(receipt)
        layout["independent_review"]["reviewed_layout_sha256"] = canonical_sha256({
            key: value for key, value in layout.items() if key != "independent_review"
        })
        with self.assertRaisesRegex(ValueError, "result_sha256"):
            compile_structural_bimcraft_reinforcement_layout(request, result, receipt, layout, manifest)

    def test_bimcraft_document_or_member_geometry_change_is_rejected(self):
        request, result, receipt, layout, manifest = beam_case()
        manifest["members"][0]["geometry"]["depth_mm"] += 50
        with self.assertRaisesRegex(ValueError, "model_manifest_sha256"):
            compile_structural_bimcraft_reinforcement_layout(request, result, receipt, layout, manifest)

    def test_layout_review_and_native_authority_are_separate(self):
        request, result, receipt, layout, manifest = beam_case()
        layout["independent_review"]["status"] = "pending"
        with self.assertRaises(ValueError):
            compile_structural_bimcraft_reinforcement_layout(request, result, receipt, layout, manifest)
        request, result, receipt, layout, manifest = beam_case()
        layout["native_execution_authorized"] = True
        layout["independent_review"]["reviewed_layout_sha256"] = canonical_sha256({
            key: value for key, value in layout.items() if key != "independent_review"
        })
        with self.assertRaises(ValueError):
            compile_structural_bimcraft_reinforcement_layout(request, result, receipt, layout, manifest)

    def test_zoned_support_span_or_non_uniform_stirrup_patterns_are_blocked(self):
        for mutate in ("main", "links"):
            request, result, receipt, layout, manifest = beam_case()
            if mutate == "main":
                result["member_results"][0]["reinforcement_detailing"]["main_bar_groups"][0]["zone"] = "support zone"
            else:
                result["member_results"][0]["reinforcement_detailing"]["shear_link_tie_groups"][0]["zone"] = "end zones"
            receipt = transmission_receipt_fixture(request, result)
            layout["source_binding"]["result_sha256"] = canonical_sha256(result)
            layout["source_binding"]["transmission_receipt_sha256"] = canonical_sha256(receipt)
            layout["independent_review"]["reviewed_layout_sha256"] = canonical_sha256({
                key: value for key, value in layout.items() if key != "independent_review"
            })
            with self.subTest(mutate=mutate), self.assertRaisesRegex(ValueError, "zoned|uniform"):
                compile_structural_bimcraft_reinforcement_layout(request, result, receipt, layout, manifest)

    def test_pinned_bimcraft_symmetric_end_stirrup_zones_match_native_station_positions_and_bbs(self):
        request, result, receipt, layout, manifest = beam_case()
        link = result["member_results"][0]["reinforcement_detailing"]["shear_link_tie_groups"][0]
        link["end_zones"] = {"length_mm": 400, "spacing_mm": 100}
        link["quantity"] = 15
        bbs = next(row for row in result["drawing_package"]["bar_bending_schedule"] if row["bar_mark"] == "B1-L")
        bbs["quantity"] = 15
        layout["member_layouts"][0]["parameters"]["stirrup"]["ends"] = {"length": 400, "spacing": 100}
        binding = next(item for item in layout["member_layouts"][0]["bar_group_bindings"] if item["bar_mark"] == "B1-L")
        binding["expected_quantity"] = 15
        receipt = _refresh_reviewed_layout(request, result, receipt, layout)

        proposal = compile_structural_bimcraft_reinforcement_layout(request, result, receipt, layout, manifest)
        native = proposal["native_command_proposals"][0]
        self.assertEqual(native["parameters"]["stirrup"]["ends"], {"length": 400, "spacing": 100})
        stirrup = next(item for item in native["expected_readback_groups"] if item["native_layer"] == "stirrup")
        expected_positions = [29.0, 129.0, 229.0, 329.0, 429.0,
                              569.333333, 709.666667, 850.0, 990.333333, 1130.666667,
                              1271.0, 1371.0, 1471.0, 1571.0, 1671.0]
        self.assertEqual(stirrup["expected_quantity"], 15)
        self.assertEqual(stirrup["expected_station_positions_mm"], [round(value, 6) for value in expected_positions])
        self.assertEqual(
            [item["expected_quantity"] for item in stirrup["expected_native_rebar_detail_sets"]],
            [5, 5, 5],
        )
        self.assertEqual(
            [item["expected_spacing_mm"] for item in stirrup["expected_native_rebar_detail_sets"]],
            [100.0, 140.333333, 100.0],
        )
        self.assertEqual(stirrup["expected_detail_cut_stations_mm"], [229.0, 850.0, 1471.0])
        self.assertEqual(stirrup["expected_symmetric_end_zones"], {
            "length_mm": 400.0, "maximum_spacing_mm": 100.0,
        })
        self.assertIn("rebar_detail.views[].sets[].mark/layer/diameter/count/spacing/length/ids",
                      native["post_action_verification"]["must_match"])
        self.assertIn("rebar_detail.views[].stations", native["post_action_verification"]["must_match"])
        self.assertTrue(native["post_action_verification"]["individual_bar_coordinate_readback_pending"])

    def test_bimcraft_end_zone_spacing_must_match_the_reviewed_structural_result(self):
        request, result, receipt, layout, manifest = beam_case()
        link = result["member_results"][0]["reinforcement_detailing"]["shear_link_tie_groups"][0]
        link["end_zones"] = {"length_mm": 400, "spacing_mm": 100}
        link["quantity"] = 15
        bbs = next(row for row in result["drawing_package"]["bar_bending_schedule"] if row["bar_mark"] == "B1-L")
        bbs["quantity"] = 15
        layout["member_layouts"][0]["parameters"]["stirrup"]["ends"] = {"length": 400, "spacing": 125}
        binding = next(item for item in layout["member_layouts"][0]["bar_group_bindings"] if item["bar_mark"] == "B1-L")
        binding["expected_quantity"] = 15
        receipt = _refresh_reviewed_layout(request, result, receipt, layout)
        with self.assertRaisesRegex(ValueError, "end-zone spacing"):
            compile_structural_bimcraft_reinforcement_layout(request, result, receipt, layout, manifest)

    def test_bimcraft_end_zones_cover_entire_span_use_tighter_spacing_over_whole_member(self):
        request, result, receipt, layout, manifest = beam_case()
        link = result["member_results"][0]["reinforcement_detailing"]["shear_link_tie_groups"][0]
        link["end_zones"] = {"length_mm": 900, "spacing_mm": 100}
        link["quantity"] = 18
        bbs = next(row for row in result["drawing_package"]["bar_bending_schedule"] if row["bar_mark"] == "B1-L")
        bbs["quantity"] = 18
        layout["member_layouts"][0]["parameters"]["stirrup"]["ends"] = {"length": 900, "spacing": 100}
        binding = next(item for item in layout["member_layouts"][0]["bar_group_bindings"] if item["bar_mark"] == "B1-L")
        binding["expected_quantity"] = 18
        receipt = _refresh_reviewed_layout(request, result, receipt, layout)
        proposal = compile_structural_bimcraft_reinforcement_layout(request, result, receipt, layout, manifest)
        stirrup = next(item for item in proposal["native_command_proposals"][0]["expected_readback_groups"] if item["native_layer"] == "stirrup")
        self.assertEqual(stirrup["expected_quantity"], 18)
        self.assertEqual(len(stirrup["expected_station_positions_mm"]), 18)

    def test_column_slab_or_footing_result_cannot_be_routed_through_beam_compiler(self):
        request, result, receipt, layout, manifest = beam_case()
        layout["member_layouts"][0]["result_element_id"] = "COL-01"
        layout["member_layouts"][0]["calculation_id"] = "CALC-COL-01"
        target_column = {
            "source_element_id": "COL-01", "native_host_id": "BIMCRAFT-COLUMN-01",
            "native_member_kind": "column", "geometry_sha256": sha("column-geometry"),
            "geometry": {"shape": "rectangular", "length_mm": 3000, "width_mm": 300, "depth_mm": 300},
        }
        manifest["members"].append(target_column)
        layout["bimcraft_target"]["model_manifest_sha256"] = canonical_sha256(manifest)
        # Recompute the reviewer digest only after the model-manifest binding
        # is final so the compiler reaches the intended member-kind boundary.
        layout["independent_review"]["reviewed_layout_sha256"] = canonical_sha256({
            key: value for key, value in layout.items() if key != "independent_review"
        })
        with self.assertRaisesRegex(ValueError, "beam members only"):
            compile_structural_bimcraft_reinforcement_layout(request, result, receipt, layout, manifest)

    def test_bimcraft_geometry_derived_row_spacing_must_match_external_result(self):
        request, result, receipt, layout, manifest = beam_case()
        result["member_results"][0]["reinforcement_detailing"]["main_bar_groups"][0]["spacing_mm"] = 100
        receipt = transmission_receipt_fixture(request, result)
        layout["source_binding"]["result_sha256"] = canonical_sha256(result)
        layout["source_binding"]["transmission_receipt_sha256"] = canonical_sha256(receipt)
        layout["member_layouts"][0]["bar_group_bindings"][0]["expected_spacing_mm"] = 100
        layout["independent_review"]["reviewed_layout_sha256"] = canonical_sha256({
            key: value for key, value in layout.items() if key != "independent_review"
        })
        with self.assertRaisesRegex(ValueError, "centre spacing"):
            compile_structural_bimcraft_reinforcement_layout(request, result, receipt, layout, manifest)

    def test_stirrup_pitch_count_and_native_cut_length_must_match_bbs(self):
        for field, value, message in (
            ("quantity", 11, "station count"),
            ("cut_length_mm", 1400, "stirrup cut length"),
        ):
            request, result, receipt, layout, manifest = beam_case()
            bbs = next(row for row in result["drawing_package"]["bar_bending_schedule"] if row["bar_mark"] == "B1-L")
            bbs[field] = value
            receipt = transmission_receipt_fixture(request, result)
            layout["source_binding"]["result_sha256"] = canonical_sha256(result)
            layout["source_binding"]["transmission_receipt_sha256"] = canonical_sha256(receipt)
            layout["member_layouts"][0]["bar_group_bindings"][2]["expected_quantity"] = value if field == "quantity" else 12
            layout["member_layouts"][0]["bar_group_bindings"][2]["expected_cut_length_mm"] = value if field == "cut_length_mm" else 1450
            layout["independent_review"]["reviewed_layout_sha256"] = canonical_sha256({
                key: item for key, item in layout.items() if key != "independent_review"
            })
            with self.subTest(field=field), self.assertRaises(ValueError):
                compile_structural_bimcraft_reinforcement_layout(request, result, receipt, layout, manifest)

    def test_every_bbs_mark_must_be_bound_once_and_unsupported_row_shapes_are_rejected(self):
        request, result, receipt, layout, manifest = beam_case()
        layout["member_layouts"][0]["bar_group_bindings"].pop()
        layout["independent_review"]["reviewed_layout_sha256"] = canonical_sha256({
            key: value for key, value in layout.items() if key != "independent_review"
        })
        with self.assertRaises(ValueError):
            compile_structural_bimcraft_reinforcement_layout(request, result, receipt, layout, manifest)
        request, result, receipt, layout, manifest = beam_case()
        layout["member_layouts"][0]["parameters"]["bottom"]["hook"] = 90
        layout["independent_review"]["reviewed_layout_sha256"] = canonical_sha256({
            key: value for key, value in layout.items() if key != "independent_review"
        })
        with self.assertRaises(ValueError):
            compile_structural_bimcraft_reinforcement_layout(request, result, receipt, layout, manifest)


if __name__ == "__main__":
    unittest.main()
