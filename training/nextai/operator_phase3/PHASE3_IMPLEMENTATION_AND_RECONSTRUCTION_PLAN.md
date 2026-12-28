# NextAI Phase 3 — Native Reconstruction Operator Implementation

**Status:** Implementation specification; action-plan training mode is separated from the later native execution/release gate. Not a training-completion receipt.  
**Branch:** `nextai-phase3-native-reconstruction-operator-20261224`  
**Base:** toolbar/host hardening commit `dfbaeb83a6f1f564e86c2d0eed0110d408c6d7d7`  
**Scope:** AutoCAD, Revit, FreeCAD and BIMCraft only.  
**Release principle:** Phase 3 is complete only when NextAI has demonstrated real, repeatable native operation in all four hosts. A new phase must not be used to defer these basic operator requirements again.

---


## 0. Training-mode decision adopted on 2026-12-28

The Phase 3 programme now has two explicitly separate evidence paths:

- **Action-plan training (the immediate 6,000-step run):** use the four already-approved Phase 3 preview drawings, the Phase 3 architectural principles/interactive-editing notes, the 114-entry documented native-operation catalogue, the source-implemented host adapter tools, and pinned architectural/mechanical reference packs. Teach image interpretation, tool capability/limitation reasoning and valid ordered host-specific plans. Every row is labelled `NOT_EXECUTED_PLAN_ONLY`; native execution evidence and native trace contribution are both zero.
- **Native execution/release:** continue the four connectors in parallel. The release test must independently create/edit/undo/save/close/reopen a real project in AutoCAD, Revit, FreeCAD and BIMCraft, using each host's own live schemas and native file format. This gate does not block action-plan training.

The approved image set is already present: A-201 and A-202 (same 17 x 9 m house), E-101 (ground-floor electrical sheet for that house), and PL-DETAIL (a separate generic kitchen/bath plumbing detail). No new user drawing upload is required for the initial action-plan dataset. The pinned Swiss Dwellings source supplements architectural room/access interpretation; the pinned MIT drawing pack supplements mechanical interpretation in AutoCAD/FreeCAD only. Neither creates native execution receipts.

The full same-building eight-sheet MEP reference package is not yet present. In addition to the approved E-101 and separate generic PL-DETAIL PNGs, nine CC0 MEP catalogue entries provide text descriptions only (three HVAC, three electrical and three plumbing, split across train/validation/test); their DXF/image bytes are not materialized and they must not be represented as visually inspected sheets. The current references may be used individually for interpretation, but must not be represented as a coordinated eight-sheet building package. Do not invent missing MEP drawings, measurements, routes, engineering sizes or code checks.

The former 3,500/350/350 native-session and paired-reference quota remains the strict requirement for `verified_native_trace` training and native-operator release. It is not the launch gate for the new `action_plan` mode. The total Phase 3 target remains exactly 6,000 additional optimizer steps.


## 1. Product requirement — what "operator" means

NextAI is not accepted as an engineering operator because it can explain a command, generate a floor-plan proposal, list toolbar labels, or compile a host connector.

For a confirmed task, it must be able to:

1. Observe the active application, installed version/update, active document, units, coordinate system, current view and selection.
2. Read a supplied drawing/image and/or the live workspace, identify its geometry, dimensions, annotations, symbols, levels and missing information.
3. Discover the actual controls and executable native tools available in that exact host/version.
4. Associate a visible ribbon button, toolbar action, menu item or MCP command with one exact native tool ID and versioned input schema.
5. Ask for missing dimensions or decisions rather than inventing them.
6. Build a typed, reviewable operation plan.
7. Request approval before changing the user's project.
8. Execute the approved operations through the exact host-native adapter/API/MCP operation.
9. Inspect the real result, compare it with the source drawing and acceptance requirements, and correct failures.
10. Edit an existing object and invoke the host's real undo mechanism.
11. Save a separate native project, close it, reopen it in the same host/version and verify the persisted state.

**A proposal is not an execution. A command catalogue is not an operator. A successful compile is not desktop acceptance.**

The Phase 2 programme was named and intended as native-operator training, but its current evidence does not demonstrate this full loop. Phase 3 closes this gap; it is not a new excuse to postpone the operator.


## Non-negotiable four-host replay rule

For every architectural drawing package and every coordinated same-building MEP package, the same original source image bundle, source-sheet hashes and confirmed requirements must be sent to all four applications. NextAI must independently create four separate native outputs: AutoCAD DWG, Revit RVT, FreeCAD FCStd and the active BIMCraft native project format. Each run must use that host's own live toolbar/ribbon/workbench/MCP inventory, exact native tool IDs and schema hashes. A converted/exported file from another host is not a pass. The four outputs must have separate host execution receipts, different native output hashes, independent geometry/semantic verification and clean save/close/reopen evidence.

This rule applies to architecture and the same-building electrical/HVAC/plumbing package. MEP input includes separate ground- and upper-floor electrical, HVAC/mechanical-services and plumbing plans. Dimensioned mechanical parts/assemblies are independently reconstructed from the same reference in AutoCAD and FreeCAD only; Revit and BIMCraft are tested for supported building-services/MEP workflows instead of fictitious machining features.

## 2. Phase accounting and protection of existing work

| Programme | Correct meaning | Evidence/status boundary |
|---|---|---|
| Phase 1 | Initial 6,000-step Qwen3.5-0.8B LoRA adapter | Initial model weights |
| Phase 2 | 10,000 additional optimizer steps, targeting cumulative 16,000 | A recovered Phase 2 checkpoint at step 5,200 leaves 4,800 steps to the Phase 2 target |
| Phase 3 | Fixed 6,000 additional drawing-to-native-action-plan optimizer steps, followed by parallel four-host connector execution, verification and release acceptance | Training admission uses image-conditioned plans and capability supervision; native execution remains a separate release evidence gate |

The existing Phase 2 resume notebook describes 7,600 source-linked native-operation procedure records (AutoCAD 2,660; Revit 2,660; FreeCAD 1,140; BIMCraft 1,140). These are documentation-derived procedures, not verified desktop execution traces. The Phase 2 data contract explicitly sets native trace training records to zero and defers desktop acceptance. The 114-entry reference catalogue is based on 70 source references. Its runtime inventory metadata says `NOT_CAPTURED`; it has no populated toolbar/ribbon/menu-path fields.

