# Next3D architectural governance and rulebook framework v1

Status: foundation specification for implementation. This document is not a claim that every listed rule, building type, jurisdiction or exporter is already implemented or certified.

## 1. Product objective

Next3D must produce high-quality, buildable-in-principle architectural designs through an engineering system whose requirements are explicit, inspectable, versioned and testable. A language model is a replaceable reasoning and interaction component. It is not the authoritative source of dimensions, code requirements, geometry validity, life-safety compliance or native execution success.

The product must support ordinary and complex projects: irregular polygons, curved and free-form geometry, rotated and non-orthogonal grids, split levels, atria, voids, cantilevers as architectural intent, large-span spaces, towers, campuses and multi-hectare developments. Complexity must not be reduced to rectangular room boxes or one residential template.

The architecture system shall be model-agnostic. Provider/model selection, prompt design and model training are not architectural acceptance criteria. Every selected model must operate through the same structured project state, rulebook, solver, validation and approval boundaries.

## 2. Authority and non-negotiable principles

1. Source-of-truth project model: one versioned, host-independent building model holds geometry, semantics, coordinates, constraints, levels, spaces, openings, schedules, provenance and revisions. CAD/BIM host documents are native representations of that project, not independent truth sources.
2. Rules before generation: applicable mandatory requirements and user constraints are resolved before candidate layouts are accepted. A model answer cannot override a rule.
3. Separate hard constraints from quality objectives: mandatory legal, safety, dimensional and user requirements are pass/fail gates. Architectural quality objectives are evaluated only among candidates that pass hard gates.
4. No invented project facts: distinguish confirmed, measured, derived, proposed, assumed and unknown values. Every assumption carries provenance, confidence and approval state. Never silently turn a proposal into a confirmed dimension or code value.
5. Jurisdiction and edition are explicit: no universal code edition or numerical limit is assumed. Rules require exact jurisdiction, authority, standard, edition, amendment, applicability and source evidence where a code is involved.
6. No false compliance: geometric validity, a model score, an LLM explanation, successful export, or a green CI job does not establish planning approval, fire compliance, accessibility compliance, structural adequacy or professional certification.
7. Native execution is separate: design intent -> validated host action plan -> explicit user approval -> host execution -> native read-back -> independent validation -> undo/edit and save/reopen evidence. Planning records are not execution receipts.
8. Reversibility: every edit has a stable target, expected before-state, explicit changed properties, preserved constraints, transaction boundary, result receipt and recovery path.
9. Capability honesty: unsupported host functions, missing rule packs, missing source clauses or unavailable analysis must fail closed or be clearly marked as unresolved.
10. Interoperability is tested, not assumed: every exchange pathway has mapping coverage, loss reporting, receiving-application import/edit/save/reopen tests and round-trip comparison.
11. Preserve provenance and rights: source drawings, models, standards and derived examples carry ownership, licence/permission, revision and cryptographic identity.
12. Human responsibility: safety-critical and regulated decisions remain subject to the competent professional and approving authority. The software supports, checks and documents; it does not impersonate statutory approval.

## 3. System responsibilities

### 3.1 LLM and reasoning provider

The LLM shall interpret natural language and drawings, extract candidate requirements, explain alternatives, identify ambiguity, ask focused questions, propose candidate design intents, summarise validation findings and translate user-approved edits into structured requests. It shall never be allowed to invent a native command, code clause, design dimension, source reference, tool schema or successful execution receipt.

The LLM must return typed structured proposals bound to the current project revision. Responses must include references to the facts, rules, objects and assumptions used. If a required input is missing or contradictory, it must ask a targeted question or produce a clarification-only disposition with mutation disabled.

### 3.2 Architectural governance and rulebook service

Selects applicable rulebooks from project jurisdiction, authority, building use, occupancy, height, area, project stage and user requirements. Resolves rule precedence and conflicts, records exact editions and evaluates applicability. It must make the reason for every triggered, waived, blocked or not-applicable rule visible.

### 3.3 Spatial and geometric planning engine

