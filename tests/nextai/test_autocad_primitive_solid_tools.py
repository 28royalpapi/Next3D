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

    def test_native_hollow_mep_riser_solid_action_is_registered_and_not_mislabeled_as_network(self):
        self.assertIn('DescribeTool("autocad.create_mep_riser_solid", mepRiserSolidSchema.RootElement, false)', self.dispatcher)
        self.assertIn('"autocad.create_mep_riser_solid" => CreateMepRiserSolid', self.dispatcher)
        schema_start = self.dispatcher.index('using JsonDocument mepRiserSolidSchema')
        schema_end = self.dispatcher.find("using JsonDocument", schema_start + len("using JsonDocument mepRiserSolidSchema"))
        self.assertGreater(schema_end, schema_start)
        schema = self.dispatcher[schema_start:schema_end]
        for key in ('"route_kind"', '"start_mm"', '"end_mm"', '"outer_diameter_mm"',
                    '"duct_width_mm"', '"duct_height_mm"', '"wall_thickness_mm"'):
            self.assertIn(key, schema)
        start = self.dispatcher.index("private static string CreateMepRiserSolid")
        end = self.dispatcher.index("private static string CreatePrimitiveSolid", start)
        implementation = self.dispatcher[start:end]
        for evidence in (
            "new Solid3d()",
            "BooleanOperationType.BoolSubtract",
            "MassProperties.Volume",
            "expectedVolumeMm3",
            'AppendNativeEntity(document, outer, "NEXTAI-MEP-RISER")',
            "persisted.MassProperties.Volume",
            "native_solid_read_back = true",
            "hollow_profile_boolean_verified = true",
            "network_connectivity_verified = false",
            "clash_detection_verified = false",
            "finally",
        ):
            self.assertIn(evidence, implementation)
        undo = self.dispatcher[self.dispatcher.index("private static string UndoNativeAction"):]
        self.assertIn('"autocad.create_mep_riser_solid"', undo)

    def test_read_only_native_solid_interference_inspector_is_registered_and_fails_closed(self):
        self.assertIn('DescribeTool("autocad.inspect_mep_riser_clearance", inspectMepRiserClearanceSchema.RootElement, true)', self.dispatcher)
        self.assertIn('"autocad.inspect_mep_riser_clearance" => InspectMepRiserClearance', self.dispatcher)
        schema_start = self.dispatcher.index("using JsonDocument inspectMepRiserClearanceSchema")
        schema_end = self.dispatcher.find("using JsonDocument", schema_start + len("using JsonDocument inspectMepRiserClearanceSchema"))
        self.assertGreater(schema_end, schema_start)
        schema = self.dispatcher[schema_start:schema_end]
        for key in ('"route_id"', '"start_mm"', '"end_mm"', '"profile_width_mm"',
                    '"profile_depth_mm"', '"additional_clearance_mm"', '"allowed_endpoint_handles"'):
            self.assertIn(key, schema)
        start = self.dispatcher.index("private static string InspectMepRiserClearance")
        end = self.dispatcher.index("private static string CreateMepRiserSolid", start)
        implementation = self.dispatcher[start:end]
        for evidence in ("Solid3d envelope", "envelope.CreateBox", "solid.CheckInterference(envelope)",
                         "BlockReference", "unresolvedBlocks", "inspectionErrors", "scanLimit",
                         "object_inventory_truncated = truncated",
                         'status = clear ? "clear" : "obstructed_or_incomplete"',
                         "read_only = true", "linked_object_count = unresolvedBlocks.Count"):
            self.assertIn(evidence, implementation)
        self.assertIn("Overlapping BlockReference geometry is not expanded", implementation)

    def test_native_selection_parses_hex_handle_to_sdk_numeric_id(self):
        start = self.dispatcher.index("private static string SelectObject")
        end = self.dispatcher.index("private static string", start + len("private static string SelectObject"))
        implementation = self.dispatcher[start:end]
        self.assertIn('ReadString(arguments, "object_handle")', implementation)
        self.assertIn("handleText.All(Uri.IsHexDigit)", implementation)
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
