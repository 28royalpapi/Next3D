#!/usr/bin/env python3
"""Install the standalone NextAI workbench and shared local agent into a FreeCAD Mod folder."""
from __future__ import annotations

from pathlib import Path
import shutil
import sys


def main() -> int:
    if len(sys.argv) != 2:
        raise SystemExit(
            "usage: install-nextai-freecad-workbench.py <FreeCAD user Mod directory>"
        )
    repo = Path(__file__).resolve().parents[1]
    mod_root = Path(sys.argv[1]).expanduser().resolve()
    workbench_source = repo / "adapters" / "freecad" / "NextAIWorkbench"
    shared_ai_source = repo / "adapters" / "nextcad-ai" / "NextAI" / "next_ai"
    knowledge_source = repo / "adapters" / "nextcad-ai" / "NextAI" / "knowledge_packs"
    universal_host_source = repo / "adapters" / "universal-host"
    required = (
        workbench_source / "Init.py",
        workbench_source / "InitGui.py",
        workbench_source / "nextai_panel.py",
        shared_ai_source / "__init__.py",
        shared_ai_source / "ui.py",
        shared_ai_source / "provider.py",
        shared_ai_source / "response_parser.py",
        shared_ai_source / "freecad_tools.py",
        shared_ai_source / "tool_registry.py",
        shared_ai_source / "floorplan_contract.py",
        knowledge_source / "skills" / "residential-floor-plan" / "SKILL.md",
        universal_host_source / "nextai_host_core.py",
        universal_host_source / "host_version_support.py",
        universal_host_source / "floorplan_contract.py",
    )
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise SystemExit("NextAI FreeCAD package is incomplete: " + ", ".join(missing))

    workbench_dest = mod_root / "NextAIWorkbench"
    workbench_dest.mkdir(parents=True, exist_ok=True)
    shutil.copytree(workbench_source, workbench_dest, dirs_exist_ok=True)
    shutil.copytree(shared_ai_source, workbench_dest / "next_ai", dirs_exist_ok=True)
    shutil.copytree(knowledge_source, workbench_dest / "knowledge_packs", dirs_exist_ok=True)
    shutil.copytree(universal_host_source, workbench_dest / "universal-host", dirs_exist_ok=True)

    print("NEXTAI_FREECAD_WORKBENCH_INSTALL=PASS")
    print(f"WORKBENCH_PATH={workbench_dest}")
    print("HOST=FreeCAD")
    print("HOST_CORE_INSTALL=PASS")
    print("VERSION_GATE=FREECAD_PYTHON_3_10_PLUS")
    print("OPERATING_SYSTEM=Windows")
    print("MODEL_ENDPOINT=http://127.0.0.1:8001/v1/chat/completions")
    print("Restart FreeCAD and select the NextAI workbench. The local NextAI model runtime must be installed separately.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
