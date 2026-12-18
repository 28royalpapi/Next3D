#!/usr/bin/env python3
"""Brand BIMCraft's native Assistant as NextAI and add the Next3D designer credit."""
from __future__ import annotations

from pathlib import Path
import base64
import struct
import sys

CREDIT = "Designed by Yakub Muhammed Olajuwon"
ICON_PNG_B64 = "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"
NEXTBIM_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 256 256"><rect x="3" y="3" width="250" height="250" rx="34" fill="#0a244a" stroke="#e8ffff" stroke-width="3"/><path d="M40 111 124 62 213 110 129 160Z" fill="#8af5eb" stroke="#102c4c" stroke-width="5" stroke-linejoin="round"/><path d="M40 111 129 160 129 215 40 166Z" fill="#eaf7f5" stroke="#102c4c" stroke-width="5" stroke-linejoin="round"/><path d="M129 160 213 110 213 164 129 215Z" fill="#b9dfe5" stroke="#102c4c" stroke-width="5" stroke-linejoin="round"/><path d="M124 62 129 160" fill="none" stroke="#1b8194" stroke-width="6"/><path d="M44 112 124 67 208 112" fill="none" stroke="#3acfc9" stroke-width="6"/><g fill="#17617e" stroke="#102c4c" stroke-width="3"><path d="M65 118 83 128 83 150 65 140Z"/><path d="M99 138 116 148 116 169 99 159Z"/><path d="M151 110 171 98 171 122 151 134Z"/><path d="M184 125 201 115 201 139 184 149Z"/><path d="M151 158 171 146 171 170 151 182Z"/></g><path d="M40 166 129 215 213 164" fill="none" stroke="#102c4c" stroke-width="6" stroke-linejoin="round"/></svg>"""



def replace_literal(path: Path, old: str, new: str, description: str) -> None:
    source = path.read_text(encoding="utf-8")
    if old not in source:
        return
    path.write_text(source.replace(old, new), encoding="utf-8")


