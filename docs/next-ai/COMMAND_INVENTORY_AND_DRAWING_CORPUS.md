# NextAI command inventory and curated CAD/BIM reference drawings

## 1. What is being inventoried

The application command inventory separates three things:

1. **Native commands** registered by an application and its installed extensions.
2. **NextAI typed operations** with reviewed parameter schemas and native adapters.
3. **Accepted operations** that compile, execute in the real desktop application, and pass save/close/reopen and engineering checks.

A command being discoverable does not make it safe or implemented. A typed operation appearing in source does not prove the live desktop workflow passes.

The machine-readable inventory is `docs/next-ai/catalogs/FOUR_APPLICATION_COMMAND_INVENTORY.v1.json`.

| Application | Current NextAI source surface | Native discovery method |
|---|---:|---|
| AutoCAD | 20 advertised capability IDs | Installed `acad.pgp` aliases, official version-specific command reference, and loaded ARX/.NET/LISP/vertical add-in registrations |
| Revit | 17 advertised capability IDs | All API-postable `PostableCommand` members, with current-context `CanPostCommand` checks; add-ins are separate |
| BIMCraft | 215 cached native command IDs | Running desktop application's live MCP `list_commands` response and parameter definitions |
| FreeCAD / NextCAD | 39 typed NextAI tools; 32 source-indexed workbench modules | Running GUI's `Gui.listCommands()` and `Gui.listWorkbenches()`, retrieved page by page |

These are the current checked-in NextAI counts, **not the total commands in the four applications**.

## 2. Why the host command models differ

### AutoCAD

AutoCAD is a command-driven DWG editor. Its native surface includes drafting and editing, layers, blocks, dimensions, hatching, text, tables, external references, solids, surfaces, meshes, views, layouts, plotting and data extraction. It is extended by Express Tools, ObjectARX, managed .NET plugins, AutoLISP and vertical products.

