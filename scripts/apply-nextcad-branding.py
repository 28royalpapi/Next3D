#!/usr/bin/env python3
"""Apply NextCAD product identity while preserving the complete upstream FreeCAD codebase."""
from __future__ import annotations

from pathlib import Path
import sys

NEXTCAD_ICON = """<svg xmlns="http://www.w3.org/2000/svg" width="64" height="64" viewBox="0 0 64 64">
  <rect x="1" y="1" width="62" height="62" rx="14" fill="#0b1220" stroke="#26364d" stroke-width="2"/>
  <path d="M11 52V12h11l20 26V12h11v40H42L22 27v25z" fill="#4bd5c4"/>
  <path d="M48 12h5v9h-5z" fill="#d9fff8"/>
</svg>
"""

NEXTCAD_SPLASH = """<svg xmlns="http://www.w3.org/2000/svg" width="480" height="220" viewBox="0 0 480 220">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#0b1220"/>
      <stop offset="1" stop-color="#17283b"/>
    </linearGradient>
    <linearGradient id="mint" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#82f4df"/>
      <stop offset="1" stop-color="#36bfae"/>
    </linearGradient>
  </defs>
  <rect width="480" height="220" rx="18" fill="url(#bg)"/>
  <g opacity=".16" stroke="#8da7bf" stroke-width="1">
    <path d="M0 44H480M0 88H480M0 132H480M0 176H480"/>
    <path d="M48 0V220M96 0V220M144 0V220M192 0V220M240 0V220M288 0V220M336 0V220M384 0V220M432 0V220"/>
  </g>
  <rect x="35" y="53" width="112" height="112" rx="18" fill="#101d2e" stroke="#39536a" stroke-width="2"/>
  <path d="M54 143V75h18l40 48V75h18v68h-18L72 95v48z" fill="url(#mint)"/>
  <text x="176" y="111" fill="#f2f6fc" font-family="Arial, sans-serif" font-size="39" font-weight="700">NextCAD</text>
  <text x="179" y="142" fill="#9eacc2" font-family="Arial, sans-serif" font-size="13" font-weight="700" letter-spacing="2">PART OF NEXT3D 2027</text>
  <text x="179" y="171" fill="#82f4df" font-family="Arial, sans-serif" font-size="12">Parametric design workspace</text>
</svg>
"""


NEXTCAD_DESKTOP = """[Desktop Entry]
Type=Application
Name=NextCAD
GenericName=Parametric CAD Application
Comment=Parametric CAD and engineering workspace
Exec=FreeCAD - --single-instance %F
TryExec=FreeCAD
Icon=nextcad
Terminal=false
StartupNotify=true
StartupWMClass=NextCAD
Categories=Graphics;Science;Education;Engineering;X-CNC;
MimeType=application/x-extension-fcstd;model/obj;image/vnd.dwg;image/vnd.dxf;model/vnd.collada+xml;application/iges;model/iges;model/step;model/step+zip;model/stl;application/vnd.shp;model/vrml;
"""

def replace_once(path: Path, old: str, new: str, description: str) -> None:
    source = path.read_text(encoding="utf-8")
    old_count = source.count(old)
    new_count = source.count(new)
    if old_count == 1:
        path.write_text(source.replace(old, new, 1), encoding="utf-8")
    elif old_count == 0 and new_count == 1:
        return
    else:
        raise SystemExit(
            f"{description}: expected exactly one source match or an already-applied patch; "
            f"old={old_count}, new={new_count}, file={path}"
        )


def install_asset(path: Path, content: str) -> None:
    if path.is_file():
        if path.read_text(encoding="utf-8") == content:
            return
        raise SystemExit(f"Refusing to overwrite an unexpected existing brand asset: {path}")
    path.write_text(content, encoding="utf-8")