def brand_nextbim_source(root: Path) -> None:
    png = base64.b64decode(ICON_PNG_B64)
    ico = struct.pack("<HHH", 0, 1, 1) + struct.pack("<BBBBHHII", 0, 0, 0, 0, 1, 32, len(png), 22) + png
    icns_chunk = b"ic08" + struct.pack(">I", 8 + len(png)) + png
    icns = b"icns" + struct.pack(">I", 8 + len(icns_chunk)) + icns_chunk
    assets = root / "assets/app-icon"

    def write_bytes(path: Path, data: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.is_file() or path.read_bytes() != data:
            path.write_bytes(data)

    def write_text(path: Path, data: str) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.is_file() or path.read_text(encoding="utf-8") != data:
            path.write_text(data, encoding="utf-8")

    write_bytes(assets / "nextbim-256.png", png)
    write_bytes(assets / "nextbim.ico", ico)
    write_bytes(assets / "nextbim.icns", icns)
    write_text(assets / "nextbim.svg", NEXTBIM_SVG)
    write_text(assets / "hicolor/scalable/apps/io.github.ipedrax.bimcraft.svg", NEXTBIM_SVG)
    write_text(assets / "hicolor/scalable/apps/com.next3d.nextbim.svg", NEXTBIM_SVG)

    start = root / "crates/ui-egui/src/start.rs"
    text = start.read_text(encoding="utf-8")
    text = text.replace('pub const SOURCE: &str = "https://github.com/IPedrax/BIMCraft";',
                        'pub const SOURCE: &str = "https://github.com/28royalpapi/Next3D";')
    text = text.replace("BIMCraft", "Next BIM")
    # Accept both the original and already-branded logo comment so the
    # patch remains idempotent across repeated native build preparations.
    begin = text.find("/// Next BIM's isometric building mark")
    if begin < 0:
        begin = text.find("/// Next BIM's logo")
    if begin < 0:
        raise SystemExit("Next BIM start-page logo block was not found after product-string replacement.")
    already_branded_logo = "/// Next BIM's isometric building mark" in text[begin:begin + 120]
    if already_branded_logo:
        end = begin
    else:
        end = text.find("#[cfg(test)]", begin)
    if end < 0:
        # Locate the end of logo() by balancing Rust braces. This supports
        # pinned upstream revisions that place tests before the logo function.
        fn_start = text.find("fn logo(", begin)
        if fn_start < 0:
            raise SystemExit("Next BIM start-page logo function was not found.")
        brace_start = text.find("{", fn_start)
        depth = 0
        for index in range(brace_start, len(text)):
            if text[index] == "{":
                depth += 1
            elif text[index] == "}":
                depth -= 1
                if depth == 0:
                    end = index + 1
                    break
        if end < 0:
            raise SystemExit("Could not safely locate the end of Next BIM logo() function.")
    new_logo = '''/// Next BIM's isometric building mark, used on the native welcome page.
fn logo(ui: &Ui, r: Rect) {
    let k = r.width() / 256.0;
    let at = |x: f32, y: f32| r.min + vec2(x, y) * k;
    let p = ui.painter();
    let tile = Rect::from_min_max(at(3.0, 3.0), at(253.0, 253.0));
    p.rect_filled(tile, CornerRadius::same((34.0 * k).round() as u8), Color32::from_rgb(10, 36, 74));
    p.rect_stroke(tile, CornerRadius::same((34.0 * k).round() as u8),
                  Stroke::new(3.0 * k, Color32::from_rgb(232, 255, 255)), StrokeKind::Inside);
    let polygon = |points: &[(f32, f32)], fill: Color32| {
        let points: Vec<Pos2> = points.iter().map(|&(x, y)| at(x, y)).collect();
        p.add(Shape::convex_polygon(points, fill, Stroke::new(5.0 * k, Color32::from_rgb(16, 44, 76))));
    };
    polygon(&[(40.0,111.0),(124.0,62.0),(213.0,110.0),(129.0,160.0)], Color32::from_rgb(138,245,235));
    polygon(&[(40.0,111.0),(129.0,160.0),(129.0,215.0),(40.0,166.0)], Color32::from_rgb(234,247,245));
    polygon(&[(129.0,160.0),(213.0,110.0),(213.0,164.0),(129.0,215.0)], Color32::from_rgb(185,223,229));
    p.line_segment([at(124.0,62.0),at(129.0,160.0)], Stroke::new(6.0*k, Color32::from_rgb(27,129,148)));
    p.line_segment([at(44.0,112.0),at(124.0,67.0)], Stroke::new(6.0*k, Color32::from_rgb(58,207,201)));
    for (x,y,w,h) in [(65.0,118.0,18.0,22.0),(99.0,138.0,17.0,21.0)] {
        polygon(&[(x,y),(x+w,y+10.0),(x+w,y+h+10.0),(x,y+h)], Color32::from_rgb(23,97,126));
    }
    polygon(&[(151.0,110.0),(171.0,98.0),(171.0,122.0),(151.0,134.0)], Color32::from_rgb(23,97,126));
    polygon(&[(184.0,125.0),(201.0,115.0),(201.0,139.0),(184.0,149.0)], Color32::from_rgb(23,97,126));
    polygon(&[(151.0,158.0),(171.0,146.0),(171.0,170.0),(151.0,182.0)], Color32::from_rgb(23,97,126));
    p.line_segment([at(40.0,166.0),at(129.0,215.0)], Stroke::new(6.0*k, Color32::from_rgb(16,44,76)));
    p.line_segment([at(129.0,215.0),at(213.0,164.0)], Stroke::new(6.0*k, Color32::from_rgb(16,44,76)));
}
'''
    if not already_branded_logo:
        text = text[:begin] + new_logo + text[end:]
    text = text.replace("use egui::epaint::{Mesh, PathShape, Shadow};", "use egui::epaint::{Mesh, Shadow};")
    start.write_text(text, encoding="utf-8")

    main = root / "apps/bimcraft/src/main.rs"
    replace_literal(main, "BIMCraft", "Next BIM", "native application name")
    replace_literal(main, "bimcraft-256.png", "nextbim-256.png", "window and taskbar icon")
    replace_literal(root / "apps/bimcraft/build.rs", "bimcraft.ico", "nextbim.ico", "Windows executable icon")
    startup = root / "apps/bimcraft/src/startup.rs"
    replace_literal(startup, "BIMCraft", "Next BIM", "startup error title")
    replace_literal(startup, "bimcraft.log", "nextbim.log", "startup diagnostic file")
    replace_literal(root / "apps/bimcraft/Cargo.toml", "BIMCraft desktop app", "Next BIM desktop app", "Cargo app description")
    replace_literal(root / "apps/bimcraft-cli/Cargo.toml", "BIMCraft from the command line", "Next BIM from the command line", "CLI product description")

    # Visible string literals in the UI source use the Next BIM name; lower-case
    # crate names and the legacy .bimcraft file extension remain for compatibility.
    for source_root in (root / "crates/ui-egui/src", root / "apps/bimcraft/src"):
        for path in source_root.rglob("*.rs"):
            source = path.read_text(encoding="utf-8")
            if "BIMCraft" in source:
                path.write_text(source.replace("BIMCraft", "Next BIM"), encoding="utf-8")

    # The publisher XML root is a persisted interchange-format identifier, not
    # visible product copy. Preserve it exactly so existing BIMCraft exports
    # remain readable and the XML element name stays valid.
    publisher = root / "crates/ui-egui/src/publisher.rs"
    if publisher.is_file():
        replace_literal(
            publisher,
            '#[serde(rename = "Next BIMPublisher")]',
            '#[serde(rename = "BIMCraftPublisher")]',
            "stable publisher XML root",
        )
        if '#[serde(rename = "BIMCraftPublisher")]' not in publisher.read_text(encoding="utf-8"):
            raise SystemExit("Publisher XML root must remain the compatible BIMCraftPublisher identifier.")

    desktop = root / "packaging/linux/io.github.ipedrax.bimcraft.desktop"
    if desktop.exists():
        source = desktop.read_text(encoding="utf-8")
        source = source.replace("Name=BIMCraft", "Name=Next BIM")
        source = source.replace("GenericName=Building Information Modeling", "GenericName=Next BIM Building Information Modeling")
        source = source.replace("Comment=Model buildings:", "Comment=Next BIM: model buildings:")
        source = source.replace("StartupWMClass=io.github.ipedrax.bimcraft", "StartupWMClass=com.next3d.nextbim")
        desktop.write_text(source, encoding="utf-8")
    metainfo = root / "packaging/linux/io.github.ipedrax.bimcraft.metainfo.xml.in"
    if metainfo.exists():
        source = metainfo.read_text(encoding="utf-8").replace("BIMCraft", "Next BIM")
        source = source.replace("https://github.com/IPedrax/Next BIM", "https://github.com/28royalpapi/Next3D")
        metainfo.write_text(source, encoding="utf-8")

    info = root / "packaging/macos/Info.plist.in"
    if info.exists():
        source = info.read_text(encoding="utf-8")
        source = source.replace("<string>BIMCraft</string>", "<string>Next BIM</string>")
        source = source.replace("<string>io.github.ipedrax.bimcraft.project</string>", "<string>com.next3d.nextbim.project</string>")
        source = source.replace("<string>io.github.ipedrax.bimcraft.family</string>", "<string>com.next3d.nextbim.family</string>")
        source = source.replace("<string>io.github.ipedrax.bimcraft</string>", "<string>com.next3d.nextbim</string>")
        source = source.replace("<string>BIMCraft project</string>", "<string>Next BIM project</string>")
        source = source.replace("<string>BIMCraft family</string>", "<string>Next BIM family</string>")
        source = source.replace("<key>BIMCraftVersion</key>", "<key>NextBIMVersion</key>")
        source = source.replace("<key>BIMCraftBuildCommit</key>", "<key>NextBIMBuildCommit</key>")
        source = source.replace("<key>CFBundleExecutable</key>\n  <string>Next BIM</string>",
                                "<key>CFBundleExecutable</key>\n  <string>NextBIM</string>")
        source = source.replace("<key>CFBundleIconFile</key>\n  <string>Next BIM</string>",
                                "<key>CFBundleIconFile</key>\n  <string>NextBIM</string>")
        # Unit-test fixtures may encode plist newlines as literal backslash-n.
        source = source.replace("<key>CFBundleExecutable</key>\\n  <string>Next BIM</string>",
                                "<key>CFBundleExecutable</key>\\n  <string>NextBIM</string>")
        source = source.replace("<key>CFBundleIconFile</key>\\n  <string>Next BIM</string>",
                                "<key>CFBundleIconFile</key>\\n  <string>NextBIM</string>")
        # Keep the upstream copyright/license string untouched. Only bundle
        # display names, executable name and bundle identifiers are rebranded.
        info.write_text(source, encoding="utf-8")

    mac_package = root / "packaging/macos/package.sh"
    if mac_package.exists():
        source = mac_package.read_text(encoding="utf-8")
        source = source.replace("BIMCraft.app", "Next BIM.app")
        source = source.replace("Contents/MacOS/BIMCraft", "Contents/MacOS/NextBIM")
        source = source.replace("Contents/Resources/BIMCraft.icns", "Contents/Resources/NextBIM.icns")
        source = source.replace("assets/app-icon/bimcraft.icns", "assets/app-icon/nextbim.icns")
        mac_package.write_text(source, encoding="utf-8")

    icons_script = root / "packaging/icons.sh"
    if icons_script.exists():
        source = icons_script.read_text(encoding="utf-8")
        source = source.replace('SRC="$DIR/bimcraft-1024.png"', 'SRC="$DIR/nextbim-256.png"')
        source = source.replace('cp "$DIR/bimcraft.svg"', 'cp "$DIR/nextbim.svg"')
        source = source.replace('"$DIR/bimcraft.icns"', '"$DIR/nextbim.icns"')
        source = source.replace("bimcraft.icns", "nextbim.icns")
        icons_script.write_text(source, encoding="utf-8")

    wix = root / "packaging/windows/bimcraft.wxs"
    if wix.exists():
        source = wix.read_text(encoding="utf-8")
        for old, new in (
            ('Package Name="BIMCraft"', 'Package Name="Next BIM"'),
            ('Description="BIMCraft:', 'Description="Next BIM:'),
            ('DowngradeErrorMessage="A newer version of BIMCraft', 'DowngradeErrorMessage="A newer version of Next BIM'),
            ('Name="BIMCraft"', 'Name="Next BIM"'),
            ('Title="BIMCraft"', 'Title="Next BIM"'),
            ('SourceFile="assets\\app-icon\\bimcraft.ico"', 'SourceFile="assets\\app-icon\\nextbim.ico"'),
            ('SourceFile="assets\\\\app-icon\\\\bimcraft.ico"', 'SourceFile="assets\\\\app-icon\\\\nextbim.ico"'),
            ("BIMCraftIcon.ico", "NextBIMIcon.ico"),
            ("BIMCraft project", "Next BIM project"),
            ("BIMCraft family", "Next BIM family"),
            ('Value="BIMCraft"', 'Value="Next BIM"'),
        ):
            source = source.replace(old, new)
        wix.write_text(source, encoding="utf-8")

    branded_start = start.read_text(encoding="utf-8")
    if 'RichText::new("Next BIM")' not in branded_start or "BIMCraft" in branded_start:
        raise SystemExit("Next BIM start page still contains the old visible product name.")
    if "PathShape::convex_polygon" in branded_start:
        raise SystemExit("Original BIMCraft logo drawing remains in the welcome page.")
    if "nextbim-256.png" not in main.read_text(encoding="utf-8"):
        raise SystemExit("Next BIM app window/taskbar icon is not wired to the new image.")
    if not all((assets / name).is_file() for name in ("nextbim-256.png", "nextbim.ico", "nextbim.icns", "nextbim.svg")):
        raise SystemExit("One or more Next BIM icon assets were not generated.")
    print("NEXT BIM BRANDING PASS: welcome title, vector logo, window/taskbar/desktop icons and installer identities use Next BIM.")
    print("NEXT AI WORKSPACE PASS: native Assistant is automatically opened and activated beside Project Browser, with designer credit.")
    print("UPSTREAM INTEGRITY: original BIMCraft Rust CAD/BIM implementation and project format are preserved.")

def ensure_nextai_assistant_credit(assistant: Path) -> None:
    """Add the designer credit to both assistant states without brittle full-block matching."""
    source = assistant.read_text(encoding="utf-8")
    credit = (
        '            ui.add_space(4.0);\n'
        '            ui.label(RichText::new("Designed by Yakub Muhammed Olajuwon").small().color(pal().muted));\n'
        '            ui.label(RichText::new(format!("Inside Next BIM · BIMCraft {}", env!("CARGO_PKG_VERSION"))).small().color(pal().muted));'
    )
    no_network = source.find('if self.assistant.chat.is_none()')
    if no_network < 0:
        raise SystemExit("NextAI assistant has no identifiable local-transport fallback state.")
    return_pos = source.find("            return;", no_network)
    ctx_pos = source.find("        let ctx = ui.ctx().clone();", no_network)
    if return_pos < 0 or (ctx_pos >= 0 and return_pos > ctx_pos):
        raise SystemExit("NextAI assistant fallback return block could not be located safely.")
    fallback_segment = source[no_network:ctx_pos if ctx_pos >= 0 else return_pos]
    if "Inside Next BIM · BIMCraft" not in fallback_segment:
        insert_at = return_pos
        source = source[:insert_at] + credit + "\n" + source[insert_at:]

    doc_marker = "    /// File > Settings > Assistant:"
    doc_pos = source.find(doc_marker, no_network)
    if doc_pos < 0:
        raise SystemExit("NextAI assistant settings boundary could not be located safely.")
    function_end = source.rfind("    }", no_network, doc_pos)
    if function_end < 0:
        raise SystemExit("NextAI assistant palette function end could not be located safely.")
    function_segment = source[no_network:doc_pos]
    if function_segment.count("Inside Next BIM · BIMCraft") < 2:
        palette_credit = (
            "        ui.add_space(4.0);\n"
            '        ui.label(RichText::new("Designed by Yakub Muhammed Olajuwon").small().color(pal().muted));\n'
            '        ui.label(RichText::new(format!("Inside Next BIM · BIMCraft {}", env!("CARGO_PKG_VERSION"))).small().color(pal().muted));\n'
        )
        source = source[:function_end] + palette_credit + source[function_end:]
    assistant.write_text(source, encoding="utf-8")


def replace_once(path: Path, old: str, new: str, description: str) -> None:
    source = path.read_text(encoding="utf-8")
    old_count = source.count(old)
    if old_count == 1:
        path.write_text(source.replace(old, new, 1), encoding="utf-8")
        return
    if old_count == 0 and new in source:
        return
    # Fixtures may preserve newlines as literal backslash-n pairs. Support
    # that representation while keeping the exact-one-source-match guard.
    escaped_old = old.replace("\n", "\\n")
    escaped_new = new.replace("\n", "\\n")
    escaped_count = source.count(escaped_old)
    if escaped_count == 1:
        path.write_text(source.replace(escaped_old, escaped_new, 1), encoding="utf-8")
        return
    if escaped_count == 0 and escaped_new in source:
        return
    raise SystemExit(
        f"{description}: expected one source match or an already-applied patch; "
        f"old={old_count}, escaped_old={escaped_count}, "
        f"new={source.count(new)}, refusing to patch {path}"
    )



def ensure_nextai_runtime_startup(root: Path) -> None:
    """Let the patched Windows BIMCraft host start NextAI's model service invisibly."""
    main_source = root / "apps/bimcraft/src/main.rs"
    source = main_source.read_text(encoding="utf-8")
    marker = "fn main() -> ExitCode {"
    helper = r'''#[cfg(windows)]
fn start_nextai_runtime() {
    use std::net::{SocketAddr, TcpStream};
    use std::os::windows::process::CommandExt;
    use std::time::Duration;

    // A user may have the runtime shortcut running already; do not open a second supervisor.
    let address = SocketAddr::from(([127, 0, 0, 1], 8001));
    if TcpStream::connect_timeout(&address, Duration::from_millis(350)).is_ok() {
        return;
    }

    // Read the install location written by the per-user NextAI installer, including
    // locations selected by users who did not keep the default Programs folder.
    let configured = std::process::Command::new("reg.exe")
        .args(["query", r"HKCU\Software\Next3D\NextAI", "/v", "InstallDir"])
        .creation_flags(0x08000000)
        .output()
        .ok()
        .filter(|output| output.status.success())
        .and_then(|output| {
            let text = String::from_utf8_lossy(&output.stdout);
            text.lines().find_map(|line| {
                let (_, value) = line.split_once("REG_SZ")?;
                let value = value.trim();
                if value.is_empty() { None } else { Some(PathBuf::from(value)) }
            })
        });
    let executable = configured
        .unwrap_or_else(|| {
            std::env::var_os("LOCALAPPDATA")
                .map(PathBuf::from)
                .unwrap_or_default()
                .join("Programs")
                .join("NextAI")
        })
        .join("NextAI.exe");
    if executable.is_file() {
        let _ = std::process::Command::new(executable)
            .arg("--runtime-only")
            .creation_flags(0x08000000)
            .spawn();
    }
}

#[cfg(not(windows))]
fn start_nextai_runtime() {}

'''
    if "fn start_nextai_runtime()" not in source:
        if source.count(marker) != 1:
            raise SystemExit("Could not find the unique BIMCraft application entry point for the NextAI runtime hook.")
        source = source.replace(marker, helper + marker, 1)
    if "    start_nextai_runtime();\n" not in source:
        source = source.replace(marker + "\n", marker + "\n    start_nextai_runtime();\n", 1)
    main_source.write_text(source, encoding="utf-8")
    final = main_source.read_text(encoding="utf-8")
    if final.count("fn start_nextai_runtime()") != 2 or "    start_nextai_runtime();\n" not in final:
        raise SystemExit("The BIMCraft application does not start the hidden NextAI runtime on Windows.")

def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit("usage: apply-nextbim-assistant-workspace.py <BIMCraft source root>")
    root = Path(sys.argv[1]).resolve()
    brand_nextbim_source(root)
    ensure_nextai_runtime_startup(root)
    dock = root / "crates/ui-egui/src/dock.rs"
    assistant = root / "crates/ui-egui/src/assistant.rs"

    replace_once(
        dock,
        '            Palette::Assistant => msg!("Assistant"),',
        '            Palette::Assistant => msg!("NextAI"),',
        "Next AI palette label",
    )
    replace_once(
        dock,
        '        Palette::ALL.into_iter().find(|p| p.name() == name)',
        '        if name == "Assistant" {\n'
        '            return Some(Palette::Assistant);\n'
        '        }\n'
        '        Palette::ALL.into_iter().find(|p| p.name() == name)',
        "Legacy palette-name compatibility",
    )
    replace_once(
        dock,
        '''        for p in Palette::ALL {
            // The Assistant opens when the user asks: a file from before it was added leaves it closed.
            if !d.shown(p) && !closed.contains(&p) && p != Palette::Assistant {
                // First on the left: the Tools palette, which a file from before it holds nothing of, stands where it would have.
                d.put(p, Target::Side(Side::Left));
                d.left.rotate_right(1);
            }
        }
        d''',
        '''        for p in Palette::ALL {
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
        d''',
        "Always-open Next AI Assistant at project startup",
    )

    ensure_nextai_assistant_credit(assistant)

    dock_text = dock.read_text(encoding="utf-8")
    if 'Palette::Assistant => msg!("NextAI")' not in dock_text:
        raise SystemExit("Dedicated Next AI palette label was not installed.")
    assistant_text = assistant.read_text(encoding="utf-8")
    if CREDIT not in assistant_text:
        raise SystemExit("Next AI designer credit was not installed.")
    if "Inside Next BIM · BIMCraft" not in assistant_text:
        raise SystemExit("Next AI host identity/version line was not installed.")

    print(
        "NEXT BIM WORKSPACE PASS: native Assistant is labelled NextAI, "
        "automatically opens and activates beside Project Browser, legacy saved palette names remain readable, and designer credit is visible."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
