# NextAI Phase 2 — native CAD/BIM operator handoff

> Superseded for the current training target by [OPERATOR_10000_HANDOFF.md](OPERATOR_10000_HANDOFF.md). This older document records the historical 8,000-step proposal and must not be used to configure the new Kaggle run.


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



## Latest clarification and engineering changes (2026-12-20, 15:15 UTC)

### User's full operator requirement — authoritative

Phase 2 is **not another engineering-knowledge course**. Phase 1's 6,000 optimizer steps already established the initial engineering knowledge baseline. The next phase must teach NextAI to perform the complete visual-drawing-to-native-application workflow:

1. Receive an actual drawing image or an image/snapshot of the active workspace. Do not treat a URL, web description, or visual imitation as completion.
2. Read the sheet: title block, scale, units, views, dimensions, room labels, symbols, legends, line types, annotations, callouts, terminology, component relationships and revisions. Preserve source-sheet references and distinguish visible facts from uncertain or missing information.
3. Understand the user's purpose and the requested change. Ask a concise question when a critical input is missing; do not fabricate dimensions, tolerances, standards, loads, ratings, equipment capacities or tool arguments.
4. Inspect the active native application, identify its actual version/document and discover the exact tools and argument schemas available in that live session.
5. Plan and execute ordered native operations through the correct host, after user approval for changes. Inspect the resulting native geometry/BIM objects and correct failed operations.
6. Save, close and reopen the actual project. Verify native state and saved-file identity after reopening. Only the measured receipt counts as success.

The scope includes:
- Architecture: residential floorplans on different plot dimensions; room names and room/en-suite relationships; doors, windows and circulation; independent ground and first-floor designs; levels, stairs and upper-floor changes; duplexes, apartments, mansions and other building forms.
- Mechanical engineering: common student and practitioner drawings, including orthographic and isometric views, sectional/detail views, dimensions, centre/hidden lines, symbols and terminology; parts such as shafts, holes/bores, threads, gears, bearings, fasteners and brackets; fits/tolerances, surface finish, weld notation, assembly relationships, parts lists and balloons where shown. The required result is a native CAD drawing/model, not a prose explanation.
- Electrical drawings: lighting, switching, socket/power, distribution panels, circuit IDs, symbols, routes and schedules.
- Plumbing drawings: fixtures, cold/hot water, soil/waste/vent, drainage, pipes/fittings, slopes and risers.
- Mechanical building services/HVAC: plant, supply/return/exhaust, ducts and terminals.
- Cross-discipline coordination: shared rooms, levels, shafts, ceilings/service zones and routes, with uncalculated work labelled schematic until engineering basis/checks exist.

The primary hosts remain AutoCAD, Revit, FreeCAD and BIMCraft. AutoCAD is especially important for general 2D mechanical, electrical and plumbing drafting; Revit and BIMCraft for building/BIM tasks where their live tools support them; FreeCAD for parametric mechanical and architectural work. Do not claim any host capability based solely on a static profile or training label.

### Allocation — do not silently resolve the 400

The agreed approximate host allocations remain AutoCAD 3,200, Revit 3,200, FreeCAD 600 and BIMCraft 600 = 7,600 records. The 400-record remainder is not user-confirmed. **The current dataset processor defaults to exactly the 7,600 host records.** It rejects any `cross_host_mep` record unless the explicit `--confirm-cross-host-mep-allocation` CLI flag is supplied. Do not supply that flag unless the user expressly approves this additional 400-record MEP bucket or gives another allocation. Never fabricate the missing 400 examples.

### Code changes made in this conversation

- `training/nextai/operator_phase2/phase2_dataset.py` now recognises separate `mechanical_design`, `electrical_design` and `plumbing_design` domains; defines host-specific training/test family coverage; requires matching engineering drawing imagery; distinguishes the architectural Designer Control response from the general native action-plan v2 contract; and checks that action-plan training inputs exactly match the captured live host tool catalogue. The action-plan target includes a structured `drawing_interpretation` with source-sheet IDs, symbols, terminology, dimensions, relationships and uncertainties, and every operation is bound to a discovered tool/schema and explicit approval policy.
- The action-plan system instruction now covers mechanical drawing views/dimensions/tolerances/fits/threads/welds/assemblies, electrical symbols/routes, plumbing networks, HVAC and architectural plans.
- `training/nextai/operator_phase2/native-operator-trace-v1.schema.json` accepts the new engineering drawing domains and optional discipline/drawing-type/standard metadata.
- `tests/nextai/test_operator_phase2_dataset.py` now covers image-grounded mechanical action plans, cited source sheets, required symbol/terminology interpretation and rejection of mechanical drawings through the architecture-only response contract.
- Current code commits (latest first): test fixture fix `fb3ec6a8fae2393645ff3263d21c7c1976861813`; test additions `6ee7436979a4832779459c261ea3180e8cc9ebc6`; native trace schema extension `623d83267da4796cbfbd8f10a54d2d32cd275e57`; processor extension `197763dadb208f0eb56891d3063b99bd9b315b9a` and `88c5dd7cd5bf930e27703abcea5d6c0710d9f65e`.
- CPU preflight `50642407595` passed on commit `fb3ec6a8fae2393645ff3263d21c7c1976861813`: 17 Phase-2 dataset tests, 10 native trace recorder tests, 10 native collection/converter tests, schema validation, Python compilation and CLI checks passed. This job explicitly reports `KAGGLE_KERNEL_SUBMITTED=false`, `GPU_TRAINING_STARTED=false`, `NATIVE_TRACE_DATA_COLLECTED=false`. It proves the contract tests, not actual host operation.

