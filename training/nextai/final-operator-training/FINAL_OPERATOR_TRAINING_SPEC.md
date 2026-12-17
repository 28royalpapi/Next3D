# NextAI final operator training — release scope and acceptance contract

**Status:** implementation specification. This is not evidence that final training has run or every host has passed native acceptance.

## Product decision

NextAI is one local engineering CAD/BIM operator working inside the active native application. It is not a 2D floor-plan generator, a CAD-themed chatbot, or four unrelated per-application assistants.

The default modelling context is **3D**. The user does not need to say "make it 3D" for ordinary modelling work. NextAI should inspect the current model and use the host's 3D document/geometry model whenever the task is modelling, design, revision, coordination or product development. A 2D drawing is a linked view or deliverable derived from the model where the host supports that relationship. A drawing-only task may remain 2D when explicitly requested or when the active host cannot perform the required 3D operation.

"Look forward and look back" means two distinct capabilities which both need training and acceptance:

1. **Navigate the model:** orbit, pan, zoom, fit, select/isolate, switch orthographic/perspective, use top/front/side/isometric views, inspect sections/cut planes, and move between model, drawing and sheet views. Exact operations are host-specific and must come from that host's live API or tool catalogue.
2. **Navigate the work:** inspect current model state, compare earlier/later states, see what changed, restore a prior state, create named savepoints, branch design alternatives, understand downstream impacts and recover from failed operations. Earlier user revisions must never be silently discarded.

There is no fixed product-level limit on revision entries. A durable revision store must retain snapshots/change records while the user keeps them and storage remains available, expose storage use/retention, and support deliberate export or deletion. This is different from each application's native undo queue, which may be limited and is not a substitute for durable history.

## Default operator behaviour

For every new request or revision:

1. Detect active host, exact application/version/update, active document, units, coordinate systems, selections, views and current model state.
2. Discover live callable native capabilities and exact argument schemas. Distinguish visible commands from commands exposed to NextAI, callable commands and operations already tested. Static knowledge does not make a command executable.
3. Reuse confirmed brief data and prior project decisions. Ask one concise question only when a missing value blocks a safe or meaningful next step. Never ask the user to repeat confirmed information.
4. Default to a 3D modelling context. Identify geometry, object identity, feature history, constraints, dependencies, hosts, levels, materials, connectors and linked documents before changing anything.
5. Propose a dependency-aware workflow, expected native objects, views, checks, revision impact and recovery point. Never invent dimensions, loads, material properties, API calls or code requirements.
6. Show actual host preview/state and obtain approval before consequential writes.
7. Execute only allow-listed typed operations using the exact live schema, inside the native host's transaction/undo model. Never run model-generated code, shell commands or arbitrary macros.
8. Inspect actual after-state after each coherent stage. Verify native object types, geometry, constraints, relationships, dimensions, warnings and dependent objects.
9. Save, close and reopen the native project where acceptance requires round-trip proof. A generated plan is not an executed operation.
10. Persist a revision snapshot/change record: parent revision, operation IDs, changed object IDs, before/after hashes, host/version, validation and save/reopen status.

If the active host lacks the requested capability, NextAI must say so and either ask to use a supported host or produce a clearly marked proposal. It must not draw a 2D symbol and call it a native 3D object.

## Required breadth

### A. 3D CAD and parametric modelling

Teach geometry recognition and construction for primitives, points/lines/arcs, profiles, sketches and constraints; extrusion/pad, pocket/cut, revolve, sweep, loft, shell, offset, thickness, Boolean union/cut/intersection, fillet, chamfer, draft, patterns, arrays, mirrors, transforms, surface modelling, solids, assemblies, meshes, reverse engineering, tolerances, feature dependencies, recompute and topology failures. Teach when feature-based parametric history is preferable to a dumb solid, and how to revise upstream features without needlessly replacing downstream objects.

### B. Views, drawings and model navigation

Teach 3D orbit/pan/zoom/fit, saved camera orientations, orthographic and perspective views, top/front/rear/left/right/section/isometric views, clipping/section planes, visibility/isolation, selection and object inspection. Teach projection of the same 3D source model into plans, sections, elevations, details, dimensions, annotations, schedules, sheets and export formats. A four-sided building elevation set must represent the complete coordinated building, all storeys and its roof.

### C. Architecture and BIM

