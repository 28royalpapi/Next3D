from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
DISPATCHER = ROOT / "adapters/revit/NextAI.Revit/RevitNativeToolDispatcher.cs"
BUILDER = ROOT / "adapters/revit/NextAI.Revit/RevitMEPDrawingBuilder.cs"


class RevitMepSchematicBuilderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dispatcher = DISPATCHER.read_text(encoding="utf-8")
        cls.builder = BUILDER.read_text(encoding="utf-8")

    def test_revit_exposes_typed_mep_schematic_schema_and_dispatch(self):
        self.assertIn('"revit.create_mep_schematic"', self.dispatcher)
        self.assertIn('"mep_drawing_json"', self.dispatcher)
        self.assertIn("CreateMepSchematic(uiapp, document", self.dispatcher)
        self.assertIn("RevitMEPDrawingBuilder.Build", self.dispatcher)

    def test_mep_schematic_uses_native_revit_detail_curves_and_text_notes(self):
        self.assertIn("document.Create.NewDetailCurve(view", self.builder)
        self.assertIn("TextNote.Create(document, view.Id", self.builder)
        self.assertIn("Arc.Create(center", self.builder)
        self.assertIn("new Transaction(document, \"NextAI: create native MEP schematic overlay\")", self.builder)
        self.assertIn('["native_element_ids"]', self.builder)
        self.assertIn('["native_unique_ids"]', self.builder)

    def test_contract_requires_explicit_approval_and_discloses_unperformed_engineering(self):
        self.assertIn('root.GetProperty("approval_required").GetBoolean()', self.builder)
        self.assertIn('ReadString(engineering, "status") != "not_performed"', self.builder)
        self.assertIn('required_before_construction', self.builder)
        self.assertIn('"engineering_validation"] = "not_performed"', self.builder)

    def test_active_plan_must_match_contract_storey(self):
        self.assertIn("document.ActiveView is not ViewPlan", self.builder)
        self.assertIn("view.GenLevel.Name", self.builder)
        self.assertIn("will not silently draw on another storey", self.builder)

    def test_device_room_and_route_envelope_checks_are_enforced(self):
        self.assertIn("device.XMm > room.XMm + room.WidthMm", self.builder)
        self.assertIn("route.Points.Any(point => !Inside(point.XMm, point.YMm, spec))", self.builder)
        self.assertIn("route.FromDeviceId", self.builder)
        self.assertIn("route.ToDeviceId", self.builder)

    def test_receipt_bound_undo_supports_created_mep_schematic_elements(self):
        self.assertIn('or "revit.create_mep_schematic"', self.dispatcher)
        self.assertIn("document.Delete(elementIds)", self.dispatcher)

    def test_builder_does_not_claim_calculated_or_connected_mep_systems(self):
        self.assertIn("does not create calculated", self.builder)
        self.assertIn("does not create Pipe, Duct, CableTray, Conduit or connected MEP systems", self.builder)
        self.assertIn("engineering_validation", self.builder)


if __name__ == "__main__":
    unittest.main()
