from __future__ import annotations

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


class RevitNativeMepRouteToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dispatcher = read("adapters/revit/NextAI.Revit/RevitNativeToolDispatcher.cs")

    def test_route_is_a_live_typed_native_pipe_or_duct_tool(self):
        self.assertIn('DescribeTool("revit.create_mep_route", mepRouteSchema.RootElement, false)', self.dispatcher)
        self.assertIn('"revit.create_mep_route" => CreateMepRoute', self.dispatcher)
        start = self.dispatcher.index("using JsonDocument mepRouteSchema")
        end = self.dispatcher.index("using JsonDocument undoSchema", start)
        schema = self.dispatcher[start:end]
        self.assertIn('"points_mm"', schema)
        self.assertIn('"pipe"', schema)
        self.assertIn('"duct"', schema)
        self.assertIn('"system_type_id"', schema)
        self.assertIn('"curve_type_id"', schema)
        self.assertIn('"level_id"', schema)

    def test_segments_use_native_revit_system_types_and_elbow_fittings(self):
        start = self.dispatcher.index("private static string CreateMepRoute")
        end = self.dispatcher.index("private static string CreateMepSegment", start)
        implementation = self.dispatcher[start:end]
        self.assertIn("Pipe.Create(document, systemTypeId, curveTypeId, levelId, start, end)", implementation)
        self.assertIn("Duct.Create(document, systemTypeId, curveTypeId, levelId, start, end)", implementation)
        self.assertIn("document.Create.NewElbowFitting(previous, next)", implementation)
        self.assertIn("PipingSystemType", implementation)
        self.assertIn("MechanicalSystemType", implementation)
        self.assertIn("Math.Abs(cosine) > 0.01", implementation)

    def test_native_route_connectivity_is_verified_after_transaction_commit(self):
        start = self.dispatcher.index("private static string CreateMepRoute")
        end = self.dispatcher.index("private static string CreateMepSegment", start)
        implementation = self.dispatcher[start:end]
        self.assertIn("previous.IsConnected", implementation)
        self.assertIn("next.IsConnected", implementation)
        self.assertIn("reopenedConnectedCount", implementation)
        self.assertIn("connected_within_submitted_route = true", implementation)
        self.assertIn("every_internal_connector_is_connected = true", implementation)
        self.assertIn("native_fitting_element_ids", implementation)
        self.assertIn("FamilyInstance fitting", implementation)

    def test_failed_or_unverified_route_is_rolled_back_or_deleted(self):
        start = self.dispatcher.index("private static string CreateMepRoute")
        end = self.dispatcher.index("private static string CreateMepSegment", start)
        implementation = self.dispatcher[start:end]
        self.assertIn("transaction.RollBack()", implementation)
        self.assertIn("remove unverified native MEP route", implementation)
        self.assertIn("document.Delete(id)", implementation)
        self.assertIn('"revit.create_mep_route"', self.dispatcher[self.dispatcher.index("private static string UndoNativeAction"):])

    def test_scope_does_not_claim_external_system_or_engineering_validation(self):
        start = self.dispatcher.index("private static string CreateMepRoute")
        end = self.dispatcher.index("private static string CreateMepSegment", start)
        implementation = self.dispatcher[start:end]
        self.assertIn("connected_to_external_equipment_or_system = false", implementation)
        self.assertIn("full_building_network_graph_verified = false", implementation)
        self.assertIn("Hydraulic/airflow sizing", implementation)
        self.assertIn("Only 90-degree bends are supported", implementation)


if __name__ == "__main__":
    unittest.main()
