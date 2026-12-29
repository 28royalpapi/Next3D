from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "apps/NextAI.McpServer/SketchGeometryNormalizer.cs"


class SketchGeometryNormalizerContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = SOURCE.read_text(encoding="utf-8")

    def test_optional_numeric_values_use_scalar_validator(self):
        start = self.source.index("private static double OptionalNumber(")
        end = self.source.index("private static double Distance(", start)
        helper = self.source[start:end]
        self.assertIn("? NumberValue(item, property, minimum, maximum)", helper)
        self.assertNotIn("? Number(item, property, minimum, maximum)", helper)

    def test_scalar_numeric_validator_is_single_and_consistently_used(self):
        self.assertIn(
            "private static double NumberValue(JsonElement item, string field, double minimum, double maximum)",
            self.source,
        )
        self.assertEqual(self.source.count("private static double NumberValue("), 1)
        self.assertEqual(self.source.count("private static double Number("), 0)
        self.assertIn("return NumberValue(item, property, minimum, maximum);", self.source)
        self.assertIn("NumberValue(value[0], field + \"[0]\"", self.source)
        self.assertIn("NumberValue(value[1], field + \"[1]\"", self.source)


if __name__ == "__main__":
    unittest.main(verbosity=2)
