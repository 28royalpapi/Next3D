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

from structural_reinforcement_selector import (
    ReinforcementSelectionError,
    bar_area_mm2,
    select_beam_longitudinal_reinforcement,
    select_column_perimeter_reinforcement,
    select_distributed_reinforcement,
    select_transverse_reinforcement,
)


def canonical_sha256(value: dict) -> str:
    payload = json.dumps(
        value, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def method_evidence(member_family="column", **overrides):
    source_hash = overrides.pop(
        "source_sha256",
        hashlib.sha256(b"reviewed source document").hexdigest(),
    )
    admission_status = overrides.pop("admission_status", "verified")
    limits = {
        "minimum_bar_spacing_mm": (100, "mm"),
        "maximum_bar_spacing_mm": (400, "mm"),
        "maximum_steel_area_mm2_per_m": (2500, "mm2/m"),
        "minimum_clear_spacing_mm": (25, "mm"),
        "maximum_longitudinal_bar_spacing_mm": (200, "mm"),
        "minimum_longitudinal_bar_count": (4, "count"),
        "maximum_longitudinal_steel_area_mm2": (6000, "mm2"),
        "maximum_bar_spacing_across_beam_mm": (150, "mm"),
        "minimum_longitudinal_bar_diameter_mm": (10, "mm"),
        "maximum_longitudinal_bar_diameter_mm": (32, "mm"),
        "minimum_nominal_cover_mm": (25, "mm"),
        "minimum_transverse_bar_diameter_mm": (6, "mm"),
        "maximum_transverse_bar_diameter_mm": (20, "mm"),
        "minimum_link_spacing_mm": (50, "mm"),
        "maximum_link_spacing_mm": (200, "mm"),
        "maximum_transverse_steel_area_mm2_per_m": (3000, "mm2/m"),
    }
    for key, value in overrides.items():
        if key not in limits:
            raise AssertionError("Unknown test method limit: " + key)
        limits[key] = (value, limits[key][1])
    pack = {
        "schema_version": "nextai.structural-calculation-method-pack.v1",
        "method_pack_id": "test-verified-method-pack",
        "admission_status": admission_status,
        "member_family": member_family,
        "code_basis": {
            "code_profile_id": "project-selected-code-profile",
            "standard_title": "Project-selected concrete design standard",
            "edition": "project-selected edition",
        },
        "source_documents": [{
            "source_document_id": "STD-01",
            "title": "Test fixture only",
            "edition": "test edition",
            "publisher": "Test publisher",
            "source_reference": "licensed/test source",
            "source_sha256": source_hash,
        }],
        "method_references": [{
            "method_reference_id": "REF-01",
            "source_document_id": "STD-01",
            "clause": "test clause 1",
        }],
        "independent_review": {"approval_status": "approved"},
    }
    pack_sha = canonical_sha256(pack)
    return {
        "method_pack": pack,
        "method_pack_sha256": pack_sha,
        "registry_receipt": {
            "status": "verified",
            "source": "training/nextai/operator_phase3/structural_calculation_method_library.v1.json",
            "method_pack_id": pack["method_pack_id"],
            "method_pack_sha256": pack_sha,
            "registry_sha256": hashlib.sha256(b"verified method library registry").hexdigest(),
        },
        "applied_detailing_limits": {
            key: {
                "value": value,
                "unit": unit,
                "source_document_id": "STD-01",
                "method_reference_id": "REF-01",
            }
            for key, (value, unit) in limits.items()
        },
    }


class StructuralReinforcementSelectorTests(unittest.TestCase):
    def test_bar_area_uses_circular_bar_geometry(self):
        self.assertAlmostEqual(bar_area_mm2(16), 201.0619298, places=6)
        self.assertAlmostEqual(bar_area_mm2(12), 113.0973355, places=6)

    def test_distributed_steel_recalculates_quantity_and_spacing_for_selected_diameter(self):
        common = {
            "member_family": "solid_slab",
            "required_area_mm2_per_m": 600,
            "zone_width_mm": 4000,
            "edge_offset_mm": 100,
            "method_evidence": method_evidence("solid_slab"),
        }
        selected_16 = select_distributed_reinforcement(
            selected_bar_diameter_mm=16, **common
        )
        selected_12 = select_distributed_reinforcement(
            selected_bar_diameter_mm=12, **common
        )
        self.assertGreater(selected_12["bar_quantity"], selected_16["bar_quantity"])
        self.assertLess(selected_12["spacing_mm"], selected_16["spacing_mm"])
        self.assertGreaterEqual(selected_12["provided_area_mm2_per_m"], 600)
        self.assertGreaterEqual(selected_16["provided_area_mm2_per_m"], 600)
        self.assertFalse(selected_12["native_mutation_permitted"])
        self.assertEqual(selected_12["proposal_status"], "selection_proposal")

    def test_distributed_selection_rejects_spacing_below_method_minimum(self):
        with self.assertRaisesRegex(ReinforcementSelectionError, "minimum spacing"):
            select_distributed_reinforcement(
                member_family="solid_slab",
                required_area_mm2_per_m=6000,
                selected_bar_diameter_mm=16,
                zone_width_mm=4000,
                edge_offset_mm=100,
                method_evidence=method_evidence(
                    "solid_slab",
                    maximum_steel_area_mm2_per_m=10000,
                ),
            )

    def test_distributed_selection_requires_verified_method_pack(self):
        evidence = method_evidence("solid_slab", admission_status="draft")
        with self.assertRaisesRegex(ReinforcementSelectionError, "verified code-method pack"):
            select_distributed_reinforcement(
                member_family="solid_slab",
                required_area_mm2_per_m=600,
                selected_bar_diameter_mm=16,
                zone_width_mm=4000,
                edge_offset_mm=100,
                method_evidence=evidence,
            )

    def test_column_perimeter_cage_recalculates_bar_count_for_12_and_16_mm(self):
        common = {
            "required_area_mm2": 1600,
            "section_width_mm": 300,
            "section_depth_mm": 400,
            "nominal_cover_mm": 25,
            "tie_diameter_mm": 8,
            "method_evidence": method_evidence("column"),
        }
        selected_16 = select_column_perimeter_reinforcement(
            selected_bar_diameter_mm=16, **common
        )
        selected_12 = select_column_perimeter_reinforcement(
            selected_bar_diameter_mm=12, **common
        )
        self.assertEqual(selected_16["bar_quantity"], 8)
        self.assertEqual(selected_12["bar_quantity"], 16)
        self.assertGreater(selected_16["provided_area_mm2"], 1600)
        self.assertGreater(selected_12["provided_area_mm2"], 1600)
        self.assertEqual(len(selected_12["bar_positions_mm"]), 16)
        self.assertGreater(selected_12["bar_quantity"], selected_16["bar_quantity"])

    def test_column_selection_rejects_cage_that_cannot_fit_clear_spacing(self):
        evidence = method_evidence("column", minimum_clear_spacing_mm=120)
        with self.assertRaisesRegex(ReinforcementSelectionError, "minimum clear spacing"):
            select_column_perimeter_reinforcement(
                required_area_mm2=1600,
                selected_bar_diameter_mm=12,
                section_width_mm=300,
                section_depth_mm=400,
                nominal_cover_mm=25,
                tie_diameter_mm=8,
                method_evidence=evidence,
            )

    def test_column_selection_enforces_method_pack_maximum_steel_area(self):
        evidence = method_evidence("column", maximum_longitudinal_steel_area_mm2=1700)
        with self.assertRaisesRegex(ReinforcementSelectionError, "exceeds the method-pack maximum"):
            select_column_perimeter_reinforcement(
                required_area_mm2=1600,
                selected_bar_diameter_mm=12,
                section_width_mm=300,
                section_depth_mm=400,
                nominal_cover_mm=25,
                tie_diameter_mm=8,
                method_evidence=evidence,
            )

    def test_beam_sagging_and_hogging_groups_recalculate_for_12_and_16_mm(self):
        common = {
            "required_area_mm2": 1200,
            "zone_id": "B1-SPAN-1",
            "bar_mark": "B1",
            "zone_start_mm": 500,
            "zone_end_mm": 4500,
            "member_length_mm": 5000,
            "section_width_mm": 500,
            "section_depth_mm": 600,
            "nominal_cover_mm": 25,
            "link_diameter_mm": 8,
            "method_evidence": method_evidence("beam"),
        }
        bottom_16 = select_beam_longitudinal_reinforcement(
            selected_bar_diameter_mm=16,
            face="bottom",
            zone_type="sagging_span",
            **common,
        )
        bottom_12 = select_beam_longitudinal_reinforcement(
            selected_bar_diameter_mm=12,
            face="bottom",
            zone_type="sagging_span",
            **common,
        )
        top_16 = select_beam_longitudinal_reinforcement(
            selected_bar_diameter_mm=16,
            face="top",
            zone_type="hogging_support",
            **{**common, "zone_id": "B1-SUPPORT-1", "bar_mark": "B1T", "zone_start_mm": 0, "zone_end_mm": 700},
        )
        self.assertEqual(bottom_16["face"], "bottom")
        self.assertEqual(top_16["face"], "top")
        self.assertEqual(bottom_16["bar_quantity"], 6)
        self.assertEqual(bottom_12["bar_quantity"], 11)
        self.assertGreater(bottom_12["bar_quantity"], bottom_16["bar_quantity"])
        self.assertGreaterEqual(bottom_12["provided_area_mm2"], 1200)
        self.assertGreaterEqual(bottom_16["provided_area_mm2"], 1200)
        self.assertEqual(len(bottom_12["bar_positions_mm"]), 11)
        self.assertEqual(bottom_12["reinforcement_bar_group"]["face"], "bottom")
        self.assertEqual(bottom_12["reinforcement_bar_group"]["direction"], "longitudinal")
        self.assertEqual(bottom_12["reinforcement_bar_group"]["bar_mark"], "B1")
        self.assertEqual(bottom_12["reinforcement_bar_group"]["quantity"], 11)
        self.assertTrue(all(set(position) == {"x_mm", "y_mm"} for position in bottom_12["bar_positions_mm"]))
        self.assertFalse(bottom_12["native_mutation_permitted"])

    def test_beam_rejects_wrong_face_for_sagging_or_hogging(self):
        with self.assertRaisesRegex(ReinforcementSelectionError, "Sagging span reinforcement must be assigned to the bottom"):
            select_beam_longitudinal_reinforcement(
                required_area_mm2=1200,
                selected_bar_diameter_mm=16,
                face="top",
                zone_type="sagging_span",
                zone_id="B1-SPAN-1",
                bar_mark="B1",
                zone_start_mm=500,
                zone_end_mm=4500,
                member_length_mm=5000,
                section_width_mm=500,
                section_depth_mm=600,
                nominal_cover_mm=25,
                link_diameter_mm=8,
                method_evidence=method_evidence("beam"),
            )

    def test_beam_selection_rejects_zone_outside_member(self):
        with self.assertRaisesRegex(ReinforcementSelectionError, "inside the member length"):
            select_beam_longitudinal_reinforcement(
                required_area_mm2=1200,
                selected_bar_diameter_mm=16,
                face="bottom",
                zone_type="sagging_span",
                zone_id="B1-SPAN-1",
                bar_mark="B1",
                zone_start_mm=4000,
                zone_end_mm=5200,
                member_length_mm=5000,
                section_width_mm=500,
                section_depth_mm=600,
                nominal_cover_mm=25,
                link_diameter_mm=8,
                method_evidence=method_evidence("beam"),
            )

    def test_beam_selection_rejects_single_layer_congestion(self):
        with self.assertRaisesRegex(ReinforcementSelectionError, "cannot fit in one layer"):
            select_beam_longitudinal_reinforcement(
                required_area_mm2=1800,
                selected_bar_diameter_mm=16,
                face="bottom",
                zone_type="sagging_span",
                zone_id="B1-SPAN-1",
                bar_mark="B1",
                zone_start_mm=500,
                zone_end_mm=4500,
                member_length_mm=5000,
                section_width_mm=250,
                section_depth_mm=600,
                nominal_cover_mm=25,
                link_diameter_mm=8,
                method_evidence=method_evidence("beam"),
            )

    def test_beam_selection_rejects_unapproved_cover_or_diameter(self):
        with self.assertRaisesRegex(ReinforcementSelectionError, "below the verified beam method-pack minimum"):
            select_beam_longitudinal_reinforcement(
                required_area_mm2=1200,
                selected_bar_diameter_mm=16,
                face="bottom",
                zone_type="sagging_span",
                zone_id="B1-SPAN-1",
                bar_mark="B1",
                zone_start_mm=500,
                zone_end_mm=4500,
                member_length_mm=5000,
                section_width_mm=500,
                section_depth_mm=600,
                nominal_cover_mm=20,
                link_diameter_mm=8,
                method_evidence=method_evidence("beam"),
            )
        with self.assertRaisesRegex(ReinforcementSelectionError, "outside the verified beam method-pack range"):
            select_beam_longitudinal_reinforcement(
                required_area_mm2=1200,
                selected_bar_diameter_mm=40,
                face="bottom",
                zone_type="sagging_span",
                zone_id="B1-SPAN-1",
                bar_mark="B1",
                zone_start_mm=500,
                zone_end_mm=4500,
                member_length_mm=5000,
                section_width_mm=500,
                section_depth_mm=600,
                nominal_cover_mm=25,
                link_diameter_mm=8,
                method_evidence=method_evidence("beam"),
            )

    def test_beam_shear_link_diameter_recalculates_spacing_and_quantity(self):
        common = {
            "member_family": "beam",
            "required_transverse_area_mm2_per_m": 1500,
            "transverse_leg_count": 2,
            "cross_tie_count": 0,
            "bar_mark": "BL1",
            "zone_id": "B1-SHEAR-END-1",
            "zone_type": "support_shear_zone",
            "zone_start_mm": 0,
            "zone_end_mm": 4000,
            "member_length_mm": 5000,
            "section_width_mm": 300,
            "section_depth_mm": 600,
            "nominal_cover_mm": 25,
            "method_evidence": method_evidence("beam"),
        }
        links_16 = select_transverse_reinforcement(
            selected_bar_diameter_mm=16, **common
        )
        links_12 = select_transverse_reinforcement(
            selected_bar_diameter_mm=12, **common
        )
        self.assertEqual(links_16["result_link_group"]["link_type"], "shear_link")
        self.assertEqual(links_12["result_link_group"]["link_type"], "shear_link")
        self.assertEqual(links_16["result_link_group"]["tie_shape"], "rectangular_closed")
        self.assertGreater(links_12["result_link_group"]["quantity"], links_16["result_link_group"]["quantity"])
        self.assertLess(links_12["spacing_mm"], links_16["spacing_mm"])
        self.assertGreaterEqual(links_12["provided_transverse_area_mm2_per_m"], 1500)
        self.assertEqual(len(links_12["tie_centerline_path_mm"]), 5)
        self.assertEqual(len(links_12["station_positions_mm"]), links_12["result_link_group"]["quantity"])
        self.assertFalse(links_12["native_mutation_permitted"])

    def test_column_tie_selector_returns_closed_outer_tie_and_zone_geometry(self):
        result = select_transverse_reinforcement(
            member_family="column",
            required_transverse_area_mm2_per_m=1500,
            selected_bar_diameter_mm=12,
            transverse_leg_count=4,
            cross_tie_count=0,
            bar_mark="CT1",
            zone_id="C1-END-1",
            zone_type="end_confinement",
            zone_start_mm=0,
            zone_end_mm=600,
            member_length_mm=3000,
            section_width_mm=300,
            section_depth_mm=450,
            nominal_cover_mm=25,
            method_evidence=method_evidence("column"),
        )
        group = result["result_link_group"]
        self.assertEqual(group["link_type"], "column_tie")
        self.assertEqual(group["cross_tie_count"], 0)
        self.assertEqual(group["transverse_leg_count"], 4)
        self.assertEqual(group["zone"], "C1-END-1")
        self.assertGreaterEqual(result["provided_transverse_area_mm2_per_m"], 1500)

    def test_column_tie_selector_refuses_unimplemented_cross_tie_geometry(self):
        with self.assertRaisesRegex(ReinforcementSelectionError, "cross-tie paths and hook detailing are not yet implemented"):
            select_transverse_reinforcement(
                member_family="column",
                required_transverse_area_mm2_per_m=1500,
                selected_bar_diameter_mm=12,
                transverse_leg_count=4,
                cross_tie_count=2,
                bar_mark="CT1",
                zone_id="C1-END-1",
                zone_type="end_confinement",
                zone_start_mm=0,
                zone_end_mm=600,
                member_length_mm=3000,
                section_width_mm=300,
                section_depth_mm=450,
                nominal_cover_mm=25,
                method_evidence=method_evidence("column"),
            )

    def test_transverse_selector_rejects_spacing_outside_verified_method_limits(self):
        with self.assertRaisesRegex(ReinforcementSelectionError, "below the verified minimum"):
            select_transverse_reinforcement(
                member_family="beam",
                required_transverse_area_mm2_per_m=10000,
                selected_bar_diameter_mm=16,
                transverse_leg_count=2,
                cross_tie_count=0,
                bar_mark="BL1",
                zone_id="B1-SHEAR-END-1",
                zone_type="support_shear_zone",
                zone_start_mm=0,
                zone_end_mm=4000,
                member_length_mm=5000,
                section_width_mm=300,
                section_depth_mm=600,
                nominal_cover_mm=25,
                method_evidence=method_evidence("beam", maximum_transverse_steel_area_mm2_per_m=12000),
            )

    def test_method_pack_must_be_present_in_verified_nextai_registry(self):
        evidence = method_evidence("column")
        evidence["registry_receipt"]["method_pack_sha256"] = "0" * 64
        with self.assertRaisesRegex(ReinforcementSelectionError, "does not bind this exact method pack"):
            select_column_perimeter_reinforcement(
                required_area_mm2=1600,
                selected_bar_diameter_mm=16,
                section_width_mm=300,
                section_depth_mm=400,
                nominal_cover_mm=25,
                tie_diameter_mm=8,
                method_evidence=evidence,
            )

    def test_method_evidence_hash_is_mandatory(self):
        evidence = method_evidence("column", source_sha256="not-a-hash")
        with self.assertRaisesRegex(ReinforcementSelectionError, "source document hash is invalid"):
            select_column_perimeter_reinforcement(
                required_area_mm2=1600,
                selected_bar_diameter_mm=16,
                section_width_mm=300,
                section_depth_mm=400,
                nominal_cover_mm=25,
                tie_diameter_mm=8,
                method_evidence=evidence,
            )

    def test_applied_spacing_limit_must_resolve_to_pack_source_and_clause(self):
        evidence = method_evidence("column")
        evidence["applied_detailing_limits"]["minimum_clear_spacing_mm"]["method_reference_id"] = "UNKNOWN"
        with self.assertRaisesRegex(ReinforcementSelectionError, "does not resolve"):
            select_column_perimeter_reinforcement(
                required_area_mm2=1600,
                selected_bar_diameter_mm=16,
                section_width_mm=300,
                section_depth_mm=400,
                nominal_cover_mm=25,
                tie_diameter_mm=8,
                method_evidence=evidence,
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
