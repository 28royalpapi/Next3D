from __future__ import annotations

import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
MATRIX_PATH = ROOT / "training/nextai/operator_phase3/native_desktop_operator_acceptance_matrix.v1.json"


class NativeDesktopOperatorAcceptanceMatrixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.matrix = json.loads(MATRIX_PATH.read_text(encoding="utf-8"))

    def test_all_four_hosts_are_required(self):
        self.assertEqual(
            set(self.matrix["hosts"]),
            {"autocad", "revit", "freecad", "bimcraft"},
        )
        for host in self.matrix["hosts"]:
            with self.subTest(host=host):
                self.assertIn("version_targets", self.matrix["hosts"][host])
                self.assertIn("native_ui_source", self.matrix["hosts"][host])

    def test_universal_operator_exam_includes_edit_and_native_undo(self):
        actions = [item["action"] for item in self.matrix["universal_sequence"]]
        self.assertEqual(
            actions,
            ["inspect", "create", "edit", "undo", "save", "close", "reopen", "verify", "receipt"],
        )
        self.assertIn("actual undo", self.matrix["universal_sequence"][3]["requirement"].lower())

    def test_acceptance_must_use_exact_live_surface_and_tool_schema(self):
        guards = " ".join(self.matrix["global_pass_conditions"]).lower()
        self.assertIn("exact live tool catalogue", guards)
        self.assertIn("exact observed ui surface", guards)
        self.assertIn("native undo", guards)
        self.assertIn("close and reopen", guards)

    def test_incomplete_host_capabilities_are_blockers_not_passes(self):
        self.assertEqual(
            self.matrix["release_policy"]["current_release_status"],
            "NOT_ACCEPTED_EDIT_UNDO_DESKTOP_PROOF_MISSING",
        )
        for host in self.matrix["hosts"]:
            self.assertTrue(self.matrix["hosts"][host]["blockers"], host)
            self.assertIn("current_implemented_acceptance", self.matrix["hosts"][host])

    def test_version_acceptance_is_per_host_year_not_inferred_from_a_modern_build(self):
        for host in ("autocad", "revit"):
            target = self.matrix["hosts"][host]["version_targets"]
            expected_range = "2014-2027"
            self.assertIn(expected_range, target)
            self.assertIn("independently", target)
        autocad_2014 = next(item for item in self.matrix["hosts"]["autocad"]["version_acceptance_cases"] if item["application_year"] == "2014")
        self.assertEqual(autocad_2014["variant"], "local_autodesk_19_1_net40")
        self.assertEqual(autocad_2014["api_compile_status"], "LOCAL_EXACT_19_1_SDK_COMPILE_REQUIRED")
        self.assertEqual(autocad_2014["actual_desktop_status"], "NOT_RUN")
        self.assertTrue(self.matrix["release_policy"]["host_years_must_be_reported_separately"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