def register_resource(qrc: Path, original: str, addition: str, description: str) -> None:
    source = qrc.read_text(encoding="utf-8")
    marker = f"<file>{addition}</file>"
    if marker in source:
        return
    old = f"<file>{original}</file>"
    if old not in source:
        raise SystemExit(f"{description}: source resource not found in {qrc}")
    source = source.replace(old, old + "\n        " + marker, 1)
    qrc.write_text(source, encoding="utf-8")

def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply-nextcad-branding.py <FreeCAD source root>")
    source = Path(sys.argv[1])
    main_gui = source / "src/Main/MainGui.cpp"
    icons = source / "src/Gui/Icons"
    qrc = icons / "resource.qrc"

    replacements = (
        ('App::Application::Config()["ExeName"] = "FreeCAD";',
         'App::Application::Config()["ExeName"] = "NextCAD";\n    App::Application::Config()["Application"] = "NextCAD";',
         "NextCAD executable and Qt application identity"),
        ('App::Application::Config()["ExeVendor"] = "FreeCAD";',
         'App::Application::Config()["ExeVendor"] = "Next 3D";', "Next 3D vendor identity"),
        ('App::Application::Config()["AppIcon"] = "freecad";',
         'App::Application::Config()["AppIcon"] = "nextcad";', "NextCAD application icon"),
        ('App::Application::Config()["SplashScreen"] = "freecadsplash";',
         'App::Application::Config()["SplashScreen"] = "nextcadsplash";', "NextCAD splash screen"),
        ('App::Application::Config()["DesktopFileName"] = "org.freecad.FreeCAD";',
         'App::Application::Config()["DesktopFileName"] = "com.next3d.nextcad";', "NextCAD desktop identity"),
        ('App::Application::Config()["MaintainerUrl"] = "https://freecad.org";',
         'App::Application::Config()["MaintainerUrl"] = "https://github.com/28royalpapi/Next3D";',
         "Next 3D support destination"),
    )
    for old, new, label in replacements:
        replace_once(main_gui, old, new, label)

    # FreeCADGuiPy loads after MainGui.cpp and previously overwrote AppIcon and
    # SplashScreen with the upstream values. Brand this second runtime entry
    # point too; otherwise the built GUI can still show the FreeCAD mark.
    gui_bootstrap = source / "src/Main/FreeCADGuiPy.cpp"
    gui_bootstrap_replacements = (
        ('App::Application::Config()["AppIcon"] = "freecad";',
         'App::Application::Config()["AppIcon"] = "nextcad";',
         "NextCAD GUI bootstrap app icon"),
        ('App::Application::Config()["SplashScreen"] = "freecadsplash";',
         'App::Application::Config()["SplashScreen"] = "nextcadsplash";',
         "NextCAD GUI bootstrap splash"),
    )
    for old, new, label in gui_bootstrap_replacements:
        replace_once(gui_bootstrap, old, new, label)

    # Upstream C++ string escaping varies; brand these visible labels by the
    # text inside the string rather than matching the entire escaped line.
    import re
    gui_text = gui_bootstrap.read_text(encoding="utf-8")
    gui_text, license_count = re.subn(
        r'(Config\(\)\["LicenseInfo"\]\s*=\s*")FreeCAD is free and open-source software licensed[^"]*(";) ',
        r'\1NextCAD is free and open-source software licensed under the terms of LGPL2+ license.\\n\2',
        gui_text,
    )
    gui_text, credits_count = re.subn(
        r'(Config\(\)\["CreditsInfo"\]\s*=\s*")FreeCAD would not be possible without the FreeCAD community\.[^"]*(";) ',
        r'\1NextCAD builds on the work of its open-source contributors.\\n\2',
        gui_text,
    )
    # Allow an exact already-branded phrase on idempotent re-runs.
    if license_count == 0 and 'Config()["LicenseInfo"] = "NextCAD is free' not in gui_text:
        raise SystemExit("NextCAD visible license text was not found.")
    if credits_count == 0 and 'Config()["CreditsInfo"] = "NextCAD builds' not in gui_text:
        raise SystemExit("NextCAD visible credits text was not found.")
    gui_bootstrap.write_text(gui_text, encoding="utf-8")

    install_asset(icons / "nextcad.svg", NEXTCAD_ICON)
    install_asset(icons / "nextcadsplash.svg", NEXTCAD_SPLASH)

    xdg = source / "src/XDGData"
    install_asset(xdg / "com.next3d.nextcad.desktop", NEXTCAD_DESKTOP)
    xdg_cmake = xdg / "CMakeLists.txt"
    cmake_install_old = (
        "install(\n"
        "    FILES org.freecad.FreeCAD.desktop\n"
        "    DESTINATION $" + "{CMAKE_INSTALL_DATAROOTDIR}/applications\n"
        ")"
    )
    cmake_install_new = (
        "install(\n"
        "    FILES com.next3d.nextcad.desktop\n"
        "    DESTINATION $" + "{CMAKE_INSTALL_DATAROOTDIR}/applications\n"
        ")\n"
        "install(\n"
        "    FILES $" + "{CMAKE_CURRENT_SOURCE_DIR}/../Gui/Icons/nextcad.svg\n"
        "    DESTINATION $" + "{CMAKE_INSTALL_DATAROOTDIR}/icons/hicolor/scalable/apps\n"
        ")"
    )
    replace_once(xdg_cmake, cmake_install_old, cmake_install_new,
                 "NextCAD Linux desktop launcher and icon installation")

    register_resource(qrc, "freecad.svg", "nextcad.svg", "NextCAD icon resource registration")
    register_resource(qrc, "freecadsplash.svg", "nextcadsplash.svg", "NextCAD splash resource registration")
    final_main = main_gui.read_text(encoding="utf-8")
    final_gui_bootstrap = gui_bootstrap.read_text(encoding="utf-8")
    for required in ('Config()["AppIcon"] = "nextcad"',
                     'Config()["SplashScreen"] = "nextcadsplash"',
                     'Config()["LicenseInfo"] = "NextCAD is free',
                     'Config()["CreditsInfo"] = "NextCAD builds'):
        if required not in final_gui_bootstrap:
            raise SystemExit(f"NextCAD GUI bootstrap branding verification failed: {required}")
    for required in ('Config()["ExeName"] = "NextCAD"',
                     'Config()["Application"] = "NextCAD"',
                     'Config()["ExeVendor"] = "Next 3D"',
                     'Config()["AppIcon"] = "nextcad"',
                     'Config()["SplashScreen"] = "nextcadsplash"',
                     'Config()["DesktopFileName"] = "com.next3d.nextcad"'):
        if required not in final_main:
            raise SystemExit(f"NextCAD branding verification failed: {required}")
    for asset in (icons / "nextcad.svg", icons / "nextcadsplash.svg"):
        if not asset.is_file() or asset.stat().st_size < 100:
            raise SystemExit(f"NextCAD branding asset missing or empty: {asset}")
    if "<file>nextcad.svg</file>" not in qrc.read_text(encoding="utf-8") or \
       "<file>nextcadsplash.svg</file>" not in qrc.read_text(encoding="utf-8"):
        raise SystemExit("NextCAD Qt resource registration is incomplete")
    desktop_text = (source / "src/XDGData/com.next3d.nextcad.desktop").read_text(encoding="utf-8")
    if "Name=NextCAD" not in desktop_text or "Icon=nextcad" not in desktop_text or "StartupWMClass=NextCAD" not in desktop_text:
        raise SystemExit("NextCAD Linux desktop launcher identity is incomplete")
    cmake_text = xdg_cmake.read_text(encoding="utf-8")
    if "com.next3d.nextcad.desktop" not in cmake_text or "nextcad.svg" not in cmake_text:
        raise SystemExit("NextCAD Linux desktop launcher/icon install rules are incomplete")

    print("NEXTCAD PRODUCT BRANDING PASS: executable identity, Linux launcher, icon and splash are NextCAD.")
    print("UPSTREAM INTEGRITY: original FreeCAD modules and native engineering functionality are preserved.")


if __name__ == "__main__":
    main()