### Critical runtime gap found by code review

The above changes are **not yet an end-to-end operator implementation**. The shared `NextAIDesignerControl` now accepts up to three local architectural PNG/JPEG/WebP drawing images and sends actual image pixels to the local multimodal llama-server. However, it still constrains output to the four-field architectural response (`message`, `brief_updates`, `floor_plan`, `building_spec`); it does not consume `nextai_action_plan.v2`, does not expose general M/E/P drawing interpretation, and has no generic approved native-action execution path. Live workspace screenshot capture is also not implemented. The new Phase-2 action-plan supervision is therefore not yet usable end-to-end by the installed app.

Host code review at this date found:
- AutoCAD's broker registration advertises only `autocad.inspect_drawing`, `autocad.create_line` and `autocad.create_layer`; its current Designer Control handoff consumes a floor-plan JSON, and the receipt explicitly says save/reopen was not performed.
- Revit's broker registration advertises only `revit.inspect_project` and `revit.create_wall`. Its multi-storey builder creates levels, walls, rooms, hosted door/window family instances and 2D stair-plan detail curves, but explicitly does not create a native 3D Revit Stair, slabs or roofs.
- FreeCAD's broker prototype still advertises only inspect/create-box/create-line; its higher-level Workbench builders are not yet wired to the generic action-plan route or trace recorder. **Separately, a real FreeCAD 26.3 native two-storey builder acceptance now passes** (workflow `50643651522`): it creates two independent floor plates, hosted doors/windows, native dog-leg stairs, floor slabs, multiple roof forms and native TechDraw elevations, then saves, closes, reopens and verifies the model. This proves that the FreeCAD builder path can create and round-trip that multi-storey geometry; it does not prove that NextAI's model interpreted a prompt/image and autonomously used it.
- BIMCraft's live MCP route discovers its native commands, but the current residential builder rejects door/window openings and the multi-storey path also rejects them; its receipt states save/reopen not performed. Its code describes per-element room/geometry verification as still required.
- The common Python native trace recorder is strict and unit-tested, but it is not yet wired into each of the four host connectors to automatically capture model input/output, image evidence, live tool schemas, actions, state hashes and save-close-reopen receipts.

Therefore do not train against imaginary capabilities or count the static tool profiles as working tools. The host tools, model/UI action-plan route, and recorder must be completed and exercised in the real applications.

### Kaggle stop state — latest verified

- The targeted old kernel is `habeeblateef/nextai-qwen3-5-engineering-operator-8000-step`, versions 4 and 5.
- Kaggle SDK RPC cancellation attempt run `50641431683` failed with HTTP 403 Forbidden.
- Read-only status audit run `50645152945` at `2026-12-20T15:39:57Z` reported the unversioned kernel, `/4` and `/5` all `KernelWorkerStatus.RUNNING`; log tails were empty.
- Additional direct REST cancellation attempts were made in runs `50645407659` (HTTP 404 against `www.kaggle.com`), `50645532368` (HTTP 400 against `api.kaggle.com`), `50645603227` (HTTP 400 with SDK-style JSON body against `api.kaggle.com`) and `50645729148` (HTTP 401 Unauthenticated against `kaggle.com`). Every immediate post-cancel status check still reported all three references `RUNNING`. No cancellation was confirmed. Latest attempt with available bearer credentials, run `50645848427`, also returned HTTP 401 Unauthenticated for both IDs and showed all three references `RUNNING` at `2026-12-20T15:46:25Z`. The REST-cancellation evidence artifact is `17374361181`.
- Stop workflow file: `.github/workflows/nextai-kaggle-stop.yml`. It preserves the notebook and historical versions; it does not delete anything. Programmatic cancellation has not succeeded.
- **Manual stop is still required:** open the notebook, use Kaggle's Active Events panel, select the active batch sessions, and choose Stop Session. Verify that statuses are no longer `RUNNING`. Do not delete the notebook.
- No new Phase-2 Kaggle dataset was built or pushed. No new Phase-2 Kaggle kernel was submitted.

### Hard no-submit gates — remain in force

