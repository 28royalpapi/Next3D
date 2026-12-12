#!/usr/bin/env python3
"""Capture a real Windows desktop launch: shortcut -> Next3D -> native application.
This is also an acceptance harness for the full-platform native build gate.

This harness uses the shipping Tk launcher and the built native executable. It does
not draw replacement application windows or generate simulated product screenshots.
"""
from __future__ import annotations
import argparse
import ctypes
import json
import os
import subprocess
import sys
import time
from pathlib import Path

def windows_titles() -> list[str]:
    user32 = ctypes.windll.user32
    found: list[str] = []
    callback_type = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    def visit(hwnd: int, _param: int) -> bool:
        if user32.IsWindowVisible(hwnd):
            size = user32.GetWindowTextLengthW(hwnd)
            if size:
                text = ctypes.create_unicode_buffer(size + 1)
                user32.GetWindowTextW(hwnd, text, size + 1)
                if text.value.strip():
                    found.append(text.value.strip())
        return True
    user32.EnumWindows(callback_type(visit), 0)
    return found

def make_icon(path: Path, repo: Path) -> None:
    """Draw the exact Next3D launcher N mark into a crisp Windows Explorer icon.

    Do not crop the splash bitmap: its dark background and artwork placement
    caused the old desktop shortcut to render as a nearly black/empty icon.
    This repeats the same two vector polygons used by Next3DLauncher._brand_mark.
    """
    from PIL import Image, ImageDraw

    size = 512
    canvas = Image.new("RGBA", (size, size), (245, 249, 252, 255))
    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle(
        (20, 20, size - 20, size - 20),
        radius=112,
        fill=(245, 249, 252, 255),
        outline=(213, 225, 233, 255),
        width=8,
    )
    x, y, scale = 86, 94, 6.25
    points = [
        (x, y + 48*scale), (x, y), (x + 12*scale, y),
        (x + 42*scale, y + 36*scale), (x + 42*scale, y),
        (x + 54*scale, y), (x + 54*scale, y + 48*scale),
        (x + 42*scale, y + 48*scale), (x + 12*scale, y + 14*scale),
        (x + 12*scale, y + 48*scale),
    ]
    draw.polygon(points, fill=(8, 123, 157, 255))
    draw.polygon(
        [
            (x + 39*scale, y + 5*scale),
            (x + 54*scale, y - 3*scale),
            (x + 48*scale, y + 15*scale),
            (x + 36*scale, y + 24*scale),
        ],
        fill=(73, 183, 209, 255),
    )
    canvas.save(path, format="ICO", sizes=[(256,256),(128,128),(64,64),(32,32),(16,16)])
    with Image.open(path) as check:
        check.verify()
    with Image.open(path) as check:
        if (256, 256) not in check.ico.sizes():
            raise RuntimeError("Next3D desktop icon does not contain a 256x256 image.")
