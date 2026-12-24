# Phase 3 package — user inspection and approval checklist

**Branch:** `nextai-phase3-native-reconstruction-operator-20261224`  
**Purpose:** This is the review gate before any Phase 3 Kaggle submission. User approval of the package is separate from proof that the runtime, dataset or four desktop hosts already pass.

## 1. Non-negotiable operating rule

Phase 3 is operator training and implementation, not another general engineering-knowledge course. The same source reference package and confirmed requirements must be independently reconstructed in each required host using that host's own live native tools.

| Reference family | AutoCAD | Revit | FreeCAD | BIMcraft |
|---|---|---|---|---|
| Architecture / multi-storey residential | Required native DWG | Required native RVT/BIM | Required native FCStd/BIM | Required native BIMcraft project |
| Coordinated same-building electrical + HVAC + plumbing | Required native DWG sheets/model | Required native MEP/BIM systems where supported | Required native service layout/model using installed workbenches | Required native MCP-backed service elements where exposed |
| Dimensioned mechanical component / assembly | Required native DWG/solid | Not a machining-feature acceptance target; MEP is covered above | Required native FCStd/parametric solid | Not a machining-feature acceptance target; MEP is covered above |

A converted file from another host does not count. One host passing does not give another host a pass. Every result has its own native project hash, tool/schema trace, validation report and save-close-reopen receipt.

## 2. Visual reference package

For every architecture, MEP and mechanical reconstruction training group, include:
- Original, full-resolution, user-owned or appropriately licensed drawing image(s), with provenance and SHA-256.
- Confirmed requirements, units, scale/control dimensions and an explicit uncertainty list.
- The same exact image bundle and requirements hash replayed in every host required for that reference family.
- The active application screenshot for each host session, including application/version identity.
- Live, read-only toolbar/ribbon/workbench/MCP surface catalogue, including visible icon/label, tab/panel/menu path, exact control ID where available, screen rectangle and screenshot hash.
- Exact live native tool IDs, schema versions and schema hashes supplied to the model and used by the executor.
- Model action plan, actual successful native action receipts, before/after state, independent verification and native output.
- Native save, close, reopen and post-reopen verification evidence.

The active-application screenshot is not a substitute for the engineering reference drawing. The drawing image is not a substitute for the live application screenshot. Both are required for reconstruction traces.\n\n**Additional hard gate:** the engineering reference must be an authentic, complete, source-licensed drawing. The first assistant-authored Phase 3 mansion/MEP drawings were rejected after visual inspection and removed from the active reference folder. A later local schematic experiment was not approved either. Neither may be used as positive training data. See `reference_drawing_quality_gate.md`.

For edit/undo/recovery/persistence-only records, no artificial engineering drawing image is required. Capture the active host UI and native before/edit/undo/restored/save/close/reopen states instead.

## 3. Reference content that must be represented

### Architecture
- Ground floor and upper/first floor of the same multi-storey home or mansion.
- Rooms, dimensions, walls, doors, windows and swings, circulation, stairs and landings.
- Dog-leg and half-turn stairs, stairwell slab opening, voids/double-height spaces, roof, elevations and sections where supplied.
- The same image set is reconstructed independently in AutoCAD, Revit, FreeCAD and BIMcraft.

### Coordinated building services
For that same building and matching floor/level IDs, include separate:
- Ground-floor electrical plan and upper-floor electrical plan.
- Ground-floor HVAC/mechanical-services plan and upper-floor HVAC/mechanical-services plan.
- Ground-floor plumbing plan and upper-floor plumbing plan.
- Riser diagrams/schedules where available.

Verify devices, panels/circuits, equipment, supply/return/exhaust, terminals, fixtures, water/soil/waste/vent/drainage routes, riser continuity, shaft/room/level alignment, clearances and clashes. Do not call a schematic a fully engineered connected system. Record unsupported native capabilities honestly per host.

### Mechanical component / assembly
- Dimensioned orthographic views; section/detail/isometric views when supplied.
- Dimensions, units, datums, holes, slots, radii/diameters, tolerances and feature/assembly relationships.
- Independently reconstruct in AutoCAD and FreeCAD. Do not claim Revit/BIMcraft machining features where their live toolsets do not provide them.

## 4. Four native operator identities

Each application must be independently discoverable and executable. The host identity must not be a cosmetic icon or a shared generic drawing backend.

