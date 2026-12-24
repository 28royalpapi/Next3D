# Uploaded Plan Studio ZIP — technical transfer audit for NextAI

**Audit date:** 2026-12-24  
**Inspected archive:** `plan-studio-by-eba-main.zip`  
**Archive SHA-256:** `e985c5c8b4e97b91efb110ad8fcc10c5e766cfd3a956c171402f7e0704b2cf6f`  
**Archive size:** 13,078,849 bytes compressed; 17,225,998 bytes extracted; 260 ZIP entries.  
**Review mode:** static source, schema, sample and test inspection. The archive's scripts and binaries were not executed.

## Executive finding

The ZIP is the source of **Plan Studio by EBA**, a substantial local deterministic C#/.NET residential layout engine plus a local browser review/editing workbench and an agent skill. It is not a trained AI model.

The archive contains 88 C# files, 11 Python files, 11 JavaScript files, 20 C# test files, versioned JSON schemas, 16 sample floor/site briefs and 10 PNG images. It contains **no model weights** (`.safetensors`, `.pt`, `.pth`, `.onnx`, etc.) and no large labelled floor-plan training dataset. Its sample JSON files are input briefs and site descriptions, not a supervised corpus of image → correct plan → native CAD/BIM operation.

**Therefore: do not upload the ZIP as a Kaggle training dataset and expect NextAI to learn to design houses.** Kaggle training on this archive would mostly expose the model to C# implementation text, UI code and configuration. That is not the training signal needed for visual plan understanding, room arrangement or native toolbar execution.

The source is useful in a different way: it gives us an implementation and test reference for how to structure a residential planner. We should translate the *capabilities and acceptance ideas* into NextAI's own independently implemented runtime modules and test suite, then train the multimodal model on real, approved drawings paired with confirmed briefs and successful native execution traces from our four hosts.

## 1. What is inside the ZIP

### Core modules

| Area | Archive components | What they do |
|---|---|---|
| Room/building generation | `FloorPlanGeneration/Generation/` | Single-dwelling layout, connected-room layout search, room templates, multi-unit corridor/unit placement, variants, furniture defaults, candidate scoring |
| Geometry | `FloorPlanGeneration/Geometry/` | Polygon cleanup, intersection/containment predicates, grid snapping, room-proportion helpers and facade analysis |
| Topology | `FloorPlanGeneration/Topology/` | Door connectivity graph and portable hypergraph structures |
| Validation | `FloorPlanGeneration/Validation/` and `FloorPlanEngine.cs` | Input feasibility, room and opening checks, access, geometry, fixed-element and output validation |
| Revision/preservation | `FloorPlanGeneration.Cli/StudioProject.cs`, `ProtectedDesign.cs`, `PolygonMove.cs`, `SitePlan.cs` | Protected object signatures, edit basis, moves, change diffs, multi-floor scopes and save/reopen workflows |
| Drawing ingestion | `SurveyDxf.cs`, `SurveyIfc.cs`, `Survey.cs` | Reads selected geometry from existing DXF/IFC drawings into a measured survey for a designer to review |
| Exchange | `FloorPlanGeneration.Exchange/` | DXF, IFC and SVG representations and building model export |
| User interaction | `FloorPlanGeneration.Web/wwwroot/`, `FloorPlanGeneration.Cli/review.js` | Local drawing review, selected-room editing, before/after comparisons and project saving |
| Agent instructions | `.agents/skills/plan-studio/SKILL.md` | Teaches an external coding agent how to gather a brief, call the CLI, inspect a result and revise it |
| Contracts/examples | `schemas/`, `samples/floor-plan-generation/` | JSON input/output shapes and 16 example floor/site briefs |
| Tests | `FloorPlanGeneration.Tests/` | Unit and regression tests for connected plans, access, room proportions, variants, revisions, multi-storey sites, schemas and the workbench |

### It is an algorithmic engine, not a neural plan generator

The main generation path is deterministic geometry/code. The model/agent interprets the user's natural-language brief and produces structured input; the C# engine constructs candidate geometry, validates it and ranks it. The local agent is the conversational layer. The source does not contain a trained conversational model or a model checkpoint.

That architecture is important for NextAI: reliable floor plans need a structured planning/runtime layer and validators, not just an LLM asked to emit coordinates.

## 2. Most useful engineering ideas to transfer

These are functional requirements and architectural lessons for an independent NextAI implementation. They are not copied source code.

