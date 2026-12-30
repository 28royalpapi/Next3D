from __future__ import annotations

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


class RevitNativeStairToolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dispatcher = read("adapters/revit/NextAI.Revit/RevitNativeToolDispatcher.cs")
        cls.floorplan_builder = read("adapters/revit/NextAI.Revit/FloorPlanBuilder.cs")
        cls.native_palette = read("adapters/dotnet-workspace/NextAI.DotNetWorkspace/NativeToolPaletteWindow.cs")

    def test_stair_is_a_live_typed_native_tool(self):
        self.assertIn('DescribeTool("revit.create_stair", stairSchema.RootElement, false)', self.dispatcher)
        self.assertIn('"revit.create_stair" => CreateStair', self.dispatcher)
        schema_start = self.dispatcher.index("using JsonDocument stairSchema")
        schema_end = self.dispatcher.index("return new object[]", schema_start)
        schema = self.dispatcher[schema_start:schema_end]
        self.assertIn('"straight"', schema)
        self.assertIn('"dog_leg"', schema)
        self.assertIn('"base_level_id"', schema)
        self.assertIn('"top_level_id"', schema)
        self.assertIn('"project_internal_origin"', schema)

    def test_native_stairs_edit_scope_creates_real_runs_and_automatic_landing(self):
        start = self.dispatcher.index("private static string CreateStair")
        end = self.dispatcher.index("private static double RequiredFinite", start)
        implementation = self.dispatcher[start:end]
        self.assertIn("StairsEditScope", implementation)
        self.assertIn("StairsRun.CreateStraightRun", implementation)
        self.assertIn("StairsLanding.CanCreateAutomaticLanding", implementation)
        self.assertIn("StairsLanding.CreateAutomaticLanding", implementation)
        self.assertIn("stairsScope.Commit(new RollBackOnFailureStairPreprocessor())", implementation)
        self.assertIn("stairsScope.Cancel()", implementation)

    def test_post_commit_readback_verifies_each_run_landing_and_stable_identity(self):
        start = self.dispatcher.index("private static string CreateStair")
        end = self.dispatcher.index("private static double RequiredFinite", start)
        implementation = self.dispatcher[start:end]
        for evidence in (
            "GetStairsRuns()",
            "GetStairsLandings()",
            "SetEquals(runIds)",
            "SetEquals(landingIds)",
            "SetEquals(runUniqueIds)",
            "SetEquals(landingUniqueIds)",
            "ActualRisersNumber",
            "ActualTreadsNumber",
            "ActualRunWidth",
            "run.ActualRunWidth",
            "landing.GetStairs()",
            "landing.IsAutomaticLanding",
            "landing.Thickness",
            "run_components = runReadBack",
            "landing_components = landingReadBack",
        ):
            self.assertIn(evidence, implementation)

    def test_failed_post_commit_verification_removes_unverified_native_geometry(self):
        start = self.dispatcher.index("private static string CreateStair")
        end = self.dispatcher.index("private static double RequiredFinite", start)
        implementation = self.dispatcher[start:end]
        self.assertIn("DeleteUnverifiedStair()", implementation)
        self.assertIn("document.Delete(stairsId)", implementation)
        self.assertIn("orphanedComponents", implementation)
        self.assertIn("remaining.Length > 0", implementation)
        self.assertIn("generated stair was removed instead of returning an unverified success receipt", implementation)

    def test_revit_2021_net48_shared_source_compatibility(self):
        self.assertIn("using System.Globalization;", self.dispatcher)
        self.assertIn("private static bool IsFinite(double value)", self.dispatcher)
        self.assertNotIn("double.IsFinite(", self.dispatcher)
        self.assertIn("private static string InspectMepTypes(", self.dispatcher)
        self.assertIn("return JsonSerializer.Serialize(new", self.dispatcher)
        self.assertIn("class RollBackOnFailureStairPreprocessor : IFailuresPreprocessor", self.dispatcher)
        self.assertIn("failuresAccessor.GetFailureMessages()", self.dispatcher)
        self.assertIn("failureMessages.Count > 0", self.dispatcher)
        self.assertIn("FailureProcessingResult.ProceedWithRollBack", self.dispatcher)
        self.assertIn("FailureProcessingResult.Continue", self.dispatcher)
        self.assertNotIn(
            "value.Contains(token, StringComparison.Ordinal)",
            self.native_palette,
        )
        self.assertIn("value.IndexOf(token, StringComparison.Ordinal) >= 0", self.native_palette)

    def test_multistorey_receipt_state_is_declared_outside_transaction_try_scope(self):
        start = self.floorplan_builder.index("public static IReadOnlyDictionary<string, object> BuildMultiStorey")
        end = self.floorplan_builder.index("private static void Validate(", start)
        implementation = self.floorplan_builder[start:end]
        transaction_group = implementation.index("using TransactionGroup group")
        for declaration in (
            "var slabReceipts = new List<Dictionary<string, object>>()",
            "var roofReceipt = new Dictionary<string, object>()",
            "bool createThreeDimensionalShell = designMode == \"three_dimensional_massing\"",
        ):
            self.assertLess(implementation.index(declaration), transaction_group)
        self.assertIn("[\"slabs\"] = slabReceipts", implementation)
        self.assertIn("[\"roof\"] = roofReceipt", implementation)

    def test_footprint_roof_uses_legacy_api_accessors_and_reads_back_slope(self):
        self.assertIn("roof.set_DefinesSlope(modelCurve, definesSlope)", self.floorplan_builder)
        self.assertIn("roof.set_SlopeAngle(modelCurve,", self.floorplan_builder)
        self.assertIn("persisted.get_DefinesSlope(modelCurve)", self.floorplan_builder)
        self.assertIn("persisted.get_SlopeAngle(modelCurve)", self.floorplan_builder)
        self.assertNotIn("roof.DefinesSlope[modelCurve]", self.floorplan_builder)
        self.assertNotIn("roof.SlopeAngle[modelCurve]", self.floorplan_builder)

    def test_revit_stair_tool_supports_transposed_footprints_without_axis_guessing(self):
        start = self.dispatcher.index("private static string CreateStair")
        end = self.dispatcher.index("private static double RequiredFinite", start)
        implementation = self.dispatcher[start:end]
        self.assertIn('"rotation_degrees":{"type":"integer","enum":[0,90]}', self.dispatcher)
        self.assertIn('bool runAlongX = rotationDegrees == 0', implementation)
        self.assertIn('double axisX = runAlongX ? 1.0 : 0.0', implementation)
        self.assertIn('double crossX = runAlongX ? 0.0 : 1.0', implementation)
        self.assertIn('firstStart.Y + axisY * internalRunLength', implementation)
        self.assertIn('firstEnd.Y + crossY * flightOffset', implementation)
        self.assertIn('rotation_degrees = rotationDegrees', implementation)

    def test_multistorey_3d_intent_executes_verified_parametric_stairs_or_fails_closed(self):
        start = self.floorplan_builder.index("public static IReadOnlyDictionary<string, object> BuildMultiStorey")
        end = self.floorplan_builder.index("private static void Validate(", start)
        implementation = self.floorplan_builder[start:end]
        self.assertIn('designMode is "three_dimensional_massing" or "native_parametric_model"', implementation)
        self.assertIn("createNativeThreeDimensionalStairs", implementation)
        self.assertIn('riser_count (2–80); no riser count is guessed', implementation)
        self.assertIn('landing_gap_mm; no gap is assumed', implementation)
        self.assertIn("RevitNativeToolDispatcher.CreateApprovedMultiStoreyStair(", implementation)
        self.assertIn("nativeVerified.ValueKind != JsonValueKind.True", implementation)
        self.assertIn("native_stair_receipt", implementation)
        self.assertIn("three_dimensional_stair_element\"] = createNativeThreeDimensionalStairs", implementation)
        self.assertIn("native_revit_parametric_stairs_runs_landings_plus_2d_plan_details", implementation)
        self.assertIn("stairDetailTransaction", implementation)

    def test_two_dimensional_mode_remains_2d_and_does_not_call_native_stair_bridge(self):
        start = self.floorplan_builder.index("public static IReadOnlyDictionary<string, object> BuildMultiStorey")
        end = self.floorplan_builder.index("private static void Validate(", start)
        implementation = self.floorplan_builder[start:end]
        gate = implementation.index("if (createNativeThreeDimensionalStairs)")
        bridge = implementation.index("RevitNativeToolDispatcher.CreateApprovedMultiStoreyStair(")
        self.assertLess(gate, bridge)
        self.assertIn('native_2d_plan_detail_only_not_a_3d_revit_stair_element', implementation)

    def test_native_parametric_receipt_does_not_claim_unbuilt_floor_slabs_or_roof(self):
        start = self.floorplan_builder.index("public static IReadOnlyDictionary<string, object> BuildMultiStorey")
        end = self.floorplan_builder.index("private static void Validate(", start)
        implementation = self.floorplan_builder[start:end]
        self.assertIn('designMode == "two_dimensional_drawing"', implementation)
        self.assertIn('"not_generated_in_native_parametric_mode"', implementation)
        self.assertIn('"native_levels_walls_rooms_openings_parametric_revit_stairs_without_floor_slab_roof_shell"', implementation)
        self.assertIn('no 3D floor-slab or roof shell is generated in native_parametric_model mode', implementation)
        self.assertIn('does not generate floor slabs, slab openings or roof shell geometry', implementation)

    def test_receipt_does_not_claim_save_reopen_acceptance(self):
        start = self.dispatcher.index("private static string CreateStair")
        end = self.dispatcher.index("private static double RequiredFinite", start)
        implementation = self.dispatcher[start:end]
        self.assertIn('saved = false', implementation)
        self.assertIn('save_reopen = "not_performed"', implementation)


if __name__ == "__main__":
    unittest.main(verbosity=2)
