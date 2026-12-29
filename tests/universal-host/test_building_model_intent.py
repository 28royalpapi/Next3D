from __future__ import annotations

import json
import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))

from building_model_intent import (
    BuildingModelIntentError,
    validate_building_model_intent,
)

SCHEMA_PATH = ROOT / "adapters" / "universal-host" / "building-model-intent.schema.v1.json"


def floor_plan(name: str, wall_height_mm: int = 3000) -> dict:
    return {
        "schema_version": "1.0.0",
        "units": "mm",
        "building_name": "NextAI test house",
        "storey_name": name,
        "envelope": {"width_mm": 12000, "depth_mm": 18000},
        "wall_height_mm": wall_height_mm,
        "wall_thickness_mm": 200,
        "rooms": [
            {"id": f"{name}-living", "name": "Living Room",
             "rect": {"x_mm": 0, "y_mm": 0, "width_mm": 5000, "depth_mm": 5000}},
            {"id": f"{name}-kitchen", "name": "Kitchen",
             "rect": {"x_mm": 5000, "y_mm": 0, "width_mm": 4000, "depth_mm": 5000}},
        ],
    }


def sample_intent() -> dict:
    return {
        "contract_version": "nextai.building-model-intent.v1",
        "schema_version": "1.0.0",
        "units": "mm",
        "building": {
            "name": "Two-storey NextAI test house",
            "footprint": {"width_mm": 12000, "depth_mm": 18000},
        },
        "levels": [
            {"id": "ground", "name": "Ground Floor", "elevation_mm": 0,
             "floor_to_floor_height_mm": 3200, "clear_ceiling_height_mm": 3000,
             "slab_thickness_mm": 200, "floor_plan": floor_plan("Ground Floor")},
            {"id": "first", "name": "First Floor", "elevation_mm": 3200,
             "floor_to_floor_height_mm": 3000, "clear_ceiling_height_mm": 2800,
             "slab_thickness_mm": 200, "floor_plan": floor_plan("First Floor", 2800)},
        ],
        "vertical_circulation": [{
            "id": "main-stair", "kind": "staircase", "shape": "half_turn",
            "lower_level_id": "ground", "upper_level_id": "first",
            "clear_width_mm": 1000,
            "footprint": {"x_mm": 9500, "y_mm": 6000, "width_mm": 2200, "depth_mm": 4200},
            "opening": {"x_mm": 10000, "y_mm": 6500, "width_mm": 1200, "depth_mm": 3000},
        }],
        "roof": {"type": "gable", "height_mm": 2400},
        "engineering": {"services_requested": ["architectural"]},
        "three_dimensional_intent": {
            "mode": "native_parametric_model",
            "objects": ["walls", "floor_slabs", "slab_openings", "stairs", "roof"],
            "editable_native_geometry": True,
        },
        "dimensions": [{
            "id": "overall-width", "target": "building.footprint.width_mm",
            "axis": "x", "value_mm": 12000, "status": "confirmed",
            "source": "User-confirmed site brief", "confidence": 1.0,
        }],
        "uncertainty_register": [{
            "field": "building.footprint.width_mm", "status": "confirmed",
            "value": 12000, "source": "User-confirmed site brief", "confidence": 1.0,
        }],
        "planning_disposition": "actions_proposed",
        "mutation_permitted": False,
    }


