from __future__ import annotations

import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "training" / "nextai" / "operator_phase3"))

from build_toolbar_action_dataset import (
    ARCHITECTURE_CHECKS,
    FLOOR_PLAN_RECONSTRUCTION_RULES,
    apply_floor_plan_reconstruction_training,
)


class Phase3FloorPlanTrainingContractTests(unittest.TestCase):
    def test_architecture_example_receives_rules_in_system_prompt_and_structured_context(self):
        example = {"messages": [{"role": "system", "content": "You are NextAI."}]}
        context = {}
        result = apply_floor_plan_reconstruction_training(
            example, context, "architectural_building"
        )
        self.assertIn("real gap in its correct host wall", example["messages"][0]["content"])
        contract = result["floor_plan_reconstruction_contract"]
        self.assertEqual(contract["required_rules"], [FLOOR_PLAN_RECONSTRUCTION_RULES])
        self.assertEqual(contract["required_native_validation_checks"], sorted(ARCHITECTURE_CHECKS))
        self.assertIn("Never invent an opening", contract["required_rules"][0])

    def test_coordinated_mep_example_receives_same_building_architectural_rules(self):
        example = {"messages": [{"role": "system", "content": "You are NextAI."}]}
        context = {}
        result = apply_floor_plan_reconstruction_training(
            example, context, "coordinated_mep_building"
        )
        self.assertIn("PHASE 3 FLOOR-PLAN PRINCIPLES", example["messages"][0]["content"])
        self.assertEqual(
            len(result["floor_plan_reconstruction_contract"]["required_native_validation_checks"]),
            7,
        )

    def test_mechanical_example_does_not_receive_residential_floor_plan_rules(self):
        example = {"messages": [{"role": "system", "content": "You are NextAI."}]}
        context = {}
        result = apply_floor_plan_reconstruction_training(
            example, context, "mechanical_component_assembly"
        )
        self.assertNotIn("PHASE 3 FLOOR-PLAN PRINCIPLES", example["messages"][0]["content"])
        self.assertNotIn("floor_plan_reconstruction_contract", result)


if __name__ == "__main__":
    unittest.main(verbosity=2)
