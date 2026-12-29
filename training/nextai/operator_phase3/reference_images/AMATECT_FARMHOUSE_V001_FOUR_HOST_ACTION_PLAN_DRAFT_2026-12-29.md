# Amatect Farmhouse V-001 — four-host architecture plan candidate

**Status:** DRAFT FOR VISUAL, LICENCE AND HOST-PLAN REVIEW — NOT A TRAINING RECORD  
**Evidence class:** planning-supervision candidate; no native execution is claimed.  
**Reference group:** `amatect-virginia-farmhouse-v001-two-storey-architecture-review-01`  
**Source:** Amatect / Jay Osborne, *Farmhouse Drawing Set V-001* (2014–2015), 25-page PDF.  
**Source licence:** CC BY-SA 3.0. Training/model-distribution compatibility is not yet approved.

## Source integrity

The original PDF was materialised by GitHub Actions workflow [52472728514](https://github.com/28royalpapi/Next3D/actions/runs/52472728514), artifact [18123373538](https://github.com/28royalpapi/Next3D/actions/runs/52472728514/artifacts/18123373538). Its size is 2,660,844 bytes; SHA-1 `bea8a1911b9cebffadaebee5c603dfa360a41ece`; SHA-256 `5d3c5552f4fc5710e1bef0b92c6c5f35f460da47b22e7a80e9e4183b56dbfdbf`; 25 pages.

The plan input order is:
1. **A1.2 — first-floor plan**, PDF page 6, SHA-256 `f97bee32cef9c562186dbee668b740808d097320a69edb57134a4e543ac54cff`.
2. **A1.3 — second-floor plan**, PDF page 7, SHA-256 `5892ae853ffda7150adefe1a58593bfae76b9fb9283ba7d9b0a1c73d72e7b2f7`.

The page images were rendered from the verified PDF and their hashes were independently checked against the downloaded artifact. The scale printed on both plans is 1/4 in = 1 ft. The source general notes say not to scale drawings; written dimension strings take precedence.

## Drawing interpretation

**A1.2 first floor:** living room, kitchen, dining, front porch, back porch, utility, coats, WC, laundry, central stair flight, woodstove/chimney and corner cupboard. Perimeter and internal partitions, openings, door leaves/swing arcs and windows are visible.

**A1.3 second floor:** main bedroom, bedroom, bathroom, stair hall, front/back porch roofs, central stair/landing and masonry chimney. Perimeter and internal partitions, openings, door swings and windows are visible.

Dimension text clearly visible on the plans includes 32' overall horizontal dimensions, 16' depth dimensions, and the 16-riser stair note at 7.5 inches per riser. A1.2 also annotates 3 risers at 7.5 inches at the porch steps. Preserve imperial source units; do not silently scale or convert.

## Four independent host plan strategies

| Host | Native path | Critical limitation |
|---|---|---|
| AutoCAD | `autocad.inspect_drawing` then a validated multi-level `autocad.create_floor_plan` payload | Current builder creates separate 2D storey plans and 2D stair details; not a 3D building, slabs, roof or elevations. |
| Revit | `revit.inspect_project` then a validated multi-level `revit.create_floor_plan` payload | Current builder creates Levels, Walls, Rooms, tags and hosted openings; stairs are 2D details, not native 3D Revit stairs; no floor slabs/roof/elevations. |
| FreeCAD | `freecad.inspect_document` then a validated multi-storey `freecad.create_floor_plan` payload | Requires per-level geometry/floor plates, plot, void schedule, elevations and stairwell; one primary stair per adjacent-level transition. |
| BIMCraft | Live MCP `tools/list` and `list_commands`, then use only discovered native schemas | Runtime-only; command IDs and schemas are not assumed. Current documented builder does not prove stair/roof/elevation support. |

All four plans are intentionally stopped before coordinate-dependent native actions. A source-coordinate/vector-geometry schedule, project datum, wall/opening types, and stair/level reconciliation must be reviewed first. Each host must use its own tool IDs and schema hashes.

## Scope boundary

A1.5 and A1.6 in the source PDF are reflected-ceiling/electrical sheets. They are not a complete coordinated MEP package. The source identifies HVAC/plumbing as design-build items; it does not provide the two-floor HVAC and plumbing plan sheets needed for the eight-sheet MEP group. This candidate therefore supports architecture-only review, not coordinated MEP supervision.

## Required review before admission

1. Approve or reject the CC BY-SA 3.0 licence compatibility for the intended NextAI training and model-distribution use; retain attribution and share-alike obligations if approved.
2. Visually approve or reject A1.2/A1.3 as architecture-only input sheets.
3. Review the PDF vector geometry translated into host-independent coordinates and confirm origin/grid datum, walls/openings, levels and stair geometry.
4. Capture each host's exact application version and task-relevant native catalogue/schema hashes.
5. Have a human reviewer approve the interpretation and each host-specific plan with identity and timestamp.

**Admission remains false.** This candidate is not in train/validation/test JSONL and does not count toward 2,400/298/298. No reviewer or user approval is fabricated.
