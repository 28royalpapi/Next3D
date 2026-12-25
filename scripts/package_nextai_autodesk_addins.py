#!/usr/bin/env python3
"""Package compiled NextAI AutoCAD and Revit add-ins in Autodesk-native formats."""
from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import sys
import xml.etree.ElementTree as ET

AUTOCAD_SERIES = {
    "2014": "R19.1", "2015": "R20.0", "2016": "R20.1", "2017": "R21.0",
    "2018": "R22.0", "2019": "R23.0", "2020": "R23.1", "2021": "R24.0",
    "2022": "R24.1", "2023": "R24.2", "2024": "R24.3", "2025": "R25.0",
    "2026": "R25.1", "2027": "R26.0",
}
AUTOCAD_RUNTIMES = {
    "2014": {"net40"},
    "2015": {"net45"},
    "2016": {"net45"},
    "2017": {"net46"},
    "2018": {"net46"},
    "2019": {"net47"},
    "2020": {"net47"},
    **{str(year): {"net48"} for year in range(2021, 2025)},
    "2025": {"net8", "net10"},
    "2026": {"net8", "net10"},
    "2027": {"net10"},
}
REVIT_RUNTIMES = {
    "2014": {"net40"},
    "2015": {"net45"},
    "2016": {"net452"},
    "2017": {"net452"},
    "2018": {"net452"},
    "2019": {"net47"},
    "2020": {"net472"},
    **{str(year): {"net48"} for year in range(2021, 2025)},
    "2025": {"net8", "net10"},
    "2026": {"net8", "net10"},
    "2027": {"net10"},
}
ALL_RUNTIMES = {
    "net40", "net45", "net46", "net47", "net452", "net472",
    "net48", "net8", "net10",
}
APP_BUNDLE_PRODUCT = "{D5C201D3-6F48-4AA7-9F4B-6D61B2C1A101}"
APP_BUNDLE_UPGRADE = "{D5C201D3-6F48-4AA7-9F4B-6D61B2C1A102}"
REVIT_ADDIN_ID = "84E64F74-0D20-4F48-9316-9A6DB6B9C2D1"


# Autodesk API assemblies are runtime-owned by the user's installed host.
# They are reference-only at compile time and must never be copied into the
# NextAI installer, even if a NuGet package marks one as copy-local.
HOST_API_ASSEMBLIES = {
    "accoremgd.dll", "acdbmgd.dll", "acmgd.dll", "adcui.dll", "adwindows.dll",
    "revitapi.dll", "revitapiui.dll",
}


def copy_managed_output(assembly: Path, target_dir: Path) -> Path:
    assembly = assembly.expanduser().resolve()
    if not assembly.is_file() or assembly.suffix.lower() != ".dll":
        raise FileNotFoundError(f"Compiled add-in DLL does not exist: {assembly}")
    target_dir.mkdir(parents=True, exist_ok=True)
    for candidate in assembly.parent.iterdir():
        if not candidate.is_file() or candidate.suffix.lower() not in {".dll", ".json"}:
            continue
        if candidate.name.casefold() in HOST_API_ASSEMBLIES:
            continue
        shutil.copy2(candidate, target_dir / candidate.name)
    copied = target_dir / assembly.name
    if not copied.is_file():
        shutil.copy2(assembly, copied)
    bundled_host_apis = sorted(
        item.name for item in target_dir.iterdir()
        if item.is_file() and item.name.casefold() in HOST_API_ASSEMBLIES
    )
    if bundled_host_apis:
        raise RuntimeError(
            "Autodesk host API assemblies must be supplied by the installed product, not NextAI: "
            + ", ".join(bundled_host_apis)
        )
    return copied.resolve()


