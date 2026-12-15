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

The installer detects AutoCAD and Revit versions from 2014 through 2027 and builds the matching native add-in against that exact installation's API DLLs. AutoCAD/Revit 2014–2020 use separate .NET Framework legacy projects; 2021–2027 use the current projects. Autodesk API DLLs are proprietary, so they are not bundled by NextAI. For 2025/2026, the installer reads the installed application build metadata and selects the matching .NET 8 or .NET 10 add-in target automatically. Explicit runtime parameters remain available for custom/portable installations.

BIMCraft must already be installed and open with its MCP bridge enabled. Its existing Assistant palette is branded Next AI and is patched to open as the active tab beside Project Browser. Put `bimcraft-cli.exe` on PATH or set `BIMCRAFT_CLI` to its full path.

## Model and runtime

The standalone model weighs 663,231,456 bytes across the Q4_K_M language model and Q8_0 vision projector. The accompanying Windows runtime includes llama-server.exe and supporting files, so it is larger than the model-only download.

The assistant starts its local model at 127.0.0.1:8001. It does not use cloud inference fallback.

## Automatic in-application appearance

- AutoCAD AppBundles use `LoadOnAutoCADStartup` so the native PaletteSet appears when AutoCAD launches.
- Revit `.addin` manifests register the application at startup and show the dockable pane on Revit's first idle event.
- FreeCAD's installer selects NextAI as the startup workbench; the workbench opens its dock after the GUI starts.
- BIMCraft uses its own Assistant palette, with Next AI as the active tab on project startup.

The user should not need to search for a command or open a workbench manually after installation. The `NEXTAI` command / Revit ribbon launcher remain fallback access paths.

## Important support status

The connectors and install kit are source/build candidates until each installed host/version passes its own live acceptance tests. A queued plan is not a native-operation success receipt. A connector writes a receipt only after its host reports the result; save/reopen remains a separate acceptance check.
