# NextAI — structural design workflow and 4D product contract

## 1. Product decision

NextAI is the standalone engineering workspace and the owner of structural design workflow, project rules, calculation intake, validation and reviewable structural drawing intent. It does not require AutoCAD, Revit, FreeCAD or BIMCraft to be open for a structural request. Architectural models or drawings from those applications may be imported as read-only source context when needed.

A user-selected external reasoning model may return a draft calculation candidate, but it is not an engineering authority. NextAI validates completeness and provenance; independent calculation verification and qualified engineer review remain required. The normative method registry is currently empty, so code-verified numerical design is blocked until reviewed method packs are admitted.

The product loop is:

**Create/open workspace project → describe building and structural scope → confirm measured geometry and design basis → inspect source/soil evidence → ask for missing inputs → optionally obtain a consent-scoped external draft → validate completeness/provenance → prepare workspace-only structural member/rebar intent → independent review → prepare draft reports/sheet registers → build 4D programme.**

AutoCAD, Revit, FreeCAD and BIMCraft remain architectural native integrations in this release. Native structural member creation, structural drawing mutation and reinforcement/rebar editing in all four hosts are explicitly deferred. No structural intent may be compiled into or submitted through a native-host action sequence.

## 2. What the local model must learn

Train the local model on the NextAI workflow, not on pretending it can solve structural calculations. It should learn to:

- detect the current building type/use and ask whether it is residential, mansion/large residence, commercial, industrial or mixed-use;
- inspect workspace project grids, levels, footprint, clear spans, openings, supports and materials, or use read-only architectural source context imported from a host;
- distinguish a one-storey bungalow, two-storey/first-floor, multi-storey and larger commercial tasks without using the building label as a shortcut for beam/column/slab sizes;
- select the correct structural component patterns and identify missing loads, combinations, materials, site information or code edition;
- prepare an exact, consent-scoped input package for the user-selected provider/model;
- reject missing members, missing four-way slab moments, incomplete reinforcement faces/directions, missing bar schedules and source-hash mismatches;
- convert a complete candidate into a reviewable workspace-only structural member/reinforcement intent and clearly report that native structural/rebar execution in the four host applications is unavailable;
- create and update a construction WBS, activity dependencies, worker roles, equipment IDs and native-element links for 4D.

The local model does not own the external provider's calculations. It should be tested on correct routing, complete structured outputs, clarification and refusal/blocking behaviour—not on claiming structural competence because it can repeat a code paragraph.

## 3. Building-pattern matrix

Building categories are routing/coordination contexts only. Every project still requires measured geometry and an agreed structural scheme.

| Context | Minimum building information | Structural patterns to consider |
|---|---|---|
| Bungalow | site/footprint, room/wall layout, grid/span map, roof type, intended use, ground conditions | load path, slab/ground floor, beams or bearing walls, columns where present, foundation, lintels/openings, roof support |
| Two-storey / first floor | actual lower/upper level datums, column continuity, stairwell/voids, framing and transfer conditions | foundations, column stacks, beam/framing plans per level, suspended slabs, stair/landing, lateral stability, roof framing |
| Multi-storey residence | every level, repeated/non-repeated bays, drift/stability system, vertical load path, service openings | global frame, cores/walls, columns, beams, slabs, foundation, stairs, robustness and connection details |
| Mansion / large residence | long/irregular spans, double-height spaces, balconies, cantilevers, pools/retaining/site features | global irregularity/torsion, transfer members where required, slab panels, columns, retaining/foundation and special details |
| Commercial / industrial | occupancy/use, imposed loads, plant loads, vibration, fire strategy, clear spans, roof/plant geometry, construction stages | global stability, floor/roof framing, columns, long-span members, connections, foundations, robustness and special loads |

A pattern is selected from measured spans, supports, materials, use, actions and ground conditions—not from a preset building-size lookup table. Missing inputs must result in questions or a blocked calculation, never invented dimensions or assumed loads.