Generates and modifies candidate geometry using constraint solving, computational geometry, graph analysis, optimisation and, where useful, search or simulation. It must support polygonal and curved geometry, variable topology, coordinate transforms, grids, multi-level relationships and large extents. It must not rely on the LLM to perform exact geometric calculations.

### 3.4 Validation and quality evaluation engine

Runs deterministic geometry, topology, dimensions, accessibility, egress, spatial, coordination and project-specific validations. Hard failures cannot be offset by quality scores. Soft objectives produce explainable, reproducible metrics and trade-offs. External simulations and specialist analyses must identify their engine, version, assumptions, inputs and limitations.

### 3.5 Shared building model and revision service

Stores stable IDs, semantic types, object relationships, coordinate systems, level identity, constraints, parameters, source evidence, revisions and change history. Every candidate and native action plan binds to a specific immutable project revision/hash. Edits must preserve unaffected objects and constraints.

### 3.6 Next3D internal architectural workspace and construction engine

Next3D is the authoritative construction workspace. It creates and stores the canonical semantic building model and its actual geometry internally: site boundaries, buildings, levels, grids, spaces, room boundaries, wall centre-lines and assemblies, doors, windows, opening hosts, floors, roofs, stairs, ramps, lifts, shafts, voids, facades, dimensions, furniture/fixtures, schedules, sections and elevations.

The reasoning model proposes typed design intent. Next3D's deterministic spatial solver, geometry kernel and object constructors perform exact construction and constraint resolution. Each object has a stable semantic identity, units, coordinate frame, provenance, profile/component references and relationships. Every revision is bound to an immutable project hash. The internal renderer consumes the same canonical model for 2D plans, elevations, sections, schedules and 3D views; view geometry must never be invented independently of the source model.

Workspace creation, editing, validation, rendering and local persistence do not require AutoCAD, Revit, FreeCAD or BIMCraft to be installed or connected. Native host tools and their inventories are not called as construction instruments in this workflow. The existing registered tool catalogues may inform Next3D's own component semantics and later exchange mappings, but do not author the canonical project.

### 3.7 CAD/BIM export and interoperability

CAD/BIM products are optional receiving formats, not the construction workspace. Once a Next3D project revision is approved for exchange, a format-specific exporter maps canonical objects and properties to IFC, DXF/DWG, Revit and other supported targets. Each exporter declares version, mapping coverage, unsupported/degraded features, identity mapping, unit/coordinate conversion and semantic loss. Export must not alter the source project. Round-trip/import tests and receiving-side edits are separate evidence. Never promise universal or lossless export without per-format acceptance.

## 4. Architectural design lifecycle

1. Project intake: capture project purpose, location, jurisdiction, authority, client brief, site evidence, building uses, occupancy assumptions, deliverables and design stage.
2. Evidence and uncertainty register: classify every input as user-confirmed, surveyed/measured, source-drawing-derived, externally sourced, proposed, assumed or unknown. Store units and provenance.
3. Rule selection: determine applicable planning, building, occupancy, fire, accessibility, energy, environmental, specialist and contractual requirements. Record exact source versions and applicability conditions.
4. Building/occupancy decomposition: break mixed-use or multi-building projects into buildings, blocks, wings, occupancies, risk zones, levels and functional departments.
5. Programme development: create space schedules, room attributes, occupancy, equipment, adjacency, privacy, access, environmental and servicing requirements.
6. Site and massing: establish plot, survey datum, topography, constraints, buildable envelope, setbacks, access, orientation, landscape, massing and development phases.
7. Spatial planning: construct functional zones, adjacency graphs, circulation graphs, service flows, security boundaries and candidate layouts.
8. Geometric synthesis: create editable walls, spaces, openings, grids, floors, roofs, facades, stairs, ramps, lifts, shafts, voids and site geometry using exact constraints.
9. Candidate analysis: evaluate mandatory gates first, then compare quality objectives and explain trade-offs. Retain rejected candidates and failure reasons for traceability.
10. User review: present the Next3D workspace candidate, coordinated plans, elevations, sections, schedules, dimensions, assumptions, unresolved issues, rule results and alternatives. Confirm which proposed profile values and room/component choices the user accepts.
11. Internal construction and publication: run deterministic spatial/geometry solvers, construct semantic architectural objects inside Next3D, validate hard constraints, and publish a hash-pinned local workspace revision. No external CAD/BIM application is used to construct the project.
12. Internal rendering and independent verification: render 2D plans, elevations, sections, schedules and 3D views from the same canonical project revision. Compare view geometry, dimensions, object relationships and annotations against the source model; record renderer/version and validation evidence.
13. Documentation and exchange: produce coordinated sheets and schedules from the canonical Next3D model. Export only when requested, using a declared format profile; test receiving-side import/edit/round-trip and report semantic losses.
14. Revision: process every user change against the latest state, identify impacted objects and rules, preserve unmodified constraints, validate and record a revision diff.
15. Handover: publish model, drawings, schedules, rule results, assumptions, open issues, exchange report, provenance and professional-review status.

