from __future__ import annotations

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


class FreeCADNativeViewportFeedbackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.panel = read("adapters/freecad/NextAIWorkbench/nextai_panel.py")
        cls.server = read("apps/NextAI.McpServer/Program.cs")

    def test_freecad_captures_real_current_view_without_changing_document_or_camera(self):
        start = self.panel.index("def _publish_freecad_view_snapshot")
        end = self.panel.index("def _install_handoff_poller", start)
        capture = self.panel[start:end]
        self.assertIn("Gui.ActiveDocument.ActiveView", capture)
        self.assertIn('saveImage(str(temporary_image), 1280, 960, "Current")', capture)
        self.assertIn("camera_changed_by_capture", capture)
        self.assertIn("document_modified_by_capture", capture)
        self.assertIn("hashlib.sha256", capture)
        self.assertIn("os.replace", capture)

    def test_capture_is_rate_limited_and_skips_during_native_action(self):
        self.assertIn('"last_view_capture": 0.0', self.panel)
        self.assertIn("now - state[\"last_view_capture\"] >= 5.0", self.panel)
        self.assertIn("if state[\"busy\"]:", self.panel)
        self.assertIn("_publish_freecad_view_snapshot(", self.panel)

    def test_mcp_exposes_readonly_image_content_for_freecad(self):
        self.assertIn('name = "nextai.get_native_view_snapshot"', self.server)
        self.assertIn('if (name == "nextai.get_native_view_snapshot")', self.server)
        self.assertIn('type = "image", data = Convert.ToBase64String(bytes), mimeType = "image/png"', self.server)
        self.assertIn("actualHash", self.server)
        self.assertIn("HostHandoffStore.ReadConnectorStatus(\"freecad\", maxAgeSeconds: 30)", self.server)

    def test_mcp_checks_session_document_version_png_signature_and_hash(self):
        for check in (
            'GetString(record, "application_version") != GetString(live, "application_version")',
            'GetString(record, "document_id") != GetString(live, "document_id")',
            'GetString(record, "session_id") != GetString(live, "session_id")',
            "new byte[] { 137, 80, 78, 71, 13, 10, 26, 10 }",
            'GetString(record, "sha256")',
            'DateTimeOffset.TryParse(capturedAtText',
            'captureAge > TimeSpan.FromSeconds(15)',
            "bytes.Length > 8 * 1024 * 1024",
        ):
            self.assertIn(check, self.server)

    def test_all_other_native_host_screenshot_support_is_explicitly_pending(self):
        self.assertIn("AutoCAD, Revit and BIMCraft viewport-image bridges are not yet implemented", self.server)
        self.assertIn('new[] { "freecad" }', self.server)


if __name__ == "__main__":
    unittest.main()
