# NextAI Phase 2 — native CAD/BIM operator handoff

**Status: design and data-contract implementation in progress. No Phase 2 GPU run is approved or submitted.**

This file is the durable handoff for future chats and contributors. Read it before changing the NextAI training workflow.

- Repository: `28royalpapi/Next3D`
- Branch: `nextai-deep-training`
- Previous model phase: 6,000 optimizer steps (engineering knowledge and broad CAD/BIM familiarity)
- Intended next phase: 8,000 additional optimizer steps focused on operating native CAD/BIM applications
- User's cumulative target: 6,000 + 8,000 = 14,000 optimizer steps
- Current incorrect Kaggle kernel: `habeeblateef/nextai-qwen3-5-engineering-operator-8000-step`
- Kaggle kernel URL: https://www.kaggle.com/code/habeeblateef/nextai-qwen3-5-engineering-operator-8000-step

## Mandatory user outcome

NextAI is an engineering operator, not another engineering-topic tutor. The intended paired system must understand a brief, inspect the active host, produce the host's structured design intent, invoke the approved native connector, inspect the resulting native model, and report what was actually verified.

Every host must pass real, independently captured, model-driven native acceptance for:

1. Two-bedroom floorplans on different explicitly specified plot dimensions.
2. Ground-floor plan and a genuinely distinct first-floor plan, including independently specified floor plates and room arrangements.
3. Correct room schedules, circulation, stairs, doors and windows, and upper-floor modifications.
4. Native execution through AutoCAD, Revit, standalone FreeCAD and BIMCraft.
5. Native save, close, reopen and independent verification of the resulting project.

The release gate is not satisfied by a model description, a plan image, a generated JSON proposal, an authored scenario, a command schema, a CLI fixture, loss reduction or reaching 8,000 optimizer steps.

MEP is in scope for the operator phase. Electrical, mechanical and plumbing must be treated as distinct services, with each host's real available native commands discovered at runtime. The current schematic MEP engine is not code-compliant engineering design and must not be described as such. MEP trace evidence must show real native objects/routes, connections, risers and floor/sheet coverage where relevant, as well as save/reopen.

## Agreed operator-data split and unresolved balance

The user specified this approximate allocation:

| Host / allocation | Native operator records |
|---|---:|
| AutoCAD | 3,200 |
| Revit | 3,200 |
| FreeCAD | 600 |
| BIMCraft | 600 |
| **Subtotal specified** | **7,600** |
| Remaining to the 8,000 target | **400** |

The 400 records have **not** been confirmed by the user. The current processor reserves this remainder for cross-host MEP coordination and records its target as 400, but this is a proposal, not a previously agreed user instruction. Do not change it silently. The user must confirm or replace this allocation before the dataset is frozen.

All these are unique native-execution trace records, not merely generated prompts or repeated optimizer presentations. Training, validation and test project lineages must be separate. Test examples must never be used for training.

## Critical distinction: model contract versus native host operations

The live main designer UI is `adapters/dotnet-workspace/NextAI.DotNetWorkspace/NextAIDesignerControl.cs`.

Its `SystemPrompt` requires exactly:

- `message`
- `brief_updates`
- `floor_plan`
- `building_spec`

For one storey, `floor_plan` is populated and `building_spec` is null. For multiple storeys, `building_spec` contains one independently defined level and separate floor plan for every confirmed storey; `floor_plan` is null.

The model's job in this UI is to interview the user, preserve confirmed design constraints and prepare a validated proposal. The native host connector performs object creation only after the user approves. It is incorrect to train this UI model to emit an arbitrary `steps` array as its normal answer: the existing UI does not consume that shape.

A separate generic local broker exists at `adapters/universal-host/broker.py` and accepts a host-neutral action-plan schema 2.0.0 after live host/capability validation. The broker is not evidence that MEP has already been integrated into the main Designer Control workflow. Any future MEP action-plan samples must be marked as a distinct runtime contract and must pass actual end-to-end integration tests before being used as proof of an operational four-host MEP agent.

## Host maturity review — do not overclaim

This is a source-level review, not a declaration of release readiness:

- **AutoCAD:** native 2D DWG single-storey and multi-storey plan generation code exists. The multi-storey path produces separate editable 2D floor-plan drawings and a 2D stair representation; its receipt explicitly says save/reopen has not been performed. The existing native acceptance command is a fixed fixture, not the required varied-plot, model-driven four-host acceptance.
- **Revit:** multi-storey levels, walls, Rooms and per-storey plan views exist. The acceptance command exercises a two-storey native project and save/reopen, including hosted doors/windows. Current stair evidence is 2D plan detail, not proof of a fully native 3D Revit Stair with its slab opening. The required varied-plot model-driven acceptance remains outstanding.
- **FreeCAD:** stronger native multi-storey source and a Windows FreeCAD acceptance macro exist, including separate floor plates, stairs, openings and save/reopen. This still needs to be exercised as a model-driven task across different unseen plots with retained evidence.
- **BIMCraft:** current native CLI acceptance is materially narrower (wall/floor fixture). It does not prove two-bedroom, distinct multi-storey plans, stair/door/window operations or MEP. Existing synthetic fixture records are not allowed into Phase 2 operator training.

