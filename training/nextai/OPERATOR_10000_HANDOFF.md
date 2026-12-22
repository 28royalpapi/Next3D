# NextAI — 10,000-step native engineering operator training

**Authoritative handoff for the new Phase 2 training branch.** This document supersedes all earlier 8,000-step and 9,000-step Phase 2 drafts.

- Repository: `28royalpapi/Next3D`
- Branch: `nextai-native-operator-10000`
- Base: verified Phase 1 Qwen3.5-0.8B LoRA adapter at exactly 6,000 optimizer steps.
- Phase 2: exactly 10,000 additional optimizer steps; cumulative target 16,000.
- Disqualified source: `habeeblateef/nextai-qwen3-5-engineering-operator-8000-step`. It must not be used as a checkpoint, data source, or warm start.
- Kaggle kernel metadata: `training/nextai/kaggle-operator-10000/kernel-metadata.json`.
- Kaggle notebook: `training/nextai/kaggle-operator-10000/nextai_native_engineering_operator_10000.ipynb`.

## What NextAI is being trained to do

NextAI is a collaborative, closed-loop native CAD/BIM operator, not a question-answering model. It must observe the actual host workspace and viewport, identify the host/version, active document, units, coordinate system, view, selection and current command, discover the live native tools and exact argument schemas, ask for missing information, plan typed operations, request approval for mutations, execute through the reviewed host adapter, inspect real results, correct errors, and verify the saved native document after close/reopen.

The four application targets are distinct and non-interchangeable:

| Application | Type | Native execution priority |
|---|---|---:|
| AutoCAD | CAD | 35% |
| Revit | BIM | 35% |
| FreeCAD | CAD | 15% |
| BIMCraft | BIM | 15% |

Each task must use the active application's actual discovered command/tool. No fabricated tool names or guessed parameter schemas may be used.

## Architectural and geometric curriculum

The dataset must teach architectural principles, not merely label rectangles. It covers proper room programmes, adjacency, privacy zoning, circulation, exterior bedroom windows, internal/external doors, double doors, wall thickness, openings, stairs, dimensions, room areas, gross/net budgets and leftover-space reasoning. The shared floor-plan wall contract treats the site/building envelope as one outer shell: room rectangles describe space regions, exterior edges are emitted once, and an internal partition shared by two adjoining rooms is emitted once—not as two closed nested room boxes. The solver must report area deficits/surplus without silently resizing confirmed room targets. This is conceptual planning support, not construction-ready code compliance.

The nine required footprint families are rectangular, L-shaped, C-shaped, U-shaped, T-shaped, stepped, irregular polygon, asymmetric and cut-through. The source plan collection must contain at least 200 distinct, hash-verified and licensed architectural floor-plan sheets. The dataset gate rejects repeated copies, synthetic illustrations, unlicensed images or duplicated image hashes.

Multi-storey training explicitly distinguishes Ground Floor, First Floor and higher levels. Plans can have different floor plates, setbacks, voids and double-height spaces. Stair types include straight flight, dog-leg, half-turn and L-shaped where the active host supports them. Building plans must yield front, rear, left and right elevations and sections from the same model, with orientation and level relationships checked.

Room-area tasks use actual dimensions and square-metre calculations. The model must explain feasibility, wall/circulation allowance and unused area; it must not silently force an impossible schedule into a footprint.

## MEP and other engineering disciplines

Electrical, mechanical/HVAC and plumbing examples must reference the same architectural plan, dimensions, rooms, shafts and level identities. Electrical content includes sockets, lighting, switches, distribution and circuit references. Mechanical/HVAC includes equipment, supply/return/exhaust systems, ducts and terminals. Plumbing includes fixtures, hot/cold supply, sanitary drainage and risers. MEP sheets require native connectivity and same-model reference checks.

Mechanical CAD includes dimensioned components, car/body components, headlight details, spanners, machine parts and assemblies. Electrical engineering drawings and other relevant CAD workflows are included where the host's actual native toolset supports them.

## Interactive operator behaviours

- Line request: identify the live native line tool, ask for missing start/end point or length, direction/angle and units.
- Arc request: discover supported native arc-construction methods and ask which method the user intends; collect only the parameters required by that method.
- Region/object selection: guide the user to position the cursor and select the intended region when supported; inspect the actual host selection result before modification.
- Workspace awareness: observe selection changes, active view, active command, drawing changes and native tool responses rather than assuming user actions occurred.

