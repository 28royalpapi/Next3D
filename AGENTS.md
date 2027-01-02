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

This repository contains the continuing Next3D / NextAI programme.

1. **Current active workstream — architecture-first:** model-independent architectural governance, source-bound rulebooks, building-type/occupancy packs, a universal host-independent architectural building model, spatial/geometric planning and optimisation, and safe live design editing.
2. **Preserved product infrastructure:** the Windows standalone workspace and the AutoCAD, Revit, FreeCAD and BIMCraft connectors remain important product assets. They are not the immediate packaging/release priority; improve them only when required by the architectural operator workflow and verify actual host behaviour.
3. **Preserved model and data assets:** keep existing model weights, Phase 2 adapters, perception models, datasets, training notebooks and Kaggle artefacts. Do not delete them. Do not submit new Kaggle training, spend GPU quota, or make model training a prerequisite for architectural rulebook/solver work unless the user explicitly reopens that decision.
4. **Deferred structural work:** preserve structural schemas, contracts and prior research, but do not expand structural design implementation until the architectural foundation has passed its agreed acceptance review. Architecture and structural calculation/approval remain separate responsibilities.

The reasoning model is replaceable. It interprets user briefs, reads source drawings/images, asks focused questions, proposes structured design intent and explains trade-offs. Next3D supplies the authoritative architectural rules, room/component profiles, deterministic geometry and spatial solvers, validators, canonical project state, internal rendering pipeline, revision history and export controls. Model weights are not the source of architectural rules or exact geometry.

**Next3D itself is the architectural construction workspace.** The canonical building model, semantic rooms/spaces, walls, wall assemblies, doors, windows, stairs, floors, roofs, facades, grids, elevations, sections and 3D geometry must be constructed and stored inside Next3D. AutoCAD, Revit, FreeCAD and BIMCraft are not destinations for drawing commands during architecture authoring. Their registered object/component catalogues and modelling concepts are reference knowledge for defining Next3D's own objects and later CAD/BIM export mappings. Keep the existing connectors and registered-tool inventories; do not use them to construct the canonical architectural model.

The controlling architectural workflow is:
brief and evidence -> typology/jurisdiction/rulebooks -> room and component profiles -> persistent semantic building model -> deterministic spatial/geometric synthesis -> hard-rule and quality validation -> versioned Next3D workspace project -> internal 2D/3D rendering, plans, sections, elevations and schedules -> conversational revision/diff/undo -> optional, separately verified CAD/BIM export.

No external CAD/BIM application, native host heartbeat, native tool schema or Kaggle training run is required to construct, edit, validate or render the Next3D architectural workspace. External CAD/BIM software is a later export/interoperability concern. Do not route architectural authoring through legacy host-specific request_building_model, request_floor_plan or native-action tools.

Structural design remains deferred until the architectural workspace is accepted. Do not add structural calculations, reinforcement or structural objects to this architectural scene before the architectural phase is deliberately closed.

## Mandatory starting procedure for every Codex task

1. Read this file and `docs/next-ai/CODEX_HANDOFF.md`.
2. Inspect the current Git branch, worktree status, PR #25 head, latest commits and exact-head Actions checks. The handoff is a checkpoint, not an assumption: refresh every live status from GitHub before relying on it.
3. Identify the narrowest meaningful implementation or failure to address. Inspect the implementation and the failing test/log before changing code.
4. Keep changes on the active PR branch unless the user explicitly directs otherwise. Do not merge PR #25, mark it ready for review, or submit Kaggle training merely because one workflow passes.

## Non-negotiable evidence boundaries

