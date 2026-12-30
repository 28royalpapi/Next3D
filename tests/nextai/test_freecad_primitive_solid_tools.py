from __future__ import annotations

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


class FreeCADPrimitiveSolidToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dispatcher = read("adapters/freecad/NextAIWorkbench/native_action_dispatcher.py")

    def test_live_tool_schema_exposes_native_primitive_solids(self):
        start = self.dispatcher.index("    primitive_solid_schema = {")
        end = self.dispatcher.index("    return [", start)
        schema = self.dispatcher[start:end]
        self.assertIn('"box"', schema)
        self.assertIn('"cylinder"', schema)
        self.assertIn('"cone"', schema)
        self.assertIn('"sphere"', schema)
        self.assertIn('"torus"', schema)
        self.assertIn('"units": {"type": "string", "enum": ["mm"]}', schema)
        self.assertIn('"coordinate_system": {"type": "string", "enum": ["document_world"]}', schema)
        self.assertIn('_tool("freecad.create_primitive_solid", primitive_solid_schema, read_only=False)', self.dispatcher)

    def test_execution_uses_native_part_brep_constructors(self):
        for constructor in (
            "Part.makeBox", "Part.makeCylinder", "Part.makeCone",
            "Part.makeSphere", "Part.makeTorus"
        ):
            self.assertIn(constructor, self.dispatcher)
        self.assertIn('if tool_id == "freecad.create_primitive_solid":', self.dispatcher)
        self.assertIn('doc.addObject("Part::Feature", "NextAI_PrimitiveSolid")', self.dispatcher)
        self.assertIn("doc.recompute()", self.dispatcher)
        self.assertIn("persisted.Shape.isValid()", self.dispatcher)
        self.assertIn("len(persisted.Shape.Solids) != 1", self.dispatcher)

    def test_analytic_volume_checks_are_followed_by_native_readback(self):
        for expression in ("math.pi * radius * radius * height",
                           "4.0 * math.pi * radius ** 3 / 3.0",
                           "2.0 * math.pi * math.pi * major * minor * minor"):
            self.assertIn(expression, self.dispatcher)
        self.assertIn("expected_volume", self.dispatcher)
        self.assertIn("actual_volume = float(persisted.Shape.Volume)", self.dispatcher)
        self.assertIn('"native_object_read_back": True', self.dispatcher)
        self.assertIn('"analytic_volume_match": True', self.dispatcher)

    def test_axis_validation_transaction_and_undo_are_present(self):
        self.assertIn("def axis_vector(name: str)", self.dispatcher)
        self.assertIn("return vector / length", self.dispatcher)
        self.assertIn('doc.openTransaction("NextAI: create native 3D primitive")', self.dispatcher)
        self.assertIn("doc.abortTransaction()", self.dispatcher)
        self.assertIn('"freecad.create_primitive_solid"', self.dispatcher[self.dispatcher.index('elif target_tool in {'):])
        self.assertIn("doc.removeObject(name)", self.dispatcher)


if __name__ == "__main__":
    unittest.main()
