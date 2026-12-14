"""Resolve native host release/runtime compatibility before loading NextAI.

This policy is not a release acceptance claim. The exact SDK/API assemblies and the
running native application remain authoritative for each installed version.
"""
from __future__ import annotations
from dataclasses import asdict, dataclass
import re
from typing import Any


class HostVersionError(ValueError):
    """A host release cannot be handled by the current adapter family."""


@dataclass(frozen=True)
class Compatibility:
    host_id: str
    detected_version: str
    compatible: bool
    runtime: str | None
    sdk_family: str
    support_tier: str
    acceptance: str
    requires_runtime_selection: bool = False
    runtime_options: tuple[str, ...] = ()
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        value = asdict(self)
        value["runtime_options"] = list(self.runtime_options)
        value["notes"] = list(self.notes)
        return value


def version_parts(value: str) -> tuple[int, ...]:
    match = re.search(r"(?<!\d)(\d+(?:\.\d+){0,3})", str(value or ""))
    if not match:
        raise HostVersionError(f"Cannot parse host version: {value!r}")
    return tuple(int(part) for part in match.group(1).split("."))


def _result(host: str, version: str, runtime: str | None, sdk: str, tier: str, *,
            selection: bool = False, options: tuple[str, ...] = (),
            notes: tuple[str, ...] = ()) -> Compatibility:
    return Compatibility(host, str(version), True, runtime, sdk, tier,
                         "not_yet_native_host_accepted", selection, options, notes)


def resolve_autocad(version: str, update: str | None = None) -> Compatibility:
    raw = str(version)
    match = re.search(r"(20\d{2})", raw)
    year = int(match.group(1)) if match else int(version_parts(raw)[0])
    if year < 2021:
        legacy_frameworks = {
            2014: ".NET Framework 4.0",
            2015: ".NET Framework 4.5",
            2016: ".NET Framework 4.5",
            2017: ".NET Framework 4.6",
            2018: ".NET Framework 4.6",
            2019: ".NET Framework 4.6",
            2020: ".NET Framework 4.7",
        }
        required = legacy_frameworks.get(year, "a release-specific legacy framework")
        raise HostVersionError(
            f"AutoCAD {year} needs its own legacy adapter built for {required}; "
            "the current shared WPF add-in does not target that framework generation."
        )
    if year <= 2024:
        return _result(
            "autocad", raw, "net48", f"AutoCAD {year} SDK", "framework_compatibility_family",
            notes=("AutoCAD 2021–2024 use .NET Framework 4.8.",
                   "Build against the exact installed AutoCAD API DLLs.",
                   "Each year still needs native in-app acceptance."),
        )
    if year == 2025:
        if update is None and len(version_parts(raw)) > 1:
            update = ".".join(str(part) for part in version_parts(raw)[1:])
        if not update:
            return _result("autocad", raw, None, "AutoCAD 2025 SDK", "runtime_selection_required",
                selection=True, options=("net8", "net10"),
                notes=("AutoCAD 2025.1.4 and later uses .NET 10.", "Earlier AutoCAD 2025 builds use .NET 8.",
                       "Read the installed update level or choose the matching runtime."))
        runtime = "net10" if version_parts(update) >= (1, 4) else "net8"
        return _result("autocad", raw, runtime, "AutoCAD 2025 SDK", "current_managed_runtime",
                       notes=(f"Runtime selected from update level {update}.",))
    if year == 2026:
        if update is None and len(version_parts(raw)) > 1:
            update = ".".join(str(part) for part in version_parts(raw)[1:])
        if not update:
            return _result(
                "autocad", raw, None, "AutoCAD 2026 SDK", "runtime_selection_required",
                selection=True, options=("net8", "net10"),
                notes=("Update 1.2 and later uses .NET 10.",
                       "AutoCAD 2026 through Update 1.1 uses .NET 8.",
                       "Read the installed update level or choose the matching runtime."),
            )
        runtime = "net10" if version_parts(update) >= (1, 2) else "net8"
        return _result("autocad", raw, runtime, "AutoCAD 2026 SDK", "current_managed_runtime",
                       notes=(f"Runtime selected from update level {update}.",))
    if year == 2027:
        return _result("autocad", raw, "net10", "AutoCAD 2027 SDK", "current_managed_runtime")
    raise HostVersionError(f"AutoCAD {year} is newer than the current SDK/runtime matrix.")