## Native application readiness gaps discovered during review

The training contract is intentionally stricter than the present adapter implementations. Repository inspection found these current limitations:

- AutoCAD currently advertises a small executable capability surface, including a fixed sample line operation and dedicated floor-plan/MEP commands; it does not yet expose a full measured line/arc/cursor-region selection tool suite through the broker.
- Revit currently advertises a small capability list centred on native wall creation and floor-plan handoff; separate general line/arc/region-selection operations are not exposed as a complete NextAI action catalogue.
- FreeCAD currently advertises native line and box creation; its toolbar/workbench inventory is read-only observation and is not itself an executable command API. Arc creation and interactive region-selection capabilities still need reviewed broker exposure.
- BIMCraft supports live MCP `tools/list` and native `list_commands` discovery, but the actual command set is installation/project dependent and must be inspected and safely typed before it can count as an executable training operation.
- The shared `floorplan_contract.py` currently defines a rectangular envelope and rectangular room geometries. It does not yet encode general polygon boundary loops. Therefore non-rectangular footprint training is forced through `nextai_action_plan.v2` native operations and must carry explicit independent evidence IDs for footprint topology, shape matching and boundary geometry. The older Designer Control floor-plan schema is not accepted for this family.

These are implementation and product-release gates, not reasons to fabricate evidence. The current Phase 2 training corpus deliberately distinguishes source-backed operation-learning procedures from completed native desktop executions. The notebook is fail-closed on missing or unlicensed source assets, invalid splits, incorrect counts, and invalid training configuration. Real desktop execution, tool-schema capture, and save/close/reopen acceptance remain mandatory before production release, but are scheduled as a post-training gate.

## Training-data admission requirements

Phase 2 uses 7,600 source-linked native-operation learning records derived from reviewed host-specific documentation and API references. They are training procedures—not successful native desktop execution traces. Host records are distributed in the stated 35/35/15/15 proportions:

| Host | Source-backed operation-learning records |
|---|---:|
| AutoCAD | 2,660 |
| Revit | 2,660 |
| FreeCAD | 1,140 |
| BIMCraft | 1,140 |
| **Total** | **7,600** |

The separate 10,000 figure is additional optimizer steps, not dataset records. The operation reference catalogue currently contains 114 host-specific operation definitions grounded in 70 source references; the builder expands the reviewed source procedures into exactly 7,600 training rows with the approved host allocation, plus separate validation and held-out test rows. Each procedure retains its host, native identifier/API, source references, argument contract, prerequisites and verification intent. The training workflow labels these rows as reference-derived procedures and explicitly keeps native execution evidence false and native trace training records at zero. They must never be described as 7,600 successful desktop actions. When an actual native operation is later captured, it requires a running host/session observation, exact live tool schema, successful native result, pre/post state chain, saved native project, verified close/reopen and independent checks. Authored tool calls and generated plan images cannot be relabelled as native execution evidence.

Every host's reference-derived learning records and curriculum cover line/arc operations, cursor-region selection, all nine footprint families, floor-area budgeting, front/rear/left/right elevations, sections, distinct ground/first floors, architecture-linked MEP and host-specific mechanical/service work. These are procedure-learning examples; only live desktop acceptance can establish that a particular installed host/version actually executes them.

## Host-native tool map and execution rules

The host-specific mapping now lives in `training/nextai/operator_phase2/native_tool_map.v1.json`. It maps the user's engineering intent to the native commands/APIs that must be discovered and invoked in each installed application:

- **AutoCAD:** parameterized LINE, ARC, PLINE, closed REGION, real Editor selection, dimensions and editing operations, plus native 3D solid creation/boolean/edge operations where the installed edition supports them.
- **FreeCAD:** Sketcher geometry and explicit constraints/solver state; PartDesign Body, Pad, Pocket, Revolution, Fillet and Chamfer; then Arch/BIM, TechDraw and MEP specialist operations.
- **Revit:** levels and grids, Walls/Rooms/hosted openings, floors/roofs, separate architectural and structural column categories, actual 3D Stairs, elevations/sections, and connected HVAC/plumbing/electrical systems.
- **BIMCraft:** live MCP tool schemas and live `list_commands`, including separate `column` and `structural_column` operations, architecture, detail lines, dimensions, views and service-network commands.

