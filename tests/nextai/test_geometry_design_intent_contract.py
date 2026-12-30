from __future__ import annotations

import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


class GeometryDesignIntentContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = json.loads(
            read("adapters/universal-host/geometry-design-intent.schema.v1.json")
        )
        cls.program = read("apps/NextAI.McpServer/Program.cs")
        cls.project = read("apps/NextAI.McpServer/NextAI.McpServer.csproj")
        cls.local_reasoner = read(
            "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs"
        )

    def test_contract_is_general_host_neutral_and_mm_based(self):
        self.assertEqual(self.schema["properties"]["schema_version"]["const"],
                         "nextai.geometry-design-intent.v1")
        self.assertEqual(self.schema["properties"]["units"]["const"], "mm")
        self.assertEqual(self.schema["additionalProperties"], False)
        self.assertEqual(self.schema["properties"]["mutation_permitted"]["const"], False)
        self.assertIn("general_cad",
                      self.schema["$defs"]["geometryEntity"]["properties"]["kind"]["enum"]
                      if "general_cad" in self.schema["$defs"]["geometryEntity"]["properties"]["kind"]["enum"]
                      else self.schema["properties"]["design"]["properties"]["domain"]["enum"])

    def test_contract_covers_2d_3d_geometry_and_feature_graph(self):
        kinds = set(self.schema["$defs"]["geometryEntity"]["properties"]["kind"]["enum"])
        self.assertTrue({
            "point", "line", "polyline", "arc", "circle", "ellipse",
            "spline", "box", "cylinder", "cone", "sphere", "torus", "profile"
        }.issubset(kinds))
        operations = set(self.schema["$defs"]["feature"]["properties"]["operation"]["enum"])
        self.assertTrue({
            "extrude", "revolve", "sweep", "loft", "boolean_union",
            "boolean_subtract", "boolean_intersect", "fillet", "chamfer",
            "shell", "mirror", "linear_pattern", "circular_pattern", "transform"
        }.issubset(operations))
        self.assertIn("feature_graph", self.schema["required"])
        self.assertIn("constraints", self.schema["required"])
        self.assertIn("dimensions", self.schema["required"])

    def test_contract_includes_measurable_independent_acceptance_assertions(self):
        assertions = self.schema["$defs"]["assertion"]["properties"]["kind"]["enum"]
        self.assertTrue({
            "bounding_box", "length", "area", "volume", "solid_validity",
            "watertight", "interference_free", "distance", "alignment"
        }.issubset(set(assertions)))
        self.assertIn("design_assertions", self.schema["required"])
        self.assertIn("uncertainty_register", self.schema["required"])

    def test_mcp_exposes_embedded_read_only_geometry_contract(self):
        self.assertIn('name = "nextai.geometry_design_contract"', self.program)
        self.assertIn('"nextai.geometry_design_contract" => LoadGeometryDesignIntentSchema()', self.program)
        self.assertIn("NextAI.McpServer.geometry-design-intent.schema.v1.json", self.program)
        self.assertIn("geometry-design-intent.schema.v1.json", self.project)
        self.assertIn("readOnlyHint = true", self.program)

    def test_local_reasoner_handles_non_building_cad_without_fabricating_host_tools(self):
        self.assertIn("Do not force every request into an architectural floor plan", self.local_reasoner)
        self.assertIn("dependency-ordered feature sequence", self.local_reasoner)
        self.assertIn("exact mutating tool IDs and schemas", self.local_reasoner)
        self.assertIn("If a required operation is absent from the live host catalogue", self.local_reasoner)
        self.assertIn("never claim a 2D line is a solid", self.local_reasoner)

    def test_large_native_sequence_limit_is_consistent_across_all_layers(self):
        bridge = read("adapters/dotnet-workspace/NextAI.DotNetWorkspace/McpApprovalBridge.cs")
        desktop = read("apps/NextAI.Desktop/MainWindow.xaml.cs")
        designer = self.local_reasoner
        self.assertIn("maxItems = 256", self.program)
        self.assertIn("actions.GetArrayLength() is < 1 or > 256", self.program)
        self.assertIn("actions.GetArrayLength() is < 1 or > 256", bridge)
        self.assertIn("actions.GetArrayLength() is < 1 or > 256", desktop)
        self.assertIn("maxItems = 256", designer)
        self.assertIn("nativeSequence.GetArrayLength() > 256", designer)


if __name__ == "__main__":
    unittest.main()