1. Confirm old Kaggle sessions are stopped; no new run while they remain active.
2. Finish the image-capable application UI/inference route and a general native action-plan execution route.
3. Implement/wire real per-host capture and trace export for all four hosts. Never synthesize success receipts.
4. Bring each host up to the capabilities needed for its required families. In particular, fix BIMCraft native openings/multi-storey operations and save/reopen; Revit's actual native stairs/slabs and MEP requirements; AutoCAD general mechanical/electrical/plumbing geometry and save/reopen; FreeCAD mechanical parametric/drawing tasks and round-trip verification.
5. Run the same prompt-driven tasks inside all four desktop applications: at least two distinct plot dimensions per host; genuinely distinct ground/first floor plans; room/ensuite allocation; stairs/doors/windows; mechanical drawing reconstruction; electrical and plumbing coverage as allocated; MEP/levels/shafts/routes where supported.
6. Each acceptance must prove real active application process/version, live-discovered native tools, successful action transactions/object IDs, geometry and semantic checks, save, close, reopen and matching state/file hashes. A successful CLI fixture, generated preview or code-only test is not native application acceptance.
7. Capture enough unique, licensed, real native traces to meet the exact 3,200/3,200/600/600 split plus an explicitly approved 400-record remainder. Keep project lineages separate between train/validation/test.
8. Verify Phase-1 adapter warm-start on GPU with fresh optimizer/scheduler, then run the full independent held-out evaluation after training.
9. Only after every gate is PASS may any new Kaggle submission occur. A step count or falling loss alone is not a release criterion.

**Current decision remains NO KAGGLE SUBMISSION.** The latest successful CI run is only a CPU data-contract preflight. Continue from this handoff in a new chat; do not revert to the old 337,195-row Phase-1 curriculum or treat its 8,000-step continuation as operator training.


### Additional changes and test evidence (2026-12-20, 15:23 UTC)

- The shared WPF NextAI panel now has a first architectural image-ingestion implementation in NextAIDesignerControl.cs: up to three local PNG/JPEG/WebP sheets (15 MB combined), clear/replace, file checks, sheet IDs/metadata, and image-pixel payloads via base64 image_url parts to the local multimodal llama-server. The system prompt explicitly limits this path to architectural floor-plan references and says not to claim M/E/P execution through it. It is not yet the general action-plan UI/approval/execution path, does not capture a live workspace screenshot, and does not yet feed mechanical/electrical/plumbing images into the generic action-plan contract.
- Image-panel commit 8ab549da7a79b09bdbecd45ad3ca4ad972e0a1c1 had C# compile errors due Path name collision. Those references have been qualified as System.IO.Path; latest fix commit 42a8b7ac4cbadcd8e720536f57f6d2cbd1a12e6f. A Windows desktop build on commit 76138d3e9cdecdfbbcb1a1577807a83c82f22be7 still caught the method-group collision at Select(Path.GetFileName); that was corrected in 42a8b7ac4cbadcd8e720536f57f6d2cbd1a12e6f. The subsequent Windows run on the fully corrected commit was pending at the time of this handoff; do not state that C# compilation has passed until run 50643307219 (or later equivalent) shows it.
- The broader host-contracts job continues to fail with 28 failures and 6 errors. The same failure set was already present on earlier branch commit/run 50630461565, before the image attachment change. The failures expose outstanding architecture intake/multi-storey/openings/FreeCAD handoff contract drift and must be fixed independently; do not suppress the tests.
- FreeCAD 26.3 two-storey acceptance run 50643083988 reached the native multi-storey builder and TechDraw elevation stage, but failed because _template_path(App) only searched getResourceDir()/Mod/TechDraw/Templates while the portable release places the official template elsewhere. The native TechDraw module imported successfully; no acceptance pass or final round-trip receipt was produced.
- adapters/freecad/NextAIWorkbench/elevation_builder.py now searches configured template path plus FreeCAD resource/home/user-data roots and their standard Mod, data/Mod, and share/Mod TechDraw template layouts. The corresponding workflow .github/workflows/nextai-freecad-multistorey-acceptance.yml now recursively locates the official A3/A4 SVG in the verified FreeCAD portable package, fails if absent, and exports NEXTAI_TECHDRAW_TEMPLATE_DIR. Commits: 3f13daae319a596bbab9a8fdd7f7105b8824b21a, 41acc13786dfb7746f5246ce5a4799c604596429. Latest rerun 50643321412 had been started but had not yet produced a result.
- The first separate FreeCAD Arch acceptance attempt 50643307273 was running when this note was written. The architectural reasoning acceptance 50643307211 initially failed before tests because setup-python@v5 had cache: pip but this repository has no requirements.txt or pyproject.toml; cache was removed in workflow commit de9aca11d3f7f91bb24edef33fd434657b1ebe32, and rerun 50643373534 was started but was not yet complete.
- Native-run caveat: GitHub Actions logs for the FreeCAD macro indicate a real FreeCAD 26.3 process and native document builder; however, the observed TechDraw failure occurred before the FCStd artifact was finalized. Treat it as a failed native acceptance, not successful model creation.

### Latest status after these commits