def resolve_revit(version: str, update: str | None = None) -> Compatibility:
    raw = str(version)
    match = re.search(r"(20\d{2})", raw)
    year = int(match.group(1)) if match else int(version_parts(raw)[0])
    if year < 2021:
        raise HostVersionError("Revit before 2021 requires a separate legacy API/unit compatibility shim.")
    if year <= 2024:
        return _result("revit", raw, "net48", f"Revit {year} API", "framework_compatibility_family",
                       notes=("Compile against the matching RevitAPI.dll and RevitAPIUI.dll.",))
    if year in (2025, 2026):
        threshold = (5, 5) if year == 2025 else (6, 5)
        if update is None and len(version_parts(raw)) > 1:
            update = ".".join(str(part) for part in version_parts(raw)[1:])
        if not update:
            return _result(
                "revit", raw, None, f"Revit {year} API", "runtime_selection_required",
                selection=True, options=("net8", "net10"),
                notes=(f"Before update {threshold[0]}.{threshold[1]} uses .NET 8.",
                       f"Update {threshold[0]}.{threshold[1]} and later uses .NET 10.",
                       "Detect or select the installed update before building."),
            )
        runtime = "net10" if version_parts(update) >= threshold else "net8"
        return _result("revit", raw, runtime, f"Revit {year} API", "current_managed_runtime",
                       notes=(f"Runtime selected from update level {update}.",))
    if year == 2027:
        return _result("revit", raw, "net10", "Revit 2027 API", "current_managed_runtime")
    raise HostVersionError(f"Revit {year} is newer than the current SDK/runtime matrix.")


def resolve_freecad(version: str, python_version: str) -> Compatibility:
    release = version_parts(version)
    python = version_parts(python_version)
    supported = (
        (release[0] == 0 and release >= (0, 21) and release < (1,))
        or (release[0] == 1 and release < (2,))
        or (release[0] == 26 and release >= (26, 3))
    )
    if not supported:
        raise HostVersionError("Standalone NextAI requires FreeCAD 0.21+; older releases need a legacy Python/UI port.")
    if python < (3, 10):
        raise HostVersionError(f"FreeCAD {version} embeds Python {python_version}; NextAI requires Python 3.10+.")
    return _result(
        "freecad", str(version), "embedded-python", "FreeCAD Python/Arch/Draft API",
        "feature_probed_python_addon",
        notes=("Select PySide/PySide2/PySide6 at runtime.",
               "Probe Arch, Draft, transaction and geometry APIs before advertising tools.",
               "Each release still needs save/reopen acceptance."),
    )


def resolve_bimcraft(version: str, protocol_version: str, tools: list[str] | tuple[str, ...]) -> Compatibility:
    # The pinned BIMCraft desktop release is labelled 1.0.0-pre.1, but its
    # actual Rust Cargo package/serverInfo version is 0.12.0. Gate against
    # the version the MCP server really reports, then validate protocol/tools.
    if version_parts(version) < (0, 12, 0):
        raise HostVersionError("BIMCraft MCP 0.12.0 or later is required for the pinned desktop bridge.")
    if protocol_version not in {"2025-06-18", "2025-03-26", "2024-11-05"}:
        raise HostVersionError(f"Unsupported BIMCraft MCP protocol: {protocol_version}")
    required = {"inspect_model", "list_commands", "query_elements", "script"}
    missing = sorted(required - set(tools))
    if missing:
        raise HostVersionError(f"BIMCraft MCP is missing required tools: {missing}")
    return _result(
        "bimcraft", str(version), "rust-native-mcp", "BIMCraft local MCP/command API",
        "live_protocol_and_capability_probed",
        notes=("The live command catalogue is authoritative for individual BIM operations.",
               "Do not infer command availability from product version alone."),
    )