The map is a reference contract, not a static permission list. The live host's tool catalogue and exact schema are authoritative. A ribbon/menu/toolbar observation is not executable evidence. The native application must return actual object IDs and a verifiable result for every positive training operation.

## Enforced 10,000-step curriculum

The seven-stage curriculum is defined in `operator_phase2/operator_step_curriculum.v1.json` and is now read by both the Phase 2 dataset builder and the trainer. Every scenario family in the training profile maps to a stage; Phase 2 rows missing a stage label are rejected. The trainer rejects a Phase 2 corpus that is mixed with non-Phase-2 training rows or that lacks at least one record for each of the seven stages on each of the four hosts.

| Stage | Target step window | Main learning objectives |
|---|---:|---|
| Workspace and native tool fluency | 1–900 | Workspace observation, live tool discovery, clarifications, measured line/arc and selection |
| 2D drafting, sketching and selection | 901–2,300 | AutoCAD drafting/editing, FreeCAD Sketcher constraints, Revit/BIMCraft detail operations |
| Architectural reasoning and native building | 2,301–4,900 | Room programmes, areas, footprints, columns/grids, levels, floors, stairs, roofs, elevations and sections |
| Coordinated MEP | 4,901–6,700 | Electrical, HVAC and plumbing systems, same-building references and connectivity |
| Mechanical geometry and assemblies | 6,701–8,200 | Mechanical drawings, FreeCAD PartDesign feature history and AutoCAD 3D solids |
| Image-to-native reconstruction and recovery | 8,201–9,400 | Reconstruct drawings, compare dimensions/topology, detect errors and recover |
| Integrated operation and persistence | 9,401–10,000 | End-to-end design, verification, save, close, reopen and post-reopen inspection |

The training record sampler uses the seven-stage order and deterministic spaced rehearsal. The step windows above are curriculum targets, not a promise that the Trainer will stop at an exact stage boundary: records are ordered by stage and the trainer's measured exposure report is retained. The 35/35/15/15 host sampling target remains unchanged.



## Pinned architectural reference plan pack

The Kaggle notebook now has a separate plan-reading corpus preparation step based on **Modified Swiss Dwellings (MSD), enriched**:

- Dataset: `philippds/modified-swiss-dwellings-enriched`.
- Pinned data revision: `fcf10091b7f8133a984cd5eb7778d48579f87673`.
- Declared licence: CC BY 4.0. Required attribution is to both the MSD ECCV 2024 paper (van Engelenburg et al., https://arxiv.org/abs/2407.10121) and Swiss Dwellings v3.0.0 (Standfest et al., Zenodo DOI 10.5281/zenodo.7788422).
- Prepared pack target: 200 train, 40 validation and 50 held-out reference plans. The builder exports unique image bytes, source plan IDs, room class/subtype counts, access graph summaries, geometry metadata, file hashes and a pack-manifest hash. Source building groups must not cross splits.
- The source provides structural plan masks, room polygons and door/passage/entrance graphs. It is principally medium-to-large multi-apartment building-complex data, not 200 detached residential construction drawings.
- The source coordinate system is not established as millimetres or square metres. The model is instructed not to invent units, plot dimensions or area values.
- The whole-building pack contains 200 train, 40 validation and 50 held-out floorplate references. It retains room labels, floor elevations, source room/access graph summaries, typology summaries, stair counts and 30 paired same-building storey groups plus 30 stair-containing floorplates. Those paired levels are not asserted to be the two floors of the same duplex dwelling.
- The separately built apartment-unit pack is mandatory: 200 train, 40 validation and 50 held-out individual apartment plans, rendered from source room, separator, door and window polygons. Each unit includes a PNG, SVG and lossless source-geometry JSON with SHA-256 hashes. The 200 training units must cover at least 30 observed typologies and 1-, 2- and 3-bedroom apartments. Source coordinates are retained as supplied; they are not relabelled as millimetres or square metres.
- Both packs are pinned to the same dataset revision, CC BY 4.0 attribution, validated hashes and building-group split isolation. The Kaggle package refuses to pass if the individual apartment-unit pack is missing or its counts/coverage do not match these requirements.
- The notebook appends the 200/40/50 whole-building interpretation records and the 200/40/50 individual-unit geometry interpretation records as separate supervision types. Both types are explicitly non-execution evidence and contribute zero to the 7,600 operation-learning quota.

These source assets are not considered ingested until the materialization workflow completes, verifies every asset and split, and creates the final hashed Kaggle input archive/manifest. A GitHub workflow upload is not itself a Kaggle dataset attachment.


## Auxiliary operator conversation and object semantics

The notebook appends a separate first-party conversational corpus after the base source-derived operation-learning SFT has been built and validated:

- Source: `operator_phase2/operator_dialogue_examples.v1.json`.
- Builder: `operator_phase2/build_operator_dialogue_dataset.py`.
- 37 authored source scenarios are expanded across AutoCAD, Revit, FreeCAD and BIMCraft: 148 host-specific dialogue records in total.
- The split is 84 training, 32 validation and 32 held-out dialogue examples (21 / 8 / 8 source scenarios respectively).
- The conversations teach staged design intake (including a watchtower and a ten-bedroom mansion), line/arc clarification, windows and their wall openings, doors/double doors and swing, room semantics and area budgeting, footprint reasoning, dog-leg stairs, columns versus stanchions, car/mechanical assemblies, MEP terminology, drawing ambiguity, recovery and save/reopen communication.
- The mansion site-intake dialogue starts from a 2,000 m² surveyed plot, asks for width/depth and road frontage, then uses supplied setbacks and a 35% coverage limit to distinguish the 1,320 m² setback envelope from the 700 m² maximum ground footprint. It keeps FAR and the permitted upper-floor area unresolved instead of inferring total GFA from a two-storey brief.
- The builder checks that every host has at least two dialogue examples in each of the seven operator curriculum stages. The notebook runs this builder before the trainer.
- These 148 records are explicitly marked `operator_dialogue_only`, with `native_execution_evidence=false`. They do **not** increase the 7,600 source-derived operation-learning count and do not replace the 105-case desktop practical exam or the live four-host acceptance report.

The dialogue material is a first-party authored supplement, not a claim that each example has been executed in AutoCAD, Revit, FreeCAD or BIMCraft. The notebook is allowed to start the training phase only after the licensed reference packs, 7,600 source-linked procedures, exact host allocations, visual assets, splits and warm-start adapter are verified. It never converts these into native trace receipts.

## Required held-out practical exam and final report

The independent application exam is in `operator_phase2/operator_practical_exam.v1.json`:

| Host | Practical cases |
|---|---:|
| AutoCAD | 24 |
| FreeCAD | 28 |
| Revit | 27 |
| BIMCraft | 26 |
| **Total** | **105** |

Each host's bank includes every test family in the training profile and all nine footprint-shape cases. It includes line/arc/selection, building design, room-area budgeting, elevations, sections, multi-storey stairs, MEP, mechanical work where relevant, error recovery and save-close-reopen. Cases are run inside the actual installed desktop application after training. Each case needs live tool schemas, native receipts, resulting object IDs, geometry/relationship checks and native-project round-trip evidence. Every host and the overall result must score at least 95/100 and all critical checks must pass. A single critical failure blocks release.

The separate **HouseBench PlanExam** suite contains 300 public residential taskbooks and is strictly held out for post-training floor-plan examination. Do not fine-tune on its taskbooks or reuse them for prompt tuning. Its floor-plan score supplements—but does not replace—the 105 native desktop tests.

The final report is governed by `schemas/nextai-posttraining-native-operator-report.v1.schema.json`. It must report actual optimizer steps, cumulative-step accounting, dataset counts and hashes, licence and leakage audits, per-host test counts and every PASS/FAIL/BLOCKED case with evidence links, HouseBench results, final adapter hash and measured package size. Training loss alone is not an acceptance report.

## Curated sources and current data reality

The updated `curated_source_register.v1.json` selects a small subset, not wholesale downloads: 200 distinct training-partition plan IDs from Modified Swiss Dwellings for spatial geometry/access-graph reasoning; selected CC0 architectural and MEP drawings; a few dimensioned mechanical drawing/STEP pairs after upstream licence review; and a very small optional architectural-intake subset. It also records what is excluded or held.

An audit of the public CAD-CUA source found one AutoCAD and one FreeCAD row, but both have zero recorded action events. They are therefore reference-only, not native operation demonstrations. The 300 HouseBench taskbooks are held out. Non-commercial sources such as OrlaMechCAD-Nano remain excluded from commercial training.

**The 22 December 2026 materialization workflow has built and hash-validated the 200 apartment-unit plans, architectural, mechanical, MEP, STEP/ASME/ISO and DraftForge drawing packs, and the 7,600 source-backed operation-learning records.** These are reference-derived learning assets, not successful native desktop operation receipts. A new exact-commit materialization is required for each changed source revision before Kaggle submission.

## Mandatory post-training native desktop acceptance gate

Actual host acceptance is a production-release gate after model training, not a prerequisite to materializing the learning corpus or starting Phase 2 GPU training. The post-training acceptance package must contain `native_host_acceptance.v1.json`, conforming to `native_host_acceptance.v1.schema.json`. All four real desktop hosts must pass their required acceptance families before NextAI is described as production-accepted.

For each application the post-training acceptance report must include its installed host/add-on versions, actual observed process ID and active document/units, a live-captured tool catalogue, exact input schemas and schema hashes, and passing native test runs. Every run must include the used tools and their schema hashes, a native execution receipt with resulting object/selection IDs and geometry PASS, a hash-verified saved native project, and successful save/close/reopen/post-reopen validation. The validator checks that every tool used existed in the live catalogue and that each required application-specific test family passed. Passing source-builder tests or CI preflight does not count as desktop acceptance.

Required host acceptance families are application-specific:

- **AutoCAD:** live tool discovery, parameterized line/arc/polyline, selection, dimensions/editing, architecture/multi-storey plan, electrical, plumbing, HVAC, mechanical 3D and DWG save/reopen.
- **FreeCAD:** live tool discovery, Sketcher geometry and constraints, PartDesign Pad/Pocket/Revolution/Fillet/Chamfer, mechanical drawing-to-solid, Arch floor plan, multi-storey roof/elevation, MEP and FCStd save/reopen.
- **Revit:** live tool discovery, levels/grids/walls/rooms, hosted doors/windows, architectural/structural columns, native 3D stairs, roof/elevation/section, HVAC, plumbing, electrical and RVT save/reopen.
- **BIMCraft:** live tool discovery, walls/rooms/doors/windows, distinct architectural/structural columns, multi-storey/stair/roof/views, electrical, plumbing, HVAC, detail line/arc/selection and .bimc save/reopen.

This gate is deliberately stricter than a CI build or a screenshot. A missing operation is not marked PASS; the adapter or live host must first expose and execute the real native operation. The acceptance report itself is not generated by the Kaggle notebook.

## Optimizer and checkpoint configuration

- Base model: `Qwen/Qwen3.5-0.8B`.
- Starting point: exact, independently verified 6,000-step LoRA adapter.
- Load adapter configuration and weights only. Do not restore Phase 1 optimizer, scheduler or RNG state.
- Phase 2 optimizer starts at global step 0 and performs exactly 10,000 additional steps.
- Effective batch size: 8 (micro-batch 1, gradient accumulation 8).
- Maximum sequence length: 4,096 tokens.
- Save checkpoint every 100 steps.
- CUDA GPU required; no CPU fallback.
- Held-out validation is used for evaluation only; test split is never used for gradient updates.
- The output receipt must prove 10,000 completed Phase 2 steps and 16,000 cumulative steps, and retain the final adapter, resumable checkpoint and validation results.

## Current submission gate

The Kaggle notebook is a fail-closed 10,000-step candidate-training entry point. It requires the verified 6,000-step adapter, the 7,600 host-allocated reference-derived operation procedures, the 200-plan and apartment-unit assets, mechanical/MEP drawing packs, source provenance and isolated train/validation/test splits. The operation procedures are not native execution traces; their count must never be reported as successful desktop actions. Actual installed-host execution and save/close/reopen acceptance remain mandatory for professional release.

**Kaggle submission status (22 December 2026):** the private 10,000-step data dataset reached `ready`, and the source-matched archive and CPU preflight notebook were pushed. The CPU preflight status lookup initially failed because the workflow queried the metadata ID instead of Kaggle's canonical kernel URL slug (`habeeblateef/nextai-10k-cpu-dataset-preflight`). The workflow now parses the canonical URL returned by Kaggle, waits for CPU/T4 completion, verifies receipts, then pushes the 10,000-step training kernel and records its actual URL. Do not claim GPU training started until the returned training-kernel URL and status receipt exist.