## 5. Rulebook catalogue

Each module below is an independently versioned rulebook. The registry records the module's responsibility and implementation status. A catalogue entry is not evidence that the full rulebook has been populated or accepted.

| ID | Rulebook | Mandatory coverage |
|---|---|---|
| AR-01 | Project brief and design basis | Project type, scope, design stage, objectives, constraints, deliverables, user requirements and uncertainty |
| AR-02 | Jurisdiction, planning and code basis | Authority, zoning, permitted use, exact codes/editions/amendments, applicability, precedence and evidence |
| AR-03 | Site planning and land-use | Survey, plot geometry, setbacks, easements, topography, coverage, density, height, access, parking and landscape |
| AR-04 | Space programme and room data | Space schedules, occupant/equipment needs, dimensions, areas, clearances, functions and room metadata |
| AR-05 | Spatial zoning and adjacency | Functional zoning, privacy, secure/clean/dirty flows, adjacencies, separations and operational workflows |
| AR-06 | Grids, coordinates and dimensional control | Survey/grid frames, irregular grids, levels, dimensions, tolerances, transforms and object references |
| AR-07 | Walls, partitions and boundaries | Perimeters, partitions, party/compartment walls, wall assemblies, junctions, finishes and room boundaries |
| AR-08 | Doors, windows and openings | Opening host, leaf/type, swing, clear width, frames, glazing, sill/head, wall cuts, schedules and editing |
| AR-09 | Vertical circulation | Stairs, lifts, ramps, escalators, shafts, headroom, landings, accessible vertical routes and level transitions |
| AR-10 | Horizontal circulation and wayfinding | Corridors, lobbies, routes, turning, dead ends, access hierarchy, wayfinding and service/occupant flows |
| AR-11 | Accessibility and inclusive design | Accessible routes, entrances, doors, sanitary facilities, lifts, parking, signage and evacuation needs |
| AR-12 | Fire and life safety | Occupancy/risk, compartmentation, escape, exit capacity/separation, fire doors, protected routes and emergency access |
| AR-13 | Roof, facade and envelope | Roof forms, drainage interfaces, facade, glazing, shading, weather, thermal envelope and maintenance |
| AR-14 | Daylight, ventilation and environmental quality | Daylight, glare, natural/mechanical ventilation interfaces, thermal comfort, indoor air and solar performance |
| AR-15 | Acoustics and vibration | Room acoustic targets, sound insulation, noise zoning, reverberation and vibration-sensitive spaces |
| AR-16 | Building-services spatial coordination | Plant, shafts, risers, ceiling zones, service access, equipment clearances and penetrations |
| AR-17 | Parking, landscape and external works | Parking, loading, vehicle/pedestrian paths, emergency access, public realm, drainage interfaces and site furniture |
| AR-18 | Materials, finishes and maintainability | Material properties, finish schedules, hygiene, durability, fire/acoustic properties and maintenance access |
| AR-19 | Sustainability, resilience and adaptability | Energy/carbon targets, water, material impacts, passive design, resilience, reuse and future adaptation |
| AR-20 | Building-type and occupancy specialists | Typology modules, operational workflows, specialist rooms, occupancy, equipment and sector-specific hazards |
| AR-21 | Drawing production and documentation | Plans, elevations, sections, details, schedules, annotations, scales, sheets and revision control |
| AR-22 | BIM information and CAD interoperability | Object semantics, classifications, properties, IFC/DXF/DWG/native mappings, import/export and round-trip evidence |
| AR-23 | Conversational editing and revision control | Object selection, grid-based edits, constraint preservation, approvals, undo, diffs and collaboration |
| AR-24 | Architectural QA and acceptance | Independent checks, blind tests, metrics, review, issue severity, evidence and release gates |