Phase 2 also defines or prepares image-based architectural, apartment, mechanical and MEP interpretation material. These image inputs are not proof that the model reconstructed the drawings with native toolbar/API operations. Materialization, ingestion and optimizer exposure must be checked from actual Kaggle manifests/receipts before claiming that any particular image pack was consumed.

**Do not modify, relabel, overwrite, average into, or silently replace the recovered Phase 2 checkpoint or its dataset fingerprint.** Phase 3 data and checkpoints must have their own manifests, hashes, paths and lineage.

## 3. Phase 3 fixed 6,000-step operator-training budget

The agreed Phase 3 target is **exactly 6,000 additional optimizer steps**, specified in `phase3_training_budget.v1.json`. The initial `action_plan` training mode teaches NextAI to interpret the existing approved drawings, understand documented capabilities and limitations for each host, and prepare ordered host-specific native action plans. These are proposed plans, not successful application executions. The strict `verified_native_trace` data contract remains available for later trace-based fine-tuning and native-operator release; it is no longer a pre-training requirement for action-plan mode.

| Training stage | Step window | Steps |
|---|---:|---:|
| Live workspace, toolbar and tool grounding | 1–800 | 800 |
| Architectural image-to-native reconstruction | 801–2,800 | 2,000 |
| Same-building coordinated electrical/HVAC/plumbing reconstruction | 2,801–4,000 | 1,200 |
| Mechanical parts and assemblies in AutoCAD/FreeCAD | 4,001–5,000 | 1,000 |
| Native edit, undo, recovery and persistence | 5,001–5,600 | 600 |
| Integrated end-to-end operator tasks | 5,601–6,000 | 400 |
| **Total** | | **6,000** |

The 6,000 steps are the agreed training target, not a current job. Phase 3 must start from the hash-verified Phase 2 final adapter after Phase 2 reaches its 10,000-step target. It must not start from the incomplete 5,200 checkpoint.

The Phase 2 trainer already supports Qwen3.5 multimodal image inputs through its vision collator and adapts the vision and language pathways. Phase 3 binds drawing images to structured interpretation, native builder contracts, documented operation references, source-implemented adapter capabilities, safe ordered plans and verification criteria. Exact installed-version schemas must still be refreshed from the live host before execution; documentation references are not live schemas.

A 6,000-step target is not permission to train on weak or fabricated data. Action-plan mode is gated on actual approved image assets, pinned source-pack revisions/licences, host-specific tool capability references, native floor-plan/MEP contract definitions, image and JSONL hashes, split-family isolation, and a zero-optimizer image-conditioned smoke test. Plans count as zero native execution traces. The separate native release gate requires real desktop creation, editing, undo and save/close/reopen receipts in each host. Evaluate held-out validation every 500 steps; never use the test split for gradient updates.


Phase 3 has two separable outputs:

- **Runtime implementation:** connect live UI observation, image interpretation, typed action planning, approved native execution, verification, undo and persistence in the four hosts.
- **Verified demonstration corpus:** record genuine, successful image-to-native tasks so the model can be evaluated and, where evidence shows a model-level weakness, receive targeted supervised fine-tuning.

Do not launch another arbitrary 5,000- or 10,000-step job. Do not assume that more optimizer steps will repair missing adapters or disconnected execution routes.

The phase-3 model lineage should normally be sequential: use the accepted Phase 2 final adapter as the starting point for any targeted Phase 3 fine-tune, with an explicit base/checkpoint fingerprint and training receipt. Phase 1 and Phase 2 are already a lineage (Phase 2 started from Phase 1 weights). Do not independently train three unrelated adapters and blindly average their weights. If Phase 3 runtime tests pass without more fine-tuning, do not train merely to create another number.

## 4. Reference-image-to-native-project pipeline

Each reconstruction task carries its original visual input and a source/requirements identity. In the action-plan training mode, the target is an independent host-specific proposed native plan for each host; no host may reuse another host's command sequence as if it were native. For the later native execution gate, the exact same reference bundle and confirmed requirements must be replayed independently in all four hosts and each must save its own native project.

Edit, undo, recovery, save, close and reopen are state/action tasks, not engineering-image lessons. They require native before/after state and execution receipts, not a separate drawing image. A live host screenshot may still be retained to ground visible controls.

### 4.1 Input packet

- Original full-resolution user-owned or appropriately licensed drawing sheet/image.
- A source manifest with provenance, permission/licence, hash and split.
- Confirmed task brief, drawing title, drawing discipline, units, scale and applicable standard where known.
- All related sheets needed to interpret the task: separate storeys, elevations, sections, details, schedules, legends and mechanical views.
- Explicit uncertainty list. Do not infer a dimension, scale, floor height, material, mechanical fit or code requirement that is not visible or confirmed.

### 4.2 Visual and engineering interpretation

The model/runtime must identify and preserve, as applicable. In action-plan training, these are expected interpretation targets to be derived from the supplied raster evidence; they are not values to be fabricated or silently prefilled:

- Drawing border/title block, drawing orientation, view names and scales.
- Dimension strings, extension lines, grids, datums, levels and coordinate references.
- Line weights/types, boundaries, hatching, centre lines and hidden lines.
- Room/space names, walls, doors, windows, door swings, stairs, landings, voids and circulation.
- Floor-to-floor heights, floor-to-ceiling clear heights, slab thicknesses and service zones as separate concepts.
- Mechanical orthographic/isometric views, sections, dimensions, holes, radii, threads, tolerances, datums, parts and assembly relationships.
- Electrical, HVAC and plumbing symbols, devices, routes, equipment, terminals, fixtures, risers and connectivity where those disciplines are in scope.

The result of interpretation is a structured, inspectable drawing specification with source-image coordinates and confidence/uncertainty. It is not yet native geometry.

### 4.3 Native reconstruction