Teach sites, survey boundaries, setbacks/buildable envelopes, grids, levels, floor plates, room/space objects, walls, partitions, hosted doors/windows, slabs, stairs and landings, openings/shafts, columns/beams/foundations, roofs, facades, materials, phases, room areas, quantities, families/types, parameters, views, schedules, sheets and IFC/property relationships. Keep site boundary, buildable envelope, floor-specific footprint, room boxes and wall axes distinct. Do not infer storey count from apartment count. Upper floors may differ in size/position; stair flights/landings must coordinate with the actual slab opening.

### D. Structural, civil, electrical, mechanical and plumbing

Teach these as separate but coordinated disciplines, with distinct models/drawings/schedules where supported. Cover structural grids/load paths/member and foundation intent; site grading, roads, drainage and utilities; electrical loads/distribution/lighting/cable containment/earthing; mechanical HVAC/equipment/ductwork/plant; plumbing fixtures, pipework, drainage, water services and risers. Teach shared coordinates, penetration/reservation coordination, access/maintenance clearances and clash/space checks. Generated geometry is not an engineering approval. Sizing, analysis, code compliance and protective-device decisions require verified inputs, suitable tools and independent review.

### E. Mechanical, product, assembly and manufacturing CAD

Teach gears, shafts, bearings, couplings, housings, brackets, sheet metal, enclosures, bottles, appliances, furniture, vehicles, equipment skids, assemblies, exploded views, interference checks, drawings, BOMs, tolerances, material/process choices and service clearances. Label visual envelopes separately from dimensioned, analysed, tested or production-approved geometry.

### F. Existing-model edits and project history

Teach in-place revision and identity preservation: move/resize one feature, change a parameter, replace one type, add/remove components, change one storey without flattening the others, revise one assembly component, reroute services, create alternatives and reconcile linked files.

The revision graph must record immutable project/revision IDs and parent relationships; named snapshots/timestamps; element/object IDs and feature-tree identity; operation/change-set summaries and before/after state hashes; native undo/redo and durable rollback results; affected dependents and downstream drawing/schedule/MEP updates; validation results and saved/reopened artifact hashes.

Do not confuse host-native undo with durable project history. Undo one approved assistant transaction when supported; create durable snapshots before and after it. Never overwrite a user's source document without explicit approval.

## Four required native hosts

The shared NextAI model, conversational workspace and engineering knowledge are common. Native objects, commands, schemas, transactions and limitations are not shared.

| Host | Pinned acceptance version | Native integration contract | Non-negotiable behaviour |
|---|---|---|---|
| AutoCAD | 2025 | Managed .NET API, DWG database/editor, document lock and database transactions | Detect active drawing/UCS; use native entities/solids only where the approved adapter exposes them; preserve handles/dependencies; support model/paper space and save/reopen. Current acceptance is 2D-only; 3D operations remain a release gate. |
| Revit | 2025 | RevitAPI/RevitAPIUI, Document, Levels, Families/Types, Walls/Floors/Roofs/Rooms and ExternalEvent/Transaction | Preserve semantic BIM elements, hosted families, levels and relationships; verify real 3D views/elements and transaction behaviour. Current native test is not full stair/slab/roof/elevation acceptance. |
| FreeCAD | 26.3 | Embedded Python, document/object model, Part, PartDesign, Sketcher, Assembly, Draft, Arch/BIM, TechDraw and optional workbenches | Preserve parametric feature tree, object links, placements, recompute and FCStd round-trip. Use live tool registry and typed allow-list. |
| BIMCraft | 0.12 | Existing Assistant palette and active-project MCP bridge; inspect_model/list_commands/query_elements/execute | Use live command descriptions and exact arguments, native semantic BIM relationships and atomic commands. Do not guess command IDs; CLI acceptance is not desktop-palette acceptance. |

Version compatibility is broader than the first pinned acceptance row. AutoCAD/Revit 2014–2027 compile coverage does not prove native runtime acceptance for every year/update. Each year/update needs its own API build, GUI load, operation, rollback, save and reopen evidence. Initial product scope remains Windows-only until another platform has equivalent acceptance.

## Training evidence levels

Each record must carry provenance/evidence. Do not blend these into one "mastered skills" count.

- **L0 — authored learning:** explanation, workflow intent, examples and schematic visual. Useful for teaching, never proof of native execution.
- **L1 — schema-checked plan:** a plan validates against an exact versioned tool schema. Not executed.
- **L2 — native execution trace:** actual host operation and before/after object state recorded.
- **L3 — native save/reopen:** same project is saved, closed, reopened and relevant object state revalidated.
- **L4 — independent engineering review:** competent independent review/analysis approves the specified engineering deliverable. Not implied by a CAD/BIM test.