## 6. Building-type and occupancy library

Building type is not a decorative label. It selects required spaces, relationships, circulation models, environmental criteria, specialist rules, documentation and acceptance scenarios. Projects may contain multiple occupancies and multiple building types. The system must support mixed-use decomposition and explicit interfaces.

Initial typology families:

- Residential: detached and semi-detached homes, bungalows, duplexes, townhouses, mansions, villas, apartments, maisonettes, serviced apartments and high-rise residential.
- Commercial and retail: offices, business centres, shops, showrooms, markets, shopping centres and mixed-use podiums.
- Hospitality and food service: hotels, resorts, hostels, restaurants, commercial kitchens, conference facilities and event venues.
- Education and research: nursery, primary and secondary schools, universities, libraries, laboratories, vocational and research facilities.
- Healthcare and care: clinics, hospitals, emergency departments, outpatient facilities, diagnostic imaging, laboratories, pharmacies and care homes.
- Industrial and manufacturing: factories, workshops, process plants, cleanrooms, hazardous-process buildings and industrial estates.
- Storage and logistics: warehouses, distribution centres, cold stores, fulfilment centres, depots and freight facilities.
- Assembly, culture and worship: churches, mosques, auditoria, theatres, cinemas, museums, galleries and exhibition halls.
- Government, justice and civic: offices, courts, police/fire facilities, public-service centres and correctional facilities.
- Transport: airports, terminals, railway and bus stations, ports, ferry terminals and parking structures.
- Sports and recreation: stadiums, arenas, sports halls, gyms, pools, leisure and recreation facilities.
- Technology and critical infrastructure: data centres, server facilities, telecommunications buildings, control rooms and broadcast facilities.
- Agriculture and rural: greenhouses, barns, livestock facilities, silos, storage and agricultural processing.
- Large/complex forms: high-rise and supertall buildings, underground buildings, towers, long-span halls, large atria, major cantilevers and complex free-form buildings.
- Campuses and developments: university, healthcare, industrial, business, residential and mixed-use campuses; multi-building masterplans and phased developments.
- Special projects: heritage, adaptive reuse, modular, temporary, disaster shelter, waterfront and climate-resilient buildings.

Each typology must define: occupancy/use decomposition; space and equipment schedule; functional adjacency graph; occupant and service flows; access/security zones; environmental/acoustic needs; accessibility needs; fire/life-safety interfaces; planning constraints; documentation set; specialist review roles; test projects; and explicit out-of-scope conditions.

## 7. Geometry and model capability requirements

The building model must not assume rectangular buildings or rooms. It must support:

- Arbitrary simple and compound polygons, concave and convex boundaries, holes, multipolygons and curved boundaries.
- Lines, arcs, circles, splines, NURBS/surfaces and parametric profiles where supported by the underlying geometry kernel.
- Non-orthogonal, rotated, radial, skewed, adaptive and multiple coordinated grid systems.
- Multiple coordinate frames, georeferencing, survey datums, local building frames and level-specific transforms.
- Split levels, mezzanines, stepped floor plates, sloped floors, terraces, atria, double-height spaces, shafts, voids and linked levels.
- Buildings of multiple wings, blocks, towers and independent but coordinated structures within one site model.
- Large extents and high object counts without artificial small-building bounds. Performance and precision limits must be measured and documented, not silently truncated.
- Stable semantic object IDs, parent/child relationships, host relationships, constraints, dependencies and provenance.
- Parametric dimensions and constraints with explicit degrees of freedom and solver diagnostics.
- 2D drawings and 3D building geometry derived from the same semantic model.

