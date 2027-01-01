# NextAI repository working rules

## Current controlling delivery priority — 2027-01-01

The user's current architectural direction supersedes older schedule language that treats Kaggle training or Windows standalone packaging as the immediate critical path.

The active implementation workstream is:
1. Architectural governance and source-bound, machine-readable rulebooks.
2. Building-type and occupancy taxonomy with specialist rule-pack interfaces.
3. A universal host-independent architectural building model for irregular geometry and large/complex projects.
4. Deterministic spatial planning, geometry/constraint solving and architectural quality evaluation.
5. Live project state, semantic object selection and safe conversational editing.
6. CAD/BIM interchange and native application integration after the host-independent architecture foundation is governed and validated.

Do not submit Kaggle training, spend GPU quota, expand model training or make Windows installer/packaging work the immediate task unless the user explicitly reopens that work. Preserve existing notebooks, model artefacts, Windows workspace and native connector work; do not delete or invalidate them. Existing datasets and trained models may be optional perception/reasoning components, not prerequisites for rulebook or solver implementation.

Architectural quality must not be reduced to residential rectangular room boxes. The target model must be extensible to irregular/curved geometry, non-orthogonal grids, multiple buildings, large sites, specialist occupancies, complex circulation and large architectural forms. Mandatory code and safety rules are jurisdiction/edition/source-bound and non-compensatory. Do not invent universal numeric limits.

Structural design is deferred until the architectural foundation is established. Preserve existing structural files and boundaries, but do not expand structural implementation in this architectural workstream.

A new architecture rulebook schema, registry, typology catalogue, core-invariant set and dedicated CI validation are being introduced. Treat their statuses accurately: registry entries and draft rules are not completed rulebooks, legal compliance, professional approval or native-host acceptance.

## Product scope

This repository contains the continuing Next3D / NextAI programme. Keep both delivery tracks active:

1. The Windows standalone NextAI engineering workspace and its native connectors.
2. The separate Phase 3 Kaggle multimodal planning-supervision training programme, preserving the verified Phase 2 adapter lineage and the exact 6,000-step Phase 3 planning-training target.
3. NextAI structural design and 4D construction, built into the NextAI workspace and MCP system. There is no separate structural-design product, app, model or top-level module. Do not create/train a second large structural foundation model: the user-selected external reasoning model returns a structured candidate; NextAI enforces input/output patterns, validates completeness/provenance and method-pack admission, publishes reviewable workspace-only structural geometry, and manages construction-linked 4D scheduling and visualization. Native structural member/rebar actions are prohibited in all four host applications for this release.

The target native applications for this NextAI operator work are **AutoCAD, Revit, FreeCAD and BIMCraft**. Do not substitute a separate CAD engine for the native host applications. The host application remains authoritative for the drawing/model it creates and stores.

The product goal has two execution boundaries. For architecture, model reasoning -> structured design/geometry intent -> validated host-specific action plan -> explicit local approval -> native AutoCAD/Revit/FreeCAD/BIMCraft execution -> read-back/visual inspection -> receipt, undo/edit and save/reopen verification. For structural design, the user-selected external reasoning model may return a structured candidate, but Next3D validates it and stores reviewable geometry only in the standalone workspace; no structural action enters a native-host queue. A text answer, simulated drawing, source-code implementation or green CI job is not proof of native application acceptance.

For a new building started from a blank project, NextAI may request a conceptual beam/column/slab layout from the user-selected external model and publish it through `nextai.publish_workspace_structural_concept` only after the user brief supplies a millimetre footprint, ordered level elevations, selected design-code basis, structural system, chosen provider/model and explicit data-sharing consent. The candidate must be bound to the exact project-brief SHA-256. Next3D must validate footprint containment, member geometry and explicit level relationships before drawing a wireframe preview in the standalone workspace. This is conceptual geometry only—not numerical analysis, code compliance, rebar design, approval or construction information. The verified method-pack gate remains separate and mandatory for calculation candidates.