1. Establish the host, version, active document and units.
2. Resolve image coordinates into drawing/model coordinates using known dimensions, scale or confirmed control points. If scale is unknown, ask or mark the result schematic; never fabricate a metric scale.
3. Build a semantic target graph (objects, dimensions, relationships, levels, constraints and annotations).
4. Map each planned operation to an exact live host tool schema and observed UI surface.
5. Execute in small, verifiable transactions.
6. Inspect actual native object IDs, parameters, geometry, constraints, hosting, connectivity and relationships.
7. Compare the native result with the reference: dimensions, topology, object count, placement, labels, openings, floor relationships, feature/assembly structure and other task-specific checks.
8. Correct detected errors using native operations; preserve an undo path.
9. Save, close, reopen and independently verify the native file.

An approximate visual similarity score alone is not enough. A floor plan must also have correct room access, wall/opening relationships and dimensional logic. A Revit model must have native BIM semantics; a group of lines is not a BIM model. A mechanical solid must have valid geometry and preserve the drawing's dimensions, datum and feature/assembly intent.

## 5. Four-host execution architecture

The same user intent and acceptance checks may be shared, but each host must use its own native object model and tool schemas.

| Host | Native execution surface | Required operation families |
|---|---|---|
| AutoCAD | Version-specific .NET/ObjectARX adapter and Editor/Database APIs; real command identifiers where appropriate | LINE, ARC, PLINE, OFFSET, TRIM, EXTEND, FILLET, selection, layers, dimensions, blocks, 2D drafting, 3D solids and native DWG persistence |
| Revit | Exact-year Revit API, transactions, ExternalEvent and native family/element APIs | Levels, grids, walls, rooms, doors/windows hosted on walls, floors, slabs, roofs, actual 3D stairs, views, elevations, sections, schedules and connected MEP systems |
| FreeCAD | Installed FreeCAD Python API, FreeCADGui, Qt/QAction and workbench APIs | Draft, Sketcher geometry/constraints, Part, PartDesign Body/Pad/Pocket/Revolution/Fillet/Chamfer, Arch/BIM, TechDraw, workbench selection and document transactions |
| BIMCraft | Live MCP `tools/list`, exact tool input schemas, `list_commands` and native project APIs | Actual exposed wall/floor/room/opening/column/detail/dimension/view/service operations; existing-element edit and undo only when the live host exposes a verified operation |

### Important implementation rule

A toolbar screenshot/icon is visual evidence used to recognise and ground a control. It is **not** a safe execution mechanism by itself. Mouse-coordinate replay is brittle and must not be the primary cross-version automation path.

The executable action must be resolved through a typed native adapter/API or live MCP tool, with a versioned schema. The trace must bind the visual control to that exact executable tool. If a host has a visible control but no safe callable native operation, NextAI must report that it is unavailable; it must not hallucinate an execution.

For Autodesk versions, compile evidence and real desktop-load evidence are separate. 2014 requires the actual local ObjectARX 2014 SDK/API. Every installed major year and relevant update/runtime combination must be tested separately. A 20/20 CI run is compile/contract evidence, not proof that all customer installations load correctly.

## 6. Complete UI/tool classification — required inventory, not a guessed icon count

The current 114 entries are native operation definitions, not 114 captured toolbar icons and not an exhaustive inventory of every control in every product year.

Build a live, version-specific catalogue from the running application. Every discovered surface must carry:

- Host, product version, update/build and session/process ID.
- Stable surface ID and surface type: ribbon button, toolbar action, menu item, workbench action or MCP tool/command.
- Exact tab/workbench, panel/toolbar and menu path.
- Visible label, tooltip/description, shortcut and native command identifier where available.
- Icon/visual asset when available, with relative path and SHA-256. Also retain a screenshot of the active UI region with evidence of its source process/version; a label-only record does not satisfy visual recognition.
- Visible/enabled/active state.
- Exact native tool ID, schema version and input-schema SHA-256.
- Preconditions, parameters, expected native result, undo support and verification procedure.
- Availability by exact host version; unsupported or unexposed controls must be marked as such.

Group controls into capability families:

1. Workspace, document, view, selection and property inspection.
2. Geometry primitives: line, polyline, arc, circle, curve, point and region/sketch.
3. Modify/edit: move, copy, rotate, mirror, offset, trim, extend, fillet, chamfer, split, join, align and array.
4. Dimensions, constraints, annotations, text, symbols, layers, materials and properties.
5. Architectural spaces and elements: walls, partitions, rooms, doors, windows, stairs, landings, floors, slabs, roofs, columns and grids.
6. BIM semantics and hosting: levels, categories, families/types, hosted instances, room boundaries, parameters and relationships.
7. Views and documentation: plans, sections, elevations, details, schedules, sheets and exports.
8. MEP: electrical, HVAC/mechanical building services and plumbing systems.
9. Mechanical design: sketches, constraints, solids, features, parts, assemblies and drawing views.
10. Persistence/recovery: transactions, undo/redo, save, close, reopen, recompute and file integrity.

The catalogue must report counts by host, year, capability family, available/executable state and visual-evidence completeness. The 32/26/27/29 historical reference split may be retained for provenance; it must not be presented as the complete live inventory.

## 7. Evidence record — what qualifies as a positive operator demonstration

A positive Phase 3 record is one complete, real application session. It must include:

- Original reference image/drawing and any related sheets, with hashes and legal provenance.
- Actual host UI screenshot(s) showing the active app/version and visible controls; icon crops/assets where available, each bound to stable surface IDs.
- Full live UI catalogue and exact native tool schemas from the same session.
- Model input containing the image(s), confirmed brief, observed workspace and live catalogue.
- Model-produced typed action plan.
- User approval event for mutations.
- Each executed action with exact UI surface reference, tool ID/schema, arguments, transaction/execution ID and native result.
- Before/after native state hashes and evidence.
- Geometry/semantic/dimensional validation results, including failed checks and recovery attempts.
- Edit and native undo evidence demonstrating restoration of the prior state; these state-operation records do not require a separate engineering reference drawing.
- Native output file, save receipt, close receipt, reopen receipt, reopened state hash and independent verification.
- Exact app year/update/build and connector/runtime version.

Never use a documentation page, generated tool call, proposed plan, dry-run, fabricated screenshot, fake command output, mocked host or incomplete save as a successful execution trace.

Use separate train/validation/test projects and source-image hashes. The same project lineage or source drawing must not leak across splits. Held-out tasks must not be used for training or prompt tuning.

