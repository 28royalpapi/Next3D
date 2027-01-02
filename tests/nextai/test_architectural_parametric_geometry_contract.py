from __future__ import annotations

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]


class ArchitecturalParametricGeometryContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.generator = (ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalParametricGeometry.cs").read_text(encoding="utf-8")
        cls.program = (ROOT / "apps" / "NextAI.McpServer" / "Program.cs").read_text(encoding="utf-8")
        cls.validator = (ROOT / "apps" / "NextAI.McpServer" / "ArchitecturalBuildingModelV2Validator.cs").read_text(encoding="utf-8")
        cls.workflow = (ROOT / ".github" / "workflows" / "nextai-architectural-parametric-geometry.yml").read_text(encoding="utf-8")

    def test_parametric_generator_is_exposed_as_a_read_only_mcp_tool(self):
        self.assertIn('name = "nextai.generate_architectural_parametric_geometry"', self.program)
        self.assertIn("ArchitecturalParametricGeometry.Generate(", self.program)
        self.assertIn("mutation_permitted = false", self.generator)
        self.assertIn("project_mutated = false", self.generator)

    def test_regular_polygons_and_arbitrary_concave_polygons_are_constructed_in_mm(self):
        self.assertIn('"regular_polygon" => RegularPolygon(spec)', self.generator)
        self.assertIn('"custom_polygon" => CustomPolygon(spec)', self.generator)
        self.assertIn("side_count", self.generator)
        self.assertIn("MaximumVertices", self.generator)
        self.assertIn('kind = "linear"', self.generator)

    def test_exact_curved_geometry_uses_v2_arc_and_rational_nurbs_contracts(self):
        self.assertIn('"circle" => Circle(spec)', self.generator)
        self.assertIn('"ellipse" => Ellipse(spec)', self.generator)
        self.assertIn('"rounded_rectangle" => RoundedRectangle(spec)', self.generator)
        self.assertIn('"arc_sector" => ArcSector(spec, annular: false)', self.generator)
        self.assertIn('"annular_sector" => ArcSector(spec, annular: true)', self.generator)
        self.assertIn('kind = "arc"', self.generator)
        self.assertIn('kind = "nurbs"', self.generator)
        self.assertIn("QuarterCircleWeight", self.generator)
        self.assertIn('"curve_chain"', self.generator)
        self.assertIn('if (kind == "arc")', self.validator)
        self.assertIn('if (kind == "nurbs")', self.validator)

    def test_generated_shape_geometry_must_be_embedded_and_validated_in_v2(self):
        self.assertIn("nextai.architectural_building_model_v2_contract", self.program)
        self.assertIn("nextai.validate_architectural_building_model_v2", self.program)
        self.assertIn("Insert each returned geometry into the corresponding semantic object", self.generator)
        self.assertIn("NEXT3D_GENERATED_NONRECTANGULAR_ROOMS_VALIDATE_IN_V2=PASS", self.workflow)
        self.assertIn("NEXT3D_REGULAR_POLYGON_AND_CURVED_GEOMETRY_GENERATION=PASS", self.workflow)

    def test_generator_does_not_claim_room_placement_or_building_validation(self):
        self.assertIn("positioning_status = \"NOT_PERFORMED\"", self.generator)
        self.assertIn("spatial_planning_status = \"NOT_PERFORMED\"", self.generator)
        self.assertIn("geometry_validation_status = \"NOT_RUN\"", self.generator)
        self.assertIn("does not place rooms", self.program)


if __name__ == "__main__":
    unittest.main()
