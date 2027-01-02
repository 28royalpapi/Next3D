from __future__ import annotations

import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
CATALOG_PATH = ROOT / "docs/next-ai/catalogs/BIMCRAFT_NATIVE_COMMANDS.v1.json"
BUILDER_PATH = ROOT / "apps/NextAI.Desktop/BIMCraftMcpService.cs"
MCP_PATH = ROOT / "apps/NextAI.McpServer/Program.cs"
SCHEMA_PATH = ROOT / "adapters/universal-host/building-model-intent.schema.v1.json"


class BimCraftMultiStoreyArchitectureCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
        cls.commands = {item["id"]: item for item in cls.catalog["commands"]}
        cls.builder = BUILDER_PATH.read_text(encoding="utf-8")
        cls.mcp = MCP_PATH.read_text(encoding="utf-8")
        cls.schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))

    def test_live_catalog_supports_the_exact_stair_floor_opening_and_roof_fields(self):
        stair = self.commands["stair"]["parameters"]
        for field in ("start", "end", "level", "top_level", "height", "width", "riser", "tread", "landings"):
            self.assertIn(field, stair)
        floor = self.commands["floor"]["parameters"]
        for field in ("boundary", "openings", "level", "type"):
            self.assertIn(field, floor)
        roof = self.commands["roof"]["parameters"]
        for field in ("level", "boundary", "slope", "overhang", "gables"):
            self.assertIn(field, roof)
        for command_id in ("stair", "floor", "roof"):
            self.assertEqual(self.commands[command_id]["registration_kind"], "edit")
            self.assertTrue(self.commands[command_id]["undoable"])

    def test_multistorey_builder_requires_live_editable_stair_and_roof_commands(self):
        start = self.builder.index("private static string BuildMultiStoreyScript(")
        end = self.builder.index("private static void AddEdge(", start)
        method = self.builder[start:end]
        self.assertIn('RequireCommand(records, "stair", "start", "end", "level", "top_level", "height", "width", "riser", "tread", "landings")', method)
        self.assertIn('RequireCommand(records, "roof", "level", "boundary", "slope", "overhang", "gables")', method)
        self.assertIn('steps.Add(("stair"', method)
        self.assertIn('steps.Add(("roof"', method)

    def test_stair_flight_direction_is_explicit_and_checked_against_footprint(self):
        start = self.builder.index("private static string BuildMultiStoreyScript(")
        end = self.builder.index("private static void AddEdge(", start)
        method = self.builder[start:end]
        self.assertIn('stair.TryGetProperty("native_path"', method)
        self.assertIn("requires confirmed native_path.start_mm and native_path.end_mm coordinates", method)
        self.assertIn("bool Inside(double x, double y)", method)
        self.assertIn("if (!Inside(startX, startY) || !Inside(endX, endY))", method)
        self.assertIn("x >= fx - 1.0 && y >= fy - 1.0", method)
        self.assertIn("x <= fx + fw + 1.0 && y <= fy + fd + 1.0", method)
        self.assertIn('if ((stairType is "dog_leg" or "half_turn") && !hasHalfTurnLanding)', method)
        self.assertIn('if (stairType == "straight" && landings.Count > 0)', method)
        self.assertIn("if (turnDegrees is 180 or -180) hasHalfTurnLanding = true;", method)
        self.assertIn("landing_depth_mm must equal clear_width_mm", method)
        self.assertIn("Math.Ceiling(rise / riser)", method)
        self.assertIn("explicit 180-degree returning landing", method)

    def test_floor_type_uses_shared_slab_thickness_not_wall_thickness(self):
        start = self.builder.index("private static string BuildMultiStoreyScript(")
        end = self.builder.index("private static void AddEdge(", start)
        method = self.builder[start:end]
        self.assertIn('level.TryGetProperty("slab_thickness_mm"', method)
        self.assertIn('category = "wall", name = wallType, thickness = wallThickness', method)
        self.assertIn('category = "floor", name = floorType, thickness = slabThickness', method)

    def test_stair_and_open_to_below_rectangles_become_upper_floor_openings(self):
        start = self.builder.index("private static string BuildMultiStoreyScript(")
        end = self.builder.index("private static void AddEdge(", start)
        method = self.builder[start:end]
        self.assertIn('ReadJsonString(voidItem, "upper_level_id")', method)
        self.assertIn('ReadJsonString(stair, "upper_level_id")', method)
        self.assertIn("AddFloorOpening(levelId", method)
        self.assertIn('floorParameters["openings"]', method)
        self.assertIn("BIMCraft slab openings/voids overlap on the same floor plate", method)

    def test_roof_compiler_fails_closed_for_unsupported_forms(self):
        start = self.builder.index("private static string BuildMultiStoreyScript(")
        end = self.builder.index("private static void AddEdge(", start)
        method = self.builder[start:end]
        self.assertIn('roofType is not ("flat" or "gable")', method)
        self.assertIn("confirmed flat and gable roofs only", method)
        self.assertIn('ridgeDirection == "y" ? new[] { 0, 2 } : new[] { 1, 3 }', method)

    def test_shared_mcp_compiler_carries_explicit_run_path_and_roof_for_bimcraft(self):
        self.assertIn('host is "freecad" or "bimcraft"', self.mcp)
        self.assertIn('route.TryGetProperty("run_path"', self.mcp)
        self.assertIn('stair["native_path"] = runPath.Clone()', self.mcp)
        self.assertIn('host is "freecad" or "bimcraft"', self.mcp)
        self.assertIn('host == "bimcraft" ? "bimcraft.create_floor_plan"', self.mcp)

    def test_portable_schema_defines_the_bimcraft_run_path_without_host_specific_fields(self):
        route = self.schema["$defs"]["verticalRoute"]
        run_path = route["properties"]["run_path"]
        self.assertEqual(run_path["required"], ["start_mm", "end_mm", "landings"])
        self.assertEqual(run_path["properties"]["start_mm"]["maxItems"], 2)
        self.assertEqual(run_path["properties"]["end_mm"]["maxItems"], 2)
        self.assertEqual(run_path["properties"]["landings"]["items"]["required"], ["after_risers", "turn_degrees"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
