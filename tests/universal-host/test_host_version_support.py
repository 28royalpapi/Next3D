from __future__ import annotations

import sys
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "adapters" / "universal-host"))
from host_version_support import HostVersionError, resolve_autocad, resolve_bimcraft, resolve_freecad, resolve_revit

sys.path.insert(0, str(ROOT / "adapters" / "bimcraft"))
from mcp_client import BIMCraftMCPClient, BIMCraftMCPError, _command_ids, build_atomic_command_script


class AutoCADVersionTests(unittest.TestCase):
    def test_2021_to_2024_framework_family(self):
        for year in (2021, 2022, 2023, 2024):
            self.assertEqual(resolve_autocad(str(year)).runtime, "net48")

    def test_2015_to_2020_targets_are_known_but_current_adapter_is_incompatible(self):
        expected = {2015: "net45", 2016: "net45",
                    2017: "net46", 2018: "net46", 2019: "net47", 2020: "net47"}
        for year, runtime in expected.items():
            with self.subTest(year=year):
                result = resolve_autocad(str(year))
                self.assertEqual(result.runtime, runtime)
                self.assertFalse(result.compatible)
                self.assertEqual(result.support_tier, "legacy_adapter_required")

    def test_2025_update_boundary_and_2027_runtime(self):
        self.assertTrue(resolve_autocad("2025").requires_runtime_selection)
        self.assertEqual(resolve_autocad("2025", "1.3").runtime, "net8")
        self.assertEqual(resolve_autocad("2025", "1.4").runtime, "net10")
        self.assertEqual(resolve_autocad("2025.1.3").runtime, "net8")
        self.assertEqual(resolve_autocad("2025.1.4").runtime, "net10")
        self.assertEqual(resolve_autocad("2027").runtime, "net10")

    def test_2026_update_runtime_boundary(self):
        self.assertTrue(resolve_autocad("2026").requires_runtime_selection)
        self.assertEqual(resolve_autocad("2026", "1.1").runtime, "net8")
        self.assertEqual(resolve_autocad("2026", "1.2").runtime, "net10")

    def test_pre_2015_is_outside_the_nextai_release_target(self):
        for version in ("2014", "2013"):
            with self.subTest(version=version):
                with self.assertRaises(HostVersionError):
                    resolve_autocad(version)


class AutoCADProjectRuntimeTests(unittest.TestCase):
    def test_autoCAD_2025_requires_explicit_net8_or_net10_selection(self):
        project = (ROOT / "adapters/autocad/NextAI.AutoCAD/NextAI.AutoCAD.csproj").read_text(encoding="utf-8")
        build = (ROOT / "scripts/build-nextai-windows-addins.ps1").read_text(encoding="utf-8")
        packager = (ROOT / "scripts/package_nextai_autodesk_addins.py").read_text(encoding="utf-8")
        self.assertIn("AutoCADYear)' == '2025' and '$(AutoCADRuntime)' == 'net10'", project)
        self.assertIn("AutoCAD2025Runtime", build)
        self.assertIn("Get-InstalledProductVersion", build)
        self.assertIn("$build -ge 189", build)
        self.assertIn("$build -ge 179", build)
        self.assertIn('"net10" } else { "net8" }', build)
        self.assertIn("Get-AutoCADRuntime $year $installDir", build)
        autocad_matrix = packager.split("REVIT_RUNTIMES", 1)[0]
        self.assertIn('"2025": {"net8", "net10"}', autocad_matrix)


