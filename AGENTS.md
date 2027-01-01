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

The reasoning model is replaceable. It interprets user requests, reads drawings, asks focused questions, proposes structured design intent and explains trade-offs. Next3D supplies the architectural rules, deterministic geometry/spatial solvers, validators, project state, exact live native tools and approval/evidence controls. Do not train a foundation model to memorise CAD commands as a substitute for this system.

The only native host applications in the current scope are **AutoCAD, Revit, FreeCAD and BIMCraft**. The host application remains authoritative for its native document. Never substitute a guessed or generic host command for a live tool advertised by that host.

The architectural execution boundary is:
project brief and evidence -> applicable typology/rulebooks -> shared building model -> spatial/geometric planning -> deterministic validation -> approved candidate -> exact live host tool/schema -> explicit local approval -> native execution -> read-back/independent validation -> receipt, undo/edit and save/reopen evidence.

Structural design remains deferred in this workstream. Do not route structural member/reinforcement actions into the architecture-native host queues.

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

Work in this order unless the user explicitly changes priorities:

1. Complete architectural governance and the source-bound rulebook lifecycle; make the MCP runtime expose those resources independently of the model weights.
2. Build specialist building-type and occupancy rule-pack contracts, with explicit unresolved status where a specialist pack is incomplete.
3. Generalise the host-independent building model beyond rectangular residential floor plans: arbitrary polygons, curves, topology, non-orthogonal grids, coordinate frames, multiple buildings, levels, large sites and complex spatial relationships.
4. Implement deterministic geometry and spatial planning/optimisation with non-compensatory hard-rule gates and explainable quality metrics.
5. Bind model proposals to the same persistent project revision and support safe semantic selection, edits, constraint preservation, diffs, undo and verification.
6. Ensure the actual host-dispatcher tools are dynamically exposed to MCP from fresh connector heartbeats with exact schemas and hashes. The model must use only those exact tools.
7. Expand architecture-native capabilities only where a required architectural operation is missing; compile, run unit/contract tests, then capture real installed-host receipts separately.
8. Develop CAD/BIM export/interoperability after the shared model and architecture rules are stable. Verify each application/version and report semantic loss.
9. Complete blind architectural acceptance across typologies, jurisdictions, geometry families and the four native hosts.
10. Open structural design only after architectural acceptance is reviewed and deliberately closed.

Do not regress to rectangular room boxes as a universal layout model. Do not let a static tool reference override a connected host's live descriptor. Never infer a callable tool from a toolbar label or from a native application's general feature list. A code/source dispatcher may document intended capabilities, but only a connected host's current schema-hash-verified inventory authorises a call.

## Working safely with long Codex conversations

Conversation history is not project state. When a Codex thread becomes read-only, do not waste time trying to force another message into it and do not abandon its work. Start a **new Codex chat in the same repository, branch and intended worktree**, then read this file and the handoff document first. Keep the old thread as historical context only. A new chat does not reset shared usage limits; distinguish a disabled composer caused by a usage limit from a thread/context limitation.

At the end of each meaningful work session:
- Commit coherent changes to the active feature branch.
- Run the most relevant tests and inspect the exact-head CI results.
- Update `docs/next-ai/CODEX_HANDOFF.md` with the new head SHA, commits, test/run IDs, completed work and remaining blockers.
- State what was actually verified and what remains unverified. Never leave the next session to infer status from a long conversation.

## Required end-of-task report

Report: exact branch/head SHA; files/behaviour changed; commands/tests and results; exact CI run links/statuses; native application acceptance evidence or explicit absence; Kaggle corpus/preflight/submission/training state; remaining top blockers; and the updated handoff location.
