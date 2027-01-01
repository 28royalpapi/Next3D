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


    def test_integrates_network_topology_and_explicit_cross_discipline_clearance(self):
        stack, plans, approvals, briefs = self.inputs()
        network = {
            "routes": [{
                "route_id": "PL-01", "service": "plumbing", "system_id": "cold-water",
                "from_node_id": "pump", "to_node_id": "stack",
            }],
            "junctions": [
                {"node_id": "pump", "service": "plumbing", "system_id": "cold-water",
                 "fitting_type": "terminal", "source_reference": "pump equipment schedule"},
                {"node_id": "stack", "service": "plumbing", "system_id": "cold-water",
                 "fitting_type": "terminal", "source_reference": "approved stack location"},
            ],
        }
        clearance = {
            "routes": [
                {"route_id": "PL-R", "service": "plumbing",
                 "start_point_mm": [1000, 1000, 0], "end_point_mm": [1000, 1000, 4200],
                 "profile_width_mm": 100, "profile_depth_mm": 100},
                {"route_id": "EL-R", "service": "electrical",
                 "start_point_mm": [500, 1000, 0], "end_point_mm": [500, 1000, 4200],
                 "profile_width_mm": 100, "profile_depth_mm": 100},
            ],
            "clearance_rules": [{
                "service_a": "plumbing", "service_b": "electrical",
                "minimum_clearance_mm": 100,
                "design_basis": "project reviewed MEP coordination matrix",
                "source_reference": "MEP-COORD-01",
            }],
        }
        result = generate_multistorey_mep_auto_layout(
            stack, architectural_plans_by_level=plans,
            architectural_approvals_by_level=approvals,
            requested_services=["plumbing"], briefs_by_level=briefs,
            network_topology=network, cross_discipline_clearance=clearance,
        )
        self.assertEqual(result["network_topology"]["status"], "topology_validated")
        self.assertEqual(result["cross_discipline_clearance"]["status"], "submitted_riser_clearances_verified")
        self.assertFalse(result["network_topology"]["native_network_readback_performed"])
        self.assertFalse(result["cross_discipline_clearance"]["whole_building_clash_detection_performed"])

    def test_rejects_branch_topology_with_incomplete_junction_degrees(self):
        stack, plans, approvals, briefs = self.inputs()
        network = {
            "routes": [
                {"route_id": "R1", "service": "plumbing", "system_id": "soil",
                 "from_node_id": "a", "to_node_id": "tee"},
                {"route_id": "R2", "service": "plumbing", "system_id": "soil",
                 "from_node_id": "tee", "to_node_id": "b"},
            ],
            "junctions": [
                {"node_id": "a", "service": "plumbing", "system_id": "soil",
                 "fitting_type": "terminal", "source_reference": "fixture A"},
                {"node_id": "tee", "service": "plumbing", "system_id": "soil",
                 "fitting_type": "tee", "native_fitting_reference": "tee type",
                 "source_reference": "approved branch"},
                {"node_id": "b", "service": "plumbing", "system_id": "soil",
                 "fitting_type": "terminal", "source_reference": "fixture B"},
            ],
        }
        with self.assertRaisesRegex(MultiStoreyMEPError, "topology preflight failed"):
            generate_multistorey_mep_auto_layout(
                stack, architectural_plans_by_level=plans,
                architectural_approvals_by_level=approvals,
                requested_services=["plumbing"], briefs_by_level=briefs,
                network_topology=network,
            )

    def test_rejects_cross_discipline_riser_clearance_collision(self):
        stack, plans, approvals, briefs = self.inputs()
        clearance = {
            "routes": [
                {"route_id": "PL-R", "service": "plumbing",
                 "start_point_mm": [1000, 1000, 0], "end_point_mm": [1000, 1000, 4200],
                 "profile_width_mm": 100, "profile_depth_mm": 100},
                {"route_id": "EL-R", "service": "electrical",
                 "start_point_mm": [1150, 1000, 0], "end_point_mm": [1150, 1000, 4200],
                 "profile_width_mm": 100, "profile_depth_mm": 100},
            ],
            "clearance_rules": [{
                "service_a": "plumbing", "service_b": "electrical",
                "minimum_clearance_mm": 100,
                "design_basis": "project reviewed MEP coordination matrix",
                "source_reference": "MEP-COORD-01",
            }],
        }
        with self.assertRaisesRegex(MultiStoreyMEPError, "Cross-discipline MEP clearance preflight failed"):
            generate_multistorey_mep_auto_layout(
                stack, architectural_plans_by_level=plans,
                architectural_approvals_by_level=approvals,
                requested_services=["plumbing"], briefs_by_level=briefs,
                cross_discipline_clearance=clearance,
            )

    def test_compiles_validated_riser_to_live_freecad_geometry_tool_without_claiming_connectivity(self):
        stack, plans, approvals, briefs = self.inputs()
        route = {
            "route_id": "PL-RISER-01", "service": "plumbing", "system_id": "cold",
            "shaft_id": "bathroom-shaft", "from_level_id": "ground", "to_level_id": "first",
            "start_point_mm": [5000, 6000, 0], "end_point_mm": [5000, 6000, 4200],
            "source_reference": "approved plumbing riser drawing P-101",
        }
        live_tool = {
            "host": "freecad", "tool_id": "freecad.create_mep_route_3d",
            "read_only": False, "schema_sha256": "a" * 64,
            "schema": {"type": "object", "properties": {
                "route_kind": {"type": "string", "enum": ["pipe", "duct"]},
                "points_mm": {"type": "array"}, "wall_thickness_mm": {"type": "number"},
                "units": {"type": "string", "enum": ["mm"]},
                "coordinate_system": {"type": "string", "enum": ["document_world"]},
                "label": {"type": "string"},
            }},
        }
        inspect_tool = {
            "host": "freecad", "tool_id": "freecad.inspect_mep_route_clearance",
            "read_only": True, "schema_sha256": "b" * 64,
            "schema": {"type": "object", "properties": {
                "route_id": {"type": "string"}, "units": {"type": "string"},
                "coordinate_system": {"type": "string"}, "start_mm": {"type": "array"},
                "end_mm": {"type": "array"}, "profile_width_mm": {"type": "number"},
                "profile_depth_mm": {"type": "number"}, "additional_clearance_mm": {"type": "number"},
                "allowed_endpoint_object_names": {"type": "array"},
            }},
        }
        native_context = {
            "freecad": {
                "host_id": "freecad", "host_version": "0.21", "document_id": "house-model",
                "read_only": True, "catalogue_truncated": False,
                "coordinate_transform_matrix_mm": [
                    [1, 0, 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1],
                ],
                "live_tools": [live_tool, inspect_tool],
                "route_bindings_by_route_id": {
                    "PL-RISER-01": {"route_kind": "pipe", "outer_diameter_mm": 100,
                                    "wall_thickness_mm": 5},
                },
                "route_clearance_receipts_by_route_id": {
                    "PL-RISER-01": {"host_id": "freecad", "host_version": "0.21", "document_id": "house-model",
                        "route_id": "PL-RISER-01", "status": "clear", "verified": True, "read_only": True,
                        "start_mm": [5000, 6000, 0], "end_mm": [5000, 6000, 4200],
                        "profile_width_mm": 100, "profile_depth_mm": 100, "additional_clearance_mm": 0,
                        "allowed_endpoint_object_names": [], "obstruction_count": 0, "inspection_error_count": 0,
                        "object_inventory_truncated": False, "linked_object_count": 0}
                },
            },
        }
        result = generate_multistorey_mep_auto_layout(
            stack, architectural_plans_by_level=plans,
            architectural_approvals_by_level=approvals,
            requested_services=["plumbing"], briefs_by_level=briefs,
            riser_routes=[route], native_host_contexts_by_host=native_context,
        )
        plan = result["native_host_route_plans"]["freecad"]
        self.assertEqual(plan["status"], "ready_for_explicit_approval")
        self.assertEqual(plan["actions"][0]["tool_id"], "freecad.create_mep_route_3d")
        self.assertFalse(plan["network_connectivity_verified"])
        self.assertFalse(plan["native_execution_performed"])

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
