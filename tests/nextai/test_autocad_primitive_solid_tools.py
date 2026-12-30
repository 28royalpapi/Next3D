from __future__ import annotations

import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


class AutoCADPrimitiveSolidToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dispatcher = read("adapters/autocad/NextAI.AutoCAD/AutoCADNativeToolDispatcher.cs")

    def test_live_tool_is_typed_native_and_versioned(self):
        self.assertIn('DescribeTool("autocad.create_primitive_solid", primitiveSolidSchema.RootElement, false)', self.dispatcher)
        self.assertIn('"autocad.create_primitive_solid" => CreatePrimitiveSolid', self.dispatcher)
        # Registration and dispatch are asserted above; the schema is bound to
        # primitiveSolidSchema rather than appearing as a standalone switch token.
        schema_start = self.dispatcher.index('using JsonDocument primitiveSolidSchema')
        schema_end = self.dispatcher.index('using JsonDocument undoSchema', schema_start)
        schema = self.dispatcher[schema_start:schema_end]
        for primitive in ('"box"', '"cylinder"', '"cone"', '"sphere"', '"torus"'):
            self.assertIn(primitive, schema)
        self.assertIn('"units":{"type":"string","enum":["mm"]}', schema)
        self.assertIn('"coordinate_system":{"type":"string","enum":["world"]}', schema)

    def test_native_solid_creation_uses_analytic_volume_and_persisted_readback(self):
        for api in ("CreateBox", "CreateFrustum", "CreateSphere", "CreateTorus"):
            self.assertIn(api, self.dispatcher)
        self.assertIn("UnitScaleToDrawing(document.Database, \"mm\")", self.dispatcher)
        self.assertIn("expectedVolumeMm3", self.dispatcher)
        self.assertIn("solid.MassProperties.Volume", self.dispatcher)
        self.assertIn("created.MassProperties.Volume", self.dispatcher)
        self.assertIn("AppendNativeEntity(document, solid, \"NEXTAI-3D-SOLID\")", self.dispatcher)
        self.assertIn("native_solid_read_back = true", self.dispatcher)
        self.assertIn("persisted_analytic_volume_match = true", self.dispatcher)

    def test_axis_orientation_and_safe_failure_cleanup_are_explicit(self):
        self.assertIn("ReadPrimitiveAxis", self.dispatcher)
        self.assertIn("OrientSolidAlongAxis", self.dispatcher)
        self.assertIn("Math.Acos(dot)", self.dispatcher)
        self.assertIn("if (appended)", self.dispatcher)
        self.assertIn("entity.Erase()", self.dispatcher)
        self.assertIn("solid.Dispose()", self.dispatcher)

    def test_native_selection_parses_hex_handle_to_sdk_numeric_id(self):
        start = self.dispatcher.index("private static string SelectObject")
        end = self.dispatcher.index("private static string", start + len("private static string SelectObject"))
        implementation = self.dispatcher[start:end]
        self.assertIn('ReadString(arguments, "object_handle")', implementation)
        self.assertIn('Regex.IsMatch(handleText, "^[0-9A-Fa-f]+$", RegexOptions.CultureInvariant)', implementation)
        self.assertIn("long.TryParse(handleText, NumberStyles.HexNumber", implementation)
        self.assertIn("CultureInfo.InvariantCulture, out long numericHandle)", implementation)
        self.assertIn("new Handle(numericHandle)", implementation)
        self.assertIn("document.Database.GetObjectId(false", implementation)
        self.assertIn("outside the supported native handle range", implementation)
        self.assertNotIn("new Handle(handleText)", implementation)

    def test_autocad_drawing_units_must_be_known_and_converted_from_mm(self):
        self.assertIn("UnitsValue.Millimeters", self.dispatcher)
        self.assertIn("UnitsValue.Centimeters", self.dispatcher)
        self.assertIn("UnitsValue.Meters", self.dispatcher)
        self.assertIn("UnitsValue.Inches", self.dispatcher)
        self.assertIn("UnitsValue.Feet", self.dispatcher)
        self.assertIn("unitless or unsupported INSUNITS", self.dispatcher)


if __name__ == "__main__":
    unittest.main()
