from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
NEXTCAD_SCRIPT = ROOT / "scripts" / "apply-nextcad-branding.py"
NEXTBIM_SCRIPT = ROOT / "scripts" / "apply-nextbim-assistant-workspace.py"
CREDIT = "Designed by Yakub Muhammed Olajuwon"


class NextCADBrandingTests(unittest.TestCase):
    def test_native_next_ai_workspace_shows_designer_credit(self):
        ui = (ROOT / "adapters" / "nextcad-ai" / "NextAI" / "next_ai" / "ui.py").read_text(encoding="utf-8")
        self.assertIn('credit = QtWidgets.QLabel("Designed by Yakub Muhammed Olajuwon")', ui)
        self.assertIn("layout.addWidget(credit)", ui)
    def test_native_identity_icon_and_splash_are_applied_idempotently(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp)
            icons = source / "src" / "Gui" / "Icons"
            icons.mkdir(parents=True)
            main = source / "src" / "Main"
            main.mkdir(parents=True)
            (main / "MainGui.cpp").write_text(
                '\n'.join([
                    'App::Application::Config()["ExeName"] = "FreeCAD";',
                    'App::Application::Config()["ExeVendor"] = "FreeCAD";',
                    'App::Application::Config()["AppIcon"] = "freecad";',
                    'App::Application::Config()["SplashScreen"] = "freecadsplash";',
                    'App::Application::Config()["DesktopFileName"] = "org.freecad.FreeCAD";',
                    'App::Application::Config()["MaintainerUrl"] = "https://freecad.org";',
                ]),
                encoding="utf-8",
            )
            # Deliberately include the upstream icon in both resource collections.
            (icons / "resource.qrc").write_text(
                '<RCC><qresource prefix="/icons"><file>freecad.svg</file>'
                '<file>freecadsplash.svg</file></qresource>'
                '<qresource prefix="/icons/FreeCAD-default/scalable">'
                '<file>freecad.svg</file></qresource></RCC>',
                encoding="utf-8",
            )
            xdg = source / "src" / "XDGData"
            xdg.mkdir(parents=True)
            (xdg / "CMakeLists.txt").write_text(
                "install(\n"
                "    FILES org.freecad.FreeCAD.desktop\n"
                "    DESTINATION $" + "{CMAKE_INSTALL_DATAROOTDIR}/applications\n"
                ")\n",
                encoding="utf-8",
            )

            for _ in range(2):
                result = subprocess.run(
                    [sys.executable, str(NEXTCAD_SCRIPT), str(source)],
                    check=False,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(
                    result.returncode, 0,
                    "NextCAD branding patch failed.\\nSTDOUT:\\n"
                    + result.stdout + "\\nSTDERR:\\n" + result.stderr,
                )

            branded = (main / "MainGui.cpp").read_text(encoding="utf-8")
            resources = (icons / "resource.qrc").read_text(encoding="utf-8")
            self.assertIn('Config()["ExeName"] = "NextCAD"', branded)
            self.assertIn('Config()["Application"] = "NextCAD"', branded)
            self.assertIn('Config()["AppIcon"] = "nextcad"', branded)
            self.assertIn('Config()["SplashScreen"] = "nextcadsplash"', branded)
            self.assertIn('Config()["DesktopFileName"] = "com.next3d.nextcad"', branded)
            desktop = (xdg / "com.next3d.nextcad.desktop").read_text(encoding="utf-8")
            self.assertIn("Name=NextCAD", desktop)
            self.assertIn("Icon=nextcad", desktop)
            self.assertIn("StartupWMClass=NextCAD", desktop)
            cmake_text = (xdg / "CMakeLists.txt").read_text(encoding="utf-8")
            self.assertIn("com.next3d.nextcad.desktop", cmake_text)
            self.assertIn("nextcad.svg", cmake_text)
            self.assertEqual(resources.count("<file>nextcad.svg</file>"), 1)
            self.assertEqual(resources.count("<file>nextcadsplash.svg</file>"), 1)
            self.assertIn("NextCAD", (icons / "nextcadsplash.svg").read_text(encoding="utf-8"))


class NextBIMBrandingTests(unittest.TestCase):
    def test_native_next_ai_palette_has_creator_credit_and_is_idempotent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dock = root / "crates" / "ui-egui" / "src" / "dock.rs"
            assistant = root / "crates" / "ui-egui" / "src" / "assistant.rs"
            dock.parent.mkdir(parents=True)
            dock.write_text(
                '            Palette::Assistant => msg!("Assistant"),\n'
                '        Palette::ALL.into_iter().find(|p| p.name() == name)\n',
                encoding="utf-8",
            )
            assistant.write_text(
                '        if self.assistant.chat.is_none() {\n'
                '            Frame::new().inner_margin(8.0).show(ui, |ui| {\n'
                '                ui.label(RichText::new(t("No network")).color(pal().muted));\n'
                '            });\n'
                '            return;\n'
                '        }\n'
                '        let ctx = ui.ctx().clone();\n'
                '        ScrollArea::vertical().show(ui, |ui| {\n'
                '            Frame::new().inner_margin(8.0).show(ui, |ui| {\n'
                '                self.assistant_input(ui);\n'
                '            });\n'
                '        });\n'
                '    }\n\n'
                '    /// File > Settings > Assistant:\n',
                encoding="utf-8",
            )

            for _ in range(2):
                subprocess.run(
                    [sys.executable, str(NEXTBIM_SCRIPT), str(root)],
                    check=True,
                    capture_output=True,
                    text=True,
                )

            dock_text = dock.read_text(encoding="utf-8")
            assistant_text = assistant.read_text(encoding="utf-8")
            self.assertIn('Palette::Assistant => msg!("Next AI")', dock_text)
            self.assertIn('if name == "Assistant"', dock_text)
            self.assertGreaterEqual(assistant_text.count(CREDIT), 2)




class Next3DWindowsAcceptanceTests(unittest.TestCase):
    def test_windows_system_error_is_never_counted_as_nextcad_launch(self):
        import importlib.util
        path = ROOT / "scripts" / "windows_desktop_demo.py"
        spec = importlib.util.spec_from_file_location("windows_desktop_demo", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertFalse(module.is_native_app_window(
            "FreeCAD.exe - System Error", ("NextCAD", "FreeCAD")
        ))
        self.assertTrue(module.is_native_app_window(
            "FreeCAD", ("NextCAD", "FreeCAD")
        ))
        self.assertTrue(module.is_native_app_window(
            "Project · Floor Plan: Level 1 · Next BIM", ("Next BIM", "BIMCraft")
        ))

if __name__ == "__main__":
    unittest.main(verbosity=2)
