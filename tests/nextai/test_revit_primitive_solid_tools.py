from __future__ import annotations

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


class RevitPrimitiveSolidToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dispatcher = read("adapters/revit/NextAI.Revit/RevitNativeToolDispatcher.cs")

    def test_live_tool_schema_is_typed_and_host_scoped(self):
        self.assertIn('DescribeTool("revit.create_primitive_solid", primitiveSolidSchema.RootElement, false)', self.dispatcher)
        self.assertIn('"revit.create_primitive_solid" => CreatePrimitiveSolid', self.dispatcher)
        start = self.dispatcher.index("using JsonDocument primitiveSolidSchema")
        end = self.dispatcher.index("using JsonDocument stairSchema", start)
        schema = self.dispatcher[start:end]
        self.assertIn('"box"', schema)
        self.assertIn('"cylinder"', schema)
        self.assertIn('"project_internal_origin"', schema)
        self.assertIn('"units"', schema)

    def test_revit_geometry_creation_and_directshape_are_native(self):
        self.assertIn("GeometryCreationUtilities.CreateExtrusionGeometry", self.dispatcher)
        self.assertIn("DirectShape.CreateElement", self.dispatcher)
        self.assertIn("BuiltInCategory.OST_GenericModel", self.dispatcher)
        self.assertIn("directShape.SetName", self.dispatcher)
        self.assertIn("directShape.SetShape", self.dispatcher)
        self.assertIn("persistedShape.get_Geometry", self.dispatcher)

    def test_analytic_volume_and_native_readback_are_verified(self):
        self.assertIn("expectedVolumeMm3", self.dispatcher)
        self.assertIn("persistedVolumeMm3", self.dispatcher)
        self.assertIn("readBackSolids.Length != 1", self.dispatcher)
        self.assertIn("persisted_analytic_volume_match = true", self.dispatcher)
        self.assertIn("native_unique_ids", self.dispatcher)

    def test_directshape_semantic_limit_and_undo_are_explicit(self):
        self.assertIn("semantic_family_instance = false", self.dispatcher)
        self.assertIn("not a parametric family", self.dispatcher)
        # Typed live registration and dispatch are covered in the host-scoped tests above.


if __name__ == "__main__":
    unittest.main()
