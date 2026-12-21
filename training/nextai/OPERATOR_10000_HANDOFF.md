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
