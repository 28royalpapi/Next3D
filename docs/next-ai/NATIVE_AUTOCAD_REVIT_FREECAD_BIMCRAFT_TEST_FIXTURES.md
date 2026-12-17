# NextAI native CAD/BIM host test fixtures and execution matrix

Status: **test plan and source references committed; live AutoCAD/Revit desktop acceptance is not yet claimed.**

The goal is to test NextAI inside each real application, not only compile adapter source or ask a language model to describe commands. The first pinned Autodesk host target is **AutoCAD 2025** and **Revit 2025**. Keep version-specific builds because Autodesk documents that AutoCAD 2025 and 2026 plug-ins target .NET 8, while AutoCAD 2027 targets .NET 10; plug-ins must be rebuilt against the corresponding API.

## Free reference fixtures

### AutoCAD 2025

- Autodesk's [AutoCAD Sample Files](https://www.autodesk.com/support/technical/article/caas/tsarticles/ts/6XGQklp3ZcBFqljLPjrnQ9.html) page says the sample DWG files apply to AutoCAD 2010 and later. Start with **Architectural Example (Imperial)** and **Architectural - Annotation, Scaling and Multileaders**; also use the metric Blocks and Tables sample for layer/block/table regression.
- Autodesk's [AutoCAD .NET API developer portal](https://aps.autodesk.com/developer/overview/autocad-api) provides versioned developer guides and training labs.
- Autodesk states that the [ObjectARX SDK is available at no charge](https://aps.autodesk.com/developer/overview/objectarx-autocad-sdk). This is a free developer SDK, **not a free AutoCAD desktop licence**. ObjectARX applications still require AutoCAD as their host.

### Revit 2025

- Autodesk's [Revit Sample Project Files](https://help.autodesk.com/cloudhelp/2024/ENU/Revit-GetStarted/files/GUID-61EF2F22-3A1F-4317-B925-1E85F138BE88.htm) provide the coordinated **Snowdon Towers** discipline models: Architecture, Electrical, Facades, HVAC, Plumbing, Site and Structural. Use the common coordinate system and link the models together for coordination checks.
- The same Autodesk page provides architectural, structural and MEP sample RVT projects, including basic and advanced projects.
- Autodesk's [Revit Roof Sample File](https://help.autodesk.com/cloudhelp/2027/ENU/Revit-GetStarted/files/GUID-785EDA82-B8DD-4BF3-A508-E7FC4860E24D.htm) includes hip, gable, shed, flat, slope-arrow, shape-edited, barrel-vault and combined roof examples.
- Autodesk's [Revit Stair and Railing Sample Files](https://help.autodesk.com/cloudhelp/2027/ENU/Revit-GetStarted/files/GUID-899499DB-C96A-4C66-8500-0CC4E3FD62B1.htm) provide sketch-based and component-based stair examples.
- Sample RVT files are test fixtures. Revit itself is a licensed desktop product; these downloads do not make the application free.

### FreeCAD and IFC

- FreeCAD's [BIM Workbench documentation](https://github.com/FreeCAD/FreeCAD-documentation/wiki/BIM_Workbench) documents the native Arch/BIM API and points to public BIM example projects.
- buildingSMART's [Sample-Test-Files](https://github.com/buildingSMART/Sample-Test-Files) provides IFC test models. Respect each source's licence and attribution. Do not treat an IFC file's presence as proof that a particular host adapter can edit it correctly.

## Required real-host acceptance protocol

Every host test must start with a copied fixture, preserve the original, and record application version, adapter build, fixture hash, command/tool schema version and a machine-readable receipt.

1. Open the fixture in the target application and inspect the active document, units, levels, layers, families/types and existing geometry.
2. Ask NextAI for a brief that requires a meaningful clarification before geometry is written (e.g. bungalow vs multi-storey; two ground-floor apartments do not imply an upper floor).
3. Confirm the brief, then ask it to propose a site boundary, separate building footprint, grid and named room boxes.
4. Reject a deliberately overlapping room-box proposal; verify that no wall or room object is created from the rejected plan.
5. Approve a valid room layout and create native walls/spaces/rooms with stable IDs, dimensions and labels.
6. Create a door and window schedule and verify each opening is attached to the intended native wall/family host, not merely represented by a loose symbol.
7. For multi-storey cases, create independent floor plans, distinct upper-floor plate/setback, a real native stair, landing and slab opening.
8. Create a supported roof and front/rear/left/right elevations from the whole building model; verify every elevation contains every storey and the top roof.
9. Inspect native object types, geometry validity, host/level relationships, dimensions, room areas, opening IDs, stair clearances and drawing-view source references.
10. Save a new native project, close the application document, reopen it and repeat the object/relationship checks. The receipt is PASS only after this round trip.

## Host-specific checks

| Host | First pinned version | Native evidence required |
|---|---|---|
| AutoCAD | 2025 | AutoCAD .NET plug-in loaded in acad.exe; DWG database transaction; correct native entities/layers/blocks/dimensions; command/palette available; save-close-reopen DWG validation. Distinguish 2D drafting entities from semantic BIM objects. |
| Revit | 2025 | Revit add-in loaded in Revit.exe; ExternalEvent/valid API transaction; native Levels, Walls, Rooms, hosted FamilyInstances, Stairs, Floors, Roofs, views and schedules; linked Snowdon Towers MEP coordination; save-close-reopen RVT validation. |
| FreeCAD | 1.0 | Native Arch/Part/TechDraw objects, hosted openings, level/building parts, stairs, roof, combined elevations and FCStd save-close-reopen validation. |
| BIMCraft | 0.12 | Query the live command catalogue and active model; use only exact discovered command IDs and schemas; create/inspect/save/reopen through the supported CLI/native bridge. |

## Release evidence levels

- **Source implemented:** adapter or operation exists in the repository.
- **API compile:** adapter compiles against the pinned SDK. This is not a runtime pass.
- **Host loaded:** plug-in is actually loaded in the named desktop application.
- **Native operation:** approved model request changes real native objects and produces an inspectable receipt.
- **Save/reopen:** persisted objects and relationships survive close/reopen.
- **Engineering acceptance:** independent review verifies dimensions, spatial logic, discipline coordination and applicable design basis. Geometry validity alone is not engineering approval.

Do not report a host as working based on API compile alone. Do not report Revit or AutoCAD as runtime-tested until an installed, licensed desktop host has actually run the test fixture and produced the native save/reopen receipt.
