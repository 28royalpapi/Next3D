from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
VERIFIER = ROOT / "scripts" / "verify-source-patches.py"
WORKSPACE_PATCHER = ROOT / "scripts" / "apply-nextbim-assistant-workspace.py"


class NextBIMWorkspaceContractTests(unittest.TestCase):
    def test_source_verifier_requires_the_native_assistant_to_open_on_startup(self):
        source = VERIFIER.read_text(encoding="utf-8")

        self.assertIn(
            "right: vec![Stack::of(Palette::Properties), Stack::of(Palette::Browser)]",
            source,
        )
        self.assertIn("d.show(Palette::Assistant, true);", source)
        self.assertIn("d.activate(Palette::Assistant);", source)
        self.assertIn("Inside Next BIM · BIMCraft", source)
        self.assertIn('env!("CARGO_PKG_VERSION")', source)

    def test_nextbim_branding_preserves_the_publisher_xml_root(self):
        source = WORKSPACE_PATCHER.read_text(encoding="utf-8")

        self.assertIn("stable publisher XML root", source)
        self.assertIn('#[serde(rename = "BIMCraftPublisher")]', source)
        self.assertIn('#[serde(rename = "Next BIMPublisher")]', source)

    def test_next_ai_uses_the_native_assistant_and_opens_it_on_startup(self):
        source = WORKSPACE_PATCHER.read_text(encoding="utf-8")

        self.assertIn('Palette::Assistant => msg!("NextAI")', source)
        self.assertIn('if name == "Assistant"', source)
        self.assertIn("d.show(Palette::Assistant, true);", source)
        self.assertIn("d.activate(Palette::Assistant);", source)

        # The native Assistant is re-used; no duplicate placeholder panel.
        native_patch = (ROOT / "patches" / "nextbim.patch").read_text(encoding="utf-8")
        self.assertNotIn("Panel::right", native_patch)
        self.assertNotIn("egui::Panel::right", native_patch)
        self.assertIn('match eframe::run_native("Next BIM"', native_patch)


if __name__ == "__main__":
    unittest.main()
# [run-native-build] Verify the patched native FreeCAD and BIMCraft sources end-to-end.
