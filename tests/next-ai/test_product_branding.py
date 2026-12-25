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


class NextAIHostSurfaceIdentityTests(unittest.TestCase):
    def test_shared_floor_plan_contract_uses_a_conditional_building_brief_without_a_fixed_grid(self):
        control = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        smoke = (ROOT / "scripts/smoke_nextai_model.py").read_text(encoding="utf-8")
        self.assertIn("minItems = requestedRoomCount", control)
        self.assertIn("maxItems = requestedRoomCount", control)
        self.assertIn("up to 500 distinct spaces per floor", control)
        self.assertIn("residential_unit_mix", control)
        self.assertIn("commercial_office_size_mode", control)
        self.assertIn("HasValidResidentialUnitMix", control)
        self.assertIn("HasValidOfficeSizes", control)
        self.assertIn("EnsureRoomProgramFromStructuredBrief", control)
        self.assertIn("plot_dimensions_mm", control)
        self.assertIn("vertical_circulation", control)
        self.assertIn("A multi-storey architectural building must include a staircase", control)
        self.assertIn("Nigerian dog-leg", control)
        self.assertIn("open-well half-turn", control)
        self.assertIn("stair_width_mm", control)
        self.assertIn("floor_to_floor_height_mm", control)
        self.assertIn("RequestsEngineeringServices", control)
        self.assertIn("Do NOT use a fixed 3-by-3 grid", control)
        self.assertNotIn("useCentralStairGrid", control)
        self.assertNotIn("occupiedCells.Add((column, row))", control)
        # The isolated experiment still retains a fixed envelope only as a
        # repeatable solver test fixture, never as the user's product rule.
        self.assertIn("expected_room_count=7", smoke)
        self.assertIn("grid_envelope_mm=(12000, 18000)", smoke)
        self.assertIn("unique_cell_check", smoke)
        self.assertIn("room_id_check", smoke)
        self.assertIn("empty or duplicate room ID", control)
        self.assertIn("empty or duplicate room name", control)
        self.assertIn("CaptureKnownDimensions", control)
        self.assertIn("confirmedFootprint", control)
        self.assertIn("dimensionStatus != \"proposed\"", control)
        self.assertIn('@enum = new[] { "proposed" }', control)
        self.assertNotIn('@enum = new[] { "proposed", "measured" }', control)
        self.assertIn("rooms.GetArrayLength() is < 1 or > 500", control)
        self.assertIn("The proposed plan must contain between 1 and 500 named spaces", control)
        self.assertIn("roomNames.SetEquals(requiredNames)", control)
        self.assertIn("shared_designer_system_prompt", smoke)
        self.assertIn("HostOperationProfile", control)
        registry = (ROOT / "adapters/nextcad-ai/NextAI/next_ai/tool_registry.py").read_text(encoding="utf-8")
        wire_schema = registry.split('"name": "create_draft_wire"', 1)[1].split('"name": "create_draft_dimension"', 1)[0]
        self.assertIn('"closed": {"type": "boolean", "default": False}', wire_schema)
        self.assertIn('"required": ["points", "closed"]', wire_schema)

    def test_shared_windows_cad_bim_surface_has_exact_product_credit_and_host_context(self):
        control = (ROOT / "adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs").read_text(encoding="utf-8")
        self.assertIn('Text = "NextAI"', control)
        self.assertIn(f'Text = "{CREDIT}"', control)
        for host in ("autocad", "revit", "freecad", "bimcraft"):
            self.assertIn(f'"{host}"', control)
        self.assertIn('"Inside " + _hostId', control)

    def test_freecad_panel_is_branded_and_registered_at_startup(self):
        ui = (ROOT / "adapters/nextcad-ai/NextAI/next_ai/ui.py").read_text(encoding="utf-8")
        init_gui = (ROOT / "adapters/freecad/NextAIWorkbench/InitGui.py").read_text(encoding="utf-8")
        panel = (ROOT / "adapters/freecad/NextAIWorkbench/nextai_panel.py").read_text(encoding="utf-8")
        self.assertIn('QtWidgets.QLabel("NextAI")', ui)
        self.assertIn(f'QtWidgets.QLabel("{CREDIT}")', ui)
        self.assertIn('os.environ["NEXTAI_HOST_ID"] = "freecad"', init_gui)
        self.assertIn("class NextAIWorkbench(Gui.Workbench):", init_gui)
        self.assertIn("QtCore.QTimer.singleShot(1800, _show_nextai_on_startup)", init_gui)
        self.assertIn("attempt < 12", init_gui)
        self.assertIn("QTimer.singleShot(", init_gui)
        self.assertIn('QtWidgets.QDockWidget("NextAI", main_window)', panel)

    def test_legacy_autodesk_surfaces_show_exact_credit_and_autoload(self):
        autocad = (ROOT / "adapters/autocad-legacy/LegacyAutoCADExtension.cs").read_text(encoding="utf-8")
        revit = (ROOT / "adapters/revit-legacy/LegacyRevitExtension.cs").read_text(encoding="utf-8")
        self.assertIn(f'designer.Text = "{CREDIT}"', autocad)
        self.assertIn(f'Text = "{CREDIT}"', revit)
        self.assertIn("ShowWorkspace();", autocad)
        self.assertIn("_startup.GetDockablePane(new DockablePaneId(PaneGuid)).Show();", revit)
        self.assertIn('Environment.SetEnvironmentVariable("NEXTAI_HOST_ID", "autocad")', autocad)
        self.assertIn('Environment.SetEnvironmentVariable("NEXTAI_HOST_ID", "revit")', revit)

    def test_bimcraft_native_assistant_is_nextai_branded_and_auto_shown(self):
        patcher = (ROOT / "scripts/apply-nextbim-assistant-workspace.py").read_text(encoding="utf-8")
        self.assertIn(f'CREDIT = "{CREDIT}"', patcher)
        self.assertIn('Palette::Assistant => msg!("NextAI")', patcher)
        self.assertIn("d.show(Palette::Assistant, true)", patcher)
        self.assertIn("d.activate(Palette::Assistant)", patcher)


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
            (main / "FreeCADGuiPy.cpp").write_text(
                '\\n'.join([
                    'App::Application::Config()["AppIcon"] = "freecad";',
                    'App::Application::Config()["SplashScreen"] = "freecadsplash";',
                    'App::Application::Config()["LicenseInfo"] = "FreeCAD is free and open-source software licensed under the terms of LGPL2+ license.\\\\n";',
                    'App::Application::Config()["CreditsInfo"] = "FreeCAD would not be possible without the FreeCAD community.\\\\n";',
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
            gui_bootstrap = (main / "FreeCADGuiPy.cpp").read_text(encoding="utf-8")
            self.assertIn('Config()["AppIcon"] = "nextcad"', gui_bootstrap)
            self.assertIn('Config()["SplashScreen"] = "nextcadsplash"', gui_bootstrap)
            self.assertIn('Config()["LicenseInfo"] = "NextCAD is free', gui_bootstrap)
            self.assertIn('Config()["CreditsInfo"] = "NextCAD builds', gui_bootstrap)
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


# [run-native-build] Run the complete desktop validation after the native branding fixes.
class NextBIMBrandingTests(unittest.TestCase):
    def test_native_start_page_icons_packaging_and_next_ai_are_branded_idempotently(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            def put(relative: str, content: str):
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
                return path

            dock = put(
                "crates/ui-egui/src/dock.rs",
                """            Palette::Assistant => msg!("NextAI"),
        if name == "Assistant" {
            return Some(Palette::Assistant);
        }
        Palette::ALL.into_iter().find(|p| p.name() == name)
        for p in Palette::ALL {
            if !d.shown(p) && !closed.contains(&p) {
                // First on the left: the Tools palette, which a file from before it holds nothing of, stands where it would have.
                d.put(p, Target::Side(Side::Left));
                d.left.rotate_right(1);
            }
        }
        // Next AI is the persistent native assistant surface. Reopen it even
        // when an older saved layout marked Assistant closed, dock it beside
        // the native Project Browser, and make it the active tab on startup.
        d.show(Palette::Assistant, true);
        d.activate(Palette::Assistant);
        d""",
            )
            assistant = put(
                "crates/ui-egui/src/assistant.rs",
                """        if self.assistant.chat.is_none() {
            Frame::new().inner_margin(8.0).show(ui, |ui| {
                ui.label(RichText::new(t("No network")).color(pal().muted));
            });
            return;
        }
        let ctx = ui.ctx().clone();
        ScrollArea::vertical().show(ui, |ui| {
            Frame::new().inner_margin(8.0).show(ui, |ui| {
                self.assistant_input(ui);
            });
        });
    }

    /// File > Settings > Assistant:""",
            )
            start_page = put(
                "crates/ui-egui/src/start.rs",
                'pub const SOURCE: &str = "https://github.com/IPedrax/BIMCraft";\\n'
                'ui.label(RichText::new("BIMCraft"));\\n'
                'msg!("A BIMCraft project or an IFC file.")\\n'
                '/// BIMCraft\'s logo\\n'
                'fn logo(ui: &Ui, r: Rect) {\\n'
                '    p.add(PathShape::convex_polygon(points, fill, stroke));\\n'
                '}\\n'
                '#[cfg(test)]\\nmod tests {}\\n',
            )
            main = put(
                "apps/bimcraft/src/main.rs",
                '//! BIMCraft desktop app\\n'
                'const APP: &str = "BIMCraft";\\n'
                '.with_title("BIMCraft")\\n'
                'include_bytes!("../../../assets/app-icon/bimcraft-256.png")\\n',
            )
            build = put("apps/bimcraft/build.rs", 'const ICO: &str = "../../assets/app-icon/bimcraft.ico";\\n')
            startup = put("apps/bimcraft/src/startup.rs", 'set_title("BIMCraft couldn\'t start");\\n"bimcraft.log"\\n')
            put("apps/bimcraft/Cargo.toml", 'description = "BIMCraft desktop app"\\n')
            put("apps/bimcraft-cli/Cargo.toml", 'description = "BIMCraft from the command line"\\n')
            desktop = put(
                "packaging/linux/io.github.ipedrax.bimcraft.desktop",
                "Name=BIMCraft\\nGenericName=Building Information Modeling\\n"
                "Comment=Model buildings: create and save IFC\\nExec=bimcraft %F\\n"
                "Icon=io.github.ipedrax.bimcraft\\nStartupWMClass=io.github.ipedrax.bimcraft\\n",
            )
            metainfo = put(
                "packaging/linux/io.github.ipedrax.bimcraft.metainfo.xml.in",
                '<component><id>io.github.ipedrax.bimcraft</id><name>BIMCraft</name>'
                '<url>https://github.com/IPedrax/BIMCraft</url></component>',
            )
            info = put(
                "packaging/macos/Info.plist.in",
                '<key>CFBundleDisplayName</key>\\n  <string>BIMCraft</string>\\n'
                '<key>CFBundleName</key>\\n  <string>BIMCraft</string>\\n'
                '<key>CFBundleExecutable</key>\\n  <string>BIMCraft</string>\\n'
                '<key>CFBundleIdentifier</key>\\n  <string>io.github.ipedrax.bimcraft</string>\\n'
                '<key>CFBundleIconFile</key>\\n  <string>BIMCraft</string>\\n'
                '<key>BIMCraftVersion</key>\\n  <string>1</string>',
            )
            mac_package = put(
                "packaging/macos/package.sh",
                'APP="$WORK/BIMCraft.app"\\ncp "$BIN" "$APP/Contents/MacOS/BIMCraft"\\n'
                'cp assets/app-icon/bimcraft.icns "$APP/Contents/Resources/BIMCraft.icns"\\n',
            )
            icons_script = put(
                "packaging/icons.sh",
                'SRC="$DIR/bimcraft-1024.png"\\ncp "$DIR/bimcraft.svg" "$DIR/hicolor/scalable/apps/$ID.svg"\\n',
            )
            wix = put(
                "packaging/windows/bimcraft.wxs",
                '<Package Name="BIMCraft"><Directory Name="BIMCraft"/>'
                '<Icon Id="BIMCraftIcon.ico" SourceFile="assets\\\\app-icon\\\\bimcraft.ico"/>'
                '<Shortcut Name="BIMCraft" Description="BIMCraft project"/>'
                '<RegistryValue Value="BIMCraft"/></Package>',
            )

            for _ in range(2):
                result = subprocess.run(
                    [sys.executable, str(NEXTBIM_SCRIPT), str(root)],
                    check=False,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(
                    result.returncode,
                    0,
                    "Next BIM branding patch failed.\\nSTDOUT:\\n"
                    + result.stdout + "\\nSTDERR:\\n" + result.stderr,
                )

            self.assertNotIn("BIMCraft", start_page.read_text(encoding="utf-8"))
            self.assertIn('RichText::new("Next BIM")', start_page.read_text(encoding="utf-8"))
            self.assertIn("https://github.com/28royalpapi/Next3D", start_page.read_text(encoding="utf-8"))
            self.assertIn("nextbim-256.png", main.read_text(encoding="utf-8"))
            self.assertNotIn("BIMCraft", main.read_text(encoding="utf-8"))
            self.assertIn("nextbim.ico", build.read_text(encoding="utf-8"))
            self.assertNotIn("BIMCraft", startup.read_text(encoding="utf-8"))
            self.assertIn("Next AI", dock.read_text(encoding="utf-8"))
            self.assertIn('if name == "Assistant"', dock.read_text(encoding="utf-8"))
            self.assertGreaterEqual(assistant.read_text(encoding="utf-8").count(CREDIT), 2)
            self.assertIn("Name=Next BIM", desktop.read_text(encoding="utf-8"))
            self.assertIn("StartupWMClass=com.next3d.nextbim", desktop.read_text(encoding="utf-8"))
            self.assertIn("<name>Next BIM</name>", metainfo.read_text(encoding="utf-8"))
            self.assertIn("<string>Next BIM</string>", info.read_text(encoding="utf-8"))
            self.assertIn("<string>NextBIM</string>", info.read_text(encoding="utf-8"))
            self.assertIn("Next BIM.app", mac_package.read_text(encoding="utf-8"))
            self.assertIn("nextbim-256.png", icons_script.read_text(encoding="utf-8"))
            self.assertIn('Package Name="Next BIM"', wix.read_text(encoding="utf-8"))
            self.assertIn('SourceFile="assets\\\\app-icon\\\\nextbim.ico"', wix.read_text(encoding="utf-8"))
            assets = root / "assets/app-icon"
            for filename in ("nextbim-256.png", "nextbim.ico", "nextbim.icns", "nextbim.svg"):
                self.assertTrue((assets / filename).is_file(), filename)
            brand_script = NEXTBIM_SCRIPT.read_text(encoding="utf-8")
            self.assertIn('end = text.find("#[cfg(test)]", begin)', brand_script)
            self.assertIn('fn_start = text.find("fn logo(", begin)', brand_script)
            self.assertIn('Palette::Assistant => msg!("NextAI")', dock.read_text(encoding="utf-8"))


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
        self.assertFalse(module.is_native_app_window(
            "FreeCAD", ("NextCAD",)
        ))
        self.assertTrue(module.is_native_app_window(
            "NextCAD", ("NextCAD",)
        ))
        self.assertFalse(module.is_native_app_window(
            "BIMCraft - Start", ("Next BIM",)
        ))
        self.assertTrue(module.is_native_app_window(
            "Project · Floor Plan: Level 1 · Next BIM", ("Next BIM",)
        ))
        demo = path.read_text(encoding="utf-8")
        self.assertIn('click_ui(native_window, "New Project"', demo)
        self.assertIn('pyautogui.press("i")', demo)
        self.assertIn('06-nextbim-new-project-next-ai.png', demo)

if __name__ == "__main__":
    unittest.main(verbosity=2)
