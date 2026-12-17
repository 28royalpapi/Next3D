from __future__ import annotations

import importlib.util
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
INSTALLER = ROOT / "scripts" / "install-nextai-freecad-workbench.py"
SPEC = importlib.util.spec_from_file_location("nextai_freecad_installer", INSTALLER)
installer = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(installer)


class FreeCADStartupInstallerTests(unittest.TestCase):
    def test_installer_manifest_requires_deterministic_architectural_interview_and_skill(self):
        required = installer.required_package_files(ROOT)
        self.assertFalse(
            [str(path) for path in required if not path.is_file()],
            "FreeCAD installer manifest refers to missing package files.",
        )
        self.assertIn(ROOT / "adapters" / "universal-host" / "design_intake.py", required)
        self.assertIn(ROOT / "adapters" / "universal-host" / "building_level_stack.py", required)
        self.assertIn(ROOT / "adapters" / "universal-host" / "staircase_design.py", required)
        self.assertIn(ROOT / "adapters" / "freecad" / "NextAIWorkbench" / "elevation_builder.py", required)
        self.assertIn(
            ROOT / "adapters" / "nextcad-ai" / "NextAI" / "knowledge_packs"
            / "skills" / "architectural-design" / "SKILL.md",
            required,
        )

    def test_sets_nextai_as_startup_workbench_without_removing_other_preferences(self):
        with tempfile.TemporaryDirectory() as temp:
            config = Path(temp) / "user.cfg"
            config.write_text(
                '<?xml version="1.0"?><FCParameters>'
                '<FCParamGroup Name="BaseApp">'
                '<FCParamGroup Name="Preferences">'
                '<FCParamGroup Name="General">'
                '<FCText Name="AutoloadModule">PartDesignWorkbench</FCText>'
                '<FCBool Name="SomeExistingSetting">1</FCBool>'
                '</FCParamGroup></FCParamGroup></FCParamGroup>'
                '</FCParameters>',
                encoding="utf-8",
            )
            installer.set_startup_workbench(config)
            root = installer.ET.parse(config).getroot()
            general = root.find("./FCParamGroup[@Name='BaseApp']/FCParamGroup[@Name='Preferences']/FCParamGroup[@Name='General']")
            self.assertEqual(general.findtext("./FCText[@Name='AutoloadModule']"), "NextAIWorkbench")
            self.assertEqual(general.findtext("./FCBool[@Name='SomeExistingSetting']"), "1")
            self.assertTrue(config.with_name("user.cfg.before-nextai").is_file())

    def test_creates_startup_preference_for_a_new_freecad_profile(self):
        with tempfile.TemporaryDirectory() as temp:
            config = Path(temp) / "user.cfg"
            installer.set_startup_workbench(config)
            self.assertEqual(
                installer.ET.parse(config).getroot().findtext(
                    "./FCParamGroup[@Name='BaseApp']/FCParamGroup[@Name='Preferences']/"
                    "FCParamGroup[@Name='General']/FCText[@Name='AutoloadModule']"
                ),
                "NextAIWorkbench",
            )

    def test_install_is_idempotent_and_does_not_overwrite_original_backup(self):
        with tempfile.TemporaryDirectory() as temp:
            config = Path(temp) / "user.cfg"
            config.write_text(
                '<FCParameters><FCParamGroup Name="BaseApp">'
                '<FCParamGroup Name="Preferences"><FCParamGroup Name="General">'
                '<FCText Name="AutoloadModule">PartDesignWorkbench</FCText>'
                '</FCParamGroup></FCParamGroup></FCParamGroup></FCParameters>',
                encoding="utf-8",
            )
            installer.set_startup_workbench(config)
            backup = config.with_name("user.cfg.before-nextai")
            original_backup = backup.read_bytes()
            installer.set_startup_workbench(config)
            self.assertEqual(backup.read_bytes(), original_backup)
            self.assertEqual(
                installer.ET.parse(config).getroot().findtext(
                    "./FCParamGroup[@Name='BaseApp']/FCParamGroup[@Name='Preferences']/"
                    "FCParamGroup[@Name='General']/FCText[@Name='AutoloadModule']"
                ),
                "NextAIWorkbench",
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