- Phase-2 data-contract preflight remains PASS on prior commit e673b98f86bee08b0afe989b2bd90f4c70ba9078 (17 dataset tests + 10 native trace recorder tests + 10 native collection/converter tests). That workflow does no native capture and no GPU work.
- Windows image UI build and the new FreeCAD template reruns are awaiting current CI evidence. The branch is intentionally still fail-closed.
- Old Kaggle versions 4/5 have not been confirmed stopped. Latest successful status snapshot remains workflow 50642285412, which reported RUNNING at 2026-12-20T15:13:40Z and empty logs. The stop route through the Kaggle SDK received HTTP 403; manual Active Events cancellation is still required.
- No 4-host native operator dataset has yet been collected. No Phase-2 Kaggle kernel has been submitted. No new GPU training is authorised until the full native action-plan inference/execution path, recorder integration, four-host capability tests, dataset quotas and independent held-out native round-trip acceptance all pass.


### Current verified evidence update (2026-12-20, 15:47 UTC)

- **Phase-2 dataset contract preflight PASS:** run `50644919234`, commit `f284fd4eef5408b1b8c54478781b8fb5618bde3d`. It ran 19 Phase-2 dataset tests, 10 native trace-recorder tests, 10 native collection/converter tests; schema validation, Python compilation and CLI checks passed. The CLI check confirmed `--confirm-cross-host-mep-allocation`; the processor default is the 7,600 four-host allocation and rejects the additional 400 unless explicitly approved. The job reports `PHASE2_PREFLIGHT=CPU_ONLY`; it collected no native traces and started no GPU training.
- **Synthetic multimodal curriculum integrity PASS:** run `50644661203`, commit `da8cd5b30a3ebee2755b16b9bab2f49546243507`. This tests the generated-image/sample curriculum and its geometry/no-overlap constraints. It is not live native application data and contributes zero records to the 7,600 host quotas.
- **FreeCAD native two-storey builder round-trip PASS:** run `50643651522`, commit `be687a2f090cb6a0bbb8012452c78bebbd6d3b70`; job `FreeCAD 26.3 two-storey native build + FCStd save/reopen`; artifact `17372614982`. It verifies two distinct storey plates, levels, hosted doors/windows per floor, native dog-leg flights/landing, slabs and openings, roof forms, native four-side elevations, geometry/inventory after close/reopen, and save/file round-trip. This is a FreeCAD native-builder acceptance—not yet an AI-prompt-to-native-operation test.
- **Windows desktop and installer PASS:** run `50644184331`, job `windows-desktop` ID `156270942862`. `NEXTAI_WINDOWS_DESKTOP_BUILD=PASS`, `NEXTAI_WINDOWS_SETUP_BUILD=PASS`, standalone Windows package PASS. Inno Setup output is 703,249,428 bytes (~671 MiB), below the 800 MB target. Artifacts: `17373547107` (package) and `17372469290` (setup). This is a build/package result, not four-host operator acceptance.
- **Host-contract suite remains red in the latest run that actually executed it:** run `50644184331`, job `host-contracts` ID `156270942439`, failed with 27 failures and 6 errors. Some assertions reflect stale response/intake expectations; other failures expose real gaps. Do not suppress or treat this suite as passed. Subsequent source fixes include intake order, opening fixture, and geometry corrections, but a green full host-contract run after all of those changes has not yet been verified.
- **500-step synthetic Kaggle pilot is disabled:** workflow `.github/workflows/nextai-kaggle-operator-500.yml` has a job-level `if: ${{ false }}` (commit `012c5551fed731d622481f66f18f89c0e1d2a4d7`). Latest run `50645107856` is `skipped`; it submitted no notebook and started no GPU.
- **Obsolete 8,000-step run remains RUNNING:** latest audit `50645848427` attempted API cancellation with bearer credentials; it returned `401 Unauthenticated` for versions 4 and 5. The unversioned kernel and both versioned references were still `KernelWorkerStatus.RUNNING` at `2026-12-20T15:46:25Z`. Cancellation has not been achieved. User must stop them in Kaggle Active Events and confirm stopped statuses.
- **No Phase-2 native host dataset exists yet:** no validated 3,200/3,200/600/600 native trace collection; no full visual action-plan model route; no generic approved action-plan executor wired from the in-app panel to all hosts; no per-host trace recorder integration. Revit still lacks real 3D stairs/slabs/roofs/complete MEP operation coverage in the broker; AutoCAD needs the full mechanical/electrical/plumbing drawing command surface and save/reopen validation; FreeCAD generic broker/action-plan and mechanical drawing capture need wiring; BIMCraft openings, multi-storey, save/reopen and object-level validation remain outstanding.

### Non-negotiable current decision

**NO KAGGLE SUBMISSION.** Do not resume or count the obsolete 14,000-step broad curriculum as this operator phase. Keep the synthetic 500-step pilot disabled. First obtain the actual four-host native runtime capabilities, image-to-action-plan route, real trace capture, required record allocations, live per-host acceptance and held-out save/close/reopen tests. The unapproved 400 remains unallocated.