### A. Separate brief semantics from geometry

The input contract separates:
- building/project units and tolerance;
- an outer floorplate and optional holes;
- fixed elements such as cores, shafts and stairs;
- entry/corridor access points;
- facade/daylight segments;
- apartment mix and exact room counts;
- room-specific minimum/maximum dimensions, areas and proportions;
- generation limits, variant count, random seed and scoring controls.

A single dwelling can state bedroom, bathroom, kitchen, living, study, dining, store, utility, pooja, balcony, ensuite and guest-WC requirements. An apartment mix can separately state the number and size bands of studio, one-, two-, three- and four-bedroom units.

**NextAI transfer:** create a typed design-intent object that preserves which dimensions are user-confirmed, drawing-measured, proposed defaults or unresolved. Compute an area budget before geometry generation. Reject or ask about an infeasible brief before creating native objects.

### B. Keep two planning modes distinct

The source has two materially different paths:
- a connected single-dwelling planner that arranges the rooms of one home and its private circulation;
- a multi-unit building-floor planner that derives a corridor strategy and places apartment bays around it.

The connected single-dwelling search tests four possible entrance sides, tries more than one layout orientation and divides rooms into two bands around an internal hall. It selects distinct layout families before offering repeated variations.

**Critical limitation:** this connected single-dwelling path explicitly rejects non-rectangular plates, holes and blocking cores. It is not a general solver for arbitrary mansion footprints, courtyards or stepped plans. The broader polygon-floor machinery exists in the multi-unit path, but it should not be mistaken for proof that every single-house polygon is solved.

**NextAI transfer:** build one planner for connected room-by-room homes and another for apartment/corridor developments, sharing the same geometry and validation contracts. Extend single-house support to irregular envelopes, courtyards, stairs, voids and fixed cores instead of inheriting the rectangle restriction.

### C. Generate multiple alternatives, not only one drawing

The engine can return several seeded or searched variants. It validates them, sorts the feasible variants ahead of failed variants, calculates metrics and can produce a separate recommendation with a rationale. It can also attach a separate critique for daylight, egress, proportions and adjacency.

A good design pattern here is to keep three different questions separate:
1. Is this geometry structurally valid under the engine's hard checks?
2. How good is this feasible option against soft criteria?
3. Which option best matches the user's stated priorities?

The source's variant critic is explicitly advisory. It does not change pass/fail, variant ordering or geometry.

**NextAI transfer:** generate at least several geometrically distinct candidate plans; hard-reject invalid geometry; score the valid candidates for room fit, adjacency, privacy, daylight exposure, circulation, furniture fit and user priorities; explain trade-offs in measurable terms. Do not allow a soft quality score to override a hard failure.

### D. Rooms must connect through real doors

The source validates exact room counts, total room coverage, room dimensions/areas, wall correspondence, door identities, host-wall placement, opening clearances, door overlap and permitted room-to-room connections. It treats ensuite relationships separately from ordinary adjacency. It also requires a route from the outside entry through circulation to the habitable rooms and checks that bedrooms have exterior exposure.

This is particularly important because a room plan can look plausible while still containing a disconnected bedroom, a bathroom only reachable through another private room, or a door opening that does not fit inside the shared wall.

**NextAI transfer:** every room should have stable identity and a space-relationship graph. A door must connect the intended two spaces, occupy a real opening in a host wall, fit the shared boundary and preserve the route graph. Ensuite, guest bath, kitchen/living, public/private and service relationships must be represented as typed constraints rather than inferred only from room labels.

### E. Treat windows as facade-hosted objects

The source derives eligible daylight edges from the actual exterior boundary and generates windows only where a room boundary contacts those edges. It avoids creating a window where it overlaps a door. The validators then check daylight requirements and exterior exposure.

**NextAI transfer:** windows need a stable host wall, actual opening width/position, sill/head information when known and an exterior/interior wall classification. A window resize is a geometric edit to the wall opening, not merely stretching a symbol.

### F. Separate hard checks from architectural judgement

The source uses explicit geometric checks for overlaps, containment, area, minimum widths, door clearance, access and facade exposure. It separately offers soft scoring/critique for proportions and preference.

**NextAI transfer:** keep a hard constraint validator (never quietly pass a failed door, room overlap or disconnected path) and a separate quality evaluator (rank choices without pretending a subjective preference is a code rule). Do not claim building-code compliance from a geometric score.