## 8. Training data and visual reconstruction strategy

Phase 3 must be grounded in **paired examples**:

`reference drawing/image + confirmed brief + live UI/tool catalogue
→ model action plan
→ successful native operation trace
→ saved native output + independent checks`

Use three complementary sources:

1. **Real user-owned/licensed drawings:** apartment plans, larger houses/mansions, distinct multi-storey floor plans, elevations, sections and mechanical drawings.
2. **Procedurally generated reference sheets:** create valid, dimensionally consistent plan/mechanical drawing variants from structured source geometry, then verify that the source drawing is coherent before admitting it.
3. **Real application captures:** run those tasks in the actual application and record the controls, native APIs, actions, corrections and final project.

Generated images must not be treated as ground truth merely because they look plausible. Every generated drawing must have a known source geometry/specification and independent validation. The native result must be built in the application and saved in its real file format.

Prioritise image-to-native tasks, not additional generic engineering Q&A. Cover at least:

- Individual apartments and multi-unit floorplates; one to ten-bedroom programmes.
- Larger houses/mansions and multi-storey buildings.
- Distinct ground/first/higher floors, dog-leg and half-turn stairs, landings, slab openings, voids/double-height spaces, roofs, elevations and sections.
- Electrical, HVAC and plumbing drawings coordinated with the same building/levels.
- Mechanical part drawings with orthographic and isometric views, dimensions, sections, holes, radii, datums and tolerances; plus assemblies where reference evidence exists.

The Phase 3 builder's 50 training / 10 validation / 10 test traces per host is only its initial evidence-admission floor. The full 6,000-step training run has a stricter gate: at least 750 unique verified training task-session records per host (3,000 total), plus at least 75 validation and 75 held-out test records per host (300 each). At effective batch size 2, 6,000 optimizer updates expose 12,000 training records, giving approximately four passes over 3,000 distinct training sessions. Expand coverage by capability family and exact host version. A single session may contain many actions, but repeated actions on one easy drawing must not masquerade as broad task coverage. The trainer must verify the actual split files and SHA-256 hashes before downloading/starting the model.

## 9. Two blind reconstruction challenges

Before the Phase 3 run, reserve two separate reference packages as **held-out blind challenges**. The user supplies or approves the actual references; do not train on them or use them for prompt tuning.

### Challenge A — architectural building plus same-building MEP package

A real multi-storey residential drawing set, preferably a larger house/mansion, with separate ground and upper-floor architectural plans and separate ground- and upper-floor electrical, HVAC/mechanical-services and plumbing plans, all for that same building. Include elevations, sections, dimensions, schedules and risers where available.

Expected output:

- Reconstruct the exact same original drawing bundle independently in AutoCAD, Revit, FreeCAD and BIMCraft, using each host's own live native tools and exact schemas.
- Save four separate native projects. Exporting/converting one host's output into another host is not an acceptable reconstruction.
- Preserve room schedules, dimensions, external/internal walls, doors/windows, circulation, stair/landing, level identities and slab opening/void relationships. Reconstruct separate electrical, HVAC/mechanical-services and plumbing drawings/systems, coordinated with those same rooms, floors, shafts, openings and risers; verify connectivity and clashes where the native host supports it.
- Produce any requested elevations/sections from the same coordinated building model.
- Save, close, reopen and verify each host's native file.

### Challenge B — mechanical drawing package

A dimensioned mechanical component or assembly drawing with multiple orthographic views, a section and an isometric/reference view where available.

Expected output:

- Reconstruct editable 2D drawing geometry and dimensions in AutoCAD.
- Build parametric sketch/feature/solid geometry and drawing views in FreeCAD.
- In Revit and BIMCraft, test the relevant supported building-services/mechanical MEP operation families rather than falsely requiring machining features those BIM applications do not expose as native capabilities.
- Preserve dimensions, datums, hole/feature relationships, part identity and assembly constraints where applicable.
- Save, close, reopen and verify native outputs.

Both challenges must test the model, not a hand-authored precomputed result. The application adapters may perform approved deterministic operations, but NextAI must select and sequence them from the image/brief and live context. Record failures; do not manually repair the result and report it as model success.

Two blind challenges are a decisive demonstration, not a statistically sufficient release benchmark. The wider held-out per-host practical exam remains necessary.

## 10. Runtime implementation work packages

### WP1 — connect the assistant to the action-plan broker

- Replace the proposal-only final handoff for supported tasks with a shared typed action-plan route.
- Preserve the architectural interview and approval preview; it remains useful for missing information and safety.
- After approval, dispatch each typed action to the selected host adapter.
- Re-observe the workspace after each operation batch and update the model's context.
- Never report success until the host returns a real result.

### WP2 — complete host-specific tool registries and execution

- Enumerate live tools from each host/version.
- Map visible UI surfaces to exact tool IDs/schemas.
- Add the missing required editing, selection, dimension, undo and persistence operations.
- Fail closed on unknown tool, mismatched version, missing schema or unsupported feature.

### WP3 — visual UI and reference-drawing evidence

- Capture the actual host UI and relevant ribbon/toolbar/workbench/MCP surface.
- Preserve icon/visual assets where the host exposes them, plus screenshots/crops when an icon is not separately exposed.
- Bind each visual asset to the exact control ID and native schema.
- For drawing tasks, pass the reference image and live UI evidence to the multimodal model context. For edit/undo/recovery tasks, use native state/action evidence; do not manufacture a drawing-image requirement.
- Do not confuse a screenshot of a toolbar with a successful command execution.

### WP4 — verification, undo and persistence

- Add independent before/edit/undo state checks in each host.
- Use real host undo stacks; a transaction rollback before commit is not a substitute for undoing a committed edit.
- Verify the saved file after a clean close/reopen.
- Maintain separate acceptance copies; never overwrite the user's source drawing.

### WP5 — installer and version matrix

- Make the single Windows installer discover the applications already installed.
- Install the corresponding native connector/workbench automatically, with minimal user interaction.
- Display the NextAI panel/workspace at application startup.
- The user should not install Python, SDKs or manually locate program folders.
- Test customer-PC installation and startup for each claimed version; clearly report unsupported/multiple/ambiguous installations rather than guessing.
- Keep the local model/runtime package separate from proprietary Autodesk API binaries.

