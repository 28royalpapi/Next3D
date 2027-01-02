from __future__ import annotations

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


class GeometryDesignCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = read("apps/NextAI.McpServer/Program.cs")
        cls.schema = read("adapters/universal-host/geometry-design-intent.schema.v1.json")
        cls.auto = read("adapters/autocad/NextAI.AutoCAD/AutoCADNativeToolDispatcher.cs")
        cls.revit = read("adapters/revit/NextAI.Revit/RevitNativeToolDispatcher.cs")
        cls.freecad = read("adapters/freecad/NextAIWorkbench/native_action_dispatcher.py")

    def test_compiler_is_read_only_and_uses_live_host_tool_schema(self):
        self.assertIn('name = "nextai.compile_geometry_design"', self.server)
        self.assertIn('"nextai.compile_geometry_design" => CompileGeometryDesign(arguments)', self.server)
        self.assertIn("ReadLiveNativeTools(host)", self.server)
        self.assertIn("primitiveTool.Schema", self.server)
        self.assertIn("HostHandoffStore.ValidateNativeToolArguments(arguments, primitiveTool.Schema)", self.server)
        self.assertIn("native_mutation_permitted = false", self.server)
        self.assertIn("native_execution_started = false", self.server)

    def test_box_and_cylinder_coordinates_are_converted_to_native_conventions(self):
        self.assertIn('nativeArguments["center_mm"] = new[]', self.server)
        self.assertIn('nativeArguments["base_center_mm"] = new[]', self.server)
        self.assertIn("NormalizeFiniteVector", self.server)
        self.assertIn('["coordinate_system"] = host switch', self.server)
        self.assertIn('"world"', self.server)
        self.assertIn('"document_world"', self.server)
        self.assertIn('"project_internal_origin"', self.server)

    def test_general_curve_compiler_maps_lines_and_polylines_to_native_tools(self):
        self.assertIn("CompileCurveGeometryDesign(host, root, sourceGeometry)", self.server)
        self.assertIn('"autocad.create_line"', self.server)
        self.assertIn('"freecad.create_draft_line"', self.server)
        self.assertIn('"revit.create_model_curve"', self.server)
        self.assertIn('"autocad.create_polyline"', self.server)
        self.assertIn('"freecad.create_draft_wire"', self.server)
        self.assertIn("segmentCount = closed ? points.Count : points.Count - 1", self.server)
        self.assertIn("HostHandoffStore.ValidateNativeToolArguments(args, tool.Schema)", self.server)

    def test_curve_compiler_refuses_unsupported_approximation_and_nonplanar_autocad_polyline(self):
        self.assertIn('if (host == "revit")', self.server)
        self.assertIn("The circle was not approximated.", self.server)
        self.assertIn("The arc was not approximated.", self.server)
        self.assertIn("must be planar at one elevation", self.server)
        self.assertIn("Curve and primitive-solid entities must currently be submitted as separate reviewed sequences.", self.server)

    def test_host_specific_native_primitive_coverage_is_truthful(self):
        self.assertIn('"autocad.create_primitive_solid"', self.auto)
        self.assertIn('"freecad.create_primitive_solid"', self.freecad)
        self.assertIn('"revit.create_primitive_solid"', self.revit)
        self.assertIn('if (host == "revit")', self.server)
        self.assertIn("Revit's current DirectShape primitive adapter does not advertise cone creation", self.server)
        self.assertIn("does not advertise sphere creation", self.server)
        self.assertIn("does not advertise torus creation", self.server)

    def test_compiler_refuses_uncompiled_features_and_nonidentity_frames(self):
        self.assertIn('GetString(coordinate, "frame") != "document_world"', self.server)
        self.assertIn("VectorAlmostEqual(origin", self.server)
        self.assertIn('new[] { "feature_graph", "constraints", "dimensions", "design_assertions" }', self.server)
        self.assertIn("No geometry was dropped.", self.server)

    def test_compiled_output_is_a_bounded_approval_sequence_not_a_native_write(self):
        self.assertIn("geometry.GetArrayLength() is < 1 or > 256", self.server)
        self.assertIn("totalArgumentCharacters > 256 * 1024", self.server)
        self.assertIn("nextai.request_native_action_sequence", self.server)
        self.assertIn("ready_for_native_approval", self.server)
        self.assertIn("The Windows user must review and approve", self.server)

    def test_source_contract_remains_host_neutral_and_non_mutating(self):
        self.assertIn('"nextai.geometry-design-intent.v1"', self.schema)
        self.assertIn('"mutation_permitted"', self.schema)
        self.assertIn('"primitive":', self.auto)
        self.assertIn('"primitive":', self.freecad)
        self.assertIn('"primitive":', self.revit)


if __name__ == "__main__":
    unittest.main()