def build_autocad_bundle(assembly: Path, destination: Path, year: str, runtime: str) -> Path:
    if year not in AUTOCAD_SERIES or runtime not in AUTOCAD_RUNTIMES.get(year, set()):
        raise ValueError(f"Unsupported AutoCAD target: {year}/{runtime}")
    bundle = destination / "AutoCAD" / year / runtime / "NextAI.bundle"
    content_dir = bundle / "Contents" / "Windows" / year / runtime
    dll = copy_managed_output(assembly, content_dir)
    module_name = f"./Contents/Windows/{year}/{runtime}/{dll.name}"

    package = ET.Element("ApplicationPackage", {
        "SchemaVersion": "1.0",
        "AutodeskProduct": "AutoCAD",
        "Name": "NextAI",
        "AppVersion": "0.1.0",
        "ProductCode": APP_BUNDLE_PRODUCT,
        "UpgradeCode": APP_BUNDLE_UPGRADE,
    })
    ET.SubElement(package, "CompanyDetails", {
        "Name": "Next3D",
        "Url": "https://github.com/28royalpapi/Next3D",
    })
    components = ET.SubElement(package, "Components")
    ET.SubElement(components, "RuntimeRequirements", {
        "OS": "Win64",
        "Platform": "AutoCAD",
        "SeriesMin": AUTOCAD_SERIES[year],
        "SeriesMax": AUTOCAD_SERIES[year],
    })
    entry = ET.SubElement(components, "ComponentEntry", {
        "AppName": "NextAI",
        "AppDescription": f"Local NextAI engineering workspace for AutoCAD {year}.",
        "ModuleName": module_name,
        "LoadReasons": "LoadOnAutoCADStartup",
    })
    commands = ET.SubElement(entry, "Commands", {"GroupName": "NEXTAI"})
    ET.SubElement(commands, "Command", {"Global": "NEXTAI", "Local": "NEXTAI"})
    ET.indent(package, space="  ")
    manifest = bundle / "PackageContents.xml"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(package).write(manifest, encoding="utf-8", xml_declaration=True)

    parsed = ET.parse(manifest).getroot()
    component = parsed.find("./Components/ComponentEntry")
    if component is None:
        raise RuntimeError("AutoCAD AppBundle manifest has no ComponentEntry.")
    module_path = component.attrib["ModuleName"].removeprefix("./")
    if not (bundle / module_path).is_file():
        raise RuntimeError("AutoCAD AppBundle manifest points to a missing module.")
    return bundle


def build_revit_addin(assembly: Path, destination: Path, year: str, runtime: str) -> Path:
    if runtime not in REVIT_RUNTIMES.get(year, set()):
        raise ValueError(f"Unsupported Revit target: {year}/{runtime}")
    addins_root = destination / "Revit" / year / runtime / "Addins"
    install_dir = addins_root / f"NextAI-{runtime}"
    dll = copy_managed_output(assembly, install_dir)
    root = ET.Element("RevitAddIns")
    addin = ET.SubElement(root, "AddIn", {"Type": "Application"})
    for tag, value in (
        ("Name", "NextAI"),
        ("Assembly", str(dll)),
        ("AddInId", REVIT_ADDIN_ID),
        ("FullClassName", (
            "NextAI.Revit.Legacy.NextAILegacyApplication"
            if int(year) <= 2020 else "NextAI.Revit.NextAIApplication"
        )),
        ("VendorId", "N3DX"),
        ("VendorDescription", "Next3D local engineering AI workspace"),
    ):
        ET.SubElement(addin, tag).text = value
    ET.indent(root, space="  ")
    manifest = addins_root / f"NextAI-{runtime}.addin"
    manifest.parent.mkdir(parents=True, exist_ok=True)
    ET.ElementTree(root).write(manifest, encoding="utf-8", xml_declaration=True)
    parsed = ET.parse(manifest).getroot()
    assembly_path = parsed.findtext("./AddIn/Assembly")
    if not assembly_path or not Path(assembly_path).is_file():
        raise RuntimeError("Revit .addin manifest points to a missing assembly.")
    return addins_root


