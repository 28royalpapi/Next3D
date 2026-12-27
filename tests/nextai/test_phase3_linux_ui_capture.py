from __future__ import annotations

import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "training" / "nextai" / "operator_phase3"))
from capture_live_ui_evidence_linux import (
    Phase3UICaptureError,
    _action_index,
    _stable_window_title,
)


class LinuxFreeCADLiveUICaptureTests(unittest.TestCase):
    def test_freecad_modified_marker_is_ignored_only_for_window_identity(self):
        self.assertEqual(
            _stable_window_title("* freecad-draft - FreeCAD 26.3.0"),
            "freecad-draft - FreeCAD 26.3.0",
        )
        self.assertEqual(
            _stable_window_title("freecad-draft - FreeCAD 26.3.0"),
            "freecad-draft - FreeCAD 26.3.0",
        )
        self.assertNotEqual(
            _stable_window_title("* freecad-draft - FreeCAD 26.3.0"),
            _stable_window_title("freecad-other - FreeCAD 26.3.0"),
        )

    def test_same_native_command_can_exist_in_distinct_toolbars(self):
        catalogue = {
            "toolbars": [
                {
                    "title": "Draft Snap",
                    "actions": [{"object_name": "Draft_Snap_Lock", "text": "Lock"}],
                },
                {
                    "title": "Draft Creation",
                    "actions": [{"object_name": "Draft_Snap_Lock", "text": "Lock"}],
                },
            ]
        }
        index = _action_index(catalogue)
        self.assertEqual(len(index), 2)
        self.assertIn(("Draft Snap", "Draft_Snap_Lock"), index)
        self.assertIn(("Draft Creation", "Draft_Snap_Lock"), index)

    def test_duplicate_native_command_inside_same_toolbar_is_rejected(self):
        catalogue = {
            "toolbars": [{
                "title": "Draft Snap",
                "actions": [
                    {"object_name": "Draft_Snap_Lock", "text": "Lock"},
                    {"object_name": "Draft_Snap_Lock", "text": "Lock duplicate"},
                ],
            }]
        }
        with self.assertRaisesRegex(Phase3UICaptureError, "within toolbar"):
            _action_index(catalogue)


if __name__ == "__main__":
    unittest.main(verbosity=2)
