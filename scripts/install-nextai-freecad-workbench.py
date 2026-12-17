#!/usr/bin/env python3
"""Install the standalone NextAI workbench and shared local agent into a FreeCAD Mod folder."""
from __future__ import annotations

from pathlib import Path
import os
import shutil
import sys
import xml.etree.ElementTree as ET


def _group(parent: ET.Element, name: str) -> ET.Element:
    for child in parent.findall("FCParamGroup"):
        if child.get("Name") == name:
            return child
    return ET.SubElement(parent, "FCParamGroup", {"Name": name})


def set_startup_workbench(user_cfg: Path, workbench: str = "NextAIWorkbench") -> Path:
    """Set FreeCAD's real startup-workbench preference without replacing other settings."""
    user_cfg = user_cfg.expanduser().resolve()
    user_cfg.parent.mkdir(parents=True, exist_ok=True)
    if user_cfg.is_file():
        tree = ET.parse(user_cfg)
        root = tree.getroot()
    else:
        root = ET.Element("FCParameters")
        tree = ET.ElementTree(root)

    base_app = _group(root, "BaseApp")
    preferences = _group(base_app, "Preferences")
    general = _group(preferences, "General")
    setting = next(
        (item for item in list(general)
         if item.get("Name") == "AutoloadModule" and item.tag in {"FCText", "FCString"}),
        None,
    )
    if setting is None:
        setting = ET.SubElement(general, "FCText", {"Name": "AutoloadModule"})
    setting.text = workbench

    backup = user_cfg.with_name(user_cfg.name + ".before-nextai")
    if user_cfg.exists() and not backup.exists():
        shutil.copy2(user_cfg, backup)
    try:
        ET.indent(tree, space="  ")
    except AttributeError:
        pass
    tree.write(user_cfg, encoding="utf-8", xml_declaration=True)
    verified = ET.parse(user_cfg).getroot()
    current = verified.find(
        "./FCParamGroup[@Name='BaseApp']/FCParamGroup[@Name='Preferences']/"
        "FCParamGroup[@Name='General']/FCText[@Name='AutoloadModule']"
    )
    if current is None:
        current = verified.find(
            "./FCParamGroup[@Name='BaseApp']/FCParamGroup[@Name='Preferences']/"
            "FCParamGroup[@Name='General']/FCString[@Name='AutoloadModule']"
        )
    if current is None or current.text != workbench:
        raise RuntimeError("FreeCAD's startup workbench preference could not be verified.")
    return user_cfg


def default_user_config() -> Path:
    appdata = os.environ.get("APPDATA")
    if appdata:
        return Path(appdata) / "FreeCAD" / "user.cfg"
    return Path.home() / "AppData" / "Roaming" / "FreeCAD" / "user.cfg"


def required_package_files(repo: Path) -> tuple[Path, ...]:
    """Return every source file required for a usable installed FreeCAD assistant."""
    workbench_source = repo / "adapters" / "freecad" / "NextAIWorkbench"
    shared_ai_source = repo / "adapters" / "nextcad-ai" / "NextAI" / "next_ai"
    knowledge_source = repo / "adapters" / "nextcad-ai" / "NextAI" / "knowledge_packs"
    universal_host_source = repo / "adapters" / "universal-host"
    return (
        workbench_source / "Init.py",
        workbench_source / "InitGui.py",
        workbench_source / "nextai_panel.py",
        workbench_source / "workspace_observer.py",
        workbench_source / "floorplan_builder.py",
        workbench_source / "elevation_builder.py",
        shared_ai_source / "__init__.py",
        shared_ai_source / "ui.py",
        shared_ai_source / "provider.py",
        shared_ai_source / "response_parser.py",
        shared_ai_source / "freecad_tools.py",
        shared_ai_source / "tool_registry.py",
        shared_ai_source / "floorplan_contract.py",
        knowledge_source / "skills" / "residential-floor-plan" / "SKILL.md",
        knowledge_source / "skills" / "architectural-design" / "SKILL.md",
        universal_host_source / "nextai_host_core.py",
        universal_host_source / "host_version_support.py",
        universal_host_source / "live_workspace.py",
        universal_host_source / "workspace_publisher.py",
        universal_host_source / "floorplan_contract.py",
        universal_host_source / "design_intake.py",
        universal_host_source / "building_level_stack.py",
        universal_host_source / "staircase_design.py",
    )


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

    required = required_package_files(repo)
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise SystemExit("NextAI FreeCAD package is incomplete: " + ", ".join(missing))

    workbench_dest = mod_root / "NextAIWorkbench"
    workbench_dest.mkdir(parents=True, exist_ok=True)
    shutil.copytree(workbench_source, workbench_dest, dirs_exist_ok=True)
    shutil.copytree(shared_ai_source, workbench_dest / "next_ai", dirs_exist_ok=True)
    shutil.copytree(knowledge_source, workbench_dest / "knowledge_packs", dirs_exist_ok=True)
    shutil.copytree(universal_host_source, workbench_dest / "universal-host", dirs_exist_ok=True)

    config_path = set_startup_workbench(default_user_config())
    print("NEXTAI_FREECAD_WORKBENCH_INSTALL=PASS")
    print(f"WORKBENCH_PATH={workbench_dest}")
    print(f"FREECAD_USER_CONFIG={config_path}")
    print("NEXTAI_FREECAD_AUTOSTART=PASS")
    print("HOST=FreeCAD")
    print("HOST_CORE_INSTALL=PASS")
    print("VERSION_GATE=FREECAD_PYTHON_3_10_PLUS")
    print("OPERATING_SYSTEM=Windows")
    print("MODEL_ENDPOINT=http://127.0.0.1:8001/v1/chat/completions")
    print("NextAI is now the startup workbench and its native dock opens automatically on the next FreeCAD launch.")
    print("The local NextAI model runtime must be installed separately.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