A PGP alias is only an abbreviation for a command. It is not the full command inventory. The workspace observer now reads the active installation's `acad.pgp` aliases; built-ins and loaded add-in commands still need exact-release discovery and comparison with Autodesk's [command reference](https://help.autodesk.com/view/ACD/2026/ENU/?page=commands&q=*).

A door in a plain AutoCAD architectural drawing is usually a coordinated set of drawing entities: wall gap, leaf line/block, swing arc, dimensions, label and possibly schedule. It is not automatically a Revit-style hosted Door family instance.

### Revit

Revit is a semantic BIM model, not just a command-line drawing tool. Walls are typed host elements; doors/windows are hosted family instances; rooms/areas are bounded and tagged; floors/roofs are level-associated profiles; stairs use Revit's stair editing API; ducts, pipes, fittings, circuits and structural framing have their own categories and system rules.

The workspace observer now captures every `Autodesk.Revit.UI.PostableCommand` enum member and asks the running API whether each is postable in the current UI context. This is not every third-party ribbon action or every API operation. See Autodesk's [PostableCommand API reference](https://help.autodesk.com/cloudhelp/2027/ENU/Revit-API-MainReference/files/html/f6ccdc1b-6ac3-9c49-d0bb-8a7d1877eab0.htm).

### BIMCraft

The repository includes a 215-entry command snapshot, generated from BIMCraft's native command source. The connector already asks the running desktop process for `list_commands`. That live catalogue and its parameters are authoritative; the JSON snapshot is a reference, not proof every command exists in the current installed build.

### FreeCAD

FreeCAD commands depend on loaded workbenches. The source index contains 32 module entries, but source presence does not prove a workbench or optional dependency loads in a particular installation. NextAI has a typed registry for approved model operations and discovers GUI commands at runtime. Discovery supports offset/limit pagination so commands are not silently omitted after the first page.

## 3. From reference drawing to operator learning

A drawing is not a template to memorise. It is evidence about geometry, constraints, symbols, dimensions, object semantics and the sequence of native operations.

The corpus separates reference inputs, native outputs, task context, measurable validation and host-specific translation. Its purpose is to teach NextAI to infer a feasible arrangement from a plot boundary, setbacks, room areas, room relationships, circulation, wall types, door/window dimensions, stairs, floor levels and requested service disciplines.

A requested 10-bedroom or 20-bedroom building must not be selected from a finite menu of stored plans. NextAI must derive the arrangement, calculate room areas from actual metric geometry and translate the intent into each host's native objects and commands.

## 4. Curated drawing sample

The curated manifest is `training/nextai/reference-corpus/CURATED_CAD_BIM_DRAWINGS.v1.json`. It records **18 selected native drawing/model examples**:

| Source | Selected examples | Licence | Use |
|---|---:|---|---|
| CAD Environments | 11 AutoCAD/Revit outputs | CC BY-NC 4.0 | Non-commercial prototype partition only unless separate permission is obtained |
| Layered Floor Plan / Sketch / Blueprint DXF samples | 5 DXF/DWG drawings | CC BY 4.0 | Attribution-compliant CAD reference material |
| MEP Plant Room Pipe Routing | 2 Revit models plus route data | CC BY 4.0 | Attribution-compliant pipe-route constraints and geometry |

The CAD Environments selections comprise four AutoCAD tasks (two architectural/residential plans, one stair plan/section and one mechanical isometric drawing) and seven Revit tasks (four architectural residential models, one MEP model and two structural models). Those are all four AutoCAD workflows in this dataset; it does not contain dozens of extra AutoCAD architectural tasks.

The five small DXF examples cover a 2-bedroom residential plan, hand-drawn sketch conversion, scanned elevation, imperial office plan and CNC bracket. The two plant-room routing examples contain room/obstacle/pipe-terminal constraints, selected route geometry, route metrics and Revit visualisation models.

### Electrical and domestic plumbing gap

The 14 manually reviewed examples in the Industrial Diagram Benchmark are industrial terminal-block/wiring topology panels. They are useful for control-cabinet connectivity, but **not residential electrical power/lighting floor plans**. Their individual drawing images/DWG files were not exposed in the source file listing, so they are supplemental references and not part of the 18 selected files.

The selected MEP material includes a multi-storey Revit services model and two plant-room pipe-routing cases. It does not include a standalone domestic sanitary/plumbing floor-plan sheet. These gaps should be filled with appropriately licensed examples rather than relabelling unrelated industrial drawings.

## 5. Licence boundary

CAD Environments is CC BY-NC 4.0. Those selections must remain in a non-commercial prototype partition unless separate permission is obtained. The explicit `--include-noncommercial-prototype` option is not a commercial training licence. The DXF samples and pipe-routing cases are CC BY 4.0 and require attribution. Keep the licence partitions separate in model training and evaluation manifests.

## 6. Download only the selected files

The downloader fetches exact paths from the curated manifest. It does not clone repositories, download screen recordings or retrieve large frame-event archives.

Default: permissively licensed CC BY 4.0 only.

```bash
python scripts/download_nextai_reference_samples.py --dry-run
python scripts/download_nextai_reference_samples.py
```

Include the CC BY-NC examples in a private, non-commercial prototype only:

```bash
python scripts/download_nextai_reference_samples.py --include-noncommercial-prototype --dry-run
python scripts/download_nextai_reference_samples.py --include-noncommercial-prototype
```

To additionally fetch selected narration, rubric and action-trajectory JSON files (still no videos/frame-event archives):

```bash
python scripts/download_nextai_reference_samples.py --include-noncommercial-prototype --include-context
```

The script verifies expected byte sizes, calculates SHA-256 hashes and writes `download-provenance.json`.

## 7. Acceptance after download

1. Inspect each native DWG/DXF/RVT in its correct host and record the application version.
2. Compare geometry, layers, entities, family objects, room areas, levels and services topology.
3. Reconstruct representative tasks independently in AutoCAD, Revit, BIMCraft and FreeCAD using native operations.
4. Compare geometry, dimensions, areas, object categories and connectivity against source.
5. Save, close and reopen; verify the reopened model.
6. Keep non-commercial licensed samples out of commercial training unless permission has been obtained.