Geometry validity must include self-intersection, ring orientation, closure, sliver detection, duplicate edges, tolerance, topology, containment, adjacency, manifold/solid validity where applicable and coordinate-transform integrity. Tolerances must be explicit per operation and units; no universal tolerance may be silently applied to every host or project scale.

## 8. Design optimisation and architectural quality

Optimisation is multi-objective and project-specific. The engine must never optimise an arbitrary generic weighted score that hides mandatory failures. Hard constraints are evaluated first. Candidate scoring is then configured by the project and may include:

- Programme completeness and area efficiency.
- Functional adjacency and operational workflow.
- Travel distance, route directness and circulation clarity.
- Privacy, security and separation of incompatible activities.
- Daylight access, solar exposure, glare and shading.
- Ventilation opportunity, thermal comfort and energy implications.
- Acoustic zoning and separation.
- Accessibility and inclusive usability.
- View quality, spatial experience, legibility and design intent.
- Flexibility, future expansion, maintainability and lifecycle impact.
- Site fit, landscape and public-realm quality.
- Material efficiency and environmental performance.

Every metric requires its own definition, units, evidence source, applicability, normalisation and acceptance range. User weights and priorities must be visible. Show Pareto alternatives and trade-offs when objectives conflict. Never fabricate daylight, energy, acoustic or crowd simulations; report the specific analysis engine and input quality.

## 9. Safety and regulatory gates

Fire/life safety, accessibility, planning restrictions and other mandatory rules are non-compensatory gates. Where required information is missing, status is unresolved rather than pass. A code-derived numeric limit may only enter an active rule after source and edition verification, applicability review and test-case review.

Every life-safety result must include the building/occupancy scope, population assumptions, source clauses, geometry/model revision, calculation or validation method, exclusions, result and professional review state. Evacuation, smoke, fire, crowd and accessibility performance may require specialist tools and competent review beyond geometric checks.

Structural adequacy is outside this architectural rulebook. Architecture must preserve structural grids, openings, load-path interfaces and design intent without claiming that a cantilever, long span, transfer zone or foundation arrangement is safe. Structural rules, calculations and reinforcement are governed by a separate structural system and must be linked by explicit interface objects.

## 10. Rule authoring, source governance and lifecycle

Every individual rule shall conform to the architectural rule schema. At minimum it must declare a stable ID, title, rulebook, rule kind, requirement class, applicability, source basis, required inputs, validation method, outcome/failure action, required evidence, test cases, implementation status and review lifecycle.

Code rules must cite the exact document, edition/year, amendment, clause, jurisdiction/authority and source file/hash or official URL. Record effective dates and transition provisions where relevant. A rule may be active only when its source and applicability have been reviewed. Conflicting provisions must be resolved through a documented precedence decision; the LLM cannot decide legal precedence from memory.

Rule lifecycle: draft -> source_verified -> applicability_reviewed -> technically_reviewed -> test_verified -> active -> superseded/withdrawn. Only active rules participate in compliance decisions. Proposed and draft rules can be displayed as research notes but cannot produce a pass.

Each rule must carry valid, invalid, boundary, exception, missing-input and conflicting-input tests. Test fixtures must be versioned and hashed. Regression tests must run when rule logic, code source, building model or geometry engine changes.

## 11. Rule precedence and conflict resolution

Resolve in this order, subject to local law and project-specific legal review: applicable law and authority conditions; adopted codes and referenced standards; permit conditions; contractual/project specifications; client-approved functional requirements; professional guidance; quality objectives; model suggestions. This ordering is a governance aid, not a substitute for a jurisdiction-specific legal precedence analysis.

When two applicable constraints conflict, create a conflict record containing both sources, scope, affected objects, severity, available interpretations and the decision authority. Do not silently discard either rule. Stop only the affected design decision where safe continuation is possible; otherwise block the candidate.

