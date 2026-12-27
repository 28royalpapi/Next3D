from __future__ import annotations

import sys
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "nextcad-ai" / "NextAI" / "next_ai"))
import freecad_tools


class FreeCADPersistentStateHashTests(unittest.TestCase):
    def test_transient_document_name_does_not_change_saved_model_state_hash(self):
        common = {
            "label": "FreeCAD Phase 3 Acceptance",
            "file": "/tmp/phase3-acceptance.FCStd",
            "object_count": 1,
            "objects": [{
                "name": "Rectangle",
                "label": "Evidence rectangle",
                "type": "Part::Part2DObjectPython",
                "shape": {
                    "valid": True,
                    "edges": 4,
                    "area_mm2": 0.0,
                    "bounding_box_mm": {
                        "length_x": 4000.0,
                        "length_y": 3000.0,
                    },
                },
            }],
            "objects_truncated": False,
        }
        before = {"name": "OriginalSessionDocument", **common}
        after_reopen = {"name": "phase3_acceptance", **common}
        with patch.object(freecad_tools, "_doc_summary", side_effect=[before, after_reopen]):
            before_hash = freecad_tools._native_document_state_hash(object())
            reopened_hash = freecad_tools._native_document_state_hash(object())
        self.assertEqual(before_hash, reopened_hash)

    def test_persistent_document_label_change_changes_state_hash(self):
        before = {
            "name": "SessionA",
            "label": "Phase 3 Acceptance",
            "file": "/tmp/phase3.FCStd",
            "object_count": 0,
            "objects": [],
            "objects_truncated": False,
        }
        after = dict(before, name="SessionB", label="Different project label")
        with patch.object(freecad_tools, "_doc_summary", side_effect=[before, after]):
            before_hash = freecad_tools._native_document_state_hash(object())
            changed_hash = freecad_tools._native_document_state_hash(object())
        self.assertNotEqual(before_hash, changed_hash)

    def test_persistent_geometry_change_changes_state_hash(self):
        before = {
            "name": "SessionA",
            "label": "Phase 3 Acceptance",
            "file": "/tmp/phase3.FCStd",
            "object_count": 1,
            "objects": [{"name": "Rectangle", "shape": {"bounding_box_mm": {"length_x": 4000.0}}}],
            "objects_truncated": False,
        }
        after = {
            **before,
            "name": "SessionB",
            "objects": [{"name": "Rectangle", "shape": {"bounding_box_mm": {"length_x": 4500.0}}}],
        }
        with patch.object(freecad_tools, "_doc_summary", side_effect=[before, after]):
            before_hash = freecad_tools._native_document_state_hash(object())
            changed_hash = freecad_tools._native_document_state_hash(object())
        self.assertNotEqual(before_hash, changed_hash)


if __name__ == "__main__":
    unittest.main(verbosity=2)
