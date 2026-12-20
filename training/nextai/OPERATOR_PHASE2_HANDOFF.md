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

## Visual learning: drawing image → interpretation → native plan

Visual understanding is a core part of Phase 2, not an optional image attachment. A useful record must pair the drawing image itself with its meaning and with the native result that was produced from it.

For an architectural example, the model input includes:
- one or more original, readable plan sheets (not a web link alone);
- the drawing title, scale, sheet ID, host/version and level ID;
- the user's request and confirmed brief (plot dimensions, bedroom count, bathroom count, en-suite requirements, building type, storey count, stair preference, and any constraints);
- the current native workspace state and available host capabilities.

The supervision target must reflect the actual Designer Control response contract: a structured `floor_plan` for one level or a `building_spec` with a separate `floor_plan` for each level. The detailed native execution trace remains linked as evidence: actual tool calls, native object IDs/results, measured dimensions, saved project, close/reopen and independent checks. The raster image is never treated as the deliverable.

### What the image-reading examples must teach

The model must learn to read the actual content and drafting conventions in the drawing:
- room labels and abbreviations, including bedroom, master bedroom, en-suite, shared bathroom, WC, kitchen, living, dining, store, laundry, balcony, lobby and service spaces;
- dimensions and units, overall plot/building dimensions, internal room dimensions, wall thicknesses, opening sizes, level datums, scale and grid references;
- walls versus partitions, door leaves and swing arcs, window symbols, ventilators, stairs, UP/DN arrows, landings, shafts, voids, section/elevation callouts, north arrows, hatches, line weights and legends;
- relationships: which bathroom belongs to which bedroom, which spaces are shared, room adjacency and circulation, and how the stair connects the level plans.

The user's brief must decide ambiguous items. For example, an image may show two bedrooms and two bathrooms, but the assistant must determine from the brief or ask whether both bathrooms are en-suite or one is shared. It must not assume a bathroom serves a bedroom merely because it is nearby.

### Separate floors are separate visual targets

For a multi-storey example, the dataset must contain distinct source images for each available level, with explicit `level_id` values such as `ground` and `first`. A two-floor training target must preserve different room arrangements, floor-plate extents, openings, and stair transitions where the design calls for them. Identical ground/first images or identical floor plans cannot be counted as evidence of multi-storey understanding.

Generalisation tests must vary plot dimensions, footprints, room counts and room relationships. The model must not simply memorise one two-bedroom plan. The same reasoning is expected to scale to 3-, 4-, 5- and 10-bedroom homes, duplexes, apartment blocks, mansions and other building types. Stair training must include dog-leg, half-turn/U-shaped and spiral configurations, with feasibility and geometry checked by the native host workflow rather than by a label alone.

### MEP drawings are separate visual disciplines

The image corpus and task labels must distinguish:
- **Electrical:** lighting points, switches, socket outlets, circuits, distribution boards, cable routes, circuit IDs, power layouts, lighting layouts, symbols and legends.
- **Mechanical:** HVAC plant/equipment, supply and return air, ducts, branches, diffusers, grilles, exhaust, equipment schedules and mechanical routes.
- **Plumbing:** cold/hot water supply, fixtures, sanitary drainage, soil/waste/vent, rainwater, pipe sizes, gradients, inspection access and vertical risers.

Each MEP training example identifies exactly one service discipline and includes its corresponding plan image plus its architectural/coordination background. A multi-storey MEP example must link the relevant floor sheets and show vertical riser continuity, route connectivity, service zones and the actual native host objects. One generic MEP label must never stand in for all three disciplines.

### Image provenance and train-time behaviour

The processor requires each image to be a local, hash-verified raster file with a unique sheet ID, explicit title/scale/level, source license, terms review and permission evidence. User-owned images require explicit consent. Public images are not automatically training-licensed merely because they are online; only images whose terms permit the intended training use may enter the dataset. A URL or image search result is not an image asset and does not count as a training record.

