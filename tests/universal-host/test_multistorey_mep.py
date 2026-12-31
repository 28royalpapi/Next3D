from __future__ import annotations

import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))

from building_level_stack import assemble_level_stack
from multistorey_mep import (
    MultiStoreyMEPError,
    generate_multistorey_mep_auto_layout,
)


class MultiStoreyMEPTests(unittest.TestCase):
    def stack(self):
        return assemble_level_stack(
            plot={"width_mm": 20000, "depth_mm": 24000},
            levels=[
                {
                    "level_id": "ground",
                    "level_name": "Ground Floor",
                    "floor_to_floor_height_mm": 4200,
                    "clear_ceiling_height_mm": 3900,
                    "slab_thickness_mm": 200,
                    "ceiling_service_zone_mm": 100,
                    "floor_plate": {
                        "x_mm": 0, "y_mm": 0,
                        "width_mm": 12000, "depth_mm": 18000,
                    },
                },
                {
                    "level_id": "first",
                    "level_name": "First Floor",
                    "floor_to_floor_height_mm": 3200,
                    "clear_ceiling_height_mm": 2800,
                    "slab_thickness_mm": 200,
                    "ceiling_service_zone_mm": 100,
                    "floor_plate": {
                        "x_mm": 1500, "y_mm": 1000,
                        "width_mm": 9000, "depth_mm": 14000,
                    },
                },
            ],
        )

    def plan(self, width, depth, storey):
        return {
            "schema_version": "1.0.0",
            "units": "mm",
            "building_name": "Independent Plate House",
            "building_type": "residential",
            "storey_name": storey,
            "envelope": {"width_mm": width, "depth_mm": depth},
            "wall_height_mm": 2700,
            "wall_thickness_mm": 150,
            "rooms": [
                {
                    "id": "living",
                    "name": "Living Room",
                    "rect": {
                        "x_mm": 0, "y_mm": 0,
                        "width_mm": width * 0.6, "depth_mm": depth * 0.6,
                    },
                },
                {
                    "id": "kitchen",
                    "name": "Kitchen",
                    "rect": {
                        "x_mm": width * 0.6, "y_mm": 0,
                        "width_mm": width * 0.4, "depth_mm": depth * 0.4,
                    },
                },
                {
                    "id": "bathroom",
                    "name": "Bathroom",
                    "rect": {
                        "x_mm": width * 0.6, "y_mm": depth * 0.5,
                        "width_mm": width * 0.3, "depth_mm": depth * 0.3,
                    },
                },
            ],
        }

    def brief(self):
        return {
            "jurisdiction": "Nigeria, Lagos",
            "standards": {
                "electrical": "Electrical design basis for professional review",
                "mechanical": "Mechanical design basis for professional review",
                "plumbing": "Plumbing and drainage basis for professional review",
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

    def inputs(self):
        stack = self.stack()
        return (
            stack,
            {
                "ground": self.plan(12000, 18000, "Ground Floor"),
                "first": self.plan(9000, 14000, "First Floor"),
            },
            {"ground": True, "first": True},
            {"ground": self.brief(), "first": self.brief()},
        )

    def test_clear_ceiling_fallback_uses_the_current_floor_plan_not_an_undefined_variable(self):
        source = (ROOT / "adapters" / "universal-host" / "multistorey_mep.py").read_text(encoding="utf-8")
        self.assertIn('floor_plan.get("wall_height_mm", 0)', source)
        self.assertIsNone(__import__("re").search(r'(?<!floor_)\\bplan\\.get\\("wall_height_mm", 0\\)', source))

    def test_creates_separate_floor_and_discipline_sheets(self):
        stack, plans, approvals, briefs = self.inputs()
        result = generate_multistorey_mep_auto_layout(
            stack,
            architectural_plans_by_level=plans,
            architectural_approvals_by_level=approvals,
            requested_services=["electrical", "mechanical", "plumbing"],
            briefs_by_level=briefs,
        )
        self.assertEqual(result["drawing_type"], "multi_storey_mep_sheet_package")
        self.assertEqual(result["level_count"], 2)
        self.assertEqual(result["sheet_count"], 6)
        self.assertTrue(result["approval_required_before_native_host_write"])
        self.assertFalse(result["construction_approved"])
        self.assertFalse(result["engineering_compliance_certified"])
        self.assertEqual(
            {sheet["sheet_id"] for sheet in result["sheets"]},
            {
                "ground-electrical", "ground-mechanical", "ground-plumbing",
                "first-electrical", "first-mechanical", "first-plumbing",
            },
        )
        self.assertEqual(
            {sheet["title"] for sheet in result["sheets"]},
            {
                "Ground Floor — Electrical", "Ground Floor — Mechanical", "Ground Floor — Plumbing",
                "First Floor — Electrical", "First Floor — Mechanical", "First Floor — Plumbing",
            },
        )
        upper = next(sheet for sheet in result["sheets"] if sheet["sheet_id"] == "first-electrical")
        self.assertEqual(upper["coordinate_space"], "floor_local")
        self.assertEqual(upper["floor_plate"]["x_mm"], 1500)
        self.assertEqual(upper["floor_plate"]["width_mm"], 9000)
        self.assertEqual(upper["finished_floor_elevation_mm"], 4200)
        self.assertEqual(upper["drawing"]["storey_name"], "First Floor")
        self.assertEqual(upper["drawing"]["services"], ["electrical"])
        self.assertIn("<svg", upper["preview_svg"])
        self.assertTrue(upper["drawing"]["elements"])
        self.assertTrue(upper["drawing"]["routes"])

    def test_does_not_overlay_distinct_upper_floor_plate_on_ground_floor(self):
        stack, plans, approvals, briefs = self.inputs()
        result = generate_multistorey_mep_auto_layout(
            stack,
            architectural_plans_by_level=plans,
            architectural_approvals_by_level=approvals,
            requested_services=["plumbing"],
            briefs_by_level=briefs,
        )
        ground = next(s for s in result["sheets"] if s["sheet_id"] == "ground-plumbing")
        first = next(s for s in result["sheets"] if s["sheet_id"] == "first-plumbing")
        self.assertNotEqual(ground["floor_plate"], first["floor_plate"])
        self.assertEqual(ground["drawing"]["envelope"]["width_mm"], 12000)
        self.assertEqual(first["drawing"]["envelope"]["width_mm"], 9000)
        self.assertEqual(ground["finished_floor_elevation_mm"], 0)
        self.assertEqual(first["finished_floor_elevation_mm"], 4200)

    def test_requires_plan_approval_for_every_storey(self):
        stack, plans, approvals, briefs = self.inputs()
        approvals["first"] = False
        with self.assertRaisesRegex(MultiStoreyMEPError, "first.*explicitly approved"):
            generate_multistorey_mep_auto_layout(
                stack,
                architectural_plans_by_level=plans,
                architectural_approvals_by_level=approvals,
                requested_services=["electrical"],
                briefs_by_level=briefs,
            )

    def test_rejects_missing_storey_plan_instead_of_duplicating_ground_floor(self):
        stack, plans, approvals, briefs = self.inputs()
        del plans["first"]
        with self.assertRaisesRegex(MultiStoreyMEPError, "missing first"):
            generate_multistorey_mep_auto_layout(
                stack,
                architectural_plans_by_level=plans,
                architectural_approvals_by_level=approvals,
                requested_services=["electrical"],
                briefs_by_level=briefs,
            )

    def test_rejects_upper_floor_plan_with_ground_floor_dimensions(self):
        stack, plans, approvals, briefs = self.inputs()
        plans["first"] = self.plan(12000, 18000, "First Floor")
        with self.assertRaisesRegex(MultiStoreyMEPError, "must use a floor-local envelope"):
            generate_multistorey_mep_auto_layout(
                stack,
                architectural_plans_by_level=plans,
                architectural_approvals_by_level=approvals,
                requested_services=["electrical"],
                briefs_by_level=briefs,
            )

    def test_requires_independent_mep_design_basis_on_each_floor(self):
        stack, plans, approvals, briefs = self.inputs()
        del briefs["first"]["standards"]["plumbing"]
        with self.assertRaisesRegex(MultiStoreyMEPError, "First Floor.*plumbing"):
            generate_multistorey_mep_auto_layout(
                stack,
                architectural_plans_by_level=plans,
                architectural_approvals_by_level=approvals,
                requested_services=["plumbing"],
                briefs_by_level=briefs,
            )

    def test_rejects_a_missing_floor_brief(self):
        stack, plans, approvals, briefs = self.inputs()
        del briefs["first"]
        with self.assertRaisesRegex(MultiStoreyMEPError, "missing first"):
            generate_multistorey_mep_auto_layout(
                stack,
                architectural_plans_by_level=plans,
                architectural_approvals_by_level=approvals,
                requested_services=["mechanical"],
                briefs_by_level=briefs,
            )


    def test_integrates_explicit_vertical_riser_proposal_into_multistorey_package(self):
        stack, plans, approvals, briefs = self.inputs()
        riser = {
            "route_id": "R-PL-01",
            "service": "plumbing",
            "system_id": "soil-stack-01",
            "shaft_id": "bathroom-shaft-01",
            "from_level_id": "ground",
            "to_level_id": "first",
            "start_point_mm": [5000, 6000, 0],
            "end_point_mm": [5000, 6000, 4200],
            "source_reference": "approved architectural shaft GA-01",
        }
        result = generate_multistorey_mep_auto_layout(
            stack, architectural_plans_by_level=plans,
            architectural_approvals_by_level=approvals,
            requested_services=["plumbing"], briefs_by_level=briefs,
            riser_routes=[riser],
        )
        self.assertEqual(result["riser_coordination"]["status"], "geometry_continuity_verified")
        self.assertEqual(result["riser_coordination"]["route_count"], 1)
        self.assertFalse(result["riser_coordination"]["engineering_design_performed"])

    def test_rejects_invalid_riser_instead_of_silently_ignoring_it(self):
        stack, plans, approvals, briefs = self.inputs()
        riser = {
            "route_id": "R-PL-01", "service": "plumbing",
            "system_id": "soil-stack-01", "shaft_id": "bathroom-shaft-01",
            "from_level_id": "ground", "to_level_id": "first",
            "start_point_mm": [5000, 6000, 0],
            "end_point_mm": [5100, 6000, 4200],
            "source_reference": "approved architectural shaft GA-01",
        }
        with self.assertRaisesRegex(MultiStoreyMEPError, "not vertically aligned"):
            generate_multistorey_mep_auto_layout(
                stack, architectural_plans_by_level=plans,
                architectural_approvals_by_level=approvals,
                requested_services=["plumbing"], briefs_by_level=briefs,
                riser_routes=[riser],
            )

if __name__ == "__main__":
    unittest.main(verbosity=2)