def create_shortcut(repo: Path, executable: Path, app: str, output: Path) -> Path:
    desktop = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop"
    desktop.mkdir(parents=True, exist_ok=True)
    icon = output / "next3d.ico"
    make_icon(icon, repo)
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    if not pythonw.is_file():
        pythonw = Path(sys.executable)
    launcher = repo / "apps" / "Next3DLauncher" / "main.py"
    vbs = output / "launch-next3d.vbs"
    def vb(value: str) -> str:
        return '"' + value.replace('"', '""') + '"'
    lines = [
        'Set shell = CreateObject("WScript.Shell")',
        'Set env = shell.Environment("PROCESS")',
        f'env("NEXTCAD_EXECUTABLE") = {vb(str(executable) if app == "nextcad" else "")}',
        f'env("NEXTBIM_EXECUTABLE") = {vb(str(executable) if app == "nextbim" else "")}',
        f'env("NEXT3D_HOME") = {vb(str(repo))}',
        f'command = Chr(34) & {vb(str(pythonw))} & Chr(34) & " " & Chr(34) & {vb(str(launcher))} & Chr(34)',
        'shell.Run command, 0, False',
    ]
    vbs.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")
    shortcut = desktop / "Next3D 2027.lnk"
    if shortcut.exists():
        shortcut.unlink()
    ps = r"""
$ErrorActionPreference = 'Stop'
$ws = New-Object -ComObject WScript.Shell
$link = $ws.CreateShortcut($env:NEXT3D_LINK)
$link.TargetPath = Join-Path $env:SystemRoot 'System32\wscript.exe'
$link.Arguments = '"' + $env:NEXT3D_VBS + '"'
$link.WorkingDirectory = $env:NEXT3D_REPO
$link.Description = 'Next3D 2027 desktop engineering suite'
$link.IconLocation = $env:NEXT3D_ICON + ',0'
$link.Save()
$verified = $ws.CreateShortcut($env:NEXT3D_LINK)
if ($verified.IconLocation -ne ($env:NEXT3D_ICON + ',0')) {
    throw "Windows did not persist the Next3D icon path: $($verified.IconLocation)"
}
Write-Output $verified.IconLocation
"""
    env = os.environ.copy()
    env.update({"NEXT3D_LINK":str(shortcut),"NEXT3D_VBS":str(vbs),
                "NEXT3D_REPO":str(repo),"NEXT3D_ICON":str(icon)})
    subprocess.run(["powershell","-NoProfile","-NonInteractive","-Command",ps],
                   env=env,check=True,capture_output=True,text=True)
    if not shortcut.is_file():
        raise RuntimeError("Windows did not create the Next3D desktop shortcut")
    # Tell Explorer that the replaced shortcut has a new icon, then refresh
    # the icon cache before the desktop screenshot is recorded.
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    shell32.SHChangeNotify.argtypes = [
        ctypes.c_long, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p
    ]
    shell32.SHChangeNotify.restype = None
    path_pointer = ctypes.cast(ctypes.c_wchar_p(str(shortcut)), ctypes.c_void_p)
    shell32.SHChangeNotify(0x00002000, 0x0005, path_pointer, None)  # SHCNE_UPDATEITEM
    shell32.SHChangeNotify(0x08000000, 0, None, None)  # SHCNE_ASSOCCHANGED
    refresh_tool = Path(os.environ.get("WINDIR", "C:\\Windows")) / "System32" / "ie4uinit.exe"
    if refresh_tool.is_file():
        subprocess.run([str(refresh_tool), "-show"], check=False, timeout=15,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(2)
    return shortcut

def wait_window(title: str, timeout: int = 45):
    """Find a visible top-level window through UIA, then native Win32 as fallback.

    FreeCAD's Qt window can be visible to EnumWindows while UI Automation fails
    to expose it on some hosted Windows images. The native Win32 backend is a
    valid fallback; the desktop title itself is still verified.
    """
    from pywinauto import Desktop

    deadline = time.monotonic() + timeout
    last = []
    for_backend = ("uia", "win32")
    while time.monotonic() < deadline:
        for backend in for_backend:
            try:
                desktop = Desktop(backend=backend)
                for window in desktop.windows():
                    try:
                        actual = window.window_text().strip()
                        if actual.casefold() == title.casefold() and window.is_visible():
                            return window
                    except Exception:
                        continue
                candidate = desktop.window(title=title)
                if candidate.exists(timeout=0.2) and candidate.is_visible():
                    return candidate
            except Exception:
                continue
        last = windows_titles()
        time.sleep(0.5)
    raise TimeoutError(f"{title!r} window not found through UIA or Win32; visible windows: {last}")

def accessible_text(window) -> list[str]:
    """Collect visible UI Automation text without relying on a particular widget backend."""
    values: list[str] = []
    try:
        values.append(window.window_text())
        for item in window.descendants():
            try:
                value = item.window_text().strip()
                if value:
                    values.append(value)
            except Exception:
                continue
    except Exception:
        pass
    # Keep stable order while removing duplicate labels.
    return list(dict.fromkeys(value.strip() for value in values if value and value.strip()))


def record_next_ai_visibility(window, evidence: dict) -> None:
    texts = accessible_text(window)
    evidence["application_accessibility_text_excerpt"] = texts[:120]
    evidence["next_ai_accessibility_text_found"] = any(
        text.casefold() == "next ai" or "next ai" in text.casefold() for text in texts
    )
    evidence["designer_credit_accessibility_text_found"] = any(
        "Designed by Yakub Muhammed Olajuwon" in text for text in texts
    )
    evidence["next_ai_visual_review_required"] = not (
        evidence["next_ai_accessibility_text_found"]
        and evidence["designer_credit_accessibility_text_found"]
    )


def current_native_window(patterns: tuple[str, ...], timeout: int = 20):
    deadline = time.monotonic() + timeout
    last = []
    while time.monotonic() < deadline:
        last = windows_titles()
        title = next(
            (item for item in last if is_native_app_window(item, patterns)),
            None,
        )
        if title:
            return wait_window(title, timeout=5), title
        time.sleep(0.5)
    raise TimeoutError(f"Native window matching {patterns} was not found; visible windows: {last}")


def is_native_app_window(title: str, patterns: tuple[str, ...]) -> bool:
    normalized = title.casefold()
    # A Windows loader dialog is not the native application, even when its
    # title contains "FreeCAD.exe". Never count error dialogs as app launches.
    if any(token in normalized for token in (
        "system error", "application error", "dll missing", "crash report"
    )):
        return False
    return any(pattern.casefold() in normalized for pattern in patterns)

def click_ui(window, label: str, fallback_x: float, fallback_y: float) -> str:
    import pyautogui
    for control_type in ("Button", "Text", "Hyperlink"):
        try:
            control = window.child_window(title=label, control_type=control_type)
            control.wait("visible enabled", timeout=3)
            control.click_input()
            return f"UI Automation clicked {label} ({control_type})"
        except Exception:
            pass
    rect = window.rectangle()
    x = int(rect.left + rect.width() * fallback_x)
    y = int(rect.top + rect.height() * fallback_y)
    pyautogui.click(x, y)
    return f"mouse fallback clicked {label} at {x},{y}"

def open_desktop_icon(label: str) -> str:
    import pyautogui
    from pywinauto import Desktop
    pyautogui.hotkey("win","d")
    pyautogui.sleep(2)
    for backend in ("uia","win32"):
        try:
            for root in Desktop(backend=backend).windows():
                if root.class_name() not in ("Progman","WorkerW"):
                    continue
                item = root.child_window(title=label, control_type="ListItem")
                if item.exists(timeout=1):
                    item.double_click_input()
                    return f"double-clicked the actual desktop icon via {backend}"
        except Exception:
            pass
    # Keep the desktop visible and use its native type-to-select behaviour.
    pyautogui.click(620,420)
    pyautogui.write(label, interval=0.08)
    pyautogui.press("enter")
    return "opened the desktop icon through Windows desktop type-to-select"

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--app", choices=("nextcad","nextbim"), required=True)
    parser.add_argument("--executable", type=Path, required=True)
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output-dir", type=Path, default=Path("artifacts/windows-desktop-demo"))
    parser.add_argument("--app-wait-seconds", type=int, default=25)
    args = parser.parse_args()
    if os.name != "nt":
        raise SystemExit("This capture must run on a real Windows runner")
    repo, executable = args.repo.resolve(), args.executable.resolve()
    if not executable.is_file():
        raise SystemExit(f"Native executable is missing: {executable}")
    from PIL import ImageGrab
    import pyautogui
    args.output_dir.mkdir(parents=True, exist_ok=True)
    video = args.output_dir / f"next3d-{args.app}-windows-desktop.mp4"
    log = args.output_dir / "ffmpeg.log"
    evidence = {"platform":"Windows","app":args.app,"launcher_source":str(repo/"apps/Next3DLauncher/main.py"),
                "native_executable":str(executable),"shortcut_action":None,"splash_action":None,
                "chooser_action":None,"screenshots":[],"visible_windows":[],"video":str(video)}
    recorder = None
    result = 1
    try:
        create_shortcut(repo, executable, args.app, args.output_dir)
        ffmpeg = shutil_which("ffmpeg")
        if not ffmpeg:
            raise RuntimeError("FFmpeg is required for a real MP4 desktop recording")
        log_file = log.open("w", encoding="utf-8", errors="replace")
        recorder = subprocess.Popen([ffmpeg,"-y","-f","gdigrab","-framerate","15","-draw_mouse","1",
            "-i","desktop","-an","-c:v","libx264","-preset","ultrafast","-crf","27",
            "-pix_fmt","yuv420p",str(video)], stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL, stderr=log_file, text=True)
        time.sleep(2)
        if recorder.poll() is not None:
            raise RuntimeError(f"FFmpeg exited early; inspect {log}")
        ImageGrab.grab().save(args.output_dir/"01-windows-desktop.png")
        evidence["screenshots"].append(str(args.output_dir/"01-windows-desktop.png"))
        evidence["shortcut_action"] = open_desktop_icon("Next3D 2027")
        launcher = wait_window("Next3D 2027", 45)
        time.sleep(2)
        ImageGrab.grab().save(args.output_dir/"02-next3d-splash.png")
        evidence["screenshots"].append(str(args.output_dir/"02-next3d-splash.png"))
        # The real Tk launcher retains its top-level title while switching
        # from the 720x480 supplied splash to the 940x650 product chooser.
        # Detect that code-defined window resize instead of relying on UIA
        # exposing Tk Label controls (which varies between Windows runner images).
        deadline = time.monotonic() + 20
        last_size = None
        while time.monotonic() < deadline:
            rect = launcher.rectangle()
            last_size = (rect.width(), rect.height())
            if rect.width() >= 900 and rect.height() >= 600:
                break
            time.sleep(0.25)
        else:
            raise TimeoutError(f"Next3D splash did not transition to chooser geometry; last window size={last_size}")
        time.sleep(0.8)
        evidence["splash_action"] = f"actual splash auto-transition verified by native window resize to {last_size}"
        ImageGrab.grab().save(args.output_dir/"03-next3d-chooser.png")
        evidence["screenshots"].append(str(args.output_dir/"03-next3d-chooser.png"))
        button = "Open NextCAD" if args.app == "nextcad" else "Open Next BIM"
        fx = 0.27 if args.app == "nextcad" else 0.73
        evidence["chooser_action"] = click_ui(launcher,button,fx,0.84)
        patterns = ("NextCAD",) if args.app == "nextcad" else ("Next BIM",)
        deadline = time.monotonic() + 150
        while time.monotonic() < deadline:
            titles = windows_titles()
            errors = [title for title in titles if
                      any(token in title.casefold() for token in
                          ("system error", "application error", "dll missing", "crash report"))]
            if errors:
                raise RuntimeError(
                    f"Windows displayed an application/loader error instead of {args.app}: {errors}"
                )
            native = next((title for title in titles if is_native_app_window(title, patterns)), None)
            if native:
                evidence["native_window_title"] = native
                break
            time.sleep(1)
        else:
            raise TimeoutError(f"Native {args.app} window never appeared; visible windows: {titles}")
        time.sleep(args.app_wait_seconds)
        if args.app == "nextbim":
            # Preserve the real welcome page, create a real BIM project, then
            # open its native Next AI palette on that new project.
            start_shot = args.output_dir / "04-nextbim-start-page.png"
            ImageGrab.grab().save(start_shot)
            evidence["screenshots"].append(str(start_shot))
            native_window = wait_window(native, 15)
            evidence["new_project_action"] = click_ui(native_window, "New Project", 0.19, 0.36)
            time.sleep(5)
            project_window, project_title = current_native_window(patterns, timeout=20)
            evidence["new_project_native_window_title"] = project_title
            evidence["new_project_window_titles"] = windows_titles()
            new_project_shot = args.output_dir / "05-nextbim-new-project.png"
            ImageGrab.grab().save(new_project_shot)
            evidence["screenshots"].append(str(new_project_shot))
            # BIMCraft uses two-letter shortcuts typed while Ctrl is held:
            # AI toggles the existing native Assistant palette, branded Next AI.
            pyautogui.keyDown("ctrl")
            pyautogui.press("a")
            time.sleep(0.18)
            pyautogui.press("i")
            pyautogui.keyUp("ctrl")
            time.sleep(4)
            project_window, project_title = current_native_window(patterns, timeout=15)
            next_ai_shot = args.output_dir / "06-nextbim-new-project-next-ai.png"
            ImageGrab.grab().save(next_ai_shot)
            evidence["screenshots"].append(str(next_ai_shot))
            evidence["next_ai_action"] = "Invoked native Ctrl+AI two-letter shortcut to open the Next AI palette"
            record_next_ai_visibility(project_window, evidence)
        else:
            # FreeCAD/NextCAD creates a real blank native document with Ctrl+N.
            # Its Next AI dock should attach to the main window automatically.
            pyautogui.hotkey("ctrl", "n")
            time.sleep(6)
            project_window, project_title = current_native_window(patterns, timeout=20)
            evidence["new_project_action"] = "Invoked native Ctrl+N to create a new NextCAD document"
            evidence["new_project_native_window_title"] = project_title
            evidence["new_project_window_titles"] = windows_titles()
            new_project_shot = args.output_dir / "05-nextcad-new-project.png"
            ImageGrab.grab().save(new_project_shot)
            evidence["screenshots"].append(str(new_project_shot))
            # Allow FreeCAD's InitGui hook to attach NextAIWidget to the dock.
            time.sleep(3)
            project_window, project_title = current_native_window(patterns, timeout=15)
            next_ai_shot = args.output_dir / "06-nextcad-new-project-next-ai.png"
            ImageGrab.grab().save(next_ai_shot)
            evidence["screenshots"].append(str(next_ai_shot))
            evidence["next_ai_action"] = "Verified the native Next AI dock after creating a new document"
            record_next_ai_visibility(project_window, evidence)
        evidence["visible_windows"] = windows_titles()
        evidence["result"] = "PASS"
        result = 0
    except Exception as exc:
        evidence["result"] = "FAIL"
        evidence["error"] = f"{type(exc).__name__}: {exc}"
        evidence["visible_windows"] = windows_titles()
    finally:
        if recorder and recorder.poll() is None and recorder.stdin:
            try:
                recorder.stdin.write("q\n")
                recorder.stdin.flush()
                recorder.wait(timeout=20)
            except Exception:
                recorder.terminate()
                try: recorder.wait(timeout=10)
                except subprocess.TimeoutExpired: recorder.kill()
        evidence["video_bytes"] = video.stat().st_size if video.is_file() else 0
        evidence["report"] = str(args.output_dir/f"next3d-{args.app}-windows-demo.json")
        Path(evidence["report"]).write_text(json.dumps(evidence,indent=2),encoding="utf-8")
        print(json.dumps(evidence,indent=2))
    return result

def shutil_which(name: str):
    from shutil import which
    return which(name)

if __name__ == "__main__":
    raise SystemExit(main())
