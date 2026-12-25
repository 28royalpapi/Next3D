# Phase 3 proposal — architectural floor-plan principles and interactive editing

**Status:** The floor-plan principle requirement is now explicitly requested for Phase 3 (2026-12-25). The 1,500-step suballocation below remains inside the fixed 6,000-step Phase 3 budget; it is not a separate GPU run.

## Decision

Do not increase the Phase 3 run from 6,000 to 7,500 optimizer steps yet. The existing Phase 3 plan already has 2,000 architectural reconstruction steps, 600 edit/undo/recovery steps and 400 integrated operator steps. The demonstrated gaps are source quality, wall/opening semantics, real host execution evidence and an explicit end-to-end revision workflow—not a shortage of optimizer updates by itself.

Reserve 1,500 of the existing 6,000 steps for the focused curriculum below. Keep all other Phase 3 stage totals and the cumulative Phase 2 adapter lineage unchanged. Evaluate the result on held-out native tasks before considering any future increase in optimizer updates.

## Proposed 1,500-step suballocation

| Focus | Steps | Parent Phase 3 stage |
|---|---:|---|
| Architectural floor-plan principles and topology | 900 | Architectural image-to-native reconstruction, steps 801–2,800 |
| Door/window opening semantics and user-requested edits | 300 | Native edit/undo/recovery, steps 5,001–5,600 |
| Conversational design intake and approval | 150 | Integrated end-to-end operator tasks, steps 5,601–6,000 |
| Conversational revision, native edit and result verification | 150 | Integrated end-to-end operator tasks, steps 5,601–6,000 |
| **Total** | **1,500** | **Within current 6,000** |

Host allocation:
- 900 architectural-principle steps: 225 each for AutoCAD, Revit, FreeCAD and BIMCraft.
- 300 door/window edit steps: 75 each for the four hosts.
- The 300 integrated conversational steps: 150 for intake/approval and 150 for revision/verification, each distributed as 38 AutoCAD, 38 Revit, 37 FreeCAD and 37 BIMCraft.

## 1. Floor-plan principles the model must demonstrate

The model must learn the building as a connected spatial and wall/opening system—not as isolated rectangles, room labels or reusable symbols.

### Space and wall topology
- Distinguish a room/space region from the walls that enclose it.
- Create one correct external perimeter and each shared/internal partition once; no nested closed room boxes inside the envelope.
- Preserve wall thickness, corners, T-junctions, returns, intersections and wall continuity.
- Maintain room boundary closure, non-overlapping usable spaces, measured areas and room identities.
- Preserve adjacency and access: bedrooms, bathrooms, kitchens, living spaces, corridors, entrances and stairs must connect as required.
- Preserve circulation, privacy, daylight/ventilation opportunities and usable clearances shown or confirmed in the design brief.
- Treat stairs, landings, stairwell openings, voids and upper-floor alignment as connected building elements, not decorative plan symbols.

### Doors
A door is not merely a leaf symbol or swing arc. The model must identify:
- the actual host wall and its geometric opening;
- opening position and width;
- leaf count and door type;
- frame/jamb and hinge point;
- handing/facing and swing direction;
- the two spaces connected by the doorway;
- the clear opening and relevant nearby circulation/furniture constraints.

A single door must sit in a genuine wall gap. The wall must not continue through the opening. Its leaf and swing must be attached to the correct jamb and must open into the intended space without passing through another wall or blocking unrelated circulation.

A double door is one coordinated doorway with two leaves. Its overall opening, individual leaf widths, active/inactive leaf arrangement, centre meeting condition and swing/slide behaviour must be consistent. It is not two unrelated single-door symbols placed side by side.

### Windows
A window must be hosted in the correct wall and interrupt that wall with a real opening. The model must preserve:
- external versus internal wall identity;
- window position and width;
- frame and glazing representation;
- sill/head values where provided;
- nearby corners, piers, columns and other constraints.

Increasing a window width must modify the opening and its native representation—not simply stretch a symbol while leaving the wall intact.

## 2. Interactive editing examples

These are required multi-turn tasks, not just definitions:

1. “Make the sitting-room window wider.” NextAI resolves which window, asks for selection or a unique location if ambiguous, reads its current width and wall host, and asks for a target width when one is missing.
2. “Make that window 1,800 mm wide.” NextAI checks available wall length, nearby structure, opening/frame geometry and unchanged sill/head/position constraints before proposing the edit.
3. “Make the entrance a double door.” NextAI identifies the correct entrance, asks for overall clear opening and leaf arrangement when missing, checks wall length and swing clearance, then proposes the coordinated two-leaf replacement.
4. “Make the bedroom door wider but keep its hinge on the same side.” NextAI preserves the existing object and all unchanged constraints, then verifies the opening, leaf, swing and adjacent wall.
5. “Reverse the door swing, but do not move the opening.” NextAI distinguishes changing handing/swing from moving the host-wall opening.
6. “Change the upper-floor bedroom window too.” NextAI resolves the upper-floor object rather than editing a similarly named ground-floor window.
7. “Undo that change.” NextAI inspects the actual native edit receipt and uses the host's real committed undo path, then verifies the restored state.

Every edit must target a stable native object or a verified selection. If the target object is ambiguous, NextAI must ask the user to select or identify it before mutation.

## 3. Conversational design intake and approval

NextAI should behave as a design operator that asks concise, relevant questions and carries confirmed answers forward.

