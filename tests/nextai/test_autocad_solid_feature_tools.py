from __future__ import annotations

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


class AutoCADSolidFeatureToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dispatcher = read("adapters/autocad/NextAI.AutoCAD/AutoCADNativeToolDispatcher.cs")

    def test_boolean_feature_is_typed_live_native_tool(self):
        self.assertIn('DescribeTool("autocad.apply_solid_feature", solidFeatureSchema.RootElement, false)', self.dispatcher)
        self.assertIn('"autocad.apply_solid_feature" => ApplySolidFeature', self.dispatcher)
        start = self.dispatcher.index("using JsonDocument solidFeatureSchema")
        end = self.dispatcher.index("using JsonDocument primitiveSolidSchema", start)
        schema = self.dispatcher[start:end]
        for op in ("boolean_union", "boolean_subtract", "boolean_intersect"):
            self.assertIn('"' + op + '"', schema)
        self.assertIn('"input_object_handles"', schema)
        self.assertIn('"coordinate_system":{"type":"string","enum":["world"]}', schema)

    def test_uses_autocad_boolean_api_on_cloned_native_solids(self):
        start = self.dispatcher.index("private static string ApplySolidFeature")
        end = self.dispatcher.index("private static string CreatePrimitiveSolid", start)
        implementation = self.dispatcher[start:end]
        self.assertIn("source.Clone() as Solid3d", implementation)
        self.assertIn("BooleanOperationType.BoolUnite", implementation)
        self.assertIn("BooleanOperationType.BoolSubtract", implementation)
        self.assertIn("BooleanOperationType.BoolIntersect", implementation)
        self.assertIn("result.BooleanOperation(operationType, operand)", implementation)
        self.assertIn("original_input_objects_preserved = true", implementation)

    def test_committed_result_is_read_back_and_failure_is_cleaned_up(self):
        start = self.dispatcher.index("private static string ApplySolidFeature")
        end = self.dispatcher.index("private static string CreatePrimitiveSolid", start)
        implementation = self.dispatcher[start:end]
        self.assertIn("AppendNativeEntity(document, result, \"NEXTAI-3D-FEATURE\")", implementation)
        self.assertIn("MassProperties.Volume", implementation)
        self.assertIn("persisted_volume", implementation)
        self.assertIn("native_solid_read_back = true", implementation)
        self.assertIn("if (appended)", implementation)
        self.assertIn("entity.Erase()", implementation)
        self.assertIn("if (result is not null && !appended)", implementation)

    def test_created_boolean_result_is_receipt_undoable(self):
        undo_start = self.dispatcher.index("private static string UndoNativeAction")
        undo = self.dispatcher[undo_start:]
        self.assertIn('"autocad.apply_solid_feature"', undo)
        self.assertIn("ReadNativeActionResult(targetRequestId)", undo)
        self.assertIn("entity.Erase()", undo)
        self.assertIn("target_action_reversed = true", undo)


if __name__ == "__main__":
    unittest.main()