### WP6 — fixed operator training, evaluation and runtime correction

- Capture the real native execution traces and complete the strict four-host paired-reference data gate.
- Run the CPU preflight and multimodal smoke test before GPU submission.
- Start the fixed 6,000-step targeted operator fine-tune only from the receipt-verified Phase 2 final adapter at global step 10,000 (16,000 cumulative).
- Evaluate every 500 steps against held-out validation; keep test projects and source bundles fully excluded from gradient updates and prompt tuning.
- Fix deterministic connector, schema, runtime, geometry, version, undo and persistence failures in software. Fine-tuning cannot substitute for missing host execution code or unsupported native tools.
- Publish a separate Phase 3 step/data/hash/lineage/evaluation receipt; only report success at the actual completed step count.

## 11. Acceptance gates — no self-certification

Each claimed host/version must pass in the actual desktop application:

`Inspect → Interpret → Plan → Approve → Create → Edit → Undo → Save → Close → Reopen → Verify`

Host-specific checks:

- **AutoCAD:** real DWG entities/geometry, units, layers, dimensions, selection, independent edit, committed native UNDO, save and reopen. AutoCAD 2014 needs the real local SDK/desktop test.
- **Revit:** native levels, walls, rooms and hosted family instances; native floor/slab/roof and true 3D stairs where required; real edit and Revit undo; semantic and save/reopen verification.
- **FreeCAD:** visible workbench/tool UI; native Sketcher constraints and/or PartDesign/Arch objects; interactive edit; actual undo; FCStd save/reopen. Headless macros alone do not prove visible toolbar operation.
- **BIMCraft:** live MCP schemas; native creation and edit of existing elements; a verified undo/rollback mechanism; project save/reopen. Wall/floor creation alone does not pass.

Minimum numerical scoring is not a substitute for critical checks. Every critical geometry, semantic, undo and persistence check must pass. A compile-only, CI-only, CLI-only or simulated result cannot be reported as desktop acceptance.

## 12. What can progress before the next Kaggle GPU quota

The GPU pause must not stop implementation work.

Work that can proceed without a new GPU run:

1. Connect assistant → typed action-plan broker → host adapters.
2. Expand and test the live tool maps and exact schema binding.
3. Implement UI/icon/screenshot evidence capture.
4. Implement image-to-native reconstruction orchestration and dimensional/topology comparison.
5. Implement host edit/undo/save/close/reopen acceptance routines.
6. Rebuild the Windows installer and perform available real-host tests.
7. Prepare the two blind challenge harnesses and held-out metrics.

Do not claim that a task ran in an application unless that application was actually available and the native receipt exists. Where a licensed Windows host or local SDK is unavailable, record the exact blocker and leave the test BLOCKED.

## 13. Phase 3 completion definition

Phase 3 is complete only when:

- The assistant is connected end-to-end to approved native action-plan execution.
- Live UI/tool discovery captures each application's real icons, ribbon/workbench/MCP controls and exact tool schemas in all four applications.
- The same architectural and same-building MEP reference bundles are independently reconstructed into four host-native projects, one per application.
- All four hosts pass their real edit/undo/save/close/reopen acceptance.
- The two blind challenges pass with independent evidence.
- Host-year installation/load acceptance is reported separately.
- Any Phase 3 model fine-tune has its own verified data, steps, lineage and held-out results.
- The final Windows package installs the supported integrations without requiring a nontechnical engineer to perform developer setup.

There is no separate future "operator phase" after this. Further work after acceptance is ordinary product maintenance, new capability development and version support—not a deferral of the core operator.

---

## 14. First execution order

1. Audit the current assistant handoff and native action-plan broker; connect them end-to-end.
2. Add a four-host tool registry with exact version/schema/UI-surface bindings.
3. Add visual capture for toolbar/ribbon/workbench/MCP controls and link the assets to their native tools.
4. Implement image-to-native task orchestration for architectural, same-building MEP and mechanical reference packets.
5. Complete real edit/undo/save/reopen acceptance in each host.
6. Run the two blind reconstruction challenges and the wider held-out exam.
7. Submit the fixed 6,000-step Phase 3 operator fine-tune only after the Phase 2 final receipt, the four-host trace dataset, the paired-reference gate and the multimodal smoke test all pass.

**Release promise prohibited:** no statement that NextAI is an operator until the actual desktop acceptance receipts prove it.

Phase 3 has two separable outputs:

- **Runtime implementation:** connect live UI observation, image interpretation, typed action planning, approved native execution, verification, undo and persistence in the four hosts.
- **Verified demonstration corpus:** record genuine, successful image-to-native tasks so the model can be evaluated and, where evidence shows a model-level weakness, receive targeted supervised fine-tuning.

Do not launch another arbitrary 5,000- or 10,000-step job. Do not assume that more optimizer steps will repair missing adapters or disconnected execution routes.

The phase-3 model lineage should normally be sequential: use the accepted Phase 2 final adapter as the starting point for any targeted Phase 3 fine-tune, with an explicit base/checkpoint fingerprint and training receipt. Phase 1 and Phase 2 are already a lineage (Phase 2 started from Phase 1 weights). Do not independently train three unrelated adapters and blindly average their weights. If Phase 3 runtime tests pass without more fine-tuning, do not train merely to create another number.

## 4. Reference-image-to-native-project pipeline

Each reconstruction task must carry its original visual input and its resulting host-native project. For architecture and coordinated same-building MEP, the exact same reference bundle and confirmed requirements must be replayed independently in all four hosts; no host may use another host's completed project as its starting output.

Edit, undo, recovery, save, close and reopen are state/action tasks, not engineering-image lessons. They require native before/after state and execution receipts, not a separate drawing image. A live host screenshot may still be retained to ground visible controls.

### 4.1 Input packet

- Original full-resolution user-owned or appropriately licensed drawing sheet/image.
- A source manifest with provenance, permission/licence, hash and split.
- Confirmed task brief, drawing title, drawing discipline, units, scale and applicable standard where known.
- All related sheets needed to interpret the task: separate storeys, elevations, sections, details, schedules, legends and mechanical views.
- Explicit uncertainty list. Do not infer a dimension, scale, floor height, material, mechanical fit or code requirement that is not visible or confirmed.

