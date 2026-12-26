# NextAI native connector kit — Windows

NextAI is a standalone Windows engineering assistant with its own local 6,000-step model runtime. The model remains on the Windows computer; it is not a phone download and it does not require cloud inference.

## Simple installation

1. Unzip the complete NextAI-Standalone-Windows folder.
2. Open NextAI.exe.
3. Select Install connectors. NextAI installs the adapters it detects for applications already installed on this computer.
4. Close and reopen the relevant CAD/BIM application. Its dedicated NextAI workspace is configured to appear automatically at application startup.

Customers do not need to install Python or the .NET SDK manually. When AutoCAD or Revit requires a connector build, the installer provisions private build tools under the user's local application-data folder and compiles against that application's own API assemblies. It does not redistribute Autodesk's proprietary DLLs or install system-wide SDKs. If Windows denies access to a protected Autodesk installation folder, the installer reports that permission issue rather than silently skipping the host.

## Supported native applications

- AutoCAD 2014–2027: native PaletteSet / AppBundle adapter; the palette is configured to load at startup.
- Revit 2014–2027: native dockable pane / ExternalEvent adapter; the pane is registered at startup and shown when Revit becomes idle.
- FreeCAD: NextAI Workbench files are installed in the user's normal FreeCAD Mod folder and AutoloadModule is set to NextAIWorkbench; the assistant dock is shown when FreeCAD opens.
- BIMCraft / Next BIM: its existing native Assistant palette is branded NextAI, restored as the active tab on project startup, and displays Designed by Yakub Muhammed Olajuwon plus the BIMCraft engine version. The standalone NextAI app detects a running BIMCraft desktop process and searches its install folders for the local CLI automatically.

AutoCAD and Revit API DLLs are read from the host installation itself because those Autodesk assemblies are proprietary. AutoCAD/Revit 2014–2020 use the separate legacy .NET Framework projects; newer hosts use the current projects. For 2025/2026 the installer reads installed build metadata and selects the matching .NET 8 or .NET 10 target automatically. The version-specific compile matrix has been checked against published API reference packages for AutoCAD/Revit 2015–2020; 2014 is compiled against the customer's locally installed API assemblies.

## Using the standalone assistant

NextAI automatically selects an open native host when a connector heartbeat is present. It also detects the BIMCraft desktop process before starting its local CLI bridge, so the BIMCraft connection does not depend on a pre-existing heartbeat. The model runs at 127.0.0.1:8001 with cloud fallback disabled.

The dedicated host panels identify the active application and show the exact credit Designed by Yakub Muhammed Olajuwon. Native commands remain typed and permission-controlled: NextAI proposes an operation, the user approves it, and the host connector performs the native edit and reports the result. A proposal is not treated as a successful edit until the native application confirms it.

## Acceptance status

The compact model's current structured-inference suite covers missing-dimension clarification, a dimensioned line, a Part box, twelve separately planned room rectangles, and twelve exact room labels. BIMCraft has also passed headless native wall/floor command and project save/reopen acceptance.

Legacy connector compilation against versioned API reference packages is not the same as loading every add-in in every licensed Autodesk desktop release. Live AutoCAD/Revit undo and save/reopen tests, actual customer-host installation, and the FreeCADCmd five-operation native save/reopen run remain separate release gates. Do not mark an application/year accepted until its own native receipt is available.