The SFT builder inserts real image placeholders into the model's user message and places the corresponding image paths in the `images` field, which the vision collator resolves to pixels. The visual sheet manifest gives the model the sheet/level/discipline metadata. The CPU tests must verify that the actual raster bytes are present, distinct, readable and correctly ordered.

**Important status:** visual-input validation and multimodal SFT wiring are implemented. The CPU preflight passed all 13 Phase 2 processor tests, including checks for raster bytes, hashes, image size, source permissions, separate ground/first images and the multimodal user-message format. No approved/licensed 8,000-record source images or native trace records have been collected; passing tests do not mean the training corpus exists.

## Phase 2 dataset processor — what exists and what does not

New implementation:

- `training/nextai/operator_phase2/phase2_dataset.py`
- `training/nextai/operator_phase2/native-operator-trace-v1.schema.json`
- `tests/nextai/test_operator_phase2_dataset.py`
- `.github/workflows/nextai-operator-phase2-preflight.yml`
- `training/nextai/OPERATOR_PHASE2_HANDOFF.md` (this durable handoff)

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

### Trainer warm-start code added (not yet GPU-smoke-tested)

`training/nextai/train_nextai.py` now exposes:
- `--initial-adapter`: initializes Phase 2 from the saved Phase 1 adapter directory instead of restoring a Trainer checkpoint (the old Trainer optimizer/scheduler state is not loaded).
- `--confirm-cross-host-mep-allocation`: required because the proposed 400 records are not user-approved.
- Exactly 8,000 Phase 2 optimizer steps and at least 4,096 sequence tokens are required in this mode.
- Dataset manifest must be PASS for the exact four-host + proposed cross-host quota; adapter config and weights hashes are recorded; loaded model must expose trainable LoRA parameters.

The CPU preflight verified compilation and CLI options only. It has **not** loaded the actual 6,000-step adapter on a GPU, so adapter compatibility and fresh optimizer behaviour still need a controlled smoke test after native records exist. Do not treat the code path as hardware-validated.

## Kaggle run stop — current known status

The incorrect training run was not stopped by the automation attempt:

- Failed initial stop workflow: https://github.com/28royalpapi/Next3D/actions/runs/50626208871 (raw endpoint returned 404).
- Later official Kaggle SDK cancellation attempt: GitHub run https://github.com/28royalpapi/Next3D/actions/runs/50626003051 (SDK call returned 403 Forbidden for attempted version IDs).
- **Latest verified live status:** read-only audit workflow https://github.com/28royalpapi/Next3D/actions/runs/50630040159 succeeded. At 2026-12-20 13:16:27 UTC (14:16:27 WAT), the unversioned kernel reported `KernelWorkerStatus.RUNNING`; version 4 and version 5 also reported RUNNING.
- At that same audit Kaggle quota showed 6.85h used and 23.15h remaining (30h total; refresh 2026-12-26T00:00:00Z).
- The version 4 and version 5 log commands returned empty output; no optimizer step or loss progress is confirmed.
- **The Kaggle notebook itself has NOT been stopped.** The current GitHub/Kaggle authenticated API route returns 403 for the cancellation request. Do not claim the GPU run is stopped.
- Manual stop still required: open the target Kaggle notebook's Active Events panel or its running version and use the Cancel control. Do not delete the notebook. Afterward re-run the read-only audit and confirm the CLI reports no RUNNING/QUEUED state.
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


## Visual intake and drawing-to-native workflow audit

The live `NextAIDesignerControl.cs` system prompt has been source-reviewed. It already asks for building type/form, storey intent/count, per-dwelling bedrooms/master bedrooms/bathrooms/en-suite bathrooms/separate WCs, scaled versus schematic dimensions, stair configuration/location/width, vertical dimensions and independent floor plates, upper-floor strategy, and separately requested architectural/electrical/mechanical/plumbing services. It also prohibits claims of native MEP or multi-storey success without a host validation receipt.

That interview prompt is the brief-gathering layer. Phase 2 visual training adds the drawing-reading layer: image sheet(s) + title/scale/level/discipline metadata + the confirmed user brief become multimodal input. The model produces the deployed structured floor-plan/building proposal; the native host adapter executes it after approval; an independently captured trace validates and records the native objects and saved project.