## 4. Structural calculation request patterns

All member results use explicit IDs and units and bind to the exact native-document and design-basis SHA-256 values. Every check has one of reported_pass, reported_fail or not_checked. A reported pass includes the referenced calculation evidence. These are external-reported dispositions until independently reproduced by a trusted solver/checker.

### Global frame

Required inputs: building grid, level stack and elevations, lateral-resisting system, diaphragm assumptions, supports, load cases/combinations and continuous load path. Required outputs include global stability, storey drift, base shear and torsional response with model/solver identity and evidence.

### Two-way slab

Required inputs: panel ID, clear X/Y spans, each supported/free/continuous edge, slab system, thickness, openings, support layout, concrete/steel grades, loads and combinations. Require the four moment regions **Mx+, Mx−, My+, My−** (with units), shear in X/Y, deflection and relevant crack/serviceability checks. Reinforcement groups must contain bottom-X, bottom-Y, top-X and top-Y. Each group carries bar mark, diameter, cover, spacing or count, distribution direction/axis, 3D centreline coordinates in millimetres and anchorage/lap details. One arbitrary steel line or one bar is not a completed slab reinforcement layout.

### Beam

Require member ID, grid start/end, clear span, support/continuity, section, loads, material grades and design actions. Include top and bottom longitudinal reinforcement, closed links/stirrups, shear/torsion/deflection, anchorage and detailing zones. Provide beam schedule, framing plan, longitudinal sections and details.

### Column

Require grid, level stack, clear/effective lengths, restraints, section, material grades and axial/biaxial actions. Include longitudinal bars, ties/closed links, confinement regions, lap/anchorage, slenderness and second-order checks. Provide per-level column layout and schedule.

### Foundation and soil

Upload the actual geotechnical report. Keep original bytes and SHA-256. Each extracted parameter includes value, unit, test method, report page and the report hash; confidence and variability must be preserved. An engineer reviews the interpreted stratigraphy/groundwater and design values before foundation or retaining-wall design proceeds. Required checks may include bearing, total/differential settlement, sliding, overturning, uplift, punching, flexure and shear as applicable. Never invent a safe bearing pressure from a soil-report title or generic soil type.

### Stair, retaining wall, connection

Stairs require flight/landing geometry, level datums, support/load path, material, headroom and clearances plus flight/landing reinforcement. Retaining walls require retained levels, earth/water pressure, surcharge, drainage and global stability. Connections require connected-member references, forces, material grades, connection type and explicit bolt/weld design basis.

## 5. Design-code profiles

Code profile includes jurisdiction, exact standard family/edition, national annex/NA decision, load standard, load combinations, units and project-selected use. Do not mix clauses or factors between editions. The initial profile list includes BS EN 1992-1-1:2023 as a selectable Eurocode 2 concrete edition, with the relevant National Annex and companion Eurocodes/load standards identified by the project, and BS 8110-1:1997 as withdrawn legacy-only with an explicit justification. A Nigerian project must additionally confirm applicable Nigerian statutory/building-code requirements and the selected standards accepted by the responsible engineer. The profile registry must carry source, edition, effective/withdrawn status and review date; this document is not itself the code text.

No model can switch the code profile mid-request or mark a withdrawn standard as current. A failed/missing code input blocks the calculation request.

## 6. External model and privacy contract

Provider ID and model ID are user choices. The consent record binds the exact provider, model, project/document hash, design-basis hash and data categories being shared. A changed document, model, provider or scope requires renewed consent. No silent provider fallback is permitted. External output must identify method, solver/calculation engine and version; it remains draft_unverified. The external model cannot set engineer approval, professional certification or issue-for-construction status.

NextAI's current validation checks presence, identity, units, member coverage, moment/reinforcement grouping and traceability. It does **not** prove the numerical solution is correct or that a code check is valid. Independent calculation verification, code review and qualified professional sign-off remain mandatory before construction issue.

