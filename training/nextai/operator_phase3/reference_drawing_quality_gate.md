# Phase 3 reference drawing quality gate

**Status:** Mandatory acceptance policy. The previous assistant-authored reference sheets are rejected and must not enter training.

## 1. Reference source must be a real drawing

Positive architecture and building-services image inputs must be taken from a real, complete, dimensioned drawing/model source that has:
- a traceable source project/building identity;
- original DXF/DWG/RVT/IFC or other native/vector source, not just a newly redrawn picture;
- full-sheet PDF/SVG/image render retaining all original doors, windows, wall thicknesses, dimensions, room names, schedules, grid, stair and sheet notes;
- verified licence or written permission for model training;
- original file and rendered image SHA-256 hashes.

Do not use an assistant-generated floor-plan schematic, text-to-image floor plan, invented room geometry, arbitrary overlays, or detached icon illustration as a positive reconstruction reference. A controlled synthetic plan may be used as a software unit-test fixture only; it is not a professional reference image and does not count toward the Phase 3 reference-image corpus.

## 2. Door and window correctness — hard gate

Every opening must match the original drawing and the native source geometry.

**Doors**
- The door is in a real gap/opening in its host wall; wall geometry must not continue through the door opening.
- The opening is on the correct wall segment and at the source-defined position and width.
- The leaf is attached to a real jamb/hinge point, and the swing arc corresponds to the hinge and opening direction.
- The swing opens into the intended adjacent room/space, not outside the building, through another wall, into a fixed object, or across an unrelated circulation route.
- The door connects the correct pair of spaces and preserves the source room-access topology.
- Door ID/mark, type/width, host wall and swing/facing are recorded.

**Windows**
- A window is hosted in an actual wall opening, not drawn over a continuous wall line.
- Windows in the architectural plan must be located in the wall segments and rooms shown by the source.
- The opening interrupts the external wall correctly; jambs/glazing/frame conventions remain legible.
- Sill/head/type are recorded when the source contains them. Do not invent heights or sizes.

**Native BIM host behaviour**
- Revit: use actual wall-hosted door/window families and verify their wall host, opening cut, level, type, facing and hand. Do not substitute free-floating generic symbols.
- BIMCraft: use the active application's live wall-hosted door/window operations and exact schema; point-on-wall or wall-plus-offset placement must resolve to the intended wall and create the actual opening. Verify the returned host and geometry.
- AutoCAD and FreeCAD: use the installed host's native editable geometry/object mechanisms to create the opening and place the correct door/window geometry; the visible symbols must correspond to the wall gap and source position.

The Revit and BIMCraft workflows may look similar, but each must have its own live tool ID/schema, execution receipt and native project verification.

## 3. Whole-plan architectural quality

A sheet is not a valid floor plan merely because it has rectangles and room labels. Review the whole drawing for:
- readable thick external walls and consistent internal partitions;
- correct wall junctions, corners, T-junctions, openings and wall returns;
- correct room boundaries, names, dimensions and room areas as shown in the source;
- entry doors, internal doors, door swings and clear circulation;
- windows correctly placed in external walls;
- kitchen/bathroom fittings, sanitary fixtures, built-in cupboards and furniture only where the source contains them;
- stair flights, arrows, landing, direction, levels and slab opening/void relationships;
- dimensions, grid axes, north arrow, drawing scale, title block, legends and schedules;
- no detached door leaves, orphaned swing arcs, floating windows, labels covering symbols, duplicated/overlapping rooms or unexplained open wall ends.

Run a full-sheet review at normal scale and zoom-in review of every opening, stair and dimension string. A cropped symbol sheet cannot stand in for the full drawing.

## 4. Same-building architecture and MEP

A coordinated building-services task is one building package, not separate unrelated discipline examples. The input bundle must identify the same building/project and matching levels for:
- ground-floor architecture and upper-floor architecture;
- ground-floor electrical and upper-floor electrical;
- ground-floor HVAC/mechanical-services and upper-floor HVAC/mechanical-services;
- ground-floor plumbing and upper-floor plumbing;
- elevations, sections, risers, schedules and details when supplied.

Verify every sheet's building ID, level ID, grid, room/shaft references and source geometry before grouping it. Do not use an electrical drawing for one house, HVAC drawing for an office and plumbing drawing for a third house and label them coordinated MEP. If a source group lacks a sheet, mark it incomplete and do not invent a matching sheet.

## 5. Four-host reconstruction test

For each approved architecture/MEP reference group:
- supply the exact same source image bytes, requirements and source hashes to AutoCAD, Revit, FreeCAD and BIMCraft;
- The phrase "same image bytes" means byte-for-byte identical source files and matching SHA-256 hashes in every host; a re-rendered or substituted file is not the same input.
- independently reconstruct the work in each host using that application's own native live tools;
- retain separate native files, exact tool/schema hashes, operation receipts, geometry/semantic checks, edit/undo evidence and save-close-reopen results;
- prohibit importing a completed project from one host to another as a reconstruction pass;
- mark each host PASS, FAIL or BLOCKED independently.

For dimensioned machining parts/assemblies, use the same drawing in AutoCAD and FreeCAD. Revit and BIMCraft are assessed for their supported architectural and building-services/MEP tools, not fictitious machining-feature capability.

## 6. When a reference image is admitted

A drawing may enter the positive Phase 3 training corpus only after:
1. source identity, full drawing bundle and licence are confirmed;
2. full-sheet render is visually inspected and approved;
3. door/window/wall/room/stair/dimension checks pass;
4. any MEP sheets are proven to belong to the same building and matching levels;
5. the same image group has successful independent native execution traces in every required host;
6. outputs pass independent native geometry/semantic checks and save-close-reopen verification;
7. split assignment is by source-building group so variants and every host replay remain in one train/validation/test split.

A good-looking input picture is not a training record. A successful native application replay with trace evidence is required.

## 7. Previous draft disposition

The first assistant-authored ten-sheet mansion/MEP bundle was rejected after visual inspection: its room/door/window placements and drawing quality were not acceptable. The sheets and their invented geometry source were removed from the active reference directory.

A later local door/window-hosted draft was also not approved as a positive training reference. It remains a software-iteration artefact only and is not part of the active corpus.

The active directory must remain empty of generated substitute drawings until a source-led, user-inspectable package passes this gate.
