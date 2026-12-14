# NextAI universal host pilot

This branch introduces the first code-level foundation for connecting one NextAI model to multiple native CAD/BIM hosts.

## What is in this pilot

- `nextai_host_core.py`: common host identity, capability registry and host-neutral action-plan validation.
- `broker.py`: loopback-only local broker with a bearer-token boundary, connector registration, approved-plan routing and execution-result endpoints.
- `adapters/autocad`: AutoCAD managed .NET add-in prototype, dockable PaletteSet, host detection, drawing inspection, and a confirmed native line/layer operation (`autocad.inspect_drawing`, `autocad.create_line`).
- `adapters/revit`: Revit .NET add-in prototype, dockable pane, ExternalEvent dispatch, project inspection and a transaction-backed native wall operation (`revit.inspect_project`, `revit.create_wall`).
- `adapters/freecad`: standalone FreeCAD Python Workbench, dock panel, native document inspection, and parametric box/line operations (`freecad.inspect_document`, `freecad.create_box`, `freecad.create_line`).
- All connector identities include host ID, host/product version, adapter version, API version and operating system. A connector self-identifies from inside the actual application; filename extensions and executable-name guesses are not treated as proof of the active host.

## Local protocol

Start the broker after installing NextAI and creating a per-user token of at least 32 random characters:

```powershell
$env:NEXTAI_BROKER_TOKEN = "<per-user-random-token>"
python adapters/universal-host/broker.py
```

The broker binds only to `127.0.0.1:8020`. Native connectors register at `POST /v1/hosts/register` using the token stored at `%LOCALAPPDATA%\NextAI\broker.token`. The local model runtime remains a separate process on its existing loopback inference port. No remote API or LAN listener is introduced.

## Build and install notes

### AutoCAD

```powershell
dotnet build adapters/autocad/NextAI.AutoCAD/NextAI.AutoCAD.csproj -p:AutoCADYear=2027
```

- AutoCAD 2027 uses .NET 10.
- AutoCAD 2025/2026 use .NET 8.
- AutoCAD 2024 and earlier require separate .NET Framework 4.8 compatibility builds and need their own source/build verification before support is advertised.
- Set `AutoCADInstallDir` to the exact release's managed API directory.

### Revit

```powershell
dotnet build adapters/revit/NextAI.Revit/NextAI.Revit.csproj -p:RevitYear=2027
```

- Revit 2027 uses .NET 10.
- Revit 2025/2026 use .NET 8.
- Revit 2024 is a separate .NET Framework 4.8 target.
- Set `RevitInstallDir` to the exact installed release directory. Each release must be built and tested against its matching RevitAPI assemblies.
- The modeless dockable pane invokes native model changes through Revit's ExternalEvent and Transaction APIs. No Revit document change is made from a background thread.

### FreeCAD

Install the files under FreeCAD's user Mod directory as a `NextAIWorkbench` folder, with the shared host SDK installed at `%LOCALAPPDATA%\NextAI\adapters\universal-host`. Restart FreeCAD and select the NextAI workbench. The connector uses FreeCAD's Python API and document transactions.

## Honest release status

These are source-level pilot implementations, not released or commercially supported connectors. The C# projects require the corresponding Autodesk SDK assemblies and must be compiled on Windows with the installed application version. FreeCAD code requires execution in a real FreeCAD process. The local broker is a prototype and is not yet bundled into the NextAI installer or automatically started by the existing model runtime.

The shared model does not need separate training per host. It must emit the shared action-plan schema and choose a tool that the connected host advertises. Each adapter is responsible for translating that tool into its host's native API and returning an execution receipt. Real host acceptance tests, version matrices, installer integration, action polling and model-to-broker orchestration remain release gates.