- AutoCAD identity resolves to the active AutoCAD process/version and AutoCAD-native API/command tools.
- Revit identity resolves to the active Revit process/version and Revit-native API/transactions/families/elements.
- FreeCAD identity resolves to the active FreeCAD process/version, installed workbenches, Python/GUI actions and native document objects.
- BIMcraft identity resolves to the active BIMcraft process/session and its live MCP tools and exact input schemas.

The visual control/icon is recognition evidence. The primary execution path is the exact native SDK/API or live MCP tool. Never use guessed screen coordinates as the primary action mechanism.

## 5. Data-volume gate for the 6,000-step target

The committed budget requires, at minimum:
- 3,500 unique native training sessions, 350 validation sessions and 350 held-out test sessions across the task families.
- Architecture and coordinated MEP reference groups have four independent host sessions per group.
- Mechanical reference groups have two independent host sessions (AutoCAD and FreeCAD).
- The same reference group must remain entirely within one split.
- The per-host floor is 750/75/75; AutoCAD and FreeCAD exceed that floor because they also receive mechanical-part sessions.
- Failed or partial runs may be diagnostic/negative examples, but cannot be counted as successful positive operator demonstrations.
- The held-out user challenges must not be used for training, prompt tuning or dataset construction.

The builder's 50/10/10 admission floor is not permission to launch the full 6,000-step run. The stricter full-run gate applies.

## 6. Package files and what they mean

- `PHASE3_IMPLEMENTATION_AND_RECONSTRUCTION_PLAN.md`: implementation and acceptance specification.
- `phase3_training_budget.v1.json`: 6,000-step allocation, model/data gates and lineage.
- `two_blind_reconstruction_challenges.v1.json`: two held-out user-visible acceptance challenges.
- `build_toolbar_action_dataset.py`: rejects traces without live app screenshot, process/version match, screenshot hash, screen rectangles, exact tool/schema mapping and successful actions.
- `reference_source_registry.v1.json`: real CC0 drawing-source candidates, exact source pages and download endpoints, known missing sheets, and Autodesk rights status.\n- `reference_drawing_quality_gate.md`: mandatory door/window/room/stair/full-sheet visual acceptance gate.\n- `reference_images/README.md`: current reference image directory status (no approved images admitted).\n- `phase3_user_approval_checklist.md`: this inspection document.
- Phase 3 Kaggle notebook: prepared for later use, but must not be submitted until Phase 2 reaches its verified final 10,000-step receipt and all data gates pass.

## 7. Honest status at review time

**Specified in the package:** four-host same-reference reconstruction rule; host-specific native output; visual drawing plus live workspace evidence; coordinated same-building MEP; mechanical part scope for AutoCAD/FreeCAD; edit/undo/recovery/persistence evidence; 6,000-step target and strict data gate.

**Not proven merely by these specifications:** that the repository already contains enough usable/licensed drawing images; that the 3,500/350/350 trace corpus exists; that every toolbar icon/control has been captured for every supported version; that the assistant-to-action-plan broker is fully wired; that all four desktop applications pass real operator acceptance; or that Phase 3 training has run.

**Current image-package status:** there are no approved engineering reference images in the active Phase 3 directory. The assistant-generated sheets have been removed. A same-building CC0 Innerscene 17 x 9 m house drafting set has been located at source level: 12 of its 14 indexed sheets are identified, including ground floor A-201, upper floor A-202, roof, elevations, sections, schedules, foundation/framing, E-101 electrical and M-101 HVAC. Its remaining two sheets and plumbing/per-floor MEP coverage are unresolved; the source DXF/PDF bytes are not yet in this repository. The A-201 and A-202 source viewers are linked in `reference_images/APPROVAL_CANDIDATE_INNERSCENE_17x9M.md` for visual review. This candidate is not yet admitted or approved. The earlier unrelated duplex and electrical sources remain separate and must not be merged.\n\nBefore approval, inspect the actual source-image inventory and sample records. Missing images or native execution traces must remain visible blockers, not be replaced with descriptions, documentation-derived command procedures, mock actions, assistant-generated schematic plans or fabricated receipts.

## 8. User approval decision

Approve only if the package accurately represents the four independent native operators and the required reference-image replay. Approval does not waive the Phase 2 final-adapter gate, the strict Phase 3 corpus gate, or real desktop acceptance.

- [ ] I approve the Phase 3 operator scope and four-host same-reference rule.
- [ ] I approve the visual reference and live UI evidence requirements.
- [ ] I approve the 6,000-step target and strict data gate.
- [ ] I do not approve training submission until the actual image/trace package is inspectable and all launch gates are met.