## 12. Conversational editing requirements

Every editable object must have a stable identity and searchable semantic context. Commands may address objects through stable IDs, user selection, room/level/grid references or spatial descriptions. Ambiguous selection must prompt disambiguation before mutation.

An edit request must declare: target object(s); current values and revision; requested values; units; changed properties; preserved properties/constraints; dependent objects; triggered rules; expected geometry changes; rollback plan; and approval requirement.

Examples include: widen the window between grid A and B; move a door without changing its handing; turn a single entrance into an approved double door; alter an irregular room boundary while retaining its area; move a stair and update its slab void; resize an upper-floor wing while preserving the stair transition; revise the facade without moving the internal room layout.

After an edit, revalidate the changed objects and all dependency-neighbours. Do not rerun only a local dimension check if the edit affects circulation, egress, structure interfaces, daylight, room areas, facade or services. Show what changed, what stayed unchanged and any newly introduced issues.

## 13. CAD/BIM export and interoperability

Next3D remains the sole architectural construction workspace. AutoCAD, Revit, FreeCAD and BIMCraft are not contacted to create the canonical building model. Their registered tool inventories, object types, BIM concepts and property models are reference material for Next3D's own internal object library and export mappings.

Export is a separate, user-requested operation on a pinned Next3D project revision. Initial exchange candidates include IFC for semantic BIM, DXF/DWG for appropriate CAD drawing exchange and version-specific mappings for supported BIM products. Each format has an explicit mapping contract covering geometry, levels, grids, spaces, walls, wall assemblies, opening hosts, stairs, roofs, classifications, stable object identity, properties, quantities, dimensions, sheets and views.

Every mapping documents supported, transformed, degraded and unsupported features. Acceptance compares object counts, geometric deviation, semantic relationships, property sets, units, coordinate systems, quantities and drawing views. Receiving-side import, editing, save/reopen and round-trip comparison are required. Export never changes the canonical Next3D project. Never say 'export to any CAD/BIM product' until the specific format/version/feature matrix has passed.

## 14. Acceptance programme

Acceptance must include unseen, independently authored projects and blind user edits. The test portfolio must span simple and complex typologies, multiple jurisdictions, irregular geometries, diverse grid systems, small and large sites, multi-storey and split-level buildings, specialist occupancy flows and exchange targets.

Minimum test classes:

1. Brief comprehension: exact room/space counts, storeys, functions, constraints, units and clarification behaviour.
2. Site and planning: setbacks, envelopes, access, zoning, coverage, topography and site-scale development.
3. Geometry: polygon validity, curves, self-intersections, topology, shared boundaries, coordinate transforms and tolerance.
4. Spatial quality: adjacency, programme, area, privacy, daylight, ventilation and circulation.
5. Openings and components: real host relationships, clear openings, door handing/swing, double-leaf coordination, window changes and wall cuts.
6. Vertical movement: stair geometry, headroom, landings, shaft/void coordination, lifts, ramps and level transitions.
7. Fire and accessibility: project-applicable sourced requirements, evidence and specialist review.
8. Large/complex forms: atria, long spans, large cantilevers as intent, multi-wing buildings, high-rise cores and campus-scale coordination.
9. Revision: repeated edits to the same project; correct object resolution; preserved constraints; undo and recovery.
10. Internal construction: actual Next3D semantic object construction, stable IDs, geometry, wall offsets/joins, hosted openings, stairs/voids, levels and constraint preservation.
11. Internal renderer: accurate plan, roof plan, four elevations, sections, schedules and 3D scene from the same project revision; object selection and revision highlighting.
12. Interoperability: per-format export/import, receiving-side editability, data-loss reporting and round-trip comparison.
12. Robustness: ambiguous input, conflicting rules, missing sources, corrupted imports, partial failure, timeouts and unsupported capabilities.

Report hard-gate pass/fail separately from quality metrics. Publish per-typology, per-jurisdiction, per-host and per-geometry-family results. Averages must not conceal a critical failure in one category.

## 15. Relationship to existing repository assets

