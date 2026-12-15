from __future__ import annotations

import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))

from architectural_workflow import (
    BuildingModelError,
    build_from_approved_ground_floor,
    create_plan_intent,
)
from building_model import validate_building_model
from mep_design import MEPDesignError, generate_mep_package
from staircase_design import (
    StaircaseDesignError,
    candidate_staircase_locations,
    derive_staircase_geometry,
    staircase_catalog,
)
from planscript_adapter import PlanScriptIntegrationError, solve_architectural_plan


def floor_plan() -> dict:
    return {
        "schema_version": "1.0.0",
        "units": "mm",
        "building_name": "Two-bedroom house",
        "building_type": "residential",
        "storey_name": "Ground Floor",
        "envelope": {"width_mm": 12000, "depth_mm": 18000},
        "wall_height_mm": 3000,
        "wall_thickness_mm": 200,
        "rooms": [
            {"id": "living", "name": "Living Room", "kind": "living",
             "rect": {"x_mm": 0, "y_mm": 0, "width_mm": 6000, "depth_mm": 5000}},
            {"id": "kitchen", "name": "Kitchen", "kind": "kitchen",
             "rect": {"x_mm": 6000, "y_mm": 0, "width_mm": 3000, "depth_mm": 5000}},
            {"id": "laundry", "name": "Laundry", "kind": "laundry",
             "rect": {"x_mm": 9000, "y_mm": 0, "width_mm": 3000, "depth_mm": 3000}},
            {"id": "master", "name": "Master Bedroom", "kind": "bedroom",
             "rect": {"x_mm": 0, "y_mm": 5000, "width_mm": 4000, "depth_mm": 4000}},
            {"id": "bedroom-2", "name": "Bedroom 2", "kind": "bedroom",
             "rect": {"x_mm": 4000, "y_mm": 5000, "width_mm": 4000, "depth_mm": 4000}},
            {"id": "bathroom", "name": "Bathroom", "kind": "bathroom",
             "rect": {"x_mm": 8000, "y_mm": 5000, "width_mm": 3000, "depth_mm": 4000}},
            {"id": "dining", "name": "Dining Room", "kind": "dining",
             "rect": {"x_mm": 0, "y_mm": 9000, "width_mm": 5000, "depth_mm": 3500}},
        ],
    }


def room_program() -> list[dict]:
    return [
        {"id": "foyer", "name": "Entrance Foyer", "min_area_m2": 5},
        {"id": "stairwell", "name": "Stairwell / floor opening", "min_area_m2": 7},
        {"id": "living", "name": "Living Room", "min_area_m2": 20},
        {"id": "dining", "name": "Dining Room", "min_area_m2": 8},
        {"id": "kitchen", "name": "Kitchen", "min_area_m2": 8},
        {"id": "master", "name": "Master Bedroom", "min_area_m2": 14},
        {"id": "bedroom-2", "name": "Bedroom 2", "min_area_m2": 11},
        {"id": "bathroom", "name": "Bathroom", "min_area_m2": 5},
    ]


def two_storey_options() -> dict:
    return {
        "ground_floor_plan": floor_plan(),
        "building_name": "Two-bedroom test house",
        "storey_count": 2,
        "storey_heights_mm": [3000, 3000],
        "roof": {"type": "gable", "height_mm": 2400},
        "staircase": {
            "shape": "u",
            "clear_width_mm": 1000,
            "orientation": "right",
            "preferred_zone": "rear_right",
            "edge_clearance_mm": 200,
        },
        "services_requested": ["architectural"],
        "ground_floor_approved": True,
    }


class StaircaseDesignTests(unittest.TestCase):
    def test_catalogue_exposes_four_real_stair_families(self):
        self.assertEqual(
            [item["id"] for item in staircase_catalog()],
            ["straight", "l", "u", "spiral"],
        )

    def test_u_stair_has_two_flights_and_a_shared_upper_floor_opening(self):
        stair = derive_staircase_geometry(
            storey_height_mm=3000, shape="u", clear_width_mm=1000,
            location={"x_mm": 5000, "y_mm": 7000},
        )
        self.assertEqual(len(stair["flights"]), 2)
        self.assertEqual(stair["footprint"], stair["opening"])
        self.assertGreater(stair["riser_count"], 0)
        self.assertEqual(stair["code_compliance"], "not_assessed")

    def test_rejects_unsupported_stair_family(self):
        with self.assertRaises(StaircaseDesignError):
            derive_staircase_geometry(
                storey_height_mm=3000, shape="escalator",
                location={"x_mm": 0, "y_mm": 0},
            )

    def test_stair_location_candidates_stay_inside_the_confirmed_footprint(self):
        locations = candidate_staircase_locations(12000, 18000, 2150, 3216, "rear_right")
        self.assertGreaterEqual(len(locations), 1)
        self.assertTrue(all(p["x_mm"] >= 0 and p["y_mm"] >= 0 for p in locations))


