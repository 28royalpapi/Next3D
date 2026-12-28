from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
AUTOCAD = ROOT / "adapters/autocad/NextAI.AutoCAD/NextAIExtension.cs"
REVIT = ROOT / "adapters/revit/NextAI.Revit/NextAIApplication.cs"


class LiveAutodeskRibbonHeartbeatRefreshTests(unittest.TestCase):
    def test_autocad_refreshes_read_only_ribbon_catalogue_during_heartbeat_poll(self):
        source = AUTOCAD.read_text(encoding="utf-8")
        poll = source.split("private static void PollApprovedHandoff()", 1)[1].split(
            "internal static void HandoffFinished", 1
        )[0]
        self.assertIn("RefreshNativeUiCatalog();", poll)
        self.assertIn('NativeRibbonCatalog.Capture("autocad", HostInfo.Version())', source)
        self.assertIn("TimeSpan.FromSeconds(5)", source)

    def test_revit_refreshes_read_only_ribbon_catalogue_before_heartbeat_write(self):
        source = REVIT.read_text(encoding="utf-8")
        poll = source.split("private static void PollApprovedHandoff(string version)", 1)[1].split(
            "internal static void HandoffFinished", 1
        )[0]
        self.assertIn("RefreshNativeUiCatalog(version);", poll)
        self.assertIn('NativeRibbonCatalog.Capture("revit", version)', source)
        self.assertIn("TimeSpan.FromSeconds(5)", source)
        self.assertLess(poll.index("RefreshNativeUiCatalog(version);"),
                        poll.index("HostHandoffStore.WriteConnectorStatus("))

    def test_refresh_helpers_are_throttled_and_read_only(self):
        for path, method in ((AUTOCAD, "RefreshNativeUiCatalog()"), (REVIT, "RefreshNativeUiCatalog(string version)")):
            source = path.read_text(encoding="utf-8")
            helper = source.split("private static void " + method, 1)[1].split("\n    }", 1)[0]
            self.assertIn("TimeSpan.FromSeconds(5)", helper)
            self.assertIn("NativeRibbonCatalog.Capture", helper)
            self.assertNotIn("Execute(", helper)
            self.assertNotIn("PerformClick", helper)


if __name__ == "__main__":
    unittest.main(verbosity=2)