### G. Protect objects during revisions and report their impact

The source stores a signature/hash for protected rooms, units, walls, openings, facade, outline and grids. On a new revision it compares the new geometry against the protected signatures and refuses a conflict unless the object is explicitly released. It keeps a geometry basis for the saved revision, detects stale edit requests, validates edited geometry again and produces a before/after delta.

The user can ask to keep a bedroom, core, grid, opening or facade fixed while moving another object. It supports selecting a storey range for a site change and checks that unrelated floors remain unchanged.

**NextAI transfer:** retain stable IDs and versioned project state across conversation turns. Each edit should declare:
- target object and exact requested change;
- properties/objects that must stay fixed;
- affected walls, openings, adjacent rooms, storeys and services;
- preconditions and validation checks;
- before/after values and geometry delta;
- the host-native transaction and undo result.

If the edit would break access or move a locked window, reject it with the measured reason and suggest a feasible alternative. Never silently change an unrelated room.

### H. Coordinate multiple storeys and repeated floor types

The source stores a site schedule separately from each building's level list. Repeated floor types can be reused, while a specific floor or level range can be detached for a local revision. It checks stack placement, floor heights, shared grid, shaft alignment, wet-area overlap and room collisions between levels. It also detects where the site needs further coordination.

**NextAI transfer:** model the building as a hierarchy (site → building → storey → floor type → room/space → wall/opening/system). Check stair continuity, lift/shaft alignment, floor-to-floor openings and wet-stack relationships. A change to one repeated floor must not accidentally alter all instances.

### I. Ingest existing drawings before designing over them

The CLI has DXF and IFC survey paths, with explicit unit handling and optional layer mapping. The handoff procedure asks the agent to inspect the survey drawing and measurements, identify uncertain geometry, verify a known dimension, and then ask the designer to complete missing room programme/access requirements.

**NextAI transfer:** add a read-only drawing-understanding stage before generation. Distinguish measured source geometry from inferred geometry. Ask the user to confirm uncertain units, boundary, core, grid or level rather than inventing them.

## 3. What the ZIP does not prove or provide

1. **No trained model:** no model weights, no LoRA adapter, no tokenizer checkpoint intended as a trained NextAI model.
2. **No large training corpus:** 16 sample briefs and test fixtures are not thousands of labelled plan-generation examples. There is no curated image-to-native-action dataset in the ZIP.
3. **No target-host operators:** the included Grasshopper adapter targets Rhino/Grasshopper. The source does not implement the required live AutoCAD, Revit, FreeCAD and BIMCraft toolbar/workbench/MCP integrations.
4. **No actual native host receipts for our four hosts:** a generated DXF/IFC/SVG, CLI success or browser preview is not proof of a host-native AutoCAD/Revit/FreeCAD/BIMCraft workflow.
5. **No guaranteed professional compliance:** the source documentation describes its own residential work as design studies and reserves professional review for stairs, egress, accessibility, structure, glazing and building services. Its tests do not establish compliance with Nigerian requirements or any other jurisdiction.
6. **Limited connected-house envelope:** the connected single-dwelling solver rejects holes, blocking cores and non-orthogonal footprints. Do not adopt this limitation.
7. **Norms are jurisdiction-specific:** the furniture default table is described as German residential-context data (Neufert/DIN/VDI). The source's own portfolio-prior comments say some defaults are placeholders and not measured from its owner's portfolio. Do not import these thresholds as Nigerian or universal standards.
8. **Soft critique has limits:** the quality critique is advisory and does not repair or reject weak geometry. NextAI must have stronger independent acceptance tests.
9. **Native import/reload remains separate:** the source's documentation explicitly treats native application import/reload as a separate check. Exporting a file is not native desktop acceptance.

## 4. Licence and safe reuse decision

The supplied archive has no root `LICENSE` file. It has `THIRD-PARTY-NOTICES.md` and dependency licence texts for libraries such as NetTopologySuite, Xbim, IxMilia.Dxf, Three.js and Inter. Those notices cover the named dependencies; they do not grant a licence to the Plan Studio application's own source code.

**Decision:**
- Use this archive for private technical inspection and capability analysis.
- Do not copy its C# files, port its implementation line-for-line, redistribute its project or treat its source text as a training corpus until its owner grants a suitable licence.
- Do not upload the archive or its source files to Kaggle as the intended NextAI training set.
- Independently implement the required functional capabilities under Next3D's own code and schemas. Use our own source drawings and successful native host traces as the positive visual/action training data.
- A separate permission request to the owner can be considered if we decide that a code-level integration would save meaningful engineering time.