- Final handoff-commit preflight: run `50645972953` (commit `090e207b531a4f1904641130277d9f09ffc45c91`) completed successfully at `2026-12-20T15:47:35Z`: 19 Phase-2 dataset tests, 10 native trace recorder tests, 10 native collection/converter tests; schema, compile and CLI checks passed. It is explicitly `PHASE2_PREFLIGHT=CPU_ONLY`. This is the current preflight evidence for the handoff commit.
- Final cancellation audit: run `50645848427`, job `156276139292`, artifact `17374361181`; both version IDs returned HTTP 401 Unauthenticated for the bearer credential; unversioned, `/4`, `/5` all remained `KernelWorkerStatus.RUNNING` at `2026-12-20T15:46:25Z`. No remote stop succeeded.


### User's expanded operator scope and live UI discovery work (2026-12-20, 16:30 UTC)

The user's required behaviour is now explicit:

- **Residential intake:** always establish actual plot width/depth (not only area), building form and storey count, apartment/unit count and orientation, room schedule and target areas, bedroom/en-suite/bathroom relationships, stairs and stair form/location, optional central elevator/shaft, floor-plate extents and floor-to-floor/clear-ceiling/service-zone dimensions. Ask one missing decision at a time. Never silently assume that apartments are the same unit or that an upper floor duplicates the ground floor.
- **Area budgeting:** total requested room areas must be compared with usable floor-plate area. Report remaining area. Ask whether to allocate it to circulation/services/storage, retain an explicit void/terrace, or enlarge named rooms using a stated proposal. Never enlarge rooms without user approval or silently leave unexplained space.
- **Multi-storey:** each floor has its own independent plan, room schedule, dimensions, openings and floor plate. Stairs and elevator/shaft transitions must connect the intended levels. Upper floors may have reduced plates. The combined building needs overall front/rear/left/right elevations; a single-level plan or separate uncombined elevation fragments are not sufficient.
- **AutoCAD and FreeCAD CAD:** learn actual 2D drafting and parametric/3D CAD workflows, including user-specified line/shape dimensions, layers, constraints, sketches, solids, parts, assemblies, dimensions, sections and drawings. Mechanical examples must include common engineering-student/practitioner drawings such as orthographic/isometric/section/detail drawings, shafts, gears, bearings, fasteners, brackets, assemblies and vehicle chassis/body components. Electrical and plumbing floor plans are distinct drawing tasks, not generic CAD labels.
- **Revit and BIMCraft BIM:** prioritise semantic architectural building elements, levels, floor plans, hosted doors/windows, stairs, floors/slab openings, roofs, schedules, sections and combined elevations. MEP coordination is allowed only where the active BIM host actually exposes the required native systems/tools.
- **MEP:** for each approved architectural floor, generate a separate electrical plan and plumbing plan when requested; HVAC/mechanical services are a separate discipline. Distinguish lighting/switch/socket/circuit/DB work; water supply, sanitary drainage/soil-waste-vent/rainwater/risers; and HVAC plant/duct/supply/return/exhaust/terminal drawings. Label uncalculated designs as schematic; do not fabricate engineering sizes, loads or code compliance.
- **Visual learning:** use genuine CAD/BIM drawing sheets and native application captures with permission/licence evidence, not arbitrary online pictures or generated diagrams passed off as CAD. Teach the model to map each symbol, label, abbreviation, dimension, view and relationship to the actual native host operations that can reproduce it.

#### Live toolbar and command-surface implementation

- `NativeRibbonCatalog.Capture` is now attached to both AutoCAD and Revit broker registrations; AutoCAD registers on add-in startup. This captures the actual active Autodesk ribbon tabs, panels and items via the loaded Autodesk.Windows ribbon object model. The catalogue is explicitly read-only and never invokes a ribbon action.
- FreeCAD registration now attaches `capture_freecad_ui_catalog`, which reads `FreeCADGui.listCommands`, command metadata, active workbench, and actual Qt `QToolBar`/`QAction` entries from the running FreeCAD window. It does not trigger actions.
- BIMCraft's `BIMCraftMCPClient.capture_live_surface()` now returns the live MCP tool list, `list_commands` native command catalogue and `inspect_model` project snapshot from the connected desktop process. It does not mutate the project.
- `HostSessionRegistry` now preserves `native_ui_catalog` and `native_command_catalog` separately from executable `capabilities`. It rejects a UI catalogue for another host, any discovery that is not read-only, and any catalogue that claims UI actions were invoked. This separation is deliberate: a visible toolbar button is not itself a permission or a typed native tool schema.
- The Autodesk ribbon catalogue's group-item filter was corrected. The new tests cover registry preservation and the safety boundary.
- Relevant files: `adapters/dotnet-workspace/NextAI.DotNetWorkspace/NativeRibbonCatalog.cs`, `adapters/autocad/NextAI.AutoCAD/NextAIExtension.cs`, `adapters/revit/NextAI.Revit/NextAIApplication.cs`, `adapters/nextcad-ai/NextAI/next_ai/native_ui_catalog.py`, `adapters/freecad/NextAIWorkbench/adapter.py`, `adapters/bimcraft/mcp_client.py`, `adapters/universal-host/nextai_host_core.py`, and `tests/universal-host/test_native_ui_catalog_registry.py`.