### 4.2 Visual and engineering interpretation

The model/runtime must identify and preserve, as applicable:

- Drawing border/title block, drawing orientation, view names and scales.
- Dimension strings, extension lines, grids, datums, levels and coordinate references.
- Line weights/types, boundaries, hatching, centre lines and hidden lines.
- Room/space names, walls, doors, windows, door swings, stairs, landings, voids and circulation.
- Floor-to-floor heights, floor-to-ceiling clear heights, slab thicknesses and service zones as separate concepts.
- Mechanical orthographic/isometric views, sections, dimensions, holes, radii, threads, tolerances, datums, parts and assembly relationships.
- Electrical, HVAC and plumbing symbols, devices, routes, equipment, terminals, fixtures, risers and connectivity where those disciplines are in scope.

The result of interpretation is a structured, inspectable drawing specification with source-image coordinates and confidence/uncertainty. It is not yet native geometry.

### 4.3 Native reconstruction

1. Establish the host, version, active document and units.
2. Resolve image coordinates into drawing/model coordinates using known dimensions, scale or confirmed control points. If scale is unknown, ask or mark the result schematic; never fabricate a metric scale.
3. Build a semantic target graph (objects, dimensions, relationships, levels, constraints and annotations).
4. Map each planned operation to an exact live host tool schema and observed UI surface.
5. Execute in small, verifiable transactions.
6. Inspect actual native object IDs, parameters, geometry, constraints, hosting, connectivity and relationships.
7. Compare the native result with the reference: dimensions, topology, object count, placement, labels, openings, floor relationships, feature/assembly structure and other task-specific checks.
8. Correct detected errors using native operations; preserve an undo path.
9. Save, close, reopen and independently verify the native file.

An approximate visual similarity score alone is not enough. A floor plan must also have correct room access, wall/opening relationships and dimensional logic. A Revit model must have native BIM semantics; a group of lines is not a BIM model. A mechanical solid must have valid geometry and preserve the drawing's dimensions, datum and feature/assembly intent.

## 5. Four-host execution architecture

The same user intent and acceptance checks may be shared, but each host must use its own native object model and tool schemas.

| Host | Native execution surface | Required operation families |
|---|---|---|
| AutoCAD | Version-specific .NET/ObjectARX adapter and Editor/Database APIs; real command identifiers where appropriate | LINE, ARC, PLINE, OFFSET, TRIM, EXTEND, FILLET, selection, layers, dimensions, blocks, 2D drafting, 3D solids and native DWG persistence |
| Revit | Exact-year Revit API, transactions, ExternalEvent and native family/element APIs | Levels, grids, walls, rooms, doors/windows hosted on walls, floors, slabs, roofs, actual 3D stairs, views, elevations, sections, schedules and connected MEP systems |
| FreeCAD | Installed FreeCAD Python API, FreeCADGui, Qt/QAction and workbench APIs | Draft, Sketcher geometry/constraints, Part, PartDesign Body/Pad/Pocket/Revolution/Fillet/Chamfer, Arch/BIM, TechDraw, workbench selection and document transactions |
| BIMCraft | Live MCP `tools/list`, exact tool input schemas, `list_commands` and native project APIs | Actual exposed wall/floor/room/opening/column/detail/dimension/view/service operations; existing-element edit and undo only when the live host exposes a verified operation |

### Important implementation rule

A toolbar screenshot/icon is visual evidence used to recognise and ground a control. It is **not** a safe execution mechanism by itself. Mouse-coordinate replay is brittle and must not be the primary cross-version automation path.

The executable action must be resolved through a typed native adapter/API or live MCP tool, with a versioned schema. The trace must bind the visual control to that exact executable tool. If a host has a visible control but no safe callable native operation, NextAI must report that it is unavailable; it must not hallucinate an execution.

For Autodesk versions, compile evidence and real desktop-load evidence are separate. 2014 requires the actual local ObjectARX 2014 SDK/API. Every installed major year and relevant update/runtime combination must be tested separately. A 20/20 CI run is compile/contract evidence, not proof that all customer installations load correctly.

## 6. Complete UI/tool classification — required inventory, not a guessed icon count

The current 114 entries are native operation definitions, not 114 captured toolbar icons and not an exhaustive inventory of every control in every product year.

Build a live, version-specific catalogue from the running application. Every discovered surface must carry:

- Host, product version, update/build and session/process ID.
- Stable surface ID and surface type: ribbon button, toolbar action, menu item, workbench action or MCP tool/command.
- Exact tab/workbench, panel/toolbar and menu path.
- Visible label, tooltip/description, shortcut and native command identifier where available.
- Icon/visual asset when available, with relative path and SHA-256. Also retain a screenshot of the active UI region with evidence of its source process/version; a label-only record does not satisfy visual recognition.
- Visible/enabled/active state.
- Exact native tool ID, schema version and input-schema SHA-256.
- Preconditions, parameters, expected native result, undo support and verification procedure.
- Availability by exact host version; unsupported or unexposed controls must be marked as such.

Group controls into capability families:

1. Workspace, document, view, selection and property inspection.
2. Geometry primitives: line, polyline, arc, circle, curve, point and region/sketch.
3. Modify/edit: move, copy, rotate, mirror, offset, trim, extend, fillet, chamfer, split, join, align and array.
4. Dimensions, constraints, annotations, text, symbols, layers, materials and properties.
5. Architectural spaces and elements: walls, partitions, rooms, doors, windows, stairs, landings, floors, slabs, roofs, columns and grids.
6. BIM semantics and hosting: levels, categories, families/types, hosted instances, room boundaries, parameters and relationships.
7. Views and documentation: plans, sections, elevations, details, schedules, sheets and exports.
8. MEP: electrical, HVAC/mechanical building services and plumbing systems.
9. Mechanical design: sketches, constraints, solids, features, parts, assemblies and drawing views.
10. Persistence/recovery: transactions, undo/redo, save, close, reopen, recompute and file integrity.

The catalogue must report counts by host, year, capability family, available/executable state and visual-evidence completeness. The 32/26/27/29 historical reference split may be retained for provenance; it must not be presented as the complete live inventory.

