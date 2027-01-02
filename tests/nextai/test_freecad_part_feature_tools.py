from __future__ import annotations

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


class FreeCADPartFeatureToolsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dispatcher = read("adapters/freecad/NextAIWorkbench/native_action_dispatcher.py")

    def test_tool_is_live_typed_and_lists_supported_native_feature_operations(self):
        self.assertIn('_tool("freecad.apply_part_feature", part_feature_schema, read_only=False)', self.dispatcher)
        start = self.dispatcher.index("    part_feature_schema = {")
        end = self.dispatcher.index("    primitive_solid_schema = {", start)
        schema = self.dispatcher[start:end]
        for operation in ("extrude", "revolve", "boolean_union", "boolean_subtract",
                          "boolean_intersect", "fillet", "chamfer"):
            self.assertIn('"' + operation + '"', schema)
        self.assertIn('"input_object_names"', schema)
        self.assertIn('"edge_indices"', schema)

    def test_execution_uses_native_part_operations_not_generated_python(self):
        branch = self.dispatcher.index('if tool_id == "freecad.apply_part_feature":')
        end = self.dispatcher.index('if tool_id == "freecad.create_primitive_solid":', branch)
        implementation = self.dispatcher[branch:end]
        for operation in (
            ".extrude(vector)", ".revolve(origin, axis, angle)", ".fuse(tool_shape)",
            ".cut(inputs[1][1])", ".common(inputs[1][1])",
            ".makeFillet(amount, selected_edges)", ".makeChamfer(amount, selected_edges)"
        ):
            self.assertIn(operation, implementation)
        self.assertNotIn("exec(", implementation)
        self.assertIn("doc.addObject(\"Part::Feature\", expected_name)", implementation)

    def test_native_feature_graph_is_read_back_and_reversible(self):
        self.assertIn("persisted.Shape.isValid()", self.dispatcher)
        self.assertIn("persisted.Shape.Solids", self.dispatcher)
        self.assertIn("persisted_volume", self.dispatcher)
        self.assertIn("doc.commitTransaction()", self.dispatcher)
        self.assertIn("doc.abortTransaction()", self.dispatcher)
        undo = self.dispatcher[self.dispatcher.index("elif target_tool in {"):]
        self.assertIn('"freecad.apply_part_feature"', undo)
        self.assertIn("doc.removeObject(name)", undo)


if __name__ == "__main__":
    unittest.main()
