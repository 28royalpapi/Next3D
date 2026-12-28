from __future__ import annotations

from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]


class NextAIWindowsSetupTests(unittest.TestCase):
    def test_setup_is_per_user_and_has_one_simple_start_menu_entry(self):
        script = (ROOT / "packaging/windows/nextai-setup.iss").read_text(encoding="utf-8")
        self.assertIn("PrivilegesRequired=lowest", script)
        self.assertIn(r"DefaultDirName={localappdata}\Programs\NextAI", script)
        self.assertIn(r'Name: "{autoprograms}\NextAI"; Filename: "{app}\NextAI.exe"', script)
        self.assertNotIn("{autodesktop}", script)
        self.assertNotIn("[Tasks]", script)

    def test_native_host_connectors_are_installed_automatically_without_customer_choice(self):
        script = (ROOT / "packaging/windows/nextai-setup.iss").read_text(encoding="utf-8")
        self.assertIn("Install-NextAI-Connectors.ps1", script)
        self.assertIn("CurStepChanged(CurStep: TSetupStep)", script)
        self.assertIn("ewWaitUntilTerminated", script)
        self.assertIn("NEXTAI_ZERO_TOUCH_HOST_INTEGRATION=PASS", script)
        self.assertNotIn("hostintegration", script)
        self.assertNotIn("WizardIsTaskSelected", script)
        self.assertNotIn("Install connectors", script)
        self.assertNotIn("without changing any CAD/BIM application", script)

    def test_connector_failures_do_not_get_reported_as_a_successful_install(self):
        script = (ROOT / "packaging/windows/nextai-setup.iss").read_text(encoding="utf-8")
        self.assertIn("if not FileExists(ScriptPath) then", script)
        self.assertIn("if not Exec(PowerShellPath,", script)
        self.assertIn("if ResultCode <> 0 then", script)
        self.assertIn("RaiseException(", script)
        self.assertIn(r"%LOCALAPPDATA%\NextAI\Logs\connector-install.log", script)
        self.assertNotIn("ShowNextAISetupMessage", script)

    def test_runtime_supervisor_is_started_once_by_the_connector_installer(self):
        script = (ROOT / "packaging/windows/nextai-setup.iss").read_text(encoding="utf-8")
        self.assertNotIn("[Registry]", script)
        self.assertNotIn("[Run]", script)
        connectors = (ROOT / "scripts/Install-NextAI-Connectors.ps1").read_text(encoding="utf-8")
        self.assertIn('New-ItemProperty -Path $runKey -Name "NextAI Runtime Host"', connectors)
        self.assertIn('Start-Process -FilePath $runtimeHost -ArgumentList "--background"', connectors)

    def test_connector_installer_detects_registered_custom_autodesk_paths_and_never_guesses_multiple_copies(self):
        installer = (ROOT / "scripts/Install-NextAI-Connectors.ps1").read_text(encoding="utf-8")
        builder = (ROOT / "scripts/build-nextai-windows-addins.ps1").read_text(encoding="utf-8")
        for value in (
            "Get-NextAIRegisteredAutodeskPaths",
            "HKLM:/SOFTWARE/Microsoft/Windows/CurrentVersion/Uninstall",
            "InstallLocation",
            "Test-NextAIHostInstallDirectory",
            "AutoCADInstallOverrides",
            "RevitInstallOverrides",
            "multiple registered install locations",
        ):
            with self.subTest(value=value):
                self.assertIn(value, installer)
        self.assertIn("Resolve-AutodeskInstallDirectory", builder)
        self.assertIn("Multiple $hostName $year install-directory overrides", builder)
        self.assertIn("The detected $hostName $year install directory no longer exists", builder)
        self.assertIn("Get-InstalledProductVersion", builder)
        self.assertIn('$autoCADYears = @("2014","2015","2016","2017","2018","2019","2020","2021","2022","2023","2024","2025","2026","2027")', installer)
        self.assertIn('$revitYears = @("2014","2015","2016","2017","2018","2019","2020","2021","2022","2023","2024","2025","2026","2027")', installer)
        self.assertNotIn('$autodeskYears =', installer)

    def test_autodesk_bundle_verifier_reads_revit_matrix_hash_keys(self):
        workflow = (ROOT / ".github/workflows/nextai-windows-standalone.yml").read_text(encoding="utf-8")
        self.assertIn("$year = $target.year", workflow)
        self.assertIn("$runtime = $target.runtime", workflow)
        self.assertNotIn("$year, $runtime = $target", workflow)

    def test_windows_workflow_builds_and_uploads_one_click_installer(self):
        workflow = (ROOT / ".github/workflows/nextai-windows-standalone.yml").read_text(encoding="utf-8")
        self.assertIn("packaging/windows/nextai-setup.iss", workflow)
        self.assertIn("choco install innosetup", workflow)
        self.assertIn("NEXTAI_INNO_SETUP_COMPILER", workflow)
        self.assertIn("NextAI-Setup-Windows.exe", workflow)
        self.assertIn('Resolve-Path "dist/NextAI-Windows"', workflow)
        self.assertIn('Resolve-Path "dist"', workflow)
        self.assertIn("name: NextAI-Setup-Windows", workflow)


if __name__ == "__main__":
    unittest.main(verbosity=2)