## 7. Evidence record — what qualifies as a positive operator demonstration

A positive Phase 3 record is one complete, real application session. It must include:

- Original reference image/drawing and any related sheets, with hashes and legal provenance.
- Actual host UI screenshot(s) showing the active app/version and visible controls; icon crops/assets where available, each bound to stable surface IDs.
- Full live UI catalogue and exact native tool schemas from the same session.
- Model input containing the image(s), confirmed brief, observed workspace and live catalogue.
- Model-produced typed action plan.
- User approval event for mutations.
- Each executed action with exact UI surface reference, tool ID/schema, arguments, transaction/execution ID and native result.
- Before/after native state hashes and evidence.
- Geometry/semantic/dimensional validation results, including failed checks and recovery attempts.
- Edit and native undo evidence demonstrating restoration of the prior state.
- Native output file, save receipt, close receipt, reopen receipt, reopened state hash and independent verification.
- Exact app year/update/build and connector/runtime version.

Never use a documentation page, generated tool call, proposed plan, dry-run, fabricated screenshot, fake command output, mocked host or incomplete save as a successful execution trace.

Use separate train/validation/test projects and source-image hashes. The same project lineage or source drawing must not leak across splits. Held-out tasks must not be used for training or prompt tuning.

## 8. Training data and visual reconstruction strategy

Phase 3 must be grounded in **paired examples**:

`reference drawing/image + confirmed brief + live UI/tool catalogue
→ model action plan
→ successful native operation trace
→ saved native output + independent checks`

Use three complementary sources:

1. **Real user-owned/licensed drawings:** apartment plans, larger houses/mansions, distinct multi-storey floor plans, elevations, sections and mechanical drawings.
2. **Procedurally generated reference sheets:** create valid, dimensionally consistent plan/mechanical drawing variants from structured source geometry, then verify that the source drawing is coherent before admitting it.
3. **Real application captures:** run those tasks in the actual application and record the controls, native APIs, actions, corrections and final project.

Generated images must not be treated as ground truth merely because they look plausible. Every generated drawing must have a known source geometry/specification and independent validation. The native result must be built in the application and saved in its real file format.

Prioritise image-to-native tasks, not additional generic engineering Q&A. Cover at least:

- Individual apartments and multi-unit floorplates; one to ten-bedroom programmes.
- Larger houses/mansions and multi-storey buildings.
- Distinct ground/first/higher floors, dog-leg and half-turn stairs, landings, slab openings, voids/double-height spaces, roofs, elevations and sections.
- Electrical, HVAC and plumbing drawings coordinated with the same building/levels.
- Mechanical part drawings with orthographic and isometric views, dimensions, sections, holes, radii, datums and tolerances; plus assemblies where reference evidence exists.

The 50/10/10-per-host Phase 3 builder threshold is only a preliminary admission floor. The full 6,000-step gate remains 750/75/75 verified native task sessions per host and additionally requires 1,000/100/100 paired reference groups per split: 469/47/47 architecture groups and 281/28/28 same-building MEP groups each independently rebuilt in all four hosts; plus 250/25/25 mechanical component/assembly groups independently rebuilt in AutoCAD and FreeCAD. This produces 3,500/350/350 native paired sessions across the split totals, with AutoCAD and FreeCAD above the per-host floor because of mechanical tasks. The quotas are proposed requirements, not a claim that the corresponding images/traces have been captured. Keep each reference group and its source family inside one split. A single session may contain many actions; repeated actions on one easy drawing must not masquerade as broad task coverage.

## 9. Two blind reconstruction challenges

Before the Phase 3 run, reserve two separate reference packages as **held-out blind challenges**. The user supplies or approves the actual references; do not train on them or use them for prompt tuning.

### Challenge A — architectural building package

A real multi-storey residential drawing set, preferably a larger house/mansion, with separate ground and upper-floor plans and, where available, elevations, sections, dimensions and schedules.

Expected output:

- Reconstruct the exact same original drawing bundle independently in AutoCAD, Revit, FreeCAD and BIMCraft, using each host's own live native tools and exact schemas.
- Save four separate native projects. Exporting/converting one host's output into another host is not an acceptable reconstruction.
- Preserve room schedules, dimensions, external/internal walls, doors/windows, circulation, stair/landing, level identities and slab opening/void relationships.
- Produce any requested elevations/sections from the same coordinated building model.
- Save, close, reopen and verify each host's native file.

### Challenge B — mechanical drawing package

A dimensioned mechanical component or assembly drawing with multiple orthographic views, a section and an isometric/reference view where available.

Expected output:

- Reconstruct editable 2D drawing geometry and dimensions in AutoCAD.
- Build parametric sketch/feature/solid geometry and drawing views in FreeCAD.
- In Revit and BIMCraft, test the relevant supported building-services/mechanical MEP operation families rather than falsely requiring machining features those BIM applications do not expose as native capabilities.
- Preserve dimensions, datums, hole/feature relationships, part identity and assembly constraints where applicable.
- Save, close, reopen and verify native outputs.

Both challenges must test the model, not a hand-authored precomputed result. The application adapters may perform approved deterministic operations, but NextAI must select and sequence them from the image/brief and live context. Record failures; do not manually repair the result and report it as model success.

Two blind challenges are a decisive demonstration, not a statistically sufficient release benchmark. The wider held-out per-host practical exam remains necessary.

## 10. Runtime implementation work packages

### WP1 — connect the assistant to the action-plan broker

- Replace the proposal-only final handoff for supported tasks with a shared typed action-plan route.
- Preserve the architectural interview and approval preview; it remains useful for missing information and safety.
- After approval, dispatch each typed action to the selected host adapter.
- Re-observe the workspace after each operation batch and update the model's context.
- Never report success until the host returns a real result.

### WP2 — complete host-specific tool registries and execution

- Enumerate live tools from each host/version.
- Map visible UI surfaces to exact tool IDs/schemas.
- Add the missing required editing, selection, dimension, undo and persistence operations.
- Fail closed on unknown tool, mismatched version, missing schema or unsupported feature.

### WP3 — visual UI and reference-drawing evidence