def install_autocad_bundle(bundle: Path, year: str, runtime: str) -> Path:
    if runtime not in AUTOCAD_RUNTIMES.get(year, set()):
        raise ValueError(f"Unsupported AutoCAD target: {year}/{runtime}")
    import os
    appdata = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming")))
    plugins = appdata / "Autodesk" / "ApplicationPlugins"
    target = plugins / f"NextAI-{year}-{runtime}.bundle"
    plugins.mkdir(parents=True, exist_ok=True)
    for sibling in plugins.glob(f"NextAI-{year}-*.bundle"):
        if sibling != target and sibling.is_dir():
            shutil.rmtree(sibling)
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(bundle, target)
    return target


def install_revit_addin(addins_root: Path, year: str, runtime: str) -> Path:
    if sys.platform != "win32":
        raise OSError("Direct Autodesk add-in installation is supported only on Windows.")
    if runtime not in REVIT_RUNTIMES.get(year, set()):
        raise ValueError(f"Unsupported Revit target: {year}/{runtime}")
    import os
    appdata = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming")))
    target = appdata / "Autodesk" / "Revit" / "Addins" / year
    target.mkdir(parents=True, exist_ok=True)
    source_manifest = addins_root / f"NextAI-{runtime}.addin"
    source_dir = addins_root / f"NextAI-{runtime}"
    if not source_manifest.is_file() or not source_dir.is_dir():
        raise FileNotFoundError("The Revit add-in package is incomplete.")
    for other_runtime in ALL_RUNTIMES - {runtime}:
        stale_manifest = target / f"NextAI-{other_runtime}.addin"
        stale_dir = target / f"NextAI-{other_runtime}"
        if stale_manifest.exists():
            stale_manifest.unlink()
        if stale_dir.exists():
            shutil.rmtree(stale_dir)
    shutil.copytree(source_dir, target / source_dir.name, dirs_exist_ok=True)
    installed_manifest = target / source_manifest.name
    shutil.copy2(source_manifest, installed_manifest)
    root = ET.parse(installed_manifest).getroot()
    assembly_candidates = (
        target / source_dir.name / "NextAI.Revit.Legacy.dll",
        target / source_dir.name / "NextAI.Revit.dll",
    )
    installed_assembly = next((item for item in assembly_candidates if item.is_file()), None)
    if installed_assembly is None:
        raise FileNotFoundError("The installed Revit add-in assembly is missing.")
    root.find("./AddIn/Assembly").text = str(installed_assembly.resolve())
    ET.indent(root, space="  ")
    ET.ElementTree(root).write(installed_manifest, encoding="utf-8", xml_declaration=True)
    return target


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", required=True, choices=("autocad", "revit"))
    years = sorted(set(AUTOCAD_RUNTIMES) | set(REVIT_RUNTIMES))
    parser.add_argument("--year", required=True, choices=years)
    parser.add_argument("--runtime", required=True, choices=sorted(ALL_RUNTIMES))
    parser.add_argument("--assembly", required=True, type=Path)
    parser.add_argument("--destination-root", required=True, type=Path)
    parser.add_argument("--install", action="store_true")
    args = parser.parse_args(argv)
    matrix = AUTOCAD_RUNTIMES if args.host == "autocad" else REVIT_RUNTIMES
    if args.runtime not in matrix.get(args.year, set()):
        parser.error(f"{args.host} {args.year} does not support runtime {args.runtime} in this package matrix.")
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.host == "autocad":
        package = build_autocad_bundle(args.assembly, args.destination_root, args.year, args.runtime)
        print(f"AUTOCAD_APPBUNDLE={package}")
        if args.install:
            print(f"AUTOCAD_INSTALLED={install_autocad_bundle(package, args.year, args.runtime)}")
    else:
        package = build_revit_addin(args.assembly, args.destination_root, args.year, args.runtime)
        print(f"REVIT_ADDINS_PACKAGE={package}")
        if args.install:
            print(f"REVIT_INSTALLED={install_revit_addin(package, args.year, args.runtime)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