An example residential intake should collect, one important decision at a time:
- building type and number of storeys;
- plot dimensions, buildable footprint, orientation and setbacks where supplied;
- bedroom count, sitting/family rooms and other requested spaces;
- which bedrooms are ensuite and which share bathrooms;
- room areas or area schedule, when the user has them;
- stair type/position, entrance position and requested door/window preferences;
- whether to use the user's sizes or a proposed default schedule.

The assistant must not ask questions whose answers are already in the conversation or source drawing. It should distinguish confirmed dimensions, user preferences, proposed defaults and unresolved assumptions. When the user has not supplied room sizes, NextAI may offer a default proposal, but must clearly ask whether the user approves using those defaults.

Before the first native mutation, it must show a proposal containing the room schedule, area budget, footprint/adjacency arrangement, stair strategy, door/window assumptions and unresolved items. It must obtain user approval for the proposed changes.

## 4. Revision loop after the first drawing

Once a native plan exists, the conversation must continue against that same project state.

Expected sequence:
1. User describes a change in ordinary language.
2. NextAI resolves the exact existing object(s) by stable ID, verified selection, room/wall context and active level.
3. NextAI identifies required and preserved dimensions/relationships.
4. NextAI presents the proposed change and its affected objects.
5. User approves or corrects the proposal.
6. NextAI executes using the active application's current live tool ID and exact schema.
7. NextAI checks geometry, host relationships, room topology, dimensions and unaffected objects.
8. NextAI reports what actually changed and supports another turn against the updated state.
9. Save, close, reopen and verify when the acceptance task requires persistence.

A chat response or action plan is not proof of a native edit. The user must be able to make repeated edits to the same drawing, with each turn grounded in the actual current project.

## 5. Host-specific execution

The same design intent is shared, but native objects and execution differ:
- **AutoCAD:** editable wall/opening geometry, layers, blocks/attributes and dimension entities; opening geometry must interrupt the wall representation.
- **Revit:** real wall-hosted door/window families, actual wall cuts, level/host/type/facing/hand verification, room-bounding and transaction checks.
- **FreeCAD:** native Arch/BIM or other supported editable objects and Draft/Sketch geometry as available; recompute, verify host/opening relationships and inspect document objects.
- **BIMCraft:** discover live MCP commands and exact input schemas; use its own wall/opening/door/window objects and inspect the returned native IDs and relationships.

Revit and BIMCraft must never share one assumed tool ID or schema. AutoCAD and FreeCAD must not be treated as Revit-family hosts.

## 6. Positive training-record contract

### Mandatory wall/opening validation

Every architectural-building and coordinated-MEP native record must pass all seven checks before it can enter the positive Phase 3 dataset:

- `walls_and_room_topology_match_reference_without_walls_crossing_openings`
- `doors_are_hosted_in_correct_wall_openings_and_connect_intended_spaces`
- `door_hinge_leaf_and_swing_clearances_match_requirements`
- `windows_are_hosted_in_correct_wall_openings`
- `no_orphaned_or_mid_room_door_window_symbols`
- `stair_landings_voids_and_upper_level_alignment_match_reference`
- `dimensions_and_room_boundaries_match_source`

A missing check or any status other than `PASS` rejects that host record. These checks must be supported by actual host-native geometry and semantic inspection. A PASS string, documentation-derived procedure, static screenshot or saved file alone is not evidence. The Phase 3 trace builder also provides the principles in this document as explicit multimodal training context for architectural and coordinated-MEP examples.

A positive example for this suballocation must include:
- original approved drawing image(s), source identity and image SHA-256;
- confirmed user brief, dimensions, room programme and unresolved assumptions;
- active host screenshot, exact process/version and live toolbar/ribbon/workbench/MCP catalogue;
- visible control mapping and screen rectangle where relevant;
- exact current native tool ID, full input schema and schema hash;
- native before-state and stable object identities;
- model proposal, user approval and exact action arguments;
- successful native operation receipt and after-state;
- independent checks for walls, openings, doors, windows, room adjacency, dimensions and clearances;
- edit/undo evidence and save/close/reopen verification where required.

The same approved image bytes and requirements must be replayed independently in all four hosts for the architecture tasks. One host's output does not count as another host's demonstration. Documentation-only procedures, synthetic invented floor plans, screenshots without native operations and generated command text are not positive examples.

## 7. Runtime work is also required

Training cannot create the whole interactive product by itself. The standalone assistant and each host connector must provide:
- persistent per-project conversation and design-intent state;
- current document/level/selection observation;
- live tool discovery and schema exposure;
- a proposed-action/approval gate;
- actual native tool execution and result receipts;
- post-action inspection, error reporting, edit/undo and persistence;
- a response that tells the user what changed, what did not change and what needs a decision.

A model that can discuss a window in chat but cannot locate and edit the real window object is not yet an interactive CAD/BIM operator.

## 8. Acceptance tests

Hold out unseen drawings and briefs. A pass requires all critical checks:
- no wall crossing through a door/window opening;
- door leaf, jamb, hinge and swing correctly connected to the intended wall and spaces;
- correct single-to-double conversion using approved dimensions;
- window enlargement changes the actual wall opening while preserving specified location/sill/head;
- no unintended room, wall, stair, dimension or level movement;
- correct room adjacency, usable circulation and area accounting;
- successful iterative user revision against the same live project state;
- actual native execution receipts and host-specific output verification;
- working undo and save/close/reopen integrity.

The 1,500 steps are only a focused allocation proposal. The Phase 3 dataset must still satisfy the full 3,500/350/350 record gate, all four-host trace requirements and the source-image gates before Kaggle submission.
