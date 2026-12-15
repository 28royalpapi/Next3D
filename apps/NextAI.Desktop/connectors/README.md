# NextAI standalone Windows connector kit

The NextAI desktop application and the local 6,000-step model are separate from Next3D.

## Included native connectors

- **AutoCAD:** native .NET AppBundle/PaletteSet adapter and DWG transaction builder.
- **Revit:** native .NET add-in, DockablePane and ExternalEvent builder for Walls, Rooms and Room Tags.
- **FreeCAD:** standalone Python/Qt Workbench, native Arch/Draft builder and local approved-operation queue.
- **BIMCraft:** local MCP connector in NextAI.exe; it discovers the open BIMCraft desktop's live commands, checks parameter schemas, dry-runs approved batches and records receipts.

## Install connectors

Run PowerShell from this folder:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\Install-NextAI-Connectors.ps1
```

The script installs the FreeCAD Workbench in the current Windows user's FreeCAD Mod directory. If AutoCAD/Revit are installed, it builds their add-ins against those exact local API assemblies and installs the native manifests. Autodesk API DLLs are proprietary, so they are not bundled by NextAI. For 2025/2026, supply the correct runtime for the installed update level, e.g. `-AutoCAD2025Runtime net8` or `-Revit2026Runtime net10`.

BIMCraft must already be installed and open with its MCP bridge enabled. Put `bimcraft-cli.exe` on PATH or set `BIMCRAFT_CLI` to its full path.

## Model and runtime

The standalone model weighs 663,231,456 bytes across the Q4_K_M language model and Q8_0 vision projector. The accompanying Windows runtime includes llama-server.exe and supporting files, so it is larger than the model-only download.

The assistant starts its local model at 127.0.0.1:8001. It does not use cloud inference fallback.

## Important support status

The four connectors and install kit are prototypes until each installed host/version passes its own live acceptance tests. A queued plan is not a native-operation success receipt. A connector writes a receipt only after its host reports the result; save/reopen remains a separate acceptance check.