class RevitVersionTests(unittest.TestCase):
    def test_2021_to_2024_framework_family(self):
        for year in range(2021, 2025):
            self.assertEqual(resolve_revit(str(year)).runtime, "net48")

    def test_update_boundaries(self):
        self.assertEqual(resolve_revit("2025", "5.4").runtime, "net8")
        self.assertEqual(resolve_revit("2025", "5.5").runtime, "net10")
        self.assertEqual(resolve_revit("2026", "6.4").runtime, "net8")
        self.assertEqual(resolve_revit("2026", "6.5").runtime, "net10")
        self.assertEqual(resolve_revit("2027").runtime, "net10")

    def test_ambiguous_2025_2026_requires_update_level(self):
        self.assertTrue(resolve_revit("2025").requires_runtime_selection)
        self.assertTrue(resolve_revit("2026").requires_runtime_selection)

    def test_2014_to_2020_targets_are_known_but_legacy_adapter_required(self):
        expected = {
            2014: "net40",
            2015: "net45",
            2016: "net452",
            2017: "net452",
            2018: "net452",
            2019: "net47",
            2020: "net472",
        }
        for year, runtime in expected.items():
            with self.subTest(year=year):
                result = resolve_revit(str(year))
                self.assertEqual(result.runtime, runtime)
                self.assertFalse(result.compatible)
                self.assertEqual(result.support_tier, "legacy_adapter_required")

    def test_revit_before_2014_requires_a_separate_legacy_adapter(self):
        with self.assertRaises(HostVersionError):
            resolve_revit("2013")


class FreeCADVersionTests(unittest.TestCase):
    def test_supported_release_families(self):
        for release in ("0.21.2", "1.0.0", "1.1.4", "26.3"):
            self.assertEqual(resolve_freecad(release, "3.11.8").runtime, "embedded-python")

    def test_old_python_and_release_rejected(self):
        with self.assertRaises(HostVersionError):
            resolve_freecad("0.21.2", "3.8.10")
        with self.assertRaises(HostVersionError):
            resolve_freecad("0.20.2", "3.8.10")
        with self.assertRaises(HostVersionError):
            resolve_freecad("27.0", "3.12.0")

    def test_standalone_workbench_resolves_the_shared_host_core_and_python_version(self):
        source = (ROOT / "adapters/freecad/NextAIWorkbench/adapter.py").read_text(encoding="utf-8")
        self.assertIn('HERE.parents[1] / "universal-host"', source)
        self.assertIn("resolve_freecad(version, embedded_python)", source)
        panel = (ROOT / "adapters/freecad/NextAIWorkbench/nextai_panel.py").read_text(encoding="utf-8")
        self.assertIn("sys.version_info < (3, 10)", panel)



class BIMCraftVersionAndMCPTests(unittest.TestCase):
    def test_current_release_and_protocol(self):
        result = resolve_bimcraft("0.12.0", "2025-06-18",
            ["desktop_context", "inspect_model", "list_commands", "query_elements", "script"])
        self.assertTrue(result.compatible)

    def test_protocol_and_required_tools_are_checked(self):
        tools = ["inspect_model", "list_commands", "query_elements", "script"]
        with self.assertRaises(HostVersionError):
            resolve_bimcraft("0.12.0", "2030-01-01", tools)
        with self.assertRaises(HostVersionError):
            resolve_bimcraft("0.12.0", "2025-06-18", ["inspect_model"])

    def test_older_cargo_server_version_is_rejected(self):
        with self.assertRaises(HostVersionError):
            resolve_bimcraft("0.11.9", "2025-06-18",
                ["inspect_model", "list_commands", "query_elements", "script"])

    def test_direct_mutation_is_blocked_even_when_approved_flag_is_true(self):
        client = BIMCraftMCPClient(executable="bimcraft-cli")
        client._tools = {"execute": {"name": "execute"}}
        with self.assertRaises(BIMCraftMCPError):
            client.call_tool("execute", {"command": "wall", "params": {}}, approved=True)

    def test_atomic_batch_accepts_only_live_discovered_ids(self):
        ids = _command_ids({"commands": [{"id": "wall", "label": "Wall", "params": {"points": "array"}}]})
        self.assertEqual(ids, {"wall"})
        self.assertEqual(
            build_atomic_command_script([{"command": "wall", "params": {"points": [[0, 0], [5000, 0]]}}], ids),
            'wall {"points":[[0,0],[5000,0]]}',
        )
        with self.assertRaises(BIMCraftMCPError):
            build_atomic_command_script([{"command": "door", "params": {}}], ids)


if __name__ == "__main__":
    unittest.main(verbosity=2)
