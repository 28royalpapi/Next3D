# Amatect Farmhouse V-001 — five-sheet, four-host architecture plan candidate

**Status:** DRAFT FOR VISUAL, LICENCE AND HOST-PLAN REVIEW — NOT A TRAINING RECORD  
**Evidence class:** planning-supervision candidate; no native execution is claimed.  
**Reference group:** `amatect-virginia-farmhouse-v001-two-storey-architecture-review-01`  
**Source:** Amatect / Jay Osborne, *Farmhouse Drawing Set V-001* (2014–2015), 25-page PDF.  
**Source licence:** CC BY-SA 3.0. Training/model-distribution compatibility is not approved.

## Source integrity and ordered input bundle

The original PDF was materialised by GitHub Actions workflow [52472728514](https://github.com/28royalpapi/Next3D/actions/runs/52472728514), artifact [18123373538](https://github.com/28royalpapi/Next3D/actions/runs/52472728514/artifacts/18123373538). It is 2,660,844 bytes; SHA-1 `bea8a1911b9cebffadaebee5c603dfa360a41ece`; SHA-256 `5d3c5552f4fc5710e1bef0b92c6c5f35f460da47b22e7a80e9e4183b56dbfdbf`; 25 pages.

The five-page architecture bundle is ordered as follows:

| Order | Sheet | PDF page | Purpose | Rendered PNG SHA-256 |
|---:|---|---:|---|---|
| 1 | A1.2 | 6 | First-floor plan | `f97bee32cef9c562186dbee668b740808d097320a69edb57134a4e543ac54cff` |
| 2 | A1.3 | 7 | Second-floor plan | `5892ae853ffda7150adefe1a58593bfae76b9fb9283da7b9a0d1c73d72e7b2f7` |
| 3 | A3.0 | 18 | Building section looking north | `81dcfc4a37cd2a16a73caf6c8d2fde2cdce7097703d7e623aa14ef14400d3559` |
| 4 | A3.2 | 20 | Central hall and stair section | `f5e3482960232b8aaa7c764ee0dfda227d528e74685fdf6ec8e9c70afa0d282f` |
| 5 | A4.0 | 21 | Stair and wall details | `d2462d2be733c472721385d204d12a052eef27a13e82911dc8406fb297f7c742` |

All five hashes were recomputed from the extracted/rendered bytes. A1.2/A1.3 are printed at 1/4 in = 1 ft; the sections/details declare their own scales. The source notes that written dimensions take precedence and drawings must not be scaled as a substitute for dimensions.

## Source-grounded interpretation

**A1.2 first floor:** living room, kitchen, dining, front/back porch, utility, coats, WC, laundry, central stair flight, woodstove/chimney and corner cupboard. Perimeter/interior walls, doors/swing arcs and windows are visible.

**A1.3 second floor:** main bedroom, bedroom, bathroom, stair hall, front/back porch roofs, central stair/landing and masonry chimney. Perimeter/interior walls, doors/swing arcs and windows are visible.

**Vertical levels resolved from sections:** A3.0/A3.2 label first-floor finish `+0′-0″`, second-floor finish `+10′-0″`, ceiling top-of-plate `+19′-0″`, and roof ridge `+29′-2″`. The level separation is therefore explicitly 10 ft in the source.

**Stair data resolved from A1.2/A1.3/A3.2/A4.0:** the plans annotate 16 risers at 7.5 in; A4.0 states 10 in typical tread, 7.5 in typical riser and 6 in minimum at the winder; A3.2 identifies the winder stair and notes 80 in minimum clear. This replaces the earlier assumption that floor-to-floor height and stair rise were unknown. The exact horizontal winder outline and opening boundary still need coordinate reconciliation across the sheets.

A4.0 also identifies 2×4 stud construction at 16 in on centre, with different exterior/interior/tile-wall build-ups. A single generic wall thickness must not be used for every host wall.

## Four independent host plan strategies

| Host | Native path | Critical limitation |
|---|---|---|
| AutoCAD | `autocad.inspect_drawing` then a validated multi-level `autocad.create_floor_plan` payload | Current builder produces editable 2D storey plans and 2D stair details; not a 3D building, slabs, roof or elevations. |
| Revit | `revit.inspect_project` then a validated multi-level `revit.create_floor_plan` payload | Current builder creates Levels, Walls, Rooms, tags and hosted openings; stairs are 2D details, not native 3D Revit stairs; no slabs/roof/elevations. |
| FreeCAD | `freecad.inspect_document` then a validated multi-storey `freecad.create_floor_plan` payload | Requires per-level geometry/floor plates, plot, void schedule and source winder-stair geometry; one primary stair per adjacent-level transition. |
| BIMCraft | Live MCP `tools/list` and `list_commands`, then use only discovered native schemas | Runtime-only; command IDs and schemas are not assumed. Current documented builder does not prove stair/roof/elevation support. |

The proposed local datum is the bottom-left outside corner of the first-floor principal enclosed footprint, but it is not yet approved. The PDF vector geometry still needs to be extracted/reconciled into a wall-face/centreline, room-boundary, opening and stairwell coordinate schedule. Host-specific wall and opening types must be selected from each live project/runtime.

All four host plans are intentionally stopped before coordinate-dependent native actions. The same five source pages and confirmed-requirements hash must be replayed independently in each host; each host uses its own native tool IDs and schema hashes.

## Scope boundary

A1.5 and A1.6 are reflected-ceiling/electrical sheets. They are not included in this architecture-only bundle and do not constitute a complete coordinated MEP package. The source identifies HVAC/plumbing as design-build items and provides no complete two-floor HVAC and plumbing sheets. Do not count this candidate as coordinated MEP.

## Required review before admission

1. Approve or reject CC BY-SA 3.0 compatibility for the intended NextAI training and model-distribution use; retain attribution, licence link, changes notice and share-alike obligations if approved.
2. Visually approve or reject the five-sheet architecture bundle. The rendered PNGs have been produced at 3060×1980 pixels per sheet.
3. Review the extracted PDF vector geometry and the proposed local datum; verify walls, rooms, openings, levels and winder-stair boundary across the five sheets.
4. Capture each host's exact application version and task-relevant native catalogue/schema hashes.
5. Obtain attributable human review of the interpretation and each host-specific plan with reviewer identity and timestamp.

**Admission remains false.** This candidate is not in train/validation/test JSONL and does not count toward 2,400/298/298. No reviewer or user approval is fabricated.
