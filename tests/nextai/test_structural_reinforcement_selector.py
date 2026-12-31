from __future__ import annotations

import hashlib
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
    select_column_perimeter_reinforcement,
    select_distributed_reinforcement,
)


def method_evidence(**overrides):
    evidence = {
        "admission_status": "verified",
        "independent_review_status": "approved",
        "code_profile_id": "project-selected-code-profile",
        "standard_title": "Project-selected concrete design standard",
        "edition": "project-selected edition",
        "method_clause_reference": "reviewed method clause",
        "source_reference": "licensed project source copy",
        "source_sha256": hashlib.sha256(b"reviewed source document").hexdigest(),
        "minimum_bar_spacing_mm": 100,
        "maximum_bar_spacing_mm": 400,
        "maximum_steel_area_mm2_per_m": 2500,
        "minimum_clear_spacing_mm": 25,
        "maximum_longitudinal_bar_spacing_mm": 200,
        "minimum_longitudinal_bar_count": 4,
        "maximum_longitudinal_steel_area_mm2": 6000,
    }
    evidence.update(overrides)
    return evidence


class StructuralReinforcementSelectorTests(unittest.TestCase):
    def test_bar_area_uses_circular_bar_geometry(self):
        self.assertAlmostEqual(bar_area_mm2(16), 201.0619298, places=6)
        self.assertAlmostEqual(bar_area_mm2(12), 113.0973355, places=6)

    def test_distributed_steel_recalculates_quantity_and_spacing_for_selected_diameter(self):
        common = {
            "required_area_mm2_per_m": 600,
            "zone_width_mm": 4000,
            "edge_offset_mm": 100,
            "method_evidence": method_evidence(),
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
                required_area_mm2_per_m=6000,
                selected_bar_diameter_mm=16,
                zone_width_mm=4000,
                edge_offset_mm=100,
                method_evidence=method_evidence(),
            )

    def test_distributed_selection_requires_verified_method_pack(self):
        evidence = method_evidence(admission_status="draft")
        with self.assertRaisesRegex(ReinforcementSelectionError, "verified code-method pack"):
            select_distributed_reinforcement(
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
            "method_evidence": method_evidence(),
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
        evidence = method_evidence(
            minimum_clear_spacing_mm=120,
            maximum_longitudinal_bar_spacing_mm=200,
        )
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
        evidence = method_evidence(maximum_longitudinal_steel_area_mm2=1700)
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

    def test_method_evidence_hash_is_mandatory(self):
        evidence = method_evidence(source_sha256="not-a-hash")
        with self.assertRaisesRegex(ReinforcementSelectionError, "source SHA-256"):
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
