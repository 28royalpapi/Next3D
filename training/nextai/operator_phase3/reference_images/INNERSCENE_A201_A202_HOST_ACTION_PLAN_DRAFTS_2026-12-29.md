# A-201/A-202 four-host action-plan draft — 2026-12-29

**Status: DRAFT FOR HUMAN REVIEW — NOT A TRAINING RECORD.**
**Evidence class:** proposed planning supervision only. No host action has been executed.
**Reference group:** `innerscene-house-drafting-set-17x9m`
**Immutable image bundle:** approved A-201 ground floor + A-202 upper floor PNGs; see `reference_images/approved_reference_image_observations.v1.json` for exact image paths and SHA-256 values.
**Known source facts:** source pages identify a two-storey 17,000 × 9,000 mm house, millimetre DXF units, and 1:1 model-space geometry. A-201 and A-202 are from the same source family.
**Not established by the previews:** internal wall/opening coordinates, exact wall thicknesses, room dimensions, door/window sizes and upper-floor dimension strings. Do not infer these from pixel proportions. The image observations explicitly record the gaps.

## Shared planning disposition

All four host drafts currently have:

- `planning_disposition.status = requires_clarification`
- `mutation_permitted = false`
- `proposed_actions = []`

This is intentional. The approved PNGs and source-page envelope are sufficient to identify the building and room programme, but not to generate a safe coordinate-dependent native reconstruction. The next step is to capture exact host/version tool catalogues and obtain a reviewer-approved dimension/geometry schedule from the original source DXF or a readable dimensioned reference. Do not create walls, rooms, openings or stairs from guessed coordinates.

## Shared interpretation

- Two ordered sheets: A-201 ground floor and A-202 upper floor.
- Source-page overall extent: 17,000 × 9,000 mm; this is page metadata, not a transcription of every internal dimension.
- Ground-floor programme includes living/family/foyer/dining/kitchen/pantry/laundry-mudroom/powder/stair and two-car garage.
- Upper-floor programme includes primary bedroom/ensuite/walk-in closet, two bedrooms, hall bath, study, stair and landing.
- The central stair connects the two levels, but tread count, riser dimensions, stair width and exact opening/landing geometry are not established by the raster preview.
- All individual room sizes, wall thicknesses, opening offsets, door/window widths and coordinates remain unknown unless independently recovered from source geometry.
- The house plan is a generic reference, not a construction-certified design. No structural adequacy, code compliance or engineering sizing is implied.

## AutoCAD draft

**Adapter contract:** `autocad-native-api-1.1.0`.
**Known read-only native tool:** `autocad.inspect_drawing` (empty input object).
**Potential construction tool after clarification:** `autocad.create_floor_plan` with a JSON-string envelope; its nested floor-plan/building-level contracts must also pass validation.

**Proposed safe sequence:** inspect active DWG and drawing units; verify supported non-unitless INSUNITS and active document identity; capture the exact live tool catalogue/schema hashes; stop and request missing geometry schedule; only then prepare a nested two-level floor-plan specification and validate it before proposing `autocad.create_floor_plan`.

**Clarification required:** provide/approve the exact room boundary coordinates or source DXF geometry, wall thicknesses, door/window opening dimensions and offsets, stair/landing geometry, floor-to-floor height and level datum. No polyline or floor-plan creation action is proposed yet.

## Revit draft

**Adapter contract:** `revit-native-api-1.0.0`.
**Known read-only native tool:** `revit.inspect_project` (empty input object).
**Potential construction tool after clarification:** `revit.create_floor_plan` with the validated nested floor-plan/building-level specification.

**Proposed safe sequence:** inspect the active project and its levels; capture the exact live tool catalogue/schema hashes and Revit application version; check project units and level datum; stop and request the missing geometry schedule; only then prepare a Revit-specific two-level floor-plan payload. Do not substitute generic detail curves for walls, floors, hosted doors/windows or a native stair.

**Clarification required:** exact room/wall/opening geometry, wall types/thicknesses, hosted door/window family/type choices, floor/slab thickness, floor-to-floor height, stair type and dimensions, and level datum. The current typed MEP schematic tool is not relevant to this architecture group.

## FreeCAD draft

**Adapter contract:** `freecad-draft-api-1.1.0`.
**Known read-only native tool:** `freecad.inspect_document` (empty input object).
**Potential construction tool after clarification:** `freecad.create_floor_plan` with the validated nested floor-plan/building-level specification.

**Proposed safe sequence:** inspect active document; capture exact live workbench/tool catalogue and FreeCAD version; verify document units and coordinate datum; stop and request missing geometry schedule; only then prepare a FreeCAD-specific floor-plan/level-stack payload. Do not claim Sketcher constraints or PartDesign operations through this typed dispatcher unless they are present in the live catalogue.

**Clarification required:** same geometry schedule as above, plus whether the approved target is a 2D Draft/Arch plan or a 3D building model and which FreeCAD native object types are required for walls, slabs, openings and stairs.

## BIMCraft draft

**Capability source:** installed BIMCraft MCP runtime only. No static command names or schemas are assumed.
**Safe first step:** discover live MCP `tools/list`, `list_commands`, application/version, project context, and exact JSON schemas/hashes. Read-only `desktop_context`, `inspect_model` or `query_elements` may be used only if actually returned by that runtime.

**Proposed construction action:** none until live catalogue proves the required level/type/wall/floor/room operations and provides machine-readable parameter schemas. Do not infer tool availability from UI labels or another host.

**Clarification required:** same geometry schedule as above, plus BIMCraft's actual supported wall/floor/room/level types and native object semantics from the active project.

## Human review checklist

A reviewer must confirm before this draft can become a reviewed planning record:

1. The A-201/A-202 image bundle is an acceptable visual input for an architecture-only two-level task.
2. The source-page 17,000 × 9,000 mm envelope is accepted as metadata and not misrepresented as raster-transcribed dimensions.
3. Every unresolved dimension/coordinate is explicitly retained as unknown; no host plan silently invents it.
4. Each host's exact application version, live tool catalogue, schemas and schema hashes are captured.
5. The four host plans are independently authored and use only their own host-native tools.
6. The same ordered image bundle and confirmed-requirements hash are used for all four host members, and all four remain in one split.

**Admission:** this draft is not in train/validation/test JSONL, does not count toward the 2,400/298/298 corpus, and cannot be used as a positive training example until the review and schema gates pass.
