from __future__ import annotations

import hashlib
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

    def _synthetic_evidence(self, pack):
        source_bytes = {"SRC-TEST": b"TEST FIXTURE ONLY: not a published engineering standard"}
        engine_bytes = b"TEST FIXTURE ONLY: synthetic result generator, not a design engine"
        result_bytes = json.dumps({
            "example_id": "EXAMPLE-TEST-ONLY",
            "engine": "synthetic-test-harness-not-engineering-software",
            "engine_version": "test-only",
            "result_values": {"y_test": 1.0},
            "units": {"y_test": "1"},
            "calculation_trace": [{
                "step_id": "STEP-TEST",
                "equation_id": "EQ-TEST",
                "input_values": {"x_test": 1.0},
                "output_values": {"y_test": 1.0},
                "output_units": {"y_test": "1"},
            }],
        }, sort_keys=True, separators=(",", ":")).encode("utf-8")
        verification_bytes = b"TEST FIXTURE ONLY: no independent engineering verification performed"
        review_bytes = b"TEST FIXTURE ONLY: no engineer reviewed or approved any method"
        pack["source_documents"][0]["source_sha256"] = hashlib.sha256(source_bytes["SRC-TEST"]).hexdigest()
        example = pack["verification_examples"][0]
        example["engine_sha256"] = hashlib.sha256(engine_bytes).hexdigest()
        example["independent_result_sha256"] = hashlib.sha256(result_bytes).hexdigest()
        example["verification_artifact_sha256"] = hashlib.sha256(verification_bytes).hexdigest()
        pack["independent_review"]["review_artifact_sha256"] = hashlib.sha256(review_bytes).hexdigest()
        evidence_bytes = {
            "independent_engine:EXAMPLE-TEST-ONLY": engine_bytes,
            "independent_result:EXAMPLE-TEST-ONLY": result_bytes,
            "verification:EXAMPLE-TEST-ONLY": verification_bytes,
            "independent_review": review_bytes,
        }
        return source_bytes, evidence_bytes

    def _validate_synthetic(self, pack):
        import sys
        sys.path.insert(0, str(PHASE3))
        from validate_structural_method_pack import validate_structural_method_pack
        source_bytes, evidence_bytes = self._synthetic_evidence(pack)
        return validate_structural_method_pack(pack, source_bytes, evidence_bytes)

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
        self.assertIn("required_column_cage_fields", self.schema["properties"]["reinforcement_outputs"]["required"])
        self.assertIn("drawing_outputs", self.schema["required"])
        self.assertIn("independent_review", self.schema["required"])
        self.assertEqual(
            self.schema["properties"]["independent_review"]["properties"]["approval_status"]["const"],
            "approved",
        )


    def _synthetic_test_pack(self):
        """Test-only pack fixture. It contains no real code formula or design factor."""
        pack = {
            "schema_version": "nextai.structural-calculation-method-pack.v1",
            "method_pack_id": "test.only.pack.v1",
            "admission_status": "verified",
            "method_title": "TEST FIXTURE ONLY — NOT AN ENGINEERING METHOD",
            "code_basis": {
                "code_profile_id": "uk-bs8110-legacy",
                "standard_title": "BS 8110-1",
                "edition": "BS 8110-1:1997",
                "jurisdiction": "United Kingdom",
                "national_annex_id": None,
                "national_annex_edition": None,
                "project_authority_reference": "TEST FIXTURE ONLY",
                "legacy_use_justification": "TEST FIXTURE ONLY — NOT A REAL PROJECT",
            },
            "member_family": "column",
            "column_stability_rules": {
                "effective_length_factor_table": [
                    {"axis": "x", "bracing_class": "braced", "restraint_class_id": "TEST-RESTRAINT-X", "effective_length_factor": 1.0, "method_reference_id": "REF-TEST"},
                    {"axis": "y", "bracing_class": "braced", "restraint_class_id": "TEST-RESTRAINT-Y", "effective_length_factor": 1.0, "method_reference_id": "REF-TEST"},
                ],
                "short_column_slenderness_limits": [
                    {"axis": "x", "maximum_slenderness": 15.0, "method_reference_id": "REF-TEST"},
                    {"axis": "y", "maximum_slenderness": 15.0, "method_reference_id": "REF-TEST"},
                ],
            },
            "limit_states": ["TEST_ONLY"],
            "source_documents": [{
                "source_document_id": "SRC-TEST",
                "document_role": "primary_standard",
                "title": "Test bytes; not a code publication",
                "edition": "BS 8110-1:1997",
                "publisher": "TEST ONLY",
                "source_reference": "https://example.invalid/test-only",
                "source_sha256": "a" * 64,
                "access_basis": "licensed_project_copy",
                "rights_record_reference": "TEST FIXTURE ONLY",
            }],
            "method_references": [{
                "method_reference_id": "REF-TEST",
                "source_document_id": "SRC-TEST",
                "clause": "NOT-A-REAL-CLAUSE",
                "subclause": None,
                "equation_ids": ["EQ-TEST"],
                "table_ids": ["TAB-TEST"],
                "figure_references": [],
            }],
            "equations": [{
                "equation_id": "EQ-TEST",
                "method_reference_id": "REF-TEST",
                "equation_number": "TEST-ONLY",
                "symbolic_expression": "TEST_ONLY: output = input",
                "input_variables": ["x_test"],
                "output_variable": "y_test",
                "output_unit": "1",
            }],
            "tables": [{
                "table_id": "TAB-TEST",
                "method_reference_id": "REF-TEST",
                "table_number": "TEST-ONLY",
                "selected_rows": ["TEST-ROW-ONLY"],
                "selection_inputs": ["x_test"],
            }],
            "applicability": {
                "supported_conditions": ["Synthetic unit test only"],
                "excluded_conditions": ["All engineering design"],
                "required_source_evidence": ["Test fixture data only"],
                "assumptions": ["No engineering meaning"],
            },
            "inputs": [
                {"variable_id": "x_test", "symbol": "x", "meaning": "Synthetic test input", "physical_dimension": "dimensionless", "unit": "1", "minimum": 0, "maximum": 10, "permitted_values": [], "range_basis_reference": "REF-TEST"},
                {"variable_id": "y_test", "symbol": "y", "meaning": "Synthetic test output", "physical_dimension": "dimensionless", "unit": "1", "minimum": 0, "maximum": 10, "permitted_values": [], "range_basis_reference": "REF-TEST"},
            ],
            "load_combinations": [{
                "combination_id": "TEST-COMBO-NOT-FOR-DESIGN",
                "limit_state": "TEST_ONLY",
                "method_reference_id": "REF-TEST",
                "code_profile_id": "uk-bs8110-legacy",
                "edition": "BS 8110-1:1997",
                "national_annex_id": None,
                "action_factors": [{"action_case_type": "TEST_ONLY", "factor": 1.0, "method_reference_id": "REF-TEST"}],
            }],
            "calculation_steps": [{
                "step_id": "STEP-TEST",
                "sequence": 1,
                "purpose": "Synthetic test only",
                "equation_id": "EQ-TEST",
                "input_variables": ["x_test"],
                "output_variables": ["y_test"],
                "output_units": ["1"],
                "record_intermediate_values": True,
            }],
            "verification_examples": [{
                "example_id": "EXAMPLE-TEST-ONLY",
                "input_values": {"x_test": 1.0},
                "calculation_trace": [{
                    "step_id": "STEP-TEST",
                    "equation_id": "EQ-TEST",
                    "input_values": {"x_test": 1.0},
                    "output_values": {"y_test": 1.0},
                    "output_units": {"y_test": "1"},
                    "output_tolerances": {"y_test": 0.0},
                    "tolerance_basis_reference": "REF-TEST",
                }],
                "expected_results": [{"result_variable": "y_test", "expected_value": 1.0, "unit": "1", "acceptance_tolerance": 0, "tolerance_basis_reference": "TEST FIXTURE ONLY"}],
                "independent_engine": "synthetic-test-harness-not-engineering-software",
                "engine_version": "test-only",
                "engine_sha256": "b" * 64,
                "independent_result_sha256": "c" * 64,
                "verification_status": "pass",
                "reviewer_reference": "TEST FIXTURE ONLY",
                "verification_artifact_sha256": "d" * 64,
            }],
            "reinforcement_outputs": {
                "required_bar_groups": ["test-only-bar-group"],
                "required_group_fields": ["bar_mark", "bar_diameter_mm", "face", "direction", "zone", "cover_mm", "anchorage_requirements", "lap_requirements", "quantity", "spacing_mm"],
                "required_column_cage_fields": [
                    "section_shape", "section_width_mm", "section_depth_mm", "bar_positions_mm",
                    "tie_centerline_path_mm", "transverse_leg_count", "cross_tie_count",
                    "tie_zone_start_end_mm",
                ],
                "detailing_zones": ["test-only-zone"],
            },
            "drawing_outputs": ["TEST ONLY — NO DRAWING"],
            "independent_review": {
                "reviewer_reference": "TEST FIXTURE ONLY",
                "qualification": "TEST FIXTURE ONLY",
                "organization": "TEST FIXTURE ONLY",
                "reviewed_at": "2026-12-31T00:00:00Z",
                "review_artifact_sha256": "e" * 64,
                "approval_status": "approved",
            },
        }
        return pack

    def test_synthetic_fixture_passes_cross_reference_and_provenance_gate(self):
        receipt = self._validate_synthetic(self._synthetic_test_pack())
        self.assertEqual(receipt["status"], "TEST_ONLY_VALIDATION")
        self.assertFalse(receipt["admission_eligible"])
        self.assertEqual(receipt["member_family"], "column")
        self.assertFalse(receipt["native_mutation_permitted"])

    def test_wrong_code_edition_is_rejected(self):
        import sys
        sys.path.insert(0, str(PHASE3))
        from validate_structural_method_pack import validate_structural_method_pack
        pack = self._synthetic_test_pack()
        pack["code_basis"]["edition"] = "BS EN 1992-1-1:2023"
        with self.assertRaisesRegex(ValueError, "edition"):
            self._validate_synthetic(pack)

    def test_unknown_equation_reference_is_rejected(self):
        pack = self._synthetic_test_pack()
        pack["calculation_steps"][0]["equation_id"] = "MODEL-INVENTED-EQUATION"
        with self.assertRaisesRegex(ValueError, "unknown equation"):
            self._validate_synthetic(pack)

    def test_unlinked_table_or_clause_reference_is_rejected(self):
        pack = self._synthetic_test_pack()
        pack["tables"][0]["method_reference_id"] = "UNKNOWN-CLAUSE"
        with self.assertRaisesRegex(ValueError, "unknown method reference"):
            self._validate_synthetic(pack)

    def test_input_range_must_be_bounded_or_explicitly_enumerated(self):
        pack = self._synthetic_test_pack()
        pack["inputs"][0]["minimum"] = None
        pack["inputs"][0]["maximum"] = None
        with self.assertRaisesRegex(ValueError, "permitted range"):
            self._validate_synthetic(pack)

    def test_load_combination_may_not_change_code_edition(self):
        pack = self._synthetic_test_pack()
        pack["load_combinations"][0]["edition"] = "BS EN 1992-1-1:2023"
        with self.assertRaisesRegex(ValueError, "code basis differs"):
            self._validate_synthetic(pack)

    def test_calculation_steps_must_be_ordered_and_contiguous(self):
        pack = self._synthetic_test_pack()
        pack["calculation_steps"][0]["sequence"] = 2
        with self.assertRaisesRegex(ValueError, "contiguous"):
            self._validate_synthetic(pack)

    def test_independent_review_must_be_approved_and_hash_bound(self):
        pack = self._synthetic_test_pack()
        pack["independent_review"]["approval_status"] = "pending"
        with self.assertRaisesRegex(ValueError, "schema failed"):
            self._validate_synthetic(pack)

    def test_column_stability_rules_must_resolve_to_exact_method_references(self):
        pack = self._synthetic_test_pack()
        pack["column_stability_rules"]["effective_length_factor_table"][0]["method_reference_id"] = "UNKNOWN"
        with self.assertRaisesRegex(ValueError, "effective-length factor must resolve"):
            self._validate_synthetic(pack)

    def test_column_stability_rules_must_cover_both_principal_axes(self):
        pack = self._synthetic_test_pack()
        pack["column_stability_rules"]["short_column_slenderness_limits"] = [
            row for row in pack["column_stability_rules"]["short_column_slenderness_limits"]
            if row["axis"] == "x"
        ]
        with self.assertRaisesRegex(ValueError, "method-pack schema failed.*is too short"):
            self._validate_synthetic(pack)

    def test_column_method_must_require_bar_coordinates_and_tie_layout_outputs(self):
        pack = self._synthetic_test_pack()
        pack["reinforcement_outputs"]["required_column_cage_fields"].remove("bar_positions_mm")
        with self.assertRaisesRegex(ValueError, "method-pack schema failed"):
            self._validate_synthetic(pack)

    def test_reinforcement_contract_requires_both_quantity_and_spacing(self):
        pack = self._synthetic_test_pack()
        pack["reinforcement_outputs"]["required_group_fields"].remove("spacing_mm")
        with self.assertRaisesRegex(ValueError, "reinforcement output contract must specify both"):
            self._validate_synthetic(pack)

    def test_reinforcement_contract_must_include_anchorage_laps_and_bar_geometry(self):
        pack = self._synthetic_test_pack()
        pack["reinforcement_outputs"]["required_group_fields"].remove("anchorage_requirements")
        with self.assertRaisesRegex(ValueError, "reinforcement output contract omits"):
            self._validate_synthetic(pack)


    def test_source_hash_is_checked_against_actual_source_file_bytes(self):
        import sys
        sys.path.insert(0, str(PHASE3))
        from validate_structural_method_pack import validate_structural_method_pack
        pack = self._synthetic_test_pack()
        source_bytes, evidence_bytes = self._synthetic_evidence(pack)
        source_bytes["SRC-TEST"] = b"tampered source"
        with self.assertRaisesRegex(ValueError, "source document bytes SHA-256 mismatch"):
            validate_structural_method_pack(pack, source_bytes, evidence_bytes)

    def test_verification_example_must_record_every_calculation_step(self):
        pack = self._synthetic_test_pack()
        pack["verification_examples"][0]["calculation_trace"] = []
        with self.assertRaisesRegex(ValueError, "method-pack schema failed"):
            self._validate_synthetic(pack)

    def test_calculation_trace_must_reconcile_with_step_inputs_and_equation(self):
        pack = self._synthetic_test_pack()
        pack["verification_examples"][0]["calculation_trace"][0]["step_id"] = "UNLINKED-STEP"
        with self.assertRaisesRegex(ValueError, "does not match the ordered calculation step"):
            self._validate_synthetic(pack)

        pack = self._synthetic_test_pack()
        pack["verification_examples"][0]["calculation_trace"][0]["input_values"]["x_test"] = 2.0
        with self.assertRaisesRegex(ValueError, "does not reconcile to example inputs"):
            self._validate_synthetic(pack)

    def test_calculation_trace_enforces_input_and_intermediate_value_ranges(self):
        pack = self._synthetic_test_pack()
        pack["verification_examples"][0]["input_values"]["x_test"] = 11.0
        pack["verification_examples"][0]["calculation_trace"][0]["input_values"]["x_test"] = 11.0
        with self.assertRaisesRegex(ValueError, "outside its permitted range"):
            self._validate_synthetic(pack)

        pack = self._synthetic_test_pack()
        pack["verification_examples"][0]["calculation_trace"][0]["output_values"]["y_test"] = 11.0
        with self.assertRaisesRegex(ValueError, "outside its permitted range"):
            self._validate_synthetic(pack)

    def test_calculation_step_output_units_must_match_variable_catalogue(self):
        pack = self._synthetic_test_pack()
        pack["calculation_steps"][0]["output_units"] = ["kN"]
        with self.assertRaisesRegex(ValueError, "output unit differs from the variable catalogue"):
            self._validate_synthetic(pack)

    def test_hash_bound_independent_result_must_reproduce_intermediate_values(self):
        import sys
        sys.path.insert(0, str(PHASE3))
        from validate_structural_method_pack import validate_structural_method_pack
        pack = self._synthetic_test_pack()
        source_bytes, evidence_bytes = self._synthetic_evidence(pack)
        changed = {
            "example_id": "EXAMPLE-TEST-ONLY",
            "engine": "synthetic-test-harness-not-engineering-software",
            "engine_version": "test-only",
            "result_values": {"y_test": 1.0},
            "units": {"y_test": "1"},
            "calculation_trace": [{
                "step_id": "STEP-TEST",
                "equation_id": "EQ-TEST",
                "input_values": {"x_test": 1.0},
                "output_values": {"y_test": 2.0},
                "output_units": {"y_test": "1"},
            }],
        }
        changed_bytes = json.dumps(changed, sort_keys=True, separators=(",", ":")).encode("utf-8")
        evidence_bytes["independent_result:EXAMPLE-TEST-ONLY"] = changed_bytes
        pack["verification_examples"][0]["independent_result_sha256"] = hashlib.sha256(changed_bytes).hexdigest()
        with self.assertRaisesRegex(ValueError, "intermediate calculation output does not match"):
            validate_structural_method_pack(pack, source_bytes, evidence_bytes)

    def test_independent_result_value_and_units_are_reconciled_after_hash_check(self):
        import sys
        sys.path.insert(0, str(PHASE3))
        from validate_structural_method_pack import validate_structural_method_pack
        pack = self._synthetic_test_pack()
        source_bytes, evidence_bytes = self._synthetic_evidence(pack)
        changed = {
            "example_id": "EXAMPLE-TEST-ONLY",
            "engine": "synthetic-test-harness-not-engineering-software",
            "engine_version": "test-only",
            "result_values": {"y_test": 2.0},
            "units": {"y_test": "1"},
        }
        changed_bytes = json.dumps(changed, sort_keys=True, separators=(",", ":")).encode("utf-8")
        evidence_bytes["independent_result:EXAMPLE-TEST-ONLY"] = changed_bytes
        pack["verification_examples"][0]["independent_result_sha256"] = hashlib.sha256(changed_bytes).hexdigest()
        with self.assertRaisesRegex(ValueError, "does not match expected result"):
            validate_structural_method_pack(pack, source_bytes, evidence_bytes)


if __name__ == "__main__":
    unittest.main()
