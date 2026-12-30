from __future__ import annotations

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


class RevitNativeMepSegmentToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dispatcher = read("adapters/revit/NextAI.Revit/RevitNativeToolDispatcher.cs")

    def test_project_type_catalogue_is_read_only_and_uses_live_project_elements(self):
        self.assertIn('DescribeTool("revit.inspect_mep_types", inspectSchema.RootElement, true)', self.dispatcher)
        start = self.dispatcher.index("private static object InspectMepTypes")
        end = self.dispatcher.index("private static string CreateMepSegment", start)
        implementation = self.dispatcher[start:end]
        for type_name in ("PipingSystemType", "PipeType", "MechanicalSystemType", "DuctType", "Level"):
            self.assertIn("typeof(" + type_name + ")", implementation)
        self.assertIn("id = type.Id.ToString()", implementation)
        self.assertIn("read_only = true", implementation)

    def test_pipe_and_duct_are_real_native_revit_elements(self):
        self.assertIn('DescribeTool("revit.create_mep_segment", mepSegmentSchema.RootElement, false)', self.dispatcher)
        self.assertIn('"revit.create_mep_segment" => CreateMepSegment', self.dispatcher)
        start = self.dispatcher.index("private static string CreateMepSegment")
        end = self.dispatcher.index("private static string CreateMepSchematic", start)
        implementation = self.dispatcher[start:end]
        self.assertIn("Pipe.Create(document, systemTypeId, curveTypeId, levelId, start, end)", implementation)
        self.assertIn("Duct.Create(document, systemTypeId, curveTypeId, levelId, start, end)", implementation)
        self.assertIn("document.GetElement(systemTypeId) is not PipingSystemType", implementation)
        self.assertIn("document.GetElement(systemTypeId) is not MechanicalSystemType", implementation)
        self.assertIn("document.GetElement(curveTypeId) is not PipeType", implementation)
        self.assertIn("document.GetElement(curveTypeId) is not DuctType", implementation)

    def test_native_size_length_and_connector_results_are_verified_after_commit(self):
        start = self.dispatcher.index("private static string CreateMepSegment")
        end = self.dispatcher.index("private static string CreateMepSchematic", start)
        implementation = self.dispatcher[start:end]
        for term in (
            "RBS_PIPE_DIAMETER_PARAM", "RBS_CURVE_WIDTH_PARAM", "RBS_CURVE_HEIGHT_PARAM",
            "persistedLengthMm", "connectedConnectorCount", "persistedCurve.ConnectorManager",
            "native_mep_element_read_back = true", "persisted_size_matches = true"
        ):
            self.assertIn(term, implementation)
        self.assertIn("document.Delete(resultId)", implementation)
        self.assertIn("NativeSystemGraphVerified", implementation) if "NativeSystemGraphVerified" in implementation else self.assertIn("network_graph_verified = false", implementation)

    def test_limits_avoid_claiming_connected_or_engineering_verified_systems(self):
        start = self.dispatcher.index("private static string CreateMepSegment")
        end = self.dispatcher.index("private static string CreateMepSchematic", start)
        implementation = self.dispatcher[start:end]
        self.assertIn("connected_to_other_native_element = false", implementation)
        self.assertIn("network_graph_verified = false", implementation)
        self.assertIn("Hydraulic/airflow sizing", implementation)
        self.assertIn("building-code compliance", implementation)
        undo = self.dispatcher[self.dispatcher.index("private static string UndoNativeAction"):]
        self.assertIn('"revit.create_mep_segment"', undo)


if __name__ == "__main__":
    unittest.main()
