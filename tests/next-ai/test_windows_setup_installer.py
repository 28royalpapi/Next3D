from __future__ import annotations

from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]


class NextAIWindowsSetupTests(unittest.TestCase):
    def test_setup_wizard_installs_per_user_and_creates_shortcuts(self):
        script = (ROOT / "packaging/windows/nextai-setup.iss").read_text(encoding="utf-8")
        self.assertIn("PrivilegesRequired=lowest", script)
        self.assertIn(r"DefaultDirName={localappdata}\Programs\NextAI", script)
        self.assertIn(r'Name: "{autoprograms}\NextAI"; Filename: "{app}\NextAI.exe"', script)
        self.assertIn(r'Name: "{autodesktop}\NextAI"; Filename: "{app}\NextAI.exe"', script)
        self.assertIn(r'Filename: "{app}\NextAI.exe"', script)

    def test_setup_wizard_runs_native_connector_provisioning_and_reports_failure(self):
        script = (ROOT / "packaging/windows/nextai-setup.iss").read_text(encoding="utf-8")
        self.assertIn("Install-NextAI-Connectors.ps1", script)
        self.assertIn('Name: "hostintegration"', script)
        self.assertIn("WizardIsTaskSelected('hostintegration')", script)
        self.assertIn("without changing any CAD/BIM application", script)
        self.assertIn("OutputDir={#OutputDir}", script)
        self.assertIn("Compression=lzma2/fast", script)
        self.assertIn("CurStepChanged(CurStep: TSetupStep)", script)
        self.assertIn("ewWaitUntilTerminated", script)
        self.assertIn("select Install connectors", script)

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
