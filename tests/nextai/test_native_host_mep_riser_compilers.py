from __future__ import annotations

import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))

from building_level_stack import assemble_level_stack
from mep_native_route_bridge import (
    MEPNativeRouteBridgeError,
    build_autocad_mep_route_clearance_inspection_requests,
    build_freecad_mep_route_clearance_inspection_requests,
    compile_host_mep_riser_geometry_actions,
)


class NativeHostRiserGeometryCompilerTests(unittest.TestCase):
    def setUp(self):
        self.stack = assemble_level_stack(
            plot={"width_mm": 20000, "depth_mm": 24000},
            levels=[
                {
                    "level_id": "ground", "level_name": "Ground",
                    "floor_to_floor_height_mm": 4200,
                    "clear_ceiling_height_mm": 3900,
                    "slab_thickness_mm": 200,
                    "ceiling_service_zone_mm": 100,
                    "floor_plate": {"x_mm": 0, "y_mm": 0, "width_mm": 12000, "depth_mm": 18000},
                },
                {
                    "level_id": "first", "level_name": "First",
                    "floor_to_floor_height_mm": 3200,
                    "clear_ceiling_height_mm": 2800,
                    "slab_thickness_mm": 200,
                    "ceiling_service_zone_mm": 100,
                    "floor_plate": {"x_mm": 1500, "y_mm": 1000, "width_mm": 9000, "depth_mm": 14000},
                },
            ],
        )
        self.route = {
            "route_id": "R-PL-01", "service": "plumbing",
            "system_id": "cold-water", "shaft_id": "shaft-01",
            "from_level_id": "ground", "to_level_id": "first",
            "start_point_mm": [5000, 6000, 0], "end_point_mm": [5000, 6000, 4200],
            "source_reference": "approved riser drawing M-101",
        }
        self.transform = [
            [1, 0, 0, 100], [0, 1, 0, 200], [0, 0, 1, 0], [0, 0, 0, 1],
        ]

    def tool(self, host, tool_id, properties, coordinate_system):
        return {
            "host_id": host, "tool_id": tool_id, "read_only": False,
            "schema_sha256": "a" * 64,
            "schema": {
                "type": "object",
                "properties": {
                    **properties,
                    "coordinate_system": {"type": "string", "enum": [coordinate_system]},
                },
            },
        }

    def context(self, host, tool, binding):
        return {
            "host_id": host, "host_version": "2027", "document_id": host + "-doc-1",
            "read_only": True, "catalogue_truncated": False,
            "coordinate_transform_matrix_mm": self.transform,
            "live_tools": [tool],
            "route_bindings_by_route_id": {"R-PL-01": binding},
        }

    def test_compiles_freecad_riser_to_actual_hollow_part_route_tool(self):
        props = {
            "route_kind": {"type": "string", "enum": ["pipe", "duct"]},
            "points_mm": {"type": "array"},
            "wall_thickness_mm": {"type": "number"},
            "units": {"type": "string", "enum": ["mm"]},
            "label": {"type": "string"},
        }
        tool = self.tool("freecad", "freecad.create_mep_route_3d", props, "document_world")
        context = self.context("freecad", tool, {
            "route_kind": "pipe", "outer_diameter_mm": 100,
            "wall_thickness_mm": 5, "level_id": "Ground",
            "system_ref": "cold-water",
        })
        inspect_tool = self.tool("freecad", "freecad.inspect_mep_route_clearance", {
            "route_id": {"type": "string"}, "units": {"type": "string"},
            "coordinate_system": {"type": "string"}, "start_mm": {"type": "array"},
            "end_mm": {"type": "array"}, "profile_width_mm": {"type": "number"},
            "profile_depth_mm": {"type": "number"}, "additional_clearance_mm": {"type": "number"},
            "allowed_endpoint_object_names": {"type": "array"},
        }, "document_world")
        inspect_tool["read_only"] = True
        context["live_tools"].append(inspect_tool)
        context["route_clearance_receipts_by_route_id"] = {
            "R-PL-01": {"host_id": "freecad", "host_version": "2027", "document_id": "freecad-doc-1",
                "route_id": "R-PL-01", "status": "clear", "verified": True, "read_only": True,
                "start_mm": [5100, 6200, 0], "end_mm": [5100, 6200, 4200],
                "profile_width_mm": 100, "profile_depth_mm": 100, "additional_clearance_mm": 0,
                "allowed_endpoint_object_names": [], "obstruction_count": 0, "inspection_error_count": 0,
                "object_inventory_truncated": False, "linked_object_count": 0}
        }
        result = compile_host_mep_riser_geometry_actions(
            self.stack, [self.route], host_id="freecad", host_context=context,
        )
        self.assertEqual(result["status"], "ready_for_explicit_approval")
        self.assertEqual(result["actions"][0]["tool_id"], "freecad.create_mep_route_3d")
        args = result["actions"][0]["arguments"]
        self.assertEqual(args["points_mm"], [[5100, 6200, 0], [5100, 6200, 4200]])
        self.assertEqual(args["outer_diameter_mm"], 100)
        self.assertFalse(result["network_connectivity_verified"])

    def test_builds_freecad_clearance_request_and_compiler_rejects_stale_receipt(self):
        create_tool = self.tool("freecad", "freecad.create_mep_route_3d", {
            "route_kind": {"type": "string", "enum": ["pipe", "duct"]}, "points_mm": {"type": "array"},
            "wall_thickness_mm": {"type": "number"}, "units": {"type": "string"},
            "label": {"type": "string"},
        }, "document_world")
        inspect_tool = self.tool("freecad", "freecad.inspect_mep_route_clearance", {
            "route_id": {"type": "string"}, "units": {"type": "string"},
            "coordinate_system": {"type": "string"}, "start_mm": {"type": "array"},
            "end_mm": {"type": "array"}, "profile_width_mm": {"type": "number"},
            "profile_depth_mm": {"type": "number"}, "additional_clearance_mm": {"type": "number"},
            "allowed_endpoint_object_names": {"type": "array"},
        }, "document_world")
        inspect_tool["read_only"] = True
        context = self.context("freecad", create_tool, {"route_kind": "pipe", "outer_diameter_mm": 100, "wall_thickness_mm": 5})
        context["live_tools"].append(inspect_tool)
        request = build_freecad_mep_route_clearance_inspection_requests(
            self.stack, [self.route], host_context=context
        )["requests"][0]
        self.assertEqual(request["tool_id"], "freecad.inspect_mep_route_clearance")
        self.assertTrue(request["read_only"])
        self.assertEqual(request["arguments"]["start_mm"], [5100, 6200, 0])
        self.assertEqual(request["arguments"]["profile_width_mm"], 100)
        self.assertFalse(build_freecad_mep_route_clearance_inspection_requests(
            self.stack, [self.route], host_context=context
        )["clearance_verified"])
    def test_compiles_autocad_riser_to_new_native_hollow_3d_solid_tool(self):
        props = {
            "route_kind": {"type": "string", "enum": ["pipe", "duct", "conduit"]},
            "start_mm": {"type": "array"}, "end_mm": {"type": "array"},
            "wall_thickness_mm": {"type": "number"},
            "units": {"type": "string", "enum": ["mm"]},
            "label": {"type": "string"},
        }
        tool = self.tool("autocad", "autocad.create_mep_riser_solid", props, "world")
        context = self.context("autocad", tool, {
            "route_kind": "pipe", "outer_diameter_mm": 100,
            "wall_thickness_mm": 4,
        })
        inspect_tool = {"host": "autocad", "tool_id": "autocad.inspect_mep_riser_clearance",
            "read_only": True, "schema_sha256": "e" * 64,
            "schema": {"type": "object", "properties": {
                "route_id": {"type": "string"}, "start_mm": {"type": "array"}, "end_mm": {"type": "array"},
                "profile_width_mm": {"type": "number"}, "profile_depth_mm": {"type": "number"},
                "additional_clearance_mm": {"type": "number"}, "allowed_endpoint_handles": {"type": "array"},
                "units": {"type": "string"}, "coordinate_system": {"type": "string"},
            }}}
        context["live_tools"].append(inspect_tool)
        context["route_clearance_receipts_by_route_id"] = {
            "R-PL-01": {"host_id": "autocad", "host_version": "2027", "document_id": "autocad-doc-1",
                "route_id": "R-PL-01", "status": "clear", "verified": True, "read_only": True,
                "start_mm": [5100, 6200, 0], "end_mm": [5100, 6200, 4200],
                "profile_width_mm": 100, "profile_depth_mm": 100, "additional_clearance_mm": 0,
                "allowed_endpoint_handles": [], "allowed_endpoint_object_names": [],
                "obstruction_count": 0, "inspection_error_count": 0,
                "object_inventory_truncated": False, "linked_object_count": 0}
        }
        result = compile_host_mep_riser_geometry_actions(
            self.stack, [self.route], host_id="autocad", host_context=context,
        )
        self.assertEqual(result["actions"][0]["tool_id"], "autocad.create_mep_riser_solid")
        self.assertEqual(result["actions"][0]["arguments"]["start_mm"], [5100, 6200, 0])
        self.assertFalse(result["actions"][0]["required_preconditions"]["network_connectivity_verified"])

    def test_builds_autocad_read_only_clearance_request_from_live_tool_catalogue(self):
        create_tool = self.tool("autocad", "autocad.create_mep_riser_solid", {
            "route_kind": {"type": "string", "enum": ["pipe", "duct", "conduit"]},
            "start_mm": {"type": "array"}, "end_mm": {"type": "array"},
            "wall_thickness_mm": {"type": "number"}, "units": {"type": "string"},
            "coordinate_system": {"type": "string", "enum": ["world"]}, "label": {"type": "string"},
        }, "world")
        inspect_tool = {"host": "autocad", "tool_id": "autocad.inspect_mep_riser_clearance",
            "read_only": True, "schema_sha256": "f" * 64,
            "schema": {"type": "object", "properties": {
                "route_id": {"type": "string"}, "start_mm": {"type": "array"}, "end_mm": {"type": "array"},
                "profile_width_mm": {"type": "number"}, "profile_depth_mm": {"type": "number"},
                "additional_clearance_mm": {"type": "number"}, "allowed_endpoint_handles": {"type": "array"},
                "units": {"type": "string"}, "coordinate_system": {"type": "string"},
            }}}
        context = self.context("autocad", create_tool, {
            "route_kind": "pipe", "outer_diameter_mm": 100, "wall_thickness_mm": 4,
            "allowed_endpoint_handles": ["A1", "B2"],
        })
        context["live_tools"].append(inspect_tool)
        request = build_autocad_mep_route_clearance_inspection_requests(
            self.stack, [self.route], host_context=context
        )["requests"][0]
        self.assertEqual(request["tool_id"], "autocad.inspect_mep_riser_clearance")
        self.assertTrue(request["read_only"])
        self.assertEqual(request["arguments"]["start_mm"], [5100, 6200, 0])
        self.assertEqual(request["arguments"]["profile_width_mm"], 100)
        self.assertEqual(request["arguments"]["allowed_endpoint_handles"], ["A1", "B2"])

    def test_compiles_bimcraft_pipe_using_exact_live_undoable_command_and_type_inventory(self):
        tool = {
            "host_id": "bimcraft", "tool_id": "bimcraft.execute",
            "read_only": False, "schema_sha256": "b" * 64,
            "schema": {"type": "object", "properties": {
                "command": {"type": "string"}, "params": {"type": "object"},
            }},
        }
        context = {
            "host_id": "bimcraft", "host_version": "0.12.0", "document_id": "bimcraft-doc-1",
            "mep_type_inventory_document_id": "bimcraft-doc-1",
            "read_only": True, "catalogue_truncated": False,
            "live_tools": [tool],
            "coordinate_transform_matrix_mm": self.transform,
            "route_bindings_by_route_id": {
                "R-PL-01": {"route_kind": "pipe", "type_name": "PVC Soil Pipe",
                           "size": "100 mm", "system": "Soil"},
            },
            "command_catalogue": [{
                "id": "pipe", "registration_kind": "edit", "undoable": True,
                "parameters": "points [[x,y], ...] and [[x,y,z], ...], closed, type, level, offset, end_offset, slope, justify, system, size, slope_arrow",
            }],
            "mep_type_names_by_service": {"plumbing": ["PVC Soil Pipe"]},
            "system_names_by_service": {"plumbing": ["Soil"]},
        }
        result = compile_host_mep_riser_geometry_actions(
            self.stack, [self.route], host_id="bimcraft", host_context=context,
        )
        self.assertEqual(result["actions"][0]["tool_id"], "bimcraft.execute")
        args = result["actions"][0]["arguments"]
        self.assertEqual(args["command"], "pipe")
        self.assertEqual(args["params"]["points"], [[5100, 6200, 0], [5100, 6200, 4200]])
        self.assertEqual(args["params"]["type"], "PVC Soil Pipe")
        self.assertFalse(result["network_connectivity_verified"])

    def test_rejects_bimcraft_electrical_wire_for_vertical_3d_route(self):
        route = dict(self.route, service="electrical")
        binding = {"route_kind": "wire"}
        tool = {
            "host_id": "bimcraft", "tool_id": "bimcraft.execute",
            "read_only": False, "schema_sha256": "c" * 64,
            "schema": {"type": "object", "properties": {
                "command": {"type": "string"}, "params": {"type": "object"},
            }},
        }
        context = {
             "host_id": "bimcraft", "host_version": "0.12.0", "document_id": "bimcraft-doc-1",
            "mep_type_inventory_document_id": "bimcraft-doc-1",
            "read_only": True, "catalogue_truncated": False,
            "live_tools": [tool],
            "coordinate_transform_matrix_mm": self.transform,
            "route_bindings_by_route_id": {"R-PL-01": binding},
        }
        with self.assertRaisesRegex(MEPNativeRouteBridgeError, "incompatible with electrical"):
            compile_host_mep_riser_geometry_actions(
                self.stack, [route], host_id="bimcraft", host_context=context,
            )

    def test_rejects_stale_type_id_or_non_undoable_bimcraft_command(self):
        tool = {
            "host_id": "bimcraft", "tool_id": "bimcraft.execute",
            "read_only": False, "schema_sha256": "d" * 64,
            "schema": {"type": "object", "properties": {
                "command": {"type": "string"}, "params": {"type": "object"},
            }},
        }
        context = {
            "host_id": "bimcraft", "host_version": "0.12.0", "document_id": "bimcraft-doc-1",
            "mep_type_inventory_document_id": "bimcraft-doc-1",
            "read_only": True, "catalogue_truncated": False,
            "live_tools": [tool],
            "coordinate_transform_matrix_mm": self.transform,
            "route_bindings_by_route_id": {
                "R-PL-01": {"route_kind": "pipe", "type_name": "Unloaded Pipe",
                           "size": "100 mm"},
            },
            "command_catalogue": [{
                "id": "pipe", "registration_kind": "edit", "undoable": True,
                "parameters": "points [[x,y], ...] and [[x,y,z], ...], closed, type, level, offset, end_offset, slope, justify, system, size, slope_arrow",
            }],
            "mep_type_names_by_service": {"plumbing": ["PVC Soil Pipe"]},
        }
        with self.assertRaisesRegex(MEPNativeRouteBridgeError, "active project's read-only type inventory"):
            compile_host_mep_riser_geometry_actions(
                self.stack, [self.route], host_id="bimcraft", host_context=context,
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
