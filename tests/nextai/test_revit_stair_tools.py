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
        self.assertIn("stairsScope.Commit()", implementation)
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

    def test_receipt_does_not_claim_save_reopen_acceptance(self):
        start = self.dispatcher.index("private static string CreateStair")
        end = self.dispatcher.index("private static double RequiredFinite", start)
        implementation = self.dispatcher[start:end]
        self.assertIn('saved = false', implementation)
        self.assertIn('save_reopen = "not_performed"', implementation)


if __name__ == "__main__":
    unittest.main(verbosity=2)