class BuildingModelIntentTests(unittest.TestCase):
    def test_schema_is_machine_readable_and_covers_all_required_design_domains(self):
        schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        self.assertEqual(schema["$schema"], "https://json-schema.org/draft/2020-12/schema")
        self.assertEqual(schema["properties"]["contract_version"]["const"], "nextai.building-model-intent.v1")
        for field in (
            "building", "levels", "vertical_circulation", "roof", "engineering",
            "three_dimensional_intent", "uncertainty_register",
        ):
            self.assertIn(field, schema["required"])
        for definition in (
            "floorPlan", "room", "opening", "void", "verticalRoute",
            "mepIntent", "threeDimensionalIntent", "uncertainty",
        ):
            self.assertIn(definition, schema["$defs"])
        self.assertEqual(
            schema["$defs"]["verticalRoute"]["properties"]["shape"]["enum"],
            ["straight", "l", "dog_leg", "half_turn", "spiral"],
        )
        self.assertIn(
            "requires_clarification",
            schema["properties"]["planning_disposition"]["enum"],
        )
        self.assertIn("planning_disposition", schema["required"])
        self.assertIn("plot", schema["$defs"]["floorPlan"]["properties"])
        self.assertIn("ridge_direction", schema["$defs"]["floorPlan"]["properties"]["roof"]["properties"])
        self.assertEqual(schema["properties"]["mutation_permitted"]["const"], False)

    def test_validates_two_storeys_and_distinguishes_dog_leg_from_open_well_half_turn(self):
        intent = sample_intent()
        result = validate_building_model_intent(intent)
        self.assertEqual(len(result["building_model"]["levels"]), 2)
        self.assertEqual(result["building_model"]["vertical_circulation"][0]["shape"], "half_turn")
        self.assertEqual(result["native_execution_status"], "NOT_EXECUTED")
        intent["vertical_circulation"][0]["shape"] = "dog_leg"
        result = validate_building_model_intent(intent)
        self.assertEqual(result["building_model"]["vertical_circulation"][0]["shape"], "dog_leg")

    def test_unknown_critical_dimension_requires_a_question_and_clarification_disposition(self):
        intent = sample_intent()
        intent["uncertainty_register"].append({
            "field": "levels.first.elevation_mm", "status": "unknown",
            "value": None, "source": "Not supplied", "confidence": 0.0,
            "question": "Please confirm the first-floor elevation.",
        })
        intent["planning_disposition"] = "requires_clarification"
        result = validate_building_model_intent(intent)
        self.assertEqual(result["planning_disposition"], "requires_clarification")
        self.assertFalse(result["mutation_permitted"])

    def test_rejects_unknown_value_without_question(self):
        intent = sample_intent()
        intent["uncertainty_register"].append({
            "field": "levels.first.elevation_mm", "status": "unknown",
            "value": None, "source": "Not supplied", "confidence": 0.0,
        })
        intent["planning_disposition"] = "requires_clarification"
        with self.assertRaisesRegex(BuildingModelIntentError, "specific question"):
            validate_building_model_intent(intent)

    def test_rejects_assumption_disguised_as_an_actionable_plan(self):
        intent = sample_intent()
        intent["uncertainty_register"].append({
            "field": "stairs.clear_width_mm", "status": "assumed",
            "value": 1000, "source": "Typical default", "confidence": 0.4,
            "question": "Please confirm the clear stair width.",
        })
        with self.assertRaisesRegex(BuildingModelIntentError, "requires_clarification"):
            validate_building_model_intent(intent)

    def test_never_allows_design_intent_to_authorise_native_mutation(self):
        intent = sample_intent()
        intent["mutation_permitted"] = True
        with self.assertRaisesRegex(BuildingModelIntentError, "never authorises native mutation"):
            validate_building_model_intent(intent)

    def test_mep_requires_a_declared_jurisdiction(self):
        intent = sample_intent()
        intent["engineering"]["services_requested"].append("electrical")
        with self.assertRaisesRegex(BuildingModelIntentError, "code jurisdiction"):
            validate_building_model_intent(intent)
        intent["engineering"]["jurisdiction"] = {
            "country": "Nigeria", "code": "User-confirmed project design basis",
        }
        result = validate_building_model_intent(intent)
        self.assertIn("electrical", result["building_model"]["engineering"]["services_requested"])

    def test_rejects_unsupported_three_dimensional_object(self):
        intent = sample_intent()
        intent["three_dimensional_intent"]["objects"].append("structural_beams")
        with self.assertRaisesRegex(BuildingModelIntentError, "Unsupported 3D intent"):
            validate_building_model_intent(intent)
