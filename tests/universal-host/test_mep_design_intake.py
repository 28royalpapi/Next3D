from __future__ import annotations

import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))

from mep_design_intake import next_mep_question, mep_intake_status, MEPIntakeError


class MEPDesignIntakeTests(unittest.TestCase):
    def setUp(self):
        self.plan = {
            "rooms": [
                {"id": "living", "name": "Living Room"},
                {"id": "kitchen", "name": "Kitchen"},
                {"id": "bath", "name": "Bathroom"},
                {"id": "bed", "name": "Bedroom"},
            ]
        }

    def test_requires_approved_architectural_plan_first(self):
        q = next_mep_question(self.plan, ["electrical"])
        self.assertEqual(q["field"], "architectural_plan_approved")

    def test_electrical_interview_uses_actual_room_names(self):
        answers = {
            "architectural_plan_approved": True,
            "jurisdiction": "Nigeria, Lagos",
            "discipline_standards": {"electrical": "IEC project design basis"},
            "electrical_supply": "utility_confirm",
        }
        q = next_mep_question(self.plan, ["electrical"], answers)
        self.assertEqual(q["field"], "electrical_room_schedule")
        self.assertIn("Kitchen", q["question"])
        self.assertIn("Bathroom", q["question"])
        answers["electrical_room_schedule"] = {"Living Room": {"lights": 3, "sockets": 4}}
        q = next_mep_question(self.plan, ["electrical"], answers)
        self.assertEqual(q["field"], "distribution_board_room_id")
        answers["distribution_board_room_id"] = "kitchen"
        self.assertIsNone(next_mep_question(self.plan, ["electrical"], answers))

    def test_mechanical_interview_requests_room_by_room_strategy(self):
        answers = {
            "architectural_plan_approved": True,
            "jurisdiction": "Nigeria, Lagos",
            "discipline_standards": {"mechanical": "ASHRAE/project design basis"},
            "mechanical_strategy": "natural_plus_extract",
        }
        q = next_mep_question(self.plan, ["mechanical"], answers)
        self.assertEqual(q["field"], "mechanical_room_schedule")
        answers["mechanical_room_schedule"] = {"Living Room": "natural", "Kitchen": "extract"}
        self.assertEqual(next_mep_question(self.plan, ["mechanical"], answers)["field"], "mechanical_plant_room_id")
        answers["mechanical_plant_room_id"] = "kitchen"
        self.assertIsNone(next_mep_question(self.plan, ["mechanical"], answers))

    def test_plumbing_interview_does_not_assume_water_or_drainage(self):
        answers = {
            "architectural_plan_approved": True,
            "jurisdiction": "Nigeria, Lagos",
            "discipline_standards": {"plumbing": "Approved project plumbing basis"},
            "water_source": "borehole_and_storage",
        }
        q = next_mep_question(self.plan, ["plumbing"], answers)
        self.assertEqual(q["field"], "plumbing_fixture_schedule")
        answers["plumbing_fixture_schedule"] = {"Bathroom": ["WC", "shower", "basin"], "Kitchen": ["sink"]}
        self.assertEqual(next_mep_question(self.plan, ["plumbing"], answers)["field"], "plumbing_stack_room_id")
        answers["plumbing_stack_room_id"] = "Bathroom"
        self.assertEqual(next_mep_question(self.plan, ["plumbing"], answers)["field"], "water_source_room_id")
        answers["water_source_room_id"] = "kitchen"
        self.assertEqual(next_mep_question(self.plan, ["plumbing"], answers)["field"], "drainage_strategy")

    def test_rejects_unknown_or_structural_discipline(self):
        with self.assertRaises(MEPIntakeError):
            next_mep_question(self.plan, ["structural"])

    def test_status_reports_completion_only_after_required_inputs(self):
        answers = {
            "architectural_plan_approved": True,
            "jurisdiction": "Nigeria",
            "discipline_standards": {"electrical": "IEC project design basis"},
            "electrical_supply": "single_phase",
            "electrical_room_schedule": {"Living Room": "lights and sockets"},
            "distribution_board_room_id": "kitchen",
        }
        status = mep_intake_status(self.plan, ["electrical"], answers)
        self.assertTrue(status["complete"])
        self.assertTrue(status["requires_discipline_engine_validation"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
