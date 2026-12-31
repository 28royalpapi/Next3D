from __future__ import annotations

from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[2]
WORKBENCH = ROOT / "adapters" / "freecad" / "NextAIWorkbench"
UNIVERSAL_HOST = ROOT / "adapters" / "universal-host"
for import_root in (UNIVERSAL_HOST, WORKBENCH):
    if str(import_root) not in sys.path:
        sys.path.insert(0, str(import_root))

from native_action_dispatcher import build_live_tools


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


class FreeCADMepRoute3DTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dispatcher = read("adapters/freecad/NextAIWorkbench/native_action_dispatcher.py")

    def test_live_native_tool_ids_are_unique(self):
        tools = build_live_tools()
        tool_ids = [item["tool_id"] for item in tools]
        self.assertEqual(len(tool_ids), len(set(tool_ids)), "FreeCAD MCP tool catalogue contains duplicate tool IDs.")
        self.assertEqual(tool_ids.count("freecad.create_mep_route_3d"), 1)

    def test_live_tool_schema_is_limited_to_hollow_pipe_and_duct_geometry(self):
        self.assertIn('_tool("freecad.create_mep_route_3d", mep_route_3d_schema, read_only=False)', self.dispatcher)
        start = self.dispatcher.index("    mep_route_3d_schema = {")
        end = self.dispatcher.index("    primitive_solid_schema = {", start)
        schema = self.dispatcher[start:end]
        self.assertIn('"pipe"', schema)
        self.assertIn('"duct"', schema)
        self.assertIn('"points_mm"', schema)
        self.assertIn('"wall_thickness_mm"', schema)
        self.assertIn('"outer_diameter_mm"', schema)
        self.assertIn('"duct_width_mm"', schema)
        self.assertIn('"duct_height_mm"', schema)

    def test_native_pipe_and_duct_profiles_are_extruded_along_explicit_3d_segments(self):
        start = self.dispatcher.index('if tool_id == "freecad.create_mep_route_3d":')
        end = self.dispatcher.index('if tool_id == "freecad.create_primitive_solid":', start)
        implementation = self.dispatcher[start:end]
        self.assertIn("Part.makeCircle(outer_radius, start_point, direction)", implementation)
        self.assertIn("Part.makeCircle(inner_radius, start_point, direction)", implementation)
        self.assertIn("Part.makePolygon(corners + [corners[0]])", implementation)
        self.assertIn("Part.Face([outer_wire, inner_wire])", implementation)
        self.assertIn("profile.extrude(vector)", implementation)
        self.assertIn("Part.makeCompound(segment_shapes)", implementation)

    def test_route_geometry_is_transactional_and_read_back_with_volume_checks(self):
        start = self.dispatcher.index('if tool_id == "freecad.create_mep_route_3d":')
        end = self.dispatcher.index('if tool_id == "freecad.create_primitive_solid":', start)
        implementation = self.dispatcher[start:end]
        self.assertIn("doc.openTransaction", implementation)
        self.assertIn("doc.commitTransaction()", implementation)
        self.assertIn("doc.abortTransaction()", implementation)
        self.assertIn("persisted.Shape.isValid()", implementation)
        self.assertIn("expected_total_volume", implementation)
        self.assertIn("len(persisted.Shape.Solids) != len(segment_shapes)", implementation)

    def test_read_only_native_part_clearance_inspector_is_registered_and_complete(self):
        tools = build_live_tools()
        matches = [item for item in tools if item["tool_id"] == "freecad.inspect_mep_route_clearance"]
        self.assertEqual(len(matches), 1)
        tool = matches[0]
        self.assertTrue(tool["read_only"])
        for key in ("route_id", "units", "coordinate_system", "start_mm", "end_mm",
                    "profile_width_mm", "profile_depth_mm", "additional_clearance_mm",
                    "allowed_endpoint_object_names"):
            self.assertIn(key, tool["schema"]["properties"])
            self.assertIn(key, tool["schema"]["required"])

    def test_clearance_inspector_uses_native_part_boolean_and_fails_closed_on_unresolved_shapes(self):
        start = self.dispatcher.index('if tool_id == "freecad.inspect_mep_route_clearance":')
        end = self.dispatcher.index('if tool_id == "freecad.create_mep_route_3d":', start)
        implementation = self.dispatcher[start:end]
        for evidence in ("Part.makeBox", "doc.Objects", "shape.common(envelope)", "shape.isValid()",
                         "common.isValid()", "object_inventory_truncated", "linked_object_count",
                         "inspection_error_count", 'status": "clear" if clear else "obstructed_or_incomplete"'):
            self.assertIn(evidence, implementation)
        self.assertIn("full_building_clash_detection_performed", implementation)

    def test_network_and_engineering_limits_are_explicit_and_route_is_undoable(self):
        self.assertIn("no verified network connectivity", self.dispatcher)
        self.assertIn("hydraulic/airflow/electrical sizing", self.dispatcher)
        undo = self.dispatcher[self.dispatcher.index("elif target_tool in {"):]
        self.assertIn('"freecad.create_mep_route_3d"', undo)
        self.assertIn("doc.removeObject(name)", self.dispatcher)


if __name__ == "__main__":
    unittest.main()
