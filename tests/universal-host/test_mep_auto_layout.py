from __future__ import annotations

import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))

from mep_auto_layout import generate_mep_auto_layout, MEPAutoLayoutError
from mep_drawing_cli import build as build_mep_cli


class MEPAutoLayoutTests(unittest.TestCase):
    def plan(self):
        return {
            "schema_version": "1.0.0",
            "units": "mm",
            "building_name": "Automatic MEP Test",
            "building_type": "residential",
            "storey_name": "Ground Floor",
            "envelope": {"width_mm": 10000, "depth_mm": 8000},
            "wall_height_mm": 3000,
            "wall_thickness_mm": 200,
            "rooms": [
                {"id": "living", "name": "Living Room",
                 "rect": {"x_mm": 0, "y_mm": 0, "width_mm": 6000, "depth_mm": 5000}},
                {"id": "kitchen", "name": "Kitchen",
                 "rect": {"x_mm": 6000, "y_mm": 0, "width_mm": 4000, "depth_mm": 4000}},
                {"id": "bathroom", "name": "Bathroom",
                 "rect": {"x_mm": 6000, "y_mm": 4000, "width_mm": 3000, "depth_mm": 3000}},
            ],
        }

    def brief(self):
        return {
            "jurisdiction": "Nigeria, Lagos",
            "standards": {
                "electrical": "Project electrical design basis to be confirmed",
                "mechanical": "Project mechanical services design basis",
                "plumbing": "Project plumbing and drainage design basis",
            },
            "electrical": {
                "distribution_board_room_id": "kitchen",
                "lighting_points_by_room": {"living": 3, "kitchen": 2, "bathroom": 1},
                "socket_outlets_by_room": {"living": 4, "kitchen": 3, "bathroom": 1},
            },
            "mechanical": {
                "mechanical_plant_room_id": "kitchen",
                "supply_rooms": ["living"],
                "extract_rooms": ["kitchen", "bathroom"],
            },
            "plumbing": {
                "plumbing_stack_room_id": "bathroom",
                "water_source_room_id": "kitchen",
            },
        }

    def test_creates_room_aware_schematic_for_all_three_disciplines(self):
        result = generate_mep_auto_layout(
            self.plan(),
            architectural_plan_approved=True,
            requested_services=["electrical", "mechanical", "plumbing"],
            brief=self.brief(),
        )
        self.assertEqual(result["layout_generation"]["status"], "proposed_schematic")
        self.assertEqual(result["services"], ["electrical", "mechanical", "plumbing"])
        self.assertTrue(result["elements"])
        self.assertTrue(result["routes"])
        self.assertEqual(result["engineering_validation"]["status"], "not_performed")
        self.assertTrue(result["layout_generation"]["human_review_required"])
        self.assertTrue(result["layout_generation"]["default_spacing_is_not_a_code_rule"])
        counts = result["layout_generation"]["counts_by_discipline"]
        self.assertGreaterEqual(counts["electrical"]["devices"], 1)
        self.assertGreaterEqual(counts["mechanical"]["routes"], 1)
        self.assertGreaterEqual(counts["plumbing"]["routes"], 1)
        element_ids = {item["id"] for item in result["elements"]}
        self.assertIn("el-main-distribution-board", element_ids)
        self.assertIn("mech-main-fan", element_ids)
        self.assertIn("pl-soil-stack", element_ids)
        self.assertTrue(any(item["kind"] == "lighting_point" for item in result["elements"]))
        self.assertTrue(any(item["kind"] == "supply_grille" for item in result["elements"]))
        self.assertTrue(any(item["kind"] == "wc" for item in result["elements"]))
        for route in result["routes"]:
            self.assertGreaterEqual(len(route["points"]), 2)
            for point in route["points"]:
                self.assertGreaterEqual(point["x_mm"], 0)
                self.assertGreaterEqual(point["y_mm"], 0)
                self.assertLessEqual(point["x_mm"], 10000)
                self.assertLessEqual(point["y_mm"], 8000)

    def test_synthetic_reference_mode_does_not_claim_human_architectural_approval(self):
        plan = self.plan()
        plan["synthetic_reference"] = True
        plan["training_only"] = True
        brief = self.brief()
        brief["jurisdiction"] = "SYNTHETIC_TRAINING_ONLY"
        brief["standards"] = {
            "electrical": "Synthetic schematic only; no electrical code compliance claimed.",
            "mechanical": "Synthetic schematic only; no HVAC sizing or load calculations.",
            "plumbing": "Synthetic schematic only; no pipe sizing or drainage calculations.",
        }
        result = generate_mep_auto_layout(
            plan,
            architectural_plan_approved=False,
            requested_services=["electrical", "mechanical", "plumbing"],
            brief=brief,
            synthetic_reference_mode=True,
        )
        self.assertTrue(result["synthetic_reference_mode"])
        self.assertTrue(result["approval_required"])
        self.assertEqual(result["layout_generation"]["status"], "synthetic_schematic_not_for_construction")
        self.assertEqual(result["layout_generation"]["architectural_plan_approval"], "synthetic_input_not_human_approved")
        self.assertTrue(result["layout_generation"]["human_review_required"])
        self.assertEqual(result["engineering_validation"]["status"], "not_performed")

    def test_synthetic_reference_mode_requires_explicit_training_only_flags(self):
        with self.assertRaisesRegex(MEPAutoLayoutError, "explicitly flagged synthetic"):
            generate_mep_auto_layout(
                self.plan(),
                architectural_plan_approved=False,
                requested_services=["electrical"],
                brief=self.brief(),
                synthetic_reference_mode=True,
            )

    def test_offline_cli_returns_validated_mep_json_and_svg(self):
        request = {
            "architectural_plan": self.plan(),
            "architectural_plan_approved": True,
            "requested_services": ["electrical", "mechanical", "plumbing"],
            "brief": self.brief(),
        }
        result = build_mep_cli(request)
        self.assertEqual(result["drawing_type"], "coordinated_mep_floor_plan")
        self.assertIn("<svg", result["preview_svg"])
        self.assertEqual(result["cli_receipt"]["status"], "generated")
        self.assertTrue(result["cli_receipt"]["approval_required_before_native_host_write"])
        self.assertFalse(result["cli_receipt"]["basic_calculation_checks_performed"])
        self.assertFalse(result["cli_receipt"]["full_discipline_design_calculations_performed"])
        self.assertFalse(result["cli_receipt"]["engineering_compliance_certified"])
        self.assertFalse(result["cli_receipt"]["construction_approved"])

    def test_offline_cli_rejects_unapproved_architectural_plan(self):
        request = {
            "architectural_plan": self.plan(),
            "architectural_plan_approved": False,
            "requested_services": ["electrical"],
            "brief": self.brief(),
        }
        with self.assertRaisesRegex(MEPAutoLayoutError, "Approve the architectural"):
            build_mep_cli(request)

    def test_all_generated_devices_are_inside_their_assigned_room(self):
        plan = self.plan()
        result = generate_mep_auto_layout(
            plan,
            architectural_plan_approved=True,
            requested_services=["electrical", "mechanical", "plumbing"],
            brief=self.brief(),
        )
        rooms = {room["id"]: room["rect"] for room in plan["rooms"]}
        for item in result["elements"]:
            rect = rooms[item["room_id"]]
            self.assertGreaterEqual(item["x_mm"], rect["x_mm"])
            self.assertGreaterEqual(item["y_mm"], rect["y_mm"])
            self.assertLessEqual(item["x_mm"], rect["x_mm"] + rect["width_mm"])
            self.assertLessEqual(item["y_mm"], rect["y_mm"] + rect["depth_mm"])

    def test_rejects_unapproved_plan_and_missing_plant_or_stack_locations(self):
        with self.assertRaisesRegex(MEPAutoLayoutError, "Approve the architectural"):
            generate_mep_auto_layout(
                self.plan(), architectural_plan_approved=False,
                requested_services=["electrical"], brief=self.brief(),
            )
        bad = self.brief()
        del bad["mechanical"]["mechanical_plant_room_id"]
        with self.assertRaisesRegex(MEPAutoLayoutError, "mechanical_plant_room_id"):
            generate_mep_auto_layout(
                self.plan(), architectural_plan_approved=True,
                requested_services=["mechanical"], brief=bad,
            )
        bad = self.brief()
        bad["plumbing"]["plumbing_stack_room_id"] = "unknown"
        with self.assertRaisesRegex(MEPAutoLayoutError, "plumbing_stack_room_id"):
            generate_mep_auto_layout(
                self.plan(), architectural_plan_approved=True,
                requested_services=["plumbing"], brief=bad,
            )

    def test_utility_floor_drain_has_no_cold_water_supply_route(self):
        plan = self.plan()
        plan["rooms"].extend([
            {"id": "utility", "name": "Utility Room", "space_type": "utility",
             "rect": {"x_mm": 0, "y_mm": 5000, "width_mm": 3000, "depth_mm": 3000}},
            {"id": "plant", "name": "Plant Room", "space_type": "plant",
             "rect": {"x_mm": 3000, "y_mm": 5000, "width_mm": 3000, "depth_mm": 3000}},
        ])
        brief = self.brief()
        brief["plumbing"]["plumbing_stack_room_id"] = "bathroom"
        brief["plumbing"]["water_source_room_id"] = "kitchen"
        result = generate_mep_auto_layout(
            plan,
            architectural_plan_approved=True,
            requested_services=["plumbing"],
            brief=brief,
        )
        utility_devices = [item for item in result["elements"] if item["room_id"] == "utility"]
        self.assertEqual([item["kind"] for item in utility_devices], ["floor_drain"])
        self.assertFalse(any("utility" in route["id"] and route["kind"] == "cold_water" for route in result["routes"]))

    def test_rejects_invalid_count_and_fixture_override(self):
        bad = self.brief()
        bad["electrical"]["lighting_points_by_room"]["living"] = -1
        with self.assertRaisesRegex(MEPAutoLayoutError, "Lighting point count"):
            generate_mep_auto_layout(
                self.plan(), architectural_plan_approved=True,
                requested_services=["electrical"], brief=bad,
            )
        bad = self.brief()
        bad["plumbing"]["fixtures_by_room"] = {"bathroom": ["fireplace"]}
        with self.assertRaisesRegex(MEPAutoLayoutError, "Unsupported fixture"):
            generate_mep_auto_layout(
                self.plan(), architectural_plan_approved=True,
                requested_services=["plumbing"], brief=bad,
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
