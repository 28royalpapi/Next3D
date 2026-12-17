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

The host-specific engineering/API vocabulary is recorded in adapters/universal-host/HOST_OPERATION_PROFILES.v1.json and injected into the shared .NET designer's local-model system context:
- AutoCAD is DWG drafting through the AutoCAD Managed .NET API: Document/Database, Editor, Model Space/Paper Space, UCS/WCS, layers, polylines, blocks, text and dimensions.
- Standalone FreeCAD is document/parametric CAD through its embedded Python interpreter, native Workbench/Combo View/Model tree/Property editor, Part, Sketcher, PartDesign, Draft and Arch. It uses the Qt/PySide runtime bundled by the installed FreeCAD release.
- Revit is semantic BIM through RevitAPI/RevitAPIUI, Levels, Families/Types, Walls, Rooms, hosted FamilyInstances, Properties and schedules. Model writes are dispatched with ExternalEvent into a Revit Transaction.
- BIMCraft is its own Rust BIM command engine and existing Assistant palette. Its MCP server version/protocol and live list_commands catalogue are authoritative; NextAI must not guess command IDs or schemas.

These four interfaces intentionally do not share native commands or object semantics. The common layer standardises conversation, requirements, previews, approvals and receipts; each host adapter is responsible for translating that typed intent into its own native document model.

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

### Windows host release compatibility

The version policy is implemented in adapters/universal-host/host_version_support.py and adapters/universal-host/HOST_VERSION_COMPATIBILITY.v1.json. The resolver reports the runtime and compatibility tier; it does not mark a year released without its own native acceptance test.

| Application | Version/update targets | Runtime / compatibility rule |
|---|---|---|
| AutoCAD | 2014 | .NET Framework 4.0; separate legacy connector |\n| AutoCAD | 2015–2016 | .NET Framework 4.5; separate legacy connector |\n| AutoCAD | 2017–2018 | .NET Framework 4.6; separate legacy connector |\n| AutoCAD | 2019–2020 | .NET Framework 4.7; separate legacy connector |\n| AutoCAD | 2021–2024 | .NET Framework 4.8; build against that exact year's API DLLs |
| AutoCAD | 2014–2020 | Separate legacy adapter needed: .NET Framework 4.0 (2014), 4.5 (2015–2016), 4.6 (2017–2019), 4.7 (2020) |
| AutoCAD | 2025 | Before Update 1.4: .NET 8. Update 1.4+: .NET 10 |
| AutoCAD | 2026 | Through Update 1.1: .NET 8. Update 1.2+: .NET 10. The update level must be known |
| AutoCAD | 2027 | .NET 10 |
| Revit | 2014 | .NET Framework 4.0; separate legacy connector |\n| Revit | 2015–2016 | .NET Framework 4.5; separate legacy connector |\n| Revit | 2017–2018 | .NET Framework 4.5.2; separate legacy connector |\n| Revit | 2019 | .NET Framework 4.7; separate legacy connector |\n| Revit | 2020 | .NET Framework 4.7.2; separate legacy connector |\n| Revit | 2021–2024 | .NET Framework 4.8; compile against matching RevitAPI and RevitAPIUI assemblies |
| Revit | 2025 | Before 2025.5: .NET 8. 2025.5+: .NET 10 |
| Revit | 2026 | Before 2026.5: .NET 8. 2026.5+: .NET 10 |
| Revit | 2027 | .NET 10 |
| FreeCAD | 0.21.x, 1.0.x, 1.1.x, 26.3+ | Embedded Python 3.10+; probe Qt/PySide, Arch and Draft APIs |
| BIMCraft | Pinned release tag v1.0.0-pre.1 (MCP serverInfo.version 0.12.0) | Require supported MCP protocol and live tool catalogue; version alone does not guarantee command availability |

AutoCAD and Revit 2014–2020 now have separate legacy connector source projects using the framework generations shown above; the modern shared WPF projects remain limited to 2021–2027. These legacy projects are built against the installed native API DLLs and are still subject to per-version SDK compilation and in-app acceptance. AutoCAD before 2014 and Revit before 2014 require separate older API adapters.

The Windows builder scans AutoCAD and Revit 2014–2027 and skips years that are not installed. It checks the installed native API assemblies before compiling. AutoCAD and Revit 2014–2020 use separate .NET Framework legacy projects and small native panels; 2021–2027 use the shared modern workspace. The legacy panels currently implement only their first native operation slice and do not yet have feature parity with the modern workspaces. All versions remain prototypes until the matching installed host/SDK builds and in-app acceptance pass. For update levels whose .NET generation differs within one product year, choose the matching runtime explicitly:

    .\scripts\build-nextai-windows-addins.ps1 -AutoCAD2025Runtime net10 -AutoCAD2026Runtime net10 -Revit2025Runtime net10 -Revit2026Runtime net10

Use net10 for AutoCAD 2025 Update 1.4+, AutoCAD 2026 Update 1.2+, and Revit 2025.5/2026.5+. The default values for these ambiguous updates are intentionally not guessed; the build script requires the version-specific option when those years are installed.


### Standalone FreeCAD

After installing FreeCAD, run from a checked-out Next3D working directory:

```powershell
python scripts/install-nextai-freecad-workbench.py "$env:APPDATA\FreeCAD\Mod"
```

FreeCAD's user Mod path varies by installed release/profile; use the actual user Mod folder if it differs. The installer sets **NextAI** as the startup workbench and writes a backup of the previous `user.cfg`; the native NextAI dock opens automatically on the next FreeCAD launch. The local NextAI model runtime is installed separately; the workbench installer copies the connector, shared agent and knowledge, not a model binary.

The current standalone workbench compatibility gate targets FreeCAD 0.21.x, 1.0.x, 1.1.x and 26.3+ when the embedded Python runtime is **3.10 or later**. FreeCAD 0.21 builds that still embed Python 3.8 are intentionally refused by this shared agent; they need a separate legacy Python agent port. The workbench detects PySide/PySide2/PySide6 at runtime and advertises BIM/annotation actions only where the installed Arch and Draft APIs are present. Each supported release still needs its own live model, undo, save and reopen test.

### BIMCraft

Use the pinned BIMCraft source preparation in scripts/apply-source-patches.sh. The native Assistant remains the panel and the Rust command registry remains the only write path. The source patch opens Next AI as the active Assistant tab beside Project Browser on project startup. The provider migration script must finish with the local endpoint 127.0.0.1:8001, alias next3d-nextai, and no remote fallback.

The public MCP adapter is version-gated to BIMCraft 1.0.0-pre.1 or later. On connection it verifies serverInfo.version, the negotiated MCP protocol and required tools (desktop_context, inspect_model, list_commands, query_elements and script). It then discovers exact BIM operations from the live command list. An older BIMCraft release with no compatible public MCP surface is not silently assumed compatible; it needs a version-specific connector.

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