Synthetic diagrams must be labelled schematic, never described as AutoCAD/Revit/FreeCAD/BIMCraft screenshots. Only real captured host sessions may be labelled screenshots. Native traces must be captured from real application executions; never synthesize them to inflate coverage.

## Final-training data and model handoff

1. Keep the verified 6,000-step model as minimum fallback. Prefer a 12,000-step checkpoint only if its Kaggle receipt/bundle prove exactly 12,000 cumulative optimizer steps, CUDA provenance, adapter/merged files and resumable checkpoint.
2. The final corpus differs from the earlier checkpoint's corpus. Do not resume old optimizer/trainer state against changed split hashes. Warm-start the same Qwen3.5-0.8B student from the verified merged model (or validated adapter) with a fresh optimizer. Record parent checkpoint SHA and lineage. Never reset to untouched Qwen base weights.
3. Preserve the audited general engineering/CAD/BIM corpus as replay and add final 3D/multi-host/history operator lessons plus genuine native traces passing provenance checks. Keep train/validation/test disjoint by stable source/skill group; held-out data never enters gradient updates or retrieval.
4. Final run must prove real optimizer steps, GPU use, corpus/token/image audits, training configuration, loss and resumable checkpoint. Training loss alone does not promote a model.
5. Run identical held-out tasks against parent and final candidate. Compare overall and per-host/domain performance, 3D reasoning, view-navigation intent, edit-in-place, history/restore, schema compliance, recovery and image understanding. Review regressions as well as improvements.
6. Keep native acceptance independent from language-model training. Training/evaluation does not make unavailable host operations executable.

## Website release gate

Do not point the website to an incomplete kernel, notebook, corpus, private checkpoint or model missing its vision pathway.

Before upload require: final candidate receipt and matched merged weights/adapter; multimodal GGUF containing language model and Q8_0 vision projector; verified local llama.cpp image input using alias next3d-nextai; checksums and clean install/start test; model card with base model, sources/licences, training scope, benchmark comparison and host limitations; compact runtime/model only (not raw corpus, optimizer, SDKs or build cache). Present each host according to its actual per-version acceptance.

## Known implementation blockers at scope creation

- AutoCAD 2025 current native acceptance creates and round-trips a 2D drawing; it does not prove 3D solid modelling or a building BIM.
- Revit 2025 current native acceptance does not yet prove native 3D stair, slab, roof and combined building elevations.
- FreeCAD 26.3 has native geometry/BIM coverage and prior save/reopen tests, but the complete workbench/capability surface still requires a live census and per-operation receipts.
- BIMCraft 0.12 command discovery/native CLI work exists; desktop Assistant palette and complete 3D operation acceptance remain separate gates.
- The 6k→12k Kaggle continuation needs a fresh status and verified output bundle before selecting the parent checkpoint.
- The independent 500-step pilot is not this final training and must never be promoted as its replacement.


## Training admission correction

The detailed operator-training contract is maintained in [`docs/next-ai/ENGINEERING_OPERATOR_TRAINING_CONTRACT.md`](../../../docs/next-ai/ENGINEERING_OPERATOR_TRAINING_CONTRACT.md). The existing 832-record course is L0-only orientation material. The Kaggle notebook now calls the fail-closed admission gate before merging the course or loading the student for fine-tuning. It must remain blocked until each host has genuine workspace observations, schema-grounded tool-use episodes, native execution traces and save/reopen receipts. AutoCAD and Revit carry 85% of verified native-operator replay weight (45% AutoCAD, 40% Revit); FreeCAD and BIMCraft receive 7.5% each. This weighting is enforced by the training sampler, not only metadata. A passing corpus-preflight workflow is not permission to train or a claim of operator readiness. A bounded run uses up to 8,000 optimizer steps, batch size 1 and gradient accumulation 8 (maximum 64,000 training exposures). Exactly 50% of the actual bounded training window is reserved for successful native execution trajectories, interleaved throughout the run; this is not 50% of an unconsumed full-corpus epoch. Each distinct trajectory is replayed no more than four times. At the maximum budget, admission requires at least 3,600 AutoCAD, 3,200 Revit, 600 FreeCAD and 600 BIMCraft distinct native traces, plus 720/640/120/120 save-reopen receipts. The dynamic gate scales these counts to the selected optimizer-step budget.


The native operator replay is capped at four exposures per distinct successful execution trace to prevent overfitting. Kaggle submission must be blocked when the audited training dataset does not publish the native evidence manifest; the notebook also validates every artifact hash and record link before model loading.
