from __future__ import annotations

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


class RevitSolidFeatureToolsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dispatcher = read("adapters/revit/NextAI.Revit/RevitNativeToolDispatcher.cs")

    def test_boolean_feature_is_a_live_typed_native_tool(self):
        self.assertIn('DescribeTool("revit.apply_solid_feature", solidFeatureSchema.RootElement, false)', self.dispatcher)
        self.assertIn('"revit.apply_solid_feature" => ApplySolidFeature', self.dispatcher)
        start = self.dispatcher.index("using JsonDocument solidFeatureSchema")
        end = self.dispatcher.index("using JsonDocument primitiveSolidSchema", start)
        schema = self.dispatcher[start:end]
        for operation in ("boolean_union", "boolean_subtract", "boolean_intersect"):
            self.assertIn('"' + operation + '"', schema)
        self.assertIn('"input_element_ids"', schema)

    def test_operations_use_revit_native_boolean_kernel(self):
        start = self.dispatcher.index("private static string ApplySolidFeature")
        end = self.dispatcher.index("private static string CreatePrimitiveSolid", start)
        implementation = self.dispatcher[start:end]
        self.assertIn("BooleanOperationsType.Union", implementation)
        self.assertIn("BooleanOperationsType.Difference", implementation)
        self.assertIn("BooleanOperationsType.Intersect", implementation)
        self.assertIn("BooleanOperationsUtils.ExecuteBooleanOperation", implementation)
        self.assertIn("element is not DirectShape", implementation)

    def test_result_is_committed_as_native_directshape_and_read_back(self):
        start = self.dispatcher.index("private static string ApplySolidFeature")
        end = self.dispatcher.index("private static string CreatePrimitiveSolid", start)
        implementation = self.dispatcher[start:end]
        self.assertIn("DirectShape.CreateElement", implementation)
        self.assertIn("result.SetShape", implementation)
        self.assertIn("persisted.get_Geometry", implementation)
        self.assertIn("persistedVolumeMm3", implementation)
        self.assertIn("native_boolean_result_read_back = true", implementation)

    def test_source_inputs_remain_untouched_and_undo_is_supported(self):
        self.assertIn("source_shapes_preserved = true", self.dispatcher)
        undo_start = self.dispatcher.index("private static string UndoNativeAction")
        undo = self.dispatcher[undo_start:]
        self.assertIn('if (targetTool == "revit.modify_model_curve")', undo)
        self.assertIn('else if (targetTool is "revit.create_model_curve"', undo)
        self.assertIn('"revit.apply_solid_feature"', undo)
        self.assertIn("source_shapes_preserved = true", self.dispatcher)


if __name__ == "__main__":
    unittest.main()