## 5. Corrected comparison with the current NextAI foundation

**Important correction after a wider source-tree inspection:** NextAI already contains a meaningful amount of the planning, geometry and multi-storey functionality discussed above. The initial comparison below the first review was too narrow because it looked at the floor-plan contract and topology validator before tracing the other planning modules. Do not read this audit as saying NextAI has no floor-plan generator or no multi-storey support.

### What NextAI already contains in source

| Capability | Current NextAI source | What the code provides | Evidence limit |
|---|---|---|---|
| Conversational brief intake | `adapters/universal-host/design_intake.py` | Large conditional interview; preserves confirmed brief answers; asks one missing consequential question at a time; supports custom room programmes, dimensions, levels, stairs, voids and openings | Source and tests inspected; not proof that every interview works perfectly in a live desktop session |
| Room/geometry contract | `adapters/universal-host/floorplan_contract.py` | Millimetre units, building envelope, optional plot/floor plate, grid axes, room areas and rectangles, room adjacency, ensuite target IDs, opening dimensions and host-wall offsets; overlap checks; one exterior perimeter and merged shared wall segments | A strict rectangular room/space contract; not a full arbitrary-polygon architectural solver |
| Room access/topology | `adapters/universal-host/residential_topology.py` | Exterior entry-door checks, doors placed in shared boundaries, door-connected routes from entry, per-unit isolation, bedroom exterior windows and direct ensuite-to-bedroom connection | A geometric access/relationship gate, not local building-code approval |
| Area-aware concept packing | `adapters/universal-host/area_aware_floorplan_solver.py` | Reads room area targets and explicit reserves, computes budget, creates non-overlapping rectangles, tries three deterministic item orderings, checks shared-wall adjacency and reachability, emits the common wall contract | Explicitly rectangular concept placement; it does not validate actual door/window geometry, daylight, code, structure or MEP |
| Grid-based room/space validation | `adapters/universal-host/grid_space_layout.py` | Resolves labelled X/Y grid references, enforces plot vs buildable footprint, checks room areas/overlap/adjacency and door-width-like shared-boundary access, calculates entry reachability | Uses user-specified grid boxes; test explicitly confirms the grid validator does not itself create native doors |
| Spatial search | `adapters/universal-host/planscript_spatial_solver.mjs` | Deterministic beam-search layout solver with room area/minimum area, dimensions, aspect-ratio limits, adjacency/access requirements, spatial/distributed reserve semantics and candidate pruning | Its file header describes a conceptual rectangular floor-planning engine, not a construction/code verifier; it needs held-out quality measurement |
| Building/storey model | `adapters/universal-host/building_model.py`, `adapters/universal-host/building_level_stack.py` | Multiple unique storeys, floor plates and offsets, elevations/datums, floor-to-floor height, clear height, slab and service zones, stair/lift connections, roof and open-to-below voids | Model and validator code are present; actual native host round-trip must be separately demonstrated |
| Upper-floor workflow | `adapters/universal-host/multistorey_workflow.py` | Requires ground-floor approval before deriving an upper level, keeps stairwell aligned, supports an independently designed upper floor, setbacks and voids | It creates a proposed floor schedule/geometry seed; it is not by itself native application acceptance |
| Stair options | `adapters/universal-host/staircase_design.py` | Generates straight, L-shaped, dog-leg, half-turn/open-well and spiral alternatives with reconciled riser counts and nominal dimensions | The module explicitly says it does not certify stair comfort, egress, headroom, accessibility, guarding or local code |
| Multistorey MEP proposals | `adapters/universal-host/multistorey_mep.py`, `mep_auto_layout.py` | Makes level-specific proposed service layouts, keeps coordinate systems and elevations separate, requires architectural approval and design-basis inputs per level | Proposal generation is not evidence that native Revit/AutoCAD/FreeCAD/BIMCraft systems were created, connected and clash-checked |
| Native host integration scaffolding | host builder/add-in code plus `tests/universal-host/test_host_floorplan_source_contract.py` | Tests inspect source paths for AutoCAD native DWG creation, Revit native walls/rooms/hosted openings, FreeCAD native Arch objects and BIMCraft live command discovery/handoff | These are source-contract tests. They are not live desktop screenshots, successful execution receipts, or save/close/reopen acceptance for all supported versions |
| Operator evidence | `adapters/universal-host/native_trace_recorder.py`, `native_ui_surface_mapping.py`, Phase 3 trace schemas | Requires active host identity, live toolbar/UI catalogue, visible-control-to-tool binding, exact live schema/hash, successful native result, continuous before/after state and save/reopen evidence | The recorder enforces evidence admission; it does not itself create the host-specific SDK/MCP functionality or prove that a positive trace has already been captured |

