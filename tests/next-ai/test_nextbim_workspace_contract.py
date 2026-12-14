from __future__ import annotations

import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
VERIFIER = ROOT / "scripts" / "verify-source-patches.py"
WORKSPACE_PATCHER = ROOT / "scripts" / "apply-nextbim-assistant-workspace.py"


class NextBIMWorkspaceContractTests(unittest.TestCase):
    def test_source_verifier_preserves_the_upstream_default_workspace(self):
        source = VERIFIER.read_text(encoding="utf-8")

        self.assertIn(
            "right: vec![Stack::of(Palette::Properties), Stack::of(Palette::Browser)]",
            source,
        )
        self.assertIn("!closed.contains(&p) && p != Palette::Assistant", source)
        self.assertNotIn(
            'Stack { tabs: vec![Palette::Browser, Palette::Assistant], active: 1 }',
            source,
        )
        self.assertNotIn(
            "Next AI workspace is not visible beside the project browser by default",
            source,
        )

    def test_nextbim_branding_preserves_the_publisher_xml_root(self):
        source = WORKSPACE_PATCHER.read_text(encoding="utf-8")

        self.assertIn("stable publisher XML root", source)
        self.assertIn('#[serde(rename = "BIMCraftPublisher")]', source)
        self.assertIn('#[serde(rename = "Next BIMPublisher")]', source)

    def test_next_ai_branding_does_not_force_the_assistant_open(self):
        source = WORKSPACE_PATCHER.read_text(encoding="utf-8")

        self.assertIn('Palette::Assistant => msg!("Next AI")', source)
        self.assertIn("Designed by Yakub Mohammed Olajuwon", source)
        self.assertIn("ui.set_width(360.0)", source)
        self.assertIn("pub(crate) fn assistant_palette(&mut self, ui: &mut Ui)", source)
        self.assertNotIn("Yakub Muhammed", source)
        self.assertNotIn('\\\\n        let ctx = ui.ctx().clone();', source)
        self.assertIn('if name == "Assistant"', source)
        self.assertNotIn("right: vec!", source)
        self.assertNotIn("Target::Side", source)

        # The original on-demand Assistant palette is the Next AI workspace.
        # Do not add a second always-open egui side panel that changes model layout.
        native_patch = (ROOT / "patches" / "nextbim.patch").read_text(encoding="utf-8")
        self.assertNotIn("Panel::right", native_patch)
        self.assertNotIn("egui::Panel::right", native_patch)
        self.assertIn('match eframe::run_native("Next BIM"', native_patch)


if __name__ == "__main__":
    unittest.main()
# [run-native-build] Verify the patched native FreeCAD and BIMCraft sources end-to-end.
