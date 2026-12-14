# NextAI — four native Windows hosts

**Initial product scope: Windows only.** The four target applications are AutoCAD, Revit, standalone FreeCAD and BIMCraft (the application previously branded NextBIM). These are implementation targets; none is advertised as released support until the native host/version acceptance matrix passes.

## One NextAI, four native application interfaces

All four hosts use the same local NextAI model (alias next3d-nextai), the same conversational design intake, the same engineering knowledge packs and the same host-neutral floor-plan contract. The host connector does not need a separate language model:

- **AutoCAD:** a C#/.NET add-in with a dockable PaletteSet. An approved residential plan becomes editable DWG entities: wall-strip polylines, room outlines, MText labels, dimensions and layers. It is a CAD drawing, not a semantic BIM model.
- **Revit:** a C#/.NET add-in with a registered WPF dockable pane. Approved geometry becomes native Revit Wall elements and bounded Room elements, with Room Tags where the appropriate family/view is available. Modifications are marshalled through Revit ExternalEvent and native Transactions.
- **FreeCAD:** a standalone Python Workbench, reusing the existing reviewed NextAI agent and UI. The first floor-plan tool creates Arch Wall objects, Arch Spaces, a BuildingPart container and Draft labels/dimensions. The installer copies the shared agent and knowledge packs into FreeCAD's user Mod directory.
- **BIMCraft (formerly NextBIM):** Rust application with an existing native Assistant palette and command bridge. Rebrand that Assistant as Next AI; do not add a competing panel. It discovers exact command arguments with list_commands, inspects with inspect_model / query_elements, then executes the native commands via execute.

## Conversational floor-plan workflow

1. Detect the actual active application, product version and native document.
2. Inspect the current native project and its state; do not infer host from a file extension.
3. Ask for one missing design requirement at a time (building type, bungalow/duplex/storeys, room programme, master bedrooms, bathroom split, living spaces, special rooms, dimensions and scaled/schematic intent).
4. Carry confirmed answers forward; do not repeat answered questions.
5. If actual site/footprint dimensions are absent, ask whether the user accepts an explicitly unscaled schematic. Do not silently invent a site size or regulatory setback.
6. Generate an editable room layout proposal in the shared floor-plan contract (millimetres), check overlap and envelope limits, and draw a scaled schematic preview in the NextAI panel. The preview shows the envelope, room positions, names and proposed dimensions; it is not a raster plan or a substitute for native objects.
7. Show assumptions and seek explicit user approval. A declined proposal is discarded without changing the host document.
8. Translate the approved proposal into native objects inside the active application's own API and transaction model. The generated geometry appears in the native viewport/model and remains editable using the host's own tools.
9. Validate actual geometry and object relationships, report object IDs, dimensions/areas, warnings and save status.

The shared intake rules are in adapters/universal-host/design_intake.py; the versioned geometric contract and overlap checks are in adapters/universal-host/floorplan_contract.py.

## Local model endpoint

The NextAI llama.cpp runtime exposes the one bundled model at:

http://127.0.0.1:8001/v1/chat/completions

with model alias next3d-nextai. The .NET designer panel and existing FreeCAD provider use this endpoint directly. The BIMCraft local-provider migration in scripts/fix-nextbim-local-provider-type.py changes its local-only provider from its older Ollama port to 127.0.0.1:8001 and pins the same model alias. It does not require an API key and must not fall back to a remote provider.

## Build and install notes

### AutoCAD / Revit

The add-ins are built against the matching host application's installed API assemblies. Examples:

```powershell
dotnet build adapters/autocad/NextAI.AutoCAD/NextAI.AutoCAD.csproj -p:AutoCADYear=2027
dotnet build adapters/revit/NextAI.Revit/NextAI.Revit.csproj -p:RevitYear=2027
```

These source projects need the actual AutoCAD/Revit SDK DLLs in the configured installation directories. The shared WPF conversational workspace can be compiled independently with the .NET project under adapters/dotnet-workspace.

### AutoCAD / Revit Windows packaging and installation