## 7. Workspace drawings and native-host boundary

Structural member and reinforcement geometry produced by this workflow remains a structured, reviewable workspace intent. It is not a native AutoCAD, Revit, FreeCAD or BIMCraft object and must not be sent to the generic native action queue. The MCP drawing-intent tool accepts no host selector and returns `target_surface=nextai_standalone_workspace`, `native_host_execution_available=false` and the deferred-host list.

The workspace may prepare design-basis notes, load-path schedules, per-level framing intent, member/reinforcement schedules, sections/details as draft deliverables and 4D links. A sheet register is only a planned list; it is not proof that a drawing sheet or native model was generated. Any future host-specific structural integration requires a separate release decision, verified native APIs, transaction/undo/read-back and installed-host save/close/reopen acceptance.

Architecture remains the active native-host scope for AutoCAD, Revit, FreeCAD and BIMCraft. Structural/rebar native actions must fail closed in every host; BIMCraft `rebar_detail` is specifically blocked before the live execute call.

## 8. 4D construction intelligence

4D is in the NextAI product now. Activities bind to actual native element IDs and can include survey/set-out, excavation, reinforcement fixing, formwork, concrete placing/curing, frame/slab cycles, blockwork and MEP installation, inspection and handover. The user chooses crew counts and productivity assumptions for surveyors, structural/site engineers, foremen, masons, carpenters, steel fixers, concreters, plant operators, QA/QC, HSE, electricians and plumbers. The production role is explicit so a mason, engineer or machine operator is not incorrectly counted as interchangeable output. Changing the production crew recalculates duration and the CPM finish. When the user supplies `resource_availability.crew_counts` and `resource_availability.equipment_counts`, NextAI also computes a deterministic earliest-feasible-start resource-levelled schedule in topological order. Every resource demand must have a declared capacity; missing or insufficient capacities block the schedule. Without this optional register, the output is explicitly marked `not_requested` and NextAI does not assume resource availability. Each activity may carry user-reported `progress_percent` (0–100). Any non-zero progress must include an explicit UTC `progress_updated_at_utc`; invalid or missing timestamps block the schedule. Progress is never inferred from planned dates.

The cinematic renderer uses Blender with a GLB exported from the native host. It maps each GLB object to the originating native ID and checks the GLB file hash before creating a scene. Scheduled elements appear progressively; task cards show crew/equipment and the camera moves around the model. The scene and movie are separate presentation outputs, not an authoritative design model. The resource-levelled schedule is a deterministic priority heuristic, not an optimized global solution. Calendars, earned value/cost, live progress feeds, detailed individual-worker animation and construction physics remain future capabilities.

## 9. Training and GPU plan

Phase 3's local-model dataset should teach NextAI workflow routing, questions, output schemas, structural patterns, refusal/blocking checks, native tool selection and 4D planning. It should not treat external model answers as ground-truth structural calculations unless an independently reviewed solver result exists. Separate planning examples from native-execution receipts; keep source licences, held-out splits and reviewer provenance.

A 30,000 / 35,000 / 40,000-step training budget is a candidate to benchmark, not an approved change to the existing 6,000-step guard. First verify the private dataset exists, assemble and hash the complete corpus, run the preflight, then measure actual steps/second and GPU memory on the exact training recipe. Only then select a step count that fits the available GPU quota with time for save/checkpoint/evaluation. The GPU allocation must not be spent on an incomplete or unverified dataset.

## 10. Release gates

- Exact native document, host version, code profile and source report hashes verified.
- All required member inputs, calculation effects, checks and reinforcement geometry are present and independently reviewed.
- Workspace structural intent, report/schedule outputs and source/design-basis hashes independently reviewed; no native structural mutation is expected in this release.
- Structural drawings/schedules checked by a qualified structural engineer.
- 4D model export hash, native-element mapping, CPM links and scene manifest verified; Blender version/render recipe recorded.
- No issue-for-construction label until the actual professional approval process is recorded.
