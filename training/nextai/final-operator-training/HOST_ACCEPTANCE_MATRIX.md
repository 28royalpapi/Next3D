# NextAI four-host native acceptance matrix — final operator

**Pinned first acceptance cohort:** AutoCAD 2025, Revit 2025, FreeCAD 26.3 and BIMCraft 0.12.  
**Initial product platform:** Windows.  
**Status:** requirements and known limitations, not a blanket support declaration.

| Capability gate | AutoCAD 2025 | Revit 2025 | FreeCAD 26.3 | BIMCraft 0.12 |
|---|---|---|---|---|
| In-app NextAI panel | PaletteSet source exists; startup acceptance pending | WPF dockable pane source exists; startup acceptance pending | Workbench/panel source exists; startup acceptance pending | Reuse native Assistant palette; desktop GUI acceptance pending |
| Active host/version/document | Verify DWG, UCS/WCS, selection and drawing state | Verify Document, levels, views, selection and family context | Verify active document, workbench, object tree, selection and units | Verify active project, serverInfo/protocol and model state |
| 3D create/edit | Not proven by current 2D acceptance | Partial API support; complete workflow acceptance pending | Prior native 3D/multi-storey acceptance exists; broaden operation census | Live 3D command availability must be proven; command IDs cannot be assumed |
| 3D view/navigation | Verify model/paper space, view orientation and view operations | Verify 3D views, section box, camera and view state | Verify view provider, camera/orientation and section/clipping | Verify 3D viewport, render and query controls |
| Architecture/BIM semantics | DWG entities are CAD, not semantic BIM rooms | Native semantic BIM objects; first acceptance is limited | Arch/BIM objects and IFC workflows; verify per operation | Native semantic model through command registry; verify live catalogue |
| Doors/windows/hosting | Current test uses 2D representations, not true wall-hosted components | Hosted families where compatible family symbols exist; broader acceptance pending | Prior native hosted Arch opening workflow; inspect and round-trip | Only where exact live command/schema supports hosting |
| Stairs/slabs/roof/elevations | Current acceptance lacks 3D building assemblies, roof and elevations | Current acceptance has 2D detail stairs and does not prove true stair/slab/roof/elevations | Multi-storey acceptance covers floors/slabs/voids, dog-leg stair, roofs and combined 4-sided TechDraw elevations; rerun exact release receipt | Need live native BIM command path and complete 3D output receipt |
| Electrical/mechanical/plumbing | Current MEP output is drafting-oriented; verify separate coordinated drawings/3D components | Verify native systems, connectors, routing, schedules and clash coordination | Separate MEP build path exists; verify native connectors/systems and round-trip | Verify systems/relationships from live commands |
| In-place edits/identity | Verify edits modify expected handles and preserve dependent entities | Verify UniqueIds, hosting, level constraints and dependent views | Verify object/feature IDs, dependency graph, recompute and references | Verify element IDs and transaction effects |
| Undo/rollback | Database transaction/undo plus durable NextAI snapshots | Transaction/ExternalEvent plus durable NextAI snapshots | Document transaction/undo plus durable NextAI snapshots | Native command undo/atomic batch plus durable NextAI snapshots |
| Durable project history | Shared NextAI history store, not merely DWG undo | Shared NextAI history store, not merely Revit undo | Shared NextAI history store, not merely FCStd backups | Shared NextAI history store, not merely command undo |
| Save/close/reopen | DWG saved, reopened and entity handles/geometry checked | RVT saved, reopened and element IDs/relationships checked | FCStd saved, reopened, recompute and links checked | Project saved, reopened and queried through desktop app |
| Local model/no remote fallback | Verify loopback model alias and image support | Verify loopback model alias and image support | Verify loopback model alias and image support | Verify loopback model alias and image support |

## Evidence levels to report

Do not collapse these statuses:

1. SOURCE_PRESENT — adapter code exists.
2. SDK_COMPILE_PASS — exact year/update API assemblies compile.
3. HOST_LOAD_PASS — installed desktop application loads add-in/workbench.
4. MODEL_CONNECTION_PASS — local NextAI model is selected and receives host context.
5. NATIVE_OPERATION_PASS — real native objects were created/edited in the open app.
6. UNDO_ROLLBACK_PASS — operation undo/rollback leaves no partial geometry.
7. SAVE_REOPEN_PASS — native document survives close/reopen and state checks.
8. REVISION_HISTORY_PASS — durable snapshots, diff, restore and lineage work.
9. END_TO_END_PASS — brief → clarification → plan → approval → native edit → inspection → history → save/reopen.

A version can only be labelled accepted when all required stages pass for that exact installed version. A source compile, CLI test or training receipt is not a substitute.

## Required end-to-end scenario per host

Open a saved test project and inspect existing 3D state. Ask one clarifying question only for a blocking unknown. Create or revise a truly 3D model using live-exposed typed commands. Navigate to isometric, top, front and section views; save a 2D deliverable derived from that model where supported. Modify an existing object while preserving identity and valid dependents. Create a named checkpoint, show before/after diff, undo the immediate action, restore the prior durable revision, reapply the approved change, validate, save, close and reopen.

For buildings, test at least two storeys with distinct floor plates, vertical circulation, coordinated stair/slab openings, hosted doors/windows, roof and four combined elevations. Test electrical, mechanical and plumbing as separate coordinated discipline models/views. For a mechanical/product task, test a parametric feature chain and an edit to an upstream feature.

## Known status at specification time

- AutoCAD API compile matrix spans many versions, but current pinned native acceptance is a 2D plan drawing, not full 3D operation acceptance.
- Revit compile matrix spans many versions, but current pinned native acceptance is limited, not full building-model acceptance.
- FreeCAD prior 26.3 native save/reopen and multi-storey results prove those scenarios only, not the full workbench/tool surface.
- BIMCraft CLI/native project tests prove the tested CLI path only, not the installed desktop Assistant palette.
- The same local model can be shared across hosts, but each connector must supply its real live context and exact reviewed tools.
