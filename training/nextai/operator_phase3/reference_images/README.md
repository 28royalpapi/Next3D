# Phase 3 reference-image directory

<badge>NO APPROVED DRAWING IMAGES CURRENTLY ADMITTED</badge>

The previous assistant-authored mansion/MEP sheets were rejected after visual inspection. The user correctly identified bad door positions, poor room/opening relationships and missing/incorrect window treatment. Those sheets, their invented source geometry and their active manifest have been removed from this directory. **Do not use the previous images as training data or examples.**

A later local layout experiment with explicit wall-hosted door/window coordinates was not approved either. It is not part of the repository training package.

## New source-led workflow

- Source candidates and their exact public pages/download endpoints: `../reference_source_registry.v1.json`.
- Mandatory drawing/image quality gate: `../reference_drawing_quality_gate.md`.

The current source audit has located genuine CC0 DXF drawing candidates, including a four-bedroom duplex family with a first-floor plan, roof plan, elevations and section. Its exact matching ground-floor page is still unresolved, so that family is incomplete. Other CC0 ground-floor or electrical candidates are separate source groups and must not be combined as the same building without source geometry proof.

Autodesk's Snowdon Towers Revit samples provide an unusually useful coordinated multi-discipline project family (architecture, electrical, HVAC, plumbing, structure and more). However, the applicable reuse/training rights for exported images have not yet been confirmed; keep it as a desktop-reference candidate, not a training asset for now.

## Admission rule

A real drawing is admitted only after its original source file, sheet identity, building group, licence, geometry, full-sheet image hashes and door/window/room/stair details have been inspected. The exact same image bytes must then be independently replayed in all required applications. Each application must create its own native result and pass its own action-trace and save/close/reopen checks.

No image in this folder currently passes that admission gate.