- Capture the actual host UI and relevant ribbon/toolbar/workbench/MCP surface.
- Preserve icon/visual assets where the host exposes them, plus screenshots/crops when an icon is not separately exposed.
- Bind each visual asset to the exact control ID and native schema.
- Pass the reference image and live UI evidence to the multimodal model context.
- Do not confuse a screenshot of a toolbar with a successful command execution.

### WP4 — verification, undo and persistence

- Add independent before/edit/undo state checks in each host.
- Use real host undo stacks; a transaction rollback before commit is not a substitute for undoing a committed edit.
- Verify the saved file after a clean close/reopen.
- Maintain separate acceptance copies; never overwrite the user's source drawing.

### WP5 — installer and version matrix

- Make the single Windows installer discover the applications already installed.
- Install the corresponding native connector/workbench automatically, with minimal user interaction.
- Display the NextAI panel/workspace at application startup.
- The user should not install Python, SDKs or manually locate program folders.
- Test customer-PC installation and startup for each claimed version; clearly report unsupported/multiple/ambiguous installations rather than guessing.
- Keep the local model/runtime package separate from proprietary Autodesk API binaries.

### WP6 — fixed operator training, evaluation and runtime correction

- Capture the real native execution traces and complete the strict four-host paired-reference data gate.
- Run the CPU preflight and multimodal smoke test before GPU submission.
- Start the fixed 6,000-step targeted operator fine-tune only from the receipt-verified Phase 2 final adapter at global step 10,000 (16,000 cumulative).
- Evaluate every 500 steps against held-out validation; keep test projects and source bundles fully excluded from gradient updates and prompt tuning.
- Fix deterministic connector, schema, runtime, geometry, version, undo and persistence failures in software. Fine-tuning cannot substitute for missing host execution code or unsupported native tools.
- Publish a separate Phase 3 step/data/hash/lineage/evaluation receipt; only report success at the actual completed step count.

## 11. Acceptance gates — no self-certification

Each claimed host/version must pass in the actual desktop application:

`Inspect → Interpret → Plan → Approve → Create → Edit → Undo → Save → Close → Reopen → Verify`

Host-specific checks:

- **AutoCAD:** real DWG entities/geometry, units, layers, dimensions, selection, independent edit, committed native UNDO, save and reopen. AutoCAD 2014 needs the real local SDK/desktop test.
- **Revit:** native levels, walls, rooms and hosted family instances; native floor/slab/roof and true 3D stairs where required; real edit and Revit undo; semantic and save/reopen verification.
- **FreeCAD:** visible workbench/tool UI; native Sketcher constraints and/or PartDesign/Arch objects; interactive edit; actual undo; FCStd save/reopen. Headless macros alone do not prove visible toolbar operation.
- **BIMCraft:** live MCP schemas; native creation and edit of existing elements; a verified undo/rollback mechanism; project save/reopen. Wall/floor creation alone does not pass.

Minimum numerical scoring is not a substitute for critical checks. Every critical geometry, semantic, undo and persistence check must pass. A compile-only, CI-only, CLI-only or simulated result cannot be reported as desktop acceptance.

## 12. What can progress before the next Kaggle GPU quota

The GPU pause must not stop implementation work.

Work that can proceed without a new GPU run:

1. Connect assistant → typed action-plan broker → host adapters.
2. Expand and test the live tool maps and exact schema binding.
3. Implement UI/icon/screenshot evidence capture.
4. Implement image-to-native reconstruction orchestration and dimensional/topology comparison.
5. Implement host edit/undo/save/close/reopen acceptance routines.
6. Rebuild the Windows installer and perform available real-host tests.
7. Prepare the two blind challenge harnesses and held-out metrics.

Do not claim that a task ran in an application unless that application was actually available and the native receipt exists. Where a licensed Windows host or local SDK is unavailable, record the exact blocker and leave the test BLOCKED.

## 13. Phase 3 completion definition

Phase 3 is complete only when:

- The assistant is connected end-to-end to approved native action-plan execution.
- Live UI/tool discovery captures each application's real icons, ribbon/workbench/MCP controls and exact tool schemas in all four applications.
- The same architectural and same-building MEP reference bundles are independently reconstructed into four host-native projects, one per application.
- All four hosts pass their real edit/undo/save/close/reopen acceptance.
- The two blind challenges pass with independent evidence.
- Host-year installation/load acceptance is reported separately.
- Any Phase 3 model fine-tune has its own verified data, steps, lineage and held-out results.
- The final Windows package installs the supported integrations without requiring a nontechnical engineer to perform developer setup.

There is no separate future "operator phase" after this. Further work after acceptance is ordinary product maintenance, new capability development and version support—not a deferral of the core operator.

---

## 14. First execution order

1. Audit the current assistant handoff and native action-plan broker; connect them end-to-end.
2. Add a four-host tool registry with exact version/schema/UI-surface bindings.
3. Add visual capture for toolbar/ribbon/workbench/MCP controls and link the assets to their native tools.
4. Implement image-to-native task orchestration for architectural and mechanical reference packets.
5. Complete real edit/undo/save/reopen acceptance in each host.
6. Run the two blind reconstruction challenges and the wider held-out exam.
7. Submit the fixed 6,000-step Phase 3 operator fine-tune only after the Phase 2 final receipt, the four-host trace dataset, the paired-reference gate and the multimodal smoke test all pass.

**Release promise prohibited:** no statement that NextAI is an operator until the actual desktop acceptance receipts prove it.


## 15. Phase 3 step-budget decision and MEP correction

The proposed fixed Phase 3 target is 6,000 additional optimizer steps as set out in `phase3_training_budget.v1.json`. The model starts from the verified completed Phase 2 final adapter, not from Phase 1 alone and not from the incomplete step-5,200 Phase 2 checkpoint. The architectural blind challenge must include the same building's ground/upper architectural plans plus separate electrical, HVAC/mechanical-services and plumbing drawings; the services must be coordinated with the same floor levels, rooms, shafts, openings and risers. Challenge B remains dimensioned mechanical components/assemblies, with machining geometry tested in AutoCAD and FreeCAD and supported mechanical building-services capability tested in Revit/BIMCraft. Kaggle trains from evidence captured in real Windows host sessions; Kaggle itself is not the environment in which licensed AutoCAD/Revit desktop operations are performed.
