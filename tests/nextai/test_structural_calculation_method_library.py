from __future__ import annotations

import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
PHASE3 = ROOT / "training" / "nextai" / "operator_phase3"


class StructuralCalculationMethodLibraryTests(unittest.TestCase):
    def setUp(self) -> None:
        self.registry = json.loads(
            (PHASE3 / "structural_calculation_method_library.v1.json").read_text(encoding="utf-8")
        )
        self.schema = json.loads(
            (PHASE3 / "structural_calculation_method_pack.v1.schema.json").read_text(encoding="utf-8")
        )

    def test_method_pack_schema_is_valid_draft_2020_12(self):
        Draft202012Validator.check_schema(self.schema)

    def test_registry_is_honest_about_absence_of_verified_normative_methods(self):
        self.assertEqual(
            self.registry["status"],
            "registry_initialized_no_verified_normative_method_packs",
        )
        self.assertEqual(self.registry["method_packs"], [])
        self.assertTrue(self.registry["policy"]["no_method_pack_means_no_code_verified_calculation_claim"])

    def test_registry_covers_requested_reinforced_concrete_member_families(self):
        families = {item["id"] for item in self.registry["method_families"]}
        self.assertEqual(
            families,
            {"column", "beam", "solid_slab", "flat_slab", "waffle_slab", "ribbed_slab"},
        )

    def test_admission_requires_independent_verification_and_licensed_source_provenance(self):
        requirements = " ".join(self.registry["admission_requirements"]).lower()
        self.assertIn("source bytes", requirements)
        self.assertIn("independent verification", requirements)
        self.assertIn("load combination", requirements)
        self.assertIn("intermediate values", requirements)
        self.assertIn("reinforcement", requirements)

    def test_schema_requires_exact_code_edition_and_national_annex_fields(self):
        basis = self.schema["properties"]["code_basis"]
        self.assertTrue(
            {"code_profile_id", "standard_title", "edition", "jurisdiction",
             "national_annex_id", "national_annex_edition"}.issubset(set(basis["required"]))
        )

    def test_schema_requires_clause_equation_table_applicability_and_input_ranges(self):
        self.assertIn("method_references", self.schema["required"])
        self.assertIn("equations", self.schema["required"])
        self.assertIn("tables", self.schema["required"])
        self.assertIn("applicability", self.schema["required"])
        self.assertIn("inputs", self.schema["required"])
        self.assertIn("range_basis_reference", self.schema["properties"]["inputs"]["items"]["required"])

    def test_schema_requires_source_bound_factors_ordered_steps_and_expected_results(self):
        self.assertIn("load_combinations", self.schema["required"])
        self.assertIn("calculation_steps", self.schema["required"])
        self.assertIn("verification_examples", self.schema["required"])
        self.assertIn("action_factors", self.schema["properties"]["load_combinations"]["items"]["required"])
        self.assertIn("record_intermediate_values", self.schema["properties"]["calculation_steps"]["items"]["required"])

    def test_schema_requires_reinforcement_and_drawing_outputs_and_human_review(self):
        self.assertIn("reinforcement_outputs", self.schema["required"])
        self.assertIn("drawing_outputs", self.schema["required"])
        self.assertIn("independent_review", self.schema["required"])
        self.assertEqual(
            self.schema["properties"]["independent_review"]["properties"]["approval_status"]["const"],
            "approved",
        )


if __name__ == "__main__":
    unittest.main()