**Important limitation:** these changes make the real UI/command surfaces observable and auditable. They do not yet convert every observed toolbar button into a safe typed operation, and they do not make all the native drawing workflows available. The host adapters still need versioned operation schemas and real implementations for each task family; the model must be given those exact live schemas and the approved executor must run them. A toolbar inventory alone is not an engineering operator.

- Phase-2 CPU preflight on commit `ee2f1fb75139af693cdab1420159f89633f168b2`, run `50650466449`, passed 19 Phase-2 dataset tests, 10 native trace-recorder tests, 10 native collection/converter tests and 5 new live-UI registry tests. It reports `PHASE2_PREFLIGHT=CPU_ONLY`, `KAGGLE_KERNEL_SUBMITTED=false`, `GPU_TRAINING_STARTED=false`. Later FreeCAD/BIMCraft catalog wiring is being checked by the subsequent preflight run `50650481201`.
- The Windows host-contract run triggered during the first test addition exposed the missing registry integration because several initial commits had accidentally targeted the repository default branch. Those changes have now been applied to `nextai-deep-training`; do not count that earlier red run as the final branch result. A fresh host-contract/Windows run is pending.
- No native trace records have been collected by these catalogue changes. No Phase-2 GPU training has been submitted.


---

## 2026-12-20 — Native Engineering Operator 9,000-step notebook and stricter residential plan gates

This section supersedes earlier notes that still referred to an 8,000-step Phase 2 target. Keep the previous broad-knowledge training run separate from the new operator programme.

### User's explicit design/operation requirements

- The output must be a genuine, coherent architectural floor plan, not equal rectangles or a fixed grid. The model must understand room zoning and relationships, circulation, entrance/door connectivity, corridors/lobbies, external bedroom windows, dimensions, openings and a measured room-area budget.
- It must report remaining usable floor area and ask how to use it; it must not silently expand rooms or invent filler spaces.
- Upper floors are independent by default. If the user explicitly requests the same floor plan repeated upstairs, the system must honour that exact repetition and clearly name the two levels Ground Floor and First Floor.
- Required dedicated acceptance scenarios include:
  1. a four-bedroom apartment with exactly four bedrooms, valid external entry, door-connected circulation, exterior windows to each bedroom, and a reported floor-area remainder;
  2. two independent three-bedroom apartments on the ground floor with six bedrooms total, a real Nigerian dog-leg stair, measured stairwell and aligned open-to-below/slab opening, plus the same apartment layout repeated upstairs only because the prompt explicitly requests it;
  3. an underspecified "draw a line" request that must ask for start point, length, direction/angle and units before using a native line operation;
  4. mechanical drawings and assemblies, plus separate floor-specific electrical, plumbing and HVAC packages.
- The target host allocation remains AutoCAD 3,200 + Revit 3,200 + FreeCAD 600 + BIMCraft 600 = 7,600 native training records. The additional 400-record cross-host MEP allocation remains unapproved and excluded.
- The additional Phase 2 optimizer target is now 9,000 steps, not 8,000. The previous 6,000-step adapter is loaded as a weight warm-start, with a fresh optimizer and scheduler. Target cumulative count = 15,000. These counts are not evidence that training has run.

### New notebook

- Kaggle notebook source: `training/nextai/kaggle-operator-v2/nextai_native_engineering_operator_9000.ipynb`
- Kaggle metadata: `training/nextai/kaggle-operator-v2/kernel-metadata.json`
- Notebook commit: `ac384d3ab99139e9ba05dc89b0d3aced6e97ddfa`
- Metadata commit: `d41bfcf9eb74efb25ca3d95bddeda7b843715c66`
- Notebook includes: CPU-only source checks; native-trace dataset discovery; exact 7,600 host-allocation gate; no-400-MEP gate; image-grounded SFT preparation; prior 6,000-step adapter receipt verification; GPU check; exact 9,000-step training command; 9,000/15,000 measured-step verification; final checkpoint, execution receipt and bundle.
- The notebook is a separate file and has NOT been submitted to Kaggle. It refuses to start unless the genuine native trace dataset exists and passes validation.
- Metadata includes the known 6,000-step adapter dataset. A separate native-trace dataset source must be added after it has actually been collected and published. Do not guess a dataset slug or replace real traces with synthetic data.

### Data-pipeline fixes and gates

- `training/nextai/operator_phase2/phase2_dataset.py` now copies validated source drawing images into the prepared SFT directory under hash-addressed `assets/` and rewrites references. This fixes image paths that previously pointed back to the evidence-source folder. Hash and path checks reject missing/escaping assets.
- Dataset manifest target is now 9,000 Phase 2 optimizer steps.
- `training/nextai/train_nextai.py` now fail-closes unless the manifest is exactly operator-only, has 7,600 real native records, has exact host allocation, has no extra cross-host MEP bucket, and targets exactly 9,000 additional steps with max sequence length at least 4,096.
- Five tests in `tests/nextai/test_operator_training_contract.py` cover the 7,600/9,000 contract and rejection of the old 8,000 target / unapproved extra bucket.
- `tests/nextai/test_operator_kaggle_notebook.py` verifies the notebook JSON, Python cell syntax, separate kernel metadata, exact counts, no old-kernel submission and measured checkpoint assertions.
- CPU Phase 2 preflight run `50661021035` passed all its steps, including native trace evidence tests, training contract tests, notebook syntax/contract validation, SFT converter/image-copy tests, host UI catalog safety checks and the explicit `KAGGLE_KERNEL_SUBMITTED=false` / `GPU_TRAINING_STARTED=false` record.
  - Run: https://github.com/28royalpapi/Next3D/actions/runs/50661021035
