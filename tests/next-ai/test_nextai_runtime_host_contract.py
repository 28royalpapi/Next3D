from __future__ import annotations

from pathlib import Path
import json
import unittest


ROOT = Path(__file__).resolve().parents[2]


class ZeroTouchRuntimeHostContractTests(unittest.TestCase):
    def read(self, relative: str) -> str:
        return (ROOT / relative).read_text(encoding="utf-8")

    def test_runtime_host_is_a_self_contained_windows_background_supervisor(self):
        project = self.read("apps/NextAI.RuntimeHost/NextAI.RuntimeHost.csproj")
        source = self.read("apps/NextAI.RuntimeHost/Program.cs")
        self.assertIn("<OutputType>WinExe</OutputType>", project)
        self.assertIn("<TargetFramework>net10.0-windows</TargetFramework>", project)
        self.assertIn("Local" + chr(92) + "NextAI.RuntimeHost.v1", source)
        self.assertIn("Local" + chr(92) + "NextAI.RuntimeHost.Stop.v1", source)
        self.assertIn("127.0.0.1", source)
        self.assertIn("next3d-nextai", source)
        self.assertIn("Q4_K_M", source)
        self.assertIn("Q8_0", source)
        self.assertIn("SHA256.HashData", source)
        self.assertIn("cloud_fallback", source)
        self.assertIn("api_key_required", source)
        self.assertIn("TimeSpan.FromMinutes(2)", source)
        for process_name in ("acad", "revit", "freecad", "bimcraft", "nextbim"):
            self.assertIn('"' + process_name + '"', source.lower())

    def test_current_dotnet_chat_starts_or_joins_shared_runtime_before_model_call(self):
        control = self.read(
            "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs"
        )
        self.assertIn("await NextAIRuntimeBootstrap.EnsureReadyAsync()", control)
        self.assertLess(
            control.index("await NextAIRuntimeBootstrap.EnsureReadyAsync()"),
            control.index("AgentTurn turn = await AskLocalModelAsync(question)")
        )
        for project in (
            "adapters/autocad/NextAI.AutoCAD/NextAI.AutoCAD.csproj",
            "adapters/revit/NextAI.Revit/NextAI.Revit.csproj",
            "tests/next-ai/NextAI.DesignerContract.csproj",
        ):
            self.assertIn("NextAIRuntimeBootstrap.cs", self.read(project))

    def test_desktop_window_no_longer_owns_or_kills_shared_model_server(self):
        service = self.read("apps/NextAI.Desktop/NextAIRuntimeService.cs")
        self.assertIn("NextAIRuntimeBootstrap.EnsureReadyAsync()", service)
        self.assertIn("public void Dispose() { }", service)
        self.assertNotIn("llama-server.exe", service)
        self.assertNotIn("Process.Kill", service)

    def test_freecad_starts_runtime_automatically_when_panel_opens(self):
        ui = self.read("adapters/nextcad-ai/NextAI/next_ai/ui.py")
        provider = self.read("adapters/nextcad-ai/NextAI/next_ai/provider.py")
        self.assertIn("self.check_local_model()", ui)
        self.assertIn("def _ensure_runtime_host", provider)
        self.assertIn("_ensure_runtime_host()", provider)
        self.assertIn("NextAI.RuntimeHost.exe", provider)
        self.assertIn("remote fallback", provider.lower())

    def test_windows_installer_runs_connectors_automatically_and_cleans_up_the_runtime(self):
        installer = self.read("packaging/windows/nextai-setup.iss")
        self.assertIn("NextAI.RuntimeHost.exe", installer)
        self.assertIn("Install-NextAI-Connectors.ps1", installer)
        self.assertIn("RaiseException(", installer)
        self.assertNotIn("[Registry]", installer)
        self.assertNotIn("[Run]", installer)
        self.assertNotIn("[Tasks]", installer)
        self.assertNotIn("Tasks: hostintegration", installer)
        self.assertIn("[UninstallRun]", installer)
        self.assertIn("--stop", installer)
        self.assertIn("NextAI Runtime Host", installer)
        self.assertIn("Open your CAD/BIM application", installer)
        connector_installer = self.read("scripts/Install-NextAI-Connectors.ps1")
        self.assertIn("NextAI.RuntimeHost.exe", connector_installer)
        self.assertIn("NextAI Runtime Host", connector_installer)
        self.assertIn("HKCU:" + chr(92) + "Software" + chr(92) + "Microsoft" + chr(92) + "Windows" + chr(92) + "CurrentVersion" + chr(92) + "Run", connector_installer)

    def test_windows_package_publishes_the_runtime_host_before_inno_setup(self):
        workflow = self.read(".github/workflows/nextai-windows-standalone.yml")
        self.assertIn("apps/NextAI.RuntimeHost/NextAI.RuntimeHost.csproj", workflow)
        self.assertIn("NextAI.RuntimeHost.exe", workflow)
        self.assertIn("PublishSingleFile=true", workflow)
        self.assertIn("test_nextai_runtime_host_contract.py", workflow)

    def test_connector_installer_writes_diagnostics_for_real_desktop_acceptance(self):
        installer = self.read("scripts/Install-NextAI-Connectors.ps1")
        self.assertIn("NextAI/Logs", installer)
        self.assertIn("connector-install.log", installer)
        self.assertIn("Start-Transcript", installer)
        self.assertIn("Stop-Transcript", installer)
        self.assertIn("function Get-NextAIFreeCADCommandPaths", installer)
        self.assertIn("function Get-NextAIFreeCADConfig", installer)
        self.assertIn("FreeCADCmd.exe", installer)
        self.assertIn("App.getUserAppDataDir()", installer)
        self.assertIn("App.getUserConfigDir()", installer)
        self.assertIn('Join-Path $installation.user_app_data_dir "Mod"', installer)
        self.assertIn('Join-Path $installation.user_config_dir "user.cfg"', installer)
        self.assertIn('freecad-installations.json', installer)
        self.assertIn("NEXTAI_FREECAD_VERSIONED_CONFIG=", installer)
        self.assertIn("BackgroundAutoloadModules", installer)
        self.assertIn('$parameterRoot = Get-OrCreateFreeCADGroup $xml $xml.DocumentElement "Root"', installer)
        self.assertIn('$baseApp = Get-OrCreateFreeCADGroup $xml $parameterRoot "BaseApp"', installer)
        self.assertIn("/FCParameters/FCParamGroup[@Name='Root']/FCParamGroup[@Name='BaseApp']", installer)
        self.assertIn("NEXTAI_FREECAD_BACKGROUND_AUTOLOAD=PASS", installer)
        self.assertIn("Migrate older NextAI installations", installer)
        self.assertNotIn('$freecadMod = Join-Path $env:APPDATA "FreeCAD/Mod"', installer)
        # Create each destination before copying to avoid Copy-Item flattening
        # into a leaf when the target directory does not yet exist.
        self.assertIn('New-Item -ItemType Directory -Force -Path $to | Out-Null', installer)
        self.assertIn('Copy-Item -Path (Join-Path $from "*") -Destination $to -Recurse -Force', installer)
        # Stop the transcript before appending trap details to its locked file.
        trap_body = installer.split("trap {", 1)[1].split("exit 1", 1)[0]
        self.assertLess(
            trap_body.index("try { Stop-Transcript"),
            trap_body.index("try { Add-Content"),
        )

    def test_customer_installer_enables_bimcraft_project_bridge_without_manual_settings(self):
        installer = self.read("scripts/Install-NextAI-Connectors.ps1")
        self.assertIn("function Resolve-NextAIBIMCraftCli", installer)
        self.assertIn("function Enable-NextAIBIMCraftBridge", installer)
        self.assertIn('$verified.agents.listen', installer)
        self.assertIn('agents.port', installer)
        self.assertIn('agents.edit', installer)
        self.assertIn('BIMCRAFT_FAVORITES', installer)
        self.assertIn('BIMCRAFT_CLI', installer)
        self.assertIn('CONFIGURED_FOR_NEXT_START', installer)
        self.assertIn('NOT_CONFIGURED_NO_UNAMBIGUOUS_CLI', installer)
        self.assertIn('settingsPath.before-nextai', installer)
        self.assertIn('settingsPath.nextai.tmp', installer)
        self.assertIn('System.Text.UTF8Encoding -ArgumentList $false', installer)
        self.assertIn('[System.IO.File]::WriteAllText($temporary, $jsonText, $utf8NoBom)', installer)
        self.assertIn('More than one BIMCraft CLI is installed', installer)
        # The installer must report this as bridge setup, not falsely claim
        # that it has installed the patched native Assistant palette.
        self.assertNotIn('built-in Assistant in the patched host', installer)

    def test_customer_installer_prefers_prebuilt_exact_version_autodesk_addins(self):
        installer = self.read("scripts/Install-NextAI-Connectors.ps1")
        self.assertIn("Install-NextAIPrebuiltAutoCAD", installer)
        self.assertIn("Install-NextAIPrebuiltRevit", installer)
        self.assertIn('connectors/Autodesk/AutoCAD/$year/$runtime/NextAI.bundle', installer)
        self.assertIn('connectors/Autodesk/Revit/$year/$runtime/Addins', installer)
        self.assertIn('NEXTAI_AUTOCAD_PREBUILT_INSTALLED=', installer)
        self.assertIn('NEXTAI_REVIT_PREBUILT_INSTALLED=', installer)
        self.assertIn('$missingAutoCADYears', installer)
        self.assertIn('$missingRevitYears', installer)
        fallback = installer.split('if ($missingAutoCADYears.Count -gt 0 -or $missingRevitYears.Count -gt 0)', 1)[1]
        self.assertIn('Ensure-NextAIBuildTools', fallback)
        self.assertIn('A missing prebuilt AutoCAD/Revit connector could not be built', fallback)

    def test_release_installer_builds_and_bundles_separate_autodesk_year_runtime_packages(self):
        workflow = self.read(".github/workflows/nextai-windows-standalone.yml")
        self.assertIn("autodesk-versioned-packages:", workflow)
        self.assertIn("needs: autodesk-versioned-packages", workflow)
        self.assertIn("pattern: nextai-autodesk-*", workflow)
        self.assertIn("merge-multiple: true", workflow)
        self.assertIn("package_nextai_autodesk_addins.py", workflow)
        self.assertIn("NextAI.AutoCAD.Legacy.dll", workflow)
        self.assertIn("NextAI.Revit.Legacy.dll", workflow)
        for host, year, runtime in (
            ("AutoCAD", "2015", "net45"),
            ("AutoCAD", "2024", "net48"),
            ("AutoCAD", "2025", "net8"),
            ("AutoCAD", "2025", "net10"),
            ("AutoCAD", "2026", "net8"),
            ("AutoCAD", "2026", "net10"),
            ("AutoCAD", "2027", "net10"),
            ("Revit", "2014", "net40"),
            ("Revit", "2020", "net472"),
            ("Revit", "2025", "net8"),
            ("Revit", "2025", "net10"),
            ("Revit", "2026", "net8"),
            ("Revit", "2026", "net10"),
            ("Revit", "2027", "net10"),
        ):
            entry = f"host: {host}\n            year: \"{year}\"\n            runtime: {runtime}"
            self.assertIn(entry, workflow, entry)

    def test_autodesk_2025_and_2026_runtime_is_detected_without_customer_choice(self):
        builder = self.read("scripts/build-nextai-windows-addins.ps1")
        self.assertIn("Get-InstalledProductVersion", builder)
        for host in ("AutoCAD", "Revit"):
            for year in ("2025", "2026"):
                self.assertIn(host + year + "Runtime", builder)
        self.assertIn("Detected AutoCAD 2025 build", builder)
        self.assertIn("Detected AutoCAD 2026 build", builder)
        self.assertIn("Detected Revit 2025 build", builder)
        self.assertIn("Detected Revit 2026 build", builder)
        self.assertIn("Could not determine the AutoCAD 2025 update", builder)
        self.assertIn("Could not determine the Revit 2026 update", builder)

    def test_drawing_scope_remains_four_hosts_for_building_and_two_for_machining(self):
        budget = json.loads(
            self.read("training/nextai/operator_phase3/phase3_training_budget.v1.json")
        )
        stage = next(
            item for item in budget["stages"]
            if item["name"] == "dimensioned_mechanical_parts_and_assemblies"
        )
        self.assertEqual(budget["optimizer_steps"]["planned_additional_steps"], 6000)
        self.assertEqual((stage["start"], stage["end"]), (4001, 5000))
        self.assertEqual(stage["host_steps"], {
            "autocad": 500, "revit": 0, "freecad": 500, "bimcraft": 0
        })
        self.assertEqual(
            budget["data_collection"]["mechanical_reference_reconstruction_hosts"],
            ["autocad", "freecad"]
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
