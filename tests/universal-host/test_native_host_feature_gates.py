"""Regression checks for native host feature gates.

These checks ensure a host cannot silently discard unsupported openings after
an approved proposal enters its independent native handoff queue. They are
source-contract tests; actual host GUI/API acceptance is tracked separately.
"""
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]


class NativeHostFeatureGateTests(unittest.TestCase):
    def test_autocad_rejects_openings_before_native_transaction(self):
        source = (ROOT / "adapters/autocad/NextAI.AutoCAD/FloorPlanBuilder.cs").read_text(encoding="utf-8")
        self.assertIn('unsupportedOpenings.GetArrayLength() > 0', source)
        self.assertIn("does not yet create hosted door/window openings", source)
        self.assertLess(source.index("does not yet create hosted door/window openings"),
                        source.index("public static IReadOnlyDictionary<string, object> Build"))

    def test_revit_rejects_openings_before_native_transaction(self):
        source = (ROOT / "adapters/revit/NextAI.Revit/FloorPlanBuilder.cs").read_text(encoding="utf-8")
        self.assertIn('unsupportedOpenings.GetArrayLength() > 0', source)
        self.assertIn("does not yet create hosted door/window openings", source)
        self.assertLess(source.index("does not yet create hosted door/window openings"),
                        source.index("public static IReadOnlyDictionary<string, object> Build"))

    def test_freecad_rejects_openings_before_loading_native_modules(self):
        source = (ROOT / "adapters/freecad/NextAIWorkbench/floorplan_builder.py").read_text(encoding="utf-8")
        self.assertIn('if plan.get("openings"):', source)
        self.assertIn("before opening a FreeCAD transaction", source)
        self.assertLess(source.index('if plan.get("openings"):'),
                        source.index("App, Draft, Arch = _freecad_modules()"))

    def test_bimcraft_rejects_openings_before_any_mcp_dry_run(self):
        source = (ROOT / "apps/NextAI.Desktop/BIMCraftMcpService.cs").read_text(encoding="utf-8")
        self.assertIn('unsupportedOpenings.GetArrayLength() > 0', source)
        self.assertIn("before MCP dry-run or execution", source)
        self.assertLess(source.index("before MCP dry-run or execution"),
                        source.index('CallTool("script", new { text = script, atomic = true, dry_run = true })'))

    def test_shared_designer_preserves_and_confirms_glazing_and_void_schedules(self):
        source = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        for field in (
            '"upper_floor_voids"', '"upper_floor_voids_confirmed"',
            '"floor_to_ceiling_openings"', '"floor_to_ceiling_openings_confirmed"',
            '"upper_floor_floor_plate_mm"',
        ):
            self.assertIn(field, source)
        self.assertIn('HasConfirmedArray("upper_floor_voids", "upper_floor_voids_confirmed")', source)
        self.assertIn('HasConfirmedArray("floor_to_ceiling_openings", "floor_to_ceiling_openings_confirmed")', source)
        self.assertIn("confirmed glazing schedule is preserved", source)


if __name__ == "__main__":
    unittest.main()