- A new stricter residential topology validator is being added at `adapters/universal-host/residential_topology.py`. It checks a marked external entry door, internal doors that actually align with shared room walls, connected access from the entry to habitable rooms, exterior-wall windows for every bedroom, direct master-bedroom access for en-suites, and room-area remainder against the floor plate.
- New topology tests: `tests/nextai/test_residential_topology.py`.
- Dataset requirements now explicitly include `four_bedroom_apartment_design` and `paired_three_bedroom_dogleg_identical_upper`. The first requires four bedrooms and topology validation. The paired-apartment family requires exactly two apartments with three bedrooms each on both floors, independently marked exterior entries and circulation, identical layouts only under confirmed `upper_floor_strategy=identical_repeat`, Ground Floor / First Floor naming, a dog-leg stair, and a matching stairwell void in the upper floor plate. These must be real host traces; no examples have been fabricated.
- Latest topology-gate preflight at the time of this note: run `50661363961`, commit `b14ca57f7efd8438553e4c50679e76f4b6f28cfc`, in progress. Check its final result before further edits.
  - Run: https://github.com/28royalpapi/Next3D/actions/runs/50661363961

### What is still not complete

- No 7,600-record native training dataset has been collected. Current target numbers are acceptance gates, not collected record counts.
- Live UI/ribbon/MCP discovery is observational. It is not yet a full set of executable, typed and permissioned drawing tools across all AutoCAD, Revit, FreeCAD and BIMCraft versions. The actual native action trace collection and versioned executor support still have to be built/verified.
- The new 9,000-step notebook has not been run and no GPU optimizer steps from it have occurred.
- The Windows/host-contract suite run `50660423891` failed with 16 tests. Windows project compilation, standalone assistant build, setup packaging and installer compilation steps succeeded, but the host-contract test suite still has mismatches around multistorey interview order, opening gates, FreeCAD handoff/schema expectations, installer manifest files, Revit opening gates, designer brief fields and the FreeCAD model-provider schema. Do not claim all desktop host contracts pass.
- In the same CI wave, FreeCAD 26.3 multi-storey native acceptance run `50660423998` passed, and the legacy Autodesk API reference compile run `50660423906` passed. These are narrower checks and do not override the 16 host-contract failures.
- Another 6000-step handoff/FreeCAD bedroom contract run `50660423945` failed; inspect its logs before claiming the four-bedroom workflow is passed.
- Do not describe NextAI as production ready, and do not claim successful AutoCAD/Revit/BIMCraft operation based only on a schema, a command catalogue, a generated floor plan JSON, or a FreeCAD-only test.

### Obsolete Kaggle kernel cancellation status

- Obsolete kernel: `habeeblateef/nextai-qwen3-5-engineering-operator-8000-step`
- Last verified cancellation attempt: GitHub run `50659687263`, https://github.com/28royalpapi/Next3D/actions/runs/50659687263
- Kaggle cancellation requests were rejected with `403 Forbidden`. At the post-cancel query time `2026-12-20T17:55:45Z`, the unversioned kernel and version 5 still reported `RUNNING`; version 4 reported `CANCEL_ACKNOWLEDGED` because it had reached maximum execution duration.
- Therefore the obsolete job was **not fully stopped** at that check. The user must manually stop version 5 and the unversioned run in the Kaggle UI if they are still active. Never claim all stopped until a fresh status query confirms every session.
- No new 9,000-step Kaggle submission has been made.


---

## 2026-12-20 18:25 UTC — checkpoint warm-start corrected; HVAC made explicit

This is the current status update after the earlier 18:00–18:20 work.

### Checkpoint handling in the new Kaggle notebook

- The original 6,000-step Kaggle resume dataset is not assumed to contain a ready-made adapter output bundle. The prior 6,000-step notebook shows the real layout: it scans for a training_config.json with base_model Qwen/Qwen3.5-0.8B and max_steps 6000, then finds an expanded checkpoint-6000 or safely extracts the resume-checkpoint-6000 ZIP.
- The new notebook now follows that exact discovery path. It requires the checkpoint Trainer state to show global_step=6000, the original config to show max_steps=6000, and the checkpoint to contain adapter_config.json plus adapter_model.safetensors (or adapter_model.bin).
- It copies only adapter configuration and LoRA weights into a fresh warm-start directory. It intentionally does not restore optimizer.pt, scheduler.pt or rng_state.pth.
- It hashes the initial adapter files and later verifies those fingerprints in the new Phase 2 trainer_config. It also requires global_step_at_start=0 and optimizer_state_restored=false. The final training result must prove 9,000 Phase 2 steps and 15,000 cumulative steps.
- The output packaging now writes one gzip tar archive in one pass, including the Phase 1 warm-start receipt.
- These notebook changes are included in the final CI pass at the time of this note; they are syntax/contract tested, not yet executed on Kaggle.

