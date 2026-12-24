# Phase 3 reference-image directory

<badge>NO APPROVED DRAWING IMAGES CURRENTLY ADMITTED</badge>

The previous assistant-authored mansion/MEP sheets were rejected after visual inspection. The user correctly identified bad door positions, poor room/opening relationships and missing/incorrect window treatment. Those sheets, their invented source geometry and their active manifest have been removed from this directory. **Do not use the previous images as training data or examples.**

A later local layout experiment with explicit wall-hosted door/window coordinates was not approved either. It is not part of the repository training package.

## New source-led workflow

- Source candidates and their exact public pages/download endpoints: `../reference_source_registry.v1.json`.
- Mandatory drawing/image quality gate: `../reference_drawing_quality_gate.md`.

The current source audit has located a stronger same-building CC0 candidate: the Innerscene 17 x 9 m house drafting set. Its G-001 index describes 14 sheets and a combined PDF; 12 sheet pages have been identified so far, including the ground floor (A-201), upper floor (A-202), roof, elevations, sections, schedules, structural framing, electrical (E-101) and HVAC (M-101). Two sheets remain unidentified and no plumbing sheet or matching per-floor MEP sheets have been found. The original DXF/PDF bytes have not yet been materialized in this repository, so the package remains blocked. The user can review the A-201 and A-202 original-source viewers through `APPROVAL_CANDIDATE_INNERSCENE_17x9M.md`.

Autodesk's Snowdon Towers Revit samples provide an unusually useful coordinated multi-discipline project family (architecture, electrical, HVAC, plumbing, structure and more). However, the applicable reuse/training rights for exported images have not yet been confirmed; keep it as a desktop-reference candidate, not a training asset for now.

## Admission rule

A real drawing is admitted only after its original source file, sheet identity, building group, licence, geometry, full-sheet image hashes and door/window/room/stair details have been inspected. The exact same image bytes must then be independently replayed in all required applications. Each application must create its own native result and pass its own action-trace and save/close/reopen checks.

No image in this folder currently passes that admission gate.