Build and package the Autodesk host versions installed on the Windows machine:

    .\scripts\build-nextai-windows-addins.ps1

To install the detected add-ins into the current Windows user profile:

    .\scripts\build-nextai-windows-addins.ps1 -Install

The builder checks the installed Autodesk API DLLs, compiles against that installation, and creates native deployment formats: an AutoCAD NextAI.bundle with PackageContents.xml, and a Revit .addin manifest. It skips a missing application year and fails if an installation is present but its API assemblies are missing. Compiled assemblies and manifests are placed under dist/NextAI-Windows. The model/runtime is installed separately and is not copied by this add-in packager.

Runtime selection is version-sensitive:
- AutoCAD 2025.1.4 and later uses .NET 10; earlier 2025 builds use .NET 8. AutoCAD 2026 Update 1.2 and later uses .NET 10, while AutoCAD 2026 through Update 1.1 uses .NET 8; AutoCAD 2027 uses .NET 10.
- Revit 2025.5 and later and Revit 2026.5 and later use .NET 10; earlier 2025/2026 builds use .NET 8; Revit 2027 uses .NET 10.
- The script defaults to the latest .NET 10-compatible 2026 AutoCAD and 2025/2026 Revit builds. For older installed updates, specify -AutoCAD2025Runtime net8, -AutoCAD2026Runtime net8, -Revit2025Runtime net8, and/or -Revit2026Runtime net8.

The Revit add-in creates a NextAI ribbon tab and an Engineering Assistant launcher for its registered dockable pane. AutoCAD's AppBundle loads on the NEXTAI command. These are native application registration routes, not a separate NextAI desktop window.

The add-in projects intentionally target the supported 2025–2027 managed API/runtime matrix in this build path. Older AutoCAD/Revit .NET Framework 4.8 releases are not included in this package script.

### Standalone FreeCAD

After installing FreeCAD, run from a checked-out Next3D working directory:

```powershell
python scripts/install-nextai-freecad-workbench.py "$env:APPDATA\FreeCAD\Mod"
```

FreeCAD's user Mod path varies by installed release/profile; use the actual user Mod folder if it differs. Restart FreeCAD and select the **NextAI** workbench. The local NextAI model runtime is installed separately; the workbench installer copies the connector, shared agent and knowledge, not a model binary.

### BIMCraft

Use the pinned BIMCraft source preparation in scripts/apply-source-patches.sh. The native Assistant remains the panel and the Rust command registry remains the only write path. The provider migration script must finish with the local endpoint 127.0.0.1:8001, alias next3d-nextai, and no remote fallback.

## Honest first-slice limitations

- These are development prototypes; no actual Windows AutoCAD, Revit or standalone FreeCAD installation has yet passed the full end-to-end host acceptance matrix in this branch.
- The AutoCAD floor-plan slice creates true editable drafting entities, but not semantic Rooms or hosted BIM families.
- Revit creates Walls and Rooms, but this first slice does not yet create hosted Doors/Windows or Floor slabs. Room Tags depend on available tag types.
- The shared AutoCAD/Revit conversation panel currently creates one storey/level per approved plan. It refuses to present a single-level result as a complete multi-storey building; coordinated levels, stairs, vertical circulation and inter-storey validation are a later capability stage.
- Standalone FreeCAD creates native Arch walls/spaces and Draft annotations. Hosted Doors/Windows and full IFC semantics still need implementation and host-version acceptance.
- BIMCraft uses its live native command catalogue; the available commands and schemas must be discovered in the exact running build.
- All hosts still require real create/modify/undo/save/reopen and geometry acceptance tests on their supported Windows versions. Do not label a host released just because source compiles or its panel opens.

## Safety contract

The model does not execute its own source code, Python, shell or arbitrary macros. It returns a typed proposal, the user approves it, and a reviewed native connector performs it. High-impact changes need explicit confirmation. A failed operation must rollback or stop without leaving partial geometry. Engineering checks are evidence and assumptions, not professional certification or statutory approval.
