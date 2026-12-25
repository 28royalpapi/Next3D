from __future__ import annotations

import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "package_nextai_autodesk_addins.py"
SPEC = importlib.util.spec_from_file_location("package_nextai_autodesk_addins", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


class NextAIAutodeskPackagingTests(unittest.TestCase):
    def _build_output(self, root: Path, assembly_name: str, host_apis: tuple[str, ...]) -> Path:
        output = root / "build"
        output.mkdir()
        (output / assembly_name).write_bytes(b"NextAI add-in assembly")
        (output / "NextAI.Shared.Dependency.dll").write_bytes(b"NextAI dependency")
        (output / "NextAI.runtimeconfig.json").write_text("{}", encoding="utf-8")
        for name in host_apis:
            (output / name).write_bytes(b"host API reference only")
        return output / assembly_name

    def test_autocad_bundle_contains_nextai_but_not_proprietary_host_api_dlls(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            assembly = self._build_output(
                root, "NextAI.AutoCAD.dll",
                ("AcCoreMgd.dll", "AcDbMgd.dll", "AcMgd.dll", "AdWindows.dll"),
            )
            bundle = MODULE.build_autocad_bundle(assembly, root / "dist", "2024", "net48")
            payload = bundle / "Contents" / "Windows" / "2024" / "net48"
            self.assertTrue((payload / "NextAI.AutoCAD.dll").is_file())
            self.assertTrue((payload / "NextAI.Shared.Dependency.dll").is_file())
            self.assertFalse(any((payload / name).exists() for name in MODULE.HOST_API_ASSEMBLIES))
            self.assertTrue((bundle / "PackageContents.xml").is_file())

    def test_revit_bundle_contains_nextai_but_not_proprietary_host_api_dlls(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            assembly = self._build_output(
                root, "NextAI.Revit.dll", ("RevitAPI.dll", "RevitAPIUI.dll"),
            )
            addins_root = MODULE.build_revit_addin(assembly, root / "dist", "2024", "net48")
            payload = addins_root / "NextAI-net48"
            self.assertTrue((payload / "NextAI.Revit.dll").is_file())
            self.assertTrue((payload / "NextAI.Shared.Dependency.dll").is_file())
            self.assertFalse(any((payload / name).exists() for name in MODULE.HOST_API_ASSEMBLIES))
            self.assertTrue((addins_root / "NextAI-net48.addin").is_file())

    def test_all_autodesk_api_references_are_compile_time_only(self):
        projects = (
            "adapters/autocad/NextAI.AutoCAD/NextAI.AutoCAD.csproj",
            "adapters/autocad-legacy/NextAI.AutoCAD.Legacy.csproj",
            "adapters/revit/NextAI.Revit/NextAI.Revit.csproj",
            "adapters/revit-legacy/NextAI.Revit.Legacy.csproj",
        )
        for relative in projects:
            with self.subTest(project=relative):
                source = (ROOT / relative).read_text(encoding="utf-8")
                self.assertIn('ExcludeAssets="runtime"', source)

    def test_exact_update_runtime_variants_remain_distinct_package_targets(self):
        self.assertEqual(MODULE.AUTOCAD_RUNTIMES["2025"], {"net8", "net10"})
        self.assertEqual(MODULE.AUTOCAD_RUNTIMES["2026"], {"net8", "net10"})
        self.assertEqual(MODULE.REVIT_RUNTIMES["2025"], {"net8", "net10"})
        self.assertEqual(MODULE.REVIT_RUNTIMES["2026"], {"net8", "net10"})


if __name__ == "__main__":
    unittest.main(verbosity=2)
