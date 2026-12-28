from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLAN = ROOT / "adapters" / "universal-host" / "VERSION_BUILD_COVERAGE_PLAN.v1.json"


class EveryHostVersionCoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.plan = json.loads(PLAN.read_text(encoding="utf-8"))
        cls.compat = json.loads(
            (ROOT / "adapters/universal-host/HOST_VERSION_COMPATIBILITY.v1.json").read_text(encoding="utf-8")
        )
        cls.modern_workflow = (ROOT / ".github/workflows/nextai-operator-toolbar-validation.yml").read_text(encoding="utf-8")
        cls.legacy_workflow = (ROOT / ".github/workflows/nextai-legacy-sdk-build.yml").read_text(encoding="utf-8")
        cls.freecad_workflow = (ROOT / ".github/workflows/nextai-windows-standalone.yml").read_text(encoding="utf-8")
        cls.installer = (ROOT / "scripts/Install-NextAI-Connectors.ps1").read_text(encoding="utf-8")
        cls.build_script = (ROOT / "scripts/build-nextai-windows-addins.ps1").read_text(encoding="utf-8")
        cls.acceptance = json.loads(
            (ROOT / "training/nextai/operator_phase3/native_desktop_operator_acceptance_matrix.v1.json").read_text(encoding="utf-8")
        )

    def _assert_matrix_years(self, host: str):
        rows = self.plan["hosts"][host]["exact_years"]
        actual = {int(item["year"]) for item in rows}
        start_year = 2014
        self.assertEqual(actual, set(range(start_year, 2028)))
        self.assertEqual(len(rows), 2028 - start_year)
        self.assertTrue(all(item["native_desktop_acceptance"] == "NOT_ACCEPTED_CREATE_EDIT_UNDO_SAVE_REOPEN_REQUIRED"
                            for item in rows))

    def test_autocad_2014_through_2027_are_all_individually_tracked(self):
        self._assert_matrix_years("autocad")
        rows = {int(item["year"]): item for item in self.plan["hosts"]["autocad"]["exact_years"]}
        self.assertEqual(rows[2014]["runtimes"], ["net40"])
        self.assertEqual(rows[2014]["build_lane"], "local_autodesk_2014_sdk_compile_required")
        self.assertEqual(rows[2014]["api_build_status"], "NOT_RUN_EXACT_19_1_REFERENCE_ASSEMBLIES_REQUIRED")
        self.assertIn("19.1", rows[2014]["blocker"])
        self.assertEqual(self.plan["hosts"]["autocad"]["requested_year_range"], "2014-2027")
        self.assertEqual(self.compat["hosts"]["autocad"]["runtime"]["2014"]["sdk_release_series"], "R19.1")
        self.assertEqual(rows[2025]["runtimes"], ["net8", "net10"])
        self.assertEqual(rows[2026]["runtimes"], ["net8", "net10"])
        self.assertEqual(rows[2027]["runtimes"], ["net10"])

    def test_revit_2014_through_2027_are_all_individually_tracked(self):
        self._assert_matrix_years("revit")
        rows = {int(item["year"]): item for item in self.plan["hosts"]["revit"]["exact_years"]}
        self.assertEqual(rows[2014]["runtimes"], ["net40"])
        self.assertEqual(rows[2020]["runtimes"], ["net472"])
        self.assertEqual(rows[2025]["runtimes"], ["net8", "net10"])
        self.assertEqual(rows[2026]["runtimes"], ["net8", "net10"])
        self.assertEqual(rows[2027]["runtimes"], ["net10"])

    def test_modern_autodesk_workflow_has_one_job_for_each_year_runtime_pair(self):
        matrix = self.modern_workflow.split("  autodesk-version-sdk-matrix:", 1)[1].split("  windows-dotnet-builds:", 1)[0]
        for host in ("AutoCAD", "Revit"):
            for year in range(2021, 2028):
                marker = f"host: {host}\n            year: \"{year}\""
                self.assertIn(marker, matrix, f"Missing exact modern API build: {host} {year}")
        for host in ("AutoCAD", "Revit"):
            for year in (2025, 2026):
                for runtime in ("net8", "net10"):
                    marker = f"host: {host}\n            year: \"{year}\"\n            runtime: {runtime}"
                    self.assertIn(marker, matrix, f"Missing update/runtime build: {host} {year} {runtime}")

    def test_legacy_workflow_runs_current_branch_and_has_individual_old_year_jobs(self):
        legacy_push = self.legacy_workflow.split("  paths:", 1)[0]
        modern_push = self.modern_workflow.split("  paths:", 1)[0]
        self.assertIn("nextai-phase3-native-reconstruction-operator-20261224", legacy_push)
        # The current native-connector branch must execute both SDK generations,
        # not just the narrow 2027 connector contract workflow.
        self.assertIn("nextai-native-connectors-20261228", legacy_push)
        self.assertIn("nextai-native-connectors-20261228", modern_push)
        matrix = self.legacy_workflow.split("        include:", 1)[1].split("\n\n    steps:", 1)[0]
        for host, start, end in (("AutoCAD", 2015, 2020), ("Revit", 2014, 2020)):
            for year in range(start, end + 1):
                self.assertRegex(matrix, rf"host: {host}\s+year: \"{year}\"")
        self.assertNotIn("AutoCAD 2014", self.legacy_workflow)

    def test_modern_build_passes_are_not_mislabeled_as_native_host_acceptance(self):
        for host in ("autocad", "revit"):
            for item in self.plan["hosts"][host]["exact_years"]:
                self.assertEqual(item["native_desktop_acceptance"], "NOT_ACCEPTED_CREATE_EDIT_UNDO_SAVE_REOPEN_REQUIRED")
        self.assertEqual(self.acceptance["release_policy"]["all_hosts_must_pass_all_steps"], True)
        self.assertEqual(self.acceptance["release_policy"]["host_years_must_be_reported_separately"], True)
        self.assertEqual(self.acceptance["release_policy"]["do_not_mark_unexecuted_hosts_as_pass"], True)

    def test_freecad_release_families_are_explicit_and_26_3_real_gui_workflow_exists(self):
        self.assertEqual(
            self.plan["hosts"]["freecad"]["requested_release_families"],
            ["0.21.x", "1.0.x", "1.1.x", "26.3.x"],
        )
        self.assertEqual(
            self.acceptance["hosts"]["freecad"]["version_targets"],
            "0.21.x, 1.0.x, 1.1.x and 26.3.x are the current probe targets; each exact release must pass independently.",
        )
        self.assertIn("FreeCAD_26.3-Windows-x86_64.7z", self.freecad_workflow)
        freecad_job = self.freecad_workflow.split("  freecad-real-desktop:", 1)[1]
        self.assertIn("needs: windows-desktop", freecad_job)
        self.assertIn("NextAI_RealDesktopVisualSmoke.FCMacro", freecad_job)
        self.assertIn("NextAI-Real-FreeCAD-26.3-Desktop-Capture", freecad_job)

    def test_every_autocad_and_revit_year_has_separate_native_acceptance_cases(self):
        for host in ("autocad", "revit"):
            with self.subTest(host=host):
                cases = self.acceptance["hosts"][host]["version_acceptance_cases"]
                years = {int(item["application_year"]) for item in cases}
                start_year = 2014
                self.assertEqual(years, set(range(start_year, 2028)))
                self.assertEqual(len(cases), 16)
                self.assertTrue(all(item["exact_host_test_required"] for item in cases))
                self.assertTrue(all(item["actual_desktop_status"] == "NOT_RUN" for item in cases))
                self.assertTrue(all("real_host_undo" in item["required_evidence"] or
                                    "native_undo_or_rollback" in item["required_evidence"]
                                    for item in cases))
        acad = self.acceptance["hosts"]["autocad"]["version_acceptance_cases"]
        revit = self.acceptance["hosts"]["revit"]["version_acceptance_cases"]
        autocad_2014 = next(item for item in acad if item["application_year"] == "2014")
        self.assertEqual(autocad_2014["variant"], "local_autodesk_19_1_net40")
        self.assertEqual(autocad_2014["api_compile_status"], "LOCAL_EXACT_19_1_SDK_COMPILE_REQUIRED")
        self.assertEqual(autocad_2014["actual_desktop_status"], "NOT_RUN")
        self.assertIn("2014", self.acceptance["hosts"]["autocad"]["version_targets"])
        self.assertIn('$autoCADYears = @("2014","2015"', self.installer)
        self.assertIn('"2014" { return "net40" }', self.build_script)
        self.assertEqual(
            {item["variant"] for item in acad if item["application_year"] == "2025"},
            {"before_update_1.4_net8", "update_1.4_plus_net10"},
        )
        self.assertEqual(
            {item["variant"] for item in revit if item["application_year"] == "2026"},
            {"before_update_6.5_net8", "update_6.5_plus_net10"},
        )

    def test_freecad_and_bimcraft_each_have_individual_release_acceptance_records(self):
        freecad_cases = self.acceptance["hosts"]["freecad"]["version_acceptance_cases"]
        self.assertEqual(
            {item["release_family"] for item in freecad_cases},
            {"0.21.x", "1.0.x", "1.1.x", "26.3.x"},
        )
        self.assertTrue(all(item["actual_desktop_status"] == "NOT_RUN" for item in freecad_cases))
        bimcraft_cases = self.acceptance["hosts"]["bimcraft"]["version_acceptance_cases"]
        self.assertEqual(len(bimcraft_cases), 1)
        self.assertEqual(bimcraft_cases[0]["release_tag"], "v1.0.0-pre.1")
        self.assertEqual(bimcraft_cases[0]["actual_desktop_status"], "NOT_RUN")
        policy = self.acceptance["version_acceptance_policy"]
        self.assertTrue(policy["update_runtime_variants_are_separate_cases"])
        self.assertTrue(policy["compilation_does_not_equal_desktop_acceptance"])
        self.assertTrue(policy["generic_host_level_pass_forbidden"])

    def test_freecad_visual_capture_imports_the_actual_installed_toolbar_catalogue(self):
        macro = (ROOT / "tests/freecad/NextAI_RealDesktopVisualSmoke.FCMacro").read_text(encoding="utf-8")
        panel = (ROOT / "adapters/freecad/NextAIWorkbench/nextai_panel.py").read_text(encoding="utf-8")
        self.assertIn('workbench_root / "next_ai"', macro)
        self.assertIn("from native_ui_catalog import capture_freecad_ui_catalog", macro)
        self.assertIn('workbench_root / "next_ai"', panel)
        self.assertIn("capture_freecad_ui_catalog(Gui, App)", macro)
        self.assertIn('"catalogue_sha256"', macro)
        self.assertIn("startup_panel_auto_opened_before_manual_fallback", macro)
        self.assertIn("NextAI-FreeCAD-26.3-Visual-Smoke.trace.log", macro)
        self.assertIn("QtCore.QTimer.singleShot(3500, _write_report_and_screenshot)", macro)
        self.assertNotIn("_wait_for_runtime_or_deadline", macro)
        self.assertNotIn("_deadline", macro)
        self.assertIn("runtime_ready", macro)
        # The screenshot must be captured while the model loads; inference
        # readiness is diagnostic data, never a prerequisite for GUI capture.
        self.assertIn("failure screenshot also failed", macro)
        self.assertIn('"result": "FAIL"', macro)

    def test_bimcraft_is_live_version_and_command_catalogue_probed(self):
        policy = self.plan["hosts"]["bimcraft"]
        self.assertEqual(policy["minimum_server_info_version"], "0.12.0")
        self.assertEqual(policy["pinned_upstream_release_tag"], "v1.0.0-pre.1")
        self.assertEqual(policy["native_desktop_acceptance"], "NOT_ACCEPTED_CREATE_EDIT_UNDO_SAVE_REOPEN_REQUIRED")

    def test_coverage_plan_never_claims_a_whole_host_range_is_accepted(self):
        self.assertEqual(self.plan["release_status"], "PROTOTYPE_NO_HOST_YEAR_IS_RELEASE_ACCEPTED")
        self.assertIn("A successful SDK compile is not native desktop acceptance", self.plan["rule"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
