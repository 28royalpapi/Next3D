import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


class AutoCADNativeUndoAcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = (ROOT / "adapters/autocad/NextAI.AutoCAD/NextAINativeUndoAcceptanceCommands.cs").read_text()
        cls.registration = (ROOT / "adapters/autocad/NextAI.AutoCAD/NextAINativeUndoAcceptanceRegistration.cs").read_text()

    def test_three_explicit_native_acceptance_commands_exist(self):
        for command in ("NEXTAIEDITUNDO", "NEXTAIVERIFYUNDO", "NEXTAIVERIFYREOPEN"):
            with self.subTest(command=command):
                self.assertIn(f'CommandMethod("{command}"', self.source)

    def test_edit_is_confined_to_the_isolated_acceptance_drawing(self):
        self.assertIn("nextai-autocad-native-acceptance.dwg", self.source)
        self.assertIn("Safety stop", self.source)
        self.assertIn("Path.GetFullPath(doc.Name)", self.source)

    def test_real_geometry_edit_and_native_save_are_checked(self):
        self.assertIn("entity.TransformBy(Matrix3d.Displacement", self.source)
        self.assertIn('doc.Editor.Command("_.QSAVE")', self.source)
        self.assertIn("ExtentsSnapshot.Equal(current, _baseline)", self.source)

    def test_autocad_receipt_uses_documented_snake_case_json_fields(self):
        for field in (
            "status", "host", "host_version", "drawing_path", "entity_handle",
            "entity_type", "baseline", "edited", "edit_status", "undo_status",
            "save_status", "close_reopen_status", "completed_utc",
            "min_x", "min_y", "min_z", "max_x", "max_y", "max_z"
        ):
            with self.subTest(field=field):
                self.assertIn(f'JsonPropertyName("{field}")', self.source)

    def test_close_reopen_uses_persisted_handle_and_geometry_baseline(self):
        self.assertIn("Database.GetObjectId", self.source)
        self.assertIn("receipt.EntityHandle", self.source)
        self.assertIn("receipt.ReopenedExtents = reopened", self.source)
        self.assertIn('receipt.Status != "UNDO_AND_SAVE_PASS_CLOSE_REOPEN_PENDING"', self.source)
        self.assertIn('receipt.UndoStatus != "PASS" || receipt.SaveStatus != "PASS"', self.source)

    def test_command_class_is_registered(self):
        self.assertIn("CommandClass(typeof(NextAI.AutoCAD.NextAINativeUndoAcceptanceCommands))", self.registration)


class RevitNativeUndoAcceptanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = (ROOT / "adapters/revit/NextAI.Revit/NextAIRevitEditUndoAcceptanceCommand.cs").read_text()
        cls.application = (ROOT / "adapters/revit/NextAI.Revit/NextAIApplication.cs").read_text()

    def test_uses_revit_native_undo_command(self):
        self.assertIn("PostableCommand.Undo", self.source)
        self.assertIn("uiapp.PostCommand(undo)", self.source)
        self.assertIn("uiapp.CanPostCommand(undo)", self.source)

    def test_real_wall_edit_is_measured_and_reverted(self):
        self.assertIn('new(doc, "NextAI native wall edit', self.source)
        self.assertIn("((LocationCurve)editable.Location).Curve = translated", self.source)
        self.assertIn("Near(currentStart, _originalStart!)", self.source)
        self.assertIn("Near(currentEnd, _originalEnd!)", self.source)

    def test_revit_uses_an_isolated_fixture_wall_and_exact_acceptance_path(self):
        acceptance = (ROOT / "adapters/revit/NextAI.Revit/NextAINativeAcceptanceCommand.cs").read_text()
        self.assertIn("NextAI native edit undo acceptance fixture", acceptance)
        self.assertIn("NextAI: create isolated Undo acceptance wall", acceptance)
        self.assertIn("undo_fixture_wall_unique_id", acceptance)
        self.assertIn("Path.GetFullPath(doc.PathName)", self.source)
        self.assertIn("NextAI native edit undo acceptance fixture", self.source)

    def test_save_close_reopen_and_persistence_are_explicit(self):
        self.assertIn("doc.Save()", self.source)
        self.assertIn('["close_reopen_status"] = "PENDING_USER_CLOSE_REOPEN"', self.source)
        self.assertNotIn("uiapp.OpenAndActivateDocument(path)", self.source)

        verify_source = self.source.split("public sealed class NextAIRevitVerifyReopenAcceptanceCommand", 1)[1]
        self.assertIn("nextai-revit-native-acceptance.rvt", verify_source)
        self.assertIn("doc.GetElement(uniqueId)", verify_source)
        self.assertIn('["close_reopen_status"] = "PASS"', verify_source)

    def test_only_runs_against_the_isolated_acceptance_project(self):
        self.assertIn("nextai-revit-native-acceptance.rvt", self.source)

    def test_revit_ribbon_exposes_the_edit_undo_check(self):
        self.assertIn('"NextAIEditUndoAcceptance"', self.application)
        self.assertIn('"Edit + Undo"', self.application)
        self.assertIn("NextAIRevitEditUndoAcceptanceCommand", self.application)
        self.assertIn('"NextAIVerifyReopenAcceptance"', self.application)
        self.assertIn('"Verify Reopen"', self.application)
        self.assertIn("NextAIRevitVerifyReopenAcceptanceCommand", self.application)




class AutodeskAcceptancePackageInstallerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.installer = (ROOT / "scripts/Install-NextAI-Autodesk-Acceptance.ps1").read_text()
        cls.workflow = (ROOT / ".github/workflows/nextai-operator-toolbar-validation.yml").read_text()

    def test_supports_year_specific_runtime_variants(self):
        for expected in (
            '"2021" = @("net48")',
            '"2024" = @("net48")',
            '"2025" = @("net8", "net10")',
            '"2026" = @("net8", "net10")',
            '"2027" = @("net10")',
        ):
            with self.subTest(expected=expected):
                self.assertIn(expected, self.installer)

    def test_installs_autocad_appbundle_to_user_applicationplugins(self):
        self.assertIn("Autodesk/ApplicationPlugins", self.installer)
        self.assertIn("PackageContents.xml", self.installer)
        self.assertIn("NextAI-$Year-$Runtime.bundle", self.installer)

    def test_installs_revit_addin_and_rewrites_assembly_to_local_path(self):
        self.assertIn("Autodesk/Revit/Addins/$Year", self.installer)
        self.assertIn('Revit/$Year/$Runtime/Addins', self.installer)
        self.assertIn("NextAI-$Runtime.addin", self.installer)
        self.assertIn('SelectSingleNode("/RevitAddIns/AddIn/Assembly")', self.installer)
        self.assertIn("[System.IO.Path]::GetFullPath($installedAssembly)", self.installer)

    def test_revit_kit_inventory_uses_packager_addins_subfolder(self):
        self.assertIn('Join-Path $root "$hostName/$year/$runtime/Addins"', self.workflow)
        self.assertIn('Join-Path $addinRoot "NextAI-$runtime.addin"', self.workflow)
        self.assertIn('Join-Path $addinRoot "NextAI-$runtime/NextAI.Revit.dll"', self.workflow)

    def test_runtime_switch_replaces_only_nextai_variant_for_same_year(self):
        self.assertIn('Get-ChildItem -LiteralPath $targetRoot -Directory -Filter "NextAI-$Year-*.bundle"', self.installer)
        self.assertIn('$otherRuntimes = @("net48", "net8", "net10")', self.installer)
        self.assertIn('$stalePayload = Join-Path $targetRoot "NextAI-$otherRuntime"', self.installer)
        self.assertIn('Join-Path $appData "Autodesk/Revit/Addins/$Year"', self.installer)


class AutodeskScreenshotEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.helper = (ROOT / "scripts/Capture-NextAI-Autodesk-Acceptance-Screen.ps1").read_text()
        cls.workflow = (ROOT / ".github/workflows/nextai-operator-toolbar-validation.yml").read_text()

    def test_capture_helper_records_all_four_acceptance_stages(self):
        for stage in ("addin-loaded", "native-execution", "undo-restored", "reopened"):
            with self.subTest(stage=stage):
                self.assertIn(f'"{stage}"', self.helper)

    def test_capture_helper_hashes_full_desktop_png_and_writes_manifest(self):
        self.assertIn("[System.Windows.Forms.SystemInformation]::VirtualScreen", self.helper)
        self.assertIn("CopyFromScreen", self.helper)
        self.assertIn("Get-FileHash", self.helper)
        self.assertIn("screenshot-evidence.v1.json", self.helper)
        self.assertIn("VirtualScreen", self.helper)

    def test_tester_kit_bundles_and_power_shell_parses_capture_helper(self):
        self.assertIn('"scripts/Capture-NextAI-Autodesk-Acceptance-Screen.ps1"', self.workflow)
        self.assertIn('Copy-Item "scripts/Capture-NextAI-Autodesk-Acceptance-Screen.ps1" $root -Force', self.workflow)
        self.assertIn('$captureHelper = Join-Path $root "Capture-NextAI-Autodesk-Acceptance-Screen.ps1"', self.workflow)
        self.assertIn("Parser]::ParseFile", self.workflow)

if __name__ == "__main__":
    unittest.main()
