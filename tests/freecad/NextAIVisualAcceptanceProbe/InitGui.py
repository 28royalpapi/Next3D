"""Test-only startup probe for the real FreeCAD GUI screenshot workflow.

This folder is copied into the temporary CI user's FreeCAD Mod directory. It
runs only when that dedicated test workbench is present; it is never shipped
inside the customer NextAI installer.
"""
import os
from pathlib import Path
import time
import traceback

import FreeCAD as App
import FreeCADGui as Gui

try:
    from PySide6 import QtCore
except ImportError:
    try:
        from PySide2 import QtCore
    except ImportError:
        from PySide import QtCore

_capture_dir = Path(os.environ.get("NEXTAI_CAPTURE_DIR", str(Path.home() / "NextAI-FreeCAD-Smoke")))
_capture_dir.mkdir(parents=True, exist_ok=True)
_probe_log = _capture_dir / "NextAI-FreeCAD-26.3-Startup-Probe.log"
_started = time.time()


def _log(message):
    with _probe_log.open("a", encoding="utf-8") as stream:
        stream.write("[%0.3f] %s\n" % (time.time() - _started, message))


def _run_capture():
    _log("FreeCAD startup probe callback entered")
    try:
        macro_path = os.environ.get("NEXTAI_CAPTURE_MACRO", "").strip()
        if not macro_path:
            raise RuntimeError("NEXTAI_CAPTURE_MACRO was not set by the isolated CI workflow.")
        macro = Path(macro_path)
        if not macro.is_file():
            raise FileNotFoundError("Screenshot macro is missing: " + str(macro))
        _log("real FreeCAD GUI is responsive; running screenshot macro " + str(macro))
        source = macro.read_text(encoding="utf-8")
        namespace = {"__name__": "__main__", "__file__": str(macro)}
        exec(compile(source, str(macro), "exec"), namespace, namespace)
        _log("screenshot macro was submitted to the FreeCAD GUI interpreter")
    except Exception:
        _log("startup probe failed:\n" + traceback.format_exc())
        try:
            report = _capture_dir / "NextAI-FreeCAD-26.3-Real-Desktop.json"
            report.write_text(
                __import__("json").dumps({
                    "test_type": "real_freecad_desktop_application_visual_smoke",
                    "application": "FreeCAD",
                    "application_version": ".".join(str(x) for x in App.Version()[:3]),
                    "result": "FAIL",
                    "error": "Startup probe could not run screenshot macro.",
                    "traceback": traceback.format_exc(),
                }, indent=2),
                encoding="utf-8",
            )
        except Exception:
            _log("could not write startup-probe failure report")


QtCore.QTimer.singleShot(15000, _run_capture)
