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

## 5. Comparison with the current NextAI foundation

NextAI already has a host-neutral millimetre-based floor-plan contract and residential topology checks. The inspected current Next3D modules include:
- `adapters/universal-host/floorplan_contract.py`: explicit mm units, envelope, optional plot/floor plate, grid references, room geometry, target/min/max areas, ensuite target, adjacency and opening records; room overlap checks; wall-segment generation that merges collinear shared intervals and omits duplicate perimeter edges.
- `adapters/universal-host/residential_topology.py`: exterior entry checks, doors required to sit on shared room boundaries, door-connected reachability, independent apartment access, bedroom exterior-window checks and ensuite-to-bedroom graph checks.
- Phase 3 already requires actual four-host toolbar/tool binding, native operation receipts, before/after state chains, undo and save/close/reopen evidence.
- The current proposed 1,500-step suballocation already covers room topology, door/window semantics, design intake/approval and iterative native revision inside the existing 6,000-step plan. It remains proposed and not yet approved.

**What is still missing compared with the ZIP's useful architecture:**
- a robust **layout search/generation engine** that creates and ranks multiple feasible room arrangements instead of only validating a supplied room layout;
- explicit **candidate scoring and recommendation** with explainable trade-offs;
- a separated **hard geometry gate versus soft quality review**;
- a general multi-storey/site model with repeated floor types, per-level edits and cross-floor coordination checks;
- read-only DXF/IFC survey and uncertainty-handling pipeline;
- geometry-based edit locks, stale revision detection, before/after impact reports and project-level revision integrity;
- furniture and room-proportion evaluation beyond simple area checks.

These should be developed in NextAI's own modules rather than importing the unlicensed implementation.

## 6. How to turn these findings into NextAI learning

### Runtime implementation first

The following modules should exist independently of model training:

1. **Brief compiler:** natural-language conversation → typed room programme, building envelope, area budget, storeys, facade/orientation, access, fixed elements and explicit unknowns. It asks only for missing consequential requirements.
2. **Feasibility checker:** room minima, requested counts, total area, circulation/stair/core reserves and contradictory constraints. It can state mathematically when the brief will not fit.
3. **Layout candidate engine:** create multiple room arrangements on the measured floorplate; support rectangular and irregular/polygonal boundaries, holes, fixed cores, courtyard/voids and alternative circulation patterns. Preserve all requested rooms or return a reasoned infeasibility report.
4. **Topology and opening engine:** room boundary adjacency, connected access graph, doors/ensuites, windows on genuine exterior walls, shared wall construction, no overlapping openings and door swing clearance.
5. **Quality evaluator:** furniture envelopes and usable clearances, room proportions, daylight exposure, privacy, route quality, facade distribution and user-weighted preference. Keep advisory quality distinct from hard validity.
6. **Variant reviewer:** show several valid plans, quantified differences and a recommendation tied to the user's priorities.
7. **Revision engine:** stable room/wall/opening IDs, explicit locks, stale revision detection, impact preview, transactional edits, real undo and save/reopen verification.
8. **Multi-storey coordinator:** floor/level hierarchy, stairs, lifts, voids, repeated floor types, wet stacks, service shafts, grid and cross-level clash/continuity checks.
9. **Source drawing survey:** DXF/IFC/image ingestion with scale and source-geometry confidence; never silently invent a missing dimension.
10. **Four independent native adapters:** AutoCAD, Revit, FreeCAD and BIMCraft each discover their own live controls and exact tool schemas; each creates, checks, edits, saves and reopens its own native project.

### What the model should learn on Kaggle

The model should learn the *decision and interaction sequence* with multimodal examples, not memorize source code. Each positive training record should pair:
- an approved real source drawing or a verified native before-state;
- the user's brief and confirmed constraints;
- the interpreted design-intent object and any clarifying question;
- the expected geometry/topology or an independently checked candidate;
- the live host screenshot and read-only UI/tool catalogue;
- the exact host-native tool/schema mapping;
- the model's proposed action plan and approval boundary;
- actual successful native action receipts;
- independent before/after geometry and semantic checks;
- real edit/undo and persistence evidence when the task is a revision.

A geometry engine can create deterministic candidate plans, but its output must be independently checked. A positive operator record must still be executed in the target host. A failed plan is valuable as negative/diagnostic material, but never label it as a successful demonstration.

### Recommended evaluation benchmark

Before claiming NextAI is better, compare it on a held-out benchmark covering:
- 1-, 2-, 3-, 4-, 5- and 10-bedroom house programmes and unusually large room schedules;
- area budgets that fit, nearly fit and cannot fit;
- rectangular, L-shaped, stepped, courtyard and other irregular footprints;
- entrance alternatives, private-room access, ensuite assignment and daylight;
- stair flights/landings, voids and floor-to-floor alignment;
- real single-door, double-door, window-resize and swing-reversal edits;
- furniture clearances, room proportions and unusable leftover spaces;
- repeated floors and local edits that must not propagate;
- DXF/IFC survey with uncertain scales and incomplete geometry;
- all four native hosts independently, including visible tool-to-schema binding and round-trip persistence.

Measure exact room-count/area fidelity, geometry validity, access reachability, wall/opening integrity, furniture-fit rate, quality ranking, edit locality, native tool-selection accuracy and complete native-task success. Publish the failures as well as passes. Do not claim a numeric “1000×” improvement without measured evidence.

## 7. Phase 3 training and Kaggle decision

- Keep the existing Phase 3 target at **6,000 additional optimizer steps**. The proposed 1,500-step architectural/editing suballocation can carry the strongest room-planning lessons from this audit without adding steps.
- Do not start a Kaggle Phase 3 run from this ZIP. It has no trained model weights or valid native operator records.
- Phase 3 still requires the receipt-verified Phase 2 global step 10,000, exact final adapter fingerprint, approved source images, complete validated native traces, a multimodal smoke test and all dataset gates.
- Continue to require native toolbar/ribbon/workbench/MCP mapping and actual successful execution for every positive operation in AutoCAD, Revit, FreeCAD and BIMCraft. The planning engine is not a substitute for these adapters.

## Final decision

**Use Plan Studio as an architectural engineering reference; do not copy it or feed its C# source directly to Kaggle.** Build an independent NextAI layout planner with the stronger concepts above, validate it with a generated-and-held-out benchmark, and train the model on real drawings plus real four-host native action evidence. The goal is not to imitate the competitor's UI or code. The goal is to make NextAI better at architectural reasoning, geometry, interactive revision and—uniquely—native execution in our four target applications.