- Keep profile/programme approval, Next3D workspace publication, internal rendering, export and export round-trip acceptance as separate evidence classes. A workspace publish is not proof that the renderer is complete or that an export has passed.
- Never invent geometry, profile IDs, parameter values, project dimensions, rule sources, object identities or provenance. The Next3D schema, geometry engine and rulebooks define architectural construction; host tool inventories are not construction permissions.
- Bind edits to the current Next3D project revision, stable semantic object IDs and explicit before/after state. Validate constraints, require applicable user approval, apply revision-safe edits and verify the saved project state and diff before claiming success.
- Preserve undo/rollback and fail-closed behaviour. Larger action sequences must not bypass per-action validation, explicit approval or receipts.
- Do not weaken immutable manifest rules, source hashes, held-out split isolation, review attribution, image/schema integrity, or the exact training-step guard to make tests pass.
- A successful compiler/test/workflow is implementation evidence only. Next3D workspace publication, actual 2D/3D rendering, edit/undo/read-back, and CAD/BIM export round-trip are separate acceptance classes. Installed external application tests apply only to export interoperability.
- Do not claim internal rendering or export acceptance from a semantic scene index alone. Kaggle/model training is not part of the current architecture implementation path and must remain unused unless the user explicitly reopens it.

## Engineering priorities

Work in this order unless the user explicitly changes priorities:

1. Complete architectural governance and source-bound rulebooks, with clear hard/soft rule classes, jurisdiction/edition provenance and independent review.
2. Complete the building-type, occupancy, room/space and component profile libraries. Explicit user/project values override every draft profile suggestion; no profile default becomes a statutory limit.
3. Generalise the universal building model beyond rectangular residential rooms: polygons, holes, curves, topology, non-orthogonal grids, coordinate frames, multiple buildings, levels, large sites and complex spatial relationships.
4. Implement deterministic Next3D internal geometry and spatial planning/optimisation. The model proposes; Next3D constructs. Support meaningful wall thickness/assemblies, hosted openings, stair flights/landings/voids, floors, roofs, facades and component relationships.
5. Implement the canonical Next3D workspace scene, internal 2D/3D renderer, drawing views, schedules and dimensions. A semantic scene index alone is not renderer acceptance.
6. Implement persistent project revisions, semantic object selection, safe conversational edits, preserved constraints, diffs, undo and read-back verification.
7. Complete architectural safety and quality gates: jurisdiction-bound fire/life-safety and accessibility, environmental performance, circulation, daylight, ventilation, acoustics and specialist occupancy rules.
8. Add verified CAD/BIM export/import profiles only after the internal project model and renderer are stable. External products must not be used as the construction workspace; export mapping and round-trip losses must be explicit.
9. Complete blind architectural acceptance across typologies, jurisdictions, room/component profiles, geometry families, complex forms, revisions, internal views and exported deliverables.
10. Open structural design only after architectural workspace acceptance is reviewed and deliberately closed.

Do not regress to rectangular room boxes as a universal model. Do not ask the LLM to invent exact geometry, dimensions, building-code values, wall construction or professional approvals. The deterministic Next3D model, rulebooks and geometry solver are authoritative. Preserve unknowns and fail closed when necessary information is absent.

## Working safely with long Codex conversations

Conversation history is not project state. When a Codex thread becomes read-only, do not waste time trying to force another message into it and do not abandon its work. Start a **new Codex chat in the same repository, branch and intended worktree**, then read this file and the handoff document first. Keep the old thread as historical context only. A new chat does not reset shared usage limits; distinguish a disabled composer caused by a usage limit from a thread/context limitation.

At the end of each meaningful work session:
- Commit coherent changes to the active feature branch.
- Run the most relevant tests and inspect the exact-head CI results.
- Update `docs/next-ai/CODEX_HANDOFF.md` with the new head SHA, commits, test/run IDs, completed work and remaining blockers.
- State what was actually verified and what remains unverified. Never leave the next session to infer status from a long conversation.

## Required end-of-task report

Report: exact branch/head SHA; files/behaviour changed; commands/tests and results; exact CI run links/statuses; native application acceptance evidence or explicit absence; Kaggle corpus/preflight/submission/training state; remaining top blockers; and the updated handoff location.