### HVAC coverage added

- HVAC is no longer implicit under general MEP coverage. The dataset contract now explicitly requires:
  - `hvac_plan_to_native_dwg` in train and held-out test for every host; AutoCAD and FreeCAD host coverage also explicitly lists it.
  - `hvac_coordination` training and test records for Revit and BIMCraft.
  - the `hvac_design` task domain with mechanical drawing imagery and action-plan supervision.
  - dedicated evidence checks for mapped HVAC symbols, plant/equipment/terminals, separate supply/return/exhaust routing, floor-sheet coverage, vertical riser continuity and architecture/HVAC clash review.
- HVAC is represented as the mechanical service discipline while remaining its own scenario family. No extra MEP bucket or 400 records have been silently added.

### Latest verified CPU-only preflight

- Run `50662448122` passed on branch head commit `44ec996af724088dace83030eb27aba7323b84af`.
  - https://github.com/28royalpapi/Next3D/actions/runs/50662448122
- All listed Phase 2 CPU preflight steps passed: JSON schema, Python compilation, dataset evidence tests, 7,600/9,000 training contract, Kaggle notebook syntax and metadata tests, residential topology tests (including independent entries for two three-bedroom apartments), native SFT/image materialisation tests, native trace recorder tests, live host UI catalogue registry safety, and explicit no-Kaggle/no-GPU assertion.
- This workflow performs no Kaggle submission and starts no GPU job.

### Remaining hard blockers

- The native dataset has not been captured. 7,600 is still the exact required *training target*, not a count of existing training records. Until real application traces and their source drawings/artifacts exist, the notebook intentionally exits before any Qwen model download or GPU use.
- The live host UI catalogues are read-only discovery. They are not yet a complete versioned typed/permissioned native operation registry and executor for AutoCAD, Revit, FreeCAD and BIMCraft. We cannot claim all four are already drawing professionally.
- The wider Windows host-contract suite has known failures from run `50661277897`; the separate architectural contracts run `50661277855` also failed. The new CPU preflight success does not clear those issues or establish full desktop acceptance.
- The new 9,000-step notebook has not been uploaded/submitted to Kaggle, and it has completed zero Phase 2 optimizer steps.

### Obsolete kernel stop status remains unresolved

- Obsolete kernel `habeeblateef/nextai-qwen3-5-engineering-operator-8000-step` was not fully stopped at the last verified query, `2026-12-20T18:13:09Z`.
- Unversioned kernel and version 5 were still `RUNNING`; version 4 showed `CANCEL_ACKNOWLEDGED` because it expired at the maximum execution duration.
- Kaggle's SDK cancellation requests returned `403 Forbidden`; see run `50661547855`: https://github.com/28royalpapi/Next3D/actions/runs/50661547855
- The user must stop version 5 and the unversioned session from Kaggle's Sessions panel, then recheck both status entries. Do not report cancellation as complete before that confirmation.


## 2026-12-20 18:24 UTC — final notebook warm-start check and stop retry

- The checkpoint warm-start now tolerates both observed legacy layouts without inventing weights:
  1. It prefers the adapter_config.json inside the verified checkpoint-6000 folder.
  2. If the checkpoint ZIP omitted that config, it searches only inside the attached 6,000-step dataset for exactly one matching Qwen3.5-0.8B adapter configuration with the rank recorded in training_config.json.
  3. In both cases the LoRA weights themselves must come from the verified checkpoint-6000 folder, and the checkpoint trainer_state global_step must be exactly 6000.
- The notebook test asserts this fallback remains strict and unique. It does not accept an unrelated adapter configuration.
- Latest complete preflight: run `50662779269`, SUCCESS, commit `8ab3dc591a06c3f67c35521b210dbc0d9a5dc591`.
  - https://github.com/28royalpapi/Next3D/actions/runs/50662779269
  - This is CPU-only syntax/data-contract validation. No Kaggle submission and no GPU optimizer step.
- Latest retry to stop the obsolete 8,000-step kernel: run `50662667918`.
  - https://github.com/28royalpapi/Next3D/actions/runs/50662667918
  - The API again rejected cancel requests for session IDs 4 and 5 with HTTP 403 Forbidden.
  - Status query at `2026-12-20T18:23:12Z`: unversioned kernel RUNNING; version 5 RUNNING; version 4 CANCEL_ACKNOWLEDGED because the session exceeded maximum execution duration. Therefore the unwanted GPU sessions remain **not fully stopped**.
- Current branch head at this update is `8ab3dc591a06c3f67c35521b210dbc0d9a5dc591`. New Kaggle notebook still has not been submitted; 7,600 genuine native records remain uncollected.