### What Plan Studio adds that is worth studying against NextAI

The uploaded project is not a missing replacement for NextAI. Its useful comparative contribution is in several more focused areas:

1. **A second room-level layout-search approach.** Plan Studio's connected-dwelling search explores bounded partition arrangements, different entry sides and candidate layout families. NextAI already has area-aware rectangular packing and a beam-search solver, so we should compare their results on the same held-out briefs rather than copy either algorithm blindly.
2. **A clearer variant review pipeline.** Plan Studio explicitly separates hard geometry validation, a soft quality critique and a user-facing variant recommendation with a rationale. NextAI has basic feasibility/access gates and multiple search pathways; we should check whether it consistently returns several genuinely distinct, fully validated alternatives and explains their measured trade-offs. This needs a focused code-and-test gap review before a new implementation is assumed necessary.
3. **A deeper protected-edit contract.** Plan Studio's signatures/locks, source-basis checks, stale revision refusal and before/after change reports are useful reference patterns. NextAI has broker/handoff, stable object context in places, and native undo/persistence evidence requirements; confirm the full project-level lock/revision/version behaviour end to end before declaring parity or a gap.
4. **Furniture-fit and spatial-quality review.** Plan Studio includes room-proportion and furniture-default/clearance evaluation. NextAI has area and geometry solvers, but the reviewed files do not establish an equally comprehensive furniture-layout/clearance evaluator. Plan Studio's defaults are German-context and some priors are placeholders, so they are not ready-made Nigerian standards or unquestionable positive labels.
5. **A drawing-survey workflow.** Plan Studio can inspect supported DXF/IFC geometry as a measured survey and ask the designer to confirm uncertain units/layers/measurements before generating. The current NextAI tree includes IFC preparation and drawing/host handoff code, but this audit has not established a fully equivalent read-only DXF/IFC survey-to-confirmed-geometry workflow. That should be checked separately, not described as absent without a dedicated audit.
6. **A usable local review loop.** Plan Studio has a visible local editor for selecting a room, previewing changes, keeping objects fixed and applying/undoing revisions. NextAI has a Windows design control, approval/handoff flow and host edit infrastructure; the remaining question is whether one live native project can sustain repeated conversational edits with stable object identity and a persisted conversation/brief after restart.

### Critical distinction: modelled capability vs accepted native operation

The NextAI repository contains design-intake, geometry, planning, multi-storey and host-adapter code. Test files also check some source contracts. That is useful engineering progress. It must not be overstated as professional desktop acceptance.

A positive operator demonstration still needs a running instance of the actual target application, exact host/version, read-only live toolbar/ribbon/workbench/MCP inventory, binding to the exact live native tool ID and schema hash, successful native action receipts, independent geometry/semantic checks, and save/close/reopen proof. A source-code assertion that a builder contains the right API calls is not the same thing as observing those calls succeed in the installed application.

### Current work status that must remain unchanged

- The Phase 3 target remains 6,000 additional optimizer steps.
- The 1,500-step architectural/editing suballocation remains proposed, with `adds_optimizer_steps:false` and user approval still outstanding.
- The Phase 3 eight-sheet same-building MEP reference gate is still not satisfied by the current four approved images.
- No Phase 3 Kaggle job should be launched until Phase 2 reaches a receipt-verified 10,000-step final adapter, its exact fingerprint is pinned, and the real Phase 3 dataset and multimodal smoke-test gates pass.

## 6. What should be transferred into NextAI

The best transfer is **not a copy of the C# project and not a bulk source-code fine-tune**. Keep NextAI's existing modules and use Plan Studio as a comparison/reference to improve specific runtime behaviours.

### A. Compare both layout engines, then improve the best parts

Create a repeatable held-out benchmark where NextAI's area-aware packer and PlanScript beam-search solver are measured against reference briefs and independently checked outcomes. Use the Plan Studio patterns as a third algorithmic reference only at the level allowed by the licence.

