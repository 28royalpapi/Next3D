from __future__ import annotations

import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker


ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "schemas" / "nextai-architectural-rule.v1.schema.json"
CORE_PATH = ROOT / "architecture" / "rulebooks" / "core-invariants.v1.json"
REGISTRY_PATH = ROOT / "architecture" / "rulebooks" / "registry.v1.json"
TYPOLOGY_PATH = ROOT / "architecture" / "building-types" / "catalogue.v1.json"


def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


class ArchitecturalRulebookContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = load_json(SCHEMA_PATH)
        cls.core = load_json(CORE_PATH)
        cls.registry = load_json(REGISTRY_PATH)
        cls.typologies = load_json(TYPOLOGY_PATH)
        cls.validator = Draft202012Validator(
            cls.schema, format_checker=FormatChecker()
        )

    def test_rule_schema_is_valid_draft_2020_12(self):
        Draft202012Validator.check_schema(self.schema)

    def test_every_core_invariant_conforms_to_the_individual_rule_schema(self):
        failures = []
        for rule in self.core["rules"]:
            errors = sorted(
                self.validator.iter_errors(rule),
                key=lambda error: list(map(str, error.absolute_path)),
            )
            for error in errors:
                location = ".".join(map(str, error.absolute_path)) or "<root>"
                failures.append(
                    f"{rule.get('rule_id', '<missing-id>')} at {location}: "
                    f"{error.message}"
                )
        self.assertEqual(failures, [], "\n".join(failures))

    def test_rule_ids_are_unique_and_registered_to_existing_rulebooks(self):
        ids = [rule["rule_id"] for rule in self.core["rules"]]
        self.assertEqual(len(ids), len(set(ids)))
        registered = {item["id"] for item in self.registry["rulebooks"]}
        self.assertEqual(
            {rule["rulebook_id"] for rule in self.core["rules"]} - registered,
            set(),
        )

    def test_registry_contains_all_24_rulebook_families_once(self):
        entries = self.registry["rulebooks"]
        ids = [entry["id"] for entry in entries]
        self.assertEqual(len(entries), 24)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(set(ids), {f"AR-{index:02d}" for index in range(1, 25)})
        self.assertTrue(all(entry["active_rules_count"] == 0 for entry in entries))

    def test_initial_core_rules_are_drafts_not_active_compliance_rules(self):
        self.assertEqual(len(self.core["rules"]), 20)
        self.assertTrue(
            all(rule["lifecycle"]["status"] == "draft" for rule in self.core["rules"])
        )
        self.assertTrue(
            all(rule["source"]["source_type"] == "engineering_invariant"
                for rule in self.core["rules"])
        )
        self.assertTrue(
            all(rule["review"]["technical_status"] == "not_reviewed"
                for rule in self.core["rules"])
        )

    def test_typology_ids_are_unique_and_every_type_has_reviewable_status(self):
        entries = self.typologies["types"]
        ids = [entry["id"] for entry in entries]
        self.assertGreaterEqual(len(entries), 20)
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(
            all(entry["status"] == "catalogued_not_yet_implemented_as_complete_pack"
                for entry in entries)
        )

    def test_mandatory_governance_guards_are_not_relaxed(self):
        guards = self.registry["governance"]
        self.assertTrue(guards["hard_constraints_are_non_compensatory"])
        self.assertTrue(guards["code_values_require_verified_source_and_edition"])
        self.assertTrue(guards["unknown_inputs_must_not_pass_as_compliant"])
        self.assertTrue(guards["model_output_is_not_authoritative"])
        self.assertTrue(guards["native_execution_and_interchange_require_independent_acceptance"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