Each two-storey record must include separate ground and first-floor raster inputs with different hashes and explicit level IDs. MEP records have one service discipline per record (electrical, mechanical or plumbing), the matching discipline drawing image, and architectural/coordination context. The validator checks each of the three disciplines on every host for training, validation and held-out test. A plan image or web link without its licensed local raster asset and linked native result is not an accepted operator training record.

## Latest repository evidence (2026-12-20)

### Completed and verified

- Phase 2 contract/preflight run **50630009277**: success after multimodal image validation was added. JSON schema valid; Python compilation passed; all 13 Phase 2 processor tests passed; the dataset CLI and fresh-adapter trainer CLI checks passed. The tests verify actual PNG image bytes, unique floor-sheet images, distinct level IDs, image/license hashes and image-plus-text multimodal message composition. Log: https://github.com/28royalpapi/Next3D/actions/runs/50630009277
- Phase 2 preflight run **50628253709**: success after MEP split-coverage and project-lineage metadata updates. https://github.com/28royalpapi/Next3D/actions/runs/50628253709
- Old accidental 1,000-to-3,000-step GitHub workflow **50627874644** was cancelled. Its actual Kaggle submission step was skipped. Cancellation workflow **50627995428** succeeded.
- The old continuation workflow file is disabled at job level (`if: false`); workflow run **50628037661** was skipped.
- Additional unintended legacy Windows packaging, 6k export, and broad-corpus workflow runs were cancelled or failed before publication: cancellation workflow **50628420716** succeeded; Windows package **50628340827** and compact export **50628340769** were cancelled before their upload/download stages; broad corpus build **50628276366** failed before publishing.
- No Phase 2 dataset was uploaded to Kaggle, and no new Phase 2 Kaggle kernel was pushed.
- A Python schema literal bug in `adapters/nextcad-ai/NextAI/next_ai/tool_registry.py` was corrected (JSON `false/true` changed to Python `False/True`) in commit `582ae3e9306d815ec51b40b4617f8999dabf1ff9`. A full project re-run is still required to confirm all downstream tests.

### Still not completed

1. The live Kaggle notebook remains RUNNING, see the exact audit above. The session must be manually cancelled in Kaggle.
2. The Phase 2 processor does not collect native actions. Host-side live recorders/exporters and evidence receipts still need implementation for all four applications.
3. No native operator dataset currently satisfies the 3,200 / 3,200 / 600 / 600 allocation. The 400 MEP balance remains proposed only.
4. AutoCAD/Revit/FreeCAD/BIMCraft model-driven varied-plot tests, distinct floor-plan tests, upper-floor updates, stairs/openings and save-close-reopen evidence remain incomplete.
5. MEP native execution and integration into the main Designer Control path remain incomplete.
6. The Phase 1 adapter warm-start path has not yet been tested on a GPU.
7. Do not invoke any Kaggle push or dataset-publish action while any of these gates remain open.

### Immediate next engineering tasks

1. Implement per-host live trace recorder/exporter that captures the actual Designer Control input/output, discovered tool schemas, approved native actions, native result/object IDs, app/version/session/process identity, pre/post state snapshots, saved-file hashes, and close/reopen verification.
2. Wire the recorder into AutoCAD, Revit, FreeCAD and BIMCraft at the native connector boundary; never synthesize a successful trace from an intended plan.
3. Expand native design acceptance to run the same user prompts with at least two different explicit plots on each host, then genuinely distinct ground and first floor proposals with room changes, stair/door/window objects, native save, close, reopen and independent state checks.
4. Build distinct MEP acceptance in all four hosts; record electrical, mechanical and plumbing actions as separate service domains and verify cross-level routes/connections. Keep schematic output clearly labelled until engineering sizing/code checks exist.
5. Only then generate the train/validation/test datasets, run the fail-closed 8,000 allocation validator, smoke-test warm-start using Phase 1 adapter weights with a fresh optimizer, and request the user's approval for the 400-record remainder.
