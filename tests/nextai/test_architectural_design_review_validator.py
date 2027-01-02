from __future__ import annotations

import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SERVICE = ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalDesignReviewValidator.cs"
PROGRAM = ROOT / "apps" / "NextAI.McpServer" / "Program.cs"
RUBRIC = ROOT / "architecture" / "design-quality" / "assessment-rubric.v1.json"
SCHEMA = ROOT / "schemas" / "nextai-architectural-design-review.v1.schema.json"
FIXTURE = ROOT / "tests" / "nextai" / "fixtures" / "architectural_design_review_blocked.v1.json"


class ArchitecturalDesignReviewValidatorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.service = SERVICE.read_text(encoding="utf-8")
        cls.program = PROGRAM.read_text(encoding="utf-8")
        cls.rubric = json.loads(RUBRIC.read_text(encoding="utf-8"))
        cls.schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        cls.fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))

    def test_review_submission_matches_complete_canonical_rubric(self):
        self.assertEqual(self.schema["$id"], "nextai.architectural-design-review.v1")
        self.assertEqual(self.fixture["schema_version"], self.schema["$id"])
        ids = [item["check_id"] for item in self.fixture["assessments"]]
        rubric_ids = [item["check_id"] for item in self.rubric["checks"]]
        self.assertEqual(len(ids), 26)
        self.assertEqual(set(ids), set(rubric_ids))
        self.assertEqual(len(ids), len(set(ids)))

    def test_deliberate_blocking_failure_fixture_cannot_be_averaged_away(self):
        statuses = {item["check_id"]: item["status"] for item in self.fixture["assessments"]}
        self.assertEqual(statuses["functional_programme_completeness"], "FAIL")
        self.assertEqual(statuses["geometry_and_spatial_integrity"], "PASS")
        self.assertIn("no score", self.schema["x-nextai-policy"]["no_weighted_score"].lower())
        self.assertIn("blocks concept approval", self.schema["x-nextai-policy"]["blocking"])

    def test_validator_enforces_evidence_and_gate_rules(self):
        for token in (
            "Every rubric check must appear exactly once",
            "Duplicate rubric assessment",
            "Unknown rubric check_id",
            "requires at least one evidence reference",
            "cannot be marked NOT_APPLICABLE",
            "BLOCKED_BY_BLOCKING_FAILURE",
            "WAITING_FOR_BLOCKING_EVIDENCE",
            "weighted_score = (double?)null",
            'statutory_compliance_status = "NOT_CERTIFIED_BY_THIS_REVIEW"',
            "mutation_permitted = false",
        ):
            self.assertIn(token, self.service)

    def test_review_tool_is_exposed_to_the_reasoning_model(self):
        self.assertIn('name = "nextai.validate_architectural_design_review"', self.program)
        self.assertIn("ArchitecturalDesignReviewValidator.Validate(", self.program)
        self.assertIn("submit all 26 checks", self.program)
        self.assertIn("does not independently verify the truth", self.program)


if __name__ == "__main__":
    unittest.main(verbosity=2)
