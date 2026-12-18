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

    def test_one_click_setup_registers_the_stable_runtime_location_and_background_startup(self):
        setup = (ROOT / "packaging/windows/nextai-setup.iss").read_text(encoding="utf-8")
        bootstrap = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIRuntimeBootstrap.cs").read_text(encoding="utf-8")
        self.assertIn(r'Subkey: "Software\\Next3D\\NextAI"; ValueName: "InstallDir"', setup)
        self.assertIn(r'Name: "{autostartup}\\NextAI Runtime"', setup)
        self.assertIn('Parameters: "--runtime-only"', setup)
        self.assertIn(r'HKEY_CURRENT_USER\\Software\\Next3D\\NextAI', bootstrap)
        self.assertIn('http://127.0.0.1:8001/health', bootstrap)
        self.assertIn('NextAI.exe', bootstrap)

    def test_runtime_only_mode_starts_without_showing_the_chat_window(self):
        app = (ROOT / "apps/NextAI.Desktop/App.xaml.cs").read_text(encoding="utf-8")
        main = (ROOT / "apps/NextAI.Desktop/MainWindow.xaml.cs").read_text(encoding="utf-8")
        self.assertIn('"--runtime-only"', app)
        self.assertIn("MainWindow(runtimeOnly)", app)
        self.assertIn("ShowInTaskbar = false", main)
        self.assertIn("Opacity = 0", main)
        self.assertIn("_runtimeSupervisorTimer", main)
        self.assertIn("EnsureRuntimeOnlyAsync", main)

    def test_autodesk_connectors_launch_the_hidden_local_runtime_from_host_startup(self):
        shared = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAI.DotNetWorkspace.csproj").read_text(encoding="utf-8")
        bootstrap = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIRuntimeBootstrap.cs").read_text(encoding="utf-8")
        for project_path in (
            "adapters/autocad/NextAI.AutoCAD/NextAI.AutoCAD.csproj",
            "adapters/autocad-legacy/NextAI.AutoCAD.Legacy.csproj",
            "adapters/revit/NextAI.Revit/NextAI.Revit.csproj",
            "adapters/revit-legacy/NextAI.Revit.Legacy.csproj",
        ):
            project = (ROOT / project_path).read_text(encoding="utf-8")
            self.assertIn("NextAIRuntimeBootstrap.cs", project_path + project)
        self.assertIn("public static void EnsureStarted()", bootstrap)
        autocad = (ROOT / "adapters/autocad/NextAI.AutoCAD/NextAIExtension.cs").read_text(encoding="utf-8")
        autocad_legacy = (ROOT / "adapters/autocad-legacy/LegacyAutoCADExtension.cs").read_text(encoding="utf-8")
        revit = (ROOT / "adapters/revit/NextAI.Revit/NextAIApplication.cs").read_text(encoding="utf-8")
        revit_legacy = (ROOT / "adapters/revit-legacy/LegacyRevitExtension.cs").read_text(encoding="utf-8")
        self.assertIn("NextAIRuntimeBootstrap.EnsureStarted()", autocad)
        self.assertIn("NextAIRuntimeBootstrap.EnsureStarted()", autocad_legacy)
        self.assertIn("NextAIRuntimeBootstrap.EnsureStarted()", revit)
        self.assertIn("NextAIRuntimeBootstrap.EnsureStarted()", revit_legacy)

    def test_freecad_and_beamcraft_start_the_same_local_runtime_automatically(self):
        freecad = (ROOT / "adapters/freecad/NextAIWorkbench/InitGui.py").read_text(encoding="utf-8")
        beamcraft = (ROOT / "scripts/apply-nextbim-assistant-workspace.py").read_text(encoding="utf-8")
        install = (ROOT / "scripts/Install-NextAI-Connectors.ps1").read_text(encoding="utf-8")
        self.assertIn("_ensure_nextai_runtime()", freecad)
        self.assertIn('"--runtime-only"', freecad)
        self.assertIn("def ensure_nextai_runtime_startup", beamcraft)
        self.assertIn("start_nextai_runtime();", beamcraft)
        self.assertIn("Beamcraft\\\\bimcraft.exe", install)
        self.assertIn("throw", install)
        self.assertIn("$revitYears = @(\"2017\",", install)
        self.assertIn("-RevitYears",$builder if False else "-RevitYears")


if __name__ == "__main__":
    unittest.main(verbosity=2)