For each brief, record:
- whether every requested space was retained;
- whether the area budget fits and how much remains;
- each room's actual vs target/min/max area and aspect ratio;
- physical shared boundaries and required adjacency;
- access from the correct entry without crossing private rooms;
- exterior daylight/facade access and usable window positions;
- circulation/stair reserves and floor-to-floor constraints;
- non-overlap and one correctly deduplicated wall network;
- whether the plan is a feasible concept, needs human review, or is infeasible.

Do not choose the solver that merely returns a result most often. Reject geometrically invalid layouts and explain why an unfit brief cannot be solved without a user-approved change.

### B. Add measurable variant scoring and explanation

Test whether the current solver can produce several genuinely different feasible plans, not only several seeds of nearly identical rectangles. If it cannot, improve candidate diversification. Keep:
- **Hard validity:** room count, area bounds, containment, no overlaps, adjacency, access, wall continuity, openings, stair/void alignment.
- **Soft quality:** proportions, furniture fit, privacy, daylight distribution, circulation length, facade balance and user preference.
- **Recommendation:** explain why one valid candidate better matches the user's stated priorities, and show the trade-offs.

A soft quality score must never turn an invalid plan into a pass. A model-generated plan description is not a score or a geometry proof.

### C. Strengthen project-safe conversational revision

Use the Plan Studio revision design as a checklist against NextAI's actual runtime:
- stable IDs for rooms, walls, doors, windows, levels and services;
- exact selected-object resolution (do not guess between two similarly named windows);
- each edit declares the target, expected source revision and what must remain unchanged;
- locks cover geometry and relationships, not only labels;
- detect stale requests and reject conflicting edits rather than overwriting newer work;
- show predicted impact before approval;
- execute transactionally through the active host's live tool/schema;
- check actual object geometry/relationships after the mutation;
- support the host's committed undo and prove the restored state;
- save, close, reopen and verify the same project;
- preserve project conversation/design intent across app restarts, if that is the intended product behaviour.

### D. Add furniture and room-usage checks carefully

A room with the right area can still be unusable. Evaluate bed/wardrobe clearance, door swing zones, kitchen work triangles/work aisles, dining-chair pullback, bathroom fixture clearances and accessible circulation. Store assumptions as proposed, not confirmed. Use a source-backed jurisdiction/profile system; do not copy German Neufert/DIN values directly as universal or Nigerian rules.

### E. Improve measured drawing ingestion

Inspect whether NextAI can read a real DXF/IFC plan without changing it, identify units/layers/levels and wall/opening candidates, and provide a measurement-confidence report. Confirm one or more known dimensions with the user when source metadata is unclear. Preserve provenance and geometry hashes. Do not use an image-only preview as though it contained original editable vector geometry.

### F. Keep native execution separate and exact

After a brief and layout are approved, use the existing host connectors as separate executors:
- AutoCAD must create and verify editable DWG entities, walls/openings, dimensions, layers and requested views using AutoCAD's own discovered actions.
- Revit must create real wall-hosted families, room-bounding elements, levels and semantic BIM objects using Revit's own native actions.
- FreeCAD must create its own native Arch/BIM/Draft/Sketcher/Part document objects via the active workbench/API.
- BIMCraft must use only the live-discovered MCP/native commands and exact schemas of the installed BIMCraft instance.

A single generated DXF/IFC, script output, or another host's model imported into the application is not proof of a native reconstruction.

## 7. How to turn the findings into model learning

### Source code is not the training dataset

A simple distinction:
- **Source code** is the machinery that creates or edits a floor plan. We study it to improve NextAI's runtime.
- **A trained model** is a set of learned weights. This ZIP contains none.
- **Training examples** show the model what it should recognise, decide, ask and do. They must pair correct visual/design context with reliable expected outcomes.

Putting the ZIP's C# files into a Kaggle fine-tune would mostly teach the model to predict code-like text. It would not teach it how a bedroom should connect to a hall, where to place a real door in AutoCAD, or which live Revit tool to call. It would also introduce an unresolved source-code licence issue. Do not do that.

### The useful Kaggle training examples

