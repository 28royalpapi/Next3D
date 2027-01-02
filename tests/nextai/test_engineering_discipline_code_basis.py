from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PHASE3 = ROOT / "training" / "nextai" / "operator_phase3"
if str(PHASE3) not in sys.path:
    sys.path.insert(0, str(PHASE3))

from validate_engineering_discipline_code_basis import validate_engineering_discipline_code_basis


def valid_basis() -> dict:
    disciplines = ["architecture", "structural", "electrical", "plumbing", "hvac", "mechanical_component"]
    profiles = []
    for discipline in disciplines:
        profiles.append({
            "discipline": discipline,
            "status": "selected",
            "jurisdiction": "Nigeria / Lagos",
            "authority_reference": "Project authority confirmation A-01",
            "selection_source_reference": "Signed project specification section 1",
            "not_in_scope_justification": None,
            "standards": [{
                "standard_title": "Project-selected " + discipline + " standard",
                "edition": "Project-confirmed 2026 edition",
                "amendments": [],
                "national_annex_or_local_adoption": "Project/authority confirmed adoption",
                "effective_status": "current_confirmed",
                "source_reference": "Controlled project standard register",
                "source_sha256": "c" * 64,
                "referenced_clauses": ["Clause 1.1"],
            }],
        })
    return {
        "schema_version": "nextai.phase3.engineering-discipline-code-basis.v1",
        "project_context": {
            "project_id": "PROJECT-001",
            "jurisdiction": "Nigeria / Lagos",
            "authority_or_approving_body": "Project local authority",
            "project_specification_reference": "SPEC-001",
            "project_specification_sha256": "b" * 64,
            "unit_system": "SI",
        },
        "required_disciplines": disciplines,
        "discipline_profiles": profiles,
        "design_method_references": [{
            "discipline": "structural",
            "task_scope": "Beam design method provenance",
            "method_or_formula_name": "Flexural resistance method",
            "standard_title": "Project-selected structural standard",
            "edition": "Project-confirmed 2026 edition",
            "clause_reference": "Clause 1.1",
            "source_reference": "Controlled project standard register",
            "source_sha256": "d" * 64,
            "input_symbols_and_units": ["M_Ed: kNm", "b: mm", "d: mm", "f_ck: MPa"],
            "output_units": "mm²/m",
            "assumptions": ["Rectangular section as defined by approved design basis."],
            "applicability_statement": "Only for the member class and conditions stated in the selected standard clause.",
            "independent_review_required": True,
        }],
        "decision_status": "ready_for_user_confirmation",
        "native_mutation_permitted": False,
        "local_numerical_design_performed": False,
    }


class EngineeringDisciplineCodeBasisTests(unittest.TestCase):
    def test_complete_per_discipline_project_code_basis_passes_without_universal_default(self):
        result = validate_engineering_discipline_code_basis(valid_basis())
        self.assertEqual(result["status"], "PASS")
        self.assertFalse(result["universal_default_used"])
        self.assertEqual(len(result["selected_disciplines"]), 6)
        self.assertFalse(result["native_mutation_permitted"])
        self.assertFalse(result["local_numerical_design_performed"])

    def test_missing_exact_edition_is_rejected(self):
        basis = valid_basis()
        basis["discipline_profiles"][2]["standards"][0]["edition"] = ""
        with self.assertRaises(ValueError):
            validate_engineering_discipline_code_basis(basis)

    def test_unresolved_discipline_blocks_readiness(self):
        basis = valid_basis()
        basis["discipline_profiles"][3]["status"] = "unresolved"
        basis["discipline_profiles"][3]["standards"] = []
        basis["decision_status"] = "requires_clarification"
        with self.assertRaisesRegex(ValueError, "unresolved code selection"):
            validate_engineering_discipline_code_basis(basis)

    def test_missing_required_discipline_profile_is_rejected(self):
        basis = valid_basis()
        basis["discipline_profiles"] = basis["discipline_profiles"][:-1]
        with self.assertRaisesRegex(ValueError, "profiles are missing"):
            validate_engineering_discipline_code_basis(basis)

    def test_duplicate_discipline_profile_is_rejected(self):
        basis = valid_basis()
        duplicate = dict(basis["discipline_profiles"][0])
        basis["discipline_profiles"].append(duplicate)
        with self.assertRaisesRegex(ValueError, "duplicate discipline"):
            validate_engineering_discipline_code_basis(basis)

    def test_not_in_scope_requires_project_specific_reason(self):
        basis = valid_basis()
        profile = basis["discipline_profiles"][-1]
        profile["status"] = "not_in_scope"
        profile["standards"] = []
        profile["not_in_scope_justification"] = None
        basis["decision_status"] = "requires_clarification"
        with self.assertRaises(ValueError):
            validate_engineering_discipline_code_basis(basis)

        profile["not_in_scope_justification"] = "No manufactured parts are in this project scope."
        result = validate_engineering_discipline_code_basis(basis)
        self.assertIn("mechanical_component", result["not_in_scope_disciplines"])

    def test_formula_reference_must_match_selected_standard_and_edition(self):
        basis = valid_basis()
        basis["design_method_references"][0]["edition"] = "older unselected edition"
        with self.assertRaisesRegex(ValueError, "does not match the exact selected"):
            validate_engineering_discipline_code_basis(basis)

    def test_formula_reference_must_include_assumptions_and_applicability(self):
        basis = valid_basis()
        basis["design_method_references"][0]["assumptions"] = []
        with self.assertRaises(ValueError):
            validate_engineering_discipline_code_basis(basis)

    def test_native_mutation_or_local_calculation_cannot_be_enabled(self):
        basis = valid_basis()
        basis["native_mutation_permitted"] = True
        with self.assertRaises(ValueError):
            validate_engineering_discipline_code_basis(basis)

        basis = valid_basis()
        basis["local_numerical_design_performed"] = True
        with self.assertRaises(ValueError):
            validate_engineering_discipline_code_basis(basis)


if __name__ == "__main__":
    unittest.main()
