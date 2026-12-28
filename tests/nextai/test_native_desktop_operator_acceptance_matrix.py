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
            "NOT_ACCEPTED_TYPED_DESKTOP_RECEIPTS_NOT_YET_CAPTURED",
        )
        for host in self.matrix["hosts"]:
            self.assertTrue(self.matrix["hosts"][host]["blockers"], host)
            self.assertIn("current_implemented_acceptance", self.matrix["hosts"][host])

    def test_typed_acceptance_runners_are_implemented_but_not_claimed_as_executed(self):
        hosts = self.matrix["hosts"]
        self.assertIn("NEXTAINATIVELINEACCEPTANCE", hosts["autocad"]["current_implemented_acceptance"]["create"])
        self.assertIn("Editor.Command", hosts["autocad"]["current_implemented_acceptance"]["undo"])
        self.assertIn("PostableCommand.Undo", hosts["revit"]["current_implemented_acceptance"]["undo"])
        self.assertIn("FreeCADGui.runCommand('Std_Undo')", hosts["freecad"]["current_implemented_acceptance"]["undo"])
        self.assertIn("bimcraft.undo_native_action", hosts["bimcraft"]["current_implemented_acceptance"]["undo"])
        for host, item in hosts.items():
            with self.subTest(host=host):
                self.assertTrue(item["blockers"])
                cases = item.get("version_acceptance_cases", [])
                self.assertTrue(cases)
                self.assertTrue(all(case["actual_desktop_status"] == "NOT_RUN" for case in cases))

    def test_legacy_autodesk_api_builds_are_recorded_separately_from_desktop_receipts(self):
        autocad = self.matrix["hosts"]["autocad"]
        revit = self.matrix["hosts"]["revit"]
        auto_cases = {item["application_year"]: item for item in autocad["version_acceptance_cases"]}
        revit_cases = {item["application_year"]: item for item in revit["version_acceptance_cases"]}
        for year in ("2015", "2016", "2017", "2018", "2019", "2020"):
            self.assertEqual(auto_cases[year]["api_compile_status"], "PASS")
            self.assertEqual(auto_cases[year]["api_compile_evidence"]["run_id"], 52299935176)
            self.assertEqual(auto_cases[year]["actual_desktop_status"], "NOT_RUN")
        for year in ("2014", "2015", "2016", "2017", "2018", "2019", "2020"):
            self.assertEqual(revit_cases[year]["api_compile_status"], "PASS")
            self.assertEqual(revit_cases[year]["api_compile_evidence"]["run_id"], 52299935176)
            self.assertEqual(revit_cases[year]["actual_desktop_status"], "NOT_RUN")
        self.assertEqual(auto_cases["2014"]["api_compile_status"], "LOCAL_EXACT_19_1_SDK_COMPILE_REQUIRED")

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
