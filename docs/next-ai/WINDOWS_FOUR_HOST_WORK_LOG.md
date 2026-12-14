# NextAI Windows four-host implementation work log

**Date:** 14 December 2026  
**Repository:** 28royalpapi/Next3D  
**Branch:** nextai-windows-four-host-floorplan  
**Base revision reviewed:** 360045e0623befec6ef936a7a456241e946b5f6c

## Objective

One local NextAI model and one shared engineering conversation workflow, exposed through each application's own native interface on Windows: AutoCAD, Revit, standalone FreeCAD and BIMCraft (formerly NextBIM).

The shared workflow is requirements intake one question at a time, persistence of confirmed answers, a proposed preview, explicit approval and typed native edits in the active application. Model-generated source code, arbitrary macros and remote API fallbacks are not execution routes.

## Work completed in this change

### Autodesk packaging and registration
- Added scripts/package_nextai_autodesk_addins.py.
- Added scripts/build-nextai-windows-addins.ps1.
- The package helper writes an AutoCAD AppBundle with PackageContents.xml and a command-invocation entry for NEXTAI.
- It writes a Revit .addin manifest that points to NextAI.Revit.NextAIApplication.
- The Windows build script checks the Autodesk installation directory and native API DLLs before compiling against that installation, packages detected supported versions, and supports optional per-user installation.
- Runtime-specific package copies are separated so a .NET 8 add-in is not inadvertently loaded by a .NET 10 host.

### Native workspace access
- Revit now adds a NextAI ribbon tab and an Engineering Assistant launcher button that opens the registered dockable pane.
- Standalone FreeCAD now registers NextAI_ShowWorkspace, the command already referenced by its workbench menu and toolbar.
- The shared FreeCAD agent UI identifies the active host rather than always labelling it NextCAD.

### BIMCraft public agent interface
- Verified that the exact BIMCraft commit pinned in this repository includes apps/bimcraft-cli/src/mcp.rs.
- Added adapters/bimcraft/mcp_client.py using BIMCraft's documented local MCP-over-stdio path through bimcraft-cli mcp --connect.
- This attaches to the model open in the BIMCraft desktop window; it does not create or replace the user's project.
- The connector discovers the advertised tools and live command catalogue, constructs an atomic command batch from discovered IDs, requests a dry-run, and executes only after caller approval.
- Direct generic execute/script writes and project lifecycle operations are blocked by the adapter.

### Runtime compatibility
- AutoCAD 2025.1.4 and later and AutoCAD 2026 Update 1.2 and later use .NET 10; earlier 2025/2026 builds use .NET 8. AutoCAD 2027 uses .NET 10.
- Revit 2025.5 and 2026.5 use .NET 10; earlier 2025/2026 builds use .NET 8. Revit 2027 uses .NET 10.
- The Autodesk projects now accept the matching runtime as an explicit build property.
- The Windows workflow now installs both .NET SDK lines, checks the PowerShell build script syntax, and compiles the BIMCraft MCP and packaging Python sources.

## Current first-slice floor-plan results and limits

| Host | Native result | Limits still in first slice |
|---|---|---|
| AutoCAD | Editable DWG wall/partition polylines, room outlines, labels, dimensions and layers | Drafting geometry, not semantic BIM Rooms; no hosted doors/windows or slab yet |
| Revit | Native Wall and Room elements; room tags where a compatible tag family/view exists | No hosted doors/windows or floor slab yet; one level per proposal |
| Standalone FreeCAD | Arch walls/spaces, BuildingPart container and Draft annotations | Hosted doors/windows and fully validated IFC relationships pending |
| BIMCraft | Native commands against the open BIMCraft model, using the app's assistant path and the public MCP bridge | Actual available tools and parameter schemas must be discovered in the user's installed build |

The shared AutoCAD/Revit workspace deliberately rejects openings and multi-storey plans rather than presenting them as complete. The current approved floor-plan slice is a single level.

## Public native API paths checked

- AutoCAD: Autodesk Managed .NET API for database entities, command/document context and transactions; the AppBundle PackageContents.xml is the native deployment format.
- Revit: Revit .NET API using IExternalApplication, IExternalCommand, a WPF dockable pane and ExternalEvent; the .addin manifest is the native registration format.
- FreeCAD: embedded Python API with FreeCAD, FreeCADGui, Draft and Arch modules; the standalone NextAI Workbench is its native UI surface.
- BIMCraft: the pinned upstream includes the Rust command engine and local MCP server. The agent API connection is bimcraft-cli mcp --connect to the currently open desktop project, protected by BIMCraft's local bridge token.

## Verification status — source tests are not host acceptance

The latest NextAI-specific Windows workflow run **49278322992** passed on commit **357c16a1ae9d7603fa5c8c052086ae5d1f216c9c**:
- **51 unit/source-contract tests passed**.
- Python agent, standalone FreeCAD workbench, BIMCraft MCP client and packaging helper compiled.
- Host matrix, adapter registry and AutoCAD/Revit/.NET project XML validated.
- Shared WPF workspace built on a Windows 2025 runner with **0 warnings and 0 errors**.
- Windows PowerShell Autodesk build/installation script parsed successfully.

Workflow: https://github.com/28royalpapi/Next3D/actions/runs/49278322992

The earlier failed run 49277662554 had one incorrect test assertion (it treated the Revit .addin Type attribute as a child element). That test was corrected; run 49278002654 passed 51 tests and its Windows job. The current run above additionally covers the AutoCAD 2025.1.4 .NET 10 runtime mapping.

These checks verify source contracts, helper manifests and the shared WPF panel. They do not compile the Autodesk adapters against licensed SDKs installed on a user's PC, nor execute any of the four desktop applications.

Not yet demonstrated:
- The new AutoCAD/Revit add-in assemblies have not been compiled against the actual installed Autodesk SDK DLLs in this environment or loaded in the real applications.
- Standalone FreeCAD and BIMCraft have not been executed in a real Windows desktop installation here.
- A source test or shared WPF compile does not prove that an installed host accepts the plug-in.

## Required release acceptance

For every supported Windows host version:
1. Install the matching host package and the separate local model runtime; verify inference only at 127.0.0.1:8001 using model alias next3d-nextai.
2. Open a blank test project and an existing project; verify correct host and document identity in the native workspace.
3. Request a floor plan; confirm only unanswered requirements are requested, then inspect the preview and assumptions.
4. Decline the proposal and verify that no native objects are created.
5. Approve a proposal and verify editable host objects, dimensions/areas, room boundaries, IDs and an execution receipt.
6. Exercise native undo, save, close and reopen; verify the geometry and relationships persist.
7. Submit an invalid proposal and verify rollback/no partial geometry.

Do not label a host/version released until that in-app acceptance passes. The Autodesk add-in packager does not distribute the NextAI model binary/runtime.
