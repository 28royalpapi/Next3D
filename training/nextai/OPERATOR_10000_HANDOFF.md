# NextAI — 10,000-step native engineering operator training

**Authoritative handoff for the new Phase 2 training branch.** This document supersedes the former 9,000-step notebook and earlier 8,000-step Phase 2 proposals.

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

The dataset must teach architectural principles, not merely label rectangles. It covers proper room programmes, adjacency, privacy zoning, circulation, exterior bedroom windows, internal/external doors, double doors, wall thickness, openings, stairs, dimensions, room areas, gross/net budgets and leftover-space reasoning.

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

These are implementation gates, not reasons to fabricate examples. The 10,000-step notebook remains fail-closed until genuine per-host traces prove the required tools and geometry in the real desktop applications. The training run cannot, by itself, create missing adapter capabilities or replace native host acceptance.

## Training-data admission requirements

Phase 2 retains the established 7,600 distinct native operator-trace target, with host records distributed in the stated 35/35/15/15 proportions:

| Host | Distinct native training traces |
|---|---:|
| AutoCAD | 2,660 |
| Revit | 2,660 |
| FreeCAD | 1,140 |
| BIMCraft | 1,140 |
| **Total** | **7,600** |

The separate 10,000 figure is optimizer steps, not dataset records. The dataset must include independent train, validation and held-out test splits with no project-lineage or architectural-image leakage. Every positive operation trace requires an actual process/session observation, exact live tool schema, successful native action result, pre/post state chain, native saved project bytes, verified close/reopen and independent checks. The dataset processor is a validator/formatter; it does not create real native traces. Synthetic tool calls, invented success receipts and generated plan images cannot be relabelled as native evidence.

Every host must have training and held-out examples for line operations, arc operations, cursor-region selection, all nine footprint families, floor-area budgeting, front/rear/left/right elevations, sections, distinct ground/first floors and architecture-linked MEP. Existing host-specific mechanical and service tasks remain required.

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
- The notebook appends 200 plan-reading/interpretation examples to training, 40 to validation and 50 to the held-out plan-reading split. They are explicitly `architectural_reference_interpretation_only`, with `native_execution_evidence=false` and `native_trace_record=false`. They contribute zero to the 7,600 native-operation trace quota.
- Phase 2 dataset validation accepts the optional pack only after checking the pinned dataset ID/revision, licence, attribution, manifest integrity, image hashes and cross-split building lineage. It combines the pack's distinct image hashes with any architectural floor-plan sheets captured in the native trace corpus to meet the 200-plan reference requirement.

This pack builder is executable in the Kaggle notebook, but **the selected images are not considered ingested until the Kaggle preparation cell has actually completed and its manifest is produced**. The readiness profile remains false until that evidence exists.


## Auxiliary operator conversation and object semantics

The notebook now appends a separate first-party conversational corpus after the verified native trace SFT has been built:

- Source: `operator_phase2/operator_dialogue_examples.v1.json`.
- Builder: `operator_phase2/build_operator_dialogue_dataset.py`.
- 31 authored source scenarios are expanded across AutoCAD, Revit, FreeCAD and BIMCraft: 124 host-specific dialogue records in total.
- The split is 68 training, 28 validation and 28 held-out dialogue examples.
- The conversations teach staged design intake (including a watchtower example), line/arc clarification, windows and their wall openings, doors/double doors and swing, room semantics and area budgeting, footprint reasoning, dog-leg stairs, columns versus stanchions, car/mechanical assemblies, MEP terminology, drawing ambiguity, recovery and save/reopen communication.
- The builder checks that every host has at least two dialogue examples in each of the seven operator curriculum stages. The notebook runs this builder before the trainer.
- These 124 records are explicitly marked `operator_dialogue_only`, with `native_execution_evidence=false`. They do **not** increase the 7,600 verified native-operation trace count, and they do not replace the 105-case desktop practical exam or the live four-host acceptance report.

The dialogue material is a first-party authored supplement, not a claim that each example has been executed in AutoCAD, Revit, FreeCAD or BIMCraft. The notebook remains fail-closed until the separate actual 7,600-record native corpus and real desktop acceptance evidence are supplied.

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

**None of these candidate images/drawings has yet been ingested into the NextAI corpus in this review.** The register is a selection and rights plan, not proof that 200 plans or 7,600 native traces exist. Every chosen drawing still needs a new genuine operation trace captured in the target application.

## Mandatory pretraining desktop acceptance gate

In addition to the 7,600 trace validator, the native dataset root must contain `native_host_acceptance.v1.json`, conforming to `native_host_acceptance.v1.schema.json`. The dataset builder and trainer both fail closed unless all four real desktop hosts pass their required acceptance families.

For each application the acceptance report must include its installed host/add-on versions, actual observed process ID and active document/units, a live-captured tool catalogue, exact input schemas and schema hashes, and passing native test runs. Every run must include the used tools and their schema hashes, a native execution receipt with resulting object/selection IDs and geometry PASS, a hash-verified saved native project, and successful save/close/reopen/post-reopen validation. The validator checks that every tool used existed in the live catalogue and that each required application-specific test family passed.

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

The Kaggle notebook is a fail-closed training entry point. It requires the 6,000-step resume dataset and a separate native-trace dataset. It stops before model download/training if the required native traces, 200 distinct floor plans, all footprint shapes, licensing provenance, exact host quotas or save/reopen evidence are absent.

**No Kaggle GPU run is submitted by this branch update.** The stale 8,000-step run's latest recorded Kaggle status still showed version 5 as RUNNING; its most recent stop workflow received HTTP 403 for both cancellation calls. The required 7,600 genuine native traces and 200 licensed plan sheets have not been verified as attached training data. Do not launch the new kernel until the obsolete run is independently confirmed stopped and the dataset gate passes.
