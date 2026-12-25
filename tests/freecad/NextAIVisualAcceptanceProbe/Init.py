"""Test-only marker proving that FreeCAD discovered the temporary visual probe."""
import os
from pathlib import Path

capture_dir = Path(os.environ.get("NEXTAI_CAPTURE_DIR", str(Path.home() / "NextAI-FreeCAD-Smoke")))
capture_dir.mkdir(parents=True, exist_ok=True)
with (capture_dir / "NextAI-FreeCAD-26.3-Startup-Probe.log").open("a", encoding="utf-8") as stream:
    stream.write("FreeCAD Init.py module discovery executed\\n")