For NextAI's multimodal operator model, each positive example should include, where relevant:
1. An approved genuine source drawing image and source identity/hash.
2. The user's original brief, confirmed dimensions and room programme.
3. The dialogue that asks only for missing consequential information and distinguishes confirmed facts from proposed defaults.
4. A typed design-intent object, area budget, adjacency/access requirements and any unresolved assumptions.
5. The actual host screenshot and read-only live toolbar/ribbon/workbench/MCP catalogue.
6. Exact host/version, visible-control mapping, native tool ID, schema version and schema hash.
7. The model's approved action plan and actual arguments.
8. Successful native action receipts and stable native object IDs.
9. Independent geometry/semantic checks, including rooms, wall junctions, real openings, door swing/clearance, window facade host, stairs and levels.
10. Before/after state, actual undo when tested, and save/close/reopen receipt for the required persistence tasks.

Run the same architecture source and confirmed design brief independently in AutoCAD, Revit, FreeCAD and BIMCraft, using each host's own live tools. A generator's conceptual output may be used as a planning candidate only after independent checks; it is not itself a positive native execution trace.

Failed or partially completed tasks can be kept as clearly labelled diagnostics/negative examples, but must never be mixed into successful positive training demonstrations.

### A practical learning sequence

1. **Improve the runtime first:** benchmark and improve the existing NextAI brief, solver, topology, candidate-review and edit modules. Build a test suite around the user-visible failures.
2. **Capture real demonstrations:** take approved drawing/brief pairs into actual Windows sessions for the four applications. Record UI/tool discovery, native operations, result checks, edits and persistence.
3. **Admit only verified records:** validate image hashes, host/version, tool schema hashes, receipt chains, project hashes, split isolation and geometry checks.
4. **Smoke-test the training path:** verify that Kaggle reads the actual drawing images and correctly formatted traces, and that a short multimodal run reduces validation errors without damaging the base capabilities.
5. **Only then run the planned training:** use the exact verified Phase 2 final adapter and current Phase 3 data contract.

The current approved Innerscene references are available in GitHub, but A-201, A-202 and E-101 are only a partial same-building set; the generic plumbing detail is a separate reference. They are not a complete eight-sheet same-building MEP package. The image previews are not original editable DXFs. Do not treat these four images alone as a complete Phase 3 data bundle.

### Benchmark before claims

There is no honest way to promise a literal “1,000× better” from inspecting a ZIP. We can aim to outperform it on measured held-out tasks and report the result. The benchmark should include:
- one- to ten-bedroom homes and large bespoke room schedules;
- briefs that fit, almost fit and cannot fit;
- rectangular, L-shaped, stepped and courtyard/site geometries;
- requested adjacency, private-room access, ensuites and exterior daylight;
- dog-leg and half-turn stairs, landings, voids and upper-floor setbacks;
- single-door, coordinated double-door, window-resize and swing-reversal edits;
- furniture/fixture clearances and room proportions;
- local edits that must not alter other rooms, floors or repeated floor types;
- DXF/IFC survey tasks with unit/layer ambiguity;
- the same visual source independently reconstructed in all four native hosts.

Measure success with exact room/area fidelity, overlap and wall integrity, adjacency/access, opening correctness, furniture fit, candidate diversity and ranking, revision locality, native tool/schema selection, successful native operations, and save/close/reopen persistence. Keep blind test drawings out of training and prompt tuning.

## 8. Phase 3 and Kaggle decision

- Keep Phase 3 at **6,000 additional optimizer steps**. The 1,500-step architectural/editing proposal remains a suballocation inside those 6,000 steps, not an extra run. Its approval status is unchanged.
- Do not start Kaggle training from this ZIP. It has no trained weights, no suitable visual/action dataset and no licence grant for its application source.
- Phase 3 still needs the receipt-verified Phase 2 global step 10,000, exact final adapter fingerprint, sufficient approved source images, full validated native traces, data gates and a successful multimodal smoke test.
- Do not weaken the requirement for each positive operator action to map to the actual visible, enabled control, exact host-native tool ID/schema, successful execution receipt and independently checked result.

## Final decision

**Keep NextAI's existing planner and validators; use the ZIP as a design and test reference, not as a replacement or a Kaggle code corpus.** The strongest near-term improvement is to benchmark and extend the existing room solvers, add or strengthen diverse candidate review and furniture-use checks, verify protected multi-turn revision in the live app, and then collect real four-host demonstrations for Kaggle.

That gives NextAI a path to be better than this project at the things that matter: architectural brief understanding, measurable room quality, safe iterative design and actual native operation in AutoCAD, Revit, FreeCAD and BIMCraft. We will prove the improvement with held-out results rather than invent a multiplier.