## Mandatory starting procedure for every Codex task

1. Read this file and `docs/next-ai/CODEX_HANDOFF.md`.
2. Inspect the current Git branch, worktree status, PR #25 head, latest commits and exact-head Actions checks. The handoff is a checkpoint, not an assumption: refresh every live status from GitHub before relying on it.
3. Identify the narrowest meaningful implementation or failure to address. Inspect the implementation and the failing test/log before changing code.
4. Keep changes on the active PR branch unless the user explicitly directs otherwise. Do not merge PR #25, mark it ready for review, or submit Kaggle training merely because one workflow passes.

## Non-negotiable evidence boundaries

- Keep `planning_supervision` distinct from `native_execution_evidence`. A proposed/reviewed action plan is never a successful host execution receipt.
- Never invent geometry, host tool IDs, parameter names, UI selection, document identity, model elements, dimensions or source provenance. Discover/validate against the active host's live capability/schema where supported.
- Bind mutations to the active host version, document and session. Validate the exact live schema, require explicit local user approval, execute in a controlled sequence, and verify the native receipt/read-back before claiming success.
- Preserve undo/rollback and fail-closed behaviour. Larger action sequences must not bypass per-action validation, explicit approval or receipts.
- Do not weaken immutable manifest rules, source hashes, held-out split isolation, review attribution, image/schema integrity, or the exact training-step guard to make tests pass.
- A successful compiler/test/workflow is implementation evidence only. Installed application GUI acceptance, real native create/edit/undo/save/close/reopen receipts, and GPU training are separate evidence classes.
- Do not claim all four hosts are accepted until each has actual host-run evidence. Do not call the Phase 3 dataset complete or start/claim a Kaggle training run without a verified full manifest, attached dataset, passing Kaggle preflight and actual submission/training receipt.

## Engineering priorities

Keep the work directed toward:
- General design/geometry intent and host-specific compilation for curves, profiles, surfaces, solids, constraints, dimensions, transforms and feature operations.
- Visual feedback from actual native geometry and measurements, plus correction/retry cycles.
- Complete native 3D staircase implementation and coordinated multi-storey MEP in the host APIs, without relabelling schematic 2D output as connected 3D services.
- Real native selection and persistent geometry across all four applications.
- Complete, source-provenanced, independently reviewed Phase 3 architecture/MEP/mechanical reference groups and action plans.
- Immutable 2,400 / 298 / 298 planning corpus, independent verification, Kaggle publication/preflight and the Phase 2-lineage 6,000-step Phase 3 run.
- NextAI structural-design patterns for slab/beam/column/foundation/stair/retaining wall/connection, explicit top/bottom and directional reinforcement, source-bound geotechnical inputs, user-selected code editions, external-provider consent, a standalone source-bound structural geometry/model representation, verified method-pack admission and 4D scene generation from source-verified geometry. Do not add structural drawing/receipt routes to the four native hosts; those integrations remain architecture-only.

## Working safely with long Codex conversations

Conversation history is not project state. When a Codex thread becomes read-only, do not waste time trying to force another message into it and do not abandon its work. Start a **new Codex chat in the same repository, branch and intended worktree**, then read this file and the handoff document first. Keep the old thread as historical context only. A new chat does not reset shared usage limits; distinguish a disabled composer caused by a usage limit from a thread/context limitation.

At the end of each meaningful work session:
- Commit coherent changes to the active feature branch.
- Run the most relevant tests and inspect the exact-head CI results.
- Update `docs/next-ai/CODEX_HANDOFF.md` with the new head SHA, commits, test/run IDs, completed work and remaining blockers.
- State what was actually verified and what remains unverified. Never leave the next session to infer status from a long conversation.

## Required end-of-task report

Report: exact branch/head SHA; files/behaviour changed; commands/tests and results; exact CI run links/statuses; native application acceptance evidence or explicit absence; Kaggle corpus/preflight/submission/training state; remaining top blockers; and the updated handoff location.