Relevant code: `adapters/autocad/NextAI.AutoCAD/FloorPlanBuilder.cs`, `adapters/revit/NextAI.Revit/FloorPlanBuilder.cs`, `scripts/accept_nextai_freecad_multistorey.FCMacro`, `.github/workflows/nextai-freecad-multistorey-acceptance.yml`, `.github/workflows/nextai-bimcraft-cli-acceptance.yml`, and `adapters/universal-host/host_handoff.py`.

The current shared multi-storey handoff function explicitly limits the standalone multi-storey queue path to FreeCAD. AutoCAD and Revit have separate in-process multi-storey code; their end-to-end model-driven routes still require acceptance. MEP multi-storey handoff is currently FreeCAD-only.

## Phase 2 dataset processor — what exists and what does not

New implementation:

- `training/nextai/operator_phase2/phase2_dataset.py`
- `training/nextai/operator_phase2/native-operator-trace-v1.schema.json`
- `tests/nextai/test_operator_phase2_dataset.py`
- `.github/workflows/nextai-operator-phase2-preflight.yml`

The processor is fail-closed. It expects actual native trace records with:
- active host and application version, actual process/session identity;
- exact tool catalogue and versioned argument schemas discovered from that running host;
- real executed actions, typed arguments, transaction IDs and native result IDs;
- linked pre/post document-state hashes;
- saved native project bytes and capture receipt with SHA-256;
- verified close and reopen, reopened-state hash matching the saved after-state;
- PASS evidence for native recompute and save-close-reopen, plus family-specific geometry/object checks;
- source terms, license/permission, user-consent where appropriate, and privacy evidence.

The processor rejects generated plans, synthetic examples and knowledge lessons as operator execution records. It keeps detailed execution receipts in an evidence sidecar, while preparing the exact input/output contract the deployed model UI consumes. It reads the system prompt from the real C# source instead of maintaining a divergent paraphrase.

**No 8,000 real native operator records have been collected or validated yet.** The processor is a validator/formatter, not a trace collector. The host-side recorder/export path still needs to be implemented and connected to genuine AutoCAD, Revit, FreeCAD and BIMCraft sessions. The current records in the old curriculum cannot be relabelled as native operator records.

## Training implementation that remains before any GPU push

The existing `training/nextai/train_nextai.py` resumes a Trainer checkpoint only when the same data and curriculum fingerprints match. That is not an appropriate way to replace the incorrect old curriculum with a new operator dataset.

The required Phase 2 initialization is:

1. Load the phase-one 6,000-step adapter weights as the model initialization.
2. Use the new native-operator-only 8,000-record training split.
3. Create a fresh optimizer and scheduler; do not restore phase-one optimizer state.
4. Keep every Phase 2 record explicitly in an operator-only curriculum stage. Do not insert the 337,195-row engineering knowledge corpus or its foundations schedule into Phase 2.
5. Keep independent validation and held-out native test sets. The trainer's final artifact must include trace manifest, dataset fingerprints, new phase optimizer count, phase-one lineage, training logs and post-training evaluation.
6. Evaluate before export. Do not claim model capability based only on training loss or completed steps.

The 8,000 records at effective batch size 8 would be about 64,000 record presentations in 8,000 optimizer steps; optimizer steps are not unique native tasks or proof of performance.

## Kaggle run stop — current known status

The incorrect training run was not stopped by the automation attempt:

- Stop workflow: https://github.com/28royalpapi/Next3D/actions/runs/50626208871
- It completed with failure: the authenticated Kaggle cancellation SDK request returned 403 Forbidden for the two guessed version values. The status audit still reported the target kernel and versions 4 and 5 as RUNNING at 2026-12-20 12:38:59 UTC (13:38:59 WAT).
- Earlier raw HTTP cancellation attempts returned 404.
- The GitHub/Kaggle actions available to this session can query status, but the authenticated cancellation route was not authorised. No claim that the session has stopped is allowed until a fresh status query verifies it.
- Manual stop: in Kaggle, open the target notebook's Active Events panel or its running version and use its Cancel control. Do not delete the notebook.
- No new Phase 2 Kaggle kernel push or GPU training submission has been made by this Phase 2 implementation.

A fresh status check is required before any statement about whether the old session is still using GPU time.

## Hard no-submit gate

Do not submit Phase 2 to Kaggle until all of these are true:

- [ ] The incorrect old Kaggle training session is confirmed stopped.
- [ ] User confirms the 400-record allocation (or replaces it).
- [ ] Native capture/receipt code is installed and produces records from live applications.
- [ ] Every requested quota is met with unique, licensed, real native action traces.
- [ ] Every host has held-out model-driven two-bedroom/variable-plot, distinct floors, stair/door/window, and save-close-reopen acceptance evidence.
- [ ] Revit and AutoCAD acceptance verifies the same real tasks, not fixed fixtures. BIMCraft expands beyond wall/floor tests.
- [ ] Four-host MEP actions and held-out tests verify live native routes/connections and cross-level continuity; any uncalculated drawing is labelled schematic.
- [ ] The Phase 2 adapter warm-start loads phase-one adapter weights while starting a fresh optimizer/scheduler, tested without restoring old Trainer state.
- [ ] CPU preflight and all dataset/unit tests pass.
- [ ] Post-training evaluation, package size checks and Windows host tests are required in the completion receipt.

**Current decision: NO KAGGLE SUBMISSION.** A new notebook is not to be pushed merely because the data processor exists or the CI tests pass. The data and host acceptance evidence must exist first.