Preserve and extend the existing brief skills, residential floor-plan skill, design-intake engine, floor-plan contract, building-model intent schema, geometry-design-intent schema, staircase helper, native host connectors, live capability catalogues, approval bridge, geometry snapshot and persistence verification.

Existing residential logic is a specialised implementation, not the universal architectural model. Generalise it rather than replacing it with rectangular assumptions. Existing structural schemas and code-profile work remain separate; this architectural programme shall not claim structural design acceptance.

Existing datasets and perception models are optional components for drawing understanding and evaluation. They are not required to run the governance/rulebook/geometry system. Do not submit further Kaggle training as a prerequisite to this workstream unless the user explicitly reopens that decision.

## 16. Implementation sequence and exit gates

- A0 Governance: agree system authority, hard/soft rule classes, lifecycle, evidence and safety boundaries.
- A1 Rule schema and registry: validate the schema itself and register all 24 rulebook families.
- A2 Core invariants: formalise units, coordinates, identity, levels, geometry topology, grid references, openings, circulation, uncertainty and approval invariants; link existing validators honestly.
- A3 Typology catalogue: define building families, occupancy decomposition and specialist rule-pack interfaces.
- A4 Jurisdiction/code source pipeline: ingest, cite, version, verify and review official sources; no active numeric rule without evidence.
- A5 Universal building model: remove residential-only modelling assumptions; support arbitrary geometry and scale with measured performance limits.
- A6 Spatial solver: generate candidate layouts and evaluate hard constraints and quality objectives.
- A7 Life-safety/accessibility specialist gates: implement source-bound rules and required analysis/review routes.
- A8 Canonical Next3D workspace: persistent projects, semantic scene store, stable identities, live selection, conversational edit plans, revision diffs, approval, undo and verification.
- A9 Internal construction and renderer: deterministic object constructors, polygon/curve geometry, wall assemblies/offsets, component hosting, coordinated views, schedules and 2D/3D rendering from the canonical scene.
- A10 CAD/BIM export: per-format object mappings, IFC/DXF/DWG and later selected native formats; import, semantic-loss and round-trip acceptance.
- A11 Blind architectural acceptance: unseen test portfolio, external review, published internal-construction/renderer metrics and explicit known limitations.

Exit criteria are evidence-based. Documentation, a registry entry, schema, unit test, model output or compilation pass cannot be substituted for a tested implementation of a rule or an accepted native workflow.

## 17. Current known limitations at framework creation

- The existing design-intake and floor-plan path is residential/commercial-office weighted and includes rectangular room allocation assumptions. It needs generalisation for arbitrary polygons and specialist uses.
- The building-model intent schema has bounded extents/counts and a relatively narrow room/opening representation. The next version must justify limits from tested scale/performance rather than carry them forward accidentally.
- Existing architecture guidance mentions privacy, daylight, ventilation, stairs, doors/windows, roofs and elevations, but these are not yet a complete, executable, jurisdiction-aware rule set.
- The code-profile catalogue identifies disciplines and code-selection requirements; it is not a verified repository of all applicable architectural clauses.
- A local workspace project store and renderer-facing semantic scene index now exist, but the internal renderer is not yet integrated: current status is `SEMANTIC_SCENE_READY_RENDERER_INTEGRATION_REQUIRED`. A scene index is not a rendered plan or 3D model.
- The v1 room solver still places rectangular zones; the v2 model validates polygon/curve geometry but does not yet provide a complete general polygonal spatial synthesis engine or all semantic constructors.
- Component profiles for wall assemblies, doors/windows, stairs, floors/roofs and facades, actual internal 2D/3D rendering, semantic editing and project-level undo remain outstanding.
- Export mappings and round-trip fidelity remain outstanding. External host compilation is not part of canonical Next3D construction.

## 18. Release principle

Next3D shall prefer an honest unresolved result over a confident but unsupported design. The goal is not to generate something that looks architectural. The goal is to generate, validate, explain, edit and exchange a coherent architectural model whose requirements and limitations can be independently inspected.