class ArchitecturalReplicationTests(unittest.TestCase):
    def test_requires_ground_floor_approval_before_replication(self):
        options = two_storey_options()
        options["ground_floor_approved"] = False
        with self.assertRaisesRegex(BuildingModelError, "Approve the ground-floor"):
            build_from_approved_ground_floor(ground_floor_plan=options.pop("ground_floor_plan"), **options)

    def test_refuses_multi_storey_without_a_staircase_choice(self):
        options = two_storey_options()
        options["staircase"] = None
        with self.assertRaisesRegex(BuildingModelError, "staircase choice is required"):
            build_from_approved_ground_floor(ground_floor_plan=options.pop("ground_floor_plan"), **options)

    def test_duplicates_approved_ground_floor_and_preserves_stair_opening(self):
        options = two_storey_options()
        result = build_from_approved_ground_floor(
            ground_floor_plan=options.pop("ground_floor_plan"), **options
        )
        model = result["building_model"]
        self.assertEqual(len(model["levels"]), 2)
        self.assertEqual(len(model["vertical_circulation"]), 1)
        self.assertEqual(
            model["levels"][0]["floor_plan"]["rooms"],
            model["levels"][1]["floor_plan"]["rooms"],
        )
        voids = [
            room for room in model["levels"][1]["floor_plan"]["rooms"]
            if room["kind"] == "stairwell"
        ]
        self.assertEqual(len(voids), 1)
        stair = model["vertical_circulation"][0]
        self.assertEqual(stair["opening"], stair["footprint"])
        self.assertEqual(result["workflow"]["upper_floor_strategy"],
                         "duplicate_ground_floor_then_preserve_stair_opening")
        self.assertEqual(len(result["elevations"]["elevation_views"]), 4)

    def test_upper_floor_override_must_preserve_the_stairwell(self):
        options = two_storey_options()
        no_void = floor_plan()
        options["upper_floor_overrides"] = {"First Floor": no_void}
        with self.assertRaisesRegex(BuildingModelError, "preserve the stairwell void"):
            build_from_approved_ground_floor(ground_floor_plan=options.pop("ground_floor_plan"), **options)

    def test_plan_intent_has_no_non_schema_fields(self):
        intent = create_plan_intent(
            footprint_width_mm=18000,
            footprint_depth_mm=14000,
            room_program=room_program(),
            include_stairwell=True,
        )
        self.assertNotIn("solver_metadata", intent)
        self.assertIn("bands", intent)
        self.assertIn("depths", intent)
        self.assertIn("stairwell", [room["type"] for room in intent["rooms"]])
        by_id = {room["id"]: room for room in intent["rooms"]}
        self.assertGreaterEqual(by_id["master"]["targetArea"], by_id["master"]["minArea"])
        self.assertTrue(intent["hard"]["allRoomsReachable"])
        self.assertIn("stairwell", by_id)
        self.assertNotIn("nextai-circulation-hall", by_id)


class MEPDrawingTests(unittest.TestCase):
    def test_architectural_plan_generates_separate_source_linked_mep_sheets(self):
        result = generate_mep_package(
            floor_plan(),
            services=["electrical", "mechanical", "plumbing"],
            jurisdiction={"country": "Nigeria", "code": "User-confirmed applicable editions"},
            electrical={"panel_location": {"x_mm": 11000, "y_mm": 16000}},
            mechanical={
                "system_type": "split_ac",
                "plant_location": {"x_mm": 11000, "y_mm": 15000},
            },
            plumbing={"riser_location": {"x_mm": 10000, "y_mm": 6000}},
            floor_id="ground",
        )
        self.assertEqual(set(result["sheets"]), {"electrical", "mechanical", "plumbing"})
        source_hash = result["source"]["source_plan_hash"]
        self.assertEqual(len(source_hash), 64)
        for sheet in result["sheets"].values():
            self.assertEqual(sheet["source_plan_hash"], source_hash)
            self.assertEqual(sheet["design_status"], "proposed")
            self.assertEqual(sheet["sizing_status"], "not_calculated")
            self.assertGreater(len(sheet.get("devices", sheet.get("fixtures", []))), 0)

    def test_mep_requires_a_declared_jurisdiction_and_selected_equipment_locations(self):
        with self.assertRaisesRegex(MEPDesignError, "Declare country"):
            generate_mep_package(
                floor_plan(), services=["electrical"], jurisdiction={},
                electrical={"panel_location": {"x_mm": 1000, "y_mm": 1000}},
            )
        with self.assertRaisesRegex(MEPDesignError, "panel location"):
            generate_mep_package(
                floor_plan(), services=["electrical"],
                jurisdiction={"country": "Nigeria", "code": "Declared standard"},
            )

    def test_structural_design_is_not_a_supported_nextai_discipline(self):
        with self.assertRaisesRegex(MEPDesignError, "Choose one or more MEP"):
            generate_mep_package(
                floor_plan(), services=["structural"],
                jurisdiction={"country": "Nigeria", "code": "Declared standard"},
            )


class PlanScriptProductionBridgeTests(unittest.TestCase):
    def test_confirmed_room_program_produces_validated_plan_options(self):
        solver_entry = ROOT / "research" / "vendor" / "planscript" / "dist" / "index.js"
        if not solver_entry.is_file():
            self.skipTest("Pinned PlanScript submodule has not been built in this environment.")
        result = solve_architectural_plan(
            building_name="Two-bedroom house",
            footprint_width_mm=18000,
            footprint_depth_mm=14000,
            room_program=room_program(),
            include_stairwell=True,
            stair_preferred_zone="center",
            profiles=("traditional", "mirrored", "open"),
            timeout_seconds=120,
        )
        self.assertEqual(result["engine_revision"], "6b0a0c08ec4e58ac8001681833fd03546cd144ab")
        self.assertGreaterEqual(len(result["alternatives"]), 1)
        for option in result["alternatives"]:
            self.assertEqual(option["validation"]["no_room_overlap"], True)
            self.assertGreaterEqual(option["floor_plan"]["envelope"]["width_mm"], 18000 - 1)
            self.assertIn("preview_svg", option)


if __name__ == "__main__":
    unittest.main(verbosity=2)
